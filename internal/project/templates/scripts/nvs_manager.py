#!/usr/bin/env python3
"""Interactive chip inspector and NVS block/partition selector + eraser."""

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import tty

PAGE_SIZE = 0x1000  # 4096 bytes per NVS page


def load_env_file(env_path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    if not os.path.isfile(env_path):
        return values
    with open(env_path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                values[key] = val
    return values


def resolve_connection(
    env_vals: dict[str, str],
    cli_port: str | None,
    cli_chip: str | None,
    cli_host: str | None,
    cli_rfc_port: str | None,
) -> tuple[str, str | None, str]:
    chip = (
        cli_chip
        or os.environ.get("ESP_TARGET")
        or env_vals.get("ESP_TARGET")
        or None
    )
    host = (
        cli_host
        or os.environ.get("RFC2217_HOST")
        or env_vals.get("RFC2217_HOST")
        or "host.docker.internal"
    )
    rfc_port = (
        cli_rfc_port
        or os.environ.get("RFC2217_PORT")
        or env_vals.get("RFC2217_PORT")
        or "4000"
    )

    if cli_port:
        return cli_port, chip, rfc_port
    if os.environ.get("ESP_PORT"):
        return os.environ["ESP_PORT"], chip, rfc_port

    return f"rfc2217://{host}:{rfc_port}?ign_set_control", chip, rfc_port


def free_port_or_monitors(port: str, rfc_port: str) -> None:
    """Terminate only monitor processes or processes holding the target local port/device."""
    self_pid = os.getpid()
    parent_pid = os.getppid()
    pids_to_kill: set[int] = set()

    if shutil.which("pgrep"):
        for pat in (r"(^|/|\s)idf_monitor(\s|$|\.py)", r"(^|/|\s)esp_idf_monitor(\s|$|\.py)"):
            res = subprocess.run(["pgrep", "-f", pat], text=True, capture_output=True)
            for line in (res.stdout or "").splitlines():
                if line.strip().isdigit():
                    pid = int(line.strip())
                    if pid not in (self_pid, parent_pid):
                        pids_to_kill.add(pid)

    targets: list[str] = []
    if port.startswith("/dev/"):
        targets.append(port)
    elif "127.0.0.1" in port or "localhost" in port:
        targets.append(f":{rfc_port}")

    if shutil.which("lsof"):
        for target in targets:
            res = subprocess.run(["lsof", "-t", target], text=True, capture_output=True)
            for line in (res.stdout or "").splitlines():
                if line.strip().isdigit():
                    pid = int(line.strip())
                    if pid not in (self_pid, parent_pid):
                        pids_to_kill.add(pid)

    for pid in sorted(pids_to_kill):
        subprocess.run(["kill", "-TERM", str(pid)], check=False)


def read_key(tty_fd: int) -> str:
    old = termios.tcgetattr(tty_fd)
    try:
        tty.setraw(tty_fd)
        b1 = os.read(tty_fd, 1)
        if not b1:
            return ""
        if b1 == b"\x1b":
            seq = bytearray(b1)
            for _ in range(2):
                nxt = os.read(tty_fd, 1)
                if not nxt:
                    break
                seq.extend(nxt)
                if nxt in (b"A", b"B", b"C", b"D", b"~"):
                    break
            s = bytes(seq)
            if s in (b"\x1b[A", b"\x1bOA"):
                return "UP"
            if s in (b"\x1b[B", b"\x1bOB"):
                return "DOWN"
            return "ESC"
        if b1 in (b"\r", b"\n"):
            return "ENTER"
        if b1 == b" ":
            return "SPACE"
        return b1.decode("utf-8", errors="ignore")
    finally:
        termios.tcsetattr(tty_fd, termios.TCSADRAIN, old)


def run_esptool(port: str, chip: str | None, args: list[str]) -> subprocess.CompletedProcess:
    cmd = ["esptool", "-p", port]
    if chip:
        cmd.extend(["--chip", chip])
    cmd.extend(args)
    return subprocess.run(cmd, text=True, capture_output=True)


def get_chip_info(port: str, chip: str | None) -> dict[str, str]:
    res = run_esptool(port, chip, ["chip-id"])
    combined = (res.stdout or "") + "\n" + (res.stderr or "")
    info = {
        "chip": chip or "auto",
        "mac": "unknown",
        "features": "unknown",
        "flash": "unknown",
        "raw_ok": str(res.returncode == 0),
    }
    patterns = {
        "chip": r"Chip type:\s*(.+)",
        "features": r"Features:\s*(.+)",
        "mac": r"MAC:\s*([0-9a-fA-F:]{17})",
        "flash": r"Detected flash size:\s*(.+)|Configuring flash size:\s*(.+)",
    }
    for key, pat in patterns.items():
        m = re.search(pat, combined)
        if m:
            val = next((g for g in m.groups() if g), None)
            if val:
                info[key] = val.strip()
    if res.returncode != 0:
        info["error"] = combined.strip().splitlines()[-1] if combined.strip() else "esptool failed"
    return info


def parse_partitions_from_bytes(data: bytes) -> list[dict]:
    parts = []
    for off in range(0, len(data) - 31, 32):
        entry = data[off : off + 32]
        if entry[0:2] == b"\xff\xff":
            break
        if entry[0:2] == b"\xeb\xeb":
            continue
        if entry[0:2] != b"\xaa\x50":
            continue
        ptype, subtype, poff, psize, label_raw, _flags = struct.unpack("<BBII16sI", entry[:30])
        label = label_raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")
        parts.append(
            {
                "name": label or f"part_{off // 32}",
                "type": ptype,
                "subtype": subtype,
                "offset": poff,
                "size": psize,
            }
        )
    return parts


def load_nvs_partitions(port: str, chip: str | None, pt_offset: int, pt_size: int, tmpdir: str) -> list[dict]:
    pt_path = os.path.join(tmpdir, "pt.bin")
    res = run_esptool(port, chip, ["read-flash", hex(pt_offset), hex(pt_size), pt_path])
    targets = []
    if res.returncode == 0 and os.path.isfile(pt_path):
        with open(pt_path, "rb") as f:
            parts = parse_partitions_from_bytes(f.read())
        for p in parts:
            if p["subtype"] in (0x02, 0x04) or p["name"] in ("nvs", "nvs_key"):
                targets.append(p)
    if not targets:
        targets.append({"name": "nvs (default)", "type": 0x01, "subtype": 0x02, "offset": 0x9000, "size": 0x6000})
    return targets


def scan_nvs_blocks(port: str, chip: str | None, part: dict, tmpdir: str) -> list[dict]:
    dump_path = os.path.join(tmpdir, f"nvs_{part['offset']:x}.bin")
    res = run_esptool(port, chip, ["read-flash", hex(part["offset"]), hex(part["size"]), dump_path])
    blocks = []
    if res.returncode != 0 or not os.path.isfile(dump_path):
        return blocks

    with open(dump_path, "rb") as f:
        data = f.read()

    state_names = {0xFF: "erased", 0xFE: "active", 0xFC: "full", 0x01: "written"}
    for rel in range(0, len(data), PAGE_SIZE):
        page = data[rel : rel + PAGE_SIZE]
        state = page[0] if page else 0xFF
        is_blank = all(b == 0xFF for b in page)
        blocks.append(
            {
                "part_name": part["name"],
                "page_idx": rel // PAGE_SIZE,
                "offset": part["offset"] + rel,
                "size": len(page),
                "state": state,
                "state_label": state_names.get(state, f"0x{state:02x}"),
                "is_blank": is_blank,
            }
        )
    return blocks


def build_selectable_items(partitions: list[dict], blocks_by_part: dict[int, list[dict]]) -> list[dict]:
    items = []
    for p in partitions:
        p_blocks = blocks_by_part.get(p["offset"], [])
        non_blank = sum(1 for b in p_blocks if not b["is_blank"])
        items.append(
            {
                "kind": "partition",
                "label": f"[Partition] {p['name']:<12} @ 0x{p['offset']:x} (size 0x{p['size']:x}, {non_blank}/{len(p_blocks)} non-blank pages)",
                "offset": p["offset"],
                "size": p["size"],
                "default_selected": non_blank > 0,
            }
        )
        for b in p_blocks:
            blank_tag = "BLANK (0xff)" if b["is_blank"] else f"USED ({b['state_label']})"
            items.append(
                {
                    "kind": "block",
                    "label": f"    Page {b['page_idx']} @ 0x{b['offset']:x} (0x{b['size']:x}) — {blank_tag}",
                    "offset": b["offset"],
                    "size": b["size"],
                    "default_selected": False,
                }
            )
    return items


def interactive_select(chip_info: dict, port: str, items: list[dict]) -> list[dict] | None:
    if not items:
        return []
    selected = [it["default_selected"] for it in items]
    cur = 0
    err = sys.stderr

    with open("/dev/tty", "rb+", buffering=0) as tty_f:
        tty_fd = tty_f.fileno()
        while True:
            os.write(err.fileno(), b"\033[2J\033[H")
            err.write("=== ESP32 NVS Inspector & Selective Eraser ===\n")
            err.write(f"Port: {port}\n")
            err.write(
                f"Chip: {chip_info.get('chip')} | MAC: {chip_info.get('mac')} | Flash: {chip_info.get('flash')}\n\n"
            )
            for i, it in enumerate(items):
                pointer = ">" if i == cur else " "
                mark = "[x]" if selected[i] else "[ ]"
                line = f"{pointer} {mark} {it['label']}"
                if i == cur:
                    err.write(f"\033[36m{line}\033[0m\n")
                else:
                    err.write(f"{line}\n")

            chosen_count = sum(1 for s in selected if s)
            err.write(
                f"\nSelected: {chosen_count} item(s) | "
                "[Up/Down or j/k] move | [Space] toggle | [a] toggle all | [Enter] erase selected | [q] quit\n"
            )
            err.flush()

            key = read_key(tty_fd)
            if key in ("q", "Q", "\x03", "\x04"):
                return None
            if key in ("UP", "k", "K"):
                cur = (cur - 1) % len(items)
            elif key in ("DOWN", "j", "J"):
                cur = (cur + 1) % len(items)
            elif key == "SPACE":
                selected[cur] = not selected[cur]
            elif key in ("a", "A"):
                turn_on = not all(selected)
                selected = [turn_on for _ in items]
            elif key == "ENTER":
                return [items[i] for i, s in enumerate(selected) if s]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=".esp-dev.env", help="Path to .esp-dev.env")
    parser.add_argument("--port", default=None, help="Explicit serial or RFC 2217 port URL")
    parser.add_argument("--chip", default=None, help="Target chip (overrides ESP_TARGET)")
    parser.add_argument("--host", default=None, help="RFC 2217 host (overrides RFC2217_HOST)")
    parser.add_argument("--rfc-port", default=None, help="RFC 2217 port (overrides RFC2217_PORT)")
    parser.add_argument("--pt-offset", type=lambda x: int(x, 0), default=0x8000, help="Partition table flash offset")
    parser.add_argument("--pt-size", type=lambda x: int(x, 0), default=0xC00, help="Partition table byte length")
    parser.add_argument("--kill-port", action="store_true", help="Kill monitor or local port holders before connecting")
    parser.add_argument("--dry-run", action="store_true", help="Print erase commands without executing")
    args = parser.parse_args()

    env_vals = load_env_file(args.env_file)
    port, chip, rfc_port = resolve_connection(env_vals, args.port, args.chip, args.host, args.rfc_port)

    if args.kill_port:
        free_port_or_monitors(port, rfc_port)

    chip_info = get_chip_info(port, chip)
    if chip_info.get("raw_ok") != "True":
        sys.stderr.write(f"Failed to read chip info ({port}): {chip_info.get('error', 'unknown error')}\n")
        return 1

    with tempfile.TemporaryDirectory(prefix="nvs_mgr_") as tmpdir:
        partitions = load_nvs_partitions(port, chip, args.pt_offset, args.pt_size, tmpdir)
        blocks_by_part: dict[int, list[dict]] = {}
        for p in partitions:
            blocks_by_part[p["offset"]] = scan_nvs_blocks(port, chip, p, tmpdir)

    items = build_selectable_items(partitions, blocks_by_part)
    if not sys.stdin.isatty() and not os.path.exists("/dev/tty"):
        sys.stderr.write("Interactive TTY required for selection menu.\n")
        return 1

    chosen = interactive_select(chip_info, port, items)
    if chosen is None:
        print("Cancelled.")
        return 0
    if not chosen:
        print("Nothing selected to erase.")
        return 0

    for item in chosen:
        off_hex = hex(item["offset"])
        sz_hex = hex(item["size"])
        if args.dry_run:
            print(f"[dry-run] erase {item['label']} -> offset={off_hex} size={sz_hex}")
            continue
        print(f"Erasing {item['label']} ...")
        res = run_esptool(port, chip, ["erase-region", off_hex, sz_hex])
        if res.returncode != 0:
            sys.stderr.write(f"Error erasing {off_hex}: {res.stderr or res.stdout}\n")
            return res.returncode

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
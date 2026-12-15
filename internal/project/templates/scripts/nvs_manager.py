#!/usr/bin/env python3
"""Interactive chip inspector, eFuse reader, and NVS/KVS read/write/erase manager."""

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
NVS_GEN_SCRIPT = "/opt/esp/idf/components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"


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


def prompt_line(tty_fd: int, prompt_text: str) -> str:
    err_fd = sys.stderr.fileno()
    os.write(err_fd, prompt_text.encode("utf-8"))
    buf = bytearray()
    while True:
        b = os.read(tty_fd, 1)
        if not b or b in (b"\r", b"\n"):
            os.write(err_fd, b"\n")
            break
        if b in (b"\x7f", b"\x08"):
            if buf:
                buf.pop()
                os.write(err_fd, b"\b \b")
        elif b == b"\x03":
            os.write(err_fd, b"\n")
            raise KeyboardInterrupt
        else:
            buf.extend(b)
            os.write(err_fd, b)
    return buf.decode("utf-8", errors="ignore").strip()


def run_tool(tool: str, port: str, chip: str | None, args: list[str]) -> subprocess.CompletedProcess:
    cmd = [tool, "-p", port]
    if chip:
        cmd.extend(["--chip", chip])
    cmd.extend(args)
    return subprocess.run(cmd, text=True, capture_output=True)


def get_chip_info(port: str, chip: str | None) -> dict[str, str]:
    res = run_tool("esptool", port, chip, ["chip-id"])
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


def get_efuse_summary(port: str, chip: str | None) -> str:
    res = run_tool("espefuse", port, chip, ["summary"])
    if res.returncode != 0:
        return (res.stderr or res.stdout or "espefuse summary failed").strip()
    return (res.stdout or "").strip()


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
    res = run_tool("esptool", port, chip, ["read-flash", hex(pt_offset), hex(pt_size), pt_path])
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
    res = run_tool("esptool", port, chip, ["read-flash", hex(part["offset"]), hex(part["size"]), dump_path])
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
    items = [
        {
            "kind": "efuse",
            "mode": "READ-ONLY",
            "label": "[eFuse]     Chip eFuse registers & summary (READ-ONLY by default)",
            "offset": None,
            "size": None,
            "default_selected": False,
        }
    ]
    for p in partitions:
        p_blocks = blocks_by_part.get(p["offset"], [])
        non_blank = sum(1 for b in p_blocks if not b["is_blank"])
        items.append(
            {
                "kind": "partition",
                "mode": "R/W/ERASE",
                "label": f"[KVS/NVS]   {p['name']:<12} @ 0x{p['offset']:x} (size 0x{p['size']:x}, {non_blank}/{len(p_blocks)} non-blank)",
                "offset": p["offset"],
                "size": p["size"],
                "default_selected": False,
            }
        )
        for b in p_blocks:
            blank_tag = "BLANK (0xff)" if b["is_blank"] else f"USED ({b['state_label']})"
            items.append(
                {
                    "kind": "block",
                    "mode": "R/W/ERASE",
                    "label": f"    Page {b['page_idx']} @ 0x{b['offset']:x} (0x{b['size']:x}) — {blank_tag}",
                    "offset": b["offset"],
                    "size": b["size"],
                    "default_selected": False,
                }
            )
    return items


def read_region_preview(port: str, chip: str | None, offset: int, size: int, tmpdir: str) -> str:
    out_file = os.path.join(tmpdir, f"preview_{offset:x}_{size:x}.bin")
    res = run_tool("esptool", port, chip, ["read-flash", hex(offset), hex(size), out_file])
    if res.returncode != 0 or not os.path.isfile(out_file):
        return (res.stderr or res.stdout or "Failed to read flash region").strip()
    with open(out_file, "rb") as f:
        data = f.read()
    non_ff = sum(1 for b in data if b != 0xFF)
    sample = data[:128]
    hex_lines = []
    for i in range(0, len(sample), 16):
        chunk = sample[i : i + 16]
        hex_str = " ".join(f"{b:02x}" for b in chunk)
        ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        hex_lines.append(f"+0x{i:02x}: {hex_str:<47}  {ascii_str}")
    header = f"Region @ 0x{offset:x} (size 0x{size:x} / {len(data)} bytes) | non-0xff bytes: {non_ff}"
    return header + "\n" + "\n".join(hex_lines)


def write_kvs_target(port: str, chip: str | None, item: dict, tty_fd: int, tmpdir: str, dry_run: bool) -> int:
    offset = item["offset"]
    max_size = item["size"]
    print(f"\nWrite target: {item['label']} (max 0x{max_size:x} bytes)")
    print("Choose input mode:")
    print("  1) Path to existing .bin file")
    print("  2) Quick key/value pair via nvs_partition_gen.py (namespace,key,type,encoding,value)")
    choice = prompt_line(tty_fd, "Enter 1 or 2 (or blank to cancel): ")
    if not choice:
        print("Write cancelled.")
        return 0

    bin_path: str | None = None
    if choice == "1":
        p = prompt_line(tty_fd, "Binary file path: ")
        if not p or not os.path.isfile(p):
            sys.stderr.write(f"File not found: {p}\n")
            return 1
        bin_path = p
    elif choice == "2":
        if not os.path.isfile(NVS_GEN_SCRIPT):
            sys.stderr.write(f"nvs_partition_gen.py not found at {NVS_GEN_SCRIPT}\n")
            return 1
        ns = prompt_line(tty_fd, "Namespace [storage]: ") or "storage"
        key = prompt_line(tty_fd, "Key [my_key]: ") or "my_key"
        ktype = prompt_line(tty_fd, "Type (data/namespace) [data]: ") or "data"
        enc = prompt_line(tty_fd, "Encoding (u8/i32/string/hex2bin) [i32]: ") or "i32"
        val = prompt_line(tty_fd, "Value [42]: ") or "42"

        csv_path = os.path.join(tmpdir, "kvs_input.csv")
        bin_path = os.path.join(tmpdir, "kvs_out.bin")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write("key,type,encoding,value\n")
            f.write(f"{ns},namespace,,\n")
            f.write(f"{key},{ktype},{enc},{val}\n")

        gen_res = subprocess.run(
            ["python3", NVS_GEN_SCRIPT, "generate", csv_path, bin_path, hex(max_size)],
            text=True,
            capture_output=True,
        )
        if gen_res.returncode != 0:
            sys.stderr.write(f"nvs_partition_gen failed: {gen_res.stderr or gen_res.stdout}\n")
            return gen_res.returncode
    else:
        print("Write cancelled.")
        return 0

    file_size = os.path.getsize(bin_path)
    if file_size > max_size:
        sys.stderr.write(f"Image size ({file_size} bytes) exceeds target size ({max_size} bytes).\n")
        return 1

    if dry_run:
        print(f"[dry-run] erase-region {hex(offset)} {hex(max_size)} && write-flash {hex(offset)} {bin_path}")
        return 0

    erase_res = run_tool("esptool", port, chip, ["erase-region", hex(offset), hex(max_size)])
    if erase_res.returncode != 0:
        sys.stderr.write(f"Erase before write failed: {erase_res.stderr or erase_res.stdout}\n")
        return erase_res.returncode

    write_res = run_tool("esptool", port, chip, ["write-flash", hex(offset), bin_path])
    if write_res.returncode != 0:
        sys.stderr.write(f"Write failed: {write_res.stderr or write_res.stdout}\n")
        return write_res.returncode

    print(f"Wrote {bin_path} ({file_size} bytes) to {hex(offset)}.")
    return 0


def interactive_menu(chip_info: dict, port: str, chip: str | None, items: list[dict], tmpdir: str, dry_run: bool) -> int:
    selected = [it["default_selected"] for it in items]
    cur = 0
    err = sys.stderr

    with open("/dev/tty", "rb+", buffering=0) as tty_f:
        tty_fd = tty_f.fileno()
        while True:
            os.write(err.fileno(), b"\033[2J\033[H")
            err.write("=== ESP32 eFuse (Read-Only) & NVS/KVS (Read/Write/Erase) Manager ===\n")
            err.write(f"Port: {port}\n")
            err.write(
                f"Chip: {chip_info.get('chip')} | MAC: {chip_info.get('mac')} | Flash: {chip_info.get('flash')}\n\n"
            )
            for i, it in enumerate(items):
                pointer = ">" if i == cur else " "
                if it["kind"] == "efuse":
                    mark = "[R]"
                else:
                    mark = "[x]" if selected[i] else "[ ]"
                line = f"{pointer} {mark} {it['label']}"
                if i == cur:
                    err.write(f"\033[36m{line}\033[0m\n")
                else:
                    err.write(f"{line}\n")

            chosen_erase = [items[i] for i, s in enumerate(selected) if s and items[i]["kind"] != "efuse"]
            err.write(
                f"\nErase-marked KVS items: {len(chosen_erase)} | "
                "[Up/Down: j/k] move | [Space] mark erase | [r] read | [w] write KVS | [Enter] erase marked | [q] quit\n"
            )
            err.flush()

            key = read_key(tty_fd)
            if key in ("q", "Q", "\x03", "\x04"):
                print("Cancelled.")
                return 0
            if key in ("UP", "k", "K"):
                cur = (cur - 1) % len(items)
            elif key in ("DOWN", "j", "J"):
                cur = (cur + 1) % len(items)
            elif key == "SPACE":
                if items[cur]["kind"] == "efuse":
                    err.write("\neFuse is READ-ONLY by default and cannot be marked for erase.\n")
                    err.flush()
                    read_key(tty_fd)
                else:
                    selected[cur] = not selected[cur]
            elif key in ("r", "R"):
                os.write(err.fileno(), b"\033[2J\033[H")
                if items[cur]["kind"] == "efuse":
                    print("=== eFuse Summary (READ-ONLY) ===")
                    print(get_efuse_summary(port, chip))
                else:
                    print(read_region_preview(port, chip, items[cur]["offset"], items[cur]["size"], tmpdir))
                print("\nPress any key to return to menu...")
                read_key(tty_fd)
            elif key in ("w", "W"):
                if items[cur]["kind"] == "efuse":
                    err.write("\neFuse is READ-ONLY by default; writes are disabled.\n")
                    err.flush()
                    read_key(tty_fd)
                else:
                    rc = write_kvs_target(port, chip, items[cur], tty_fd, tmpdir, dry_run)
                    if rc != 0:
                        return rc
                    print("Press any key to return to menu...")
                    read_key(tty_fd)
            elif key == "ENTER":
                if not chosen_erase:
                    print("Nothing marked for erase.")
                    return 0
                for item in chosen_erase:
                    off_hex = hex(item["offset"])
                    sz_hex = hex(item["size"])
                    if dry_run:
                        print(f"[dry-run] erase-region {off_hex} {sz_hex} ({item['label'].strip()})")
                        continue
                    print(f"Erasing {item['label'].strip()} ...")
                    res = run_tool("esptool", port, chip, ["erase-region", off_hex, sz_hex])
                    if res.returncode != 0:
                        sys.stderr.write(f"Error erasing {off_hex}: {res.stderr or res.stdout}\n")
                        return res.returncode
                print("Done.")
                return 0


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
    parser.add_argument("--dry-run", action="store_true", help="Print erase/write actions without modifying flash")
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

        return interactive_menu(chip_info, port, chip, items, tmpdir, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
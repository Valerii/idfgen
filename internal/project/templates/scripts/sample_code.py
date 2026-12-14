#!/usr/bin/env python3
"""Copy an ESP-IDF example project into the workspace with an arrow-key selector."""

import argparse
import os
import re
import shutil
import subprocess
import sys
import termios
import tty

# Files/dirs that belong to the idfgen project wrapper rather than an ESP-IDF example.
PROTECTED_PROJECT_ENTRIES = {
    ".git",
    ".devcontainer",
    ".vscode",
    ".esp-dev.env",
    "Makefile",
    "README.md",
    "wokwi.toml",
    "diagram.json",
    "scripts",
}

SAMPLE_README_DEST = "SAMPLE_README.md"


def discover_samples(examples_root: str) -> list[str]:
    found: list[str] = []
    for root, dirs, _ in os.walk(examples_root):
        if "main" in dirs:
            rel = os.path.relpath(root, examples_root).replace(os.sep, "/")
            if rel and rel != ".":
                found.append(rel)
            dirs[:] = [d for d in dirs if d != "main"]
    found.sort(key=str.lower)
    return found


def read_key_from_tty(tty_fd: int) -> str:
    """Read a single keypress or escape sequence (such as Up/Down arrows) from the tty."""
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
        return b1.decode("utf-8", errors="ignore")
    finally:
        termios.tcsetattr(tty_fd, termios.TCSADRAIN, old)


def prompt_line(tty_fd: int, label: str) -> str:
    err_fd = sys.stderr.fileno()
    os.write(err_fd, label.encode("utf-8"))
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


def pick_sample(examples_root: str) -> str | None:
    all_samples = discover_samples(examples_root)
    if not all_samples:
        return None

    cats: list[str] = []
    cat_map: dict[str, list[str]] = {}
    for item in all_samples:
        cat = item.split("/", 1)[0]
        if cat not in cat_map:
            cat_map[cat] = []
            cats.append(cat)
        cat_map[cat].append(item)

    page_size = 10
    mode = "categories"
    cur_cat = ""
    search_query = ""
    cursor = 0
    err = sys.stderr

    with open("/dev/tty", "rb+", buffering=0) as tty_f:
        tty_fd = tty_f.fileno()
        while True:
            os.write(err.fileno(), b"\033[2J\033[H")
            err.write(f"ESP-IDF Sample Selector ({examples_root})\n")

            if mode == "categories":
                items = cats
                total = len(items)
                cursor = max(0, min(cursor, total - 1))
                page = cursor // page_size
                max_page = max(0, (total - 1) // page_size)
                start = page * page_size
                end = min(start + page_size, total)

                err.write(
                    f"Categories ({total} groups, {len(all_samples)} samples) "
                    f"— Page {page + 1}/{max_page + 1}:\n"
                )
                for i in range(start, end):
                    c = items[i]
                    marker = "> " if i == cursor else "  "
                    line = f"{marker}{c:<24} ({len(cat_map[c])} samples)"
                    if i == cursor:
                        err.write(f"\033[36m{line}\033[0m\n")
                    else:
                        err.write(f"{line}\n")
                err.write(
                    "Keys: [Up/Down or j/k] move | [Enter] open category | "
                    "[/] search | [t]ype path | [q] quit\n"
                )
                err.flush()

                key = read_key_from_tty(tty_fd)
                if key in ("q", "Q", "\x03", "\x04"):
                    return None
                if key in ("UP", "k", "K"):
                    cursor = (cursor - 1) % total
                elif key in ("DOWN", "j", "J"):
                    cursor = (cursor + 1) % total
                elif key == "ENTER":
                    cur_cat = items[cursor]
                    search_query = ""
                    mode = "samples"
                    cursor = 0
                elif key == "/":
                    search_query = prompt_line(tty_fd, "Search keyword: ")
                    mode = "search"
                    cursor = 0
                elif key in ("t", "T"):
                    p_in = prompt_line(tty_fd, "Sample path (e.g. get-started/blink): ")
                    if os.path.isdir(os.path.join(examples_root, p_in, "main")):
                        return p_in
                    err.write(f"Not found: {p_in} (press any key)\n")
                    err.flush()
                    read_key_from_tty(tty_fd)
            else:
                q_lc = search_query.lower()
                base_list = cat_map.get(cur_cat, []) if mode == "samples" else all_samples
                filtered = [x for x in base_list if not q_lc or q_lc in x.lower()]
                total = len(filtered)

                if total == 0:
                    err.write(f"No samples matched '{search_query}'.\n")
                    err.write("Keys: [Esc/b] back to list | [/] new search | [q] quit\n")
                    err.flush()
                    key = read_key_from_tty(tty_fd)
                    if key in ("q", "Q", "\x03", "\x04"):
                        return None
                    if key == "/":
                        search_query = prompt_line(tty_fd, "Search keyword: ")
                        cursor = 0
                    else:
                        mode = "categories"
                        cursor = 0
                    continue

                cursor = max(0, min(cursor, total - 1))
                page = cursor // page_size
                max_page = max(0, (total - 1) // page_size)
                start = page * page_size
                end = min(start + page_size, total)

                if mode == "samples":
                    err.write(
                        f"Category: {cur_cat} ({total} samples) "
                        f"— Page {page + 1}/{max_page + 1}\n"
                    )
                else:
                    err.write(
                        f"Search: '{search_query}' ({total} matches) "
                        f"— Page {page + 1}/{max_page + 1}\n"
                    )
                for i in range(start, end):
                    marker = "> " if i == cursor else "  "
                    line = f"{marker}{filtered[i]}"
                    if i == cursor:
                        err.write(f"\033[36m{line}\033[0m\n")
                    else:
                        err.write(f"{line}\n")
                err.write(
                    "Keys: [Up/Down or j/k] switch example | [Enter] select | "
                    "[/] filter | [Esc/b] categories | [q] quit\n"
                )
                err.flush()

                key = read_key_from_tty(tty_fd)
                if key in ("q", "Q", "\x03", "\x04"):
                    return None
                if key in ("UP", "k", "K"):
                    cursor = (cursor - 1) % total
                elif key in ("DOWN", "j", "J"):
                    cursor = (cursor + 1) % total
                elif key == "ENTER":
                    return filtered[cursor]
                elif key == "/":
                    search_query = prompt_line(tty_fd, "Filter keyword: ")
                    cursor = 0
                elif key in ("ESC", "b", "B"):
                    mode = "categories"
                    search_query = ""
                    cursor = 0


def normalize_sample(raw: str) -> str:
    s = raw.strip().strip("/")
    if s.startswith("examples/"):
        s = s[len("examples/") :]
    return s.strip("/")


def read_project_name(project_dir: str) -> str | None:
    cmake_path = os.path.join(project_dir, "CMakeLists.txt")
    if not os.path.isfile(cmake_path):
        return None
    with open(cmake_path, "r", encoding="utf-8") as f:
        m = re.search(r"(?m)^project\(([^\s\)]+)\)", f.read())
    return m.group(1) if m else None


def read_target_from_env(project_dir: str) -> str | None:
    env_path = os.path.join(project_dir, ".esp-dev.env")
    if not os.path.isfile(env_path):
        return None
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("ESP_TARGET="):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                if val:
                    return val
    return None


def sync_root_cmake(src_cmake_path: str, dst_cmake_path: str, project_name: str | None) -> None:
    with open(src_cmake_path, "r", encoding="utf-8") as f:
        content = f.read()
    if project_name:
        content = re.sub(
            r"(?m)^project\([^\s\)]+\)",
            f"project({project_name})",
            content,
            count=1,
        )
    with open(dst_cmake_path, "w", encoding="utf-8") as f:
        f.write(content)


def find_sample_readme(src_dir: str) -> str | None:
    for candidate in ("README.md", "readme.md", "README.rst"):
        p = os.path.join(src_dir, candidate)
        if os.path.isfile(p):
            return p
    return None


def copy_sample_readme(src_readme: str, sample_rel: str, project_dir: str) -> str:
    dst_readme = os.path.join(project_dir, SAMPLE_README_DEST)
    with open(src_readme, "r", encoding="utf-8", errors="replace") as f:
        body = f.read().lstrip("\n")
    header = f"<!-- Source: ESP-IDF example '{sample_rel}' ({os.path.basename(src_readme)}) -->\n\n"
    with open(dst_readme, "w", encoding="utf-8") as f:
        f.write(header + body)
    return SAMPLE_README_DEST


def copy_sample(sample_rel: str, examples_root: str, project_dir: str) -> int:
    src_dir = os.path.join(examples_root, sample_rel)
    src_main = os.path.join(src_dir, "main")
    if not os.path.isdir(src_main):
        sys.stderr.write(f"Error: sample not found at {src_main}\n")
        return 1

    project_name = read_project_name(project_dir)

    # Replace main/ cleanly.
    dst_main = os.path.join(project_dir, "main")
    print(f"Copying main/ from '{sample_rel}' into {dst_main} ...")
    if os.path.exists(dst_main):
        shutil.rmtree(dst_main)
    shutil.copytree(src_main, dst_main)

    # Sync root files and subdirectories from the example (including .csv, CMakeLists.txt,
    # Kconfig*, extra components, etc.), while preserving idfgen wrapper files/folders.
    copied_items: list[str] = ["main/"]
    src_readme = find_sample_readme(src_dir)
    if src_readme:
        copied_items.append(copy_sample_readme(src_readme, sample_rel, project_dir))

    for entry in sorted(os.listdir(src_dir)):
        if entry in ("main", "build", "sdkconfig", "sdkconfig.old", "README.md", "readme.md", "README.rst"):
            continue
        if entry in PROTECTED_PROJECT_ENTRIES:
            continue

        src_entry = os.path.join(src_dir, entry)
        dst_entry = os.path.join(project_dir, entry)

        if entry == "CMakeLists.txt" and os.path.isfile(src_entry):
            sync_root_cmake(src_entry, dst_entry, project_name)
            copied_items.append("CMakeLists.txt")
        elif os.path.isdir(src_entry):
            if os.path.exists(dst_entry):
                shutil.rmtree(dst_entry)
            shutil.copytree(src_entry, dst_entry)
            copied_items.append(f"{entry}/")
        elif os.path.isfile(src_entry):
            shutil.copy2(src_entry, dst_entry)
            copied_items.append(entry)

    target = read_target_from_env(project_dir)
    if target and shutil.which("idf.py"):
        print(f"Aligning ESP-IDF target to '{target}' ...")
        res = subprocess.run(["idf.py", "set-target", target], cwd=project_dir, check=False)
        if res.returncode != 0:
            return res.returncode

    print(f"Done. Synced '{sample_rel}' ({', '.join(copied_items)}).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy an ESP-IDF sample into the project.")
    parser.add_argument("sample", nargs="?", default="", help="Sample path under examples/")
    parser.add_argument(
        "--idf-path",
        default=os.environ.get("IDF_PATH", "/opt/esp/idf"),
        help="Path to ESP-IDF root",
    )
    parser.add_argument(
        "--project-dir",
        default=".",
        help="Target project directory",
    )
    args = parser.parse_args()

    idf_path = args.idf_path
    examples_root = os.path.join(idf_path, "examples")
    if not os.path.isdir(examples_root):
        sys.stderr.write(
            f"Error: ESP-IDF examples not found at {examples_root}. "
            f"Run inside the ESP-IDF Dev Container or pass --idf-path.\n"
        )
        return 1

    sample = normalize_sample(args.sample)
    if not sample:
        if not sys.stdin.isatty() and not os.path.exists("/dev/tty"):
            sys.stderr.write("Usage: sample_code.py <sample_path> (e.g. get-started/blink)\n")
            return 1
        try:
            picked = pick_sample(examples_root)
        except KeyboardInterrupt:
            return 1
        if not picked:
            sys.stderr.write("Cancelled.\n")
            return 1
        sample = normalize_sample(picked)

    return copy_sample(sample, examples_root, os.path.abspath(args.project_dir))


if __name__ == "__main__":
    raise SystemExit(main())

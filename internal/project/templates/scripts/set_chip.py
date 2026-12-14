#!/usr/bin/env python3
"""Switch this project to another ESP chip (sdkconfig, .esp-dev.env, diagram.json)."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import termios
import tty

# Rendered by idfgen from internal/project/chips.go. "board" is empty without Wokwi support.
CHIPS = {{.ChipsJSON}}

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(PROJECT, ".esp-dev.env")
DIAGRAM_FILE = os.path.join(PROJECT, "diagram.json")
TARGET_LINE = re.compile(r"(?m)^ESP_TARGET=(.*)$")


def select(chips, current):
    """Arrow-key menu. Returns a chip name, or None if cancelled."""
    names = list(chips)
    cur = names.index(current) if current in names else 0

    def draw():
        for i, name in enumerate(names):
            label = name + ("  (current)" if name == current else "")
            line = f"\033[36m> {label}\033[0m" if i == cur else f"  {label}"
            sys.stdout.write(f"\r\033[K{line}\n")
        sys.stdout.flush()

    print("Target chip  (up/down, Enter, q to quit)")
    draw()
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    while True:
        try:
            tty.setcbreak(fd)
            key = os.read(fd, 3)
        except KeyboardInterrupt:
            return None
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        if key in (b"\x1b[A", b"\x1bOA", b"k"):
            cur = (cur - 1) % len(names)
        elif key in (b"\x1b[B", b"\x1bOB", b"j"):
            cur = (cur + 1) % len(names)
        elif key in (b"\r", b"\n"):
            return names[cur]
        elif key in (b"q", b"\x04"):
            return None
        sys.stdout.write(f"\033[{len(names)}A")
        draw()


def switch_diagram(diagram, old, new):
    """Swap the board and serial pins, keeping parts and wires the user added."""
    mcus = [p for p in diagram.get("parts", []) if p.get("id") == "esp"]
    if not mcus:
        raise ValueError('diagram.json has no part with id "esp"')
    for part in mcus:
        part["type"] = new["board"]

    pins = {f"esp:{old['tx']}": f"esp:{new['tx']}", f"esp:{old['rx']}": f"esp:{new['rx']}"}
    warnings = []
    for wire in diagram.get("connections", []):
        serial = any(str(end).startswith("$serialMonitor:") for end in wire[:2])
        for i, end in enumerate(wire[:2]):
            if not str(end).startswith("esp:"):
                continue
            if serial:
                wire[i] = pins.get(end, end)
            else:
                warnings.append(f"check wire {wire[0]} - {wire[1]}: pins differ between boards")
    return warnings


def fail(message):
    sys.exit(f"Error: {message}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chip", nargs="?", help="for example esp32c3; omit for a menu")
    args = parser.parse_args()

    try:
        with open(ENV_FILE, encoding="utf-8") as f:
            env = f.read()
    except OSError as e:
        fail(e)
    match = TARGET_LINE.search(env)
    if not match:
        fail("no ESP_TARGET line in .esp-dev.env")
    current = match.group(1).strip()

    wokwi = os.path.isfile(DIAGRAM_FILE)
    chips = {n: c for n, c in CHIPS.items() if c["board"] or not wokwi}

    chip = args.chip
    if not chip:
        if not sys.stdin.isatty():
            fail("usage: set_chip.py <chip>")
        chip = select(chips, current)
        if not chip:
            sys.exit("Cancelled.")
    if chip not in chips:
        fail(f"unsupported chip '{chip}'. Choose from: {' '.join(chips)}")

    # Prepare the diagram first, so a broken diagram.json changes nothing.
    diagram, warnings = None, []
    if wokwi and chip != current:
        try:
            with open(DIAGRAM_FILE, encoding="utf-8") as f:
                diagram = json.load(f)
            warnings = switch_diagram(diagram, CHIPS[current], CHIPS[chip])
        except (OSError, ValueError, KeyError) as e:
            fail(f"cannot update diagram.json: {e}")

    # Run this before editing files: if it fails, the project stays on the old chip.
    if shutil.which("idf.py"):
        clean_env = {k: v for k, v in os.environ.items() if k != "IDF_TARGET"}
        if subprocess.run(["idf.py", "set-target", chip], cwd=PROJECT, env=clean_env).returncode:
            fail("idf.py set-target failed; .esp-dev.env and diagram.json are unchanged")
    else:
        print("idf.py not found: the next 'make build' in the container switches sdkconfig.")

    if diagram is not None:
        with open(DIAGRAM_FILE, "w", encoding="utf-8") as f:
            json.dump(diagram, f, indent=2)
            f.write("\n")
    with open(ENV_FILE, "w", encoding="utf-8") as f:
        f.write(TARGET_LINE.sub(f"ESP_TARGET={chip}", env))

    for warning in warnings:
        print("warning:", warning)
    print(f"Chip is now {chip}. Next: make build")


if __name__ == "__main__":
    main()

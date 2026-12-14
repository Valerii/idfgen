# idfgen

`idfgen` creates ESP-IDF projects for VS Code Dev Containers on macOS. You choose the project name, the chip and whether to add Wokwi simulation.

- [Install](#install-macos)
- [Create a project](#create-a-project)
- [CLI reference](#cli-reference)
- [Work in a project](#work-in-a-project)
- [Simulate with Wokwi](#simulate-with-wokwi)
- [Debug with breakpoints](#debug-with-breakpoints)
- [Troubleshooting](#troubleshooting)

---

## Install (macOS)

You need [Homebrew](https://brew.sh) and Git. Run these in the macOS Terminal:

```bash
git clone https://github.com/Valerii/idfgen.git
cd idfgen
make setup              # tools + idfgen
make install-openocd    # optional: breakpoint debugging on a real board
source ~/.zshrc
```

`make setup` installs whatever is missing of Go, `esptool`, Docker Desktop, VS Code and the Dev Containers extension. It then builds `idfgen` and adds Go's bin folder to your `PATH` in `~/.zshrc`.

Start Docker Desktop once and accept its prompts.

Check the installation:

```bash
idfgen chips
```

| Command (in the `idfgen` folder) | What it does |
|---|---|
| `make setup` | Tools and `idfgen` |
| `make install` | Only `idfgen` (needs Go 1.22 or newer) |
| `make install-openocd` | Only OpenOCD |
| `make test` | Run the tests |
| `make uninstall` | Remove the `idfgen` binary |

**Update:** `git pull && make install`. Templates are built into the binary, so reinstall after every change. Existing projects are not updated.

**Linux:** use `make install`, then add `$(go env GOPATH)/bin` to your `PATH`. The other steps in this guide assume macOS.

---

## Create a project

```bash
cd ~/projects
idfgen new
```

Answer the questions with the arrow keys and Enter:

1. Project name
2. Target chip
3. Add Wokwi simulation? (skipped for chips Wokwi cannot simulate)
4. ESP-IDF version (press Enter for the default)
5. Confirm

Then open the project:

```bash
open -a "Visual Studio Code" blink
```

In VS Code, press `F1` and run **Dev Containers: Reopen in Container**. The first time takes a while, because it downloads the ESP-IDF image.

In the VS Code terminal:

```bash
make build
```

---

## CLI reference

| Command | What it does |
|---|---|
| `idfgen` | Menu |
| `idfgen new [name]` | Create a project; asks for anything not given |
| `idfgen set-chip [chip]` | Change the chip of a project from the Mac |
| `idfgen chips` | List chips and their Wokwi boards |
| `idfgen help` | Show usage |

### Flags for `new`

| Flag | Default | Meaning |
|---|---|---|
| `--chip` | `esp32s3` | Target chip |
| `--wokwi` | off | Add Wokwi simulation (`--wokwi=false` to say no) |
| `--idf-version` | `release-v6.1` | Tag of the `espressif/idf` Docker image |
| `--dir` | `./<name>` | Output folder; must be empty or contain only `.git` |

A name must start with a letter and use only letters, digits, `_` or `-`.

To skip all questions, give a name, `--chip` and `--wokwi`:

```bash
idfgen new blink --chip esp32c3 --wokwi
idfgen new sensor --chip esp32 --wokwi=false
```

### `set-chip`

```bash
idfgen set-chip                          # asks folder and chip
idfgen set-chip esp32c6 --dir blink      # no questions
```

### Chips

`esp32`, `esp32s2`, `esp32s3`, `esp32c2`, `esp32c3`, `esp32c5`, `esp32c6`, `esp32c61`, `esp32h2`, `esp32p4`

Wokwi does not simulate `esp32c2`.

---

## Work in a project

"Container" means the VS Code terminal inside the dev container. "Mac" means the macOS Terminal, in the project folder.

| Task | Where | Command |
|---|---|---|
| Build | Container | `make build` |
| Switch chip | Container | `setchip` (menu) or `setchip esp32c3` |
| Start the serial bridge | Mac | `make bridge` |
| Flash through the bridge | Container | `make flash` |
| Serial monitor | Container | `make monitor` (quit with `Ctrl+]`) |
| Build, flash and monitor | Container | `make all` |
| Load an ESP-IDF example | Container | `make sample-code` |
| Debug logging on, off, status | Container | `make debug-on`, `make debug-off`, `make debug-status` |
| Clean | Container | `make clean` |
| List targets | Either | `make help` |

**Flashing a real board:** Docker on macOS cannot reach USB, so keep `make bridge` running on the Mac while you use `make flash` or `make monitor`. Use the board's **UART** socket for this.

**After switching chips:** run `make build` again.

**Examples:** `make sample-code SAMPLE=get-started/blink` skips the menu.

> **Warning:** loading an example replaces `main/`, and can replace other files such as `CMakeLists.txt` and `sdkconfig.defaults`. Commit your work first.

---

## Simulate with Wokwi

For projects created with Wokwi. No board or API token is needed.

1. Container: `make build`
2. `F1` -> **Wokwi: Request a New License** (first time only)
3. `F1` -> **Wokwi: Start Simulator**

Run `make build` again after every code or chip change.

`wokwi.toml` points at `build/<name>.elf`. If you rename `project()` in `CMakeLists.txt`, update it too.

---

## Debug with breakpoints

Click left of a line number to set a breakpoint.

### In Wokwi

1. Container: `make build`
2. `F1` -> **Wokwi: Start Simulator and Wait for Debugger**
3. Keep the simulator tab visible beside your code
4. **Run and Debug** -> **Debug in Wokwi** -> `F5`

### On a real board

Needs `make install-openocd` once.

1. Plug into the board's **USB** socket, not **UART**. ESP32, ESP32-S2 and ESP32-C2 need an external JTAG adapter instead.
2. Container: `make build`
3. Mac: `make openocd`, and leave it running. It flashes the build and starts the debug server on port 3334. `make bridge` is not needed.
4. **Run and Debug** -> **Debug on board (OpenOCD on Mac)** -> `F5`

To check the socket, run this on the Mac. You want vendor `12346`; `6790` or `4292` means a UART socket.

```bash
ioreg -p IOUSB -l | grep -E '"USB Product Name"|"idVendor"'
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `zsh: command not found: idfgen` | `source ~/.zshrc`, or open a new terminal. Check with `ls "$(go env GOPATH)/bin"` |
| `<folder> is not empty` | Choose another name or `--dir` |
| `setchip: command not found` | `F1` -> **Dev Containers: Rebuild Container**, then open a new terminal |
| Wokwi: `Could not read file: bootloader/bootloader.bin` | Run `make build` |
| Wokwi debugger times out | Keep the simulator tab visible, then restart the simulator and the debugger |
| `could not find or open device` | Use the **USB** socket and a data cable |
| `Wrong boot mode detected` during `make flash` | Use the **UART** socket, or hold **BOOT**, tap **RESET**, release **BOOT** and retry |
| `couldn't bind gdb to socket` | `make openocd GDB_PORT=3335`, and use the same port in `.vscode/launch.json` |

---

## Developing idfgen

Templates are in `internal/project/templates/`. To add a chip, add one line to `internal/project/chips.go`.
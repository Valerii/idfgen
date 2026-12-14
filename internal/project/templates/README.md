# {{.Name}}

An **ESP-IDF** project (initial chip: `{{.Chip}}`, current chip: see `.esp-dev.env`) developed in **VS Code** inside a **Docker Dev Container** on **macOS** (Apple Silicon `arm64` and Intel `amd64`).

--

## Where Commands Run

* **macOS Host Terminal:** Use for starting/stopping the USB-to-RFC2217 serial bridge (`make bridge`) because macOS Docker VMs cannot passthrough `/dev/cu.*` serial devices directly into the container.
* **VS Code Dev Container Terminal (`root@...:/workspaces/...`):** Use for building, flashing, and monitoring (`make build`, `make flash`, `make monitor`, `make add-dep`, `make remove-dep`, `make all`).
* **VS Code Command Palette (`Cmd+Shift+P` / `F1`):** Use for opening, reopening locally, or rebuilding the Dev Container.

---

## Step-by-Step Commands & Where to Run Them

### 1. Open the Project in the Dev Container
* **Where:** **VS Code Command Palette** (`Cmd+Shift+P` or `F1`) or bottom-left status indicator
* **Action / Command:** Run **Dev Containers: Reopen in Container**.
* **Check:** The bottom-left status bar shows `Dev Container: {{.Name}} (ESP-IDF)`.

### 2. Change the Target Chip
* **Where:** **macOS Host Terminal**, in the project folder
* **Command:** `idfgen set-chip esp32c3` (updates `.esp-dev.env` and `diagram.json`; the next `make build` switches `sdkconfig`)

### 3. Start the macOS Serial Bridge (USB Workaround)
Because Docker on macOS runs inside a Linux VM, `/dev/cu.*` ports are bridged over TCP (`host.docker.internal:4000`) via `esp_rfc2217_server`:

* **Where:** **macOS Host Terminal** (keep this terminal open while flashing/monitoring)
* **One-time prerequisite (on macOS host):**
  ```bash
  pip3 install esptool
  ```
* **Command:**
  ```bash
  make bridge
  ```
  *(Auto-detects `/dev/cu.usbmodem*` / `/dev/cu.usbserial*`—such as `/dev/cu.usbmodem5C940502191`—checks for busy port locks, and starts `esp_rfc2217_server` on `RFC2217_PORT` from `.esp-dev.env`.)*
* **Check:** Terminal prints that RFC2217 is listening on port `4000` without `[Errno 16] Resource busy`.

### 4. Build, Flash, and Monitor
* **Where:** **VS Code Dev Container Terminal**
* **Commands:**
  ```bash
  make build      # Build firmware only
  make flash      # Flash firmware over RFC2217
  make monitor    # Open serial monitor over RFC2217
  make all        # Build, flash, and monitor in one run
  make clean      # Run idf.py fullclean
  ```
* **Check:** `esptool` detects your chip (`ESP32`, `ESP32-S3`, etc.), writes the binaries, and the monitor displays logs.

### 5. Add or Remove Component Dependencies
* **Where:** **VS Code Dev Container Terminal**
* **Commands:**
  ```bash
  make add-dep "esp-idf-lib/sht3x^1.0.9"
  make remove-dep sht3x
  ```

### 6. Stop the Bridge & Close / Stop the Dev Container
* **Where:** **macOS Host Terminal** (to stop the bridge)
  * **Command:** Press `Ctrl+C` in the terminal running `make bridge`.
  * **Check:** `lsof /dev/cu.*` shows no process holding your board's port.
* **Where:** **VS Code Command Palette** (`Cmd+Shift+P` or `F1`) (to return to local macOS editing)
  * **Action:** Run **Dev Containers: Reopen Folder Locally**.
  * **Check:** Bottom-left status indicator no longer shows `Dev Container: ...`.
* **Where:** **VS Code Remote Explorer** or **macOS Host Terminal** (to stop the background container)
  * **VS Code:** Open **Remote Explorer** -> select **Dev Containers** -> right-click **{{.Name}} (ESP-IDF)** -> **Stop Container**.
  * **macOS Terminal:**
    ```bash
    docker ps
    docker stop <container_name_or_id>
    ```
  * **Check:** `docker ps` no longer lists the container.

---

## Quick Reference Table

| Task | Where to Run | Command / Action |
| :--- | :--- | :--- |
| Enter Dev Container | VS Code (`Cmd+Shift+P`) | **Dev Containers: Reopen in Container** |
| Change chip | macOS Host Terminal | `idfgen set-chip <chip>` |
| Bridge macOS serial port | macOS Host Terminal | `make bridge` |
| Build + Flash + Monitor | Dev Container Terminal | `make all` |
| Clean build artifacts | Dev Container Terminal | `make clean` |
| Add component dependency | Dev Container Terminal | `make add-dep "<pkg>"` |
| Remove component dependency | Dev Container Terminal | `make remove-dep <pkg>` |
| Stop serial bridge | macOS Host Terminal | `Ctrl+C` |
| Exit Dev Container view | VS Code (`Cmd+Shift+P`) | **Dev Containers: Reopen Folder Locally** |
| Stop running container | VS Code / macOS Terminal | **Stop Container** or `docker stop <id>` |

---

## Wokwi Simulation

No API token is needed: the simulator runs from the VS Code UI.

> **Run `make build` before starting the simulator.** Wokwi runs the built firmware, and creating the dev container does not build it. Without a build you get:
> `Wokwi: failed to load firmware build/flasher_args.json: Error: Could not read file: bootloader/bootloader.bin`
>
> Run `make build` again after every code or chip change, or the simulator runs the old firmware.

1. Build in the container terminal: `make build`
2. First time only: `F1` -> **Wokwi: Request a New License**
3. `F1` -> **Wokwi: Start Simulator**

`wokwi.toml` points at `build/{{.Name}}.elf`. If you rename `project()` in `CMakeLists.txt`, update it too.

---

## Debugging with Breakpoints

Work in VS Code **inside the dev container**. Set a breakpoint by clicking left of a line number in `main/main.c`.

### In the Wokwi simulator (no board needed)

1. `make build`
2. `F1` -> **Wokwi: Start Simulator and Wait for Debugger** (keep the simulator tab visible)
3. **Run and Debug** view -> **Debug in Wokwi** -> `F5`

### On a real board (JTAG)

Docker on macOS cannot reach USB, so OpenOCD runs on the Mac and GDB in the container connects to it on port 3334.

#### One-time setup

1. **Install OpenOCD** (Mac, in the `idfgen` source folder): `make install-openocd`. Homebrew's `open-ocd` is not the same build.
2. **Use the right USB socket.** ESP32-S3, C3, C5, C6, C61, H2 and P4 have built-in USB-JTAG. On a board with two sockets, use the one labelled **USB**, not **UART** / **COM**. One cable is enough.
3. **Check it** (Mac):
   ```bash
   ioreg -p IOUSB -l | grep -E '"USB Product Name"|"idVendor"'
   ```
   | Output | Meaning |
   |---|---|
   | `USB JTAG_serial debug unit`, `12346` | Correct socket |
   | `6790` or `4292` | UART chip, no JTAG: use the other socket |
   | Nothing | Try another cable (some only charge) |

ESP32, S2 and C2 have no built-in USB-JTAG. Wire an external adapter and name its config, for example `make openocd OPENOCD_BOARD=board/esp32-wrover-kit-3.3v.cfg`.

#### Every debug session

1. **Container:** `make build`
2. **Mac, project folder:** `make openocd` and leave it running. It stops any old OpenOCD, frees port 3334, flashes the build and starts the debug server. Wait for `Verify OK`.
3. **Container:** set a breakpoint (for example inside the `while` loop in `main/main.c`).
4. **Run and Debug** view -> **Debug on board (OpenOCD on Mac)** -> `F5`

After changing code: stop the debugger, `make build`, press `Ctrl+C` on the Mac, `make openocd`, then `F5`.

`make bridge` and `make flash` are not needed for debugging.

| Option | Effect |
|---|---|
| `make openocd FLASH=0` | Start the debug server without flashing |
| `make openocd GDB_PORT=3335` | Use another port (change `miDebuggerServerAddress` in `.vscode/launch.json` too) |

#### Serial logs while debugging

On the Mac: `screen /dev/cu.usbmodem* 115200` (quit with `Ctrl+A`, `K`, `y`). Output pauses while the program is stopped at a breakpoint.

#### Troubleshooting

| Problem | Fix |
|---|---|
| `esp_usb_jtag: could not find or open device` | Wrong socket or charge-only cable; run the check above |
| `couldn't bind gdb to socket on port ...` | `lsof -nP -iTCP:3334 -sTCP:LISTEN` shows who holds it. For VS Code, stop forwarding it in the **Ports** panel |
| `Wrong boot mode detected` from `make flash` | Use `make openocd` instead, or hold **BOOT**, tap **RESET**, release **BOOT** before flashing |
| OpenOCD still cannot connect | Hold **BOOT**, tap **RESET**, release **BOOT**, then `make openocd` |
| JTAG stops working after your code runs | Do not use GPIO19/20 or USB device mode (TinyUSB) on the S3; they take over the JTAG pins |
| Variables show as optimized out | `sdkconfig` needs `CONFIG_COMPILER_OPTIMIZATION_DEBUG=y` (`idf.py menuconfig` -> Compiler options) |



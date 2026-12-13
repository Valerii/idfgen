# {{.Name}}

An **ESP-IDF** project (initial chip: `{{.Chip}}`, current chip: see `.esp-dev.env`) developed in **VS Code** inside a **Docker Dev Container** on **macOS** (Apple Silicon `arm64` and Intel `amd64`).

---

## Where Commands Run

* **macOS Host Terminal:** Use for starting/stopping the USB-to-RFC2217 serial bridge (`make bridge`) because macOS Docker VMs cannot passthrough `/dev/cu.*` serial devices directly into the container.
* **VS Code Dev Container Terminal (`root@...:/workspaces/...`):** Use for {{if not .Wokwi}}selecting the chip target (`make target`), {{end}}building, flashing, and monitoring (`make build`, `make flash`, `make monitor`, `make all`).
* **VS Code Command Palette (`Cmd+Shift+P` / `F1`):** Use for opening, reopening locally, or rebuilding the Dev Container.

---

## Step-by-Step Commands & Where to Run Them

### 1. Open the Project in the Dev Container
* **Where:** **VS Code Command Palette** (`Cmd+Shift+P` or `F1`) or bottom-left status indicator
* **Action / Command:** Run **Dev Containers: Reopen in Container**.
* **Check:** The bottom-left status bar shows `Dev Container: {{.Name}} (ESP-IDF)`.

{{if .Wokwi -}}
### 2. Change the Target Chip
* **Where:** **macOS Host Terminal**, in the project folder
* **Command:** `idfgen set-chip esp32c3` (updates `.esp-dev.env` and `diagram.json`; the next `make build` switches `sdkconfig`)

{{else -}}
### 2. Select & Save the Target Chip (e.g., `esp32s3`)
* **Where:** **VS Code Dev Container Terminal**
* **Command:**
  ```bash
  make target
  ```
  *(Or pass the chip directly: `make target CHIP=esp32s3`.)*
* **Check:** `.esp-dev.env` is updated with `ESP_TARGET=...` and `sdkconfig` matches your chip.

{{end -}}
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

### 5. Stop the Bridge & Close / Stop the Dev Container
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
{{if .Wokwi}}| Change chip | macOS Host Terminal | `idfgen set-chip <chip>` |{{else}}| Choose & save chip | Dev Container Terminal | `make target` or `make target CHIP=esp32s3` |{{end}}
| Bridge macOS serial port | macOS Host Terminal | `make bridge` |
| Build + Flash + Monitor | Dev Container Terminal | `make all` |
| Clean build artifacts | Dev Container Terminal | `make clean` |
| Stop serial bridge | macOS Host Terminal | `Ctrl+C` |
| Exit Dev Container view | VS Code (`Cmd+Shift+P`) | **Dev Containers: Reopen Folder Locally** |
| Stop running container | VS Code / macOS Terminal | **Stop Container** or `docker stop <id>` |
{{- if .Wokwi}}

---

## Wokwi Simulation

No API token is needed: the simulator runs from the VS Code UI.

1. Build in the container terminal: `make build`
2. First time only: `F1` -> **Wokwi: Request a New License**
3. `F1` -> **Wokwi: Start Simulator**
4. Optional: `make sim-monitor` attaches a serial monitor in the terminal.

`wokwi.toml` points at `build/{{.Name}}.elf`. If you rename `project()` in `CMakeLists.txt`, update it too.
{{- end}}

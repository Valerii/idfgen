# idfgen

Generates ESP-IDF projects for VS Code Dev Containers on macOS, based on
[esp-idf-template](https://github.com/Valerii/esp-idf-template).

## Install (macOS)

## Prerequisites

To install `idfgen` and work with the generated ESP-IDF Dev Container projects on macOS (or Linux), you need:

* **Homebrew:** Required to install and upgrade `idfgen` (`brew install valerii/tap/idfgen` or your tap).
* **Docker:** Required to build and run the ESP-IDF Dev Container (`espressif/idf` image). Use Docker Desktop or OrbStack on macOS, or Docker Engine on Linux, and ensure the Docker daemon is running before opening the Dev Container.
* **Visual Studio Code:** Required to open the project inside the Dev Container, with the **Dev Containers** extension (`ms-vscode-remote.remote-containers`) installed.
* **Optional tools:**
  * `esptool` on the macOS host (`pip3 install esptool` / `uv tool install esptool`) when bridging serial ports over RFC2217 (`make bridge`).
  * **Wokwi** (`Wokwi.wokwi-vscode` extension and/or Wokwi CLI token) if you generate projects with Wokwi simulation enabled.

Requires [Homebrew](https://brew.sh). From this folder:

```bash
make setup      # tools + idfgen
make install    # only idfgen, if Go is already installed
```

## Use

```bash
idfgen                                         # menu
idfgen new                                     # asks name, chip, Wokwi, version
idfgen set-chip                                # asks project folder and chip

# the same without questions
idfgen new blink --chip esp32c3 --wokwi
idfgen set-chip esp32s3 --dir blink
idfgen chips
```

Templates are embedded in the binary, from `internal/project/templates/`.
To add a chip, add one line to `internal/project/chips.go`.

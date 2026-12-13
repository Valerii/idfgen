# idfgen

Generates ESP-IDF projects for VS Code Dev Containers on macOS, based on
[esp-idf-template](https://github.com/Valerii/esp-idf-template).

## Install (macOS)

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

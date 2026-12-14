SHELL := /bin/bash
.DEFAULT_GOAL := help

ZSHRC ?= $(HOME)/.zshrc
VSCODE_APP := /Applications/Visual Studio Code.app
# Espressif's OpenOCD (for JTAG debugging on real boards)
OPENOCD_VERSION ?= 0.12.0-esp32-20260831
OPENOCD_HOME    ?= $(HOME)/.espressif
OPENOCD_ARCH    = $(if $(filter arm64,$(shell uname -m)),arm64-,)
# Where "go install" puts binaries. Evaluated inside recipes, after Go

# Where "go install" puts binaries. Evaluated inside recipes, after Go exists.
BIN_DIR = $$(d="$$(go env GOBIN)"; echo "$${d:-$$(go env GOPATH)/bin}")

.PHONY: help setup deps install install-openocd path test uninstall check-brew

help:
	@echo "make setup      Install everything: tools + idfgen (start here)"
	@echo "make deps       Go, esptool, Docker Desktop, VS Code, Dev Containers extension"
	@echo "make install-openocd  Only OpenOCD, for debugging on a real board"
	@echo "make install    Build idfgen and add it to your PATH"
	@echo "make test       Run tests"
	@echo "make uninstall  Remove the idfgen binary"

setup: deps install
	@echo ""
	@echo "Done. Open a new terminal (or run: source $(ZSHRC)), then: idfgen"
	@echo "Start Docker Desktop once and accept its prompts before opening a project."

check-brew:
	@[ "$$(uname)" = Darwin ] || { echo "make deps supports macOS only; use make install."; exit 1; }
	@command -v brew >/dev/null || { echo "Homebrew is required. Install it from https://brew.sh, then run make again."; exit 1; }

# Each tool is skipped if it is already there, however it was installed.
deps: check-brew
	@command -v go >/dev/null || brew install go
	@command -v esp_rfc2217_server >/dev/null || command -v esp_rfc2217_server.py >/dev/null || brew install esptool
	@[ -d /Applications/Docker.app ] || command -v docker >/dev/null || brew install --cask docker-desktop
	@[ -d "$(VSCODE_APP)" ] || command -v code >/dev/null || brew install --cask visual-studio-code
	@code="$$(command -v code || echo "$(VSCODE_APP)/Contents/Resources/app/bin/code")"; \
	"$$code" --install-extension ms-vscode-remote.remote-containers

install-openocd:
	@if [ -x "$(OPENOCD_HOME)/openocd-esp32/bin/openocd" ]; then \
	  echo "OpenOCD already in $(OPENOCD_HOME)/openocd-esp32"; \
	else \
	  set -e; mkdir -p "$(OPENOCD_HOME)"; tmp="$$(mktemp)"; \
	  curl -fL -o "$$tmp" "https://github.com/espressif/openocd-esp32/releases/download/v$(OPENOCD_VERSION)/openocd-esp32-macos-$(OPENOCD_ARCH)$(OPENOCD_VERSION).tar.gz"; \
	  tar -xzf "$$tmp" -C "$(OPENOCD_HOME)"; rm -f "$$tmp"; \
	  echo "Installed OpenOCD in $(OPENOCD_HOME)/openocd-esp32"; \
	fi


install:
	@command -v go >/dev/null || { echo "Go is missing. Run: make setup"; exit 1; }
	go install .
	@$(MAKE) --no-print-directory path

# Adds the Go bin folder to PATH once.
path:
	@dir="$(BIN_DIR)"; \
	case ":$$PATH:" in \
	  *":$$dir:"*) echo "Installed $$dir/idfgen" ;; \
	  *) line="export PATH=\"\$$PATH:$$dir\""; \
	     grep -qsF "$$line" "$(ZSHRC)" || printf "\n# Go binaries (idfgen)\n%s\n" "$$line" >> "$(ZSHRC)"; \
	     echo "Installed $$dir/idfgen and added $$dir to PATH in $(ZSHRC)."; \
	     echo "Run: source $(ZSHRC)" ;; \
	esac

test:
	go test ./...

uninstall:
	rm -f "$(BIN_DIR)/idfgen"

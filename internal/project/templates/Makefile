SHELL := /bin/bash
.DEFAULT_GOAL := help

CONFIG_FILE ?= .esp-dev.env
-include $(CONFIG_FILE)

ESP_TARGET   ?= {{.Chip}}
RFC2217_PORT ?= 4000
RFC2217_HOST ?= host.docker.internal
IDF_PORT_URI := rfc2217://$(RFC2217_HOST):$(RFC2217_PORT)?ign_set_control

SUPPORTED_CHIPS := {{.ChipList}}

.PHONY: help target sample-code bridge openocd build flash monitor debug-on debug-off debug-status all clean{{if .Wokwi}} sim-monitor{{end}}

help:
	@echo "ESP-IDF Dev Container & macOS Bridge Makefile"
	@echo "  Current config: target=$(ESP_TARGET) | bridge=$(RFC2217_HOST):$(RFC2217_PORT)"
	@echo ""
	@echo "Targets:"
	{{- if not .Wokwi}}
	@echo "  make target [CHIP=esp32s3]  Select chip target (interactive if CHIP omitted) & save to $(CONFIG_FILE)"
{{- end}}
	@echo "  make bridge                 [macOS host] Auto-detect /dev/cu.* port & start esp_rfc2217_server"
	@echo "  make openocd                [macOS host] Flash over JTAG and start the debug server"
	@echo "  make sample-code            [Container] Copy example from $$IDF_PATH/examples/<sample_path> into main/"
	@echo "  make build                  [Container] Build project for $(ESP_TARGET)"
	@echo "  make flash                  [Container] Flash project over $(IDF_PORT_URI)"
	@echo "  make monitor                [Container] Open serial monitor over $(IDF_PORT_URI)"
	@echo "  make all                    [Container] Build, flash, and monitor"
	@echo "  make debug-on               [Container] Enable debug log level via sdkconfig.defaults.debug"
	@echo "  make debug-off              [Container] Disable debug log level and remove sdkconfig.defaults.debug"
	@echo "  make debug-status           [Container] Show whether debug logging is enabled"
	@echo "  make clean                  [Container] Clean build artifacts (idf.py fullclean)"
{{- if .Wokwi}}

# diagram.json depends on the chip too, so idfgen switches both together.
target:
	@echo "This project uses Wokwi. On the macOS host, run: idfgen set-chip <chip>"
	@exit 1
{{- else}}

target:
	@chips=($(SUPPORTED_CHIPS)); \
	chosen="$(CHIP)"; \
	if [ -z "$$chosen" ]; then \
		echo "Current target: $(ESP_TARGET)"; \
		echo "Select ESP chip target:"; \
		idx=1; \
		for c in "$${chips[@]}"; do \
			printf "  %d) %s\n" "$$idx" "$$c"; \
			idx=$$((idx + 1)); \
		done; \
		read -r -p "Enter number or chip name [$(ESP_TARGET)]: " input; \
		input="$${input:-$(ESP_TARGET)}"; \
		if [[ "$$input" =~ ^[0-9]+$$ ]] && (( input >= 1 && input <= $${#chips[@]} )); then \
			chosen="$${chips[$$((input - 1))]}"; \
		else \
			chosen="$$input"; \
		fi; \
	fi; \
	valid=false; \
	for c in "$${chips[@]}"; do \
		if [ "$$c" = "$$chosen" ]; then \
			valid=true; \
			break; \
		fi; \
	done; \
	if [ "$$valid" != true ]; then \
		echo "Error: Unsupported chip '$$chosen'. Supported: $(SUPPORTED_CHIPS)"; \
		exit 1; \
	fi; \
	printf "ESP_TARGET=%s\nRFC2217_PORT=%s\nRFC2217_HOST=%s\n" "$$chosen" "$(RFC2217_PORT)" "$(RFC2217_HOST)" > "$(CONFIG_FILE)"; \
	echo "Saved ESP_TARGET=$$chosen to $(CONFIG_FILE)"; \
	if command -v idf.py >/dev/null 2>&1; then \
		cur_target=""; \
		if [ -f sdkconfig ]; then \
			cur_target=$$(grep -E '^CONFIG_IDF_TARGET=' sdkconfig | cut -d'"' -f2 || true); \
		fi; \
		if [ "$$cur_target" != "$$chosen" ]; then \
			echo "Running: idf.py set-target $$chosen"; \
			idf.py set-target "$$chosen"; \
		fi; \
	fi
{{- end}}

sample-code:
	@python3 scripts/sample_code.py "$(or $(SAMPLE),$(filter-out sample-code,$(MAKECMDGOALS)))"


bridge:
	@candidates=(); \
	for port in /dev/cu.*; do \
		[ -e "$$port" ] || continue; \
		case "$$port" in \
			/dev/cu.Bluetooth-Incoming-Port|/dev/cu.debug-console|/dev/cu.wlan-debug) continue ;; \
			/dev/cu.usbmodem*|/dev/cu.usbserial*|/dev/cu.SLAB_USBtoUART*|/dev/cu.wchusbserial*) candidates+=("$$port") ;; \
		esac; \
	done; \
	if [ $${#candidates[@]} -eq 0 ]; then \
		for port in /dev/cu.*; do \
			[ -e "$$port" ] || continue; \
			case "$$port" in \
				/dev/cu.Bluetooth-Incoming-Port|/dev/cu.debug-console|/dev/cu.wlan-debug) continue ;; \
				*) candidates+=("$$port") ;; \
			esac; \
		done; \
	fi; \
	if [ $${#candidates[@]} -eq 0 ]; then \
		echo "Error: No ESP serial port found under /dev/cu.*"; \
		exit 1; \
	elif [ $${#candidates[@]} -eq 1 ]; then \
		selected="$${candidates[0]}"; \
		echo "Auto-detected port: $$selected"; \
	else \
		echo "Multiple serial ports found:"; \
		idx=1; \
		for p in "$${candidates[@]}"; do \
			printf "  %d) %s\n" "$$idx" "$$p"; \
			idx=$$((idx + 1)); \
		done; \
		read -r -p "Select port number [1]: " choice; \
		choice="$${choice:-1}"; \
		if ! [[ "$$choice" =~ ^[0-9]+$$ ]] || (( choice < 1 || choice > $${#candidates[@]} )); then \
			echo "Invalid selection."; \
			exit 1; \
		fi; \
		selected="$${candidates[$$((choice - 1))]}"; \
	fi; \
	busy_pids=$$(lsof -t "$$selected" 2>/dev/null || true); \
	if [ -n "$$busy_pids" ]; then \
		echo "Warning: $$selected is in use by PID(s): $$(echo "$$busy_pids" | tr '\n' ' ')"; \
		read -r -p "Kill those process(es) and continue? [y/N]: " ans; \
		if [[ "$$ans" =~ ^[Yy]$$ ]]; then \
			kill $$busy_pids; \
			sleep 0.5; \
		else \
			exit 1; \
		fi; \
	fi; \
	srv=""; \
	if command -v esp_rfc2217_server >/dev/null 2>&1; then \
		srv="esp_rfc2217_server"; \
	elif command -v esp_rfc2217_server.py >/dev/null 2>&1; then \
		srv="esp_rfc2217_server.py"; \
	else \
		echo "Error: esp_rfc2217_server not found on macOS host."; \
		exit 1; \
	fi; \
	echo "Starting $$srv on port $(RFC2217_PORT) -> $$selected"; \
	exec "$$srv" -p "$(RFC2217_PORT)" "$$selected"

# Chips with built-in USB-JTAG. ESP32, S2 and C2 need an external adapter:
#   make openocd OPENOCD_BOARD=board/esp32-wrover-kit-3.3v.cfg
OPENOCD_BOARD ?= board/$(ESP_TARGET)-builtin.cfg

# Prefer Espressif's build (installed by idfgen's "make install-openocd")
OPENOCD ?= $(shell p="$(HOME)/.espressif/openocd-esp32/bin/openocd"; [ -x "$$p" ] && echo "$$p" || command -v openocd)

# 3334, not 3333: VS Code forwards the Wokwi debug port (3333) to the Mac.
GDB_PORT ?= 3334

# [macOS host] Free the port, flash the last build over JTAG, serve GDB.
# FLASH=0 starts the server without flashing.
openocd:
	@[ -n "$(OPENOCD)" ] || { echo "openocd not found. Run: make install-openocd  (in the idfgen folder)"; exit 1; }
	@if [ "$(FLASH)" != 0 ] && [ ! -f build/flasher_args.json ]; then \
		echo "No build found. Run 'make build' in the dev container first."; exit 1; \
	fi
	@if pkill -x openocd 2>/dev/null; then echo "Stopped the previous OpenOCD"; sleep 1; fi
	@for pid in $$(lsof -t -iTCP:$(GDB_PORT) -sTCP:LISTEN 2>/dev/null); do \
		name=$$(ps -o comm= -p $$pid); \
		case "$$name" in \
			*Code*|*[Dd]ocker*) \
				echo "Port $(GDB_PORT) is held by $$name (PID $$pid). Not killing it:"; \
				echo "stop forwarding the port in the VS Code Ports panel, or run: make openocd GDB_PORT=3335"; \
				exit 1 ;; \
			*) \
				echo "Port $(GDB_PORT): killing $$name (PID $$pid)"; \
				kill $$pid; sleep 1; \
				if kill -0 $$pid 2>/dev/null; then kill -9 $$pid; fi ;; \
		esac; \
	done
	"$(OPENOCD)" -f $(OPENOCD_BOARD) -c "gdb_port $(GDB_PORT)" $(if $(filter 0,$(FLASH)),,-c "program_esp_bins build flasher_args.json verify reset")

DEBUG_DEFAULTS_FILE ?= sdkconfig.defaults.debug

debug-on:
	@printf "CONFIG_LOG_DEFAULT_LEVEL_DEBUG=y\nCONFIG_LOG_DEFAULT_LEVEL=4\n" > "$(DEBUG_DEFAULTS_FILE)"
	@echo "Enabled debug logging ($(DEBUG_DEFAULTS_FILE) created)."
	@if command -v idf.py >/dev/null 2>&1 && [ -f sdkconfig ]; then \
		SDKCONFIG_DEFAULTS="sdkconfig.defaults;$(DEBUG_DEFAULTS_FILE)" idf.py reconfigure; \
	fi

debug-off:
	@rm -f "$(DEBUG_DEFAULTS_FILE)"
	@echo "Disabled debug logging ($(DEBUG_DEFAULTS_FILE) removed)."
	@if command -v idf.py >/dev/null 2>&1 && [ -f sdkconfig ]; then \
		if [ -f sdkconfig.defaults ]; then \
			SDKCONFIG_DEFAULTS="sdkconfig.defaults" idf.py reconfigure; \
		else \
			idf.py reconfigure; \
		fi; \
	fi

debug-status:
	@if [ -f "$(DEBUG_DEFAULTS_FILE)" ]; then \
		echo "DEBUG=on ($(DEBUG_DEFAULTS_FILE) present)"; \
	else \
		echo "DEBUG=off ($(DEBUG_DEFAULTS_FILE) absent)"; \
	fi


define ensure_target
	@cur_target=""; \
	if [ -f sdkconfig ]; then \
		cur_target=$$(grep -E '^CONFIG_IDF_TARGET=' sdkconfig | cut -d'"' -f2 || true); \
	fi; \
	if [ "$$cur_target" != "$(ESP_TARGET)" ]; then \
		echo "Switching target from '$${cur_target:-none}' to '$(ESP_TARGET)'..."; \
		idf.py set-target "$(ESP_TARGET)"; \
	fi
endef

build:
	$(call ensure_target)
	idf.py build

flash:
	$(call ensure_target)
	idf.py -p "$(IDF_PORT_URI)" flash

monitor:
	idf.py -p "$(IDF_PORT_URI)" monitor

all:
	$(call ensure_target)
	idf.py -p "$(IDF_PORT_URI)" build flash monitor

clean:
	idf.py fullclean
{{- if .Wokwi}}

# --- Wokwi simulation ---
# [Container] Serial monitor for a running VS Code simulator
sim-monitor:
	idf.py -p "rfc2217://localhost:4001?ign_set_control" monitor
{{- end}}

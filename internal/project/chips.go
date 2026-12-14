package project

import (
	"encoding/json"
	"fmt"
	"strings"
)

// Chip is an ESP-IDF target. Board is empty when Wokwi cannot simulate it.
type Chip struct {
	Name   string
	Board  string // Wokwi diagram.json part type
	TX, RX string // board pin names of the console UART
}

// Chips is the single place to add a new target.
// Board IDs and pins come from wokwi-cli's packages/cli/src/project/boards.ts.
var Chips = []Chip{
	{"esp32", "board-esp32-devkit-c-v4", "TX", "RX"},
	{"esp32s2", "board-esp32-s2-devkitm-1", "TX", "RX"},
	{"esp32s3", "board-esp32-s3-devkitc-1", "TX", "RX"},
	{"esp32c2", "", "", ""},
	{"esp32c3", "board-esp32-c3-devkitm-1", "TX", "RX"},
	{"esp32c5", "board-esp32-c5-devkitc-1", "TX", "RX"},
	{"esp32c6", "board-esp32-c6-devkitc-1", "TX", "RX"},
	{"esp32c61", "board-esp32-c61-devkitc-1", "TX", "RX"},
	{"esp32h2", "board-esp32-h2-devkitm-1", "TX", "RX"},
	{"esp32p4", "board-esp32-p4-function-ev", "37", "38"},
}

func chipNames() string {
	names := make([]string, len(Chips))
	for i, c := range Chips {
		names[i] = c.Name
	}
	return strings.Join(names, " ")
}

// chipsJSON hands the table to the generated scripts/set_chip.py.
// The output is also a valid Python dict.
func chipsJSON() string {
	type entry struct {
		Board string `json:"board"`
		TX    string `json:"tx"`
		RX    string `json:"rx"`
	}
	m := map[string]entry{}
	for _, c := range Chips {
		m[c.Name] = entry{c.Board, c.TX, c.RX}
	}
	b, _ := json.Marshal(m) // cannot fail for strings
	return string(b)
}

// Lookup finds a chip by name and, if wokwi is set, checks it can be simulated.
func Lookup(name string, wokwi bool) (Chip, error) {
	for _, c := range Chips {
		if c.Name == name {
			if wokwi && c.Board == "" {
				return c, fmt.Errorf("Wokwi does not simulate %s", name)
			}
			return c, nil
		}
	}
	return Chip{}, fmt.Errorf("unknown chip %q (supported: %s)", name, chipNames())
}

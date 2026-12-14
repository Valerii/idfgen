// Package project creates and updates ESP-IDF projects.
package project

import (
	"bytes"
	"embed"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"text/template"
)

//go:embed all:templates
var templates embed.FS

const (
	envFile     = ".esp-dev.env"
	diagramFile = "diagram.json"
	mcuID       = "esp"
)

// Options describe the project to generate.
type Options struct {
	Name, Chip, IDFVersion, Dir string
	Wokwi                       bool
}

// Target is the directory the project goes into.
func (o Options) Target() string {
	if o.Dir != "" {
		return o.Dir
	}
	return o.Name
}

var (
	validName    = regexp.MustCompile(`^[A-Za-z][A-Za-z0-9_-]*$`)
	validVersion = regexp.MustCompile(`^[A-Za-z0-9._-]+$`)
	targetLine   = regexp.MustCompile(`(?m)^ESP_TARGET=(.*)$`)
)

// Create writes a new project into o.Dir, which must be missing or empty.
// A .git directory is allowed, so a fresh clone works.
func Create(o Options) error {
	if err := CheckName(o.Name, o.Dir); err != nil {
		return err
	}
	if !validVersion.MatchString(o.IDFVersion) {
		return fmt.Errorf("invalid ESP-IDF version %q", o.IDFVersion)
	}
	chip, err := Lookup(o.Chip, o.Wokwi)
	if err != nil {
		return err
	}
	data := struct {
		Options
		ChipList, ChipsJSON string
	}{o, chipNames(), chipsJSON()}

	// Render everything before writing, so a bad template leaves nothing behind.
	files := map[string][]byte{}
	err = fs.WalkDir(templates, "templates", func(path string, d fs.DirEntry, err error) error {
		if err != nil || d.IsDir() {
			return err
		}
		rel := path[len("templates/"):]
		if rel == "wokwi.toml" && !o.Wokwi {
			return nil
		}
		src, err := templates.ReadFile(path)
		if err != nil {
			return err
		}
		t, err := template.New(rel).Parse(string(src))
		if err != nil {
			return err
		}
		var out bytes.Buffer
		if err := t.Execute(&out, data); err != nil {
			return err
		}
		files[rel] = out.Bytes()
		return nil
	})
	if err != nil {
		return err
	}
	if o.Wokwi {
		if files[diagramFile], err = encode(newDiagram(chip)); err != nil {
			return err
		}
	}

	for rel, content := range files {
		dst := filepath.Join(o.Dir, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return err
		}
		if err := os.WriteFile(dst, content, 0o644); err != nil {
			return err
		}
	}
	return nil
}

// CheckName validates a project name and that dir is free to write into.
// A .git directory is allowed, so a fresh clone works.
func CheckName(name, dir string) error {
	if !validName.MatchString(name) {
		return fmt.Errorf("invalid name %q: start with a letter; use letters, digits, _ or -", name)
	}
	entries, err := os.ReadDir(dir)
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	for _, e := range entries {
		if e.Name() != ".git" {
			return fmt.Errorf("%s is not empty", dir)
		}
	}
	return nil
}

// Current reports the chip of the project in dir and whether it uses Wokwi.
func Current(dir string) (chip string, wokwi bool, err error) {
	env, err := os.ReadFile(filepath.Join(dir, envFile))
	if err != nil {
		return "", false, fmt.Errorf("not an idfgen project (cannot read %s): %w", envFile, err)
	}
	m := targetLine.FindSubmatch(env)
	if m == nil {
		return "", false, fmt.Errorf("no ESP_TARGET line in %s", envFile)
	}
	_, statErr := os.Stat(filepath.Join(dir, diagramFile))
	return string(m[1]), statErr == nil, nil
}

// SetChip switches the project in dir to another chip. It returns warnings
// about anything the user should check by hand.
func SetChip(dir, name string) ([]string, error) {
	envPath := filepath.Join(dir, envFile)
	env, err := os.ReadFile(envPath)
	if err != nil {
		return nil, fmt.Errorf("not an idfgen project (cannot read %s): %w", envFile, err)
	}
	m := targetLine.FindSubmatch(env)
	if m == nil {
		return nil, fmt.Errorf("no ESP_TARGET line in %s", envFile)
	}

	diagramPath := filepath.Join(dir, diagramFile)
	raw, err := os.ReadFile(diagramPath)
	hasDiagram := err == nil
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return nil, err
	}

	chip, err := Lookup(name, hasDiagram)
	if err != nil {
		return nil, err
	}
	if string(m[1]) == name {
		return nil, nil
	}

	var warnings []string
	if hasDiagram {
		old, err := Lookup(string(m[1]), true)
		if err != nil {
			return nil, fmt.Errorf("current chip in %s: %w", envFile, err)
		}
		out, warn, err := switchDiagram(raw, old, chip)
		if err != nil {
			return nil, fmt.Errorf("%s: %w", diagramFile, err)
		}
		warnings = warn
		if err := os.WriteFile(diagramPath, out, 0o644); err != nil {
			return nil, err
		}
	}

	env = targetLine.ReplaceAll(env, []byte("ESP_TARGET="+name))
	return warnings, os.WriteFile(envPath, env, 0o644)
}

func newDiagram(c Chip) map[string]any {
	return map[string]any{
		"version": 1,
		"editor":  "wokwi",
		"parts": []any{
			map[string]any{"type": c.Board, "id": mcuID, "top": 0, "left": 0, "attrs": map[string]any{}},
		},
		"connections": []any{
			[]any{mcuID + ":" + c.TX, "$serialMonitor:RX", "", []any{}},
			[]any{mcuID + ":" + c.RX, "$serialMonitor:TX", "", []any{}},
		},
	}
}

// switchDiagram swaps the MCU board and its serial pins, keeping all other
// parts and wires the user added.
func switchDiagram(raw []byte, old, next Chip) ([]byte, []string, error) {
	var d map[string]any
	if err := json.Unmarshal(raw, &d); err != nil {
		return nil, nil, err
	}

	found := false
	parts, _ := d["parts"].([]any)
	for _, p := range parts {
		if part, ok := p.(map[string]any); ok && part["id"] == mcuID {
			part["type"] = next.Board
			found = true
		}
	}
	if !found {
		return nil, nil, fmt.Errorf("no part with id %q", mcuID)
	}

	var warnings []string
	conns, _ := d["connections"].([]any)
	for _, c := range conns {
		conn, ok := c.([]any)
		if !ok || len(conn) < 2 {
			continue
		}
		serial := conn[0] == "$serialMonitor:RX" || conn[0] == "$serialMonitor:TX" ||
			conn[1] == "$serialMonitor:RX" || conn[1] == "$serialMonitor:TX"
		for i := 0; i < 2; i++ {
			end, _ := conn[i].(string)
			if len(end) <= len(mcuID) || end[:len(mcuID)+1] != mcuID+":" {
				continue
			}
			switch {
			case !serial:
				warnings = append(warnings, fmt.Sprintf("check wire %v - %v: pin names and GPIOs differ between boards", conn[0], conn[1]))
			case end == mcuID+":"+old.TX:
				conn[i] = mcuID + ":" + next.TX
			case end == mcuID+":"+old.RX:
				conn[i] = mcuID + ":" + next.RX
			}
		}
	}
	out, err := encode(d)
	return out, warnings, err
}

func encode(v any) ([]byte, error) {
	b, err := json.MarshalIndent(v, "", "  ")
	return append(b, '\n'), err
}

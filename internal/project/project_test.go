package project

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func read(t *testing.T, dir, name string) string {
	t.Helper()
	b, err := os.ReadFile(filepath.Join(dir, name))
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

func TestCreateEveryChip(t *testing.T) {
	for _, c := range Chips {
		for _, wokwi := range []bool{false, true} {
			dir := t.TempDir()
			err := Create(Options{Name: "blink", Chip: c.Name, IDFVersion: "release-v6.1", Dir: dir, Wokwi: wokwi})
			if wokwi && c.Board == "" {
				if err == nil {
					t.Errorf("%s: want Wokwi error", c.Name)
				}
				continue
			}
			if err != nil {
				t.Fatalf("%s: %v", c.Name, err)
			}
			if !strings.Contains(read(t, dir, "CMakeLists.txt"), "project(blink)") {
				t.Error("project name missing")
			}
			if !strings.Contains(read(t, dir, ".esp-dev.env"), "ESP_TARGET="+c.Name+"\n") {
				t.Error("chip missing")
			}
			for _, f := range []string{".devcontainer/devcontainer.json", ".vscode/c_cpp_properties.json"} {
				if !json.Valid([]byte(read(t, dir, f))) {
					t.Errorf("%s wokwi=%v: invalid JSON in %s", c.Name, wokwi, f)
				}
			}
			_, err = os.Stat(filepath.Join(dir, "diagram.json"))
			if (err == nil) != wokwi {
				t.Errorf("diagram.json present=%v, wokwi=%v", err == nil, wokwi)
			}
		}
	}
}

func TestCreateRejects(t *testing.T) {
	full := t.TempDir()
	os.WriteFile(filepath.Join(full, "keep"), nil, 0o644)
	ok := Options{Name: "a", Chip: "esp32", IDFVersion: "v6.1", Dir: t.TempDir()}
	for _, mutate := range []func(*Options){
		func(o *Options) { o.Name = "../x" },
		func(o *Options) { o.Chip = "esp99" },
		func(o *Options) { o.IDFVersion = `"x` },
		func(o *Options) { o.Dir = full },
	} {
		o := ok
		mutate(&o)
		if Create(o) == nil {
			t.Errorf("want error for %+v", o)
		}
	}
}

func TestSetChipKeepsUserParts(t *testing.T) {
	dir := t.TempDir()
	if err := Create(Options{Name: "a", Chip: "esp32s3", IDFVersion: "v6.1", Dir: dir, Wokwi: true}); err != nil {
		t.Fatal(err)
	}
	d := read(t, dir, "diagram.json")
	d = strings.Replace(d, `"parts": [`, `"parts": [{"type":"wokwi-led","id":"led1"},`, 1)
	d = strings.Replace(d, `"connections": [`, `"connections": [["esp:4","led1:A","green",[]],`, 1)
	os.WriteFile(filepath.Join(dir, "diagram.json"), []byte(d), 0o644)

	warnings, err := SetChip(dir, "esp32p4")
	if err != nil {
		t.Fatal(err)
	}
	d = read(t, dir, "diagram.json")
	for _, want := range []string{"board-esp32-p4-function-ev", "esp:37", "esp:38", "wokwi-led", "esp:4"} {
		if !strings.Contains(d, want) {
			t.Errorf("missing %s in %s", want, d)
		}
	}
	if len(warnings) != 1 {
		t.Errorf("warnings = %v", warnings)
	}

	if _, err := SetChip(dir, "esp32c2"); err == nil {
		t.Error("want error: c2 has no Wokwi board")
	}
	if !strings.Contains(read(t, dir, ".esp-dev.env"), "ESP_TARGET=esp32p4") {
		t.Error("failed switch must not change env")
	}
}

// The container script must switch a project the same way "idfgen set-chip" does.
func TestSetChipScript(t *testing.T) {
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Skip("python3 not installed")
	}
	dir := t.TempDir()
	if err := Create(Options{Name: "a", Chip: "esp32s3", IDFVersion: "v6.1", Dir: dir, Wokwi: true}); err != nil {
		t.Fatal(err)
	}
	run := func(chip, path string) error {
		cmd := exec.Command(python, filepath.Join(dir, "scripts", "set_chip.py"), chip)
		cmd.Env = []string{"PATH=" + path}
		out, err := cmd.CombinedOutput()
		t.Log(string(out))
		return err
	}

	// A failing idf.py must leave the project untouched.
	bin := t.TempDir()
	os.WriteFile(filepath.Join(bin, "idf.py"), []byte("#!/bin/sh\nexit 1\n"), 0o755)
	if run("esp32p4", bin) == nil {
		t.Error("want error when set-target fails")
	}
	if !strings.Contains(read(t, dir, ".esp-dev.env"), "ESP_TARGET=esp32s3") {
		t.Error("env changed after failure")
	}

	if err := run("esp32p4", t.TempDir()); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(read(t, dir, ".esp-dev.env"), "ESP_TARGET=esp32p4") {
		t.Error("env not updated")
	}
	d := read(t, dir, "diagram.json")
	for _, want := range []string{"board-esp32-p4-function-ev", "esp:37", "esp:38"} {
		if !strings.Contains(d, want) {
			t.Errorf("missing %s in %s", want, d)
		}
	}
	if run("esp32c2", t.TempDir()) == nil {
		t.Error("want error: c2 has no Wokwi board")
	}
}

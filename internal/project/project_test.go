package project

import (
	"encoding/json"
	"os"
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

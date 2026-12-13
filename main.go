// Command idfgen generates ESP-IDF dev container projects.
package main

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/Valerii/idfgen/internal/project"
	"github.com/Valerii/idfgen/internal/ui"
)

const usage = `idfgen - ESP-IDF project generator

Usage:
  idfgen                      menu
  idfgen new [name]           create a project (asks for anything not given)
  idfgen set-chip [chip]      change the chip of a project
  idfgen chips                list chips

Flags for new:      --chip esp32s3  --wokwi  --idf-version release-v6.1  --dir path
Flags for set-chip: --dir path
`

func main() {
	err := run(os.Args[1:], os.Stdout, ui.IsTerminal())
	switch {
	case err == nil, errors.Is(err, flag.ErrHelp):
	case errors.Is(err, ui.ErrAborted):
		fmt.Fprintln(os.Stderr, "Cancelled.")
		os.Exit(130)
	default:
		fmt.Fprintln(os.Stderr, "idfgen:", err)
		os.Exit(1)
	}
}

func run(args []string, out io.Writer, interactive bool) error {
	if len(args) == 0 {
		if !interactive {
			fmt.Fprint(out, usage)
			return nil
		}
		cmd, err := ui.Select("What do you want to do?", []ui.Choice{
			{Label: "Create a new project", Value: "new"},
			{Label: "Change the chip of a project", Value: "set-chip"},
			{Label: "List supported chips", Value: "chips"},
		}, "new")
		if err != nil {
			return err
		}
		args = []string{cmd}
	}

	cmd, args := args[0], args[1:]
	switch cmd {
	case "new":
		return runNew(args, out, interactive)
	case "set-chip":
		return runSetChip(args, out, interactive)
	case "chips":
		for _, c := range project.Chips {
			wokwi := c.Board
			if wokwi == "" {
				wokwi = "no Wokwi support"
			}
			fmt.Fprintf(out, "%-10s %s\n", c.Name, wokwi)
		}
	case "help", "-h", "--help":
		fmt.Fprint(out, usage)
	default:
		return fmt.Errorf("unknown command %q\n\n%s", cmd, usage)
	}
	return nil
}

// parse accepts one positional argument before, between or after the flags.
func parse(fset *flag.FlagSet, args []string) (string, error) {
	var positional []string
	for {
		if err := fset.Parse(args); err != nil {
			return "", err
		}
		if fset.NArg() == 0 {
			break
		}
		positional = append(positional, fset.Arg(0))
		args = fset.Args()[1:]
	}
	if len(positional) > 1 {
		return "", fmt.Errorf("unexpected arguments: %s", strings.Join(positional[1:], " "))
	}
	if len(positional) == 0 {
		return "", nil
	}
	return positional[0], nil
}

func askChip(def string, wokwiOnly bool) (string, error) {
	var choices []ui.Choice
	for _, c := range project.Chips {
		if wokwiOnly && c.Board == "" {
			continue
		}
		label := c.Name
		if c.Board == "" {
			label += "  (no Wokwi)"
		}
		choices = append(choices, ui.Choice{Label: label, Value: c.Name})
	}
	return ui.Select("Target chip", choices, def)
}

func runNew(args []string, out io.Writer, interactive bool) error {
	var o project.Options
	fset := flag.NewFlagSet("new", flag.ContinueOnError)
	fset.StringVar(&o.Chip, "chip", "esp32s3", "target chip")
	fset.BoolVar(&o.Wokwi, "wokwi", false, "add Wokwi simulation")
	fset.StringVar(&o.Dir, "dir", "", "output directory (default ./<name>)")
	fset.StringVar(&o.IDFVersion, "idf-version", "release-v6.1", "espressif/idf image tag")
	name, err := parse(fset, args)
	if err != nil {
		return err
	}
	o.Name = name
	given := map[string]bool{}
	fset.Visit(func(f *flag.Flag) { given[f.Name] = true })

	// Ask only when something essential is missing, so scripts never block.
	if interactive && (o.Name == "" || !given["chip"] || !given["wokwi"]) {
		if o.Name == "" {
			o.Name, err = ui.Input("Project name", "my_app", func(s string) error {
				c := o
				c.Name = s
				return project.CheckName(s, c.Target())
			})
			if err != nil {
				return err
			}
		}
		if !given["chip"] {
			if o.Chip, err = askChip(o.Chip, o.Wokwi); err != nil {
				return err
			}
		}
		c, err := project.Lookup(o.Chip, false)
		if err != nil {
			return err
		}
		if !given["wokwi"] && c.Board != "" {
			if o.Wokwi, err = ui.Confirm("Add Wokwi simulation?", false); err != nil {
				return err
			}
		}
		if !given["idf-version"] {
			if o.IDFVersion, err = ui.Input("ESP-IDF version (espressif/idf tag)", o.IDFVersion, nil); err != nil {
				return err
			}
		}
		create, err := ui.Confirm(fmt.Sprintf("Create %s in %s?", o.Name, o.Target()), true)
		if err != nil {
			return err
		}
		if !create {
			return ui.ErrAborted
		}
	}
	if o.Name == "" {
		return errors.New("usage: idfgen new <name>")
	}
	o.Dir = o.Target()
	if err := project.Create(o); err != nil {
		return err
	}
	fmt.Fprintf(out, "Created %s (%s) in %s\nOpen it in VS Code and run \"Dev Containers: Reopen in Container\".\n", o.Name, o.Chip, o.Dir)
	return nil
}

func runSetChip(args []string, out io.Writer, interactive bool) error {
	fset := flag.NewFlagSet("set-chip", flag.ContinueOnError)
	dir := fset.String("dir", "", "project directory (default .)")
	chip, err := parse(fset, args)
	if err != nil {
		return err
	}
	if chip == "" {
		if !interactive {
			return errors.New("usage: idfgen set-chip <chip>")
		}
		if *dir == "" {
			*dir, err = ui.Input("Project directory", ".", func(s string) error {
				_, _, err := project.Current(s)
				return err
			})
			if err != nil {
				return err
			}
		}
		current, wokwi, err := project.Current(*dir)
		if err != nil {
			return err
		}
		if chip, err = askChip(current, wokwi); err != nil {
			return err
		}
	}
	if *dir == "" {
		*dir = "."
	}
	warnings, err := project.SetChip(*dir, chip)
	if err != nil {
		return err
	}
	for _, w := range warnings {
		fmt.Fprintln(out, "warning:", w)
	}
	fmt.Fprintf(out, "Chip is now %s. Run `make build` in the dev container.\n", chip)
	return nil
}

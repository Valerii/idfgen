// Package ui has the few terminal prompts idfgen needs: arrow-key menus and
// text input. It uses stty, so it works on macOS and Linux without libraries.
package ui

import (
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"strings"
)

// ErrAborted means the user pressed Ctrl+C, Ctrl+D or q.
var ErrAborted = errors.New("cancelled")

// Choice is one menu entry.
type Choice struct{ Label, Value string }

func stty(args ...string) (string, error) {
	cmd := exec.Command("stty", args...)
	cmd.Stdin = os.Stdin
	out, err := cmd.Output()
	return strings.TrimSpace(string(out)), err
}

// IsTerminal reports whether stdin is a terminal we can prompt on.
func IsTerminal() bool {
	_, err := stty("-g")
	return err == nil
}

// Select shows a menu with def highlighted and returns the chosen value.
func Select(title string, choices []Choice, def string) (string, error) {
	cur := 0
	for i, c := range choices {
		if c.Value == def {
			cur = i
		}
	}

	saved, err := stty("-g")
	if err != nil {
		return "", err
	}
	// -isig makes Ctrl+C arrive as a byte, so the terminal is always restored.
	if _, err := stty("-icanon", "-echo", "-isig", "min", "1", "time", "0"); err != nil {
		return "", err
	}
	defer func() {
		fmt.Print("\033[?25h")
		stty(saved)
	}()
	fmt.Print("\033[?25l") // hide cursor

	fmt.Printf("\033[1m%s\033[0m  (up/down, Enter)\n", title)
	draw := func() {
		for i, c := range choices {
			if i == cur {
				fmt.Printf("\r\033[K\033[36m> %s\033[0m\n", c.Label)
			} else {
				fmt.Printf("\r\033[K  %s\n", c.Label)
			}
		}
	}
	draw()

	buf := make([]byte, 64)
	for {
		n, err := os.Stdin.Read(buf)
		if err != nil {
			return "", ErrAborted
		}
		keys := string(buf[:n])
		for len(keys) > 0 {
			size := 1
			switch {
			case strings.HasPrefix(keys, "\033[A"), strings.HasPrefix(keys, "\033OA"):
				cur, size = (cur+len(choices)-1)%len(choices), 3
			case strings.HasPrefix(keys, "\033[B"), strings.HasPrefix(keys, "\033OB"):
				cur, size = (cur+1)%len(choices), 3
			case keys[0] == 'k':
				cur = (cur + len(choices) - 1) % len(choices)
			case keys[0] == 'j':
				cur = (cur + 1) % len(choices)
			case keys[0] == '\r' || keys[0] == '\n':
				// Collapse the menu to a one-line answer.
				fmt.Printf("\033[%dA\r\033[J%s: %s\n", len(choices)+1, title, choices[cur].Value)
				return choices[cur].Value, nil
			case keys[0] == 3 || keys[0] == 4 || keys[0] == 'q':
				return "", ErrAborted
			}
			keys = keys[size:]
		}
		fmt.Printf("\033[%dA", len(choices))
		draw()
	}
}

// Confirm is a Yes/No menu.
func Confirm(title string, def bool) (bool, error) {
	d := "no"
	if def {
		d = "yes"
	}
	v, err := Select(title, []Choice{{Label: "Yes", Value: "yes"}, {Label: "No", Value: "no"}}, d)
	return v == "yes", err
}

// Input asks for a line of text until valid accepts it. Enter takes def.
func Input(title, def string, valid func(string) error) (string, error) {
	for {
		fmt.Printf("\033[1m%s\033[0m [%s]: ", title, def)
		s, err := readLine()
		if err != nil {
			fmt.Println()
			return "", ErrAborted
		}
		if s = strings.TrimSpace(s); s == "" {
			s = def
		}
		if valid == nil {
			return s, nil
		}
		if err := valid(s); err != nil {
			fmt.Println("  " + err.Error())
			continue
		}
		return s, nil
	}
}

// readLine reads byte by byte so nothing meant for the next prompt is buffered.
func readLine() (string, error) {
	var line []byte
	b := make([]byte, 1)
	for {
		if _, err := os.Stdin.Read(b); err != nil {
			if err == io.EOF && len(line) > 0 {
				return string(line), nil
			}
			return "", err
		}
		if b[0] == '\n' {
			return string(line), nil
		}
		line = append(line, b[0])
	}
}

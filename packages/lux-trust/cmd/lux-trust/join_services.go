package main

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"github.com/punt-labs/lux/packages/lux-trust/internal/enroll"
)

type serviceRunner func(context.Context, string, ...string) error

type joinServices struct {
	luxBin     string
	noServices bool
	noTerminal bool
}

func (s joinServices) activate(ctx context.Context, isolated bool, run serviceRunner) (enroll.ServiceActivation, error) {
	const pending = "not attempted"
	status := enroll.ServiceActivation{Hub: pending, Terminal: pending}
	if s.noServices || os.Getenv("LUX_NO_SERVICES") == "1" {
		const skipped = "skipped (--no-services or LUX_NO_SERVICES=1)"
		return enroll.ServiceActivation{Hub: skipped, Terminal: skipped}, nil
	}
	if isolated {
		const skipped = "skipped (custom trust directory without --lux-bin)"
		return enroll.ServiceActivation{Hub: skipped, Terminal: skipped}, nil
	}
	if s.noTerminal || os.Getenv("LUX_NO_TERMINAL") == "1" {
		status.Terminal = "skipped (--no-terminal or LUX_NO_TERMINAL=1)"
	}
	lux, err := findLux(s.luxBin, os.Executable, os.UserHomeDir)
	if err != nil {
		return status, fmt.Errorf("trust credentials were saved, but services were not activated: %w; install Lux or locate its executable, then run %s", err, recoveryCommands(status.Terminal == pending))
	}
	home, err := os.UserHomeDir()
	if err != nil || !filepath.IsAbs(home) {
		return status, fmt.Errorf("trust credentials were saved, but services were not activated: set HOME to an absolute path and run %s", recoveryCommands(status.Terminal == pending))
	}
	root := filepath.Join(home, ".punt-labs", "lux")
	blocker, err := hubRestartBlocker(ctx, root)
	if err != nil {
		status.Hub = "skipped (could not verify that the Hub is idle)"
		return status, fmt.Errorf("trust credentials were saved; Hub left unchanged: %w; when safe, run %s", err, recoveryCommands(status.Terminal == pending))
	}
	if blocker != "" {
		status.Hub = "skipped (" + blocker + "); run `lux hub restart` when ready"
	} else if err := run(ctx, lux, "hub", "restart"); err != nil {
		status.Hub = "failed"
		return status, fmt.Errorf("trust credentials were saved, but the Hub restart failed: %w; on the Hub, run %s", err, recoveryCommands(status.Terminal == pending))
	} else {
		status.Hub = "restarted"
	}
	if status.Terminal == pending {
		running, err := terminalRunning(ctx, root)
		if err != nil {
			status.Terminal = "skipped (could not check for an existing terminal owner)"
			return status, fmt.Errorf("trust credentials were saved; terminal service left unchanged: %w; check the terminal owner before running `lux terminal install`", err)
		}
		if running {
			status.Terminal = "already running (left unchanged)"
		} else if err := run(ctx, lux, "terminal", "install"); err != nil {
			status.Terminal = "failed"
			return status, fmt.Errorf("trust credentials were saved, but terminal setup failed: %w; on the Hub, run `lux terminal install`", err)
		} else {
			status.Terminal = "installed and enabled"
		}
	}
	return status, nil
}

func recoveryCommands(terminal bool) string {
	if terminal {
		return "`lux hub restart` followed by `lux terminal install`"
	}
	return "`lux hub restart`"
}

func findLux(name string, executable, homeDir func() (string, error)) (string, error) {
	path, err := exec.LookPath(name)
	if err == nil || name != "lux" {
		return path, err
	}
	if self, err := executable(); err == nil && filepath.IsAbs(self) {
		if path, err := exec.LookPath(filepath.Join(filepath.Dir(self), "lux")); err == nil {
			return path, nil
		}
	}
	if home, err := homeDir(); err == nil && filepath.IsAbs(home) {
		if path, err := exec.LookPath(filepath.Join(home, ".local", "bin", "lux")); err == nil {
			return path, nil
		}
	}
	return "", fmt.Errorf("cannot find lux in PATH, alongside lux-trust, or in ~/.local/bin: %w", err)
}

func runServiceCommand(ctx context.Context, lux string, args ...string) error {
	cmd := exec.CommandContext(ctx, lux, args...)
	cmd.WaitDelay = time.Second
	output, err := cmd.CombinedOutput()
	if err != nil {
		if diagnostic := strings.TrimSpace(string(output)); diagnostic != "" {
			return fmt.Errorf("%w: %s", err, diagnostic)
		}
	}
	return err
}

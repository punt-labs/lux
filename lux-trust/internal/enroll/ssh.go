package enroll

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os/exec"
	"strings"
	"time"
	"unicode"
)

type SSHOptions struct {
	Destination  string
	RemoteBin    string
	RemoteDir    string
	RemoteHost   string
	RemoteLuxBin string
	NoServices   bool
	NoTerminal   bool
	ConfigFile   string
	Options      []string
	Install      bool
	Installer    string
	Version      string
	Report       io.Writer
	run          func(context.Context, []string, io.Reader, io.Writer) ([]byte, error)
	fetch        func(context.Context, string) ([]byte, error)
}

func (opts SSHOptions) validate() error {
	if strings.HasPrefix(opts.Destination, "-") || strings.ContainsFunc(opts.Destination, func(r rune) bool {
		return !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || strings.ContainsRune("._-@[]:%", r))
	}) {
		return &ValidationError{"ssh", "use an SSH destination (user@host or SSH alias)"}
	}
	for _, option := range opts.Options {
		key, value, ok := strings.Cut(option, "=")
		if !ok || key == "" || value == "" || strings.ContainsFunc(option, unicode.IsControl) {
			return &ValidationError{"ssh-option", "use key=value"}
		}
	}
	return opts.validateInstaller()
}

func (opts SSHOptions) start(ctx context.Context, addr string, info AcceptInfo) (<-chan error, context.CancelFunc) {
	ctx, cancel := context.WithCancel(ctx)
	done := make(chan error, 1)
	var output bytes.Buffer
	go func() {
		stderr, err := opts.runner()(ctx, opts.args(addr, info.CAFingerprint, info.CA), strings.NewReader(info.Token+"\n"), &output)
		if err != nil {
			msg := strings.TrimSpace(strings.ReplaceAll(string(stderr), info.Token, "[redacted]"))
			if msg != "" {
				err = fmt.Errorf("SSH enrollment failed: %w: %s", err, msg)
			} else {
				err = fmt.Errorf("SSH enrollment failed: %w", err)
			}
		}
		if opts.Report != nil && output.Len() != 0 {
			report := strings.ReplaceAll(output.String(), info.Token, "[redacted]")
			if _, writeErr := io.WriteString(opts.Report, report); writeErr != nil {
				err = errors.Join(err, fmt.Errorf("reporting SSH enrollment result: %w", writeErr))
			}
		}
		done <- err
	}()
	return done, cancel
}

func (opts SSHOptions) args(addr, caFingerprint, ca string) []string {
	bin := opts.RemoteBin
	var command []string
	if bin == "" || bin == "lux-trust" {
		command = []string{"/bin/sh", "-c", shellQuote(`PATH="${PATH:+$PATH:}$HOME/.local/bin" exec lux-trust "$@"`), "sh"}
	} else if opts.Install && !strings.Contains(bin, "/") {
		command = []string{"/bin/sh", "-c", shellQuote(`PATH="${PATH:+$PATH:}$HOME/.local/bin" exec "$@"`), "sh", shellQuote(bin)}
	} else {
		command = []string{shellQuote(bin)}
	}
	command = append(command,
		"join", shellQuote(addr), "--token-stdin",
		"--ca-fingerprint", shellQuote(caFingerprint), "--ca", shellQuote(ca),
	)
	if opts.RemoteDir != "" {
		command = append(command, "--dir", shellQuote(opts.RemoteDir))
	}
	if opts.RemoteHost != "" {
		command = append(command, "--host", shellQuote(opts.RemoteHost))
	}
	if opts.NoServices {
		command = append(command, "--no-services")
	}
	if opts.NoTerminal {
		command = append(command, "--no-terminal")
	}
	if opts.RemoteLuxBin != "" {
		command = append(command, "--lux-bin", shellQuote(opts.RemoteLuxBin))
	}
	return opts.commandArgs("no", strings.Join(command, " "))
}

func (opts SSHOptions) commandArgs(stdinNull, command string) []string {
	args := []string{"-T", "-o", "ClearAllForwardings=yes", "-o", "ControlPath=none", "-o", "BatchMode=yes", "-o", "StdinNull=" + stdinNull}
	if opts.ConfigFile != "" {
		args = append(args, "-F", opts.ConfigFile)
	}
	for _, option := range opts.Options {
		args = append(args, "-o", option)
	}
	return append(args, "--", opts.Destination, command)
}

func (opts SSHOptions) runner() func(context.Context, []string, io.Reader, io.Writer) ([]byte, error) {
	if opts.run != nil {
		return opts.run
	}
	return runSSH
}

func shellQuote(value string) string {
	return "'" + strings.ReplaceAll(value, "'", "'\"'\"'") + "'"
}

func runSSH(ctx context.Context, args []string, input io.Reader, output io.Writer) ([]byte, error) {
	cmd := exec.CommandContext(ctx, "/usr/bin/ssh", args...)
	cmd.Stdin = input
	cmd.Stdout = output
	cmd.WaitDelay = time.Second
	stderr := new(bytes.Buffer)
	cmd.Stderr = stderr
	err := cmd.Run()
	if exit, ok := err.(*exec.ExitError); ok {
		return stderr.Bytes(), exit
	}
	return nil, err
}

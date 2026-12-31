package enroll

import (
	"context"
	"fmt"
	"io"
	"os/exec"
	"strings"
	"time"
	"unicode"
)

type SSHOptions struct {
	Destination string
	RemoteBin   string
	RemoteDir   string
	RemoteHost  string
	ConfigFile  string
	Options     []string
	run         func(context.Context, []string, io.Reader) ([]byte, error)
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
	return nil
}

func (opts SSHOptions) start(ctx context.Context, addr string, info AcceptInfo) (<-chan error, context.CancelFunc) {
	ctx, cancel := context.WithCancel(ctx)
	done := make(chan error, 1)
	run := opts.run
	if run == nil {
		run = runSSH
	}
	go func() {
		stderr, err := run(ctx, opts.args(addr, info.CAFingerprint, info.CA), strings.NewReader(info.Token+"\n"))
		if err != nil {
			msg := strings.TrimSpace(strings.ReplaceAll(string(stderr), info.Token, "[redacted]"))
			if msg != "" {
				err = fmt.Errorf("SSH enrollment failed: %w: %s", err, msg)
			} else {
				err = fmt.Errorf("SSH enrollment failed: %w", err)
			}
		}
		done <- err
	}()
	return done, cancel
}

func (opts SSHOptions) args(addr, caFingerprint, ca string) []string {
	args := []string{"-T", "-o", "ClearAllForwardings=yes", "-o", "ControlPath=none", "-o", "BatchMode=yes", "-o", "StdinNull=no"}
	if opts.ConfigFile != "" {
		args = append(args, "-F", opts.ConfigFile)
	}
	for _, option := range opts.Options {
		args = append(args, "-o", option)
	}
	bin := opts.RemoteBin
	if bin == "" {
		bin = "lux-trust"
	}
	command := []string{
		shellQuote(bin), "join", shellQuote(addr), "--token-stdin",
		"--ca-fingerprint", shellQuote(caFingerprint), "--ca", shellQuote(ca),
	}
	if opts.RemoteDir != "" {
		command = append(command, "--dir", shellQuote(opts.RemoteDir))
	}
	if opts.RemoteHost != "" {
		command = append(command, "--host", shellQuote(opts.RemoteHost))
	}
	return append(args, "--", opts.Destination, strings.Join(command, " "))
}

func shellQuote(value string) string {
	return "'" + strings.ReplaceAll(value, "'", "'\"'\"'") + "'"
}

func runSSH(ctx context.Context, args []string, input io.Reader) ([]byte, error) {
	cmd := exec.CommandContext(ctx, "/usr/bin/ssh", args...)
	cmd.Stdin = input
	cmd.WaitDelay = time.Second
	_, err := cmd.Output()
	if exit, ok := err.(*exec.ExitError); ok {
		return exit.Stderr, err
	}
	return nil, err
}

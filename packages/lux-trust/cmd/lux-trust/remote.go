package main

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"strconv"
	"strings"

	"github.com/spf13/cobra"

	"github.com/punt-labs/lux/packages/lux-trust/internal/enroll"
)

func acceptCommand(opts *options) *cobra.Command {
	var approval bool
	var config enroll.AcceptOptions
	cmd := &cobra.Command{
		Use:   "accept --host <ip-or-dns>",
		Short: "Approve one remote Hub on this Display machine",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			flags := cmd.Flags()
			if config.SSH.Destination == "" {
				if flags.Changed("ssh") {
					return &enroll.ValidationError{Field: "ssh", Message: "provide an SSH destination"}
				}
				for _, name := range []string{"install", "installer", "remote-bin", "remote-dir", "remote-host", "ssh-config", "ssh-option", "no-services", "no-terminal", "remote-lux-bin"} {
					if flags.Changed(name) {
						return &enroll.ValidationError{Field: name, Message: "requires --ssh"}
					}
				}
			}
			if flags.Changed("installer") && !config.SSH.Install {
				return &enroll.ValidationError{Field: "installer", Message: "requires --install"}
			}
			config.SSH.Version = resolveVersion()
			if flags.Changed("remote-lux-bin") && config.SSH.RemoteLuxBin == "" {
				return &enroll.ValidationError{Field: "remote-lux-bin", Message: "provide a Lux executable"}
			}
			store, err := opts.store(cmd)
			if err != nil {
				return err
			}
			if !cmd.Flags().Changed("port") {
				config.Port = 0
			} else if config.Port == 0 {
				return &enroll.ValidationError{Field: "port", Message: "use a port in 1-65535"}
			}
			var remoteOutput bytes.Buffer
			if config.SSH.Destination == "" {
				config.OnReady = func(info enroll.AcceptInfo) error {
					_, err := fmt.Fprintf(cmd.ErrOrStderr(), "Run on the remote Hub within 5 minutes:\n  %s\n", info.JoinCommand)
					return err
				}
			} else {
				config.SSH.Report = &remoteOutput
			}
			config.Approve = func(host, fp string) (bool, error) {
				if approval {
					return true, nil
				}
				return promptApproval(cmd.InOrStdin(), cmd.ErrOrStderr(), host, fp)
			}
			result, err := store.Accept(cmd.Context(), config)
			if _, writeErr := remoteOutput.WriteTo(cmd.ErrOrStderr()); writeErr != nil {
				return errors.Join(err, fmt.Errorf("reporting remote service status: %w", writeErr))
			}
			if err != nil {
				return err
			}
			return writeResult(cmd.OutOrStdout(), opts.json, result, acceptSummary(result))
		},
	}
	cmd.Flags().StringVar(&config.Host, "host", "", "reachable Display IP address or DNS hostname (required)")
	cmd.Flags().IntVar(&config.Port, "port", enroll.DefaultDisplayPort, "Display TLS port (uses the local Display port when omitted)")
	cmd.Flags().IntVar(&config.EnrollPort, "enroll-port", enroll.DefaultEnrollPort, "one-time HTTPS enrollment port (0 for an available port)")
	cmd.Flags().StringVar(&config.SSH.Destination, "ssh", "", "run join on a Hub reachable by SSH (user@host or alias)")
	cmd.Flags().BoolVar(&config.SSH.Install, "install", false, "install Lux on a clean SSH host before pairing (never upgrades existing installs)")
	cmd.Flags().StringVar(&config.SSH.Installer, "installer", "", "installer https:// URL or local path on this Display (requires --install)")
	cmd.Flags().StringVar(&config.SSH.RemoteBin, "remote-bin", "lux-trust", "lux-trust executable on the SSH host")
	cmd.Flags().StringVar(&config.SSH.RemoteDir, "remote-dir", "", "trust directory on the SSH host")
	cmd.Flags().StringVar(&config.SSH.RemoteHost, "remote-host", "", "Hub DNS hostname on the SSH host")
	cmd.Flags().BoolVar(&config.SSH.NoServices, "no-services", false, "leave the SSH host's services unchanged")
	cmd.Flags().BoolVar(&config.SSH.NoTerminal, "no-terminal", false, "skip installing the terminal service on the SSH host")
	cmd.Flags().StringVar(&config.SSH.RemoteLuxBin, "remote-lux-bin", "", "lux executable on the SSH host")
	cmd.Flags().StringVar(&config.SSH.ConfigFile, "ssh-config", "", "alternative OpenSSH configuration file")
	cmd.Flags().StringArrayVar(&config.SSH.Options, "ssh-option", nil, "additional OpenSSH -o key=value option (repeatable)")
	cmd.Flags().BoolVar(&approval, "yes", false, "approve the first valid request presenting the invitation token without prompting")
	return cmd
}

func acceptSummary(result enroll.AcceptResult) string {
	summary := fmt.Sprintf("Approved Hub %s for Display %s\n",
		result.Hostname, net.JoinHostPort(result.DisplayHost, strconv.Itoa(result.DisplayPort)))
	if result.Install != "" {
		summary += fmt.Sprintf("Remote install: %s\n", result.Install)
	}
	return summary
}

func promptApproval(input io.Reader, output io.Writer, host, pin string) (bool, error) {
	if _, err := fmt.Fprintf(output, "Approve Hub %s (%s)? [y/N] ", host, pin); err != nil {
		return false, err
	}
	scanner := bufio.NewScanner(input)
	if !scanner.Scan() {
		return false, scanner.Err()
	}
	answer := strings.ToLower(strings.TrimSpace(scanner.Text()))
	return answer == "y" || answer == "yes", nil
}

func joinCommand(opts *options, runService serviceRunner) *cobra.Command {
	var config enroll.JoinOptions
	var services joinServices
	var tokenStdin bool
	cmd := &cobra.Command{
		Use:   "join <addr> --ca-fingerprint <sha256:hex> --ca <base64>",
		Short: "Enroll this Hub and activate its services when safe",
		Args:  cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			store, err := opts.store(cmd)
			if err != nil {
				return err
			}
			if cfg := cmd.Flags(); cfg.Changed("host") && config.Host == "" {
				return &enroll.ValidationError{Field: "host", Message: "use a DNS hostname, not an IP address"}
			}
			if services.luxBin == "" {
				return &enroll.ValidationError{Field: "lux-bin", Message: "provide a Lux executable"}
			}
			config.Addr = args[0]
			if tokenStdin {
				if cmd.Flags().Changed("token") {
					return &enroll.ValidationError{Field: "token-stdin", Message: "cannot be combined with --token"}
				}
				line := bufio.NewScanner(cmd.InOrStdin())
				if line.Scan() {
					config.Token = strings.TrimSpace(line.Text())
				} else if err := line.Err(); err != nil {
					return fmt.Errorf("reading enrollment token: %w", err)
				}
			} else if !cmd.Flags().Changed("token") {
				config.Token = os.Getenv("LUX_TRUST_TOKEN")
			}
			result, err := store.Join(cmd.Context(), config)
			if err != nil {
				return err
			}
			status, activationErr := services.activate(cmd.Context(), opts.dir != "" && !cmd.Flags().Changed("lux-bin"), runService)
			result.Services = &status
			if err := writeResult(cmd.OutOrStdout(), opts.json, result, fmt.Sprintf(
				"Enrolled Hub %s for Display %s\nConfiguration: %s\nHub service: %s\nTerminal service: %s\n",
				result.Hostname, net.JoinHostPort(result.DisplayHost, strconv.Itoa(result.DisplayPort)), result.ConfigPath, status.Hub, status.Terminal)); err != nil {
				return err
			}
			return activationErr
		},
	}
	cmd.Flags().StringVar(&config.Token, "token", "", "one-time token (overrides LUX_TRUST_TOKEN)")
	cmd.Flags().BoolVar(&tokenStdin, "token-stdin", false, "read the one-time token from standard input")
	cmd.Flags().StringVar(&config.CA, "ca", "", "base64-encoded DER CA certificate from the Display invitation (required)")
	cmd.Flags().StringVar(&config.CAFingerprint, "ca-fingerprint", "", "CA fingerprint from the Display invitation (required)")
	cmd.Flags().StringVar(&config.Host, "host", "", "Hub DNS hostname (default: machine FQDN or short hostname)")
	cmd.Flags().BoolVar(&config.Force, "force", false, "replace existing remote Hub credentials")
	cmd.Flags().BoolVar(&services.noServices, "no-services", false, "leave Hub and terminal services unchanged (env: LUX_NO_SERVICES=1)")
	cmd.Flags().BoolVar(&services.noTerminal, "no-terminal", false, "skip installing the terminal service (env: LUX_NO_TERMINAL=1)")
	cmd.Flags().StringVar(&services.luxBin, "lux-bin", "lux", "lux executable; an explicit value allows activation with a custom trust directory")
	return cmd
}

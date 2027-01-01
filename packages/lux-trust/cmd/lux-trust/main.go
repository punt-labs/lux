// Command lux-trust enrolls machines for direct Lux connections.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/signal"
	"path/filepath"
	"runtime/debug"

	"github.com/spf13/cobra"

	"github.com/punt-labs/lux/packages/lux-trust/internal/enroll"
)

var version string

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	code := run(ctx, os.Args[1:], os.Stdout, os.Stderr)
	stop()
	os.Exit(code)
}

func run(ctx context.Context, args []string, stdout, stderr io.Writer) int {
	root := newRoot()
	root.SetArgs(append([]string{}, args...))
	root.SetOut(stdout)
	root.SetErr(stderr)
	if err := root.ExecuteContext(ctx); err != nil {
		if _, err := fmt.Fprintf(stderr, "lux-trust: %v\n", err); err != nil {
			return 1
		}
		return 1
	}
	return 0
}

type options struct {
	dir  string
	json bool
}

func newRoot() *cobra.Command {
	return newRootWithServiceRunner(runServiceCommand)
}

func newRootWithServiceRunner(runService serviceRunner) *cobra.Command {
	opts := &options{dir: os.Getenv("LUX_TRUST_DIR")}
	root := &cobra.Command{
		Use:           "lux-trust",
		Short:         "Enroll machines for direct Lux connections",
		SilenceErrors: true,
		SilenceUsage:  true,
	}
	root.PersistentFlags().StringVar(&opts.dir, "dir", opts.dir, "trust directory (default: LUX_TRUST_DIR or ~/.punt-labs/lux/direct)")
	root.PersistentFlags().BoolVar(&opts.json, "json", false, "print command results as JSON")
	root.AddCommand(initCommand(opts), localCommand(opts), requestCommand(opts), approveCommand(opts), installCommand(opts), versionCommand(opts))
	root.AddCommand(acceptCommand(opts), joinCommand(opts, runService))
	return root
}

func (o *options) store(cmd *cobra.Command) (enroll.Store, error) {
	if o.dir != "" {
		return enroll.NewStore(o.dir), nil
	}
	if cmd.Flags().Changed("dir") {
		return enroll.Store{}, &enroll.ValidationError{Field: "dir", Message: "provide a directory path"}
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return enroll.Store{}, fmt.Errorf("finding home directory; set --dir: %w", err)
	}
	return enroll.NewStore(filepath.Join(home, ".punt-labs", "lux", "direct")), nil
}

func initCommand(opts *options) *cobra.Command {
	var host, cn string
	var force bool
	cmd := &cobra.Command{
		Use:   "init --host <ip-or-dns>",
		Short: "Create a personal CA and Display certificate on the Display machine",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			store, err := opts.store(cmd)
			if err != nil {
				return err
			}
			res, err := store.Init(cmd.Context(), host, cn, force)
			if err != nil {
				return err
			}
			return writeResult(cmd.OutOrStdout(), opts.json, res, fmt.Sprintf(
				"CA fingerprint: %s\nCA certificate: %s\nCA key (keep local): %s\nDisplay certificate: %s\nDisplay key: %s\n",
				res.CAFingerprint, res.CACertPath, res.CAKeyPath, res.DisplayCertPath, res.DisplayKeyPath))
		},
	}
	cmd.Flags().StringVar(&host, "host", "", "Display IP address or DNS hostname")
	cmd.Flags().StringVar(&cn, "cn", "Lux Personal CA", "CA common name")
	cmd.Flags().BoolVar(&force, "force", false, "replace the existing CA and Display credentials")
	return cmd
}

func localCommand(opts *options) *cobra.Command {
	var host, cn string
	var port int
	var force bool
	cmd := &cobra.Command{
		Use:   "local",
		Short: "Provision Hub and Display credentials for same-host loopback mTLS",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			store, err := opts.store(cmd)
			if err != nil {
				return err
			}
			name := host
			if !cmd.Flags().Changed("host") {
				name, err = enroll.DefaultHostname(cmd.Context())
				if err != nil {
					return fmt.Errorf("set --host: %w", err)
				}
			}
			res, err := store.Local(cmd.Context(), name, port, cn, force)
			if err != nil {
				return err
			}
			action := "Reused"
			if res.Created {
				action = "Created"
			}
			return writeResult(cmd.OutOrStdout(), opts.json, res, fmt.Sprintf(
				"%s local trust for %s at %s:%d\nCA fingerprint: %s\nConfiguration: %s\n",
				action, res.HubHostname, res.DisplayHost, res.DisplayPort, res.CAFingerprint, res.ConfigPath))
		},
	}
	cmd.Flags().StringVar(&host, "host", "", "Hub DNS hostname (default: machine FQDN or short hostname)")
	cmd.Flags().IntVar(&port, "port", enroll.DefaultDisplayPort, "Display TLS port on 127.0.0.1")
	cmd.Flags().StringVar(&cn, "cn", "Lux Personal CA", "CA common name")
	cmd.Flags().BoolVar(&force, "force", false, "replace the existing CA, Hub and Display credentials")
	return cmd
}

func requestCommand(opts *options) *cobra.Command {
	var host string
	var force bool
	cmd := &cobra.Command{
		Use:   "request",
		Short: "Create a private key and signing request on the Hub machine",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			store, err := opts.store(cmd)
			if err != nil {
				return err
			}
			name := host
			if !cmd.Flags().Changed("host") {
				name, err = enroll.DefaultHostname(cmd.Context())
				if err != nil {
					return fmt.Errorf("set --host: %w", err)
				}
			}
			res, err := store.Request(cmd.Context(), name, force)
			if err != nil {
				return err
			}
			return writeResult(cmd.OutOrStdout(), opts.json, res, fmt.Sprintf(
				"Hub: %s\nCSR fingerprint: %s\nCSR: %s\nHub key (keep local): %s\n",
				res.Hostname, res.CSRFingerprint, res.CSRPath, res.KeyPath))
		},
	}
	cmd.Flags().StringVar(&host, "host", "", "Hub DNS hostname (default: machine FQDN or short hostname)")
	cmd.Flags().BoolVar(&force, "force", false, "replace the existing Hub key and CSR")
	return cmd
}

func approveCommand(opts *options) *cobra.Command {
	var pin, out string
	cmd := &cobra.Command{
		Use:   "approve <csr-path> --fingerprint <sha256:hex>",
		Short: "Verify a Hub request and sign its certificate on the Display machine",
		Args:  cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			store, err := opts.store(cmd)
			if err != nil {
				return err
			}
			res, err := store.Approve(cmd.Context(), args[0], pin, out)
			if err != nil {
				return err
			}
			report := cmd.OutOrStdout()
			if res.BundlePath == "-" {
				if _, err := cmd.OutOrStdout().Write(res.Bundle); err != nil {
					return fmt.Errorf("writing PEM bundle: %w", err)
				}
				report = cmd.ErrOrStderr()
			}
			return writeResult(report, opts.json, res, fmt.Sprintf(
				"Hub: %s\nCSR fingerprint: %s\nCA fingerprint: %s\nBundle: %s\n",
				res.Hostname, res.CSRFingerprint, res.CAFingerprint, res.BundlePath))
		},
	}
	cmd.Flags().StringVar(&pin, "fingerprint", "", "CSR fingerprint reported by request (required)")
	cmd.Flags().StringVar(&out, "out", "", "new bundle path (default: <hostname>-bundle.pem; - streams PEM to stdout, summary to stderr)")
	return cmd
}

func installCommand(opts *options) *cobra.Command {
	var pin string
	cmd := &cobra.Command{
		Use:   "install <bundle-path> --ca-fingerprint <sha256:hex>",
		Short: "Verify and install the signed bundle on the Hub machine",
		Args:  cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			store, err := opts.store(cmd)
			if err != nil {
				return err
			}
			res, err := store.Install(cmd.Context(), args[0], pin)
			if err != nil {
				return err
			}
			return writeResult(cmd.OutOrStdout(), opts.json, res, fmt.Sprintf(
				"Hub: %s\nExpires: %s\nCA fingerprint: %s\nCA certificate: %s\nHub certificate: %s\nHub key: %s\n",
				res.Hostname, res.Expiry, res.CAFingerprint, res.CACertPath, res.CertPath, res.KeyPath))
		},
	}
	cmd.Flags().StringVar(&pin, "ca-fingerprint", "", "CA fingerprint reported by init or approve (required)")
	return cmd
}

type versionResult struct {
	Version string `json:"version"`
}

func versionCommand(opts *options) *cobra.Command {
	return &cobra.Command{
		Use:   "version",
		Short: "Print the lux-trust version",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			v := resolveVersion()
			return writeResult(cmd.OutOrStdout(), opts.json, versionResult{Version: v}, "lux-trust "+v+"\n")
		},
	}
}

func resolveVersion() string {
	if version != "" {
		return version
	}
	if info, ok := debug.ReadBuildInfo(); ok && info.Main.Version != "" && info.Main.Version != "(devel)" {
		return info.Main.Version
	}
	return "dev"
}

type commandResult interface {
	enroll.InitResult | enroll.LocalResult | enroll.RequestResult | enroll.ApproveResult | enroll.InstallResult | versionResult |
		enroll.AcceptResult | enroll.JoinResult
}

func writeResult[T commandResult](out io.Writer, jsonOutput bool, result T, summary string) error {
	if jsonOutput {
		if err := json.NewEncoder(out).Encode(result); err != nil {
			return fmt.Errorf("writing JSON: %w", err)
		}
	} else if _, err := io.WriteString(out, summary); err != nil {
		return fmt.Errorf("writing summary: %w", err)
	}
	return nil
}

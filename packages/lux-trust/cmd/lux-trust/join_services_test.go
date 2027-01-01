package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"github.com/punt-labs/lux/packages/lux-trust/internal/enroll"
)

func TestJoinActivatesServicesAfterWritingTrust(t *testing.T) {
	const (
		noServices = "skipped (--no-services or LUX_NO_SERVICES=1)"
		noTerminal = "skipped (--no-terminal or LUX_NO_TERMINAL=1)"
		customDir  = "skipped (custom trust directory without --lux-bin)"
		hubOnly    = "hub restart"
		both       = "hub restart,terminal install"
	)
	for _, tt := range []struct {
		name, dir, servicesEnv, terminalEnv string
		stoppedHub, runningTerminal         bool
		health, scenes                      string
		flags                               []string
		explicitLux, human, missingLux      bool
		failedCall, wantCalls               string
		wantHub, wantTerminal, wantError    string
	}{
		{name: "default", wantCalls: both, wantHub: "restarted", wantTerminal: "installed and enabled"},
		{name: "no services flag", flags: []string{"--no-services"}, wantHub: noServices, wantTerminal: noServices},
		{name: "no services environment overrides false flag", servicesEnv: "1", flags: []string{"--no-services=false"}, wantHub: noServices, wantTerminal: noServices},
		{name: "no terminal flag", flags: []string{"--no-terminal"}, wantCalls: hubOnly, wantHub: "restarted", wantTerminal: noTerminal},
		{name: "no terminal environment", terminalEnv: "1", wantCalls: hubOnly, wantHub: "restarted", wantTerminal: noTerminal},
		{name: "custom directory flag", dir: "flag", missingLux: true, wantHub: customDir, wantTerminal: customDir},
		{name: "custom directory environment", dir: "env", missingLux: true, wantHub: customDir, wantTerminal: customDir},
		{name: "custom directory with explicit Lux", dir: "flag", explicitLux: true, human: true, wantCalls: both, wantHub: "restarted", wantTerminal: "installed and enabled"},
		{name: "no services overrides explicit Lux", dir: "env", explicitLux: true, flags: []string{"--no-services"}, wantHub: noServices, wantTerminal: noServices},
		{name: "Lux missing", missingLux: true, wantHub: "not attempted", wantTerminal: "not attempted", wantError: "cannot find lux"},
		{name: "hub restart fails", failedCall: "hub restart", wantCalls: hubOnly, wantHub: "failed", wantTerminal: "not attempted", wantError: "the Hub restart failed"},
		{name: "terminal install fails", failedCall: "terminal install", wantCalls: both, wantHub: "restarted", wantTerminal: "failed", wantError: "terminal setup failed"},
		{name: "active sessions", health: `{"status":"ok","sessions":1}`, wantCalls: "terminal install", wantHub: "skipped (active sessions); run `lux hub restart` when ready", wantTerminal: "installed and enabled"},
		{name: "active scenes without MCP sessions", scenes: `{"kind":"ok","scenes":[{}]}`, wantCalls: "terminal install", wantHub: "skipped (active scenes); run `lux hub restart` when ready", wantTerminal: "installed and enabled"},
		{name: "malformed scene list is not idle", scenes: `{"kind":"ok","scenes":null}`, wantHub: "skipped (could not verify that the Hub is idle)", wantTerminal: "not attempted", wantError: "did not report a valid scene list"},
		{name: "missing session count is not idle", health: `{"status":"ok"}`, wantHub: "skipped (could not verify that the Hub is idle)", wantTerminal: "not attempted", wantError: "did not report a valid session count"},
		{name: "stopped Hub stays stopped", stoppedHub: true, wantHub: "skipped (could not verify that the Hub is idle)", wantTerminal: "not attempted", wantError: "reading Hub port"},
		{name: "running terminal left unchanged", runningTerminal: true, wantCalls: hubOnly, wantHub: "restarted", wantTerminal: "already running (left unchanged)"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
			defer cancel()
			t.Setenv("LUX_NO_SERVICES", tt.servicesEnv)
			t.Setenv("LUX_NO_TERMINAL", tt.terminalEnv)
			t.Setenv("LUX_TRUST_DIR", "")
			t.Setenv("LUX_PTY_SOCKET", "")
			home := t.TempDir()
			t.Setenv("HOME", home)
			if !tt.stoppedHub {
				fakeHubState(t, filepath.Join(home, ".punt-labs", "lux"), tt.health, tt.scenes)
			}
			if tt.runningTerminal {
				fakeTerminalSocket(t)
			}
			bin := t.TempDir()
			t.Setenv("PATH", bin)
			lux := filepath.Join(bin, "lux")
			if !tt.missingLux {
				writeExecutable(t, lux)
			}

			addr, accepted := serviceTestInvitation(t, ctx)
			args := append([]string{"join", addr.Addr, "--host", "remote.test", "--token", addr.Token,
				"--ca-fingerprint", addr.CAFingerprint, "--ca", addr.CA}, tt.flags...)
			hub := filepath.Join(home, ".punt-labs", "lux", "direct")
			switch tt.dir {
			case "flag":
				hub = t.TempDir()
				args = append(args, "--dir", hub)
			case "env":
				hub = t.TempDir()
				t.Setenv("LUX_TRUST_DIR", hub)
			}
			if tt.explicitLux {
				lux = filepath.Join(bin, "specific Lux")
				writeExecutable(t, lux)
				args = append(args, "--lux-bin", lux)
			}
			if !tt.human {
				args = append(args, "--json")
			}

			var calls []string
			cmd := newRootWithServiceRunner(func(_ context.Context, path string, argv ...string) error {
				assert.Equal(t, lux, path)
				call := strings.Join(argv, " ")
				calls = append(calls, call)
				requireSavedTrust(t, hub)
				if call == tt.failedCall {
					return errors.New("test supervisor failure")
				}
				return nil
			})
			var out bytes.Buffer
			cmd.SetArgs(args)
			cmd.SetOut(&out)
			err := cmd.ExecuteContext(ctx)
			require.NoError(t, <-accepted)
			if tt.wantError == "" {
				require.NoError(t, err)
			} else {
				require.ErrorContains(t, err, tt.wantError)
				assert.ErrorContains(t, err, "trust credentials were saved")
				assert.ErrorContains(t, err, "`lux ")
			}
			assert.Equal(t, tt.wantCalls, strings.Join(calls, ","))
			requireSavedTrust(t, hub)
			if tt.human {
				assert.Contains(t, out.String(), "Hub service: "+tt.wantHub)
				assert.Contains(t, out.String(), "Terminal service: "+tt.wantTerminal)
			} else {
				var result enroll.JoinResult
				require.NoError(t, json.Unmarshal(out.Bytes(), &result))
				require.NotNil(t, result.Services)
				assert.Equal(t, enroll.ServiceActivation{Hub: tt.wantHub, Terminal: tt.wantTerminal}, *result.Services)
			}
		})
	}
}

func fakeHubState(t *testing.T, root, health, scenes string) {
	t.Helper()
	if health == "" {
		health = `{"status":"ok","sessions":0}`
	}
	if scenes == "" {
		scenes = `{"kind":"ok","scenes":[]}`
	}
	mux := http.NewServeMux()
	mux.HandleFunc("/health", func(w http.ResponseWriter, _ *http.Request) { _, _ = io.WriteString(w, health) })
	mux.HandleFunc("/scenes", func(w http.ResponseWriter, _ *http.Request) { _, _ = io.WriteString(w, scenes) })
	server := httptest.NewServer(mux)
	t.Cleanup(server.Close)
	_, port, err := net.SplitHostPort(server.Listener.Addr().String())
	require.NoError(t, err)
	require.NoError(t, os.MkdirAll(root, 0o700))
	require.NoError(t, os.WriteFile(filepath.Join(root, "hub.port"), []byte(port+"\n"), 0o600))
}

func fakeTerminalSocket(t *testing.T) {
	t.Helper()
	dir, err := os.MkdirTemp("", "lux-pty-")
	require.NoError(t, err)
	t.Cleanup(func() { assert.NoError(t, os.RemoveAll(dir)) })
	path := filepath.Join(dir, "owner.sock")
	listener, err := net.Listen("unix", path)
	require.NoError(t, err)
	t.Cleanup(func() { assert.NoError(t, listener.Close()) })
	t.Setenv("LUX_PTY_SOCKET", path)
}

func requireSavedTrust(t *testing.T, dir string) {
	t.Helper()
	for _, name := range []string{"hub.key", "hub.pem", "ca.pem", "display.json"} {
		require.FileExists(t, filepath.Join(dir, name))
	}
}

func serviceTestInvitation(t *testing.T, ctx context.Context) (enroll.AcceptInfo, <-chan error) {
	t.Helper()
	display := enroll.NewStore(t.TempDir())
	_, err := display.Local(ctx, "local.test", 19543, "", false)
	require.NoError(t, err)
	ready := make(chan enroll.AcceptInfo, 1)
	done := make(chan error, 1)
	go func() {
		_, err := display.Accept(ctx, enroll.AcceptOptions{
			Host: "127.0.0.1",
			OnReady: func(info enroll.AcceptInfo) error {
				ready <- info
				return nil
			},
			Approve: func(_, _ string) (bool, error) { return true, nil },
		})
		done <- err
	}()
	select {
	case info := <-ready:
		return info, done
	case err := <-done:
		t.Fatalf("starting enrollment: %v", err)
	case <-ctx.Done():
		t.Fatalf("waiting for enrollment: %v", ctx.Err())
	}
	return enroll.AcceptInfo{}, nil
}

func TestFindLuxChecksPathThenSiblingThenHome(t *testing.T) {
	pathDir, selfDir, home := t.TempDir(), t.TempDir(), t.TempDir()
	t.Setenv("PATH", pathDir)
	pathLux := filepath.Join(pathDir, "lux")
	siblingLux := filepath.Join(selfDir, "lux")
	homeLux := filepath.Join(home, ".local", "bin", "lux")
	require.NoError(t, os.MkdirAll(filepath.Dir(homeLux), 0o755))
	for _, path := range []string{pathLux, siblingLux, homeLux} {
		writeExecutable(t, path)
	}
	selfPath := func() (string, error) { return filepath.Join(selfDir, "lux-trust"), nil }
	homePath := func() (string, error) { return home, nil }
	for _, want := range []string{pathLux, siblingLux, homeLux} {
		got, err := findLux("lux", selfPath, homePath)
		require.NoError(t, err)
		require.Equal(t, want, got)
		require.NoError(t, os.Remove(want))
	}
}

func writeExecutable(t *testing.T, path string) {
	t.Helper()
	require.NoError(t, os.WriteFile(path, []byte("#!/bin/sh\nexit 99\n"), 0o700))
}

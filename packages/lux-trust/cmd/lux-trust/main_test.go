package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"io"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"github.com/punt-labs/lux/packages/lux-trust/internal/enroll"
)

func TestEnrollmentJSON(t *testing.T) {
	display := filepath.Join(t.TempDir(), "display")
	hub := filepath.Join(t.TempDir(), "hub")
	bundle := filepath.Join(t.TempDir(), "bundle.pem")
	t.Setenv("LUX_TRUST_DIR", hub)

	init := jsonResult(t, "--dir", display, "init", "--host", "192.0.2.1")
	assert.Equal(t, filepath.Join(display, "display.pem"), init["display_cert_path"])
	assert.Equal(t, filepath.Join(display, "display.key"), init["display_key_path"])
	assert.Equal(t, filepath.Join(display, "ca.key"), init["ca_key_path"])
	assert.Equal(t, filepath.Join(display, "ca.pem"), init["ca_cert_path"])

	req := jsonResult(t, "request", "--host", "hub.example")
	assert.Equal(t, "hub.example", req["hostname"])
	assert.Equal(t, filepath.Join(hub, "hub.key"), req["key_path"])
	assert.Equal(t, filepath.Join(hub, "hub.csr"), req["csr_path"])
	assert.Regexp(t, "^sha256:[a-f0-9]{64}$", req["csr_fingerprint"])

	approve := []string{"approve", req["csr_path"], "--fingerprint", req["csr_fingerprint"], "--dir", display}
	issued := jsonResult(t, append(append([]string{}, approve...), "--out", bundle)...)
	assert.Equal(t, bundle, issued["bundle_path"])
	assert.Equal(t, "hub.example", issued["hostname"])
	assert.Equal(t, init["ca_fingerprint"], issued["ca_fingerprint"])
	assert.Equal(t, req["csr_fingerprint"], issued["csr_fingerprint"])

	out, diag, code := invoke(t, append(approve, "--out", "-", "--json")...)
	require.Zero(t, code, diag)
	assert.Equal(t, 2, strings.Count(out, "-----BEGIN CERTIFICATE-----"))
	assert.Equal(t, "-", decodeResult(t, diag)["bundle_path"])

	installed := jsonResult(t, "install", bundle, "--ca-fingerprint", init["ca_fingerprint"])
	assert.Equal(t, "hub.example", installed["hostname"])
	assert.Equal(t, init["ca_fingerprint"], installed["ca_fingerprint"])
	assert.Equal(t, filepath.Join(hub, "ca.pem"), installed["ca_cert_path"])
	assert.Equal(t, filepath.Join(hub, "hub.pem"), installed["cert_path"])
	assert.Equal(t, filepath.Join(hub, "hub.key"), installed["key_path"])
	assert.Regexp(t, "^\\d{4}-\\d{2}-\\d{2}T.*Z$", installed["expiry"])

	assert.Equal(t, resolveVersion(), jsonResult(t, "version")["version"])
}

func TestLocalOutput(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("LUX_TRUST_DIR", dir)
	out, diag, code := invoke(t, "local", "--json", "--host", "hub.example", "--port", "18444")
	require.Zero(t, code, diag)
	require.Empty(t, diag)
	var result enroll.LocalResult
	require.NoError(t, json.Unmarshal([]byte(out), &result))
	assert.True(t, result.Created)
	assert.Equal(t, "hub.example", result.HubHostname)
	assert.Equal(t, "127.0.0.1", result.DisplayHost)
	assert.Equal(t, 18444, result.DisplayPort)
	assert.Equal(t, filepath.Join(dir, "loopback.json"), result.ConfigPath)

	out, diag, code = invoke(t, "local", "--dir", dir, "--host", "hub.example")
	require.Zero(t, code, diag)
	require.Empty(t, diag)
	assert.Contains(t, out, "Reused")
	assert.Contains(t, out, "127.0.0.1:18444")
	assert.Contains(t, out, result.CAFingerprint)

	out, diag, code = invoke(t, "local", "--dir", dir, "--host", "hub.example", "--cn", "Replacement CA", "--force")
	require.Zero(t, code, diag)
	require.Empty(t, diag)
	assert.Contains(t, out, "Created")
	assert.Contains(t, out, "127.0.0.1:18443")
	assert.NotContains(t, out, result.CAFingerprint)
}

func TestCommandBehavior(t *testing.T) {
	t.Setenv("HOME", t.TempDir())
	t.Setenv("LUX_TRUST_DIR", "")
	tests := []struct {
		name   string
		args   []string
		output string
		err    string
	}{
		{name: "bare help", output: "Available Commands:"},
		{name: "explicit help", args: []string{"--help"}, output: "Available Commands:"},
		{name: "completion stays plain", args: []string{"--json", "completion", "bash"}, output: "# bash completion V2 for lux-trust"},
		{name: "version", args: []string{"version"}, output: "lux-trust " + resolveVersion()},
		{name: "unknown command", args: []string{"unknown"}, err: "unknown command"},
		{name: "empty directory override", args: []string{"--dir=", "request"}, err: "provide a directory"},
		{name: "missing Display host", args: []string{"init"}, err: "host"},
		{name: "explicit empty Hub host", args: []string{"request", "--host="}, err: "host"},
		{name: "local explicit empty host", args: []string{"local", "--host="}, err: "host"},
		{name: "local invalid port", args: []string{"local", "--host", "hub.example", "--port", "0"}, err: "port"},
		{name: "missing CSR pin", args: []string{"approve", "hub.csr"}, err: "fingerprint"},
		{name: "missing CA pin", args: []string{"install", "bundle.pem"}, err: "ca-fingerprint"},
		{name: "accept requires host", args: []string{"accept"}, err: "host"},
		{name: "accept rejects zero data port", args: []string{"accept", "--host", "127.0.0.1", "--port", "0"}, err: "port"},
		{name: "accept rejects empty SSH destination", args: []string{"accept", "--ssh="}, err: "provide an SSH destination"},
		{name: "accept rejects leading hyphen in SSH destination", args: []string{"accept", "--host", "127.0.0.1", "--ssh=-V"}, err: "use an SSH destination"},
		{name: "accept rejects newline in SSH destination", args: []string{"accept", "--host", "127.0.0.1", "--ssh=hub\nother"}, err: "use an SSH destination"},
		{name: "accept rejects invalid SSH option", args: []string{"accept", "--host", "127.0.0.1", "--ssh=hub", "--ssh-option=Port"}, err: "use key=value"},
		{name: "accept remote binary requires SSH", args: []string{"accept", "--remote-bin=lux-trust"}, err: "requires --ssh"},
		{name: "accept remote directory requires SSH", args: []string{"accept", "--remote-dir="}, err: "requires --ssh"},
		{name: "accept remote host requires SSH", args: []string{"accept", "--remote-host=hub.test"}, err: "requires --ssh"},
		{name: "accept no services requires SSH", args: []string{"accept", "--no-services"}, err: "no-services: requires --ssh"},
		{name: "accept no terminal requires SSH", args: []string{"accept", "--no-terminal"}, err: "no-terminal: requires --ssh"},
		{name: "accept remote Lux binary requires SSH", args: []string{"accept", "--remote-lux-bin=/some/lux"}, err: "remote-lux-bin: requires --ssh"},
		{name: "accept rejects empty remote Lux binary", args: []string{"accept", "--ssh=hub", "--remote-lux-bin="}, err: "remote-lux-bin: provide a Lux executable"},
		{name: "accept SSH config requires SSH", args: []string{"accept", "--ssh-config=/dev/null"}, err: "requires --ssh"},
		{name: "accept extra SSH option requires SSH", args: []string{"accept", "--ssh-option=Port=22"}, err: "requires --ssh"},
		{name: "accept install requires SSH", args: []string{"accept", "--install"}, err: "install: requires --ssh"},
		{name: "accept installer requires SSH", args: []string{"accept", "--installer=installer.sh"}, err: "installer: requires --ssh"},
		{name: "accept installer requires install", args: []string{"accept", "--host=127.0.0.1", "--ssh=hub", "--installer=installer.sh"}, err: "installer: requires --install"},
		{name: "accept rejects HTTP installer", args: []string{"accept", "--host=127.0.0.1", "--ssh=hub", "--install", "--installer=http://example.com/install.sh"}, err: "installer: use an https:// URL or local file path"},
		{name: "accept dev install requires a source", args: []string{"accept", "--host=127.0.0.1", "--ssh=hub", "--install"}, err: "installer: development build has no release installer"},
		{name: "join requires token", args: []string{"join", "127.0.0.1:12345"}, err: "token"},
		{name: "join rejects empty Lux binary", args: []string{"join", "127.0.0.1:12345", "--lux-bin="}, err: "lux-bin: provide a Lux executable"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			out, diag, code := invoke(t, tt.args...)
			if tt.err != "" {
				assert.Equal(t, 1, code)
				assert.Empty(t, out)
				assert.Contains(t, diag, tt.err)
				return
			}
			assert.Zero(t, code, diag)
			assert.Empty(t, diag)
			assert.Contains(t, out, tt.output)
		})
	}
}

func TestAcceptInstallOutput(t *testing.T) {
	for _, status := range []string{"", "installed", "reused"} {
		result := enroll.AcceptResult{Hostname: "hub.test", DisplayHost: "display.test", DisplayPort: 18443, Install: status}
		var out bytes.Buffer
		require.NoError(t, writeResult(&out, false, result, acceptSummary(result)))
		summary := "Approved Hub hub.test for Display display.test:18443\n"
		if status != "" {
			summary += "Remote install: " + status + "\n"
		}
		assert.Equal(t, summary, out.String())

		out.Reset()
		require.NoError(t, writeResult(&out, true, result, acceptSummary(result)))
		var obj map[string]any
		require.NoError(t, json.Unmarshal(out.Bytes(), &obj))
		if status == "" {
			assert.NotContains(t, obj, "install")
		} else {
			assert.Equal(t, status, obj["install"])
		}
	}
}

func TestAcceptAndJoinCLI(t *testing.T) {
	display, hub := t.TempDir(), t.TempDir()
	out, diag, code := invoke(t, "local", "--dir", display, "--host", "local.test", "--port", "19543")
	require.Zero(t, code, diag)
	assert.Contains(t, out, "127.0.0.1:19543")

	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	reader, writer := io.Pipe()
	defer reader.Close()
	acceptOut := new(bytes.Buffer)
	done := make(chan error, 1)
	go func() {
		defer writer.Close()
		cmd := newRoot()
		cmd.SetArgs([]string{"accept", "--dir", display, "--host", "127.0.0.1", "--enroll-port", "0", "--json"})
		cmd.SetIn(strings.NewReader("y\n"))
		cmd.SetOut(acceptOut)
		cmd.SetErr(writer)
		done <- cmd.ExecuteContext(ctx)
	}()
	diagnostics := bufio.NewReader(reader)
	heading, err := diagnostics.ReadString('\n')
	require.NoError(t, err)
	require.Contains(t, heading, "Run on the remote Hub")
	invitation, err := diagnostics.ReadString('\n')
	require.NoError(t, err)
	fields := strings.Fields(invitation)
	require.Len(t, fields, 8)
	require.True(t, strings.HasPrefix(fields[0], "LUX_TRUST_TOKEN="))
	t.Setenv("LUX_TRUST_TOKEN", strings.TrimPrefix(fields[0], "LUX_TRUST_TOKEN="))
	require.Equal(t, []string{"lux-trust", "join"}, fields[1:3])
	require.Equal(t, "--ca", fields[6])
	addr, err := strconv.Unquote(fields[3])
	require.NoError(t, err)
	prompt := make(chan string, 1)
	go func() {
		rest, _ := io.ReadAll(diagnostics)
		prompt <- string(rest)
	}()
	args := append([]string{"join", addr}, fields[4:]...)
	out, diag, code = invoke(t, append(args, "--dir", hub, "--host", "remote.test", "--json")...)
	require.Zero(t, code, diag)
	require.Empty(t, diag)
	require.NoError(t, <-done)
	assert.Contains(t, <-prompt, "Approve Hub remote.test (sha256:")
	var accepted enroll.AcceptResult
	require.NoError(t, json.Unmarshal(acceptOut.Bytes(), &accepted))
	var joined enroll.JoinResult
	require.NoError(t, json.Unmarshal([]byte(out), &joined))
	assert.Equal(t, "remote.test", accepted.Hostname)
	assert.Equal(t, accepted.CAFingerprint, joined.CAFingerprint)
	assert.Equal(t, 19543, joined.DisplayPort)
	assert.Equal(t, filepath.Join(hub, "display.json"), joined.ConfigPath)
}

func TestPromptApprovalDefaultsToNo(t *testing.T) {
	for _, input := range []string{"", "\n", "n\n"} {
		approved, err := promptApproval(strings.NewReader(input), io.Discard, "hub.test", "sha256:test")
		require.NoError(t, err)
		assert.False(t, approved)
	}
}

func TestJoinTokenStdin(t *testing.T) {
	t.Setenv("LUX_TRUST_TOKEN", strings.Repeat("b", 64))
	for _, tt := range []struct {
		name, input, want string
		extra             []string
	}{
		{name: "valid token reaches pin validation", input: " " + strings.Repeat("a", 64) + " \r\nignored\n", want: "ca-fingerprint"},
		{name: "empty does not fall back to environment", want: "expected 64 hexadecimal digits"},
		{name: "conflicting flags", extra: []string{"--token="}, want: "cannot be combined with --token"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			cmd := newRoot()
			cmd.SetArgs(append([]string{"join", "127.0.0.1:12345", "--token-stdin"}, tt.extra...))
			cmd.SetIn(strings.NewReader(tt.input))
			require.ErrorContains(t, cmd.ExecuteContext(t.Context()), tt.want)
		})
	}
}

func TestDefaultDirectoryAndHostname(t *testing.T) {
	home := t.TempDir()
	t.Setenv("HOME", home)
	t.Setenv("LUX_TRUST_DIR", "")
	host, err := enroll.DefaultHostname(t.Context())
	require.NoError(t, err)
	req := jsonResult(t, "request")
	assert.Equal(t, host, req["hostname"])
	assert.Equal(t, filepath.Join(home, ".punt-labs", "lux", "direct", "hub.key"), req["key_path"])

	out, diag, code := invoke(t, "local", "--dir", filepath.Join(home, "local"), "--json")
	require.Zero(t, code, diag)
	var local enroll.LocalResult
	require.NoError(t, json.Unmarshal([]byte(out), &local))
	assert.Equal(t, host, local.HubHostname)
	assert.Equal(t, 18443, local.DisplayPort)
}

func TestApproveDefaultBundlePath(t *testing.T) {
	t.Chdir(t.TempDir())
	display := t.TempDir()
	hub := t.TempDir()
	jsonResult(t, "init", "--dir", display, "--host", "display.example")
	req := jsonResult(t, "request", "--dir", hub, "--host", "hub.example")
	args := []string{"approve", req["csr_path"], "--dir", display, "--fingerprint", req["csr_fingerprint"]}
	res := jsonResult(t, args...)
	assert.Equal(t, "hub.example-bundle.pem", res["bundle_path"])
	assert.FileExists(t, res["bundle_path"])
	out, diag, code := invoke(t, args...)
	assert.Equal(t, 1, code)
	assert.Empty(t, out)
	assert.Contains(t, diag, "choose a different output path")
}

func jsonResult(t *testing.T, args ...string) map[string]string {
	t.Helper()
	out, diag, code := invoke(t, append([]string{"--json"}, args...)...)
	require.Zero(t, code, diag)
	require.Empty(t, diag)
	return decodeResult(t, out)
}

func decodeResult(t *testing.T, out string) map[string]string {
	t.Helper()
	dec := json.NewDecoder(strings.NewReader(out))
	var result map[string]string
	require.NoError(t, dec.Decode(&result))
	require.ErrorIs(t, dec.Decode(&result), io.EOF)
	return result
}

func invoke(t *testing.T, args ...string) (string, string, int) {
	t.Helper()
	out, diag := &bytes.Buffer{}, &bytes.Buffer{}
	code := run(t.Context(), args, out, diag)
	return out.String(), diag.String(), code
}

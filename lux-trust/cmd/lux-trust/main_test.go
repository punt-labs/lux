package main

import (
	"bytes"
	"encoding/json"
	"io"
	"path/filepath"
	"strings"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"github.com/punt-labs/lux/lux-trust/internal/enroll"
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

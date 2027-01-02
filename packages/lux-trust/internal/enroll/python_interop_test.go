package enroll

import (
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"testing"

	"github.com/stretchr/testify/require"
)

func TestPythonInterop(t *testing.T) {
	repo := filepath.Join("..", "..", "..", "..")
	_, err := os.Stat(filepath.Join(repo, "pyproject.toml"))
	if errors.Is(err, os.ErrNotExist) {
		t.Skip("Lux's Python project is not present")
	}
	require.NoError(t, err)
	uv, err := exec.LookPath("uv")
	if errors.Is(err, exec.ErrNotFound) {
		t.Skip("uv is not on PATH")
	}
	require.NoError(t, err)

	display, initialized := initDisplay(t)
	hubDir := filepath.Join(t.TempDir(), "hub")
	req := requestWithStaticCLI(t, hubDir)
	hub := NewStore(hubDir)
	bundle := filepath.Join(t.TempDir(), "bundle.pem")
	_, err = display.Approve(t.Context(), req.CSRPath, req.CSRFingerprint, bundle)
	require.NoError(t, err)
	installed, err := hub.Install(t.Context(), bundle, initialized.CAFingerprint)
	require.NoError(t, err)

	cmd := exec.CommandContext(t.Context(), uv, "run", "--locked", "python", "-c", `
import ssl
import sys
from pathlib import Path

from punt_lux.trust import EnrolledIdentity, LeafCertificate
from punt_lux.trust.display_tls_settings import DisplayTlsSettings
from punt_lux.wire.model.hub_id import HubId

display, hub = map(Path, sys.argv[1:3])
enrolled_name = sys.argv[3]
declared_name = HubId.current().hostname
assert enrolled_name == declared_name, f"Enrollment chose {enrolled_name!r}; Hub declares {declared_name!r}"
print(f"Default request agrees with HubId.current(): {declared_name}")
for directory, prefix, hostname, purpose in (
    (display, "display", "display.example", ssl.Purpose.CLIENT_AUTH),
    (hub, "hub", declared_name, ssl.Purpose.SERVER_AUTH),
):
    ca = directory / "ca.pem"
    cert = directory / f"{prefix}.pem"
    key = directory / f"{prefix}.key"
    context = DisplayTlsSettings(hostname, 8430, ca=ca, cert=cert, key=key).context(purpose)
    assert context.minimum_version == ssl.TLSVersion.TLSv1_3
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert LeafCertificate.load(cert).hostname == hostname
    assert EnrolledIdentity.load(key, cert).hostname == hostname
    print(f"{prefix}: Go credentials loaded with TLS 1.3 and CERT_REQUIRED")
`, filepath.Dir(initialized.CACertPath), filepath.Dir(installed.CACertPath), installed.Hostname)
	cmd.Dir = repo
	out, err := cmd.CombinedOutput()
	require.NoError(t, err, "%s", out)
	t.Logf("%s", out)
}

func requestWithStaticCLI(t *testing.T, hubDir string) RequestResult {
	t.Helper()
	binary := filepath.Join(t.TempDir(), "lux-trust")
	build := exec.CommandContext(t.Context(), "go", "build", "-o", binary, "./cmd/lux-trust")
	build.Dir = filepath.Join("..", "..")
	build.Env = append(build.Environ(), "CGO_ENABLED=0")
	out, err := build.CombinedOutput()
	require.NoError(t, err, "%s", out)

	request := exec.CommandContext(t.Context(), binary, "request", "--dir", hubDir, "--json")
	out, err = request.CombinedOutput()
	require.NoError(t, err, "%s", out)
	var result RequestResult
	require.NoError(t, json.Unmarshal(out, &result), "%s", out)
	return result
}

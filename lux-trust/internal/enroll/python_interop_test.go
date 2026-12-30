package enroll

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"testing"

	"github.com/stretchr/testify/require"
)

func TestPythonInterop(t *testing.T) {
	repo := filepath.Join("..", "..", "..")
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
	hub, req := requestHub(t)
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

display, hub = map(Path, sys.argv[1:])
for directory, prefix, hostname, purpose in (
    (display, "display", "display.example", ssl.Purpose.CLIENT_AUTH),
    (hub, "hub", "hub.example", ssl.Purpose.SERVER_AUTH),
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
`, filepath.Dir(initialized.CACertPath), filepath.Dir(installed.CACertPath))
	cmd.Dir = repo
	out, err := cmd.CombinedOutput()
	require.NoError(t, err, "%s", out)
	t.Logf("%s", out)
}

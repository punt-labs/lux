package enroll

import (
	"bytes"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/asn1"
	"encoding/pem"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestDefaultHostname(t *testing.T) {
	dnsErr := &net.DNSError{Err: "no records"}
	tests := []struct {
		name        string
		host        string
		goos        string
		address     string
		hostnameErr error
		forwardErr  error
		reverseErr  error
		names       []string
		want        string
		wantLookup  bool
	}{
		{name: "already qualified", host: "hub.example", want: "hub.example"},
		{name: "mixed case qualified", host: "Hub-A1.LOCAL", want: "hub-a1.local"},
		{name: "first valid FQDN", host: "hub", names: []string{"hub", "bad_name.example", "hub.example.", "later.example"}, want: "hub.example", wantLookup: true},
		{name: "mixed case reverse FQDN", host: "Hub", names: []string{"Hub.Example."}, want: "hub.example", wantLookup: true},
		{name: "canonical short name", host: "devin-box", names: []string{"localhost"}, want: "localhost", wantLookup: true},
		{name: "mixed case reverse short name", host: "Hub", names: []string{"LocalHost"}, want: "localhost", wantLookup: true},
		{name: "macOS loopback aliases", host: "Keble", goos: "darwin", address: "127.0.0.1", names: []string{"localhost.", "Keble."}, want: "keble", wantLookup: true},
		{name: "macOS system resolver returns only localhost", host: "Keble", goos: "darwin", address: "127.0.0.1", names: []string{"localhost."}, want: "keble", wantLookup: true},
		{name: "macOS IPv6 loopback", host: "Keble", goos: "darwin", address: "::1", names: []string{"localhost."}, want: "keble", wantLookup: true},
		{name: "macOS loopback retains FQDN preference", host: "Keble", goos: "darwin", address: "127.0.0.1", names: []string{"localhost.", "keble.example."}, want: "keble.example", wantLookup: true},
		{name: "macOS reverse zone and localhost", host: "Keble", goos: "darwin", address: "127.0.0.1", names: []string{"1.0.0.127.IN-ADDR.ARPA.", "localhost."}, want: "keble", wantLookup: true},
		{name: "Linux loopback retains localhost", host: "Hub", goos: "linux", address: "127.0.0.1", names: []string{"localhost.", "Hub."}, want: "localhost", wantLookup: true},
		{name: "macOS non-loopback retains canonical short name", host: "Hub", goos: "darwin", names: []string{"LocalHost."}, want: "localhost", wantLookup: true},
		{name: "mixed case fallback", host: "Hub", forwardErr: dnsErr, want: "hub", wantLookup: true},
		{name: "non-ASCII hostname remains invalid", host: "Kub.example", want: "Kub.example"},
		{name: "ignore reverse zones", host: "hub", names: []string{"1.0.0.127.IN-ADDR.ARPA.", "1.ip6.arpa.", ""}, want: "hub", wantLookup: true},
		{name: "empty lookup", host: "hub", want: "hub", wantLookup: true},
		{name: "forward lookup fails", host: "hub", forwardErr: dnsErr, want: "hub", wantLookup: true},
		{name: "reverse lookup fails", host: "hub", reverseErr: dnsErr, want: "hub", wantLookup: true},
		{name: "OS hostname fails", hostnameErr: os.ErrPermission},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			address := tt.address
			if address == "" {
				address = "192.0.2.10"
			}
			lookedUp := false
			got, err := defaultHostname(t.Context(), tt.goos,
				func() (string, error) { return tt.host, tt.hostnameErr },
				func(_ context.Context, host string) ([]string, error) {
					lookedUp = true
					assert.Equal(t, tt.host, host)
					return []string{address}, tt.forwardErr
				},
				func(_ context.Context, addr string) ([]string, error) {
					assert.Equal(t, address, addr)
					return tt.names, tt.reverseErr
				},
			)
			assert.ErrorIs(t, err, tt.hostnameErr)
			assert.Equal(t, tt.want, got)
			assert.Equal(t, tt.wantLookup, lookedUp)
		})
	}
}

func TestDefaultHostnameIgnoresSecondaryAddress(t *testing.T) {
	got, err := defaultHostname(t.Context(), "linux",
		func() (string, error) { return "hub", nil },
		func(context.Context, string) ([]string, error) {
			return []string{"192.0.2.10", "192.0.2.20"}, nil
		},
		func(_ context.Context, addr string) ([]string, error) {
			if addr == "192.0.2.10" {
				return []string{"hub"}, nil
			}
			t.Errorf("looked up secondary address %s", addr)
			return []string{"secondary.example."}, nil
		},
	)
	require.NoError(t, err)
	assert.Equal(t, "hub", got)
}

func TestLeafValidity(t *testing.T) {
	display, initialized := initDisplay(t)
	_, req := requestHub(t)
	approved, err := display.Approve(t.Context(), req.CSRPath, req.CSRFingerprint, "-")
	require.NoError(t, err)
	block, _ := pem.Decode(approved.Bundle)
	require.NotNil(t, block)
	hubLeaf, err := x509.ParseCertificate(block.Bytes)
	require.NoError(t, err)
	for _, tt := range []struct {
		name string
		leaf *x509.Certificate
	}{
		{"Display", certificate(t, initialized.DisplayCertPath)},
		{"Hub", hubLeaf},
	} {
		t.Run(tt.name, func(t *testing.T) {
			assert.Equal(t, 365*24*time.Hour, tt.leaf.NotAfter.Sub(tt.leaf.NotBefore))
		})
	}
}

func TestLeafValidityCappedAtCAExpiry(t *testing.T) {
	now := time.Now().UTC().Truncate(time.Second)
	ca, err := newAuthority("Lux Personal CA", now.AddDate(-10, 0, 7))
	require.NoError(t, err)
	key, err := newKey()
	require.NoError(t, err)
	der, err := ca.issue("hub.example", nil, &key.PublicKey, now)
	require.NoError(t, err)
	leaf, err := x509.ParseCertificate(der)
	require.NoError(t, err)
	assert.Equal(t, ca.cert.NotAfter, leaf.NotAfter)
	assert.Less(t, leaf.NotAfter.Sub(leaf.NotBefore), 365*24*time.Hour)
}

func TestEnrollmentMutualTLS(t *testing.T) {
	display, initialized := initDisplay(t)
	hub, req := requestHub(t)
	bundle := filepath.Join(t.TempDir(), "bundle.pem")
	approved, err := display.Approve(t.Context(), req.CSRPath, strings.ToUpper(req.CSRFingerprint), bundle)
	require.NoError(t, err)
	assert.Equal(t, initialized.CAFingerprint, approved.CAFingerprint)
	assert.Equal(t, req.CSRFingerprint, approved.CSRFingerprint)
	assert.Equal(t, req.Hostname, approved.Hostname)
	assert.Equal(t, 2, bytes.Count(read(t, bundle), []byte("-----BEGIN ")))
	key := read(t, req.KeyPath)

	installed, err := hub.Install(t.Context(), bundle, strings.ToUpper(initialized.CAFingerprint))
	require.NoError(t, err)
	assert.Equal(t, key, read(t, installed.KeyPath))
	assert.Equal(t, initialized.CAFingerprint, installed.CAFingerprint)
	assert.Equal(t, req.Hostname, installed.Hostname)

	for path, mode := range map[string]os.FileMode{
		filepath.Dir(initialized.CAKeyPath): 0o700,
		filepath.Dir(req.KeyPath):           0o700,
		initialized.CAKeyPath:               0o600,
		initialized.DisplayKeyPath:          0o600,
		req.KeyPath:                         0o600,
		req.CSRPath:                         0o644,
		installed.CACertPath:                0o600,
		installed.CertPath:                  0o600,
	} {
		info, err := os.Stat(path)
		require.NoError(t, err)
		assert.Equal(t, mode, info.Mode().Perm(), path)
	}

	ca := certificate(t, initialized.CACertPath)
	assert.Equal(t, "Lux Personal CA", ca.Subject.CommonName)
	assert.True(t, ca.IsCA)
	assert.True(t, ca.MaxPathLenZero)
	assert.Equal(t, x509.KeyUsageCertSign|x509.KeyUsageCRLSign, ca.KeyUsage)
	assert.WithinDuration(t, time.Now().AddDate(10, 0, 0), ca.NotAfter, 10*time.Second)
	leaf := certificate(t, installed.CertPath)
	assert.WithinDuration(t, time.Now().Add(365*24*time.Hour-5*time.Minute), leaf.NotAfter, 10*time.Second)
	assert.WithinDuration(t, time.Now().Add(-5*time.Minute), leaf.NotBefore, 10*time.Second)
	assert.Equal(t, ca.SubjectKeyId, leaf.AuthorityKeyId)
	assert.NotEmpty(t, leaf.SubjectKeyId)
	assert.Equal(t, leaf.NotAfter.Format(time.RFC3339), installed.Expiry)

	server := tlsConfig(t, initialized.CACertPath, initialized.DisplayCertPath, initialized.DisplayKeyPath)
	server.ClientAuth = tls.RequireAndVerifyClientCert
	client := tlsConfig(t, installed.CACertPath, installed.CertPath, installed.KeyPath)
	client.ServerName = "display.example"
	clientPeer, serverPeer := handshake(t, client, server)
	assert.Equal(t, uint16(tls.VersionTLS13), clientPeer.Version)
	require.NotEmpty(t, clientPeer.VerifiedChains)
	require.NotEmpty(t, serverPeer.VerifiedChains)
	assert.Equal(t, []string{"display.example"}, clientPeer.PeerCertificates[0].DNSNames)
	assert.Equal(t, []string{"hub.example"}, serverPeer.PeerCertificates[0].DNSNames)
}

func TestLocalMutualTLS(t *testing.T) {
	dir := t.TempDir()
	store := NewStore(dir)
	result, err := store.Local(t.Context(), "hub.example", 18443, "", false)
	require.NoError(t, err)
	assert.True(t, result.Created)
	assert.Equal(t, "127.0.0.1", result.DisplayHost)
	assert.Equal(t, 18443, result.DisplayPort)
	assert.Equal(t, "hub.example", result.HubHostname)
	assert.Equal(t, fingerprint(certificate(t, result.CACertPath).Raw), result.CAFingerprint)
	assert.Equal(t, "Lux Personal CA", certificate(t, result.CACertPath).Subject.CommonName)
	assert.JSONEq(t, `{"host":"127.0.0.1","port":18443}`, string(read(t, result.ConfigPath)))
	for name, path := range map[string]string{
		"ca.key": result.CAKeyPath, "ca.pem": result.CACertPath,
		"display.key": result.DisplayKeyPath, "display.pem": result.DisplayCertPath,
		"hub.key": result.HubKeyPath, "hub.pem": result.HubCertPath,
		"loopback.json": result.ConfigPath,
	} {
		assert.Equal(t, filepath.Join(dir, name), path)
		info, err := os.Stat(path)
		require.NoError(t, err)
		assert.Equal(t, os.FileMode(0o600), info.Mode().Perm(), path)
	}
	entries, err := os.ReadDir(dir)
	require.NoError(t, err)
	assert.Len(t, entries, 7)

	server := tlsConfig(t, result.CACertPath, result.DisplayCertPath, result.DisplayKeyPath)
	server.ClientAuth = tls.RequireAndVerifyClientCert
	client := tlsConfig(t, result.CACertPath, result.HubCertPath, result.HubKeyPath)
	client.ServerName = result.DisplayHost
	clientPeer, serverPeer := handshake(t, client, server)
	require.NotEmpty(t, clientPeer.VerifiedChains)
	require.NotEmpty(t, serverPeer.VerifiedChains)
	assert.Equal(t, []net.IP{net.IPv4(127, 0, 0, 1).To4()}, clientPeer.PeerCertificates[0].IPAddresses)
	assert.Equal(t, []string{"hub.example"}, serverPeer.PeerCertificates[0].DNSNames)
}

func TestLocalReusesOrReplacesAllCredentials(t *testing.T) {
	store := NewStore(t.TempDir())
	initial, err := store.Local(t.Context(), "hub.example", 18443, "", false)
	require.NoError(t, err)
	before := make(map[string][]byte)
	for _, path := range []string{
		initial.CAKeyPath, initial.CACertPath, initial.DisplayKeyPath, initial.DisplayCertPath,
		initial.HubKeyPath, initial.HubCertPath, initial.ConfigPath,
	} {
		before[path] = read(t, path)
	}
	saved, err := store.Local(t.Context(), "changed.example", 18444, "Changed CA", false)
	require.NoError(t, err)
	initial.Created = false
	assert.Equal(t, initial, saved)
	for path, data := range before {
		assert.True(t, bytes.Equal(data, read(t, path)), "%s changed", path)
	}

	replaced, err := store.Local(t.Context(), "changed.example", 18444, "Changed CA", true)
	require.NoError(t, err)
	assert.True(t, replaced.Created)
	assert.NotEqual(t, saved.CAFingerprint, replaced.CAFingerprint)
	assert.Equal(t, "Changed CA", certificate(t, replaced.CACertPath).Subject.CommonName)
	assert.Equal(t, []string{"changed.example"}, certificate(t, replaced.HubCertPath).DNSNames)
	assert.Equal(t, 18444, replaced.DisplayPort)
	assert.JSONEq(t, `{"host":"127.0.0.1","port":18444}`, string(read(t, replaced.ConfigPath)))
	for path, data := range before {
		assert.False(t, bytes.Equal(data, read(t, path)), "%s was not replaced", path)
	}
}

func TestLocalRejectsPartialTrust(t *testing.T) {
	store, initial := initDisplay(t)
	before := read(t, initial.CAKeyPath)
	_, err := store.Local(t.Context(), "hub.example", 18443, "", false)
	require.ErrorContains(t, err, "--force")
	assert.True(t, bytes.Equal(before, read(t, initial.CAKeyPath)))
	assert.Equal(t, initial.CAFingerprint, fingerprint(certificate(t, initial.CACertPath).Raw))
	entries, err := os.ReadDir(filepath.Dir(initial.CAKeyPath))
	require.NoError(t, err)
	assert.Len(t, entries, 4)
}

func TestLocalRejectsInvalidInputsAndSavedEndpoint(t *testing.T) {
	store := NewStore(t.TempDir())
	_, err := store.Local(t.Context(), "127.0.0.1", 18443, "", false)
	validation(t, err, "host", "DNS hostname")
	for _, port := range []int{0, 65536} {
		_, err := store.Local(t.Context(), "hub.example", port, "", false)
		validation(t, err, "port", "1-65535")
	}
	result, err := store.Local(t.Context(), "hub.example", 18443, "", false)
	require.NoError(t, err)
	require.NoError(t, os.WriteFile(result.ConfigPath, []byte(`{"host":"192.168.1.2","port":18443}`), 0o600))
	_, err = store.Local(t.Context(), "hub.example", 18443, "", false)
	require.ErrorContains(t, err, "loopback.json")
}

func TestApproveRejectsInvalidRequests(t *testing.T) {
	display, _ := initDisplay(t)
	_, original := requestHub(t)
	_, swapped := requestHub(t)
	tests := []struct {
		name    string
		path    string
		pin     string
		field   string
		message string
	}{
		{"missing pin", original.CSRPath, "", "fingerprint", "sha256:"},
		{"malformed pin", original.CSRPath, "sha256:short", "fingerprint", "sha256:"},
		{"swapped CSR", swapped.CSRPath, original.CSRFingerprint, "fingerprint", "does not match"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			out := filepath.Join(t.TempDir(), "must-not-write.pem")
			_, err := display.Approve(t.Context(), tt.path, tt.pin, out)
			validation(t, err, tt.field, tt.message)
			assert.NoFileExists(t, out)
		})
	}

	testsCSR := []struct {
		name    string
		curve   elliptic.Curve
		names   []string
		ips     []net.IP
		other   bool
		tamper  bool
		message string
	}{
		{name: "wrong curve", curve: elliptic.P384(), names: []string{"hub.example"}, message: "P-256"},
		{name: "missing SAN", message: "one DNS"},
		{name: "multiple DNS SANs", names: []string{"hub.example", "other.example"}, message: "one DNS"},
		{name: "IP alongside DNS", names: []string{"hub.example"}, ips: []net.IP{net.ParseIP("192.0.2.1")}, message: "one DNS"},
		{name: "unrecognized SAN alongside DNS", other: true, message: "one DNS"},
		{name: "wildcard DNS SAN", names: []string{"*.example"}, message: "DNS hostname"},
		{name: "bad signature", names: []string{"hub.example"}, tamper: true, message: "signature"},
	}
	for _, tt := range testsCSR {
		t.Run(tt.name, func(t *testing.T) {
			curve := tt.curve
			if curve == nil {
				curve = elliptic.P256()
			}
			template := &x509.CertificateRequest{DNSNames: tt.names, IPAddresses: tt.ips}
			if tt.other {
				raw, err := asn1.Marshal([]asn1.RawValue{
					{Class: asn1.ClassContextSpecific, Tag: 2, Bytes: []byte("hub.example")},
					{Class: asn1.ClassContextSpecific, Tag: 8, Bytes: []byte{42, 3}},
				})
				require.NoError(t, err)
				template.ExtraExtensions = []pkix.Extension{{Id: oidSAN, Value: raw}}
			}
			path, pin := writeCSR(t, template, curve, tt.tamper)
			_, err := display.Approve(t.Context(), path, pin, "-")
			validation(t, err, "csr", tt.message)
		})
	}
}

func TestInstallRejectsWrongTrustOrKey(t *testing.T) {
	display, initialized := initDisplay(t)
	hub, req := requestHub(t)
	otherDisplay, otherCA := initDisplay(t)
	otherHub, otherReq := requestHub(t)
	bundle := filepath.Join(t.TempDir(), "bundle.pem")
	_, err := otherDisplay.Approve(t.Context(), req.CSRPath, req.CSRFingerprint, bundle)
	require.NoError(t, err)
	goodBundle := filepath.Join(t.TempDir(), "good.pem")
	_, err = display.Approve(t.Context(), req.CSRPath, req.CSRFingerprint, goodBundle)
	require.NoError(t, err)

	tests := []struct {
		name    string
		store   Store
		path    string
		pin     string
		message string
	}{
		{"missing CA pin", hub, goodBundle, "", "ca-fingerprint"},
		{"swapped CA", hub, bundle, initialized.CAFingerprint, "does not match"},
		{"wrong Hub key", otherHub, bundle, otherCA.CAFingerprint, "does not match hub.key"},
		{"missing Hub key", NewStore(t.TempDir()), goodBundle, initialized.CAFingerprint, "hub.key"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			_, err := tt.store.Install(t.Context(), tt.path, tt.pin)
			require.ErrorContains(t, err, tt.message)
		})
	}
	for _, dir := range []string{filepath.Dir(req.KeyPath), filepath.Dir(otherReq.KeyPath)} {
		assert.NoFileExists(t, filepath.Join(dir, "hub.pem"))
		assert.NoFileExists(t, filepath.Join(dir, "ca.pem"))
	}
}

func TestInstallRejectsMalformedBundles(t *testing.T) {
	display, initialized := initDisplay(t)
	hub, req := requestHub(t)
	approved, err := display.Approve(t.Context(), req.CSRPath, req.CSRFingerprint, "-")
	require.NoError(t, err)
	first, rest := pem.Decode(approved.Bundle)
	require.NotNil(t, first)
	ca := read(t, initialized.CACertPath)
	tests := []struct {
		name    string
		bundle  []byte
		message string
	}{
		{"empty", nil, "exactly two"},
		{"missing CA", pem.EncodeToMemory(first), "exactly two"},
		{"extra certificate", append(bytes.Clone(approved.Bundle), ca...), "exactly two"},
		{"reversed certificates", append(bytes.Clone(rest), pem.EncodeToMemory(first)...), "Hub leaf followed by its CA"},
		{"leading malformed certificate", append([]byte("-----BEGIN CERTIFICATE-----\nbad\n"), approved.Bundle...), "exactly two"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "bundle.pem")
			require.NoError(t, os.WriteFile(path, tt.bundle, 0o600))
			_, err := hub.Install(t.Context(), path, initialized.CAFingerprint)
			validation(t, err, "bundle", tt.message)
			assert.NoFileExists(t, filepath.Join(filepath.Dir(req.KeyPath), "hub.pem"))
		})
	}
}

func TestForceAndHostValidation(t *testing.T) {
	display, initialized := initDisplay(t)
	hub, req := requestHub(t)
	_, err := display.Init(t.Context(), "192.0.2.4", "", false)
	require.ErrorContains(t, err, "--force")
	_, err = hub.Request(t.Context(), "new-hub.example", false)
	require.ErrorContains(t, err, "--force")
	assert.Equal(t, req.CSRFingerprint, fingerprint(pemBlock(t, req.CSRPath).Bytes))
	assert.Equal(t, initialized.CAFingerprint, fingerprint(certificate(t, initialized.CACertPath).Raw))

	updated, err := display.Init(t.Context(), "192.0.2.4", "Another CA", true)
	require.NoError(t, err)
	assert.NotEqual(t, initialized.CAFingerprint, updated.CAFingerprint)
	assert.Equal(t, "Another CA", certificate(t, updated.CACertPath).Subject.CommonName)
	assert.Equal(t, []net.IP{net.ParseIP("192.0.2.4").To4()}, certificate(t, updated.DisplayCertPath).IPAddresses)
	updatedReq, err := hub.Request(t.Context(), "new-hub.example", true)
	require.NoError(t, err)
	assert.NotEqual(t, req.CSRFingerprint, updatedReq.CSRFingerprint)

	tests := []struct {
		name string
		host string
	}{
		{"empty", ""}, {"IP address", "192.0.2.4"}, {"unsafe path", "../hub"}, {"wildcard", "*.example"}, {"invalid label", "-hub.example"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			_, err := hub.Request(t.Context(), tt.host, true)
			validation(t, err, "host", "DNS hostname")
		})
	}
	_, err = display.Init(t.Context(), "", "", true)
	validation(t, err, "host", "IP address or DNS hostname")
}

func initDisplay(t *testing.T) (Store, InitResult) {
	t.Helper()
	s := NewStore(filepath.Join(t.TempDir(), "display"))
	result, err := s.Init(t.Context(), "display.example", "", false)
	require.NoError(t, err)
	return s, result
}

func requestHub(t *testing.T) (Store, RequestResult) {
	t.Helper()
	s := NewStore(filepath.Join(t.TempDir(), "hub"))
	result, err := s.Request(t.Context(), "hub.example", false)
	require.NoError(t, err)
	return s, result
}

func writeCSR(t *testing.T, template *x509.CertificateRequest, curve elliptic.Curve, tamper bool) (string, string) {
	t.Helper()
	key, err := ecdsa.GenerateKey(curve, rand.Reader)
	require.NoError(t, err)
	der, err := x509.CreateCertificateRequest(rand.Reader, template, key)
	require.NoError(t, err)
	if tamper {
		der[len(der)-1] ^= 1
	}
	path := filepath.Join(t.TempDir(), "input.csr")
	require.NoError(t, os.WriteFile(path, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE REQUEST", Bytes: der}), 0o600))
	return path, fingerprint(der)
}

func validation(t *testing.T, err error, field, message string) {
	t.Helper()
	var invalid *ValidationError
	require.ErrorAs(t, err, &invalid)
	assert.Equal(t, field, invalid.Field)
	assert.Contains(t, invalid.Message, message)
}

func read(t *testing.T, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(path)
	require.NoError(t, err)
	return data
}

func pemBlock(t *testing.T, path string) *pem.Block {
	t.Helper()
	block, rest := pem.Decode(read(t, path))
	require.NotNil(t, block)
	require.Empty(t, bytes.TrimSpace(rest))
	return block
}

func certificate(t *testing.T, path string) *x509.Certificate {
	t.Helper()
	cert, err := x509.ParseCertificate(pemBlock(t, path).Bytes)
	require.NoError(t, err)
	return cert
}

func tlsConfig(t *testing.T, ca, cert, key string) *tls.Config {
	t.Helper()
	pair, err := tls.LoadX509KeyPair(cert, key)
	require.NoError(t, err)
	roots := x509.NewCertPool()
	require.True(t, roots.AppendCertsFromPEM(read(t, ca)))
	return &tls.Config{Certificates: []tls.Certificate{pair}, RootCAs: roots, ClientCAs: roots, MinVersion: tls.VersionTLS13}
}

func handshake(t *testing.T, clientConfig, serverConfig *tls.Config) (tls.ConnectionState, tls.ConnectionState) {
	t.Helper()
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	a, b := net.Pipe()
	t.Cleanup(func() {
		assert.NoError(t, a.Close())
		assert.NoError(t, b.Close())
	})
	client, server := tls.Client(a, clientConfig), tls.Server(b, serverConfig)
	serverErr := make(chan error, 1)
	go func() { serverErr <- server.HandshakeContext(ctx) }()
	err := client.HandshakeContext(ctx)
	require.NoError(t, <-serverErr)
	require.NoError(t, err)
	return client.ConnectionState(), server.ConnectionState()
}

package enroll

import (
	"bytes"
	"context"
	"crypto/ecdsa"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
	"time"
)

type JoinOptions struct {
	Addr          string
	Token         string
	CAFingerprint string
	Host          string
	Force         bool
}

type JoinResult struct {
	InstallResult
	DisplayHost string `json:"display_host"`
	DisplayPort int    `json:"display_port"`
	ConfigPath  string `json:"config_path"`
}

// Join generates a Hub identity locally and installs it only after verification.
func (s Store) Join(ctx context.Context, opts JoinOptions) (JoinResult, error) {
	target, rawPort, err := net.SplitHostPort(opts.Addr)
	if err != nil || !validDisplayHost(target) {
		return JoinResult{}, &ValidationError{"addr", "use a Display host:port"}
	}
	port, err := strconv.ParseUint(rawPort, 10, 16)
	if err != nil || port == 0 {
		return JoinResult{}, &ValidationError{"addr", "use a port in 1-65535"}
	}
	if !validToken(opts.Token) {
		return JoinResult{}, &ValidationError{"token", "expected 64 hexadecimal digits"}
	}
	pin, err := normalizePin("ca-fingerprint", opts.CAFingerprint)
	if err != nil {
		return JoinResult{}, err
	}
	host := opts.Host
	if host == "" {
		host, err = DefaultHostname(ctx)
		if err != nil {
			return JoinResult{}, fmt.Errorf("set --host: %w", err)
		}
	}
	if !validDNS(host) {
		return JoinResult{}, &ValidationError{"host", "use a DNS hostname, not an IP address"}
	}
	result := JoinResult{
		InstallResult: InstallResult{
			Hostname: host, CAFingerprint: pin,
			KeyPath: s.path(hubKey), CertPath: s.path(hubCert), CACertPath: s.path(caCert),
		},
		ConfigPath: s.path(displayFile),
	}
	check := func() error { return s.checkJoinTargets(ctx, result, opts.Force) }
	if err := s.withLock(ctx, true, check); err != nil {
		return JoinResult{}, err
	}
	key, err := newKey()
	if err != nil {
		return JoinResult{}, err
	}
	csr, err := makeRequest(host, key)
	if err != nil {
		return JoinResult{}, fmt.Errorf("creating Hub CSR: %w", err)
	}
	reply, err := requestEnrollment(ctx, opts.Addr, target, pin, enrollmentRequest{
		Token: opts.Token, CSR: string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE REQUEST", Bytes: csr})),
	})
	if err != nil {
		return JoinResult{}, err
	}
	leaf, ca, err := verifyEnrollmentReply(reply, pin, host, &key.PublicKey)
	if err != nil {
		return JoinResult{}, err
	}
	keyPEM, err := encodeKey(key)
	if err != nil {
		return JoinResult{}, err
	}
	result.Expiry = leaf.NotAfter.UTC().Format(time.RFC3339)
	result.DisplayHost, result.DisplayPort = reply.DisplayHost, reply.DisplayPort
	config, err := json.Marshal(displayEndpoint{Host: reply.DisplayHost, Port: reply.DisplayPort})
	if err != nil {
		return JoinResult{}, fmt.Errorf("encoding Display endpoint: %w", err)
	}
	err = s.withLock(ctx, false, func() error {
		if err := check(); err != nil {
			return err
		}
		return writeFiles(ctx,
			fileWrite{result.KeyPath, keyPEM, 0o600, opts.Force},
			fileWrite{result.CertPath, certificatePEM(leaf.Raw), 0o600, opts.Force},
			fileWrite{result.CACertPath, certificatePEM(ca.Raw), 0o600, opts.Force},
			fileWrite{result.ConfigPath, config, 0o600, opts.Force},
		)
	})
	if err != nil {
		return JoinResult{}, err
	}
	return result, nil
}

func (s Store) checkJoinTargets(ctx context.Context, result JoinResult, force bool) error {
	for _, name := range []string{caKey, loopbackFile} {
		if _, err := os.Lstat(s.path(name)); !errors.Is(err, os.ErrNotExist) {
			if err != nil {
				return fmt.Errorf("checking for existing local trust: %w", err)
			}
			return &ValidationError{"dir", "join must run in the remote Hub's trust directory, not the Display's"}
		}
	}
	return checkTargets(ctx, force, result.KeyPath, result.CertPath, result.CACertPath, result.ConfigPath)
}

func requestEnrollment(ctx context.Context, addr, target, pin string, message enrollmentRequest) (enrollmentReply, error) {
	transport := &http.Transport{TLSClientConfig: &tls.Config{
		MinVersion: tls.VersionTLS13,
		// The private CA arrives in the handshake and is authenticated by the invitation pin below.
		InsecureSkipVerify: true,
		VerifyPeerCertificate: func(rawCerts [][]byte, _ [][]*x509.Certificate) error {
			return verifyEnrollmentPeer(rawCerts, target, pin)
		},
	}}
	defer transport.CloseIdleConnections()
	client := &http.Client{
		Transport: transport, Timeout: invitationLifetime,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	data, err := json.Marshal(message)
	if err != nil {
		return enrollmentReply{}, fmt.Errorf("encoding enrollment request: %w", err)
	}
	endpoint := url.URL{Scheme: "https", Host: addr, Path: "/enroll"}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint.String(), bytes.NewReader(data))
	if err != nil {
		return enrollmentReply{}, fmt.Errorf("creating enrollment request: %w", err)
	}
	req.Header.Set("Content-Type", "application/json")
	res, err := client.Do(req)
	if err != nil {
		return enrollmentReply{}, fmt.Errorf("contacting Display for enrollment: %w", err)
	}
	defer res.Body.Close()
	body, err := io.ReadAll(io.LimitReader(res.Body, messageLimit+1))
	if err != nil {
		return enrollmentReply{}, fmt.Errorf("reading enrollment response: %w", err)
	}
	if len(body) > messageLimit {
		return enrollmentReply{}, errors.New("enrollment response too large")
	}
	if res.StatusCode != http.StatusOK {
		return enrollmentReply{}, fmt.Errorf("enrollment failed (HTTP %d): %s", res.StatusCode, strings.TrimSpace(string(body)))
	}
	var reply enrollmentReply
	if err := decodeMessage(bytes.NewReader(body), &reply); err != nil {
		return enrollmentReply{}, fmt.Errorf("parsing enrollment response: %w", err)
	}
	return reply, nil
}

func verifyEnrollmentPeer(rawCerts [][]byte, target, pin string) error {
	if len(rawCerts) < 2 {
		return errors.New("enrollment server did not send its certificate and CA")
	}
	leaf, err := x509.ParseCertificate(rawCerts[0])
	if err != nil {
		return fmt.Errorf("parsing enrollment server certificate: %w", err)
	}
	roots, intermediates := x509.NewCertPool(), x509.NewCertPool()
	pinned := false
	for _, raw := range rawCerts[1:] {
		cert, err := x509.ParseCertificate(raw)
		if err != nil {
			return fmt.Errorf("parsing enrollment server chain: %w", err)
		}
		if cert.IsCA && fingerprint(raw) == pin {
			roots.AddCert(cert)
			pinned = true
		} else {
			intermediates.AddCert(cert)
		}
	}
	if !pinned {
		return &ValidationError{"ca-fingerprint", "enrollment server CA fingerprint does not match"}
	}
	if leaf.IsCA {
		return errors.New("enrollment server must present a leaf certificate")
	}
	if _, err := leaf.Verify(x509.VerifyOptions{DNSName: target, Roots: roots, Intermediates: intermediates}); err != nil {
		return fmt.Errorf("verifying enrollment server identity: %w", err)
	}
	return nil
}

func verifyEnrollmentReply(reply enrollmentReply, pin, host string, publicKey *ecdsa.PublicKey) (*x509.Certificate, *x509.Certificate, error) {
	bundle := []byte(reply.Cert + "\n" + reply.CA)
	leaf, ca, err := parseBundle(bundle)
	if err != nil {
		return nil, nil, err
	}
	if fingerprint(ca.Raw) != pin {
		return nil, nil, &ValidationError{"ca-fingerprint", "reply CA does not match the invitation"}
	}
	name, err := verifyHubLeaf(leaf, ca)
	if err != nil {
		return nil, nil, err
	}
	if !strings.EqualFold(strings.TrimSuffix(name, "."), strings.TrimSuffix(host, ".")) {
		return nil, nil, &ValidationError{"certificate", "does not match the requested Hub hostname"}
	}
	if !publicKey.Equal(leaf.PublicKey) {
		return nil, nil, &ValidationError{"certificate", "does not match the Hub key"}
	}
	if !validDisplayHost(reply.DisplayHost) || !validLocalPort(reply.DisplayPort) {
		return nil, nil, &ValidationError{"display endpoint", "expected an IP address or DNS hostname and a port in 1-65535"}
	}
	return leaf, ca, nil
}

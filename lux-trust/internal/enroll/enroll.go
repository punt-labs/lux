// Package enroll implements Lux machine enrollment using a personal CA.
package enroll

import (
	"context"
	"crypto/ecdsa"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"fmt"
	"net"
	"path/filepath"
	"time"
)

const (
	caKey       = "ca.key"
	caCert      = "ca.pem"
	displayKey  = "display.key"
	displayCert = "display.pem"
	hubKey      = "hub.key"
	hubCSR      = "hub.csr"
	hubCert     = "hub.pem"
)

// ValidationError reports a rejected enrollment input.
type ValidationError struct {
	Field   string
	Message string
}

func (e *ValidationError) Error() string { return e.Field + ": " + e.Message }

// Store is the directory containing one machine's trust material.
type Store struct{ dir string }

func NewStore(dir string) Store { return Store{dir: dir} }

type InitResult struct {
	CAFingerprint   string `json:"ca_fingerprint"`
	CAKeyPath       string `json:"ca_key_path"`
	CACertPath      string `json:"ca_cert_path"`
	DisplayKeyPath  string `json:"display_key_path"`
	DisplayCertPath string `json:"display_cert_path"`
}

func (s Store) Init(ctx context.Context, host, cn string, force bool) (InitResult, error) {
	ip := net.ParseIP(host)
	if ip == nil && !validDNS(host) {
		return InitResult{}, &ValidationError{"host", "use an IP address or DNS hostname"}
	}
	if cn == "" {
		cn = "Lux Personal CA"
	}
	result := InitResult{
		CAKeyPath: s.path(caKey), CACertPath: s.path(caCert),
		DisplayKeyPath: s.path(displayKey), DisplayCertPath: s.path(displayCert),
	}
	err := s.withLock(ctx, true, func() error {
		if err := checkTargets(ctx, force, result.CAKeyPath, result.CACertPath, result.DisplayKeyPath, result.DisplayCertPath); err != nil {
			return err
		}
		ca, err := newAuthority(cn, time.Now())
		if err != nil {
			return fmt.Errorf("creating personal CA: %w", err)
		}
		key, err := newKey()
		if err != nil {
			return fmt.Errorf("creating Display key: %w", err)
		}
		leaf, err := ca.issue(host, ip, &key.PublicKey, time.Now())
		if err != nil {
			return fmt.Errorf("issuing Display certificate: %w", err)
		}
		result.CAFingerprint = fingerprint(ca.cert.Raw)
		return saveDisplay(ctx, result, ca, key, leaf, force)
	})
	if err != nil {
		return InitResult{}, err
	}
	return result, nil
}

func saveDisplay(ctx context.Context, result InitResult, ca authority, key *ecdsa.PrivateKey, leaf []byte, force bool) error {
	caPEM, err := encodeKey(ca.key)
	if err != nil {
		return fmt.Errorf("encoding CA key: %w", err)
	}
	keyPEM, err := encodeKey(key)
	if err != nil {
		return fmt.Errorf("encoding Display key: %w", err)
	}
	return writeFiles(ctx,
		fileWrite{result.CAKeyPath, caPEM, 0o600, force},
		fileWrite{result.CACertPath, certificatePEM(ca.cert.Raw), 0o600, force},
		fileWrite{result.DisplayKeyPath, keyPEM, 0o600, force},
		fileWrite{result.DisplayCertPath, certificatePEM(leaf), 0o600, force},
	)
}

type RequestResult struct {
	Hostname       string `json:"hostname"`
	CSRFingerprint string `json:"csr_fingerprint"`
	KeyPath        string `json:"key_path"`
	CSRPath        string `json:"csr_path"`
}

func (s Store) Request(ctx context.Context, host string, force bool) (RequestResult, error) {
	if !validDNS(host) {
		return RequestResult{}, &ValidationError{"host", "use a DNS hostname, not an IP address"}
	}
	result := RequestResult{Hostname: host, KeyPath: s.path(hubKey), CSRPath: s.path(hubCSR)}
	err := s.withLock(ctx, true, func() error {
		if err := checkTargets(ctx, force, result.KeyPath); err != nil {
			return err
		}
		key, err := newKey()
		if err != nil {
			return fmt.Errorf("creating Hub key: %w", err)
		}
		der, err := makeRequest(host, key)
		if err != nil {
			return fmt.Errorf("creating Hub CSR: %w", err)
		}
		keyPEM, err := encodeKey(key)
		if err != nil {
			return fmt.Errorf("encoding Hub key: %w", err)
		}
		result.CSRFingerprint = fingerprint(der)
		return writeFiles(ctx,
			fileWrite{result.KeyPath, keyPEM, 0o600, force},
			fileWrite{result.CSRPath, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE REQUEST", Bytes: der}), 0o644, true},
		)
	})
	if err != nil {
		return RequestResult{}, err
	}
	return result, nil
}

func makeRequest(host string, key *ecdsa.PrivateKey) ([]byte, error) {
	return x509.CreateCertificateRequest(rand.Reader, &x509.CertificateRequest{
		Subject: pkix.Name{CommonName: commonName(host)}, DNSNames: []string{host},
	}, key)
}

type ApproveResult struct {
	Hostname       string `json:"hostname"`
	CSRFingerprint string `json:"csr_fingerprint"`
	CAFingerprint  string `json:"ca_fingerprint"`
	BundlePath     string `json:"bundle_path"`
	Bundle         []byte `json:"-"`
}

func (s Store) Approve(ctx context.Context, csrPath, pin, out string) (ApproveResult, error) {
	expected, err := normalizePin("fingerprint", pin)
	if err != nil {
		return ApproveResult{}, err
	}
	csr, host, pub, err := loadRequest(ctx, csrPath)
	if err != nil {
		return ApproveResult{}, err
	}
	actual := fingerprint(csr.Raw)
	if actual != expected {
		return ApproveResult{}, &ValidationError{"fingerprint", "does not match this CSR"}
	}
	if out == "" {
		out = filepath.Base(host) + "-bundle.pem"
	}
	result := ApproveResult{Hostname: host, CSRFingerprint: actual, BundlePath: out}
	err = s.withLock(ctx, false, func() error {
		now := time.Now()
		ca, err := s.loadAuthority(ctx, now)
		if err != nil {
			return err
		}
		der, err := ca.issue(host, nil, pub, now)
		if err != nil {
			return fmt.Errorf("issuing Hub certificate: %w", err)
		}
		result.CAFingerprint = fingerprint(ca.cert.Raw)
		bundle := append(certificatePEM(der), certificatePEM(ca.cert.Raw)...)
		if out == "-" {
			result.Bundle = bundle
			return nil
		}
		return writeFiles(ctx, fileWrite{out, bundle, 0o644, false})
	})
	if err != nil {
		return ApproveResult{}, err
	}
	return result, nil
}

type InstallResult struct {
	Hostname      string `json:"hostname"`
	Expiry        string `json:"expiry"`
	CAFingerprint string `json:"ca_fingerprint"`
	CACertPath    string `json:"ca_cert_path"`
	CertPath      string `json:"cert_path"`
	KeyPath       string `json:"key_path"`
}

func (s Store) Install(ctx context.Context, path, pin string) (InstallResult, error) {
	expected, err := normalizePin("ca-fingerprint", pin)
	if err != nil {
		return InstallResult{}, err
	}
	leaf, ca, err := loadBundle(ctx, path)
	if err != nil {
		return InstallResult{}, err
	}
	actual := fingerprint(ca.Raw)
	if actual != expected {
		return InstallResult{}, &ValidationError{"ca-fingerprint", "does not match this bundle's CA"}
	}
	host, err := verifyHubLeaf(leaf, ca)
	if err != nil {
		return InstallResult{}, err
	}
	result := InstallResult{
		Hostname: host, Expiry: leaf.NotAfter.UTC().Format(time.RFC3339), CAFingerprint: actual,
		KeyPath: s.path(hubKey), CertPath: s.path(hubCert), CACertPath: s.path(caCert),
	}
	err = s.withLock(ctx, false, func() error {
		key, err := loadKey(ctx, result.KeyPath)
		if err != nil {
			return err
		}
		if !key.PublicKey.Equal(leaf.PublicKey) {
			return &ValidationError{"bundle", "certificate does not match hub.key"}
		}
		return writeFiles(ctx,
			fileWrite{result.CertPath, certificatePEM(leaf.Raw), 0o600, true},
			fileWrite{result.CACertPath, certificatePEM(ca.Raw), 0o600, true},
		)
	})
	if err != nil {
		return InstallResult{}, err
	}
	return result, nil
}

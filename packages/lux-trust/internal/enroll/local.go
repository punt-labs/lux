package enroll

import (
	"context"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"time"
)

const (
	loopbackHost = "127.0.0.1"
	loopbackFile = "loopback.json"
)

type localEndpoint struct {
	Host string `json:"host"`
	Port int    `json:"port"`
}

type LocalResult struct {
	Created         bool   `json:"created"`
	DisplayHost     string `json:"display_host"`
	DisplayPort     int    `json:"display_port"`
	HubHostname     string `json:"hub_hostname"`
	CAFingerprint   string `json:"ca_fingerprint"`
	CAKeyPath       string `json:"ca_key_path"`
	CACertPath      string `json:"ca_cert_path"`
	DisplayKeyPath  string `json:"display_key_path"`
	DisplayCertPath string `json:"display_cert_path"`
	HubKeyPath      string `json:"hub_key_path"`
	HubCertPath     string `json:"hub_cert_path"`
	ConfigPath      string `json:"config_path"`
}

// Local provisions or reuses the credentials for a single-host mTLS connection.
func (s Store) Local(ctx context.Context, host string, port int, cn string, force bool) (LocalResult, error) {
	if !validDNS(host) {
		return LocalResult{}, &ValidationError{"host", "use a DNS hostname, not an IP address"}
	}
	if !validLocalPort(port) {
		return LocalResult{}, &ValidationError{"port", "use a port in 1-65535"}
	}
	if cn == "" {
		cn = "Lux Personal CA"
	}
	result := LocalResult{
		DisplayHost: loopbackHost, DisplayPort: port, HubHostname: host,
		CAKeyPath: s.path(caKey), CACertPath: s.path(caCert),
		DisplayKeyPath: s.path(displayKey), DisplayCertPath: s.path(displayCert),
		HubKeyPath: s.path(hubKey), HubCertPath: s.path(hubCert), ConfigPath: s.path(loopbackFile),
	}
	err := s.withLock(ctx, true, func() error {
		if !force {
			exists, err := result.existing()
			if err != nil {
				return err
			}
			if exists {
				return result.reuse(ctx)
			}
		}
		return result.create(ctx, cn, force)
	})
	if err != nil {
		return LocalResult{}, err
	}
	return result, nil
}

func validLocalPort(port int) bool { return port >= 1 && port <= 65535 }

func (r LocalResult) existing() (bool, error) {
	paths := [...]string{r.CAKeyPath, r.CACertPath, r.DisplayKeyPath, r.DisplayCertPath, r.HubKeyPath, r.HubCertPath, r.ConfigPath}
	found := 0
	for _, path := range paths {
		info, err := os.Lstat(path)
		switch {
		case errors.Is(err, os.ErrNotExist):
			continue
		case err != nil:
			return false, fmt.Errorf("checking trust file: %w", err)
		case !info.Mode().IsRegular():
			return false, &ValidationError{path, "not a regular trust file; use --force to replace credentials"}
		}
		found++
	}
	if found != 0 && found != len(paths) {
		return false, &ValidationError{filepath.Dir(r.ConfigPath), "partial trust material already exists; use --force to replace credentials"}
	}
	return found == len(paths), nil
}

func (r *LocalResult) reuse(ctx context.Context) error {
	data, err := readFile(ctx, r.ConfigPath)
	if err != nil {
		return err
	}
	var endpoint localEndpoint
	if err := json.Unmarshal(data, &endpoint); err != nil {
		return fmt.Errorf("parsing %s: %w", r.ConfigPath, err)
	}
	if endpoint.Host != loopbackHost || !validLocalPort(endpoint.Port) {
		return &ValidationError{r.ConfigPath, "expected 127.0.0.1 and a port in 1-65535"}
	}
	ca, err := readLocalCertificate(ctx, r.CACertPath)
	if err != nil {
		return err
	}
	hub, err := readLocalCertificate(ctx, r.HubCertPath)
	if err != nil {
		return err
	}
	if len(hub.DNSNames) != 1 || !validDNS(hub.DNSNames[0]) {
		return &ValidationError{r.HubCertPath, "expected one Hub DNS hostname"}
	}
	r.DisplayHost = endpoint.Host
	r.DisplayPort = endpoint.Port
	r.HubHostname = hub.DNSNames[0]
	r.CAFingerprint = fingerprint(ca.Raw)
	return nil
}

func readLocalCertificate(ctx context.Context, path string) (*x509.Certificate, error) {
	data, err := readFile(ctx, path)
	if err != nil {
		return nil, err
	}
	block, rest := decodeBlock(data, "CERTIFICATE")
	if block == nil || len(rest) != 0 {
		return nil, &ValidationError{path, "expected one certificate"}
	}
	cert, err := x509.ParseCertificate(block.Bytes)
	if err != nil {
		return nil, fmt.Errorf("parsing %s: %w", path, err)
	}
	return cert, nil
}

func (r *LocalResult) create(ctx context.Context, cn string, force bool) error {
	now := time.Now()
	ca, err := newAuthority(cn, now)
	if err != nil {
		return fmt.Errorf("creating personal CA: %w", err)
	}
	caPEM, err := encodeKey(ca.key)
	if err != nil {
		return fmt.Errorf("encoding CA key: %w", err)
	}
	displayPEM, displayLeaf, err := localLeaf(ca, r.DisplayHost, net.ParseIP(r.DisplayHost), now)
	if err != nil {
		return fmt.Errorf("creating Display identity: %w", err)
	}
	hubPEM, hubLeaf, err := localLeaf(ca, r.HubHostname, nil, now)
	if err != nil {
		return fmt.Errorf("creating Hub identity: %w", err)
	}
	config, err := json.Marshal(localEndpoint{Host: r.DisplayHost, Port: r.DisplayPort})
	if err != nil {
		return fmt.Errorf("encoding loopback endpoint: %w", err)
	}
	if err := writeFiles(ctx,
		fileWrite{r.CAKeyPath, caPEM, 0o600, force},
		fileWrite{r.CACertPath, certificatePEM(ca.cert.Raw), 0o600, force},
		fileWrite{r.DisplayKeyPath, displayPEM, 0o600, force},
		fileWrite{r.DisplayCertPath, displayLeaf, 0o600, force},
		fileWrite{r.HubKeyPath, hubPEM, 0o600, force},
		fileWrite{r.HubCertPath, hubLeaf, 0o600, force},
		fileWrite{r.ConfigPath, config, 0o600, force},
	); err != nil {
		return err
	}
	r.Created = true
	r.CAFingerprint = fingerprint(ca.cert.Raw)
	return nil
}

func localLeaf(ca authority, host string, ip net.IP, now time.Time) ([]byte, []byte, error) {
	key, err := newKey()
	if err != nil {
		return nil, nil, err
	}
	der, err := ca.issue(host, ip, &key.PublicKey, now)
	if err != nil {
		return nil, nil, err
	}
	pem, err := encodeKey(key)
	if err != nil {
		return nil, nil, err
	}
	return pem, certificatePEM(der), nil
}

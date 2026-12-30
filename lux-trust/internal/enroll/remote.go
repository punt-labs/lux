package enroll

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/netip"
	"os"
	"time"
)

const (
	displayFile        = "display.json"
	DefaultDisplayPort = 18443
	DefaultEnrollPort  = 18444
)

type displayEndpoint struct {
	Host string `json:"host"`
	Port int    `json:"port"`
}

func validDisplayHost(host string) bool { return net.ParseIP(host) != nil || validDNS(host) }

var displayBindNetworks = [...]netip.Prefix{
	netip.MustParsePrefix("127.0.0.0/8"),
	netip.MustParsePrefix("10.0.0.0/8"),
	netip.MustParsePrefix("172.16.0.0/12"),
	netip.MustParsePrefix("192.168.0.0/16"),
	netip.MustParsePrefix("100.64.0.0/10"),
	netip.MustParsePrefix("::1/128"),
	netip.MustParsePrefix("fc00::/7"),
}

func validateDisplayBindHost(host string) error {
	ip, err := netip.ParseAddr(host)
	if err != nil && validDNS(host) {
		return nil
	}
	for _, network := range displayBindNetworks {
		if network.Contains(ip) {
			return nil
		}
	}
	return &ValidationError{"host", "use a DNS hostname or a private or loopback IP address"}
}

type preparedRemote struct {
	ca            authority
	caFingerprint string
	identity      tls.Certificate
	endpoint      displayEndpoint
	writes        []fileWrite
	newKey        bool
}

// PrepareRemote extends the Display identity in memory without publishing it.
// A zero port takes the loopback port, if present, or DefaultDisplayPort.
func (s Store) PrepareRemote(ctx context.Context, host string, port int) (preparedRemote, error) {
	if err := validateDisplayBindHost(host); err != nil {
		return preparedRemote{}, err
	}
	if port != 0 && !validLocalPort(port) {
		return preparedRemote{}, &ValidationError{"port", "use a port in 1-65535"}
	}
	var prepared preparedRemote
	err := s.withLock(ctx, false, func() error {
		loopback, err := s.loopbackEndpoint(ctx)
		if err != nil {
			return err
		}
		var extraIP net.IP
		if loopback != nil {
			extraIP = net.ParseIP(loopback.Host)
			if port == 0 {
				port = loopback.Port
			}
		}
		if port == 0 {
			port = DefaultDisplayPort
		}
		prepared, err = s.prepareRemoteLocked(ctx, displayEndpoint{Host: host, Port: port}, extraIP)
		return err
	})
	return prepared, err
}

func (s Store) loopbackEndpoint(ctx context.Context) (*localEndpoint, error) {
	path := s.path(loopbackFile)
	data, err := readFile(ctx, path)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var endpoint localEndpoint
	if err := json.Unmarshal(data, &endpoint); err != nil {
		return nil, fmt.Errorf("parsing %s: %w", path, err)
	}
	if endpoint.Host != loopbackHost || !validLocalPort(endpoint.Port) {
		return nil, &ValidationError{path, "expected 127.0.0.1 and a port in 1-65535"}
	}
	return &endpoint, nil
}

func (s Store) prepareRemoteLocked(ctx context.Context, endpoint displayEndpoint, extraIP net.IP) (preparedRemote, error) {
	now := time.Now()
	ca, err := s.loadAuthority(ctx, now)
	if err != nil {
		return preparedRemote{}, err
	}
	keyPath := s.path(displayKey)
	key, err := loadKey(ctx, keyPath)
	var writes []fileWrite
	newDisplayKey := errors.Is(err, os.ErrNotExist)
	if newDisplayKey {
		key, err = newKey()
		if err != nil {
			return preparedRemote{}, err
		}
		data, err := encodeKey(key)
		if err != nil {
			return preparedRemote{}, err
		}
		writes = append(writes, fileWrite{keyPath, data, 0o600, false})
	} else if err != nil {
		return preparedRemote{}, err
	}
	leaf, err := ca.issueLeaf(endpoint.Host, net.ParseIP(endpoint.Host), extraIP, &key.PublicKey, now)
	if err != nil {
		return preparedRemote{}, err
	}
	config, err := json.Marshal(endpoint)
	if err != nil {
		return preparedRemote{}, fmt.Errorf("encoding Display endpoint: %w", err)
	}
	writes = append(writes,
		fileWrite{s.path(displayCert), certificatePEM(leaf), 0o600, true},
		fileWrite{s.path(displayFile), config, 0o600, true},
	)
	return preparedRemote{
		ca: ca, caFingerprint: fingerprint(ca.cert.Raw), endpoint: endpoint, writes: writes, newKey: newDisplayKey,
		identity: tls.Certificate{Certificate: [][]byte{leaf, ca.cert.Raw}, PrivateKey: key},
	}, nil
}

func (s Store) publishRemote(ctx context.Context, prepared preparedRemote) error {
	return s.withLock(ctx, false, func() error {
		ca, err := s.loadAuthority(ctx, time.Now())
		if err != nil {
			return err
		}
		if fingerprint(ca.cert.Raw) != prepared.caFingerprint {
			return &ValidationError{"ca", "changed during enrollment; start a new invitation"}
		}
		// When no key existed, the first staged write creates it without replacing one.
		if !prepared.newKey {
			key, err := loadKey(ctx, s.path(displayKey))
			if err != nil {
				return err
			}
			if !key.Equal(prepared.identity.PrivateKey) {
				return &ValidationError{"display key", "changed during enrollment; start a new invitation"}
			}
		}
		return writeFiles(ctx, prepared.writes...)
	})
}

package enroll

import (
	"bytes"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/asn1"
	"encoding/hex"
	"encoding/pem"
	"fmt"
	"net"
	"strings"
	"time"
)

const (
	clockSkew    = 5 * time.Minute
	leafValidity = 365 * 24 * time.Hour
)

var oidSAN = asn1.ObjectIdentifier{2, 5, 29, 17}

type authority struct {
	cert *x509.Certificate
	key  *ecdsa.PrivateKey
}

func newAuthority(cn string, now time.Time) (authority, error) {
	key, err := newKey()
	if err != nil {
		return authority{}, fmt.Errorf("generating CA key: %w", err)
	}
	template := &x509.Certificate{
		Subject:               pkix.Name{CommonName: commonName(cn)},
		NotBefore:             now.Add(-clockSkew),
		NotAfter:              now.AddDate(10, 0, 0),
		BasicConstraintsValid: true,
		IsCA:                  true,
		MaxPathLenZero:        true,
		KeyUsage:              x509.KeyUsageCertSign | x509.KeyUsageCRLSign,
	}
	der, err := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
	if err != nil {
		return authority{}, fmt.Errorf("signing CA certificate: %w", err)
	}
	cert, err := x509.ParseCertificate(der)
	if err != nil {
		return authority{}, fmt.Errorf("parsing CA certificate: %w", err)
	}
	return authority{cert: cert, key: key}, nil
}

func (a authority) issue(host string, ip net.IP, pub *ecdsa.PublicKey, now time.Time) ([]byte, error) {
	return a.issueLeaf(host, ip, nil, pub, now)
}

func (a authority) issueLeaf(host string, ip, extraIP net.IP, pub *ecdsa.PublicKey, now time.Time) ([]byte, error) {
	notBefore := now.Add(-clockSkew)
	notAfter := notBefore.Add(leafValidity)
	if a.cert.NotAfter.Before(notAfter) {
		notAfter = a.cert.NotAfter
	}
	point, err := x509.MarshalPKIXPublicKey(pub)
	if err != nil {
		return nil, fmt.Errorf("marshaling leaf public key: %w", err)
	}
	subjectKeyID := sha256.Sum256(point)
	template := &x509.Certificate{
		Subject:               pkix.Name{CommonName: commonName(host)},
		NotBefore:             notBefore,
		NotAfter:              notAfter,
		BasicConstraintsValid: true,
		KeyUsage:              x509.KeyUsageDigitalSignature,
		ExtKeyUsage:           []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth, x509.ExtKeyUsageClientAuth},
		SubjectKeyId:          subjectKeyID[:20],
		AuthorityKeyId:        a.cert.SubjectKeyId,
	}
	if ip == nil {
		template.DNSNames = []string{host}
	} else {
		template.IPAddresses = []net.IP{ip}
	}
	if extraIP != nil && !extraIP.Equal(ip) {
		template.IPAddresses = append(template.IPAddresses, extraIP)
	}
	der, err := x509.CreateCertificate(rand.Reader, template, a.cert, pub, a.key)
	if err != nil {
		return nil, fmt.Errorf("signing leaf certificate: %w", err)
	}
	return der, nil
}

func newKey() (*ecdsa.PrivateKey, error) {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, fmt.Errorf("generating P-256 key: %w", err)
	}
	return key, nil
}

func encodeKey(key *ecdsa.PrivateKey) ([]byte, error) {
	der, err := x509.MarshalPKCS8PrivateKey(key)
	if err != nil {
		return nil, fmt.Errorf("marshaling PKCS#8 key: %w", err)
	}
	return pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der}), nil
}

func certificatePEM(der []byte) []byte {
	return pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})
}

func commonName(name string) string {
	const maxCommonName = 64
	runes := []rune(name)
	return string(runes[:min(len(runes), maxCommonName)])
}

func validDNS(host string) bool {
	name := strings.TrimSuffix(host, ".")
	if name == "" || len(name) > 253 || net.ParseIP(name) != nil {
		return false
	}
	for label := range strings.SplitSeq(name, ".") {
		if label == "" || len(label) > 63 || label[0] == '-' || label[len(label)-1] == '-' {
			return false
		}
		for i := range len(label) {
			ch := label[i]
			if !(ch >= 'a' && ch <= 'z' || ch >= 'A' && ch <= 'Z' || ch >= '0' && ch <= '9' || ch == '-') {
				return false
			}
		}
	}
	return true
}

func fingerprint(der []byte) string {
	sum := sha256.Sum256(der)
	return "sha256:" + hex.EncodeToString(sum[:])
}

func normalizePin(field, pin string) (string, error) {
	pin = strings.ToLower(pin)
	value, ok := strings.CutPrefix(pin, "sha256:")
	if !ok || len(value) != sha256.Size*2 {
		return "", &ValidationError{field, "use sha256: followed by 64 hex digits"}
	}
	if _, err := hex.DecodeString(value); err != nil {
		return "", &ValidationError{field, "use sha256: followed by 64 hex digits"}
	}
	return pin, nil
}

func decodeBlock(data []byte, kind string) (*pem.Block, []byte) {
	data = bytes.TrimSpace(data)
	if !bytes.HasPrefix(data, []byte("-----BEGIN "+kind+"-----")) {
		return nil, nil
	}
	size := len(data)
	if next := bytes.Index(data[1:], []byte("-----BEGIN ")); next >= 0 {
		size = next + 1
	}
	block, rest := pem.Decode(data[:size])
	if block == nil || block.Type != kind || len(block.Headers) != 0 || len(bytes.TrimSpace(rest)) != 0 {
		return nil, nil
	}
	return block, data[size:]
}

func loadKey(ctx context.Context, path string) (*ecdsa.PrivateKey, error) {
	data, err := readFile(ctx, path)
	if err != nil {
		return nil, err
	}
	block, rest := decodeBlock(data, "PRIVATE KEY")
	if block == nil || len(rest) != 0 {
		return nil, fmt.Errorf("%s: expected one PKCS#8 private key", path)
	}
	private, err := x509.ParsePKCS8PrivateKey(block.Bytes)
	if err != nil {
		return nil, fmt.Errorf("parsing %s: %w", path, err)
	}
	key, ok := private.(*ecdsa.PrivateKey)
	if !ok || key.Curve != elliptic.P256() {
		return nil, fmt.Errorf("%s: expected an ECDSA P-256 key", path)
	}
	return key, nil
}

func (s Store) loadAuthority(ctx context.Context, now time.Time) (authority, error) {
	key, err := loadKey(ctx, s.path(caKey))
	if err != nil {
		return authority{}, err
	}
	path := s.path(caCert)
	data, err := readFile(ctx, path)
	if err != nil {
		return authority{}, err
	}
	block, rest := decodeBlock(data, "CERTIFICATE")
	if block == nil || len(rest) != 0 {
		return authority{}, &ValidationError{caCert, "expected one CA certificate"}
	}
	cert, err := x509.ParseCertificate(block.Bytes)
	if err != nil {
		return authority{}, fmt.Errorf("parsing %s: %w", path, err)
	}
	switch {
	case !cert.IsCA || cert.KeyUsage&x509.KeyUsageCertSign == 0:
		return authority{}, &ValidationError{caCert, "not a signing CA"}
	case !key.PublicKey.Equal(cert.PublicKey):
		return authority{}, &ValidationError{caCert, "certificate does not match ca.key"}
	case now.Before(cert.NotBefore) || !now.Before(cert.NotAfter):
		return authority{}, &ValidationError{caCert, "CA certificate is not currently valid"}
	}
	return authority{cert: cert, key: key}, nil
}

func loadRequest(ctx context.Context, path string) (*x509.CertificateRequest, string, *ecdsa.PublicKey, error) {
	data, err := readFile(ctx, path)
	if err != nil {
		return nil, "", nil, err
	}
	return parseRequest(data)
}

func parseRequest(data []byte) (*x509.CertificateRequest, string, *ecdsa.PublicKey, error) {
	block, rest := decodeBlock(data, "CERTIFICATE REQUEST")
	if block == nil || len(rest) != 0 {
		return nil, "", nil, &ValidationError{"csr", "expected one PEM certificate request"}
	}
	csr, err := x509.ParseCertificateRequest(block.Bytes)
	if err != nil {
		return nil, "", nil, &ValidationError{"csr", "invalid certificate request"}
	}
	pub, ok := csr.PublicKey.(*ecdsa.PublicKey)
	if !ok || pub.Curve != elliptic.P256() {
		return nil, "", nil, &ValidationError{"csr", "use an ECDSA P-256 key"}
	}
	if err := csr.CheckSignature(); err != nil {
		return nil, "", nil, &ValidationError{"csr", "signature check failed"}
	}
	host, err := singleDNS("csr", csr.Extensions)
	if err != nil {
		return nil, "", nil, err
	}
	return csr, host, pub, nil
}

func singleDNS(field string, extensions []pkix.Extension) (string, error) {
	var host string
	for _, ext := range extensions {
		if !ext.Id.Equal(oidSAN) {
			continue
		}
		var names []asn1.RawValue
		rest, err := asn1.Unmarshal(ext.Value, &names)
		if host != "" || err != nil || len(rest) != 0 || len(names) != 1 ||
			names[0].Class != asn1.ClassContextSpecific || names[0].Tag != 2 || names[0].IsCompound {
			return "", &ValidationError{field, "expected exactly one DNS SAN and no other SANs"}
		}
		host = string(names[0].Bytes)
		if !validDNS(host) {
			return "", &ValidationError{field, "SAN must be a DNS hostname"}
		}
	}
	if host == "" {
		return "", &ValidationError{field, "expected exactly one DNS SAN and no other SANs"}
	}
	return host, nil
}

func loadBundle(ctx context.Context, path string) (*x509.Certificate, *x509.Certificate, error) {
	data, err := readFile(ctx, path)
	if err != nil {
		return nil, nil, err
	}
	return parseBundle(data)
}

func parseBundle(data []byte) (*x509.Certificate, *x509.Certificate, error) {
	first, rest := decodeBlock(data, "CERTIFICATE")
	second, rest := decodeBlock(rest, "CERTIFICATE")
	if first == nil || second == nil || len(rest) != 0 {
		return nil, nil, &ValidationError{"bundle", "expected exactly two PEM certificates: Hub, then CA"}
	}
	leaf, err := x509.ParseCertificate(first.Bytes)
	if err != nil {
		return nil, nil, &ValidationError{"bundle", "invalid Hub certificate"}
	}
	ca, err := x509.ParseCertificate(second.Bytes)
	if err != nil {
		return nil, nil, &ValidationError{"bundle", "invalid CA certificate"}
	}
	if leaf.IsCA || !ca.IsCA {
		return nil, nil, &ValidationError{"bundle", "expected a Hub leaf followed by its CA"}
	}
	return leaf, ca, nil
}

func verifyHubLeaf(leaf, ca *x509.Certificate) (string, error) {
	roots := x509.NewCertPool()
	roots.AddCert(ca)
	_, err := leaf.Verify(x509.VerifyOptions{Roots: roots, KeyUsages: []x509.ExtKeyUsage{x509.ExtKeyUsageClientAuth}})
	if err != nil {
		return "", fmt.Errorf("verifying Hub certificate: %w", err)
	}
	return singleDNS("bundle", leaf.Extensions)
}

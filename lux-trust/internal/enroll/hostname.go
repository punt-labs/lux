package enroll

import (
	"context"
	"fmt"
	"net"
	"os"
	"strings"
)

// DefaultHostname prefers a fully qualified DNS name, like the Hub does.
func DefaultHostname(ctx context.Context) (string, error) {
	return defaultHostname(ctx, os.Hostname, net.DefaultResolver.LookupHost, net.DefaultResolver.LookupAddr)
}

func defaultHostname(ctx context.Context, hostname func() (string, error), lookupHost, lookupAddr func(context.Context, string) ([]string, error)) (string, error) {
	host, err := hostname()
	if err != nil {
		return "", fmt.Errorf("reading system hostname: %w", err)
	}
	fallback := host
	if validDNS(host) {
		fallback = strings.ToLower(host)
	}
	if strings.Contains(host, ".") {
		return fallback, nil
	}
	addresses, err := lookupHost(ctx, host)
	if err != nil || len(addresses) == 0 {
		return fallback, nil
	}
	names, err := lookupAddr(ctx, addresses[0])
	if err != nil {
		return fallback, nil
	}
	canonical := ""
	for _, name := range names {
		name = strings.TrimSuffix(name, ".")
		lower := strings.ToLower(name)
		if !validDNS(name) || strings.HasSuffix(lower, ".in-addr.arpa") || strings.HasSuffix(lower, ".ip6.arpa") {
			continue
		}
		if strings.Contains(name, ".") {
			return lower, nil
		}
		if canonical == "" {
			canonical = lower
		}
	}
	if canonical != "" {
		return canonical, nil
	}
	return fallback, nil
}

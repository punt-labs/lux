package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const probeTimeout = 2 * time.Second

func hubRestartBlocker(ctx context.Context, root string) (string, error) {
	data, err := os.ReadFile(filepath.Join(root, "hub.port"))
	if err != nil {
		return "", fmt.Errorf("reading Hub port: %w", err)
	}
	port, err := strconv.ParseUint(strings.TrimSpace(string(data)), 10, 16)
	if err != nil || port == 0 {
		return "", errors.New("invalid hub.port value")
	}
	base := "http://127.0.0.1:" + strconv.FormatUint(port, 10)
	client := &http.Client{
		Transport:     &http.Transport{DisableKeepAlives: true},
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		Timeout:       probeTimeout,
	}
	var health struct {
		Status   string
		Sessions *int
	}
	if err := readHubState(ctx, client, base+"/health", &health); err != nil {
		return "", fmt.Errorf("checking Hub sessions: %w", err)
	}
	if health.Status != "ok" || health.Sessions == nil || *health.Sessions < 0 {
		return "", errors.New("health endpoint did not report a valid session count")
	}
	if *health.Sessions > 0 {
		return "active sessions", nil
	}
	var listing struct {
		Kind   string
		Scenes *[]json.RawMessage
	}
	if err := readHubState(ctx, client, base+"/scenes", &listing); err != nil {
		return "", fmt.Errorf("checking Hub scenes: %w", err)
	}
	if listing.Kind != "ok" || listing.Scenes == nil {
		return "", errors.New("scenes endpoint did not report a valid scene list")
	}
	if len(*listing.Scenes) > 0 {
		return "active scenes", nil
	}
	return "", nil
}

func readHubState(ctx context.Context, client *http.Client, url string, result any) error {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return err
	}
	response, err := client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return fmt.Errorf("endpoint returned HTTP %d", response.StatusCode)
	}
	const maxBody = 1 << 20
	data, err := io.ReadAll(io.LimitReader(response.Body, maxBody+1))
	if err != nil {
		return err
	}
	if len(data) > maxBody {
		return errors.New("endpoint response was too large")
	}
	return json.Unmarshal(data, result)
}

func terminalRunning(ctx context.Context, root string) (bool, error) {
	path := filepath.Join(root, "pty", "luxd-pty.sock")
	paths := []string{path}
	if override := os.Getenv("LUX_PTY_SOCKET"); override != "" && override != path {
		paths = append(paths, override)
	}
	dialer := net.Dialer{Timeout: probeTimeout}
	for _, path := range paths {
		info, err := os.Stat(path)
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return false, err
		}
		if info.Mode()&os.ModeSocket == 0 {
			return false, fmt.Errorf("terminal socket path %q is not a socket", path)
		}
		conn, err := dialer.DialContext(ctx, "unix", path)
		if err == nil {
			_ = conn.Close()
			return true, nil
		}
		if !errors.Is(err, os.ErrNotExist) && !errors.Is(err, syscall.ECONNREFUSED) {
			return false, err
		}
	}
	return false, nil
}

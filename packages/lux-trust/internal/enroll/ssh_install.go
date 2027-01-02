package enroll

import (
	"bytes"
	"cmp"
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"regexp"
	"strings"
	"time"
)

var releaseVersion = regexp.MustCompile(`^[0-9]+\.[0-9]+\.[0-9]+$`)

const installCommand = "/bin/sh -s -- --no-display --plugins none --non-interactive"

func (opts SSHOptions) validateInstaller() error {
	if opts.Installer != "" && !opts.Install {
		return &ValidationError{Field: "installer", Message: "requires --install"}
	}
	if opts.Install && opts.Destination == "" {
		return &ValidationError{Field: "install", Message: "requires --ssh"}
	}
	if strings.HasPrefix(strings.ToLower(opts.Installer), "http://") {
		return &ValidationError{Field: "installer", Message: "use an https:// URL or local file path"}
	}
	if opts.Install && opts.Installer == "" && !releaseVersion.MatchString(strings.TrimPrefix(opts.Version, "v")) {
		return &ValidationError{Field: "installer", Message: "development build has no release installer; pass --installer <path-or-url>"}
	}
	return nil
}

func (opts SSHOptions) installProbe() string {
	const probe = `PATH="${PATH:+$PATH:}$HOME/.local/bin"
found() {
    case "$1" in
        */*) [ -x "$1" ] && [ ! -d "$1" ];;
        *) command -v -- "$1" >/dev/null;;
    esac
}
if found "$1"; then
    echo present
elif found lux-trust; then
    echo different-trust
elif found "$2" || found lux; then
    echo lux-only
else
    echo absent
fi`
	return "/bin/sh -c " + shellQuote(probe) + " sh " +
		shellQuote(cmp.Or(opts.RemoteBin, "lux-trust")) + " " + shellQuote(cmp.Or(opts.RemoteLuxBin, "lux"))
}

func (opts SSHOptions) ensureInstalled(ctx context.Context) (string, error) {
	run := opts.runner()
	var probe bytes.Buffer
	stderr, err := run(ctx, opts.commandArgs("yes", opts.installProbe()), nil, &probe)
	if err != nil {
		return "", installSSHError("probing Lux over SSH", stderr, err)
	}
	switch strings.TrimSpace(probe.String()) {
	case "present":
		return "reused", nil
	case "different-trust":
		return "", errors.New("remote host already has lux-trust installed; use its executable rather than installing again")
	case "lux-only":
		return "", errors.New("remote host already has lux installed without lux-trust; upgrade it explicitly before pairing")
	case "absent":
	default:
		return "", errors.New("probing Lux over SSH: unexpected response")
	}

	installer, err := opts.loadInstaller(ctx)
	if err != nil {
		return "", fmt.Errorf("loading Lux installer: %w", err)
	}
	if len(bytes.TrimSpace(installer)) == 0 {
		return "", errors.New("loading Lux installer: empty script")
	}
	var output bytes.Buffer
	stderr, err = run(ctx, opts.commandArgs("no", installCommand), bytes.NewReader(installer), &output)
	if err != nil {
		diagnostics := bytes.Join([][]byte{output.Bytes(), stderr}, []byte("\n"))
		return "", installSSHError("installing Lux over SSH", diagnostics, err)
	}
	return "installed", nil
}

func (opts SSHOptions) loadInstaller(ctx context.Context) ([]byte, error) {
	source := opts.Installer
	if source == "" {
		source = fmt.Sprintf("https://raw.githubusercontent.com/punt-labs/lux/v%s/install.sh", strings.TrimPrefix(opts.Version, "v"))
	} else if !strings.HasPrefix(source, "https://") {
		return os.ReadFile(source)
	}
	if opts.fetch != nil {
		return opts.fetch(ctx, source)
	}
	return fetchInstaller(ctx, source)
}

func fetchInstaller(ctx context.Context, source string) ([]byte, error) {
	const maxInstallerSize = 1 << 20
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, source, nil)
	if err != nil {
		return nil, err
	}
	client := &http.Client{
		Timeout: time.Minute,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			if req.URL.Scheme != "https" || len(via) >= 10 {
				return errors.New("installer download requires HTTPS and fewer than ten redirects")
			}
			return nil
		},
	}
	response, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("installer download returned HTTP %d", response.StatusCode)
	}
	script, err := io.ReadAll(io.LimitReader(response.Body, maxInstallerSize+1))
	if err != nil {
		return nil, err
	}
	if len(script) > maxInstallerSize {
		return nil, errors.New("installer download exceeded 1 MiB")
	}
	return script, nil
}

func installSSHError(action string, stderr []byte, err error) error {
	if diagnostic := strings.TrimSpace(string(stderr)); diagnostic != "" {
		return fmt.Errorf("%s: %w: %s", action, err, diagnostic)
	}
	return fmt.Errorf("%s: %w", action, err)
}

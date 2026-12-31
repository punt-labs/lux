package enroll

import (
	"bytes"
	"context"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func TestSSHEnrollment(t *testing.T) {
	for _, tt := range []struct {
		name, answer, failure, wantErr string
		probe, installErr, wantInstall string
	}{
		{name: "approved", answer: "y\n"},
		{name: "rejected", answer: "n\n", wantErr: "hub enrollment not approved"},
		{name: "failed before joining", failure: "connection refused", wantErr: "connection refused"},
		{name: "exited without joining", failure: "success", wantErr: "SSH exited before completing Hub enrollment"},
		{name: "failed after signing", answer: "y\n", failure: "remote install failed", wantErr: "remote install failed"},
		{name: "clean host", probe: "absent", answer: "y\n", wantInstall: "installed"},
		{name: "reused host", probe: "present", answer: "y\n", wantInstall: "reused"},
		{name: "legacy Lux only", probe: "lux-only", wantErr: "upgrade it explicitly"},
		{name: "unexpected probe", probe: "unexpected", wantErr: "unexpected response"},
		{name: "failed installer", probe: "absent", installErr: "installer failure detail", wantErr: "installer failure detail"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
			defer cancel()
			display, hub := NewStore(t.TempDir()), NewStore(t.TempDir())
			if _, err := display.Local(ctx, "local.test", 19443, "", false); err != nil {
				t.Fatal(err)
			}
			const token = "1111111111111111111111111111111111111111111111111111111111111111"
			const script = "#!/bin/sh\nprintf '%s\\n' \"$@\"\n"
			approvals := 0
			var calls []string
			result, err := display.Accept(ctx, AcceptOptions{
				Host: loopbackHost, Token: token,
				Approve: func(host, _ string) (bool, error) {
					approvals++
					return host == "remote.test" && strings.TrimSpace(tt.answer) == "y", nil
				},
				SSH: SSHOptions{Destination: "hub", Install: tt.probe != "", Version: "v0.42.0",
					ConfigFile: "/ssh config", Options: []string{"Port=2222"},
					fetch: func(_ context.Context, source string) ([]byte, error) {
						calls = append(calls, "fetch")
						if source != "https://raw.githubusercontent.com/punt-labs/lux/v0.42.0/install.sh" {
							t.Errorf("installer URL = %q", source)
						}
						return []byte(script), nil
					},
					run: func(ctx context.Context, args []string, input io.Reader, output io.Writer) ([]byte, error) {
						command := args[len(args)-1]
						stdinNull := "no"
						if strings.Contains(command, "echo absent") {
							stdinNull = "yes"
						}
						wantArgs := []string{"-T", "-o", "ClearAllForwardings=yes", "-o", "ControlPath=none", "-o", "BatchMode=yes", "-o", "StdinNull=" + stdinNull,
							"-F", "/ssh config", "-o", "Port=2222", "--", "hub"}
						if !reflect.DeepEqual(args[:len(args)-1], wantArgs) {
							t.Errorf("SSH arguments = %q, want %q", args[:len(args)-1], wantArgs)
						}
						switch {
						case stdinNull == "yes":
							calls = append(calls, "probe")
							if input != nil {
								t.Error("probe received stdin")
							}
							_, err := io.WriteString(output, tt.probe+"\n")
							return nil, err
						case command == "/bin/sh -s -- --no-display --plugins none --non-interactive":
							calls = append(calls, "install")
							got, err := io.ReadAll(input)
							if err != nil || string(got) != script {
								t.Errorf("installer stdin = %q, %v", got, err)
							}
							if tt.installErr != "" {
								if _, err := io.WriteString(output, tt.installErr); err != nil {
									return nil, err
								}
								return []byte("installer stderr detail"), errors.New("exit status 1")
							}
							return nil, nil
						}
						calls = append(calls, "join")
						for _, arg := range args {
							if strings.Contains(arg, token) {
								t.Error("SSH arguments contain the enrollment token")
							}
						}
						stdin, err := io.ReadAll(input)
						if err != nil || string(stdin) != token+"\n" {
							t.Error("SSH stdin did not receive the token line")
						}
						if tt.answer == "" {
							if tt.failure == "success" {
								return nil, nil
							}
							return []byte(tt.failure + " " + token), errors.New("exit status 255")
						}
						_, join, ok := strings.Cut(args[len(args)-1], " join ")
						fields := strings.Fields(strings.ReplaceAll(join, "'", ""))
						if !ok || len(fields) != 6 {
							t.Errorf("unexpected remote join command: %q", args[len(args)-1])
							return nil, errors.New("cannot decode remote join command")
						}
						_, err = hub.Join(ctx, JoinOptions{
							Addr: fields[0], CAFingerprint: fields[3], CA: fields[5], Token: strings.TrimSpace(string(stdin)), Host: "remote.test",
						})
						if err == nil && tt.failure != "" {
							return []byte(tt.failure), errors.New("exit status 1")
						}
						return nil, err
					}},
			})
			wantCalls := []string{"join"}
			switch tt.probe {
			case "absent":
				wantCalls = []string{"probe", "fetch", "install"}
				if tt.installErr == "" {
					wantCalls = append(wantCalls, "join")
				}
			case "present":
				wantCalls = []string{"probe", "join"}
			case "lux-only", "unexpected":
				wantCalls = []string{"probe"}
			}
			if !reflect.DeepEqual(calls, wantCalls) {
				t.Errorf("calls = %q, want %q", calls, wantCalls)
			}
			if result.Install != tt.wantInstall {
				t.Errorf("install status = %q, want %q", result.Install, tt.wantInstall)
			}
			if tt.installErr != "" && (err == nil || !strings.Contains(err.Error(), "installer stderr detail")) {
				t.Errorf("installer stderr missing from %v", err)
			}
			if tt.wantErr == "" {
				if err != nil || result.Hostname != "remote.test" {
					t.Fatalf("accept = %+v, %v", result, err)
				}
			} else if err == nil || !strings.Contains(err.Error(), tt.wantErr) || strings.Contains(err.Error(), token) {
				t.Fatalf("did not get expected SSH failure %q or diagnostics contained the invitation token", tt.wantErr)
			}
			if tt.answer != "" && approvals != 1 || tt.answer == "" && approvals != 0 {
				t.Errorf("got %d approvals", approvals)
			}
			if tt.answer == "n\n" {
				for _, name := range []string{hubKey, hubCert, displayFile} {
					if _, err := os.Stat(hub.path(name)); !os.IsNotExist(err) {
						t.Errorf("unexpected %s after rejection: %v", name, err)
					}
				}
			}
		})
	}
}

func TestSSHInstallProbe(t *testing.T) {
	for _, tt := range []struct {
		name, trust, lux, installed, want string
	}{
		{name: "absent", want: "absent"},
		{name: "default trust", installed: "lux-trust", want: "present"},
		{name: "default Lux", installed: "lux", want: "lux-only"},
		{name: "custom trust path", trust: "a path/lux'trust", installed: "a path/lux'trust", want: "present"},
		{name: "custom Lux path", lux: "a path/lux's", installed: "a path/lux's", want: "lux-only"},
		{name: "default Lux despite missing override", lux: "missing", installed: "lux", want: "lux-only"},
		{name: "default trust despite missing override", trust: "missing", installed: "lux-trust", want: "different-trust"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			home := t.TempDir()
			bin := filepath.Join(home, ".local", "bin")
			if tt.installed != "" {
				path := filepath.Join(bin, tt.installed)
				if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(path, []byte("#!/bin/sh\nexit 1\n"), 0o700); err != nil {
					t.Fatal(err)
				}
			}
			cmd := exec.CommandContext(t.Context(), "/bin/sh", "-c", (SSHOptions{RemoteBin: tt.trust, RemoteLuxBin: tt.lux}).installProbe())
			cmd.Dir = bin
			if tt.installed == "" {
				cmd.Dir = home
			}
			cmd.Env = []string{"HOME=" + home, "PATH=/empty"}
			got, err := cmd.CombinedOutput()
			if err != nil || strings.TrimSpace(string(got)) != tt.want {
				t.Fatalf("probe = %q, %v; want %q", got, err, tt.want)
			}
		})
	}
}

func TestLoadInstallerOverride(t *testing.T) {
	const source = "https://example.com/install.sh"
	const script = "#!/bin/sh\n"
	path := filepath.Join(t.TempDir(), "installer with spaces.sh")
	if err := os.WriteFile(path, []byte(script), 0o600); err != nil {
		t.Fatal(err)
	}
	for _, installer := range []string{path, source} {
		opts := SSHOptions{Installer: installer, fetch: func(_ context.Context, url string) ([]byte, error) {
			if url != source {
				t.Fatalf("unexpected installer URL %q", url)
			}
			return []byte(script), nil
		}}
		got, err := opts.loadInstaller(t.Context())
		if err != nil || string(got) != script {
			t.Fatalf("loader = %q, %v", got, err)
		}
	}
}

func TestSSHArgumentsQuoteRemoteCommand(t *testing.T) {
	opts := SSHOptions{
		Destination: "user@hub", RemoteBin: "/with space/lux'trust",
		RemoteDir: "/some dir/$(echo no)", RemoteHost: "remote.test",
		ConfigFile: "/dev/null", Options: []string{"Port=2222", "IdentityFile=a,b"},
	}
	args := opts.args("display.test:443", "sha256:pin", "ca+value=")
	want := []string{"-T", "-o", "ClearAllForwardings=yes", "-o", "ControlPath=none", "-o", "BatchMode=yes", "-o", "StdinNull=no",
		"-F", "/dev/null", "-o", "Port=2222", "-o", "IdentityFile=a,b", "--", "user@hub"}
	if !reflect.DeepEqual(args[:len(args)-1], want) {
		t.Fatalf("SSH arguments = %q", args[:len(args)-1])
	}
	// Decode the generated command without executing the supplied binary.
	command := args[len(args)-1]
	command = strings.Replace(command, shellQuote(opts.RemoteBin), "inspect "+shellQuote(opts.RemoteBin), 1)
	output, err := exec.CommandContext(t.Context(), "sh", "-c",
		"inspect() { printf '%s\\n' \"$@\"; }; "+command).Output()
	if err != nil {
		t.Fatal(err)
	}
	want = []string{opts.RemoteBin, "join", "display.test:443", "--token-stdin", "--ca-fingerprint", "sha256:pin",
		"--ca", "ca+value=", "--dir", opts.RemoteDir, "--host", opts.RemoteHost}
	if got := strings.Split(strings.TrimSuffix(string(output), "\n"), "\n"); !reflect.DeepEqual(got, want) {
		t.Fatalf("remote arguments = %q", got)
	}
}

func TestSSHArgumentsForwardServiceOptions(t *testing.T) {
	for _, tt := range []struct {
		name string
		opts SSHOptions
		want string
	}{
		{name: "no services", opts: SSHOptions{NoServices: true}, want: " --no-services"},
		{name: "no terminal", opts: SSHOptions{NoTerminal: true}, want: " --no-terminal"},
		{
			name: "both opt-outs and quoted Lux path",
			opts: SSHOptions{NoServices: true, NoTerminal: true, RemoteLuxBin: "/some dir/lux's"},
			want: " --no-services --no-terminal --lux-bin '/some dir/lux'\"'\"'s'",
		},
	} {
		t.Run(tt.name, func(t *testing.T) {
			args := tt.opts.args("display.test:443", "sha256:pin", "ca+value=")
			const join = `/bin/sh -c 'PATH="${PATH:+$PATH:}$HOME/.local/bin" exec lux-trust "$@"' sh join 'display.test:443' --token-stdin --ca-fingerprint 'sha256:pin' --ca 'ca+value='`
			if got := args[len(args)-1]; got != join+tt.want {
				t.Fatalf("remote command = %q, want %q", got, join+tt.want)
			}
		})
	}
}

func TestSSHRemoteBinLookup(t *testing.T) {
	home := filepath.Join(t.TempDir(), "home with spaces")
	local := filepath.Join(home, ".local", "bin")
	if err := os.MkdirAll(local, 0o700); err != nil {
		t.Fatal(err)
	}
	script := []byte("#!/bin/sh\nprintf '%s\\n' \"$0\" \"$PATH\" \"$@\"\n")
	installed := filepath.Join(local, "lux-trust")
	override := filepath.Join(home, "custom lux'trust")
	for _, path := range []string{installed, override} {
		if err := os.WriteFile(path, script, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	const path = "/no-lux-in-path"
	cases := []struct {
		name, remoteBin, path, wantBin, wantPath string
	}{
		{"empty uses fallback", "", path, installed, path + ":" + local},
		{"CLI default uses fallback", "lux-trust", path, installed, path + ":" + local},
		{"empty PATH uses fallback without current directory", "lux-trust", "", installed, local},
		{"explicit override keeps PATH", override, path, override, path},
	}
	for _, shell := range []string{"sh", "fish"} {
		t.Run(shell, func(t *testing.T) {
			bin, err := exec.LookPath(shell)
			if err != nil {
				t.Skipf("%s not installed: %v", shell, err)
			}
			for _, tt := range cases {
				if shell == "fish" && tt.path == "" {
					continue
				}
				t.Run(tt.name, func(t *testing.T) {
					args := (SSHOptions{RemoteBin: tt.remoteBin}).args("display.test:443", "sha256:pin", "ca+value=")
					cmd := exec.CommandContext(t.Context(), bin, "-c", args[len(args)-1])
					cmd.Env = []string{"HOME=" + home, "PATH=" + tt.path, "XDG_CONFIG_HOME=" + home}
					got, err := cmd.CombinedOutput()
					want := tt.wantBin + "\n" + tt.wantPath + "\njoin\ndisplay.test:443\n--token-stdin\n--ca-fingerprint\nsha256:pin\n--ca\nca+value=\n"
					if err != nil || string(got) != want {
						t.Fatalf("remote executable = %q, %v; want %q", got, err, want)
					}
				})
			}
		})
	}
}

func TestSSHReportsRemoteServiceStatus(t *testing.T) {
	const token = "test-invitation"
	var output bytes.Buffer
	opts := SSHOptions{
		Destination: "hub",
		Report:      &output,
		run: func(_ context.Context, _ []string, _ io.Reader, output io.Writer) ([]byte, error) {
			_, err := io.WriteString(output, "Hub service: skipped (active scenes)\nTerminal service: already running\n"+token+"\n")
			return nil, err
		},
	}
	done, stop := opts.start(t.Context(), "127.0.0.1:12345", AcceptInfo{Token: token})
	defer stop()
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	const want = "Hub service: skipped (active scenes)\nTerminal service: already running\n[redacted]\n"
	if got := output.String(); got != want {
		t.Errorf("SSH report = %q, want %q", got, want)
	}
}

func TestRemoteEnrollmentPreservesLocalTrust(t *testing.T) {
	ctx := t.Context()
	display := NewStore(t.TempDir())
	local, err := display.Local(ctx, "local-hub.test", 19443, "", false)
	if err != nil {
		t.Fatal(err)
	}
	preserved := map[string][]byte{}
	for _, name := range []string{caKey, caCert, displayKey, hubKey, hubCert, loopbackFile} {
		preserved[name] = read(t, display.path(name))
	}
	ready, done := startAccept(t, display, AcceptOptions{
		Host: "localhost", ListenHost: loopbackHost,
		Approve: func(host, csrPin string) (bool, error) {
			return host == "remote-hub.test" && strings.HasPrefix(csrPin, "sha256:"), nil
		},
	})
	if ready.CAFingerprint != local.CAFingerprint || !strings.Contains(ready.JoinCommand, ready.Token) {
		t.Fatalf("unexpected enrollment invitation for CA %s", ready.CAFingerprint)
	}
	hub := NewStore(t.TempDir())
	joined, err := hub.Join(ctx, JoinOptions{
		Addr: net.JoinHostPort("localhost", tcpPort(t, ready.Addr)), Token: ready.Token,
		CA: ready.CA, CAFingerprint: ready.CAFingerprint, Host: "remote-hub.test",
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	for name, before := range preserved {
		if !bytes.Equal(before, read(t, display.path(name))) {
			t.Errorf("%s was replaced", name)
		}
	}
	leaf := certificate(t, display.path(displayCert))
	for _, host := range []string{loopbackHost, "localhost"} {
		if err := leaf.VerifyHostname(host); err != nil {
			t.Error(err)
		}
	}
	for _, store := range []Store{display, hub} {
		path := store.path(displayFile)
		var endpoint displayEndpoint
		if err := json.Unmarshal(read(t, path), &endpoint); err != nil {
			t.Fatal(err)
		}
		if endpoint.Host != "localhost" || endpoint.Port != 19443 {
			t.Errorf("wrong saved endpoint: %+v", endpoint)
		}
		assertPrivate(t, path)
	}
	hubLeaf := certificate(t, joined.CertPath)
	key, err := loadKey(ctx, joined.KeyPath)
	if err != nil {
		t.Fatal(err)
	}
	if !key.PublicKey.Equal(hubLeaf.PublicKey) || bytes.Equal(preserved[hubKey], read(t, joined.KeyPath)) {
		t.Fatal("remote key must match its certificate and differ from the first Hub's key")
	}
	for _, path := range []string{joined.CertPath, joined.KeyPath, joined.CACertPath} {
		assertPrivate(t, path)
	}
	for _, name := range []string{caKey, hubCSR} {
		if _, err := os.Stat(hub.path(name)); !os.IsNotExist(err) {
			t.Errorf("did not expect %s in Hub directory: %v", name, err)
		}
	}
}

func TestRemoteEnrollmentRejectsUntrustedRequests(t *testing.T) {
	t.Parallel()
	display, _ := initDisplay(t)
	approvals := make(chan string, 2)
	ready, done := startAccept(t, display, AcceptOptions{
		Host: loopbackHost,
		Approve: func(host, _ string) (bool, error) {
			approvals <- host
			return false, nil
		},
	})
	for _, tc := range []struct {
		name, token, pin, message string
	}{
		{"wrong token", strings.Repeat("0", 64), ready.CAFingerprint, "invalid enrollment token"},
		{"wrong CA", ready.Token, "sha256:" + strings.Repeat("0", 64), "CA fingerprint"},
		{"denied", ready.Token, ready.CAFingerprint, "not approved"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			hub := NewStore(t.TempDir())
			_, err := hub.Join(t.Context(), JoinOptions{
				Addr: ready.Addr, Token: tc.token, CA: ready.CA, CAFingerprint: tc.pin, Host: "remote-hub.test",
			})
			if err == nil || !strings.Contains(err.Error(), tc.message) {
				t.Fatalf("expected %q, got %v", tc.message, err)
			}
			files, err := os.ReadDir(hub.dir)
			if err != nil || len(files) != 0 {
				t.Fatalf("failed join left trust material: %v (%v)", files, err)
			}
		})
	}
	if err := <-done; err == nil || !strings.Contains(err.Error(), "not approved") {
		t.Fatalf("accept did not report denial: %v", err)
	}
	if len(approvals) != 1 || <-approvals != "remote-hub.test" {
		t.Fatal("an unauthenticated request reached approval")
	}
}

func TestJoinRejectsInvalidCAWithoutDialing(t *testing.T) {
	ca, err := newAuthority("test", time.Now())
	if err != nil {
		t.Fatal(err)
	}
	pin := fingerprint(ca.cert.Raw)
	for _, tc := range []struct{ name, encoded, pin, field string }{
		{"missing", "", pin, "ca"},
		{"invalid base64", "!", pin, "ca"},
		{"invalid DER", "YQ==", pin, "ca"},
		{"fingerprint mismatch", base64.StdEncoding.EncodeToString(ca.cert.Raw), fingerprint(nil), "ca-fingerprint"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			_, err := NewStore(t.TempDir()).Join(t.Context(), JoinOptions{
				Addr: "127.0.0.1:1", Token: strings.Repeat("0", 64), CA: tc.encoded, CAFingerprint: tc.pin, Host: "hub.test",
			})
			var validation *ValidationError
			if !errors.As(err, &validation) || validation.Field != tc.field {
				t.Errorf("expected validation error for %s before dialing, got %v", tc.field, err)
			}
		})
	}
}

func TestJoinChecksEnrollmentServerHostname(t *testing.T) {
	display, _ := initDisplay(t)
	ready, _ := startAccept(t, display, AcceptOptions{
		Host: loopbackHost,
		Approve: func(_, _ string) (bool, error) {
			t.Error("request reached approval without hostname verification")
			return false, nil
		},
	})
	_, err := NewStore(t.TempDir()).Join(t.Context(), JoinOptions{
		Addr: net.JoinHostPort("localhost", tcpPort(t, ready.Addr)), Token: ready.Token,
		CA: ready.CA, CAFingerprint: ready.CAFingerprint, Host: "hub.test",
	})
	var hostname x509.HostnameError
	if !errors.As(err, &hostname) {
		t.Errorf("expected TLS hostname error, got %v", err)
	}
}

func TestUnapprovedEnrollmentDoesNotChangeDisplay(t *testing.T) {
	for _, denied := range []bool{true, false} {
		name := "canceled"
		if denied {
			name = "declined"
		}
		t.Run(name, func(t *testing.T) {
			display, _ := initDisplay(t)
			config := display.path(displayFile)
			if err := os.WriteFile(config, []byte(`{"host":"127.0.0.1","port":19443}`), 0o600); err != nil {
				t.Fatal(err)
			}
			before := map[string][]byte{config: read(t, config), display.path(displayCert): read(t, display.path(displayCert))}
			assertUnchanged := func() {
				t.Helper()
				for path, want := range before {
					if !bytes.Equal(read(t, path), want) {
						t.Errorf("unapproved enrollment changed %s", path)
					}
				}
			}
			ctx, cancel := context.WithCancel(t.Context())
			defer cancel()
			opts := AcceptOptions{
				Host: loopbackHost, Port: 19444,
				Approve: func(_, _ string) (bool, error) { return false, nil },
			}
			if denied {
				ready, done := startAccept(t, display, opts)
				assertUnchanged()
				_, err := NewStore(t.TempDir()).Join(ctx, JoinOptions{
					Addr: ready.Addr, Token: ready.Token, CA: ready.CA, CAFingerprint: ready.CAFingerprint, Host: "hub.test",
				})
				if err == nil || !strings.Contains(err.Error(), "not approved") {
					t.Fatalf("join did not report denial: %v", err)
				}
				if err := <-done; err == nil || !strings.Contains(err.Error(), "not approved") {
					t.Fatalf("accept did not report denial: %v", err)
				}
			} else {
				opts.OnReady = func(AcceptInfo) error { cancel(); return nil }
				if _, err := display.Accept(ctx, opts); !errors.Is(err, context.Canceled) {
					t.Fatalf("accept did not report cancellation: %v", err)
				}
			}
			assertUnchanged()
		})
	}
}

func TestEnrollmentOnlyOneRequestCanReachApproval(t *testing.T) {
	key, err := newKey()
	if err != nil {
		t.Fatal(err)
	}
	der, err := makeRequest("hub.test", key)
	if err != nil {
		t.Fatal(err)
	}
	csr := string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE REQUEST", Bytes: der}))
	const token = "test"
	body, err := json.Marshal(enrollmentRequest{Token: token, CSR: csr})
	if err != nil {
		t.Fatal(err)
	}
	firstApproval, release := make(chan struct{}), make(chan struct{})
	handler := &enrollmentHandler{
		token: token,
		approve: func(_, _ string) (bool, error) {
			close(firstApproval)
			<-release
			return false, nil
		},
		done: make(chan enrollmentOutcome, 1),
	}
	bad := httptest.NewRecorder()
	handler.ServeHTTP(bad, httptest.NewRequestWithContext(t.Context(), http.MethodPost, "/enroll",
		strings.NewReader(`{"token":"test","csr_pem":""}`)))
	if bad.Code != http.StatusBadRequest {
		t.Fatalf("invalid CSR received status %d", bad.Code)
	}
	firstDone := make(chan int, 1)
	go func() {
		first := httptest.NewRecorder()
		handler.ServeHTTP(first, httptest.NewRequestWithContext(t.Context(), http.MethodPost, "/enroll", bytes.NewReader(body)))
		firstDone <- first.Code
	}()
	defer close(release)
	select {
	case <-firstApproval:
	case code := <-firstDone:
		t.Fatalf("first request did not reach approval: HTTP %d", code)
	case <-time.After(5 * time.Second):
		t.Fatal("first request did not reach approval")
	}
	retry := httptest.NewRecorder()
	handler.ServeHTTP(retry, httptest.NewRequestWithContext(t.Context(), http.MethodPost, "/enroll", bytes.NewReader(body)))
	if retry.Code != http.StatusConflict {
		t.Fatalf("second request received status %d", retry.Code)
	}
}

func TestPrepareRemoteValidatesEndpoint(t *testing.T) {
	display, _ := initDisplay(t)
	for _, bad := range []struct {
		host  string
		port  int
		field string
	}{
		{"", 0, "host"},
		{"https://display.test", 0, "host"},
		{"8.8.8.8", 0, "host"},
		{"0.0.0.0", 0, "host"},
		{"2001:4860::1", 0, "host"},
		{"::", 0, "host"},
		{"169.254.1.2", 0, "host"},
		{"display.test", 65536, "port"},
	} {
		_, err := display.PrepareRemote(t.Context(), bad.host, bad.port)
		var validation *ValidationError
		if !errors.As(err, &validation) || validation.Field != bad.field {
			t.Errorf("invalid %s: %v", bad.field, err)
		}
	}
	if _, err := os.Stat(display.path(displayFile)); !os.IsNotExist(err) {
		t.Errorf("invalid endpoint saved configuration: %v", err)
	}
}

func TestAcceptValidatesDisplayBindHostBeforeListening(t *testing.T) {
	display, _ := initDisplay(t)
	_, err := display.Accept(t.Context(), AcceptOptions{Host: "0.0.0.0"})
	var validation *ValidationError
	if !errors.As(err, &validation) || validation.Field != "host" {
		t.Errorf("unspecified IP must be rejected: %v", err)
	}
	for _, host := range []string{"127.0.0.2", "10.0.0.1", "172.31.0.1", "192.168.0.1", "100.127.0.1", "::1", "fd00::1", "display.test"} {
		if err := validateDisplayBindHost(host); err != nil {
			t.Errorf("allowed host %s was rejected: %v", host, err)
		}
	}
}

func TestEnrollmentReplyRequiresRequestedDNSName(t *testing.T) {
	display, _ := initDisplay(t)
	ca, err := display.loadAuthority(t.Context(), time.Now())
	if err != nil {
		t.Fatal(err)
	}
	key, err := newKey()
	if err != nil {
		t.Fatal(err)
	}
	leaf, err := ca.issue("hub.test", nil, &key.PublicKey, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	reply := enrollmentReply{
		Cert: string(certificatePEM(leaf)), CA: string(certificatePEM(ca.cert.Raw)),
		DisplayHost: loopbackHost, DisplayPort: DefaultDisplayPort,
	}
	pin := fingerprint(ca.cert.Raw)
	if _, _, err := verifyEnrollmentReply(reply, pin, "HUB.TEST.", &key.PublicKey); err != nil {
		t.Errorf("equivalent DNS name was rejected: %v", err)
	}
	_, _, err = verifyEnrollmentReply(reply, pin, "other.test", &key.PublicKey)
	var validation *ValidationError
	if !errors.As(err, &validation) || validation.Field != "certificate" {
		t.Errorf("different DNS name must be rejected: %v", err)
	}
}

func startAccept(t *testing.T, store Store, opts AcceptOptions) (AcceptInfo, <-chan error) {
	t.Helper()
	ctx, cancel := context.WithCancel(t.Context())
	t.Cleanup(cancel)
	ready := make(chan AcceptInfo, 1)
	done := make(chan error, 1)
	opts.OnReady = func(info AcceptInfo) error {
		ready <- info
		return nil
	}
	go func() {
		_, err := store.Accept(ctx, opts)
		done <- err
	}()
	select {
	case info := <-ready:
		return info, done
	case err := <-done:
		t.Fatalf("accept did not become ready: %v", err)
		return AcceptInfo{}, nil
	}
}

func tcpPort(t *testing.T, addr string) string {
	t.Helper()
	_, port, err := net.SplitHostPort(addr)
	if err != nil {
		t.Fatal(err)
	}
	return port
}

func assertPrivate(t *testing.T, path string) {
	t.Helper()
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o600 {
		t.Errorf("%s got permissions %o, want 600", path, info.Mode().Perm())
	}
}

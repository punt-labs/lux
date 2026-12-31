package enroll

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"crypto/tls"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"strconv"
	"sync/atomic"
	"time"
)

const (
	invitationLifetime = 5 * time.Minute
	messageLimit       = 64 << 10
)

type AcceptOptions struct {
	Host       string
	Port       int
	ListenHost string
	EnrollPort int
	Token      string
	OnReady    func(AcceptInfo) error
	Approve    func(hostname, csrFingerprint string) (bool, error)
	SSH        SSHOptions
}

type AcceptInfo struct {
	Addr          string
	Token         string
	CA            string
	CAFingerprint string
	JoinCommand   string
}

type AcceptResult struct {
	Hostname       string `json:"hostname"`
	CSRFingerprint string `json:"csr_fingerprint"`
	CAFingerprint  string `json:"ca_fingerprint"`
	DisplayHost    string `json:"display_host"`
	DisplayPort    int    `json:"display_port"`
	Install        string `json:"install,omitempty"`
}

type enrollmentRequest struct {
	Token string `json:"token"`
	CSR   string `json:"csr_pem"`
}

type enrollmentReply struct {
	Cert        string `json:"cert_pem"`
	CA          string `json:"ca_pem"`
	DisplayHost string `json:"display_host"`
	DisplayPort int    `json:"display_port"`
}

type enrollmentOutcome struct {
	result AcceptResult
	err    error
}

type enrollmentHandler struct {
	store    Store
	prepared preparedRemote
	token    string
	approve  func(string, string) (bool, error)
	done     chan enrollmentOutcome
	replying atomic.Bool
	claimed  atomic.Bool
}

// Accept serves one explicitly approved enrollment request over pinned TLS.
func (s Store) Accept(ctx context.Context, opts AcceptOptions) (result AcceptResult, err error) {
	if err := validateDisplayBindHost(opts.Host); err != nil {
		return AcceptResult{}, err
	}
	if opts.Port != 0 && !validLocalPort(opts.Port) {
		return AcceptResult{}, &ValidationError{"port", "use a port in 1-65535"}
	}
	if opts.EnrollPort != 0 && !validLocalPort(opts.EnrollPort) {
		return AcceptResult{}, &ValidationError{"enroll-port", "use a port in 0-65535"}
	}
	if opts.Approve == nil {
		return AcceptResult{}, &ValidationError{"approval", "provide an approval callback"}
	}
	if err := opts.SSH.validate(); err != nil {
		return AcceptResult{}, err
	}
	token := opts.Token
	if token == "" {
		var data [32]byte
		if _, err := rand.Read(data[:]); err != nil {
			return AcceptResult{}, fmt.Errorf("generating enrollment token: %w", err)
		}
		token = hex.EncodeToString(data[:])
	} else if !validToken(token) {
		return AcceptResult{}, &ValidationError{"token", "expected 64 hexadecimal digits"}
	}
	var installStatus string
	if opts.SSH.Destination != "" && opts.SSH.Install {
		installStatus, err = opts.SSH.ensureInstalled(ctx)
		if err != nil {
			return AcceptResult{}, err
		}
	}
	listenHost := opts.ListenHost
	if listenHost == "" {
		listenHost = opts.Host
	}
	ctx, cancel := context.WithTimeout(ctx, invitationLifetime)
	defer cancel()
	listener, err := (&net.ListenConfig{}).Listen(ctx, "tcp", net.JoinHostPort(listenHost, strconv.Itoa(opts.EnrollPort)))
	if err != nil {
		return AcceptResult{}, fmt.Errorf("listening for enrollment: %w", err)
	}
	defer func() {
		if closeErr := listener.Close(); closeErr != nil && !errors.Is(closeErr, net.ErrClosed) {
			err = errors.Join(err, closeErr)
		}
	}()
	prepared, err := s.PrepareRemote(ctx, opts.Host, opts.Port)
	if err != nil {
		return AcceptResult{}, err
	}
	handler := &enrollmentHandler{store: s, prepared: prepared, token: token, approve: opts.Approve, done: make(chan enrollmentOutcome, 1)}
	mux := http.NewServeMux()
	mux.Handle("POST /enroll", handler)
	server := &http.Server{
		Handler:     mux,
		BaseContext: func(net.Listener) context.Context { return ctx },
		TLSConfig: &tls.Config{
			MinVersion:   tls.VersionTLS13,
			Certificates: []tls.Certificate{prepared.identity},
		},
		ReadTimeout: 10 * time.Second,
		IdleTimeout: 10 * time.Second,
	}
	result, err = serveEnrollment(ctx, server, listener, handler, opts)
	result.Install = installStatus
	return result, err
}

func serveEnrollment(ctx context.Context, server *http.Server, listener net.Listener, handler *enrollmentHandler, opts AcceptOptions) (AcceptResult, error) {
	stopped := make(chan error, 1)
	go func() { stopped <- server.ServeTLS(listener, "", "") }()
	defer server.Close()
	var sshDone <-chan error
	var stopSSH context.CancelFunc
	if opts.OnReady != nil || opts.SSH.Destination != "" {
		addr := listener.Addr().String()
		_, port, err := net.SplitHostPort(addr)
		if err != nil {
			return AcceptResult{}, fmt.Errorf("reading enrollment listener's port: %w", err)
		}
		inviteAddr := net.JoinHostPort(handler.prepared.endpoint.Host, port)
		pin := handler.prepared.caFingerprint
		ca := base64.StdEncoding.EncodeToString(handler.prepared.ca.cert.Raw)
		info := AcceptInfo{Addr: addr, Token: handler.token, CA: ca, CAFingerprint: pin}
		if opts.SSH.Destination != "" {
			sshDone, stopSSH = opts.SSH.start(ctx, inviteAddr, info)
			defer func() {
				stopSSH()
				if sshDone != nil {
					<-sshDone
				}
			}()
		} else {
			info.JoinCommand = fmt.Sprintf("LUX_TRUST_TOKEN=%s lux-trust join %q --ca-fingerprint %s --ca %s", handler.token, inviteAddr, pin, ca)
			if err := opts.OnReady(info); err != nil {
				return AcceptResult{}, fmt.Errorf("reporting enrollment invitation: %w", err)
			}
		}
	}
	var outcome enrollmentOutcome
	var sshErr error
	select {
	case outcome = <-handler.done:
	case sshErr = <-sshDone:
		sshDone = nil
		if !handler.replying.Load() {
			if sshErr == nil {
				sshErr = errors.New("SSH exited before completing Hub enrollment")
			}
			return AcceptResult{}, sshErr
		}
		select {
		case outcome = <-handler.done:
		case <-ctx.Done():
			return AcceptResult{}, errors.Join(sshErr, ctx.Err())
		}
	case err := <-stopped:
		return AcceptResult{}, fmt.Errorf("serving enrollment: %w", err)
	case <-ctx.Done():
		return AcceptResult{}, fmt.Errorf("waiting for enrollment: %w", ctx.Err())
	}
	shutdownCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Second)
	defer cancel()
	if err := errors.Join(outcome.err, server.Shutdown(shutdownCtx)); err != nil {
		return outcome.result, err
	}
	if sshDone != nil {
		sshErr = <-sshDone
		sshDone = nil
	}
	return outcome.result, sshErr
}

func (h *enrollmentHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	var input enrollmentRequest
	if err := decodeMessage(http.MaxBytesReader(w, r.Body, messageLimit), &input); err != nil {
		http.Error(w, "invalid enrollment request", http.StatusBadRequest)
		return
	}
	if subtle.ConstantTimeCompare([]byte(input.Token), []byte(h.token)) != 1 {
		http.Error(w, "invalid enrollment token", http.StatusForbidden)
		return
	}
	csr, host, pub, err := parseRequest([]byte(input.CSR))
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	if !h.claimed.CompareAndSwap(false, true) {
		http.Error(w, "enrollment token already used", http.StatusConflict)
		return
	}
	csrPin := fingerprint(csr.Raw)
	approved, err := h.approve(host, csrPin)
	if err != nil || !approved {
		h.replying.Store(true)
		h.done <- enrollmentOutcome{err: errors.Join(errors.New("hub enrollment not approved"), err)}
		http.Error(w, "Hub enrollment not approved", http.StatusForbidden)
		return
	}
	if err := r.Context().Err(); err != nil {
		h.done <- enrollmentOutcome{err: fmt.Errorf("enrollment canceled: %w", err)}
		return
	}
	ca := h.prepared.ca
	leaf, err := ca.issue(host, nil, pub, time.Now())
	if err != nil {
		h.replying.Store(true)
		http.Error(w, "could not sign Hub certificate", http.StatusInternalServerError)
		h.done <- enrollmentOutcome{err: err}
		return
	}
	if err := h.store.publishRemote(r.Context(), h.prepared); err != nil {
		h.replying.Store(true)
		http.Error(w, "could not save the Display endpoint", http.StatusInternalServerError)
		h.done <- enrollmentOutcome{err: err}
		return
	}
	endpoint := h.prepared.endpoint
	w.Header().Set("Content-Type", "application/json")
	h.replying.Store(true)
	err = json.NewEncoder(w).Encode(enrollmentReply{
		Cert: string(certificatePEM(leaf)), CA: string(certificatePEM(ca.cert.Raw)),
		DisplayHost: endpoint.Host, DisplayPort: endpoint.Port,
	})
	h.done <- enrollmentOutcome{
		result: AcceptResult{
			Hostname: host, CSRFingerprint: csrPin, CAFingerprint: h.prepared.caFingerprint,
			DisplayHost: endpoint.Host, DisplayPort: endpoint.Port,
		},
		err: err,
	}
}

func validToken(token string) bool {
	if len(token) != 64 {
		return false
	}
	_, err := hex.DecodeString(token)
	return err == nil
}

func decodeMessage[T any](body io.Reader, message *T) error {
	decoder := json.NewDecoder(body)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(message); err != nil {
		return err
	}
	if err := decoder.Decode(new(json.RawMessage)); !errors.Is(err, io.EOF) {
		return errors.New("unexpected data after enrollment message")
	}
	return nil
}

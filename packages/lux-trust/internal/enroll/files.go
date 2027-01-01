package enroll

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"syscall"
)

func (s Store) path(name string) string { return filepath.Join(s.dir, name) }

func (s Store) withLock(ctx context.Context, create bool, fn func() error) (err error) {
	if err := ctx.Err(); err != nil {
		return fmt.Errorf("opening trust directory: %w", err)
	}
	if create {
		if err := os.MkdirAll(s.dir, 0o700); err != nil {
			return fmt.Errorf("creating trust directory: %w", err)
		}
	}
	dir, err := os.Open(s.dir)
	if err != nil {
		return fmt.Errorf("opening trust directory: %w", err)
	}
	defer func() {
		if closeErr := dir.Close(); closeErr != nil {
			err = errors.Join(err, fmt.Errorf("closing trust directory: %w", closeErr))
		}
	}()
	if err := syscall.Flock(int(dir.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		if errors.Is(err, syscall.EWOULDBLOCK) {
			return fmt.Errorf("trust directory is busy; retry when the other command finishes")
		}
		return fmt.Errorf("locking trust directory: %w", err)
	}
	return fn()
}

func readFile(ctx context.Context, path string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, fmt.Errorf("reading %s: %w", path, err)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("reading trust material: %w", err)
	}
	return data, nil
}

func checkTargets(ctx context.Context, replace bool, paths ...string) error {
	if err := ctx.Err(); err != nil {
		return fmt.Errorf("checking output paths: %w", err)
	}
	for _, path := range paths {
		info, err := os.Lstat(path)
		switch {
		case errors.Is(err, os.ErrNotExist):
			continue
		case err != nil:
			return fmt.Errorf("checking output path: %w", err)
		case !replace:
			return &ValidationError{path, "already exists; use --force to replace it"}
		case info.IsDir():
			return &ValidationError{path, "cannot replace a directory"}
		}
	}
	return nil
}

type fileWrite struct {
	path    string
	data    []byte
	mode    os.FileMode
	replace bool
}

func writeFiles(ctx context.Context, writes ...fileWrite) (err error) {
	var temps []string
	defer func() {
		for _, tmp := range temps {
			if rmErr := os.Remove(tmp); rmErr != nil && !errors.Is(rmErr, os.ErrNotExist) {
				err = errors.Join(err, fmt.Errorf("cleaning up temporary file: %w", rmErr))
			}
		}
	}()
	for _, file := range writes {
		if file.replace {
			if err := checkTargets(ctx, true, file.path); err != nil {
				return err
			}
		}
		tmp, err := file.stage(ctx)
		if tmp != "" {
			temps = append(temps, tmp)
		}
		if err != nil {
			return err
		}
	}
	if err := ctx.Err(); err != nil {
		return fmt.Errorf("saving trust material: %w", err)
	}
	for i, file := range writes {
		if file.replace {
			if err := os.Rename(temps[i], file.path); err != nil {
				return fmt.Errorf("replacing trust file: %w", err)
			}
		} else if err := os.Link(temps[i], file.path); err != nil {
			if errors.Is(err, os.ErrExist) {
				return &ValidationError{file.path, "already exists; choose a different output path"}
			}
			return fmt.Errorf("publishing trust file: %w", err)
		}
	}
	return nil
}

func (file fileWrite) stage(ctx context.Context) (name string, err error) {
	if err := ctx.Err(); err != nil {
		return "", fmt.Errorf("staging %s: %w", file.path, err)
	}
	tmp, err := os.CreateTemp(filepath.Dir(file.path), ".lux-trust-*")
	if err != nil {
		return "", fmt.Errorf("staging %s: %w", file.path, err)
	}
	defer func() {
		if closeErr := tmp.Close(); closeErr != nil {
			err = errors.Join(err, fmt.Errorf("closing temporary file for %s: %w", file.path, closeErr))
		}
	}()
	if _, err := tmp.Write(file.data); err != nil {
		return tmp.Name(), fmt.Errorf("writing %s: %w", file.path, err)
	}
	if err := tmp.Chmod(file.mode); err != nil {
		return tmp.Name(), fmt.Errorf("setting permissions for %s: %w", file.path, err)
	}
	return tmp.Name(), nil
}

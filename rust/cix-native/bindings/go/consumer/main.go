// Independent complete-buffer consumer for CIX-251 / RC36.
package main

import (
	"bytes"
	"errors"
	"fmt"
	"os"
	"path/filepath"

	cix "example.invalid/cix/native"
)

func run(out string) error {
	opts := cix.Options{Profile: cix.Fast, Workers: 1, OutputLimit: 1 << 20, MemoryLimit: 64 << 20, WrapperAllocationLimit: 1 << 20}
	ctx, err := cix.NewContext(opts)
	if err != nil {
		return err
	}
	defer ctx.Close()
	binary := make([]byte, 4096)
	for i := range binary {
		binary[i] = byte(i*37 + i/256)
	}
	cases := []struct {
		name string
		data []byte
	}{{"binary", binary}, {"empty", []byte{}}, {"binary-repeat", binary}, {"empty-repeat", nil}}
	for _, tc := range cases {
		archive, err := ctx.Encode(tc.data)
		if err != nil {
			return fmt.Errorf("%s encode: %w", tc.name, err)
		}
		restored, err := ctx.Decode(archive)
		if err != nil || !bytes.Equal(restored, tc.data) {
			return fmt.Errorf("%s Go decode mismatch/error: %v", tc.name, err)
		}
		if err := os.WriteFile(filepath.Join(out, tc.name+".input"), tc.data, 0600); err != nil {
			return err
		}
		if err := os.WriteFile(filepath.Join(out, tc.name+".cix"), archive, 0600); err != nil {
			return err
		}
		fmt.Printf("PASS Go %s input=%d archive=%d\n", tc.name, len(tc.data), len(archive))
	}
	for i := 0; i < 2; i++ {
		if err := ctx.Close(); err != nil {
			return fmt.Errorf("close %d: %w", i, err)
		}
	}
	if _, err := ctx.Encode(binary); !errors.Is(err, cix.ErrClosed) {
		return fmt.Errorf("encode after close: expected ErrClosed, got %v", err)
	}
	if _, err := ctx.Decode([]byte{}); !errors.Is(err, cix.ErrClosed) {
		return fmt.Errorf("decode after close: expected ErrClosed, got %v", err)
	}
	fmt.Println("PASS repeated Context encode/decode, idempotent Close, encode/decode ErrClosed")
	return nil
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: consumer EXISTING_OUTPUT_DIRECTORY")
		os.Exit(2)
	}
	if err := run(os.Args[1]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

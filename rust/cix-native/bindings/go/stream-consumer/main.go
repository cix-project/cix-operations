// Independent external consumer of the unchanged local Go module.
package main

import (
	"bytes"
	"errors"
	cix "example.invalid/cix/native"
	"fmt"
	"os"
	"path/filepath"
)

const limit = 1 << 20
const capacity = 7
const maxCalls = 200000

func must(err error) {
	if err != nil {
		panic(err)
	}
}
func stateName(s cix.StreamState) string {
	switch s {
	case cix.NeedsInput:
		return "NeedsInput"
	case cix.NeedsOutput:
		return "NeedsOutput"
	case cix.Finished:
		return "Finished"
	}
	panic("unknown state")
}

func encode(e *cix.Encoder, name string, input []byte, dir string) {
	var archive []byte
	calls, needsOutput := 0, 0
	record := func(op string, offered int, out []byte, p cix.Progress, err error) cix.StreamState {
		must(err)
		calls++
		if calls > maxCalls || p.Consumed < 0 || p.Consumed > offered || p.Produced != len(out) || p.Produced > capacity {
			panic("invalid progress/bound")
		}
		fmt.Printf("%s %s offered=%d consumed=%d produced=%d state=%s\n", name, op, offered, p.Consumed, p.Produced, stateName(p.State))
		if p.State == cix.NeedsOutput {
			needsOutput++
			if p.Consumed == 0 && p.Produced == 0 {
				panic("stalled backpressure")
			}
		}
		archive = append(archive, out...)
		if len(archive) > limit {
			panic("archive limit")
		}
		return p.State
	}
	fragments := []int{1, 17, 3, 257, 2, 4093, 31}
	pos, fragment := 0, 0
	for pos < len(input) {
		end := pos + fragments[fragment%len(fragments)]
		fragment++
		if end > len(input) {
			end = len(input)
		}
		state := cix.NeedsInput
		for pos < end || state == cix.NeedsOutput {
			out, p, err := e.Process(input[pos:end], capacity)
			state = record("Process", end-pos, out, p, err)
			if state == cix.Finished || (p.Consumed == 0 && p.Produced == 0 && pos < end) {
				panic("premature finish/stall")
			}
			pos += p.Consumed
		}
	}
	for {
		out, p, err := e.Flush(capacity)
		s := record("Flush", 0, out, p, err)
		if s == cix.NeedsInput {
			break
		}
		if s != cix.NeedsOutput {
			panic("unexpected flush finish")
		}
	}
	for {
		out, p, err := e.Finish(capacity)
		s := record("Finish", 0, out, p, err)
		if s == cix.Finished {
			break
		}
		if s != cix.NeedsOutput {
			panic("finish needs input")
		}
	}
	if !bytes.HasPrefix(archive, []byte("CIXG1")) || needsOutput == 0 {
		panic("missing CIXG1/backpressure")
	}
	must(os.WriteFile(filepath.Join(dir, name+".raw"), input, 0600))
	must(os.WriteFile(filepath.Join(dir, name+".cixg"), archive, 0600))
	fmt.Printf("ENCODE_PASS %s input=%d archive=%d calls=%d needs_output=%d\n", name, len(input), len(archive), calls, needsOutput)
}

func main() {
	if len(os.Args) != 2 {
		panic("usage: stream-consumer output-directory")
	}
	dir := os.Args[1]
	must(os.MkdirAll(dir, 0700))
	o, err := cix.DefaultOptions()
	must(err)
	o.Profile = cix.Fast
	o.Workers = 1
	o.OutputLimit = limit
	o.MemoryLimit = 64 << 20
	o.WrapperAllocationLimit = limit
	e, err := cix.NewEncoder(o)
	must(err)
	defer e.Close()
	other, err := cix.NewEncoder(o)
	must(err)
	defer other.Close()
	input := make([]byte, 65539)
	for i := range input {
		input[i] = byte((i * 73) ^ (i >> 3) ^ (i >> 11))
	}
	encode(e, "fragmented-binary", input, dir)
	must(e.Reset())
	encode(e, "empty", nil, dir)
	must(e.Reset())
	// Prime a partial stream, then demonstrate the cooperative local gate.
	_, _, err = e.Process(input[:23], capacity)
	must(err)
	e.Cancel()
	for _, op := range []string{"Process", "Flush", "Finish"} {
		var out []byte
		var p cix.Progress
		switch op {
		case "Process":
			out, p, err = e.Process(input[23:47], capacity)
		case "Flush":
			out, p, err = e.Flush(capacity)
		case "Finish":
			out, p, err = e.Finish(capacity)
		}
		if !errors.Is(err, cix.ErrCancelled) || len(out) != 0 || p != (cix.Progress{}) {
			panic("cancel gate violated")
		}
		fmt.Printf("CANCEL_PASS %s ErrCancelled zero_progress\n", op)
	}
	// The other handle must complete while the first remains cancelled.
	encode(other, "unrelated", input[:4111], dir)
	must(e.Reset())
	encode(e, "reset", input[13:8197], dir)
	fmt.Println("GO_PASS local cooperative Cancel/Reset; unrelated handle usable; no in-flight interruption claim")
}

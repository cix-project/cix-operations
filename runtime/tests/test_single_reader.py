"""Focused single-reader contracts; native qualification is a separate phase."""
import argparse
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from cix_runtime import cli

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "binary space ü"
        self.source.write_bytes(bytes(range(256)))
        self.parser = argparse.ArgumentParser()

    def test_binary_empty_and_regular_symlink(self):
        for data in (bytes(range(256)), b""):
            self.source.write_bytes(data)
            link = self.root / "link"
            if link.exists():
                link.unlink()
            link.symlink_to(self.source)
            self.assertEqual(cli._read_named_input(self.parser, link, 256,
                             nofollow=False, context="single"), data)
        with self.assertRaises(OSError):
            cli._read_named_input(self.parser, link, 256, nofollow=True, context="batch")

    def test_exact_boundary_and_size_refusal(self):
        self.assertEqual(len(cli._read_named_input(self.parser, self.source, 256,
                         nofollow=False, context="single")), 256)
        with self.assertRaises(SystemExit):
            cli._read_named_input(self.parser, self.source, 255,
                                  nofollow=False, context="single")

    def test_growth_actual_read_and_close(self):
        actual_fstat = os.fstat
        actual_open = os.open
        fds = []
        def opened(*args):
            fd = actual_open(*args)
            fds.append(fd)
            return fd
        def stale(fd):
            info = actual_fstat(fd)
            values = list(info)
            values[6] = 1
            return os.stat_result(values)
        with patch.object(cli.os, "open", side_effect=opened), patch.object(cli.os, "fstat", side_effect=stale):
            with self.assertRaises(SystemExit):
                cli._read_named_input(self.parser, self.source, 8,
                                      nofollow=False, context="single")
        with self.assertRaises(OSError):
            os.fstat(fds[0])

    def test_nonregular_fifo_and_directory_refuse(self):
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        for source in (fifo, self.root):
            with self.assertRaises(SystemExit):
                cli._read_named_input(self.parser, source, 8,
                                      nofollow=False, context="single")

    def test_direction_caps_and_stdin_unchanged(self):
        with patch.object(cli.engine, "MAX_INPUT", 8), patch.object(cli, "TEST_INPUT_LIMIT", 12):
            with self.assertRaises(SystemExit):
                cli._read_input(self.parser, self.source, decompress=False)
            self.source.write_bytes(b"123456789")
            self.assertEqual(cli._read_input(self.parser, self.source, decompress=True), b"123456789")
            with self.assertRaises(SystemExit):
                cli._read_input(self.parser, self.source, decompress=False)
        stream = type("Stdin", (), {"buffer": io.BytesIO(b"raw")})()
        with patch.object(cli.sys, "stdin", stream):
            self.assertEqual(cli._read_input(self.parser, None), b"raw")

    def test_refusal_preserves_output_and_never_calls_codec(self):
        output = self.root / "output"
        output.write_bytes(b"KEEP")
        with patch.object(cli, "_requires_native", return_value=False), patch.object(cli.engine, "MAX_INPUT", 8), patch.object(cli.engine, "encode") as encode:
            with self.assertRaises(SystemExit):
                cli.main([str(self.source), "-f", "-o", str(output)])
        encode.assert_not_called()
        self.assertEqual(output.read_bytes(), b"KEEP")

    def test_parser_defaults_and_native_delegation(self):
        args = cli._argument_parser("cix").parse_args([])
        self.assertEqual(args.max_output, cli.engine.MAX_INPUT)
        self.assertEqual(args.memory, cli.engine.DEFAULT_MEMORY)
        self.assertEqual(args.threads, 4)
        with patch.object(cli, "_requires_native", return_value=True), patch.object(cli, "_native_stream", return_value=7) as native, patch.object(cli, "_read_input") as read:
            self.assertEqual(cli.main([str(self.source)]), 7)
        native.assert_called_once()
        read.assert_not_called()

if __name__ == "__main__":
    unittest.main()

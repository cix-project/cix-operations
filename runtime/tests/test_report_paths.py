"""Report ownership contracts; codecs/native execution are separately qualified."""
import argparse
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch
from cix_runtime import cli

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "input.tmp"
        self.output = self.root / "output.tmp"
        self.source.write_bytes(b"SOURCE")
        self.output.write_bytes(b"OUTPUT")

    def assert_refused_without_effect(self, report, *, force=False, output=True, decompress=False):
        argv = [str(self.source), "--report", str(report)]
        if output: argv += ["-o", str(self.output)]
        if force: argv += ["-f"]
        if decompress: argv += ["-d"]
        snapshot = {f: f.read_bytes() for f in self.root.iterdir() if f.is_file()}
        with patch.object(cli, "_requires_native") as route, patch.object(cli, "_native_stream") as native, patch.object(cli.engine, "encode") as encode, patch.object(cli, "_bounded_decode") as decode, patch.object(cli.engine, "_save") as save:
            with self.assertRaises(SystemExit):
                cli.main(argv)
        for effect in (route, native, encode, decode, save):
            effect.assert_not_called()
        for f,data in snapshot.items():
            self.assertEqual(f.read_bytes(), data)
        self.assertEqual(set(self.root.iterdir()), set(snapshot))

    def test_final_and_scratch_input_output_force_modes(self):
        for report in (self.source, self.source.with_suffix(""), self.output, self.output.with_suffix("")):
            for force in (False, True):
                for decompress in (False, True):
                    self.assert_refused_without_effect(report, force=force, decompress=decompress)

    def test_derived_output_collisions(self):
        self.assert_refused_without_effect(Path(str(self.source)+".cix"), output=False)
        self.assert_refused_without_effect(Path(str(self.source)+".out"), output=False, decompress=True)
        self.source = self.root / "archive.cix"
        self.source.write_bytes(b"SOURCE")
        self.assert_refused_without_effect(self.source.with_suffix(""), output=False, decompress=True)

    def test_symlink_final_and_scratch_aliases(self):
        for target in (self.source,self.output):
            for scratch in (False,True):
                alias = self.root / ("alias.tmp" if scratch else "alias")
                alias.symlink_to(target)
                report = alias.with_suffix("") if scratch else alias
                self.assert_refused_without_effect(report,force=True)
                alias.unlink()

    def test_hardlink_final_and_scratch_aliases(self):
        for target in (self.source,self.output):
            for scratch in (False,True):
                alias = self.root / ("alias.tmp" if scratch else "alias")
                os.link(target,alias)
                report = alias.with_suffix("") if scratch else alias
                self.assert_refused_without_effect(report,force=True)
                alias.unlink()

    def test_disjoint_native_route_and_defaults_unchanged(self):
        report=self.root/"report.json"
        with patch.object(cli,"_requires_native",return_value=True),patch.object(cli,"_native_stream",return_value=7) as native:
            self.assertEqual(cli.main([str(self.source),"--report",str(report)]),7)
        args,profile=native.call_args.args
        self.assertEqual(args.report,report)
        self.assertEqual(args.memory,cli.engine.DEFAULT_MEMORY)
        self.assertEqual(args.max_output,cli.engine.MAX_INPUT)
        self.assertEqual(profile,"default")
        self.assertIsNone(args.output)
        self.assertFalse(args.stdout)

    def test_stdin_stdout_disjoint_report_preflight(self):
        parser=cli._argument_parser("cix")
        args=parser.parse_args(["-","-c","--report",str(self.root/"report.json")])
        before=vars(args).copy()
        cli._validate_report_paths(parser,args,None)
        self.assertEqual(vars(args),before)

    def test_inspection_batch_report_refusals_unchanged(self):
        for argv in ([str(self.source),"-t"],[str(self.source),"-l"],[str(self.source),str(self.output)]):
            with patch.object(cli.engine,"_save") as save,patch.object(cli,"_requires_native") as route:
                with self.assertRaises(SystemExit):
                    cli.main(argv+["--report",str(self.root/"report.json")])
            save.assert_not_called()
            route.assert_not_called()

if __name__=="__main__":
    unittest.main()

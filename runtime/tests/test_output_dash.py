import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from cix_runtime import cli

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.source=self.root/"input"
        self.source.write_bytes(b"binary")
    def test_single_normalized_before_report_and_route(self):
        with patch.object(cli,"_run_one",return_value=0) as run:
            self.assertEqual(cli.main([str(self.source),"--output","-"]),0)
        args=run.call_args.args[1]
        self.assertTrue(args.stdout)
        self.assertIsNone(args.output)
        self.assertEqual(args.input,str(self.source))
    def test_conflict_alias_and_inspection_batch_refusals(self):
        variants=[
            ([str(self.source),"-c","-o","-"],"cix"),
            ([str(self.source),"-o","-"],"cixcat"),
            ([str(self.source),"-t","-o","-"],"cix"),
            ([str(self.source),"-l","-o","-"],"cix"),
            ([str(self.source),str(self.source),"-o","-"],"cix"),
            ([str(self.source),"-c","-o",str(self.root/"out")],"cix")]
        for argv,program in variants:
            with self.subTest(argv=argv,program=program),patch.dict(os.environ,{"CIX_RUNTIME_PROGRAM":program}),patch.object(cli,"_run_one") as run:
                with self.assertRaises(SystemExit):cli.main(argv)
                run.assert_not_called()
    def test_uncix_and_stdin_delegation_preserved(self):
        with patch.dict(os.environ,{"CIX_RUNTIME_PROGRAM":"uncix"}),patch.object(cli,"_run_one",return_value=0) as run:
            cli.main([str(self.source),"-o","-"])
        self.assertTrue(run.call_args.args[1].decompress)
        with patch.object(cli,"_requires_native",return_value=True),patch.object(cli,"_native_stream",return_value=7) as native:
            self.assertEqual(cli.main(["-","-o","-"]),7)
        args=native.call_args.args[0]
        self.assertTrue(args.stdout);self.assertIsNone(args.output);self.assertEqual(args.input,"-")
    def test_delegated_command_has_stdout_no_output_operand(self):
        with patch.object(cli,"_requires_native",return_value=True),patch("cix_runtime.backends._native_binary",return_value=Path("/native")),patch.object(cli.subprocess,"call",return_value=0) as call:
            cli.main([str(self.source),"-o","-"])
        command=call.call_args.args[0]
        self.assertIn("-c",command);self.assertNotIn("-o",command)
    def test_wholeinput_binary_stdout_and_report(self):
        data=bytes(range(256))
        stdout=type("Stdout",(),{"buffer":io.BytesIO()})()
        report=self.root/"report.json"
        with patch.object(cli,"_requires_native",return_value=False),patch.object(cli.engine,"encode",return_value=(data,{})) as encode,patch.object(cli.sys,"stdout",stdout):
            self.assertEqual(cli.main([str(self.source),"-o","-","--report",str(report)]),0)
        self.assertEqual(stdout.buffer.getvalue(),data)
        self.assertEqual(encode.call_args.kwargs["progress_path"],report)
        self.assertFalse((self.root/"-").exists())
    def test_absolute_literal_dash_and_defaults_retained(self):
        literal=self.root/"-"
        with patch.object(cli,"_run_one",return_value=0) as run:
            cli.main([str(self.source),"-o",str(literal)])
        args=run.call_args.args[1]
        self.assertFalse(args.stdout);self.assertEqual(args.output,literal)
        self.assertEqual(args.max_output,cli.engine.MAX_INPUT)
        self.assertEqual(args.memory,cli.engine.DEFAULT_MEMORY)
        self.assertEqual(args.threads,4)
if __name__=="__main__":unittest.main()

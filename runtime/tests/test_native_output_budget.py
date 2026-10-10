import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from cix_runtime import cli

class Tests(unittest.TestCase):
    def command(self, argv):
        with patch.object(cli,"_requires_native",return_value=True),patch("cix_runtime.backends._native_binary",return_value=Path("/qualified/native")),patch.object(cli.subprocess,"call",return_value=0) as call:
            self.assertEqual(cli.main(argv),0)
        return call.call_args.args[0]
    def test_default_decode_bound(self):
        command=self.command(["-d","archive","-c"])
        at=command.index("--max-output")
        self.assertEqual(command[at+1],str(cli.engine.MAX_INPUT)+"B")
        self.assertIn("-d",command)
    def test_explicit_units_and_zero(self):
        for value,expected in (("1KiB","1024B"),("0","0B")):
            with self.subTest(value=value):
                command=self.command(["-d","archive","-c","--max-output",value])
                self.assertEqual(command[command.index("--max-output")+1],expected)
    def test_encode_command_unchanged(self):
        command=self.command(["input","-c","--max-output","1KiB"])
        self.assertNotIn("--max-output",command)
        self.assertNotIn("-d",command)
    def test_uncix_alias_and_named_force(self):
        with patch.dict(os.environ,{"CIX_RUNTIME_PROGRAM":"uncix"}):
            command=self.command(["archive","-o","restored","-f","--max-output","42"])
        self.assertIn("-f",command)
        self.assertEqual(command[command.index("-o")+1],"restored")
        self.assertEqual(command[command.index("--max-output")+1],"42B")
    def test_stdout_dash_and_memory_remain_separate(self):
        command=self.command(["-d","archive","-o","-","--max-output","1KiB","--memory","256MiB"])
        self.assertIn("-c",command);self.assertNotIn("-o",command)
        self.assertEqual(command[command.index("--memory")+1],"268435456B")
    def test_invalid_bounds_refuse_before_native(self):
        for value in ("-1","bad","1bogus"):
            with patch.object(cli,"_native_stream") as native:
                with self.assertRaises(SystemExit):cli.main(["-d","archive","--max-output",value])
                native.assert_not_called()
    def test_wholeinput_decode_not_delegated(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"frame";source.write_bytes(b"frame")
            output=Path(tmp)/"out"
            with patch.object(cli,"_requires_native",return_value=False),patch.object(cli,"_bounded_decode",return_value=b"restored") as decode,patch.object(cli,"_native_stream") as native:
                self.assertEqual(cli.main(["-d",str(source),"-o",str(output),"--max-output","7"]),0)
            self.assertEqual(decode.call_args.kwargs["max_output_bytes"],7)
            native.assert_not_called()

class ActualConsumerTests(unittest.TestCase):
    """Run ONLY in shared selected native phase with exact pinned new CLI/fixtures."""
    def setUp(self):
        self.binary=Path(os.environ["CIX_QUAL_NATIVE_BINARY"])
        self.archive=Path(os.environ["CIX_QUAL_BINARY_ARCHIVE"])
        self.empty_archive=Path(os.environ["CIX_QUAL_EMPTY_ARCHIVE"])
        self.expected=Path(os.environ["CIX_QUAL_EXPECTED_BINARY"]).read_bytes()
        self.root=Path(os.environ["CIX_QUAL_OUTPUT_ROOT"])/self._testMethodName
        self.root.mkdir(exist_ok=True)
        self.records=[]
    def actual(self, archive, cap, output=None, report=None):
        argv=["-d",str(archive),"--max-output",str(cap),"--memory","256MiB"]
        if output:argv+=["-o",str(output),"-f"]
        else:argv+=["-o","-"]
        if report:argv+=["--report",str(report)]
        actual_run=subprocess.run
        def capture(command):
            result=actual_run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,check=False,cwd=self.root)
            index=len(self.records)
            (self.root/(str(index)+".stdout")).write_bytes(result.stdout)
            (self.root/(str(index)+".stderr")).write_bytes(result.stderr)
            self.records.append(result)
            return result.returncode
        with patch.object(cli,"_requires_native",return_value=True),patch("cix_runtime.backends._native_binary",return_value=self.binary),patch.object(cli.subprocess,"call",side_effect=capture):
            code=cli.main(argv)
        return code,self.records[-1]
    def test_actual_stdout_exact_under_and_zero(self):
        cap=len(self.expected)
        code,result=self.actual(self.archive,cap)
        self.assertEqual(code,0);self.assertEqual(result.stdout,self.expected)
        code,result=self.actual(self.archive,cap-1)
        self.assertNotEqual(code,0);self.assertLessEqual(len(result.stdout),cap-1)
        code,result=self.actual(self.empty_archive,0)
        self.assertEqual(code,0);self.assertEqual(result.stdout,b"")
        code,result=self.actual(self.archive,0)
        self.assertNotEqual(code,0);self.assertEqual(result.stdout,b"")
    def test_actual_named_failure_preserves_and_success(self):
        output=self.root/"restored";output.write_bytes(b"KEEP")
        report=self.root/"selection.json"
        before=self.archive.read_bytes()
        code,_=self.actual(self.archive,len(self.expected)-1,output=output,report=report)
        self.assertNotEqual(code,0);self.assertEqual(output.read_bytes(),b"KEEP")
        self.assertEqual(self.archive.read_bytes(),before)
        self.assertFalse(list(self.root.glob(".restored.cix-tmp-*")))
        code,_=self.actual(self.archive,len(self.expected),output=output)
        self.assertEqual(code,0);self.assertEqual(output.read_bytes(),self.expected)
        self.assertFalse(list(self.root.glob(".restored.cix-tmp-*")))
        self.assertFalse((self.root/"-").exists())

if __name__=="__main__":unittest.main()

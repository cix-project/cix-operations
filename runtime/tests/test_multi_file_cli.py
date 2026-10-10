import contextlib,hashlib,io,json,os,stat,struct,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from cix_runtime import cli,engine
class Tests(unittest.TestCase):
 def raw(self,data):return struct.pack('<5sQ32s',b'CIXR1',len(data),hashlib.sha256(data).digest())+data
 def run_cli(self,args,alias='cix'):
  out=io.StringIO();err=io.StringIO()
  with patch.dict(os.environ,{'CIX_RUNTIME_PROGRAM':alias}),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
   try:code=cli.main(args)
   except SystemExit as e:code=e.code
   except (ValueError,OSError,RuntimeError):code=1
  return code,out.getvalue(),err.getvalue()
 def test_actual_named_binary_empty_encode_decode(self):
  with tempfile.TemporaryDirectory() as tmp:
   paths=[Path(tmp)/'binary ü space',Path(tmp)/'empty']
   values=[bytes(range(256))*4,b'']
   for p,b in zip(paths,values):p.write_bytes(b)
   code,out,err=self.run_cli(['--fast','--threads','1','--memory','512MiB',*map(str,paths)])
   self.assertEqual((code,out),(0,''),err)
   archives=[Path(str(p)+'.cix') for p in paths]
   for p in paths:self.assertTrue(p.exists())
   for p in paths:p.unlink()
   code,out,err=self.run_cli(['-d','--memory','512MiB','--max-output','1MiB',*map(str,archives)])
   self.assertEqual((code,out),(0,''),err)
   self.assertEqual([p.read_bytes() for p in paths],values)
 def test_continue_after_bad_middle(self):
  with tempfile.TemporaryDirectory() as tmp:
   paths=[Path(tmp)/('f'+str(i)+'.cix') for i in range(3)]
   for p,b in zip(paths,[self.raw(b'one'),b'XXXXX',self.raw(b'last')]):p.write_bytes(b)
   code,out,err=self.run_cli(['-d','--max-output','1MiB',*map(str,paths)])
   self.assertEqual((code,out),(1,''));self.assertIn('1 of 3',err)
   self.assertEqual(paths[0].with_suffix('').read_bytes(),b'one')
   self.assertFalse(paths[1].with_suffix('').exists())
   self.assertEqual(paths[2].with_suffix('').read_bytes(),b'last')
   self.assertFalse(list(Path(tmp).glob('.*')))
 def test_collision_preflight_zero_effects(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'x';p.write_bytes(b'original');q=Path(str(p)+'.cix');q.write_bytes(b'archive sentinel')
   with patch.object(cli,'_run_one',side_effect=AssertionError('effect')):
    self.assertEqual(self.run_cli(['-f',str(p),str(q)])[0],2)
    self.assertEqual(self.run_cli(['-f',str(p),str(p)])[0],2)
    self.assertEqual(self.run_cli(['-f',str(p),str(p.parent/'.'/p.name)])[0],2)
   self.assertEqual(p.read_bytes(),b'original');self.assertEqual(q.read_bytes(),b'archive sentinel')
 def test_ambiguous_batch_refusal(self):
  with patch.object(cli,'_run_one',side_effect=AssertionError('effect')):
   for flags in [['-c'],['-o','output'],['--report','report']]:self.assertEqual(self.run_cli([*flags,'one','two'])[0],2)
   self.assertEqual(self.run_cli(['-','two'])[0],2)
   self.assertEqual(self.run_cli(['one','two'],'cixcat')[0],2)
 def test_existing_output_not_overwritten(self):
  with tempfile.TemporaryDirectory() as tmp:
   a=Path(tmp)/'one.cix';b=Path(tmp)/'two.cix';a.write_bytes(self.raw(b'one'));b.write_bytes(self.raw(b'two'))
   destination=a.with_suffix('');destination.write_bytes(b'sentinel')
   self.assertEqual(self.run_cli(['-d','--max-output','1MiB',str(a),str(b)])[0],1)
   self.assertEqual(destination.read_bytes(),b'sentinel');self.assertEqual(b.with_suffix('').read_bytes(),b'two')
 def test_batch_inspection_json_and_single_unchanged(self):
  with tempfile.TemporaryDirectory() as tmp:
   paths=[Path(tmp)/'binary.cix',Path(tmp)/'empty.cix']
   for p,b in zip(paths,[b'payload',b'']):p.write_bytes(self.raw(b))
   for flag in ['-t','-l']:
    code,out,err=self.run_cli([flag,'--json','--max-output','1MiB',*map(str,paths)])
    self.assertEqual(code,0,err);rows=[json.loads(row) for row in out.splitlines()]
    self.assertEqual([row['input'] for row in rows],list(map(str,paths)))
    code,out,_=self.run_cli([flag,'--json','--max-output','1MiB',str(paths[0])]);self.assertEqual(code,0);self.assertNotIn('input',json.loads(out))
   self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()),['binary.cix','empty.cix'])
 def test_nonregular_and_growth_refusal(self):
  with tempfile.TemporaryDirectory() as tmp:
   fifo=Path(tmp)/'fifo';os.mkfifo(fifo);good=Path(tmp)/'good.cix';good.write_bytes(self.raw(b'ok'))
   self.assertEqual(self.run_cli(['-d','--max-output','1MiB',str(fifo),str(good)])[0],1)
   self.assertEqual(good.with_suffix('').read_bytes(),b'ok')
   growing=Path(tmp)/'growing';growing.write_bytes(bytes(65));info=list(os.stat(growing));info[6]=0
   with patch.object(engine,'MAX_INPUT',64),patch.object(cli.os,'fstat',return_value=os.stat_result(info)):
    with self.assertRaises(ValueError):cli._read_batch_input(cli._BatchParser(),growing,False)
 def test_batch_does_not_delegate_stream(self):
  with tempfile.TemporaryDirectory() as tmp:
   a=Path(tmp)/'a.cix';b=Path(tmp)/'b.cix';a.write_bytes(self.raw(b'a'));b.write_bytes(self.raw(b'b'))
   with patch.object(cli,'_native_stream',side_effect=AssertionError('stream')):
    self.assertEqual(self.run_cli(['-d','--max-output','1MiB',str(a),str(b)])[0],0)
 def test_single_input_run_one_arguments(self):
  with patch.object(cli,'_run_one',return_value=0) as run:
   self.assertEqual(self.run_cli(['-d','one.cix'])[0],0)
   self.assertEqual(run.call_args.args[1].input,'one.cix');self.assertFalse(run.call_args.kwargs)
if __name__=='__main__':unittest.main()

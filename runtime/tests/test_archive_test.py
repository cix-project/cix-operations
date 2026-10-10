import base64,contextlib,hashlib,io,json,os,struct,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from cix_runtime import cli,engine
class Input:
 def __init__(self,data):self.buffer=io.BytesIO(data)
class Tests(unittest.TestCase):
 def invoke(self,args,data,alias='cix'):
  out=io.StringIO();err=io.StringIO()
  with patch('sys.stdin',Input(data)),patch.dict(os.environ,{'CIX_RUNTIME_PROGRAM':alias}),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
   try:code=cli.main(args)
   except SystemExit as e:code=e.code
   except (ValueError,OSError,RuntimeError):code=1
  return code,out.getvalue(),err.getvalue()
 def raw(self,data):return struct.pack('<5sQ32s',b'CIXR1',len(data),hashlib.sha256(data).digest())+data
 def test_raw_binary_empty(self):
  for data in [bytes(range(256))*4,b'']:
   frame=self.raw(data)
   self.assertEqual(self.invoke(['-t','--memory','512MiB','--max-output','1MiB','-'],frame)[:2],(0,''))
   code,out,_=self.invoke(['--test','--json','--memory','512MiB','--max-output','1MiB','-'],frame)
   self.assertEqual(code,0);report=json.loads(out)
   self.assertEqual(report,{'schema':'cix-decoder-test-v1','status':'decoder_validation_completed','archive_bytes':len(frame),'output_bytes':len(data)})
   self.assertEqual(out,json.dumps(report,sort_keys=True,separators=(',',':'))+'\n')
 def test_native_fixed_binary_empty(self):
  fixtures=json.loads((Path(__file__).parent/'fixtures.json').read_text())
  for fixture in fixtures.values():
   frame=base64.b64decode(fixture['base64']);self.assertEqual(hashlib.sha256(frame).hexdigest(),fixture['sha256'])
   code,out,_=self.invoke(['-t','--json','--memory','512MiB','--max-output','1MiB','-'],frame)
   self.assertEqual(code,0);self.assertEqual(json.loads(out)['output_bytes'],fixture['plain_bytes'])
   self.assertEqual(self.invoke(['-t','--json','--memory','512MiB','--max-output','1MiB','-'],frame[:16])[:2],(1,''))
 def test_refusals_publish_no_success(self):
  frame=self.raw(b'binary')
  for invalid in [b'',b'CIXW1',b'XXXXX',frame[:-1],frame+b'trailing',frame[:-1]+b'X']:
   code,out,_=self.invoke(['-t','--json','--memory','512MiB','--max-output','1MiB','-'],invalid)
   self.assertNotEqual(code,0);self.assertEqual(out,'')
  self.assertEqual(self.invoke(['-t','--json','--max-output','1B','-'],frame)[:2],(1,''))
 def test_parser_conflicts(self):
  for args in [['-t','-l'],['-t','--best'],['-t','--fast'],['-t','--explain'],['-t','--force'],['-t','-o','never'],['-t','--report','never'],['--json']]:
   code,out,_=self.invoke(args,b'CIXW1');self.assertEqual(code,2);self.assertEqual(out,'')
 def test_aliases_and_single_bounded_decode(self):
  for alias in ['cix','uncix','cixcat']:
   with patch.object(cli,'_bounded_decode',return_value=b'secret') as decoder,patch.object(engine,'encode',side_effect=AssertionError('encode')),patch.object(cli,'_atomic_write',side_effect=AssertionError('write')),patch.object(cli,'_native_stream',side_effect=AssertionError('stream')):
    self.assertEqual(self.invoke(['-t','-d','-c','--max-output','1MiB','-'],b'CIXW1',alias)[:2],(0,''))
    decoder.assert_called_once()
    self.assertEqual(decoder.call_args.kwargs['max_output_bytes'],1048576)
 def test_named_file_no_sibling_output(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'frame.cix';p.write_bytes(self.raw(b'payload'))
   self.assertEqual(self.invoke(['-t','--max-output','1MiB',str(p)],b'')[:2],(0,''))
   self.assertEqual(sorted(x.name for x in Path(tmp).iterdir()),['frame.cix'])
 def test_listing_remains_identifier_only(self):
  code,out,_=self.invoke(['-l','--json','-'],b'CIXW1');self.assertEqual(code,0);self.assertEqual(json.loads(out)['integrity'],'not_checked')
  self.assertEqual(self.invoke(['-t','--json','--max-output','1MiB','-'],b'CIXW1')[:2],(1,''))
 def test_input_guard_precedes_decoder(self):
  with patch.object(cli,'_read_test_input',side_effect=ValueError('bounded input refused')),patch.object(cli,'_bounded_decode',side_effect=AssertionError('decoder called')):
   self.assertEqual(self.invoke(['-t','-'],b'')[:2],(1,''))
 def test_actual_read_cap_after_size_check(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'growing';p.write_bytes(bytes(65))
   info=os.stat(p)
   # Simulate the same regular file growing after the descriptor size snapshot.
   snapshot=list(info);snapshot[6]=0
   with patch.object(cli,'TEST_INPUT_LIMIT',64),patch.object(cli.os,'fstat',return_value=os.stat_result(snapshot)),patch.object(cli,'_bounded_decode',side_effect=AssertionError('decoder called')):
    self.assertEqual(self.invoke(['-t',str(p)],b'')[:2],(2,''))
 def test_nonregular_refusal_before_decode(self):
  with tempfile.TemporaryDirectory() as tmp:
   fifo=Path(tmp)/'fifo';os.mkfifo(fifo)
   with patch.object(cli,'_bounded_decode',side_effect=AssertionError('decoder called')):
    self.assertEqual(self.invoke(['-t',str(fifo)],b'')[:2],(2,''))
    self.assertEqual(self.invoke(['-t',tmp],b'')[:2],(2,''))
 def test_actual_stdin_read_cap(self):
  with patch.object(cli,'TEST_INPUT_LIMIT',64),patch.object(cli,'_bounded_decode',side_effect=AssertionError('decoder called')):
   self.assertEqual(self.invoke(['-t','-'],bytes(65))[:2],(2,''))
if __name__=='__main__':unittest.main()

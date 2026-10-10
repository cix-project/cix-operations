import io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from cix_runtime import metadata,cli
class Tests(unittest.TestCase):
 def test_all_signatures_not_integrity(self):
  for magic in metadata.FORMATS:
   result=metadata.identify(magic)
   self.assertEqual(result['archive_bytes'],5)
   self.assertEqual(result['integrity'],'not_checked')
 def test_refusals_and_bound(self):
  for data in [b'',b'CIXW',b'XXXXX',b'CIXW1'+bytes(metadata.MAX_METADATA_INPUT)]:
   with self.assertRaises(ValueError):metadata.identify(data)
  stream=io.BytesIO(b'CIXW1'+bytes(metadata.MAX_METADATA_INPUT))
  with self.assertRaises(ValueError):metadata.read_metadata(None,stream)
  self.assertEqual(stream.tell(),metadata.MAX_METADATA_INPUT+1)
 def test_regular_file_and_symlink(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'frame';p.write_bytes(b'CIXW1')
   self.assertEqual(metadata.read_metadata(p,io.BytesIO())['format'],'CIXW1')
   link=Path(tmp)/'link';link.symlink_to(p)
   with self.assertRaises(OSError):metadata.read_metadata(link,io.BytesIO())
 def test_cli_no_decoder(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'frame';p.write_bytes(b'CIXW1');out=io.StringIO()
   with patch.object(cli.engine,'decode',side_effect=AssertionError('decode called')),patch.object(cli,'_native_stream',side_effect=AssertionError('native called')),patch('sys.stdout',out):
    self.assertEqual(cli.main(['-l','--json',str(p)]),0)
   self.assertEqual(json.loads(out.getvalue())['integrity'],'not_checked')
if __name__=='__main__':unittest.main()

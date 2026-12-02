import io,json,tempfile,unittest,zipfile
from pathlib import Path
from freeze import *
class Tests(unittest.TestCase):
 def test_path_guard(self):
  for name in ('../x','/x','a/../x','a\\b','.opaqra_lab/x','a/private.pem','a/x.db','a/.env.local','a/staged_ticket.json'):
   with self.subTest(name=name),self.assertRaises(ValueError):safe_name(name,True)
  self.assertEqual(str(safe_name('opaqra_core/key.py',True)),'opaqra_core/key.py')
 def test_symlink(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);(r/'real').write_text('x');(r/'link').symlink_to(r/'real')
   with self.assertRaises(ValueError):read(r,'link')
 def test_archive(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);(r/'a.py').write_bytes(b'x');(r/'private.pem').write_bytes(b'private')
   data=zip_sources(r,['a.py']);self.assertEqual(zip_manifest(data),{'a.py':sha(b'x')})
 def test_hash_mismatch(self):
  with self.assertRaises(ValueError):verify_hashes({'x':'a'},{'x':'b'})
 def test_validation_link(self):
  b=b'baseline';v={'revision':'28.8.2-leakage-validation','finished':True,'failure':None,'baseline_report':PurePosixPath(BASELINE).name,'baseline_sha256':sha(b),'source_sha256':{'x':'hash'},'baseline_experiment_sha256':{},'validation_sha256':{}}
  raw={('reports',BASELINE):b,('reports',VALIDATION):json.dumps(v).encode()}
  self.assertEqual(validate_reports(raw,{'x':'hash'})['latest_source_hashes_verified'],1)
  raw[('reports',BASELINE)]=b'changed'
  with self.assertRaises(ValueError):validate_reports(raw,{'x':'hash'})
 def test_bundle_tampering(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'out';f={'evidence/a.json':b'{}'};m={'files':{k:{'sha256':sha(v),'bytes':len(v)} for k,v in f.items()}}
   write_bundle(p,f,m);self.assertEqual(verify_bundle(p),1)
   (p/'evidence/a.json').write_bytes(b'[]')
   with self.assertRaises(ValueError):verify_bundle(p)
 def test_existing_output(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(FileExistsError):write_bundle(Path(d),{}, {'files':{}})
if __name__=='__main__':unittest.main(verbosity=2)

import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import closing
import shutil
import setup as s

class Tests(unittest.TestCase):
    def test_fresh_and_existing(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); s.require_fresh(root)
            (root/'.opaqra_lab').mkdir()
            with self.assertRaises(s.SetupError): s.require_fresh(root)
    def test_dangling_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'.venv').symlink_to(root/'missing')
            with self.assertRaises(s.SetupError): s.require_fresh(root)
    def test_exclusive(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'key'; s.create_exclusive(path,b'a')
            with self.assertRaises(FileExistsError): s.create_exclusive(path,b'b')
            self.assertEqual(path.read_bytes(),b'a')
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
    def test_context(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as t:
            root=Path(d); (root/'src').mkdir(); (root/'src'/'a').write_text('a'); (root/'secret.pem').write_text('not copied')
            s.build_context(root,Path(t),['src/a'])
            self.assertEqual([str(p.relative_to(t)) for p in Path(t).rglob('*') if p.is_file()],['src/a'])
    def test_build_order(self):
        with patch.object(s,'build_context'),patch.object(s,'run') as run:
            s.build_images(Path('.'),{'OPAQRA_OLLAMA_VERSION':'0.6.3'})
            self.assertEqual([c.args[0][3] for c in run.call_args_list],list(s.IMAGES))
    def test_remote_guard(self):
        with patch.object(s,'run') as run:
            with self.assertRaises(s.SetupError): s.docker_preflight(Path('.'),{'DOCKER_HOST':'tcp://example.invalid'},False)
            run.assert_not_called()
    def test_existing_project(self):
        with patch.object(s,'run',side_effect=['unix:///tmp/docker.sock','29','abc']):
            with self.assertRaisesRegex(s.SetupError,'Existing Docker project'): s.docker_preflight(Path('.'),{},False)
    def test_existing_image(self):
        with patch.object(s,'run',side_effect=['unix:///tmp/docker.sock','29','','','opaqra-stage:local']):
            with self.assertRaisesRegex(s.SetupError,'Existing OPAQRA image'): s.docker_preflight(Path('.'),{},False)
    def test_actual_provisioning(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for n in ('services/create_database.py','services/create_agent_identity.py','deployment/provision_flow_keys.py','deployment/split_resources.py','deployment/ledger/ledger.py'):
                target=root/n; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(s.ROOT/n,target)
            s.provision(root,sys.executable,True)
            expected={'hr':{'employee_id','department','eligible'},'payroll':{'employee_id','salary'},'notification':{'employee_id','name','email'}}
            for role,cols in expected.items():
                db=root/'deployment/flow-data'/f'{role}.db'
                with closing(sqlite3.connect(db)) as conn:
                    self.assertEqual({x[1] for x in conn.execute('PRAGMA table_info(employees)')},cols)
                    self.assertEqual(conn.execute('SELECT count(*) FROM employees').fetchone()[0],5)
                self.assertEqual(db.stat().st_mode & 0o777,0o600)
            lab=root/'.opaqra_lab'
            self.assertEqual((lab/'agent_public.pem').read_bytes(),(root/'deployment/flow-keys/public/agent_signing.pem').read_bytes())
            self.assertTrue((lab/'ledger/audit_public.pem').is_file())
            self.assertFalse((lab/'ledger/trust.json').exists())
            self.assertFalse((lab/'staged_workflow_ticket.json').exists())
            self.assertEqual((lab/'operator_token').stat().st_mode & 0o777,0o600)
            before=(lab/'agent_public.pem').read_bytes()
            with self.assertRaises(s.SetupError): s.provision(root,sys.executable,True)
            self.assertEqual((lab/'agent_public.pem').read_bytes(),before)
if __name__=='__main__': unittest.main(verbosity=2)

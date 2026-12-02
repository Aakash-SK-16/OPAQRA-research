"""Offline tests of lab orchestration. Docker runtime checks are separate."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import run_integration as lab


class Tests(unittest.TestCase):
    def test_compose_scope(self):
        root=Path('/tmp/unique-v2-lab')
        tags={k:'opaqra-v2-test-'+k+':local' for k in ('stage','agent','mcp')}
        spec=lab.compose_spec(root,tags)
        self.assertEqual(set(spec['services']),set(lab.ROLES)|{'agent','mcp'})
        for role,s in spec['services'].items():
            self.assertTrue(s['read_only']); self.assertEqual(s['cap_drop'],['ALL'])
            self.assertFalse('container_name' in s or 'network_mode' in s)
            self.assertTrue(s['image'].startswith('opaqra-v2-test-'))
            for v in s['volumes']:
                self.assertTrue(Path(v['source']).is_relative_to(root))
                self.assertFalse(v['bind']['create_host_path'])
                self.assertEqual(v['read_only'],v['target']!='/state')
            if role in lab.ROLES:
                self.assertEqual(s['ports'],[f'127.0.0.1::{lab.PORTS[role]}'])
            else:
                self.assertNotIn('ports',s)
                self.assertEqual(set(s['networks']),{'agent-'+r for r in lab.ROLES})
        self.assertTrue(all('external' not in n for n in spec['networks'].values()))
        self.assertTrue(spec['networks']['hr-payroll']['internal'])
        self.assertTrue(spec['networks']['payroll-notification']['internal'])

    def test_source_only_build(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'src'; ctx=Path(d)/'lab/source'; ctx.mkdir(parents=True)
            for f in lab.FILES+lab.PROVISION:
                p=root/f; p.parent.mkdir(parents=True,exist_ok=True); p.write_text('source')
            (root/'secret.pem').write_text('not copied')
            (root/'Dockerfile.stage').write_text('FROM opaqra-distributed:local\n')
            (root/'deployment/isolated-agent/Dockerfile.agent').write_text('FROM opaqra-stage:local\n')
            (root/'deployment/mcp/Dockerfile').write_text('FROM opaqra-isolated-agent:local\n')
            lab.copy_source(root,ctx); tags=lab.render_builds(ctx,'opaqra-v2-test')
            self.assertEqual({str(p.relative_to(ctx)) for p in ctx.rglob('*') if p.is_file()},set(lab.FILES)|{'sdk_probe.py'})
            self.assertIn('FROM '+tags['distributed'],(ctx/'Dockerfile.stage').read_text())
            self.assertIn('FROM '+tags['stage'],(ctx/'deployment/isolated-agent/Dockerfile.agent').read_text())
            self.assertIn('FROM '+tags['agent'],(ctx/'deployment/mcp/Dockerfile').read_text())
            self.assertFalse((ctx/'secret.pem').exists())
            self.assertEqual((root/'Dockerfile.stage').read_text(),'FROM opaqra-distributed:local\n')

    def fixture(self,d):
        root=Path(d)
        for role in lab.ROLES:
            p=root/f'deployment/stage-state/{role}/stages.db'; p.parent.mkdir(parents=True)
            with closing(sqlite3.connect(p)) as conn,conn:
                conn.executescript('CREATE TABLE stages(workflow_id,status,payload); CREATE TABLE bound_admissions(workflow_id); CREATE TABLE outbox(workflow_id,employee_id,recipient,message,status);')
                conn.execute('INSERT INTO stages VALUES(?,?,?)',('test','COMPLETED','{}'))
                conn.execute('INSERT INTO bound_admissions VALUES(?)',('test',))
                if role=='notification': conn.executemany('INSERT INTO outbox VALUES(?,?,?,?,?)',[('test',*r) for r in lab.EXPECTED])
        return root,{'payload':{'workflow_id':'test'}}

    def test_exact_state(self):
        with tempfile.TemporaryDirectory() as d:
            root,t=self.fixture(d); lab.verify_state(root,t)

    def test_wrong_amount(self):
        with tempfile.TemporaryDirectory() as d:
            root,t=self.fixture(d)
            with closing(sqlite3.connect(root/'deployment/stage-state/notification/stages.db')) as conn,conn:
                conn.execute("UPDATE outbox SET message='wrong' WHERE employee_id='EMP001'")
            with self.assertRaises(RuntimeError): lab.verify_state(root,t)

    def test_duplicate_admission(self):
        with tempfile.TemporaryDirectory() as d:
            root,t=self.fixture(d)
            with closing(sqlite3.connect(root/'deployment/stage-state/hr/stages.db')) as conn,conn:
                conn.execute("INSERT INTO bound_admissions VALUES('test')")
            with self.assertRaises(RuntimeError): lab.verify_state(root,t)

    def test_incomplete_stage(self):
        with tempfile.TemporaryDirectory() as d:
            root,t=self.fixture(d)
            with closing(sqlite3.connect(root/'deployment/stage-state/payroll/stages.db')) as conn,conn:
                conn.execute("UPDATE stages SET status='PROCESSING'")
            with self.assertRaises(RuntimeError): lab.verify_state(root,t)

if __name__=='__main__': unittest.main(verbosity=2)

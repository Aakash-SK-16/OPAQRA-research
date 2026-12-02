import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import Mock
from batch_benchmark import capacity, reconcile, wait_capacity, verify_report


def bound(n):
    return {'policy':{'principal':'AGENT001','limit_per_resource':3,'window_seconds':300}, 'resources':[{'resource':r,'available':True,'limit':3,'remaining':n} for r in ('hr','payroll','notification')]}


def recovery():
    return {'complete_snapshot':True,'summary':{'COMPLETED':20,'EXPIRED':2},'workflow_count':22}


class Tests(unittest.TestCase):
    def test_capacity(self):
        d=bound(2); d['resources'][0]['remaining']=0
        self.assertEqual(capacity(d),0)
    def test_wrong_policy(self):
        d=bound(2); d['policy']['limit_per_resource']=5
        with self.assertRaises(ValueError): capacity(d)
    def test_missing_resource(self):
        d=bound(2); d['resources'].pop()
        with self.assertRaises(ValueError): capacity(d)
    def test_unavailable(self):
        d=bound(2); d['resources'][0]['available']=False
        with self.assertRaises(ValueError): capacity(d)
    def test_uncertain(self):
        d=recovery(); d['summary']['WAITING']=1
        with self.assertRaises(ValueError): reconcile(d)
    def test_wait(self):
        get=Mock(side_effect=[recovery(),bound(0),recovery(),bound(1)])
        pause=Mock(); clock=Mock(side_effect=[0,0,5])
        self.assertEqual(wait_capacity(get,clock,pause),5000)
        pause.assert_called_once_with(5)
    def test_wait_limit(self):
        with self.assertRaises(RuntimeError): wait_capacity(Mock(side_effect=[recovery(),bound(0)]),Mock(side_effect=[0,330]),Mock())
    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.json'; p.write_text(json.dumps({'schema':'OPAQRA-LIVE-BENCHMARK-V1','outcome':'COMPLETED','mode':'host_signed_http_no_ai','unique_references':3,'calls':[{'http_status':200,'allowlist_passed':True}]*4}))
            self.assertEqual(verify_report({p}),p.name)
            p.write_text('{}')
            with self.assertRaises(ValueError): verify_report({p})
    def test_missing_report(self):
        with self.assertRaises(ValueError): verify_report(set())

if __name__ == '__main__': unittest.main(verbosity=2)

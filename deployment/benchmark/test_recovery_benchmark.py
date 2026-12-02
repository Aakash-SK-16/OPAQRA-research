import sys
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
from recovery_benchmark import measure, summarize, SCHEMA, preflight, child_error_category
import os
import subprocess


class Tests(unittest.TestCase):
    def measure_fake(self, lines, status=0):
        with tempfile.TemporaryDirectory() as tmp, patch('recovery_benchmark.ROOT', Path(tmp)):
            return measure([sys.executable, '-u', '-c', 'import sys; print(%r); sys.exit(%d)' % ('\n'.join(lines),status)], ('start','end'), 0, 1)

    def test_success(self):
        r = self.measure_fake(['start','ignored','end'])
        self.assertEqual(r['exit_code'],0)
        self.assertEqual(r['observed_markers'],2)
        self.assertGreaterEqual(r['recovery_interval_ms'],0)

    def test_missing_marker(self):
        r = self.measure_fake(['start'])
        self.assertNotIn('recovery_interval_ms',r)

    def test_wrong_order(self):
        r = self.measure_fake(['end','start'])
        self.assertNotIn('recovery_interval_ms',r)

    def test_failed_exit(self):
        r = self.measure_fake(['start','end'],1)
        self.assertNotIn('recovery_interval_ms',r)

    def test_preflight_missing_variable(self):
        with patch.dict(os.environ, {'OPAQRA_OLLAMA_VERSION': ''}), patch('recovery_benchmark.subprocess.run') as run:
            with self.assertRaises(RuntimeError):
                preflight()
            run.assert_not_called()

    def test_preflight_bad_compose(self):
        with patch.dict(os.environ, {'OPAQRA_OLLAMA_VERSION': '0.6.3'}), patch('recovery_benchmark.subprocess.run', return_value=subprocess.CompletedProcess([], 1)) as run:
            with self.assertRaises(RuntimeError):
                preflight()
            self.assertEqual(run.call_count, 1)

    def test_preflight_success(self):
        with patch.dict(os.environ, {'OPAQRA_OLLAMA_VERSION': '0.6.3'}), patch('recovery_benchmark.subprocess.run', return_value=subprocess.CompletedProcess([], 0)) as run:
            preflight()
            self.assertEqual(run.call_count, 2)

    def test_diagnostic_allowlist(self):
        self.assertEqual(child_error_category('TEST HALTED: CalledProcessError - reconcile before retrying'), 'CalledProcessError')
        self.assertIsNone(child_error_category('arbitrary secret payload'))
        r = self.measure_fake(['start','TEST HALTED: CalledProcessError - reconcile before retrying','secret'],1)
        self.assertEqual(r['child_diagnostics'], ['CalledProcessError'])
        self.assertNotIn('recovery_interval_ms',r)

    def test_summary(self):
        r = summarize([{'schema':SCHEMA,'case':'receipt','outcome':'COMPLETED','total_test_ms':10,'recovery_interval_ms':5},{'schema':SCHEMA,'case':'receipt','outcome':'INCOMPLETE'}])
        self.assertEqual(r['receipt']['completed'],1)
        self.assertEqual(r['receipt']['incomplete'],1)
        self.assertEqual(r['receipt']['recovery_interval_ms']['median_ms'],5)
        self.assertEqual(r['handoff']['attempts_recorded'],0)


if __name__ == '__main__':
    unittest.main(verbosity=2)

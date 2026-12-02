import unittest
from confidentiality import baselines, profile, canonical

class Tests(unittest.TestCase):
    def test_nested(self):
        self.assertEqual(profile([{'rows':[{'salary':1},{'salary':2,'email':'synthetic'}]}])['sensitive_field_occurrences'],3)
    def test_no_sensitive(self):
        self.assertEqual(profile([{'stage':'HR','reference':'opaque'}])['sensitive_field_occurrences'],0)
    def test_bytes(self):
        x={'stage':'HR'}; self.assertEqual(profile([x])['canonical_response_bytes'],len(canonical(x)))
    def test_equivalent_counts(self):
        r=baselines(); self.assertTrue(all(x['pending_notifications']==2 for x in r.values()))
    def test_baseline_difference(self):
        r=baselines(); self.assertEqual(r['raw_record_baseline']['sensitive_field_occurrences'],18); self.assertEqual(r['least_privilege_baseline']['sensitive_field_occurrences'],0)

if __name__=='__main__': unittest.main(verbosity=2)

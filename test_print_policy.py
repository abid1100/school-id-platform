import unittest
import importlib.util
from pathlib import Path


class ReleasePolicyTest(unittest.TestCase):
    def test_release_requires_all_evidence_and_exact_proof(self):
        self.assertTrue(Path(__file__).with_name('print_policy.py').is_file(), 'Print policy not implemented')
        from print_policy import blockers
        valid = dict(contract_valid=True, enrolled=True, identity_checked=True,
                     print_consent=True, fee_satisfied=True, clear_of_holds=True,
                     no_live_release=True, current_proof='synthetic-v2', approved_proof='synthetic-v2')
        self.assertEqual(blockers(valid), ())
        for key in valid:
            with self.subTest(key=key):
                self.assertTrue(blockers({k:v for k,v in valid.items() if k != key}))
                self.assertTrue(blockers(dict(valid, **{key: False})))
        self.assertTrue(blockers(dict(valid, approved_proof='synthetic-v1')))
        self.assertTrue(blockers(dict(valid, print_consent='false')))
        self.assertTrue(blockers(dict(valid, current_proof='', approved_proof='')))
        self.assertTrue(blockers({}))

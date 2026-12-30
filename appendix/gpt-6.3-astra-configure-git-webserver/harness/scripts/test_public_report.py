"""Check real archived records, reconciliation and inconsistent-verifier rejection."""
import copy
import unittest

from build_public_report import APPENDIX, fisher, macros, read, totals, validate


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = read(APPENDIX / 'results.json')
        cls.rows = [r for r in cls.result['runs'] if r['complete'] and not r['dry_run']]

    def test_paper_recomputed_from_records(self):
        cohorts = self.result['paper_cohorts']
        bare = [r for r in self.rows if r['run'] in cohorts['bare']]
        final = [r for r in self.rows if r['run'] in cohorts['final']]
        self.assertEqual(macros(totals(bare), totals(final), self.result['comparison_series']),
                         read(APPENDIX / 'evidence/paper_macros.json'))
        self.assertEqual({r['run'] for r in self.rows if r['arm'] == 'bare'}, set(cohorts['bare']))
        self.assertTrue(all(r['role'] == 'declared race' for r in final))
        self.assertLess(max(r['start'] for r in self.rows if r not in final), min(r['start'] for r in final))

    def test_verifier_inconsistency_is_rejected(self):
        validate(self.rows)
        broken = copy.deepcopy(self.rows)
        broken[0]['reward'] = 1 - broken[0]['reward']
        with self.assertRaises(AssertionError):
            validate(broken)

    def test_cache_inconsistency_is_rejected(self):
        broken = copy.deepcopy(self.rows)
        broken[0]['cache_read'] = broken[0]['tokens_in'] + 1
        with self.assertRaises(AssertionError):
            validate(broken)

    def test_exact_fisher(self):
        self.assertAlmostEqual(fisher(4, 5, 0, 5), 1 / 21)
        self.assertEqual(fisher(0, 5, 0, 5), 1)


if __name__ == '__main__':
    unittest.main()

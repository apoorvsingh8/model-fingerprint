import runpy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from identify import run, planner


class PlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = run.reference()

    def collect(self, index, group=None):
        calls = []

        def measure(slot):
            calls.append(slot)
            if slot is None:
                return 100
            self.assertIs(type(slot), int)
            self.assertIn(slot, range(12))
            if group is None:
                return 100 + 10**6
            return 100 + group['values'][self.ref['sets'][index][slot]]

        counts = planner.collect(self.ref, index, measure)
        self.assertEqual(len(counts), 13)
        self.assertEqual(calls[0], None)
        self.assertEqual(len(calls), len(set(calls)))
        self.assertEqual(counts[0], 100)
        for slot, probe in enumerate(self.ref['sets'][index]):
            delta = 10**6 if group is None else group['values'][probe]
            expected = 100 + delta if slot in calls else None
            self.assertEqual(counts[slot + 1], expected)
        planner.validate(self.ref, index, counts)
        return counts, calls

    def test_unknown_aborts_after_four_misses(self):
        for index in (0, len(self.ref['sets']) - 1):
            with self.subTest(index=index):
                counts, calls = self.collect(index)
                self.assertEqual(len(calls), 5)
                self.assertEqual(counts.count(None), 8)

    def test_known_early_stop_and_optional_mask(self):
        stopped = False
        for index in (0, len(self.ref['sets']) - 1):
            for group in self.ref['groups']:
                with self.subTest(index=index, group=group.get('name')):
                    counts, calls = self.collect(index, group)
                    self.assertGreater(len(calls), 1)
                    if None not in counts:
                        continue
                    stopped = True
                    slot = counts.index(None) - 1
                    altered = list(counts)
                    altered[slot + 1] = (
                        100 + group['values'][self.ref['sets'][index][slot]]
                    )
                    with self.assertRaises(ValueError):
                        planner.validate(self.ref, index, altered)
        self.assertTrue(stopped)

    def test_invalid_trace(self):
        counts, calls = self.collect(0)
        missing = list(counts)
        missing[calls[1] + 1] = None
        extra = list(counts)
        extra[counts.index(None)] = 100 + 10**6
        for trace in (counts[:-1], list(counts) + [None], missing, extra,
                      [None] * 13, None, {}, '0' * 13):
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                planner.validate(self.ref, 0, trace)

    def test_invalid_count_types(self):
        counts, calls = self.collect(0)
        for position in (0, calls[1] + 1):
            for value in (True, False, -1, 10**9+1, 100.0, '100', [], {}):
                trace = list(counts)
                trace[position] = value
                with self.subTest(position=position, value=value):
                    with self.assertRaises(ValueError):
                        planner.validate(self.ref, 0, trace)


class FixtureTests(unittest.TestCase):
    def test_site_parity(self):
        fixture = runpy.run_path(str(ROOT / 'site/template_probe.py'))['fixture']
        for probe in ('user', 'system', 'multi', 'prefill', 'tools'):
            for variant in (0, 1):
                with self.subTest(probe=probe, variant=variant):
                    self.assertEqual(run.fixture(probe, variant),
                                     fixture(probe, variant))


if __name__ == '__main__':
    unittest.main()

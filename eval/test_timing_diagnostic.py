import unittest
from timing_diagnostic import diagnose


def sample(n, start=0):
    return dict(start_ns=start, first_ns=start + n * 1_000_000,
                end_ns=start + (n + 1) * 1_000_000, tokens=n + 1, warmup=False)


def rounds(*pairs):
    return [[[sample(n, (7 - i) * 10**9) for i in range(8)] for n in pair]
            for pair in pairs]


def stats(correct, abstained, stable, shift, gap):
    return dict(correct=correct, abstained=abstained, stable=stable,
                shift=shift, gap=gap)


class TimingDiagnosticTests(unittest.TestCase):
    def check_metrics(self, data, expected):
        result = diagnose(data)
        self.assertEqual(set(result), {'ttft_ms', 'latency_ms', 'tokens_per_second'})
        for key, scale in [('ttft_ms', 1), ('latency_ms', 1), ('tokens_per_second', 1000)]:
            want = expected.copy()
            for field in ('shift', 'gap'):
                if want[field] is not None:
                    want[field] *= scale
            self.assertEqual(result[key], want, key)

    def test_stable(self):
        self.check_metrics(rounds((2, 10), (3, 9), (4, 8)), stats(32, 0, 8, 1.5, 8))

    def test_swapped_once(self):
        self.check_metrics(rounds((2, 10), (10, 2), (2, 10)), stats(16, 0, 0, 4, 8))

    def test_tied_anchors(self):
        self.check_metrics(rounds((4, 4), (2, 6), (2, 6)), stats(0, 32, 0, 2, 0))

    def test_midpoint_and_independent_targets(self):
        self.check_metrics(rounds((2, 10), (6, 6), (3, 4)), stats(8, 16, 0, 4, 8))

    def test_missing_anchor_and_target(self):
        data = rounds((2, 10), (2, 10), (2, 10))
        for r, m, i in [(0, 0, 0), (2, 1, 1)]:
            data[r][m][i].update(first_ns=None, tokens=0)
        result = diagnose(data)
        self.assertEqual(result['ttft_ms'], stats(27, 5, 6, 0, 8))
        self.assertEqual(result['tokens_per_second'], stats(27, 5, 6, 0, 8000))
        self.assertEqual(result['latency_ms'], stats(32, 0, 8, 0, 8))

    def test_no_throughput(self):
        data = rounds(*[(2, 10)] * 3)
        for a, b in data:
            for x, y in zip(a, b):
                x['tokens'] = 1
                y['first_ns'] = y['end_ns']
        self.assertEqual(diagnose(data)['tokens_per_second'], stats(0, 32, 0, None, None))

    def test_invalid(self):
        for change in [dict(tokens=True), dict(tokens=-1), dict(first_ns=None),
                       dict(start_ns=0.0), dict(end_ns=0), dict(warmup=0),
                       dict(warmup=True), dict(first_ns=0)]:
            data = rounds(*[(2, 10)] * 3)
            data[2][1][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                diagnose(data)
        for depth in range(3):
            data = rounds(*[(2, 10)] * 3)
            (data, data[0], data[0][0])[depth].pop()
            with self.assertRaises(ValueError):
                diagnose(data)

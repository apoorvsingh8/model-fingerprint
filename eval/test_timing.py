import unittest

from timing import summarize_timing


MAX = 2**63 - 1


def sample(start_ns=0, first_ns=1, end_ns=2, tokens=2, warmup=False):
    return dict(start_ns=start_ns, first_ns=first_ns, end_ns=end_ns,
                tokens=tokens, warmup=warmup)


class TimingTests(unittest.TestCase):
    def check_summary(self, actual, n, p50=None, p95=None):
        self.assertEqual(set(actual), {"n", "p50", "p95"})
        self.assertIs(type(actual["n"]), int)
        self.assertEqual(actual["n"], n)
        for key, expected in (("p50", p50), ("p95", p95)):
            if expected is None:
                self.assertIsNone(actual[key])
            else:
                self.assertAlmostEqual(actual[key], expected)

    def test_interpolation(self):
        runs = [sample(s * 10**6, (s + f) * 10**6, (s + d) * 10**6, t)
                for s, f, d, t in [(0, 4, 10, 4), (10, 1, 3, 3),
                                   (13, 3, 7, 2), (20, 2, 4, 5)]]
        result = summarize_timing(runs)
        self.assertEqual(set(result), {"latency_ms", "ttft_ms", "tokens_per_second",
                                       "warmups", "empty"})
        self.check_summary(result["latency_ms"], 4, 5.5, 9.55)
        self.check_summary(result["ttft_ms"], 4, 2.5, 3.85)
        self.check_summary(result["tokens_per_second"], 4, 750, 1850)
        self.assertEqual((result["warmups"], result["empty"]), (0, 0))

    def test_warmups_and_empty(self):
        runs = [sample(warmup=True), sample(2, None, 5, 0, True),
                sample(5, None, 1000005, 0)]
        result = summarize_timing(runs)
        for key, count in (("warmups", 2), ("empty", 1)):
            self.assertIs(type(result[key]), int)
            self.assertEqual(result[key], count)
        self.check_summary(result["latency_ms"], 1, 1, 1)
        self.check_summary(result["ttft_ms"], 0)
        self.check_summary(result["tokens_per_second"], 0)
        result = summarize_timing(runs[:2])
        self.check_summary(result["latency_ms"], 0)
        self.assertEqual(result["empty"], 0)

    def test_single_token_and_zero_interval(self):
        result = summarize_timing([sample(0, 0, 2000000, 1),
                                   sample(2000000, 3000000, 3000000, 4096)])
        self.check_summary(result["latency_ms"], 2, 1.5, 1.95)
        self.check_summary(result["ttft_ms"], 2, 0.5, 0.95)
        self.check_summary(result["tokens_per_second"], 0)

    def test_inclusive_limits(self):
        result = summarize_timing([sample(MAX, MAX, MAX, 4096)] * 256)
        self.check_summary(result["latency_ms"], 256, 0, 0)
        self.check_summary(result["ttft_ms"], 256, 0, 0)
        result = summarize_timing([sample(MAX - 2, MAX - 1, MAX, 4096)])
        self.check_summary(result["tokens_per_second"], 1, 4095e9, 4095e9)

    def test_malformed(self):
        invalid = [None, [], {}, (sample(),), [None], [{}],
                   [sample(0, 0, 0)] * 257, [dict(sample(), extra=1)],
                   [sample(tokens=0)], [sample(first_ns=None)],
                   [sample(2, 1, 3)], [sample(0, 3, 2)], [sample(2, None, 1, 0)],
                   [sample(warmup=True), sample()], [sample(), sample(warmup=True)]]
        for key in sample():
            invalid.append([{k: v for k, v in sample().items() if k != key}])
            values = (0, 1, None, "False") if key == "warmup" else (
                True, False, 1.0, "1", None, -1, MAX + 1)
            invalid.extend([dict(sample(), **{key: value})] for value in values)
        invalid.extend([[sample(tokens=4097)], [sample(0, 0, 0, 1, 0)],
                        [sample(0, 0, 0, 1, 1)], [sample(MAX + 1, MAX + 1, MAX + 1)]])
        for runs in invalid:
            with self.subTest(runs=runs), self.assertRaises(ValueError):
                summarize_timing(runs)


if __name__ == "__main__":
    unittest.main()

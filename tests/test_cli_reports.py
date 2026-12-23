import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from identify import run, reports


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = run.reference()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        guard = patch.object(run, 'Endpoint', side_effect=AssertionError('offline'))
        self.endpoint = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(self.endpoint.assert_not_called)

    def row(self, group=0, index=0, base=20):
        values = self.ref['groups'][group]['values']
        return dict(version=1, reference=self.ref['version'], set=index,
                    counts=[base]+[base+values[i] for i in self.ref['sets'][index]])

    def invoke(self, cmd, *rows):
        args = [cmd]
        for i, row in enumerate(rows):
            path = self.root / str(i)
            path.write_text(row if isinstance(row, str) else json.dumps(row),
                            encoding='utf-8')
            args.append(str(path))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run.main(args)
        self.assertIs(type(code), int)
        return code, out.getvalue(), err.getvalue()

    def check(self, expected, *rows, cmd='compare'):
        code, out, err = self.invoke(cmd, *rows)
        self.assertEqual(code, expected)
        self.assertEqual(err, '')
        data = json.loads(out)
        self.assertIsInstance(data, dict)
        normalized = out.lower().replace('_', ' ').replace('-', ' ')
        self.assertNotIn('same model', normalized)
        if cmd != 'report':
            status = data['status'].lower().replace('_', ' ').replace('-', ' ')
            self.assertEqual(status, {0:'no change', 2:'review recommended',
                                      3:'insufficient evidence'}[expected])
        return data

    def test_compare(self):
        a = self.row()
        self.check(0, a, a)
        self.check(3, a, self.row(index=49))
        self.check(2, a, self.row(base=21))
        b = next(self.row(i) for i in range(1, len(self.ref['groups']))
                 if self.row(i)['counts'] != a['counts'])
        self.check(2, a, b)
        self.check(2, b, a)
        b = self.row()
        b['counts'][-1] += 1
        self.check(2, a, b)

    def test_threshold_and_report(self):
        a = self.row(index=49)
        a['counts'][-3:] = [10**9]*3
        self.check(0, a, a)
        data = self.check(0, a, cmd='report')
        self.assertIn(json.dumps(self.ref['groups'][0]['name']), json.dumps(data))
        b = dict(a, counts=a['counts'][:9]+[10**9]*4)
        self.check(3, b, b)
        self.check(2, a, b)
        self.check(3, dict(a, counts=[0]*13), dict(a, counts=[0]*13))

    def test_templates(self):
        t = dict(user=10, system=12, multi=15, repeat=10, prefill=None, tools=None)
        a = self.row()
        b = dict(a, templates=[t, t])
        self.check(3, a, b)
        self.check(0, b, b)
        c = dict(b, templates=[dict(t, repeat=11), t])
        self.check(3, c, c)
        self.check(2, c, dict(c, counts=self.row(base=21)['counts']))
        d = dict(t, tools=14)
        self.check(3, b, dict(b, templates=[d, d]))

    def test_drift(self):
        a = self.row(index=49)
        with patch.object(reports, 'collect', return_value=a) as collect:
            self.check(0, a, cmd='drift')
            collect.assert_called_once_with(49, adaptive=False, templates=False,
                                            tools=False, prefill=False)
            collect.return_value = self.row(index=49, base=30)
            self.check(2, a, cmd='drift')

    def test_invalid(self):
        a = self.row()
        t = dict(user=1, system=2, multi=3, repeat=1, tools=None, prefill=None)
        bad = [' ' * 65537 + json.dumps(a), '{', '[]', '{"set":0,'+json.dumps(a)[1:], dict(a, extra='DETAIL'),
               dict(a, reference='DETAIL'), dict(a, version=True),
               dict(a, version=1.0), dict(a, adaptive=False),
               dict(a, adaptive=True, counts=[20]+[None]*12),
               dict(a, templates=[t]), dict(a, templates=[t, dict(t, tools=1)]),
               dict(a, templates=[t, dict(t, extra=0)])]
        bad += [dict(a, set=x) for x in (-1, 50, False, '0', 0.0)]
        bad += [dict(a, counts=[x]+a['counts'][1:])
                for x in (-1, 10**9+1, True, None, 1.0, '1')]
        bad += [dict(a, counts=[1]*n) for n in (12, 14)]
        message = None
        for row in bad:
            with self.subTest(row=row):
                code, out, err = self.invoke('compare', a, row)
                self.assertEqual((code, out), (1, ''))
                self.assertTrue(err.strip())
                self.assertNotIn('DETAIL', err)
                self.assertNotIn(str(self.root), err)
                message = message or err
                self.assertEqual(err, message)


if __name__ == '__main__':
    unittest.main()

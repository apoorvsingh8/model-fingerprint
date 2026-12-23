import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';
import { parseEvidence, compareEvidence, summarize } from '../site/compare.mjs';
import { bundle, toCSV } from '../site/exports.mjs';

const ref = JSON.parse(fs.readFileSync('data/reference.json', 'utf8'));

const python = spawnSync('python3', ['-B', '-c', String.raw`
import json, sys
sys.path.insert(0, 'src')
from identify import run, planner, reports

ref = run.reference()
groups = ref['groups']
rows, cases = {}, []

def make(group, index=4, adaptive=False):
    def measure(slot):
        return 100 if slot is None else 100 + group['values'][ref['sets'][index][slot]]
    counts = planner.collect(ref, index, measure) if adaptive else [measure(None)] + [measure(i) for i in range(12)]
    row = dict(version=1, reference=ref['version'], set=index, counts=counts)
    if adaptive:
        row['adaptive'] = True
    return row

def rank(row):
    counts = row['counts']
    scores = []
    for i, group in enumerate(groups):
        errors = [abs(n - counts[0] - group['values'][slot])
                  for n, slot in zip(counts[1:], ref['sets'][row['set']]) if n is not None]
        scores.append((-errors.count(0), sum(errors), i))
    hits, _, i = min(scores)
    return groups[i]['name'] if hits <= -9 else None

def add(name, row):
    reports._validate(row, ref)
    rows[name] = dict(row=row, group=rank(row))

def compare(a, b):
    result, code = reports._compare(rows[a]['row'], rows[b]['row'], ref)
    cases.append(dict(a=a, b=b, result=result, code=code))

def templates(tools=False):
    return [dict(user=20+i, system=25+i, multi=32+i, repeat=20+i,
                 prefill=None, tools=40+i if tools else None) for i in range(2)]

for i, group in enumerate(groups):
    for mode in ('fixed', 'adaptive'):
        name = mode + str(i)
        add(name, make(group, adaptive=mode == 'adaptive'))
        compare(name, name)
        if i:
            compare(mode + '0', name)

base = make(groups[0])
for index in (0, 49):
    add('set' + str(index), make(groups[0], index))
for hits in (8, 9):
    add('hits' + str(hits), dict(base, counts=base['counts'][:hits+1] + [10**9] * (12-hits)))
add('unknown', dict(base, counts=[0] + [10**9] * 12))
add('unknownChanged', dict(base, counts=[0, 10**9-1] + [10**9] * 11))
add('baseline', dict(base, counts=[101] + base['counts'][1:]))
add('shifted', dict(base, counts=[n+1 for n in base['counts']]))
add('slot', dict(base, counts=base['counts'][:-1] + [base['counts'][-1]+1]))
for tools in (False, True):
    name = 'tools' if tools else 'templates'
    add(name, dict(base, templates=templates(tools)))
    changed = templates(tools)
    changed[1]['tools' if tools else 'system'] += 1
    add(name+'Changed', dict(base, templates=changed))
    compare(name, name)
    compare(name, name+'Changed')
unstable = templates()
unstable[0]['repeat'] += 1
add('unstable', dict(base, templates=unstable))
add('unstableChanged', dict(rows['slot']['row'], templates=unstable))
prefill = templates()
for variant in prefill:
    variant['prefill'] = 30
add('prefill', dict(base, templates=prefill))

for name in ('set0', 'set49', 'adaptive0', 'templates', 'baseline', 'shifted', 'slot', 'unknown'):
    compare('fixed0', name)
for name in ('unknown', 'hits8', 'hits9', 'unstable'):
    compare(name, name)
for a, b in [('unknown', 'unknownChanged'), ('templates', 'tools'),
             ('templates', 'prefill'), ('templates', 'unstable'),
             ('unstable', 'unstableChanged')]:
    compare(a, b)

print(json.dumps(dict(rows=rows, cases=cases), allow_nan=False))
`], { encoding: 'utf8', maxBuffer: 4 * 1024 * 1024 });

assert.ifError(python.error);
assert.equal(python.status, 0, python.stderr);
const { rows, cases } = JSON.parse(python.stdout);
const parse = row => parseEvidence(JSON.stringify(row), ref);

function comparison(result) {
  return {
    status: result.status,
    changed_slots: result.changed_slots ?? [],
    changed_templates: result.changed_templates ?? [],
  };
}

test('Python evidence round-trips and ranks identically in the browser', () => {
  assert.equal(ref.groups.length, 27);
  for (const [name, { row, group }] of Object.entries(rows)) {
    const parsed = parse(row);
    assert.deepEqual(parsed, row, name);
    assert.equal(summarize(parsed, ref).group ?? null, group, name);
  }
  assert.equal(rows.hits8.group, null);
  assert.equal(rows.hits9.group, ref.groups[0].name);
  assert.equal(rows.unknown.group, null);
});

test('comparisons and exported bundles agree with CLI results and exit codes', () => {
  const codes = new Map([
    ['no change', 0],
    ['review recommended', 2],
    ['insufficient evidence', 3],
  ]);
  for (const { a, b, result, code } of cases) {
    const label = `${a} → ${b}`;
    const baseline = parse(rows[a].row);
    const current = parse(rows[b].row);
    const expected = comparison(result);
    assert.equal(codes.get(expected.status), code, label);
    const actual = compareEvidence(baseline, current, ref);
    assert.deepEqual(comparison(actual), expected, label);
    const exported = JSON.parse(bundle(baseline, current, ref));
    assert.deepEqual(exported.baseline, rows[a].row, label);
    assert.deepEqual(exported.current, rows[b].row, label);
    assert.deepEqual(comparison(exported.comparison), expected, label);
    assert.doesNotMatch(JSON.stringify(exported.comparison), /same model/i, label);
  }
});

test('CSV export preserves evidence and produces nonempty tabular text', () => {
  for (const name of ['fixed0', 'adaptive0', 'unknown', 'tools']) {
    const row = parse(rows[name].row);
    const csv = toCSV(row, null, ref);
    assert.equal(typeof csv, 'string', name);
    assert.match(csv, /,/, name);
    assert.match(csv.trim(), /\r?\n/, name);
    assert.doesNotMatch(csv, /undefined|NaN/, name);
    assert.deepEqual(row, rows[name].row, name);
  }
});

test('rejects invalid envelopes, numeric types, ranges and count lengths', () => {
  const base = rows.fixed0.row;
  const reject = value => assert.throws(() => parse(value));
  for (const value of [null, [], true, 'result', {}, { baseline: base, current: base }]) reject(value);
  for (const key of Object.keys(base)) {
    const copy = { ...base };
    delete copy[key];
    reject(copy);
  }
  for (const [key, values] of Object.entries({
    version: [0, 2, '1', true, null],
    reference: ['', `${ref.version}-other`, 1, null],
    set: [-1, 50, 4.5, '4', true, null],
    counts: [null, {}, '100', base.counts.slice(1), [...base.counts, 0]],
    adaptive: [false, 1, 'true', null],
    extra: [0],
  })) {
    for (const value of values) reject({ ...base, [key]: value });
  }
  for (const index of [0, 1, 12]) {
    for (const value of [-1, 1e9 + 1, 0.5, '1', true, null]) {
      const counts = [...base.counts];
      counts[index] = value;
      reject({ ...base, counts });
    }
  }
  assert.throws(() => parseEvidence('{', ref));
});

test('adaptive evidence must reproduce the planner mask', () => {
  const { row } = Object.values(rows).find(({ row }) => row.adaptive && row.counts.includes(null));
  const missing = row.counts.indexOf(null);
  const measured = row.counts.findIndex((n, i) => i > 0 && n !== null);
  assert.ok(missing > 0 && measured > 0);
  for (const [index, value] of [[missing, 100], [measured, null], [0, null]]) {
    const counts = [...row.counts];
    counts[index] = value;
    assert.throws(() => parse({ ...row, counts }));
  }
  const fixed = { ...row };
  delete fixed.adaptive;
  assert.throws(() => parse(fixed));
});

test('templates require two exact variants and consistent optional measurements', () => {
  const base = rows.templates.row;
  const [first, second] = base.templates;
  const reject = templates => assert.throws(() => parse({ ...base, templates }));
  for (const value of [null, {}, [], [first], [first, second, first], [null, second]]) reject(value);
  for (const key of Object.keys(first)) {
    const copy = { ...first };
    delete copy[key];
    reject([copy, second]);
    for (const value of [-1, 1e9 + 1, true, '1', 0.5]) {
      reject([{ ...first, [key]: value }, second]);
    }
  }
  reject([{ ...first, extra: 1 }, second]);
  for (const key of ['user', 'system', 'multi', 'repeat']) {
    reject([first, { ...second, [key]: null }]);
  }
  for (const key of ['prefill', 'tools']) {
    reject([{ ...first, [key]: 0 }, second]);
    reject([first, { ...second, [key]: 1e9 }]);
    const row = { ...base, templates: [{ ...first, [key]: 0 }, { ...second, [key]: 1e9 }] };
    assert.deepEqual(parse(row), row);
  }
});

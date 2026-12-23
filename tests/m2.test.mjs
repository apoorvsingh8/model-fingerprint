import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { parseAdaptive, evidence } from '../site/report.mjs';

const ref = JSON.parse(fs.readFileSync(new URL('../data/reference.json', import.meta.url)));
const BASE = 10000;
const SLOTS = 12;
const THRESHOLD = 9;
const LIMIT = 1_000_000_000;

function label(slot) {
  return `p${String(slot + 1).padStart(2, '0')}`;
}

function entropyProduct(groups, probe) {
  const buckets = new Map();
  for (const group of groups) {
    const value = group.values[probe];
    buckets.set(value, (buckets.get(value) ?? 0) + 1);
  }
  let product = 1n;
  for (const size of buckets.values()) {
    product *= BigInt(size) ** BigInt(size);
  }
  return product;
}

function oracle(index, base, observations) {
  const probes = ref.sets[index];
  const remaining = SLOTS - observations.length;
  const rows = ref.groups.map((group, position) => {
    let exact = 0;
    let error = 0;
    for (const { slot, count } of observations) {
      const difference = Math.abs(count - base - group.values[probes[slot]]);
      if (difference === 0) exact++;
      error += difference;
    }
    return { name: group.name, position, exact, error, upper: exact + remaining };
  });

  rows.sort((a, b) =>
    b.exact - a.exact || a.error - b.error || a.position - b.position
  );

  const best = rows[0];
  const requests = observations.length + 1;
  if (best.upper < THRESHOLD) {
    return { status: 'unknown', group: null, requests, rows };
  }
  if (remaining === 0 ||
      (best.exact >= THRESHOLD && rows.slice(1).every(row => row.upper < best.exact))) {
    return { status: 'matched', group: best.name, requests, rows };
  }

  const eligible = rows
    .filter(row => row.upper >= Math.max(THRESHOLD, best.exact))
    .map(row => ref.groups[row.position]);
  const used = new Set(observations.map(observation => observation.slot));
  let slot;
  let minimum;
  for (let candidate = 0; candidate < SLOTS; candidate++) {
    if (used.has(candidate)) continue;
    const product = entropyProduct(eligible, probes[candidate]);
    if (minimum === undefined || product < minimum) {
      minimum = product;
      slot = candidate;
    }
  }
  assert.ok(Number.isInteger(slot));
  return { status: 'next', slot, requests, rows };
}

function report(index, base, observations) {
  return [
    'IDENTIFY',
    'v2',
    `set=${ref.version}-${index}`,
    `base=${base}`,
    ...observations.map(({ slot, count }) => `${label(slot)}=${count}`)
  ].join(' ');
}

function trace(index, respond, base = BASE) {
  assert.equal(ref.sets[index].length, SLOTS);
  const observations = [];
  for (;;) {
    const decision = oracle(index, base, observations);
    if (decision.status !== 'next') {
      return { index, base, observations, decision, text: report(index, base, observations) };
    }
    assert.ok(observations.length < SLOTS);
    const slot = decision.slot;
    const probe = ref.sets[index][slot];
    const count = respond(probe, observations.length, slot);
    assert.ok(Number.isInteger(count) && count >= 0 && count <= LIMIT);
    observations.push({ slot, count });
  }
}

function miss(probe, base = BASE) {
  const expected = new Set(ref.groups.map(group => group.values[probe]));
  let delta = 1;
  while (expected.has(delta)) delta++;
  return base + delta;
}

function groupTrace(index, group, mismatches = 0) {
  return trace(index, (probe, step) =>
    step < mismatches ? miss(probe) : BASE + group.values[probe]
  );
}

function scores(rows) {
  return rows.map(({ name, exact, error, upper }) => ({ name, exact, error, upper }));
}

function checkTrace(expected) {
  const { index, base, observations, decision, text } = expected;
  const parsed = parseAdaptive(text, ref);
  assert.equal(parsed.index, index);
  assert.equal(parsed.base, base);
  assert.deepEqual(parsed.observations, observations);
  assert.equal(parsed.decision.status, decision.status);
  assert.equal(parsed.decision.group ?? null, decision.group);
  assert.equal(parsed.decision.requests, decision.requests);
  assert.equal(decision.requests, observations.length + 1);
  assert.ok(decision.requests <= 13);
  assert.deepEqual(scores(parsed.decision.rows), scores(decision.rows));

  const result = evidence(ref, parsed);
  const partial = observations.length < SLOTS;
  assert.equal(result.status, decision.status);
  assert.equal(result.leader ?? null, decision.group);
  assert.equal(result.observed, observations.length);
  assert.equal(result.requests, decision.requests);
  assert.equal(result.partial, partial);
  assert.deepEqual(scores(result.rows), scores(decision.rows));
  assert.deepEqual(
    result.rows.map(row => row.models),
    decision.rows.map(row => ref.groups[row.position].models.map(model => model.repo))
  );

  const best = decision.rows[0];
  const tied = decision.rows.filter(row =>
    row.exact === best.exact && row.error === best.error
  );
  const ties = !partial && decision.status === 'matched' && tied.length > 1
    ? tied.map(row => row.name)
    : [];
  assert.deepEqual(result.ties, ties);

  const signals = [];
  const unknowns = [];
  if (decision.status === 'matched') {
    const leader = ref.groups[best.position];
    for (const { slot, count } of observations) {
      const delta = count - base;
      const target = leader.values[ref.sets[index][slot]];
      signals.push({
        name: label(slot),
        state: delta === target ? 'match' : 'conflict',
        detail: `Observed delta ${delta}. Expected delta for ${leader.name} is ${target}.`
      });
    }
  } else {
    signals.push({
      name: 'Group match threshold',
      state: 'conflict',
      detail: `The highest possible exact count is ${best.upper}. A match requires 9 of 12.`
    });
    unknowns.push('The observations do not identify a reference group.');
  }
  if (partial) unknowns.push(`${SLOTS - observations.length} probe deltas remain unobserved.`);
  if (ties.length) {
    unknowns.push('The scoring rules leave these groups tied. Probe details use the first tied group for comparison.');
  }
  unknowns.push('The individual model repository is undetermined.');
  signals.push(
    { name: 'Added tokens', state: 'unavailable', detail: 'Added-token configuration was not measured.' },
    { name: 'Template', state: 'unavailable', detail: 'The chat template was not measured.' },
    { name: 'Behavior', state: 'unavailable', detail: 'Model behavior was not measured.' }
  );
  assert.deepEqual(result.signals, signals);
  assert.deepEqual(result.unknowns, unknowns);

  const unused = ref.sets[index].findIndex((_, slot) =>
    !observations.some(observation => observation.slot === slot)
  );
  const extra = label(unused === -1 ? 0 : unused);
  assert.throws(() => parseAdaptive(`${text} ${extra}=${base}`, ref), /extra observation/i);
  assert.throws(
    () => parseAdaptive(report(index, base, observations.slice(0, -1)), ref),
    /missing requested probe/i
  );
  return result;
}

test('exact reference traces follow entropy order and stop at the first terminal decision', () => {
  const cases = [
    [0, ref.groups[0]],
    [4, ref.groups[Math.floor(ref.groups.length / 2)]],
    [ref.sets.length - 1, ref.groups.at(-1)]
  ];
  for (const [index, group] of cases) {
    const expected = groupTrace(index, group);
    assert.equal(expected.decision.status, 'matched');
    assert.equal(expected.decision.rows[0].exact, expected.observations.length);
    assert.equal(expected.decision.rows[0].error, 0);
    const result = checkTrace(expected);
    assert.ok(result.signals.slice(0, result.observed).every(signal => signal.state === 'match'));
  }
});

test('one mismatched probe contributes absolute error and a conflict in request order', () => {
  const expected = groupTrace(4, ref.groups.at(-1), 1);
  assert.equal(expected.decision.status, 'matched');
  assert.equal(expected.decision.rows[0].exact, expected.observations.length - 1);
  assert.ok(expected.decision.rows[0].error > 0);
  const result = checkTrace(expected);
  assert.equal(result.signals[0].state, 'conflict');
  assert.equal(result.signals.filter(signal => signal.state === 'conflict').length, 1);
});

test('three misses still allow a match at exactly nine after all twelve probes', () => {
  const expected = groupTrace(0, ref.groups[0], 3);
  assert.equal(expected.decision.status, 'matched');
  assert.equal(expected.decision.rows[0].exact, THRESHOLD);
  assert.equal(expected.decision.requests, 13);
  assert.equal(checkTrace(expected).partial, false);
});

test('four universal misses force unknown at the first unreachable upper bound', () => {
  const expected = trace(4, probe => miss(probe));
  assert.equal(expected.decision.status, 'unknown');
  assert.equal(expected.decision.requests, 5);
  assert.ok(expected.decision.rows.every(row => row.exact === 0 && row.upper === 8));
  const previous = oracle(4, BASE, expected.observations.slice(0, 3));
  assert.equal(previous.status, 'next');
  assert.equal(previous.rows[0].upper, THRESHOLD);
  assert.equal(checkTrace(expected).partial, true);
});

test('replay rejects missing, duplicate, swapped and unrequested probe fields', () => {
  const { index, base, observations } = groupTrace(4, ref.groups[0]);
  const replay = fields => parseAdaptive(report(index, base, fields), ref);
  assert.throws(() => replay([]), /missing requested probe/i);
  assert.throws(() => replay([observations[0], ...observations]), /duplicate/i);
  assert.throws(
    () => replay([observations[1], observations[0], ...observations.slice(2)]),
    /out of order/i
  );
  assert.throws(() => replay(observations.slice(1)), /out of order/i);
  const wrong = { ...observations[0], slot: (observations[0].slot + 1) % SLOTS };
  assert.throws(() => replay([wrong, ...observations.slice(1)]), /out of order/i);
});

test('count boundaries accept zero and one billion for both baseline and probes', () => {
  for (const base of [0, LIMIT]) {
    const expected = trace(0, () => LIMIT - base, base);
    assert.equal(expected.decision.status, 'unknown');
    checkTrace(expected);
  }
});

test('report grammar rejects invalid versions, indices, labels, counts and embedded line breaks', () => {
  const { text, observations } = groupTrace(0, ref.groups[0]);
  const set = `set=${ref.version}-0`;
  const first = `${label(observations[0].slot)}=${observations[0].count}`;
  const reject = line => assert.throws(() => parseAdaptive(line, ref));

  assert.throws(() => parseAdaptive(null, ref), TypeError);
  reject('');
  reject(text.replace('IDENTIFY', 'identify'));
  reject(text.replace('v2', 'v1'));
  reject(text.replace(set, `set=wrong-${ref.version}-0`));
  for (const index of ['00', '-1', '+0', '0.0', String(ref.sets.length)]) {
    reject(text.replace(set, `set=${ref.version}-${index}`));
  }
  for (const value of ['', '01', '-1', '+1', '1.5', '1e3', '1000000001', '99999999999']) {
    reject(text.replace(`base=${BASE}`, `base=${value}`));
    reject(text.replace(first, `${label(observations[0].slot)}=${value}`));
  }
  for (const name of ['p00', 'p13', 'p1', 'P01', 'p001']) {
    reject(text.replace(first, `${name}=${observations[0].count}`));
  }
  for (const separator of ['\n', '\r', '\r\n', '\u0085', '\u2028', '\u2029']) {
    reject(text.replace(' v2', `${separator}v2`));
  }
  assert.deepEqual(
    parseAdaptive(` \t${text.split(' ').join('\t  ')} \n`, ref),
    parseAdaptive(text, ref)
  );
});

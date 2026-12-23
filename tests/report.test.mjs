import test from 'node:test';
import assert from 'node:assert/strict';
import { parseAdaptive, evidence } from '../site/report.mjs';
import { plan } from '../site/adaptive.mjs';

const WIDTH = 12;
const LIMIT = 1_000_000_000;
const slots = Array.from({ length: WIDTH }, (_, i) => i);
const label = slot => `p${String(slot + 1).padStart(2, '0')}`;
const vector = value => slots.map(() => value);

function fixture(entries = [
  ['alpha', vector(0)],
  ['beta', vector(17)],
  ['gamma', vector(31)],
]) {
  return {
    version: 'synthetic-v2',
    sets: [slots],
    groups: entries.map(([name, deltas]) => ({
      name,
      models: [
        { repo: `synthetic/${name}-one` },
        { repo: `synthetic/${name}-two` },
      ],
      values: deltas.slice(),
    })),
  };
}

function header(ref, base = 100, index = 0) {
  return `IDENTIFY v2 set=${ref.version}-${index} base=${base}`;
}

function replay(ref, deltas, base = 100, index = 0) {
  const observations = [];
  const tokens = [];
  const order = [];

  for (let step = 0; step <= WIDTH; step++) {
    const decision = plan(ref, index, base, observations);
    if (decision.status === 'matched' || decision.status === 'unknown') {
      return {
        line: [header(ref, base, index), ...tokens].join(' '),
        tokens,
        order,
        observations,
        decision,
        index,
        base,
      };
    }

    const slot = decision.slot;
    assert.ok(Number.isInteger(slot) && slot >= 0 && slot < WIDTH,
      'The planner must request a valid zero-based slot');
    assert.ok(!observations.some(item => item.slot === slot),
      'The planner must request each slot at most once');

    const count = base + deltas[slot];
    assert.ok(Number.isInteger(count) && count >= 0 && count <= LIMIT);
    observations.push({slot, count});
    tokens.push(`${label(slot)}=${count}`);
    order.push(slot);
  }

  assert.fail('The planner did not terminate after all twelve observations');
}

function reject(ref, line) {
  assert.throws(() => parseAdaptive(line, ref), error => {
    assert.ok(error instanceof Error);
    assert.equal(typeof error.message, 'string');
    assert.ok(error.message.trim().length > 0, 'Expected a helpful error');
    assert.doesNotMatch(error.message, /PRIVATE_INPUT_MARKER/);
    return true;
  });
}

function checkReplay(ref, trace) {
  const parsed = parseAdaptive(trace.line, ref);
  assert.deepEqual(Object.keys(parsed).sort(),
    ['base', 'decision', 'index', 'observations']);
  assert.equal(parsed.index, trace.index);
  assert.equal(parsed.base, trace.base);
  assert.deepEqual(parsed.observations, trace.observations);
  assert.deepEqual(parsed.decision, trace.decision);
  return parsed;
}

function checkEvidence(ref, parsed) {
  const before = structuredClone({ ref, parsed });
  const result = evidence(ref, parsed);

  assert.deepEqual({ ref, parsed }, before);
  assert.deepEqual(evidence(ref, parsed), result);
  assert.deepEqual(JSON.parse(JSON.stringify(result)), result);
  assert.deepEqual(Object.keys(result).sort(), [
    'leader', 'observed', 'partial', 'requests', 'rows',
    'signals', 'status', 'ties', 'unknowns',
  ]);

  const { decision, observations } = parsed;
  const observed = observations.length;
  assert.equal(result.status, decision.status);
  assert.equal(result.leader, decision.group);
  assert.equal(result.observed, observed);
  assert.deepEqual(result.requests, decision.requests);
  assert.equal(result.partial, observed < WIDTH);
  assert.deepEqual(result.rows, decision.rows.map(row => {
    const group = ref.groups.find(candidate => candidate.name === row.name);
    assert.ok(group);
    return { ...row, models: group.models.map(model => model.repo) };
  }));

  assert.ok(Array.isArray(result.ties));
  assert.ok(Array.isArray(result.signals));
  assert.ok(Array.isArray(result.unknowns));
  assert.ok(result.unknowns.length > 0);
  for (const unknown of result.unknowns) {
    assert.equal(typeof unknown, 'string');
    assert.ok(unknown.trim().length > 0);
  }

  for (const signal of result.signals) {
    assert.deepEqual(Object.keys(signal).sort(), ['detail', 'name', 'state']);
    assert.ok(['match', 'conflict', 'unavailable'].includes(signal.state));
    for (const key of ['name', 'detail']) {
      assert.equal(typeof signal[key], 'string');
      assert.ok(signal[key].trim().length > 0);
    }
  }

  for (const pattern of [/added[\s_-]*tokens?/i, /template/i, /behavio[u]?r/i]) {
    const relevant = result.signals.filter(signal =>
      pattern.test(`${signal.name} ${signal.detail}`));
    assert.ok(relevant.length > 0, `Missing signal for ${pattern}`);
    assert.ok(relevant.every(signal => signal.state === 'unavailable'));
  }

  const claims = JSON.stringify([result.signals, result.unknowns]);
  assert.doesNotMatch(claims, /\d+(?:\.\d+)?\s*%|\bconfidence\s*[:=]\s*\d/i);
  assert.doesNotMatch(claims, /synthetic\/[\w-]+/);
  return result;
}

test('replays successive planner requests and trims surrounding whitespace', () => {
  const ref = fixture();
  const trace = replay(ref, vector(0));
  assert.ok(trace.tokens.length > 0);
  const parsed = checkReplay(ref, trace);
  assert.deepEqual(parseAdaptive(` \t${trace.line} \t`, ref), parsed);
  assert.deepEqual(parseAdaptive(`\n${trace.line}\r\n`, ref), parsed);
});

test('rejects malformed headers, embedded lines and unrecognized fields', () => {
  const ref = fixture();
  const { line } = replay(ref, vector(0));
  for (const bad of [
    '',
    '   ',
    'IDENTIFY',
    line.replace('IDENTIFY', 'identify'),
    line.replace('IDENTIFY', 'IDENTIFY PRIVATE_INPUT_MARKER'),
    line.replace('v2', 'v1'),
    line.replace('v2', 'v02'),
    line.replace('v2 ', 'v2\n'),
    line.replace(' base=', '\r\nbase='),
    line.replace(' base=', '\rbase='),
    line.replace('set=', 'SET='),
    line.replace('base=', 'BASE='),
    line.replace(/ set=\S+/, ''),
    line.replace(/ base=\S+/, ''),
    line.replace(/(set=\S+) (base=\S+)/, '$2 $1'),
    line.replace(/(set=\S+)/, '$1 $1'),
    line.replace(/(base=\S+)/, '$1 $1'),
    `${line} PRIVATE_INPUT_MARKER`,
    `${line}\n${line}`,
    `prefix ${line}`,
  ]) reject(ref, bad);
});

test('set identifier requires the exact version and a valid canonical index', () => {
  const ref = fixture();
  const { line } = replay(ref, vector(0));
  for (const set of [
    '', '0', ref.version, `${ref.version}-`, `${ref.version}-00`,
    `${ref.version}-01`, `${ref.version}-1`, `${ref.version}--1`,
    `${ref.version}-+0`, `${ref.version}-0.0`, `${ref.version}-0x0`,
    `${ref.version}-0-tail`, `${ref.version}-1000000001`,
    `${ref.version.toUpperCase()}-0`, 'PRIVATE_INPUT_MARKER-0',
  ]) reject(ref, line.replace(/set=\S+/, `set=${set}`));
});

test('accepts both inclusive integer boundaries for base and observations', () => {
  const ref = fixture();
  for (const base of [0, LIMIT]) {
    const trace = replay(ref, vector(0), base);
    assert.ok(trace.tokens.length > 0);
    checkReplay(ref, trace);
  }
  for (const [base, count] of [[0, LIMIT], [LIMIT, 0]]) {
    checkReplay(ref, replay(ref, vector(count - base), base));
  }
});

test('rejects noncanonical, nondecimal and out-of-range counts in every position', () => {
  const ref = fixture();
  const trace = replay(ref, vector(0));
  assert.ok(trace.tokens.length > 0);
  for (const value of [
    '', '-1', '-0', '+1', '00', '01', '000100', '1.0', '.5', '1e2',
    '0x64', '1_000', 'Infinity', 'NaN', '１００', '1000000001',
    '9007199254740993', '9'.repeat(100), '100PRIVATE_INPUT_MARKER',
  ]) {
    reject(ref, trace.line.replace(/base=\d+/, `base=${value}`));
    for (const token of trace.tokens) {
      reject(ref, trace.line.replace(token, `${token.split('=')[0]}=${value}`));
    }
  }
});

test('rejects missing, repeated, malformed and out-of-order probe slots', () => {
  const ref = fixture([
    ['alpha', vector(0)],
    ['beta', vector(0)],
  ]);
  const trace = replay(ref, vector(0));
  assert.equal(trace.tokens.length, WIDTH);
  const makeLine = tokens => [header(ref), ...tokens].join(' ');

  for (let i = 0; i < WIDTH; i++) {
    reject(ref, makeLine(trace.tokens.slice(0, i)));
    reject(ref, makeLine(trace.tokens.filter((_, j) => j !== i)));
    const duplicate = trace.tokens.slice();
    duplicate.splice(i, 0, trace.tokens[i]);
    reject(ref, makeLine(duplicate));

    if (i + 1 < WIDTH) {
      const swapped = trace.tokens.slice();
      [swapped[i], swapped[i + 1]] = [swapped[i + 1], swapped[i]];
      reject(ref, makeLine(swapped));
    }
  }

  for (const key of ['p00', 'p13', 'p99', 'p1', 'p001', 'P01', 'q01', 'p-1']) {
    reject(ref, makeLine([`${key}=100`, ...trace.tokens.slice(1)]));
  }
  reject(ref, `${trace.line} ${trace.tokens[0]}`);
  reject(ref, `${trace.line} p13=100`);
  checkReplay(ref, trace);
});

test('early terminal match rejects even a previously unrequested valid slot', () => {
  const ref = fixture();
  const trace = replay(ref, vector(0));
  assert.equal(trace.decision.status, 'matched');
  assert.ok(trace.order.length < WIDTH);
  const unused = slots.find(slot => !trace.order.includes(slot));
  reject(ref, `${trace.line} ${label(unused)}=100`);
  reject(ref, `${trace.line} ${trace.tokens[0]}`);

  const result = checkEvidence(ref, checkReplay(ref, trace));
  assert.equal(result.leader, 'alpha');
  assert.equal(result.partial, true);
  assert.deepEqual(result.ties, []);
  assert.ok(result.signals.some(signal => signal.state === 'match'));
  assert.ok(!result.signals.some(signal => signal.state === 'conflict'));
});

test('full equal scores report all tied groups, including the leader', () => {
  const ref = fixture([
    ['alpha', vector(0)],
    ['beta', vector(0)],
    ['gamma', vector(0)],
    ['other', vector(20)],
  ]);
  const trace = replay(ref, vector(0));
  assert.equal(trace.order.length, WIDTH);
  const result = checkEvidence(ref, checkReplay(ref, trace));
  assert.equal(result.status, 'matched');
  assert.equal(result.partial, false);
  assert.ok(result.ties.includes(result.leader));
  assert.deepEqual([...result.ties].sort(), ['alpha', 'beta', 'gamma']);
});

test('equal exact counts with unequal errors do not constitute a tie', () => {
  const ref = fixture([
    ['alpha', vector(0)],
    ['beta', vector(0)],
    ['gamma', vector(0)],
  ]);
  const parsed = checkReplay(ref, replay(ref, vector(0)));
  const [first, second, third] = parsed.decision.rows;
  second.error = first.error + 1;
  third.error = first.error + 2;
  assert.equal(first.exact, second.exact);
  const result = checkEvidence(ref, parsed);
  assert.deepEqual(result.ties, []);
});

test('matched evidence reports both agreements and observed mismatches', () => {
  const ref = fixture([
    ['alpha', vector(0)],
    ['beta', vector(0)],
    ['other', vector(30)],
  ]);
  const deltas = vector(0);
  deltas[0] = 1;
  const trace = replay(ref, deltas);
  assert.equal(trace.decision.status, 'matched');
  assert.ok(trace.order.includes(0));
  const result = checkEvidence(ref, checkReplay(ref, trace));
  assert.ok(result.signals.some(signal => signal.state === 'match'));
  assert.ok(result.signals.some(signal => signal.state === 'conflict'));
});

test('unknown results disclose the threshold and never promote a ranked candidate', () => {
  const ref = fixture([
    ['alpha', vector(0)],
    ['beta', vector(0)],
  ]);
  const trace = replay(ref, vector(500));
  assert.equal(trace.decision.status, 'unknown');
  const result = checkEvidence(ref, checkReplay(ref, trace));
  assert.equal(result.leader, null);
  assert.deepEqual(result.ties, []);
  assert.ok(result.rows.length > 0);
  assert.ok(result.signals.some(signal =>
    signal.state !== 'match' &&
    /threshold|minimum|required|insufficient|too few/i.test(
      `${signal.name} ${signal.detail}`)));
  assert.ok(!result.signals.some(signal => signal.state === 'match'));
});

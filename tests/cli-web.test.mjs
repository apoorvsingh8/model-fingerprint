import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { parseEvidence, compareEvidence, summarize } from '../site/compare.mjs';
import { bundle, toCSV } from '../site/exports.mjs';

const ref = JSON.parse(
  readFileSync(new URL('../data/reference.json', import.meta.url), 'utf8'),
);

const LIMIT = 65536;
const MAX = 10 ** 9;
const SAME = 'no change';
const REVIEW = 'review recommended';
const INSUFFICIENT = 'insufficient evidence';
const fields = ['user', 'system', 'multi', 'repeat', 'prefill', 'tools'];

function row(set = 0, group = ref.groups[0], baseline = 1000) {
  return {
    version: 1,
    reference: ref.version,
    set,
    counts: [baseline, ...ref.sets[set].map(i => baseline + group.values[i])],
  };
}

function templates() {
  return [
    { user: 20, system: 23, multi: 31, repeat: 20, prefill: null, tools: 50 },
    { user: 25, system: 28, multi: 36, repeat: 25, prefill: null, tools: 55 },
  ];
}

function measured() {
  return { ...row(), templates: templates() };
}

function parse(value) {
  return parseEvidence(JSON.stringify(value), ref);
}

function reject(value) {
  assert.throws(() => parse(value));
}

function rejectText(text) {
  assert.throws(() => parseEvidence(text, ref));
}

function expectedSummary(value, reference = ref) {
  const observations = [];
  for (let slot = 1; slot <= 12; slot++) {
    const count = value.counts[slot];
    if (count !== null) {
      observations.push([
        reference.sets[value.set][slot - 1],
        count - value.counts[0],
      ]);
    }
  }

  let best;
  for (const group of reference.groups) {
    let exact = 0;
    let error = 0;
    for (const [index, observed] of observations) {
      const difference = Math.abs(observed - group.values[index]);
      if (difference === 0) exact++;
      error += difference;
    }
    if (!best || exact > best.exact ||
        (exact === best.exact && error < best.error)) {
      best = { group: group.name, exact, error };
    }
  }

  return {
    group: best.exact >= 9 ? best.group : null,
    exact: best.exact,
    error: best.error,
    observed: observations.length,
    stable: !value.templates || value.templates.every(t => t.user === t.repeat),
  };
}

function miss(value, slot) {
  const index = ref.sets[value.set][slot - 1];
  const predictions = new Set(
    ref.groups.map(group => value.counts[0] + group.values[index]),
  );
  let count = MAX;
  while (predictions.has(count) || count === value.counts[slot]) count--;
  value.counts[slot] = count;
}

function withHits(hits) {
  const value = row();
  for (let slot = hits + 1; slot <= 12; slot++) miss(value, slot);
  return value;
}

function comparison(a, b, status) {
  const before = JSON.stringify([a, b]);
  const result = compareEvidence(a, b, ref);
  assert.deepEqual(Object.keys(result).sort(), [
    'changed_slots', 'changed_templates', 'status',
  ]);
  assert.equal(result.status, status);
  assert.ok(Array.isArray(result.changed_slots));
  assert.ok(Array.isArray(result.changed_templates));
  assert.doesNotMatch(result.status, /same model/i);
  assert.equal(JSON.stringify([a, b]), before);
  return result;
}

function unchanged(a, status = SAME) {
  assert.deepEqual(comparison(a, structuredClone(a), status), {
    status,
    changed_slots: [],
    changed_templates: [],
  });
}

function readCSV(text) {
  assert.equal(typeof text, 'string');
  assert.match(text, /\r\n/);
  assert.doesNotMatch(text.replaceAll('\r\n', ''), /[\r\n]/);

  const records = [];
  let record = [];
  let field = '';
  let quoted = false;
  let closed = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') {
        field += c;
      } else if (text[i + 1] === '"') {
        field += '"';
        i++;
      } else {
        quoted = false;
        closed = true;
      }
    } else if (c === ',' || c === '\r') {
      record.push(field);
      field = '';
      closed = false;
      if (c === '\r') {
        assert.equal(text[++i], '\n');
        records.push(record);
        record = [];
      }
    } else if (c === '"') {
      assert.equal(field, '');
      assert.equal(closed, false);
      quoted = true;
    } else {
      assert.equal(closed, false);
      field += c;
    }
  }
  assert.equal(quoted, false);
  if (record.length || field || closed) records.push([...record, field]);
  assert.ok(records.length >= 2);
  assert.ok(records[0].length >= 2);
  for (const record of records) assert.equal(record.length, records[0].length);
  return records;
}

test('reference provides fifty sets of twelve valid group indices', () => {
  assert.equal(typeof ref.version, 'string');
  assert.equal(ref.sets.length, 50);
  assert.ok(ref.groups.length > 0);
  for (const indices of ref.sets) {
    assert.equal(indices.length, 12);
    for (const index of indices) {
      assert.ok(Number.isInteger(index) && index >= 0);
      for (const group of ref.groups) {
        assert.equal(typeof group.name, 'string');
        assert.ok(Number.isInteger(group.values[index]));
      }
    }
  }
});

test('accepts both set boundaries and inclusive raw count boundaries', () => {
  for (const set of [0, 49]) {
    for (const count of [0, MAX]) {
      const value = { ...row(set), counts: Array(13).fill(count) };
      assert.deepEqual(parse(value), value);
    }
  }
  const value = measured();
  for (const variant of value.templates) {
    for (const field of fields) variant[field] = field === 'tools' ? MAX : 0;
  }
  assert.deepEqual(parse(value), value);
});

test('accepts JSON whitespace and enforces the inclusive UTF-8 byte limit', () => {
  const value = row();
  const source = JSON.stringify(value);
  const padded = source.padEnd(LIMIT - Buffer.byteLength(source) + source.length);
  assert.equal(Buffer.byteLength(padded), LIMIT);
  assert.deepEqual(parseEvidence(padded, ref), value);
  rejectText(padded + ' ');
  assert.deepEqual(parseEvidence(`\t\r\n ${source} \n`, ref), value);

  const unicodeRef = { ...ref, version: 'référence-雪' };
  const unicodeRow = { ...value, reference: unicodeRef.version };
  const unicodeText = JSON.stringify(unicodeRow);
  const boundary = unicodeText + ' '.repeat(LIMIT - Buffer.byteLength(unicodeText));
  assert.equal(Buffer.byteLength(boundary), LIMIT);
  assert.deepEqual(parseEvidence(boundary, unicodeRef), unicodeRow);
  assert.ok((boundary + ' ').length <= LIMIT);
  assert.throws(() => parseEvidence(boundary + ' ', unicodeRef));
});

test('rejects malformed JSON, nonobjects, trailing input and invalid numbers', () => {
  const source = JSON.stringify(row());
  for (const text of [
    '', ' ', 'null', 'false', '1', '"text"', '[]', '{}',
    source.slice(0, -1), source + source, source + '\0',
    source + ' trailing', '/*comment*/' + source,
    source.replace(/}$/, ',}'),
    source.replace('"version"', "'version'"),
    source.replace('"version":1', '"version":01'),
    source.replace('"version":1', '"version":+1'),
    source.replace('"version":1', '"version":NaN'),
    source.replace('"version":1', '"version":Infinity'),
    source.replace('"version":1', '"version":1e999'),
    source.replace('"counts":[1000', '"counts":[1e999'),
    source.replace('"counts":[1000', '"counts":[-1e999'),
    source.replace('"counts":[1000', '"counts":[1000000001'),
    source.replace('"counts":[1000', '"counts":[9007199254740993'),
    source.replace('"counts":[1000', '"counts":[1.5'),
    source.replace('"counts":[1000', '"counts":[,1000'),
  ]) rejectText(text);
});

test('rejects duplicate keys after JSON escape decoding at every object depth', () => {
  const source = JSON.stringify(measured());
  for (const key of ['version', 'reference', 'set', 'counts', 'templates']) {
    const encoded = JSON.stringify(measured()[key]);
    rejectText(`{"${key}":${encoded},${source.slice(1)}`);
  }
  rejectText(`{"\\u0076ersion":1,${source.slice(1)}`);
  rejectText(`{"set":49,${source.slice(1)}`);
  rejectText(source.replace('"user":20', '"user":20,"user":20'));
  rejectText(source.replace('"user":25', '"u\\u0073er":0,"user":25'));
  rejectText(source.replace('"tools":55', '"tools":55,"tools":null'));
  rejectText(`{"adaptive":true,"adaptive":true,${source.slice(1)}`);
  assert.deepEqual(parseEvidence(source, ref), measured());
});

test('rejects missing, unknown and prototype-related properties', () => {
  for (const key of ['version', 'reference', 'set', 'counts']) {
    const value = row();
    delete value[key];
    reject(value);
  }
  for (const key of ['extra', 'Version', 'model', '__proto__', 'constructor', 'prototype']) {
    reject({ ...row(), [key]: 1 });
    for (const index of [0, 1]) {
      const value = measured();
      value.templates[index] = { ...value.templates[index], [key]: null };
      reject(value);
    }
  }
});

test('rejects stale references and incorrectly typed version or set', () => {
  for (const version of [0, 2, -1, 1.1, '1', true, null, [], {}]) {
    reject({ ...row(), version });
  }
  for (const reference of [ref.version + '-stale', null, 1, true, [], {}]) {
    reject({ ...row(), reference });
  }
  for (const set of [-1, 50, 0.5, '0', false, null, [], {}, MAX]) {
    reject({ ...row(), set });
  }
});

test('counts must contain exactly thirteen bounded integers including baseline', () => {
  for (const counts of [null, {}, '123', [], Array(12).fill(0), Array(14).fill(0)]) {
    reject({ ...row(), counts });
  }
  for (const slot of [0, 1, 6, 12]) {
    for (const bad of [null, false, true, '1', {}, [], -1, 0.25, MAX + 1]) {
      const value = row();
      value.counts[slot] = bad;
      reject(value);
    }
  }
});

test('templates require two complete variants and paired optional availability', () => {
  const variants = templates();
  for (const bad of [null, false, {}, [], [variants[0]], [...variants, variants[0]],
    [null, variants[1]], [variants[0], []]]) {
    reject({ ...row(), templates: bad });
  }
  for (const index of [0, 1]) {
    for (const field of fields) {
      const missing = measured();
      delete missing.templates[index][field];
      reject(missing);
      for (const bad of [false, '20', -1, 1.25, MAX + 1, {}, []]) {
        const value = measured();
        value.templates[index][field] = bad;
        reject(value);
      }
      const value = measured();
      value.templates[index][field] = field === 'prefill' ? 0 : null;
      reject(value);
    }
  }
  for (const prefill of [null, 0]) {
    for (const tools of [null, MAX]) {
      const value = measured();
      for (const variant of value.templates) Object.assign(variant, { prefill, tools });
      assert.deepEqual(parse(value), value);
    }
  }
});

test('adaptive is true only and cannot excuse a missing baseline or empty trace', () => {
  for (const adaptive of [false, null, 0, 1, 'true', [], {}]) {
    reject({ ...row(), adaptive });
  }
  const empty = { ...row(), adaptive: true, counts: [1000, ...Array(12).fill(null)] };
  reject(empty);
  for (const bad of [null, -1, false, MAX + 1]) {
    const value = { ...row(), adaptive: true };
    value.counts[0] = bad;
    reject(value);
  }
  const partial = row();
  partial.counts[12] = null;
  reject(partial);
});

test('summary independently ranks all sets using baseline-relative values', () => {
  for (let set = 0; set < 50; set++) {
    const group = ref.groups[set % ref.groups.length];
    const value = row(set, group, 12345);
    assert.deepEqual(summarize(value, ref), expectedSummary(value));
    assert.equal(summarize(value, ref).exact, 12);
    miss(value, 1);
    miss(value, 12);
    assert.deepEqual(summarize(value, ref), expectedSummary(value));
  }
});

test('summary applies nine-hit threshold and accumulates errors beyond 32 bits', () => {
  for (const hits of [0, 8, 9, 12]) {
    const value = withHits(hits);
    const summary = summarize(value, ref);
    assert.deepEqual(summary, expectedSummary(value));
    assert.equal(summary.exact, hits);
    assert.equal(summary.observed, 12);
    assert.equal(summary.group === null, hits < 9);
    if (hits === 0) assert.ok(summary.error > 2 ** 32);
  }
});

test('ranking prioritizes exact matches, then error, then reference order', () => {
  const indices = Array.from({ length: 12 }, (_, i) => i);
  const synthetic = {
    ...ref,
    sets: [indices],
    groups: [
      { name: 'lower-error', values: [...Array(8).fill(0), 1, 1, 1, 1] },
      { name: 'nine-large', values: [...Array(9).fill(0), 50, 50, 50] },
      { name: 'first-tie', values: [...Array(9).fill(0), 2, 3, 4] },
      { name: 'second-tie', values: [...Array(9).fill(0), 4, 3, 2] },
    ],
  };
  const value = { ...row(), counts: Array(13).fill(400) };
  assert.deepEqual(summarize(value, synthetic), {
    group: 'first-tie', exact: 9, error: 9, observed: 12, stable: true,
  });
  synthetic.groups.reverse();
  assert.equal(summarize(value, synthetic).group, 'second-tie');
});

test('summary excludes null observations and checks repeat controls in both variants', () => {
  const value = { ...measured(), adaptive: true };
  for (const slot of [2, 7, 11]) value.counts[slot] = null;
  assert.deepEqual(summarize(value, ref), expectedSummary(value));
  assert.equal(summarize(value, ref).observed, 9);
  for (const index of [0, 1]) {
    const unstable = structuredClone(value);
    unstable.templates[index].repeat++;
    assert.deepEqual(summarize(unstable, ref), expectedSummary(unstable));
    assert.equal(summarize(unstable, ref).stable, false);
  }
});

test('equal stable evidence requires at least nine hits', () => {
  unchanged(row());
  unchanged(measured());
  unchanged(withHits(9));
  unchanged(withHits(8), INSUFFICIENT);
  unchanged(withHits(0), INSUFFICIENT);
  for (const index of [0, 1]) {
    const unstable = measured();
    unstable.templates[index].repeat++;
    unchanged(unstable, INSUFFICIENT);
  }
});

test('raw baseline and individual slot changes are reported in both directions', () => {
  const a = row();
  for (const slot of [0, 1, 6, 12]) {
    const b = structuredClone(a);
    b.counts[slot]++;
    const forward = comparison(a, b, REVIEW);
    const backward = comparison(b, a, REVIEW);
    assert.equal(forward.changed_slots.length, 1);
    assert.deepEqual(forward.changed_slots, backward.changed_slots);
    assert.deepEqual(forward.changed_templates, []);
  }
  const shifted = { ...a, counts: a.counts.map(n => n + 7) };
  assert.deepEqual(summarize(a, ref), summarize(shifted, ref));
  const result = comparison(a, shifted, REVIEW);
  assert.equal(result.changed_slots.length, 13);
  assert.equal(new Set(result.changed_slots).size, 13);
});

test('confirmed raw changes override weak rankings and unstable controls', () => {
  const weak = withHits(8);
  const changed = structuredClone(weak);
  changed.counts[12]--;
  comparison(weak, changed, REVIEW);
  comparison(changed, weak, REVIEW);

  const unstable = measured();
  unstable.templates[1].repeat++;
  const other = structuredClone(unstable);
  other.counts[3]++;
  comparison(unstable, other, REVIEW);
  comparison(other, unstable, REVIEW);
});

test('template measurement changes are visible independently of tokenizer counts', () => {
  const a = measured();
  for (const index of [0, 1]) {
    for (const field of ['system', 'multi', 'tools']) {
      const b = structuredClone(a);
      b.templates[index][field]++;
      const forward = comparison(a, b, REVIEW);
      const backward = comparison(b, a, REVIEW);
      assert.deepEqual(forward.changed_slots, []);
      assert.ok(forward.changed_templates.length > 0);
      assert.deepEqual(forward.changed_templates, backward.changed_templates);
    }
    const b = structuredClone(a);
    b.templates[index].user++;
    b.templates[index].repeat++;
    assert.ok(comparison(a, b, REVIEW).changed_templates.length > 0);
  }
});

test('incompatible sets and collection options take precedence over raw differences', () => {
  const a = measured();
  const differentSet = { ...row(49), templates: templates() };
  const withoutTemplates = row();
  const differentTools = measured();
  const differentPrefill = measured();
  for (const variant of differentTools.templates) variant.tools = null;
  for (const variant of differentPrefill.templates) variant.prefill = 0;
  for (const b of [differentSet, withoutTemplates, differentTools, differentPrefill]) {
    b.counts[1]++;
    comparison(a, b, INSUFFICIENT);
    comparison(b, a, INSUFFICIENT);
  }
});

test('adaptive mask changes prompt review while incompatible collection modes do not', () => {
  const a = { ...row(), adaptive: true };
  a.counts[12] = null;
  const b = structuredClone(a);
  b.counts[11] = null;
  const forward = comparison(a, b, REVIEW);
  const backward = comparison(b, a, REVIEW);
  assert.equal(forward.changed_slots.length, 1);
  assert.deepEqual(forward.changed_slots, backward.changed_slots);
  comparison(a, row(), INSUFFICIENT);
  comparison(row(), a, INSUFFICIENT);
});

test('adaptive validation accepts a completed planner trace and rejects altered masks', () => {
  const full = { ...row(), adaptive: true };
  let accepted;
  for (let mask = 1; mask < 4096; mask++) {
    const candidate = {
      ...full,
      counts: full.counts.map((count, slot) =>
        slot === 0 || (mask & (1 << (slot - 1))) ? count : null),
    };
    let parsed;
    try {
      parsed = parse(candidate);
    } catch {
      continue;
    }
    assert.deepEqual(parsed, candidate);
    assert.equal(accepted, undefined, 'fixed observations must yield one terminal mask');
    accepted = candidate;
  }
  assert.ok(accepted, 'an exact reference profile must have a valid adaptive trace');
  assert.deepEqual(summarize(accepted, ref), expectedSummary(accepted));
  const exported = JSON.parse(bundle(accepted, accepted, ref));
  assert.deepEqual(parse(exported.baseline), accepted);
  assert.deepEqual(parse(exported.current), accepted);
});

test('JSON bundles preserve complete importable rows, direction and comparison', () => {
  const a = measured();
  const b = measured();
  b.counts[12]++;
  b.templates[0].system++;
  for (const [baseline, current] of [[a, a], [a, b], [b, a], [a, row(49)]]) {
    const before = JSON.stringify([baseline, current]);
    const serialized = bundle(baseline, current, ref);
    assert.equal(typeof serialized, 'string');
    const result = JSON.parse(serialized);
    assert.equal(result.version, 1);
    assert.deepEqual(result.baseline, baseline);
    assert.deepEqual(result.current, current);
    assert.deepEqual(parse(result.baseline), baseline);
    assert.deepEqual(parse(result.current), current);
    assert.deepEqual(result.comparison, compareEvidence(baseline, current, ref));
    assert.equal(JSON.stringify([baseline, current]), before);
    assert.doesNotMatch(serialized, /same model/i);
    rejectText(serialized);
  }
});

test('CSV uses consistent CRLF records and preserves both raw measurements on swap', () => {
  const a = measured();
  const b = measured();
  a.counts[12] = 987654321;
  b.counts[12] = 876543210;
  a.templates[0].system = 765432109;
  b.templates[0].system = 654321098;
  const before = JSON.stringify([a, b]);
  const forward = toCSV(a, b, ref);
  const backward = toCSV(b, a, ref);
  assert.notEqual(forward, backward);
  for (const text of [forward, backward]) {
    const records = readCSV(text);
    const cells = records.flat();
    for (const count of [987654321, 876543210, 765432109, 654321098]) {
      assert.ok(cells.includes(String(count)), `missing CSV count ${count}`);
    }
    assert.doesNotMatch(text, /same model|undefined|\[object Object\]/i);
  }
  assert.equal(JSON.stringify([a, b]), before);
  readCSV(toCSV(row(), row(), ref));
  readCSV(toCSV(row(), row(49), ref));
});

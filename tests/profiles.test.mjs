import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  validateProfile, parseProfile, serializeProfile, fromEvidence, fromTokenizer
} from '../site/profiles.mjs';

const ref = JSON.parse(readFileSync(new URL('../data/reference.json', import.meta.url), 'utf8'));
const cli = () => ({
  schema: 'local-reference-v1', name: 'Local', reference: ref.version,
  source: 'cli', repo: null, revision: null, sha256: null,
  values: [0, -1, 2, ...Array(117).fill(null)]
});
const tokenizer = () => ({
  ...cli(), source: 'tokenizer', sha256: 'ab'.repeat(32), values: Array(120).fill(0)
});
const reject = value => assert.throws(() => validateProfile(value, ref));
const counts = [20, 21, 19, 20, 24, 25, 26, 27, 28, 29, 30, 31, 32];
const evidence = (numbers = counts, version = ref.version) =>
  JSON.stringify({ version: 1, reference: version, set: 0, counts: numbers });

test('full CLI set=0 maps baseline-subtracted deltas to exact probe positions', () => {
  const values = Array(120).fill(null);
  ref.sets[0].forEach((index, i) => { values[index] = counts[i + 1] - counts[0]; });
  const result = fromEvidence('Local', evidence(), ref);
  assert.deepEqual(result, { ...cli(), values });
  assert.equal(result.values.filter(v => v === null).length, 108);
  assert.ok(Object.isFrozen(result) && Object.isFrozen(result.values));
});

test('CLI rejects incorrect count lengths, malformed counts and stale versions', () => {
  for (const numbers of [counts.slice(1), [...counts, 33], [-1, ...counts.slice(1)],
    [20, 1.5, ...counts.slice(2)], [20, 'bad', ...counts.slice(2)]]) {
    assert.throws(() => fromEvidence('Local', evidence(numbers), ref));
  }
  assert.throws(() => fromEvidence('Local', evidence(counts, `${ref.version}-old`), ref));
});

test('roundtrip preserves nulls, zero and signed boundaries deterministically', () => {
  const profile = cli();
  profile.values.splice(1, 2, -1000000000, 1000000000);
  const text = serializeProfile(profile, ref);
  assert.deepEqual(JSON.parse(text), profile);
  const parsed = parseProfile(text, ref);
  assert.deepEqual(parsed, profile);
  assert.equal(serializeProfile(parsed, ref), text);
  assert.equal(serializeProfile(Object.fromEntries(Object.entries(profile).reverse()), ref), text);
  assert.ok(Object.isFrozen(parsed) && Object.isFrozen(parsed.values));
});

test('validation copies inputs and freezes both levels', () => {
  const input = cli();
  const result = validateProfile(input, ref);
  assert.notEqual(result, input);
  assert.notEqual(result.values, input.values);
  input.values[0] = 99;
  assert.equal(result.values[0], 0);
  assert.throws(() => { result.values[0] = 42; });
  assert.throws(() => { result.name = 'Changed'; });
});

test('rejects malformed shapes, unknown fields and inherited required fields', () => {
  for (const value of [null, [], 1, 'profile', {}, Object.create(cli())]) reject(value);
  for (const key of Object.keys(cli())) {
    const value = cli();
    delete value[key];
    reject(value);
  }
  for (const patch of [{ extra: true }, { schema: 'v2' }, { reference: `${ref.version}!` },
    { source: 'other' }, { repo: 'owner/name' }, { revision: 'a'.repeat(40) },
    { sha256: 'a'.repeat(64) }]) reject({ ...cli(), ...patch });
});

test('requires dense numeric deltas and at least one CLI observation', () => {
  for (const values of [null, {}, Array(119).fill(0), Array(121).fill(0),
    Array(120).fill(null), [1, ...Array(118).fill(null), undefined], Array(120)]) {
    reject({ ...cli(), values });
  }
  for (const bad of ['0', false, 1.5, NaN, Infinity, -1000000001, 1000000001]) {
    const value = cli();
    value.values[0] = bad;
    reject(value);
  }
});

test('names enforce UTF-16 length, controls, bidi and well-formed Unicode', () => {
  for (const name of ['', '   ', null, 123, 'a'.repeat(81), '😀'.repeat(41),
    'a\0b', 'a\nb', 'a\u007fb', 'a\u0085b', 'a\u061cb', 'a\u200eb',
    'a\u202eb', 'a\u2066b', '\ud800', '\udfff']) reject({ ...cli(), name });
  for (const name of ['a', '😀'.repeat(40)]) {
    assert.equal(validateProfile({ ...cli(), name }, ref).name, name);
  }
});

test('strict JSON rejects duplicate decoded keys, unknown fields and oversized input', () => {
  const text = JSON.stringify(cli());
  for (const input of ['{', `${text}x`, `{"name":"Local",${text.slice(1)}`,
    `{"\\u006eame":"Local",${text.slice(1)}`, `{"extra":null,${text.slice(1)}`,
    text.padEnd(65537)]) assert.throws(() => parseProfile(input, ref));
});

test('tokenizer requires complete coverage, lowercase digest and paired provenance', () => {
  const repo = 'owner/name', revision = 'a'.repeat(40);
  const valid = { ...tokenizer(), repo, revision };
  assert.deepEqual(validateProfile(valid, ref), valid);
  for (const patch of [{ repo: null }, { revision: null }, { repo: 'owner/name/path' },
    { revision: 'A'.repeat(40) }, { sha256: null }, { sha256: 'A'.repeat(64) },
    { sha256: 'a'.repeat(63) }, { values: cli().values }]) reject({ ...valid, ...patch });
});

test('tokenizer rejects invalid byte inputs', async () => {
  for (const bytes of [null, 'text', [], new Uint8Array(), new Uint8Array(33554433)]) {
    await assert.rejects(() => fromTokenizer('Local', bytes, ref));
  }
});

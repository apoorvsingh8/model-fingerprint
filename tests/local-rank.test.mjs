import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { localRanking } from '../site/local-rank.mjs';

const ref = JSON.parse(readFileSync(new URL('../data/reference.json', import.meta.url), 'utf8'));
const set = 1;
const probes = ref.sets[set];

function profile(name, deltas, source = 'cli') {
  const values = Array(ref.probes.length).fill(source === 'cli' ? null : 0);
  deltas.forEach((delta, i) => {
    if (delta !== null) values[probes[i]] = delta;
  });
  return {
    schema: 'local-reference-v1', name, reference: ref.version, source,
    repo: null, revision: null, sha256: source === 'cli' ? null : 'a'.repeat(64),
    values,
  };
}

function counts(...raw) {
  return [100, ...raw, ...Array(12 - raw.length).fill(null)];
}

function row(name, observed, compared, exact, error, complete, source = 'cli') {
  return { name, source, observed, compared, exact, error, complete };
}

test('same sparse coverage ranks by exact matches, then absolute error, then name', () => {
  const profiles = [
    profile('Zulu', [-3, 0, 5]),
    profile('Near', [-2, 1, 5]),
    profile('Alpha', [-3, 0, 5]),
    profile('Far', [-3, 0, 100]),
    profile('Closer', [-3, 0, 6]),
  ];
  const expected = [
    row('Alpha', 3, 3, 3, 0, true),
    row('Zulu', 3, 3, 3, 0, true),
    row('Closer', 3, 3, 2, 1, true),
    row('Far', 3, 3, 2, 95, true),
    row('Near', 3, 3, 1, 2, true),
  ];
  const raw = counts(97, 100, 105);
  assert.deepEqual(localRanking(ref, set, raw, profiles), expected);
  assert.deepEqual(localRanking(ref, set, raw, profiles.reverse()), expected);
});

test('different sparse coverage never promotes partial agreement to complete', () => {
  const profiles = [
    profile('One', [0]),
    profile('None', [null, null, null, 0]),
    profile('Two', [9, 9]),
    profile('Full', [8, 8, 8]),
    profile('Partial', [0, 9]),
    profile('Better', [0, 2]),
    profile('Agree', [0, 0]),
  ];
  assert.deepEqual(localRanking(ref, set, counts(100, 100, 100), profiles), [
    row('Full', 3, 3, 0, 24, true),
    row('Agree', 3, 2, 2, 0, false),
    row('Better', 3, 2, 1, 2, false),
    row('Partial', 3, 2, 1, 9, false),
    row('Two', 3, 2, 0, 18, false),
    row('One', 3, 1, 1, 0, false),
    row('None', 3, 0, 0, 0, false),
  ]);
});

test('baseline alone gives no confidence and incomplete ties are deterministic', () => {
  const profiles = [profile('Zulu', [0]), profile('Alpha', [-1])];
  const expected = [
    row('Alpha', 0, 0, 0, 0, false),
    row('Zulu', 0, 0, 0, 0, false),
  ];
  assert.deepEqual(localRanking(ref, set, counts(), profiles), expected);
  assert.deepEqual(localRanking(ref, set, counts(), profiles.reverse()), expected);
  assert.deepEqual(localRanking(ref, set, counts(), []), []);
});

test('adaptive null slots preserve probe positions and ignore unobserved values', () => {
  const raw = counts(null, 96, null, 100, null, null, 103, null, null, null, null, 99);
  const profiles = [
    profile('Sparse', [42, -4, null, null, null, null, 3, null, null, null, null, -1]),
    profile('Dense', [99, -4, 8, 0, 7, 6, 3, 5, 4, 3, 2, -1], 'tokenizer'),
  ];
  assert.deepEqual(localRanking(ref, set, raw, profiles), [
    row('Dense', 4, 4, 4, 0, true, 'tokenizer'),
    row('Sparse', 4, 3, 3, 0, false),
  ]);
});

test('all twelve comparisons support negative deltas and errors beyond 32 bits', () => {
  const raw = counts(...Array(12).fill(99));
  const profiles = [
    profile('Extreme', Array(12).fill(1_000_000_000)),
    profile('Exact', Array(12).fill(-1), 'tokenizer'),
  ];
  assert.deepEqual(localRanking(ref, set, raw, profiles), [
    row('Exact', 12, 12, 12, 0, true, 'tokenizer'),
    row('Extreme', 12, 12, 0, 12_000_000_012, true),
  ]);
});

test('ranking leaves reference, counts and profiles unchanged', () => {
  const inputs = [structuredClone(ref), set, counts(98, null, 100), [
    profile('Zulu', [-2, null, 0]),
    profile('Alpha', [-2]),
  ]];
  const before = structuredClone(inputs);
  function freeze(value) {
    if (value && typeof value === 'object') {
      Object.values(value).forEach(freeze);
      Object.freeze(value);
    }
  }
  freeze(inputs);
  assert.deepEqual(localRanking(...inputs), [
    row('Zulu', 2, 2, 2, 0, true),
    row('Alpha', 2, 1, 1, 0, false),
  ]);
  assert.deepEqual(inputs, before);
});

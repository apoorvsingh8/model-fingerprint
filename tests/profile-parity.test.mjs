import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { plan } from '../site/adaptive.mjs';
import { fromEvidence, parseProfile, serializeProfile } from '../site/profiles.mjs';
import { localRanking } from '../site/local-rank.mjs';

const referenceText = readFileSync(new URL('../data/reference.json', import.meta.url), 'utf8');
const ref = JSON.parse(referenceText);
const baseline = 1000;
const limit = 1_000_000_000;

function evidence(set, counts, adaptive = false) {
  return JSON.stringify({
    version: 1,
    reference: ref.version,
    set,
    counts,
    ...(adaptive ? { adaptive: true } : {}),
  });
}

function fullCounts(group, set) {
  return [baseline, ...ref.sets[set].map(index => baseline + group.values[index])];
}

function adaptiveCounts(group, set) {
  const counts = [baseline, ...Array(12).fill(null)];
  const observations = [];

  for (let step = 0; step <= 12; step++) {
    const decision = plan(ref, set, baseline, observations);
    if (decision.status !== 'next') {
      assert.ok(['matched', 'unknown'].includes(decision.status));
      assert.ok(observations.length > 0);
      return counts;
    }

    const { slot } = decision;
    assert.ok(Number.isInteger(slot) && slot >= 0 && slot < 12);
    assert.equal(counts[slot + 1], null, 'planner repeated a measured slot');
    const count = baseline + group.values[ref.sets[set][slot]];
    observations.push({ slot, count });
    counts[slot + 1] = count;
  }

  assert.fail('planner requested more than 12 observations');
}

function expectedProfile(name, set, counts) {
  const values = Array(120).fill(null);
  for (let slot = 0; slot < 12; slot++) {
    const count = counts[slot + 1];
    if (count !== null) values[ref.sets[set][slot]] = count - counts[0];
  }
  return {
    schema: 'local-reference-v1',
    name,
    reference: ref.version,
    source: 'cli',
    repo: null,
    revision: null,
    sha256: null,
    values,
  };
}

function roundTrip(name, set, counts, adaptive) {
  const expected = expectedProfile(name, set, counts);
  const profile = fromEvidence(name, evidence(set, counts, adaptive), ref);
  assert.deepEqual(profile, expected);

  const serialized = serializeProfile(profile, ref);
  assert.equal(typeof serialized, 'string');
  assert.deepEqual(JSON.parse(serialized), expected);

  const restored = parseProfile(serialized, ref);
  assert.deepEqual(restored, expected);
  assert.deepEqual(profile, expected);
  return restored;
}

function perturbed(profile) {
  return {
    ...profile,
    name: 'Perturbed',
    values: profile.values.map((value, index) => {
      if (value === null) return null;
      const difference = 1 + index % 7;
      return value > 0 ? value - difference : value + difference;
    }),
  };
}

function expectedRanking(set, counts, profiles) {
  const measurements = [];
  for (let slot = 0; slot < 12; slot++) {
    if (counts[slot + 1] !== null) {
      measurements.push({
        index: ref.sets[set][slot],
        delta: counts[slot + 1] - counts[0],
      });
    }
  }

  const rows = profiles.map(({ name, source, values }) => {
    const differences = measurements
      .filter(({ index }) => values[index] !== null)
      .map(({ index, delta }) => Math.abs(delta - values[index]));
    return {
      name,
      source,
      observed: measurements.length,
      compared: differences.length,
      exact: differences.filter(difference => difference === 0).length,
      error: differences.reduce((sum, difference) => sum + difference, 0),
      complete: measurements.length > 0 && differences.length === measurements.length,
    };
  });

  return rows.sort((a, b) => {
    if (a.complete !== b.complete) return a.complete ? -1 : 1;
    if (!a.complete && a.compared !== b.compared) return b.compared - a.compared;
    return b.exact - a.exact || a.error - b.error ||
      (a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
  });
}

function checkRanking(set, counts, profiles) {
  const originalCounts = counts.slice();
  const originalProfiles = profiles.map(profile => ({
    ...profile,
    values: profile.values.slice(),
  }));
  const expected = expectedRanking(set, counts, profiles);
  const actual = localRanking(ref, set, counts, profiles);
  assert.deepEqual(actual, expected);
  assert.deepEqual(counts, originalCounts);
  assert.deepEqual(profiles, originalProfiles);
  return actual;
}

test('full and adaptive evidence preserve probe deltas for every group and set', () => {
  assert.equal(ref.groups.length, 27);
  assert.equal(ref.sets.length, 50);
  assert.equal(ref.probes.length, 120);

  for (const [set, indices] of ref.sets.entries()) {
    assert.equal(indices.length, 12);
    assert.equal(new Set(indices).size, 12);
    assert.ok(indices.every(index => Number.isInteger(index) && index >= 0 && index < 120));

    for (const [groupIndex, group] of ref.groups.entries()) {
      try {
        const full = fullCounts(group, set);
        const adaptive = adaptiveCounts(group, set);
        const fullProfile = roundTrip('Full', set, full, false);
        const adaptiveProfile = roundTrip('Adaptive', set, adaptive, true);

        const fullRows = checkRanking(set, full, [perturbed(fullProfile), fullProfile]);
        assert.equal(fullRows[0].name, 'Full');
        assert.equal(fullRows[0].exact, 12);
        assert.equal(fullRows[0].error, 0);
        assert.equal(fullRows[1].exact, 0);

        const adaptiveRows = checkRanking(set, adaptive, [
          perturbed(adaptiveProfile),
          adaptiveProfile,
        ]);
        assert.equal(adaptiveRows[0].name, 'Adaptive');
        assert.equal(adaptiveRows[0].exact, adaptiveRows[0].observed);
        assert.equal(adaptiveRows[0].error, 0);
        assert.equal(adaptiveRows[1].exact, 0);

        checkRanking(set, full, [adaptiveProfile, perturbed(fullProfile)]);
        checkRanking(set, adaptive, [perturbed(fullProfile), adaptiveProfile]);
      } catch (cause) {
        throw new Error(`Parity failed for group ${groupIndex}, set ${set}`, { cause });
      }
    }
  }

  assert.deepEqual(ref, JSON.parse(referenceText));
});

test('sparse overlap distinguishes missing values, measured zero and negative deltas', () => {
  const set = 0;
  const indices = ref.sets[set];
  const counts = [baseline, baseline, baseline - 3, baseline + 4, baseline + 2,
    ...Array(8).fill(null)];
  const outside = ref.probes.findIndex((_, index) => !indices.includes(index));
  assert.ok(outside >= 0);

  function candidate(name, deltas) {
    const profile = expectedProfile(name, set, [baseline, ...Array(12).fill(null)]);
    profile.values[outside] = 0;
    for (const [slot, delta] of deltas.entries()) {
      profile.values[indices[slot]] = delta;
    }
    return parseProfile(JSON.stringify(profile), ref);
  }

  const profiles = [
    candidate('Zero', []),
    candidate('Two', [0, -3]),
    candidate('Three', [1, -4, 5]),
    candidate('TieB', [0, -3, 4, 3]),
    candidate('Far', [0, -3, 4, 12]),
    candidate('TieA', [0, -3, 4, 1]),
    candidate('Perfect', [0, -3, 4, 2]),
    candidate('Few', [1, -2, 5, 3]),
    candidate('Near', [0, -2]),
    candidate('Distant', [0, 7]),
    candidate('EqualB', [null, -3]),
    candidate('EqualA', [0]),
  ];

  const rows = checkRanking(set, counts, profiles);
  assert.deepEqual(rows.map(row => row.name), [
    'Perfect', 'TieA', 'TieB', 'Far', 'Few', 'Three', 'Two', 'Near',
    'Distant', 'EqualA', 'EqualB', 'Zero',
  ]);
  assert.deepEqual(rows.at(-1), {
    name: 'Zero',
    source: 'cli',
    observed: 4,
    compared: 0,
    exact: 0,
    error: 0,
    complete: false,
  });

  const empty = checkRanking(set, [baseline, ...Array(12).fill(null)], profiles);
  assert.ok(empty.every(row => !row.complete && row.observed === 0 && row.compared === 0));
  assert.deepEqual(checkRanking(set, counts, []), []);
  assert.deepEqual(ref, JSON.parse(referenceText));
});

test('ranking uses the supplied baseline and preserves tokenizer source and large errors', () => {
  const set = 49;
  const counts = [17, ...Array(12).fill(17)];
  const tokenizer = {
    ...expectedProfile('Tokenizer', set, counts),
    source: 'tokenizer',
    sha256: 'a'.repeat(64),
    values: Array.from({ length: 120 }, (_, index) => index % 2 ? limit : -limit),
  };
  const profile = parseProfile(serializeProfile(tokenizer, ref), ref);
  assert.deepEqual(profile, tokenizer);
  const [row] = checkRanking(set, counts, [profile]);
  assert.equal(row.error, 12 * limit);
  assert.equal(row.source, 'tokenizer');
  assert.equal(row.complete, true);
});

test('invalid CLI traces and incompatible references are rejected', () => {
  const set = 0;
  const full = fullCounts(ref.groups[0], set);
  const valid = JSON.parse(evidence(set, full));
  const first = plan(ref, set, baseline, []);
  assert.equal(first.status, 'next');

  const skipped = [baseline, ...Array(12).fill(null)];
  const other = (first.slot + 1) % 12;
  skipped[other + 1] = full[other + 1];

  const invalid = [
    { ...valid, reference: `${ref.version}-other` },
    { ...valid, version: 2 },
    { ...valid, set: -1 },
    { ...valid, set: 50 },
    { ...valid, set: 0.5 },
    { ...valid, counts: full.slice(0, -1) },
    { ...valid, counts: [...full, 0] },
    { ...valid, counts: [null, ...full.slice(1)] },
    { ...valid, counts: [baseline, 1.5, ...full.slice(2)] },
    { ...valid, counts: [baseline, '1000', ...full.slice(2)] },
    { ...valid, counts: [baseline, null, ...full.slice(2)] },
    { ...valid, counts: [baseline, ...Array(12).fill(null)], adaptive: true },
    { ...valid, counts: skipped, adaptive: true },
  ];

  for (const [index, trace] of invalid.entries()) {
    assert.throws(() => fromEvidence('Invalid', JSON.stringify(trace), ref),
      `accepted invalid trace ${index}`);
  }
  assert.throws(() => fromEvidence('Invalid', '{', ref));
  assert.deepEqual(ref, JSON.parse(referenceText));
});

test('adaptive evidence cannot include another measurement after a terminal decision', () => {
  for (const [set] of ref.sets.entries()) {
    for (const group of ref.groups) {
      const counts = adaptiveCounts(group, set);
      const missing = counts.indexOf(null);
      if (missing === -1) continue;
      counts[missing] = baseline + group.values[ref.sets[set][missing - 1]];
      assert.throws(() => fromEvidence('Extra', evidence(set, counts, true), ref));
      return;
    }
  }
  assert.fail('reference has no adaptive trace ending before all slots are measured');
});

test('profile parsing and serialization enforce coverage, provenance and delta boundaries', () => {
  const cli = expectedProfile('Local', 0, fullCounts(ref.groups[0], 0));
  const sparse = { ...cli, values: Array(120).fill(null) };
  sparse.values[0] = -limit;
  sparse.values[119] = limit;
  assert.deepEqual(parseProfile(serializeProfile(sparse, ref), ref), sparse);

  const tokenizer = {
    ...cli,
    source: 'tokenizer',
    repo: 'owner/model-name',
    revision: 'b'.repeat(40),
    sha256: 'c'.repeat(64),
    values: Array(120).fill(0),
  };
  assert.deepEqual(parseProfile(serializeProfile(tokenizer, ref), ref), tokenizer);

  const invalid = [
    { ...cli, schema: 'local-reference-v2' },
    { ...cli, reference: `${ref.version}-other` },
    { ...cli, source: 'other' },
    { ...cli, repo: tokenizer.repo, revision: tokenizer.revision },
    { ...cli, sha256: tokenizer.sha256 },
    { ...cli, values: Array(120).fill(null) },
    { ...cli, values: cli.values.slice(1) },
    { ...cli, values: [...cli.values, 0] },
    ...[limit + 1, -limit - 1, 0.5, '0', false].map(value => ({
      ...cli, values: [value, ...cli.values.slice(1)],
    })),
    { ...tokenizer, values: [null, ...tokenizer.values.slice(1)] },
    { ...tokenizer, sha256: null },
    { ...tokenizer, sha256: 'A'.repeat(64) },
    { ...tokenizer, sha256: 'a'.repeat(63) },
    { ...tokenizer, revision: null },
    { ...tokenizer, repo: null },
    { ...tokenizer, repo: 'owner/model/extra' },
    { ...tokenizer, repo: 'https://example.invalid/owner/model' },
    { ...tokenizer, revision: 'B'.repeat(40) },
    { ...tokenizer, revision: 'b'.repeat(39) },
  ];

  for (const [index, profile] of invalid.entries()) {
    assert.throws(() => parseProfile(JSON.stringify(profile), ref),
      `parsed invalid profile ${index}`);
    assert.throws(() => serializeProfile(profile, ref),
      `serialized invalid profile ${index}`);
  }
  assert.deepEqual(ref, JSON.parse(referenceText));
});

test('names use trimmed UTF-16 length and reject controls, bidi controls and lone surrogates', () => {
  const counts = fullCounts(ref.groups[0], 0);
  const text = evidence(0, counts);
  const longest = '😀'.repeat(40);
  assert.equal(fromEvidence(`  ${longest}  `, text, ref).name, longest);
  assert.equal(fromEvidence(' X ', text, ref).name, 'X');

  for (const name of [
    '', '   ', `${longest}x`, 'a\u0000b', 'a\nb', 'a\u007fb', 'a\u0085b',
    'a\u061cb', 'a\u200eb', 'a\u200fb', 'a\u202eb', 'a\u2066b', 'a\u2069b',
    'a\ud800b', 'a\udfffb',
  ]) {
    assert.throws(() => fromEvidence(name, text, ref));
    const profile = expectedProfile(name, 0, counts);
    assert.throws(() => parseProfile(JSON.stringify(profile), ref));
    assert.throws(() => serializeProfile(profile, ref));
  }
});

test('errors do not echo untrusted input and the reference remains unchanged', () => {
  const marker = 'UNTRUSTED_INPUT_739152';
  const profile = expectedProfile('Local', 0, fullCounts(ref.groups[0], 0));
  const invalidProfile = { ...profile, reference: marker };
  const invalidEvidence = { version: 1, reference: marker, set: 0, counts: fullCounts(ref.groups[0], 0) };

  for (const operation of [
    () => parseProfile(`{${marker}`, ref),
    () => fromEvidence('Local', `{${marker}`, ref),
    () => parseProfile(JSON.stringify(invalidProfile), ref),
    () => serializeProfile(invalidProfile, ref),
    () => fromEvidence('Local', JSON.stringify(invalidEvidence), ref),
  ]) {
    assert.throws(operation, error => {
      assert.ok(!String(error).includes(marker));
      return true;
    });
  }
  assert.deepEqual(ref, JSON.parse(referenceText));
});

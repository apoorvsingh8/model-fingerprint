import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { compareTemplates } from '../site/templates.mjs';

const read = path => JSON.parse(readFileSync(new URL(`../${path}`, import.meta.url), 'utf8'));
const study = read('eval/results/2026-12-23-templates.json');
const publicCatalog = read('site/template-reference.json');
const keys = ['user', 'system', 'multi'];

function variant(counts) {
  assert.equal(counts.length, 3);
  const result = {};
  keys.forEach((key, i) => {
    const count = counts[i];
    assert.ok(Number.isSafeInteger(count) && count >= 0);
    result[key] = { count, delta: count - counts[0], status: 'ok' };
  });
  for (const key of ['prefill', 'tools'])
    result[key] = { status: 'unavailable', count: null, delta: null };
  return result;
}

function catalog(controlled) {
  return Object.entries(controlled).map(([repo, fixtures]) => {
    assert.equal(fixtures.length, 2);
    return { repo, revision: '0'.repeat(40), status: 'ready', variants: fixtures.map(variant) };
  });
}

function compatible(controlled, observed) {
  return Object.keys(controlled).filter(name => {
    const fixtures = controlled[name];
    const offset = observed[0].user - fixtures[0][0];
    return fixtures.every((counts, i) =>
      keys.every((key, j) => observed[i][key] - offset === counts[j]));
  }).sort();
}

test('paired configurations and request accounting', () => {
  const { rows } = study;
  assert.equal(study.launches, 8);
  assert.equal(rows.length, 8);
  for (const [key, total] of [['collections', 24], ['requests', 192]]) {
    assert.equal(study[key], total);
    assert.equal(rows.reduce((n, row) => n + row[key], 0), total);
  }
  const splits = new Map();
  const checkpoints = new Map();
  for (const row of rows) {
    assert.equal(row.collections, 3);
    assert.equal(row.requests, 24);
    const { split, checkpoint } = row;
    if (!splits.has(split)) splits.set(split, new Set());
    splits.get(split).add(checkpoint);
    if (!checkpoints.has(checkpoint)) checkpoints.set(checkpoint, []);
    checkpoints.get(checkpoint).push(row);
  }
  assert.deepEqual([...splits.keys()].sort(), ['development', 'evaluation']);
  const unique = rows.filter(r => r.publicStatus === 'unique');
  assert.equal(unique.length, 1);
  assert.equal(unique[0].checkpoint, 'Qwen/Qwen2.5-1.5B-Instruct');
  assert.equal(unique[0].configured, 'native');
  assert.deepEqual(unique[0].publicMatches, ['Qwen/Qwen2.5-7B-Instruct']);
  assert.equal(rows.filter(r => r.publicStatus === 'insufficient').length, 7);
  for (const group of splits.values()) assert.equal(group.size, 2);
  assert.equal(checkpoints.size, 4);
  for (const pair of checkpoints.values()) {
    assert.equal(pair.length, 2);
    assert.equal(pair.filter(r => r.configured === 'other').length, 1);
    assert.deepEqual(pair[0].controlled, pair[1].controlled);
  }
});

for (const row of study.rows) {
  const { split, checkpoint, configured, controlled, observed } = row;
  test(`${split} ${checkpoint} ${configured}`, () => {
    assert.equal(observed.length, 2);
    for (const fixture of observed) {
      assert.equal(fixture.repeat, fixture.user);
      for (const key of keys) assert.ok(Number.isSafeInteger(fixture[key]));
    }
    const expected = configured === 'other' ? [] : [configured];
    const check = (input, names) => {
      assert.deepEqual(compatible(controlled, input), names);
      const result = compareTemplates(catalog(controlled), input);
      assert.deepEqual([...result.matches].sort(), names);
      assert.equal(result.status, names.length ? 'unique' : 'none');
      return result.status;
    };
    assert.equal(check(observed, expected), row.controlledStatus);
    const pub = compareTemplates(publicCatalog, observed);
    assert.equal(pub.status, row.publicStatus);
    assert.deepEqual([...pub.matches].sort(), [...row.publicMatches].sort());
    if (expected.length) {
      const shifted = structuredClone(observed);
      for (const f of shifted) for (const k of [...keys, 'repeat']) f[k]++;
      check(shifted, expected);
      shifted[1].multi++;
      check(shifted, []);
    }
  });
}

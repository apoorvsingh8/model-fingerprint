import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { compareModels, ancestry } from '../site/model-comparison.mjs';

const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const data = {
  lineage: read('../site/lineage.json'),
  vocabulary: read('../site/vocabulary.json'),
  reference: read('../data/reference.json'),
  templates: read('../site/template-reference.json'),
};
const repo = i => data.lineage[i].repo;
const compare = (d, i, j) => compareModels(d, repo(i), repo(j));
const [i, j] = data.vocabulary.pairs[0];

test('a stale template revision affects only its own side', () => {
  const d = structuredClone(data);
  const pinned = d.lineage.map(({ repo, revision }) =>
    d.templates.find(t => t.repo === repo && t.revision === revision));
  const a = pinned.findIndex(Boolean);
  const b = pinned.findIndex((t, k) => t && k !== a);
  assert.ok(a >= 0 && b >= 0);
  pinned[a].revision = 'stale-revision';
  assert.deepEqual(compare(d, a, b).templates, { left: null, right: pinned[b] });
  assert.deepEqual(compare(d, b, a).templates, { left: pinned[b], right: null });
});

test('ancestry follows only declared model card links', () => {
  const byRepo = new Map(data.lineage.map(row => [row.repo, row]));
  const child = data.lineage.find(row => row.parents?.length);
  assert.ok(child);
  const tree = ancestry(data.lineage, child.repo);
  assert.equal(tree.state, 'recorded');
  assert.deepEqual(tree.parents.map(p => p.repo), child.parents);
  for (const parent of tree.parents) {
    const row = byRepo.get(parent.repo);
    assert.equal(parent.state, row ? 'recorded' : 'external');
    assert.equal(parent.revision, row?.revision ?? null);
    assert.deepEqual(parent.parents.map(p => p.repo), row?.parents ?? []);
  }
});

test('a declared chain follows pinned parents through to an external source', () => {
  const rows = structuredClone(data.lineage);
  rows[i].parents = [repo(j)];
  rows[j].parents = ['outside/parent'];
  const [parent] = ancestry(rows, repo(i)).parents;
  assert.equal(parent.repo, repo(j));
  assert.equal(parent.revision, rows[j].revision);
  assert.equal(parent.state, 'recorded');
  assert.equal(parent.parents[0].state, 'external');
  assert.equal(parent.parents[0].revision, null);
});

test('a synthetic cycle terminates at the repeated ancestor', () => {
  const rows = structuredClone(data.lineage);
  rows[i].parents = [repo(j)];
  rows[j].parents = [repo(i)];
  const root = ancestry(rows, repo(i));
  assert.equal(root.parents.length, 1);
  const [parent] = root.parents;
  assert.equal(parent.repo, repo(j));
  assert.equal(parent.parents.length, 1);
  const [cycle] = parent.parents;
  assert.equal(cycle.repo, repo(i));
  assert.equal(cycle.state, 'cycle');
  assert.deepEqual(cycle.parents, []);
});

test('a corrupted union count is rejected', () => {
  const d = structuredClone(data);
  d.vocabulary.pairs[0][3]++;
  assert.throws(() => compare(d, i, j));
});

test('misaligned dictionary sources are rejected', () => {
  const d = structuredClone(data);
  const s = d.vocabulary.sources;
  [s[i], s[j]] = [s[j], s[i]];
  assert.throws(() => compare(d, i, j));
});

test('added strings can overlap independently of base strings', () => {
  const d = structuredClone(data);
  const { sources, pairs } = d.vocabulary;
  const pair = pairs.find(([a, b]) => sources[a].added && sources[b].added);
  assert.ok(pair);
  const [a, b] = pair;
  const union = sources[a].size + sources[b].size;
  pair.splice(2, 4, 0, union, 0, 1);
  assert.deepEqual(compare(d, b, a).overlap, {
    leftSize: sources[b].size, rightSize: sources[a].size,
    leftAdded: sources[b].added, rightAdded: sources[a].added,
    shared: 0, union, sameId: 0, sharedAdded: 1,
  });
});

test('missing dictionary coverage preserves both model rows', () => {
  const missing = data.vocabulary.sources.indexOf(null);
  assert.ok(missing >= 0);
  for (const [a, b] of [[missing, i], [i, missing]]) {
    const result = compare(data, a, b);
    assert.equal(result.overlap, null);
    assert.strictEqual(result.left, data.lineage[a]);
    assert.strictEqual(result.right, data.lineage[b]);
  }
});

test('missing pair evidence is unknown', () => {
  const d = structuredClone(data);
  d.vocabulary.pairs.shift();
  assert.equal(compare(d, i, j).overlap, null);
});

test('models 1 and 41 have no probe differences', () => {
  assert.ok(data.reference.probes.length > 0);
  assert.deepEqual(compare(data, 1, 41).probes, {
    total: data.reference.probes.length, different: 0, examples: [],
  });
});

test('unknown, repeated and ambiguous selections are rejected', () => {
  assert.throws(() => compareModels(data, repo(i), 'unknown/model'));
  assert.throws(() => compare(data, i, i));
  const d = structuredClone(data);
  d.lineage[j].repo = repo(i);
  assert.throws(() => compare(d, i, data.lineage.findIndex((_, k) => k !== i && k !== j)));
});

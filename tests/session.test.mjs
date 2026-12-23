import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { File } from 'node:buffer';
import { createRegistry } from '../site/custom.mjs';
import { bundle, toCSV } from '../site/exports.mjs';

const ref = JSON.parse(
  readFileSync(new URL('../data/reference.json', import.meta.url), 'utf8'),
);

function profile(name = 'Local sample', overrides = {}) {
  const values = Array(120).fill(null);
  values[ref.sets[0][0]] = 0;
  values[ref.sets[0][1]] = -3;
  values[ref.sets[0][2]] = 7;
  return {
    schema: 'local-reference-v1',
    name,
    reference: ref.version,
    source: 'cli',
    repo: null,
    revision: null,
    sha256: null,
    values,
    ...overrides,
  };
}

function tokenizerProfile(name = 'Tokenizer sample') {
  return profile(name, {
    source: 'tokenizer',
    repo: 'owner/model-name',
    revision: 'a'.repeat(40),
    sha256: 'b'.repeat(64),
    values: Array(120).fill(0),
  });
}

function registry() {
  return createRegistry(async () => ref);
}

function savedFile(text, filename = 'profile.json') {
  return new File([text], filename, { type: 'application/json' });
}

function addSaved(session, data, metadata = {}) {
  return session.add('profile', savedFile(JSON.stringify(data)), metadata);
}

function report() {
  return {
    version: 1,
    reference: ref.version,
    set: 0,
    counts: Array(13).fill(100),
  };
}

function deferred() {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

function csvRows(text) {
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          quoted = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      assert.equal(field, '', 'Unexpected quote in CSV field');
      quoted = true;
    } else if (ch === ',') {
      row.push(field);
      field = '';
    } else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else {
      field += ch;
    }
  }
  assert.equal(quoted, false, 'Unterminated CSV field');
  if (row.length || field.length) rows.push([...row, field]);
  return rows;
}

function localCsvRows(text) {
  const rows = csvRows(text);
  const index = rows.findIndex(
    (row) => row.includes('local_side') && row.includes('local_name'),
  );
  assert.ok(index >= 0, 'Expected local CSV column headers');
  const header = rows[index];
  const side = header.indexOf('local_side');
  return rows.slice(index + 1)
    .filter((row) => row[side] === 'baseline' || row[side] === 'current')
    .map((row) => Object.fromEntries(header.map((key, i) => [key, row[i]])));
}

test('saved profiles use embedded fields and preserve signed deltas and missing probes', async () => {
  const session = registry();
  const original = profile('Embedded name');
  original.values[ref.sets[0][3]] = -1_000_000_000;
  original.values[ref.sets[0][4]] = 1_000_000_000;
  const added = await addSaved(session, original, {
    name: 'Ignored name',
    repo: 'other/repository',
    revision: 'c'.repeat(40),
  });
  assert.deepEqual(added, original);
  assert.deepEqual(session.list(), [original]);
  assert.equal(added.values.filter((value) => value === null).length, 115);
});

test('malformed saved JSON is rejected without exposing file contents or changing the session', async () => {
  const session = registry();
  const existing = profile('Existing');
  await addSaved(session, existing);
  let notifications = 0;
  const unsubscribe = session.subscribe(() => { notifications++; });
  const before = notifications;
  const marker = 'PRIVATE_INPUT_9f2d';
  for (const text of [
    '',
    '{',
    `{"name":"${marker}",}`,
    `{"${marker}":`,
    `${JSON.stringify(profile(marker))} trailing`,
    'null',
    '[]',
    '42',
    JSON.stringify(marker),
    JSON.stringify({ name: marker }),
  ]) {
    await assert.rejects(
      session.add('profile', savedFile(text, `${marker}.json`), {}),
      (error) => {
        assert.ok(error instanceof Error);
        assert.ok(error.message.length > 0);
        assert.ok(!error.message.includes(marker));
        return true;
      },
    );
    assert.deepEqual(session.list(), [existing]);
  }
  assert.equal(notifications, before);
  unsubscribe();
});

test('saved profile validation rejects invalid schema, provenance and delta arrays', async (t) => {
  const cli = profile();
  const tokenizer = tokenizerProfile();
  const invalid = [
    ['wrong schema', { ...cli, schema: 'local-reference-v2' }],
    ['wrong reference', { ...cli, reference: `${ref.version}-other` }],
    ['unknown source', { ...cli, source: 'hub' }],
    ['missing required field', Object.fromEntries(
      Object.entries(cli).filter(([key]) => key !== 'revision'),
    )],
    ['CLI repository', { ...cli, repo: 'owner/name', revision: 'a'.repeat(40) }],
    ['CLI digest', { ...cli, sha256: 'a'.repeat(64) }],
    ['no CLI observations', { ...cli, values: Array(120).fill(null) }],
    ['short values', { ...cli, values: cli.values.slice(1) }],
    ['long values', { ...cli, values: [...cli.values, null] }],
    ['non-array values', { ...cli, values: {} }],
    ['missing tokenizer observation', { ...tokenizer, values: [null, ...tokenizer.values.slice(1)] }],
    ['missing tokenizer digest', { ...tokenizer, sha256: null }],
    ['uppercase digest', { ...tokenizer, sha256: 'A'.repeat(64) }],
    ['short digest', { ...tokenizer, sha256: 'a'.repeat(63) }],
    ['non-hex digest', { ...tokenizer, sha256: 'g'.repeat(64) }],
    ['repository without revision', { ...tokenizer, revision: null }],
    ['revision without repository', { ...tokenizer, repo: null }],
    ['repository path suffix', { ...tokenizer, repo: 'owner/name/file' }],
    ['repository URL', { ...tokenizer, repo: 'https://example.invalid/owner/name' }],
    ['uppercase revision', { ...tokenizer, revision: 'A'.repeat(40) }],
    ['short revision', { ...tokenizer, revision: 'a'.repeat(39) }],
    ['non-hex revision', { ...tokenizer, revision: 'z'.repeat(40) }],
  ];
  for (const value of [-1_000_000_001, 1_000_000_001, 0.5, '0', false, {}, []]) {
    invalid.push([
      `invalid delta ${JSON.stringify(value)}`,
      { ...cli, values: [value, ...cli.values.slice(1)] },
    ]);
  }
  for (const [label, data] of invalid) {
    await t.test(label, async () => {
      const session = registry();
      await assert.rejects(addSaved(session, data));
      assert.deepEqual(session.list(), []);
    });
  }
});

test('names enforce UTF-16 length and reject unsafe or ill-formed characters', async () => {
  const session = registry();
  for (const name of [
    '', '   ', 'a'.repeat(81), '😀'.repeat(41), 'a\u0000b', 'a\nb',
    'a\u007fb', 'a\u0085b', 'a\u061cb', 'a\u200eb', 'a\u200fb',
    'a\u202eb', 'a\u2066b', 'a\u2069b', 'a\ud800b', 'a\udfffb',
  ]) {
    await assert.rejects(addSaved(session, profile(name)));
  }
  assert.deepEqual(session.list(), []);
  for (const name of ['x', '😀'.repeat(40)]) {
    assert.equal((await addSaved(session, profile(name))).name, name);
  }
});

test('list returns deeply frozen snapshots independent of later registry changes', async () => {
  const session = registry();
  const empty = session.list();
  assert.ok(Object.isFrozen(empty));
  const first = profile('First');
  await addSaved(session, first);
  const snapshot = session.list();
  assert.ok(Object.isFrozen(snapshot));
  assert.ok(Object.isFrozen(snapshot[0]));
  assert.ok(Object.isFrozen(snapshot[0].values));
  assert.throws(() => snapshot.push(first), TypeError);
  assert.throws(() => { snapshot[0].name = 'Changed'; }, TypeError);
  assert.throws(() => { snapshot[0].values[0] = 999; }, TypeError);
  await addSaved(session, profile('Second'));
  assert.deepEqual(empty, []);
  assert.deepEqual(snapshot, [first]);
  assert.equal(session.list().length, 2);
  session.remove('First');
  assert.deepEqual(session.list(), [profile('Second')]);
  session.clear();
  assert.deepEqual(session.list(), []);
  assert.deepEqual(snapshot, [first]);
});

test('clear invalidates an in-flight import and allows later imports', async () => {
  const started = deferred();
  const gate = deferred();
  let pending = true;
  const session = createRegistry(async () => {
    if (pending) {
      started.resolve();
      await gate.promise;
    }
    return ref;
  });
  const stale = addSaved(session, profile('Stale'));
  const settled = Promise.allSettled([stale]);
  await started.promise;
  session.clear();
  pending = false;
  gate.resolve();
  await settled;
  assert.deepEqual(session.list(), []);
  const fresh = profile('Fresh');
  await addSaved(session, fresh);
  assert.deepEqual(session.list(), [fresh]);
});

test('registry enforces 16 unique names and frees capacity after removal', async () => {
  const session = registry();
  const profiles = Array.from({ length: 16 }, (_, i) => profile(`Sample ${i}`));
  for (const data of profiles) await addSaved(session, data);
  const full = session.list();
  assert.equal(full.length, 16);
  assert.equal(new Set(full.map(({ name }) => name)).size, 16);
  await assert.rejects(addSaved(session, profile('Overflow')));
  assert.deepEqual(session.list(), full);
  session.remove(profiles[0].name);
  await addSaved(session, profile('Replacement'));
  assert.equal(session.list().length, 16);
  assert.ok(session.list().some(({ name }) => name === 'Replacement'));
  assert.ok(!session.list().some(({ name }) => name === profiles[0].name));
});

test('only one import can run at once, including repeated names', async () => {
  const session = registry();
  const results = await Promise.allSettled(
    Array.from({ length: 20 }, (_, i) => addSaved(session, profile(`Concurrent ${i}`))),
  );
  assert.equal(results.filter(({ status }) => status === 'fulfilled').length, 1);
  assert.deepEqual(session.list(), [profile('Concurrent 0')]);
  session.clear();
  await Promise.allSettled([
    addSaved(session, profile('Same')),
    addSaved(session, profile('Same')),
  ]);
  assert.deepEqual(session.list(), [profile('Same')]);
});

test('download and reimport preserve the complete profile without raw evidence', async () => {
  const source = registry();
  const destination = registry();
  for (const original of [
    profile('Sparse CLI'),
    tokenizerProfile('Pinned tokenizer'),
    { ...tokenizerProfile('Local tokenizer'), repo: null, revision: null },
  ]) {
    await addSaved(source, original);
    const text = source.download(original.name);
    assert.equal(typeof text, 'string');
    assert.deepEqual(JSON.parse(text), original);
    const imported = await destination.add('profile', savedFile(text), {});
    assert.deepEqual(imported, original);
    assert.deepEqual(JSON.parse(destination.download(original.name)), original);
  }
  source.clear();
  assert.equal(destination.list().length, 3);
});

test('subscriptions observe successful changes and unsubscribe independently', async () => {
  const session = registry();
  const first = [];
  const second = [];
  const unsubscribeFirst = session.subscribe(() => first.push(session.list().length));
  const unsubscribeSecond = session.subscribe(() => second.push(session.list().length));
  first.length = 0;
  second.length = 0;
  await addSaved(session, profile('One'));
  await addSaved(session, profile('Two'));
  session.remove('One');
  assert.deepEqual(first, [1, 2, 1]);
  assert.deepEqual(second, [1, 2, 1]);
  unsubscribeFirst();
  session.clear();
  assert.deepEqual(first, [1, 2, 1]);
  assert.deepEqual(second, [1, 2, 1, 0]);
  unsubscribeSecond();
  await addSaved(session, profile('Three'));
  assert.deepEqual(second, [1, 2, 1, 0]);
});

test('untrusted metadata and invalid imports do not leak input through errors', async () => {
  const session = registry();
  const marker = 'UNVERIFIED_INPUT_73ac';
  const metadata = { name: marker, repo: `${marker}/bad/path`, revision: marker };
  for (const kind of ['profile', 'cli', 'tokenizer', 'hub']) {
    const file = savedFile(`{"${marker}":`, `${marker}.json`);
    await assert.rejects(session.add(kind, file, metadata), (error) => {
      assert.ok(error instanceof Error);
      assert.ok(error.message.length > 0);
      assert.ok(!error.message.includes(marker));
      return true;
    });
  }
  assert.deepEqual(session.list(), []);
});

test('exports without profiles retain the legacy version and CSV format', () => {
  const a = report();
  const legacy = bundle(a, null, ref);
  assert.equal(typeof legacy, 'string');
  const parsed = JSON.parse(legacy);
  assert.equal(parsed.version, 1);
  assert.ok(!Object.hasOwn(parsed, 'local'));
  assert.deepEqual(JSON.parse(bundle(a, null, ref, [])), parsed);
  const csv = toCSV(a, null, ref);
  assert.equal(toCSV(a, null, ref, []), csv);
  assert.ok(!csvRows(csv).some((row) => row.includes('local_side')));
  assert.deepEqual(a, report());
});

test('bundle exports independent local scores with baseline subtraction and partial coverage', async () => {
  const session = registry();
  await addSaved(session, profile('Sparse'));
  await addSaved(session, tokenizerProfile('Complete'));
  const a = report();
  const original = structuredClone(a);
  const text = bundle(a, null, ref, session.list());
  assert.equal(typeof text, 'string');
  const parsed = JSON.parse(text);
  assert.equal(parsed.version, 2);
  assert.deepEqual(parsed.local, {
    baseline: [
      {
        name: 'Complete', source: 'tokenizer', observed: 12,
        compared: 12, exact: 12, error: 0, complete: true,
      },
      {
        name: 'Sparse', source: 'cli', observed: 12,
        compared: 3, exact: 1, error: 10, complete: false,
      },
    ],
    current: null,
  });
  assert.deepEqual(a, original);
  assert.ok(!text.includes('b'.repeat(64)));
  assert.ok(!text.includes('owner/model-name'));
});

test('partial exports require a valid trace and preserve missing deltas', () => {
  const a = report();
  a.counts = [100, 100, 97, null, 101, ...Array(8).fill(null)];
  assert.throws(() => bundle(a, null, ref, [profile('Sparse')]));
  a.adaptive = true;
  assert.throws(() => bundle(a, null, ref, [profile('Sparse')]));
  const b = report();
  b.counts = [200, 200, 197, 207, ...Array(9).fill(200)];
  const parsed = JSON.parse(bundle(report(), b, ref, [profile('Sparse')]));
  assert.deepEqual(parsed.local.current, [{
    name: 'Sparse', source: 'cli', observed: 12,
    compared: 3, exact: 3, error: 0, complete: false,
  }]);
});

test('CSV appends local scores and safely quotes formula-like names without changing JSON', async () => {
  const session = registry();
  const names = ['=1+1', '+2', '-3', '@SUM(1,2)', 'Sample, "quoted"'];
  for (const name of names) await addSaved(session, profile(name));
  const a = report();
  const profiles = session.list();
  const csv = toCSV(a, null, ref, profiles);
  const rows = localCsvRows(csv);
  assert.equal(rows.length, names.length);
  for (const name of names) {
    const expected = /^[=+\-@]/u.test(name) ? `'${name}` : name;
    const row = rows.find((item) => item.local_name === expected);
    assert.ok(row, `Missing escaped CSV name ${expected}`);
    assert.equal(row.local_side, 'baseline');
    assert.equal(row.local_source, 'cli');
    assert.equal(row.local_observed, '12');
    assert.equal(row.local_compared, '3');
    assert.equal(row.local_exact, '1');
    assert.equal(row.local_error, '10');
    assert.equal(row.local_complete, 'false');
  }
  const parsed = JSON.parse(bundle(a, null, ref, profiles));
  assert.deepEqual(parsed.local.baseline.map(({ name }) => name).sort(), [...names].sort());
  assert.deepEqual(session.list().map(({ name }) => name).sort(), [...names].sort());
});

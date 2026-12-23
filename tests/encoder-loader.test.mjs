import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { gzipSync } from 'node:zlib';

const MiB = 1024 * 1024;
const compressedLimit = 12 * MiB;
const rawLimit = 40 * MiB;

const profiles = [
  {
    profile: 'qwen',
    repo: 'Qwen/Qwen2.5-7B-Instruct',
    license: 'apache-2.0',
  },
  {
    profile: 'phi',
    repo: 'microsoft/phi-4',
    license: 'mit',
  },
  {
    profile: 'glimmer',
    repo: 'meta-models/Muse-Glimmer-1.5-30B',
    license: 'apache-2.0',
  },
];

const loaderURL = new URL('../site/encoder-loader.mjs', import.meta.url);
const catalogURL = new URL('./encoders/index.json', loaderURL).href;

function encoderURL(profile) {
  return new URL(`./encoders/${profile}.json.gz`, loaderURL).href;
}

function byteAlphabet() {
  let next = 256;
  return Array.from({ length: 256 }, (_, byte) => {
    const printable =
      (byte >= 33 && byte <= 126) ||
      (byte >= 161 && byte <= 172) ||
      (byte >= 174 && byte <= 255);
    return String.fromCodePoint(printable ? byte : next++);
  });
}

function model(profile = 'qwen') {
  return {
    version: 2,
    profile,
    size: 256,
    seeds: byteAlphabet().map((key, id) => [id, key]),
    merges: [],
    added: [],
  };
}

function digest(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

function artifact(raw) {
  const bytes = gzipSync(raw);
  return {
    bytes,
    metadata: {
      size: bytes.length,
      sha256: digest(bytes),
      rawSize: raw.length,
    },
  };
}

function modelArtifact(profile) {
  return artifact(Buffer.from(JSON.stringify(model(profile)), 'utf8'));
}

function fixture() {
  const files = new Map();
  const catalog = profiles.map((entry, index) => {
    const file = modelArtifact(entry.profile);
    files.set(entry.profile, file.bytes);
    return {
      ...entry,
      revision: String(index + 1).repeat(40),
      ...file.metadata,
    };
  });
  return { catalog, files };
}

function jsonResponse(value) {
  return new Response(JSON.stringify(value), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

function gzipResponse(bytes) {
  return new Response(bytes, {
    status: 200,
    headers: { 'Content-Type': 'application/gzip' },
  });
}

let importSequence = 0;

async function setup(t, data = fixture()) {
  const requests = [];
  const routes = new Map([
    [catalogURL, () => jsonResponse(data.catalog)],
    ...profiles.map(({ profile }) => [
      encoderURL(profile),
      () => gzipResponse(data.files.get(profile)),
    ]),
  ]);

  t.mock.method(globalThis, 'fetch', async (input, init = {}) => {
    const request = input instanceof Request ? input : undefined;
    const url = request ? request.url : String(input);
    requests.push({
      url,
      mode: init.mode ?? request?.mode,
      redirect: init.redirect ?? request?.redirect,
      credentials: init.credentials ?? request?.credentials,
    });

    const route = routes.get(url);
    if (!route) {
      throw new Error(`Unexpected fetch for ${url}`);
    }
    return route();
  });

  function assertRequests(...urls) {
    assert.deepEqual(
      requests,
      urls.map((url) => ({
        url,
        mode: 'same-origin',
        redirect: 'error',
        credentials: 'omit',
      })),
    );
  }

  const url = new URL(loaderURL);
  url.searchParams.set('test', String(++importSequence));
  const loader = await import(url.href);
  assertRequests();

  return { ...loader, data, routes, requests, assertRequests };
}

function assertDeeplyFrozen(value) {
  if (value === null || typeof value !== 'object') return;
  assert.ok(Object.isFrozen(value));
  for (const child of Object.values(value)) {
    assertDeeplyFrozen(child);
  }
}

async function assertTokenizer(loadEncoder, profile) {
  const pending = loadEncoder(profile);
  assert.ok(pending instanceof Promise);
  const tokenize = await pending;
  assert.equal(typeof tokenize, 'function');
  await tokenize('');
  await tokenize('Hello, world!\n');
  await tokenize('café 你好 🌍');
  return tokenize;
}

test('importing the loader does not initiate a fetch', async (t) => {
  const { assertRequests } = await setup(t);
  await new Promise((resolve) => setImmediate(resolve));
  assertRequests();
});

test('getCatalog returns the complete deeply frozen catalog and caches it', async (t) => {
  const { getCatalog, data, assertRequests } = await setup(t);
  const catalog = await getCatalog();

  assert.ok(Array.isArray(catalog));
  assert.equal(catalog.length, 3);
  assert.deepEqual(catalog, data.catalog);
  assertDeeplyFrozen(catalog);

  for (const entry of catalog) {
    assert.match(entry.revision, /^[0-9a-fA-F]{40}$/);
    assert.match(entry.sha256, /^[0-9a-f]{64}$/);
    const bytes = data.files.get(entry.profile);
    assert.equal(entry.size, bytes.length);
    assert.equal(entry.sha256, digest(bytes));
    assert.equal(
      entry.rawSize,
      Buffer.byteLength(JSON.stringify(model(entry.profile)), 'utf8'),
    );
  }

  assert.throws(() => {
    catalog[0].profile = 'changed';
  }, TypeError);
  assert.throws(() => catalog.pop(), TypeError);

  const cached = await getCatalog();
  assert.deepEqual(cached, data.catalog);
  assertDeeplyFrozen(cached);
  assertRequests(catalogURL);
});

for (const { profile } of profiles) {
  test(`loadEncoder fetches only the catalog and requested ${profile} file`, async (t) => {
    const { loadEncoder, assertRequests } = await setup(t);
    await assertTokenizer(loadEncoder, profile);
    assertRequests(catalogURL, encoderURL(profile));
  });
}

test('reading the catalog does not fetch models and loading reuses the catalog', async (t) => {
  const { getCatalog, loadEncoder, assertRequests } = await setup(t);
  await getCatalog();
  assertRequests(catalogURL);

  await assertTokenizer(loadEncoder, 'qwen');
  assertRequests(catalogURL, encoderURL('qwen'));

  await assertTokenizer(loadEncoder, 'phi');
  assertRequests(catalogURL, encoderURL('qwen'), encoderURL('phi'));
});

for (const profile of ['unknown', '', '../qwen', 'QWEN', '__proto__', 'constructor']) {
  test(`loadEncoder rejects unknown profile ${JSON.stringify(profile)}`, async (t) => {
    const { getCatalog, loadEncoder, assertRequests } = await setup(t);
    await getCatalog();
    await assert.rejects(async () => loadEncoder(profile));
    assertRequests(catalogURL);
  });
}

const invalidCatalogs = [
  ['a non-array root', () => ({ profiles: [] })],
  ['an empty array', () => []],
  ['a missing profile', (catalog) => catalog.slice(0, 2)],
  ['an extra entry', (catalog) => [...catalog, { ...catalog[0] }]],
  [
    'duplicate profiles with three entries',
    (catalog) => [catalog[0], catalog[1], { ...catalog[0] }],
  ],
  [
    'an unrecognized profile',
    (catalog) => {
      catalog[2].profile = 'unknown';
      return catalog;
    },
  ],
  [
    'a null entry',
    (catalog) => {
      catalog[1] = null;
      return catalog;
    },
  ],
];

for (const [description, mutate] of invalidCatalogs) {
  test(`getCatalog rejects ${description}`, async (t) => {
    const data = fixture();
    data.catalog = mutate(data.catalog);
    const { getCatalog, assertRequests } = await setup(t, data);
    await assert.rejects(async () => getCatalog());
    assertRequests(catalogURL);
  });
}

for (const [field, values] of [
  ['revision', ['a'.repeat(39), 'a'.repeat(41), 'g'.repeat(40), '', null, 123]],
  [
    'sha256',
    ['a'.repeat(63), 'a'.repeat(65), 'g'.repeat(64), 'A'.repeat(64), '', null, 123],
  ],
  ['size', [0, -1, 1.5, '123', null, true, compressedLimit, compressedLimit + 1]],
  ['rawSize', [0, -1, 1.5, '123', null, true, rawLimit, rawLimit + 1]],
]) {
  for (const value of values) {
    test(`getCatalog rejects ${field} equal to ${JSON.stringify(value)}`, async (t) => {
      const data = fixture();
      data.catalog[1][field] = value;
      const { getCatalog, assertRequests } = await setup(t, data);
      await assert.rejects(async () => getCatalog());
      assertRequests(catalogURL);
    });
  }
}

for (const field of ['profile', 'repo', 'revision', 'license', 'size', 'sha256', 'rawSize']) {
  test(`getCatalog rejects a missing ${field}`, async (t) => {
    const data = fixture();
    delete data.catalog[0][field];
    const { getCatalog, assertRequests } = await setup(t, data);
    await assert.rejects(async () => getCatalog());
    assertRequests(catalogURL);
  });
}

for (const { profile } of profiles) {
  for (const field of ['repo', 'license']) {
    test(`getCatalog rejects the wrong ${field} for ${profile}`, async (t) => {
      const data = fixture();
      const entry = data.catalog.find((item) => item.profile === profile);
      entry[field] = profiles.find((item) => item[field] !== entry[field])[field];
      const { getCatalog, assertRequests } = await setup(t, data);
      await assert.rejects(async () => getCatalog());
      assertRequests(catalogURL);
    });
  }
}

for (const [field, limit] of [
  ['size', compressedLimit],
  ['rawSize', rawLimit],
]) {
  for (const value of [1, limit - 1]) {
    test(`getCatalog accepts the valid ${field} boundary ${value}`, async (t) => {
      const data = fixture();
      data.catalog[0][field] = value;
      const { getCatalog, assertRequests } = await setup(t, data);
      assert.deepEqual(await getCatalog(), data.catalog);
      assertRequests(catalogURL);
    });
  }
}

test('loadEncoder rejects an invalid catalog before fetching a model', async (t) => {
  const data = fixture();
  data.catalog[2].size = compressedLimit;
  const { loadEncoder, assertRequests } = await setup(t, data);
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL);
});

test('loadEncoder rejects a well-formed but incorrect gzip digest', async (t) => {
  const data = fixture();
  const entry = data.catalog[0];
  entry.sha256 = (entry.sha256[0] === '0' ? '1' : '0') + entry.sha256.slice(1);
  const { loadEncoder, assertRequests } = await setup(t, data);
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL, encoderURL('qwen'));
});

test('loadEncoder rejects a digest of the raw JSON instead of the gzip bytes', async (t) => {
  const data = fixture();
  const raw = Buffer.from(JSON.stringify(model()), 'utf8');
  data.catalog[0].sha256 = digest(raw);
  const { loadEncoder, assertRequests } = await setup(t, data);
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL, encoderURL('qwen'));
});

for (const field of ['size', 'rawSize']) {
  for (const delta of [-1, 1]) {
    test(`loadEncoder rejects a declared ${field} off by ${delta}`, async (t) => {
      const data = fixture();
      data.catalog[0][field] += delta;
      const { loadEncoder, assertRequests } = await setup(t, data);
      await assert.rejects(async () => loadEncoder('qwen'));
      assertRequests(catalogURL, encoderURL('qwen'));
    });
  }
}

test('loadEncoder checks raw UTF-8 byte length rather than JavaScript string length', async (t) => {
  const data = fixture();
  const json = JSON.stringify(model());
  assert.notEqual(json.length, Buffer.byteLength(json, 'utf8'));
  data.catalog[0].rawSize = json.length;
  const { loadEncoder, assertRequests } = await setup(t, data);
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL, encoderURL('qwen'));
});

test('loadEncoder rejects a mismatched model profile with valid integrity metadata', async (t) => {
  const data = fixture();
  const file = modelArtifact('phi');
  data.files.set('qwen', file.bytes);
  Object.assign(data.catalog[0], file.metadata);
  const { loadEncoder, assertRequests } = await setup(t, data);
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL, encoderURL('qwen'));
});

test('loadEncoder rejects invalid gzip with matching compressed length and digest', async (t) => {
  const data = fixture();
  const bytes = Buffer.from(data.files.get('qwen'));
  bytes[0] ^= 0xff;
  data.files.set('qwen', bytes);
  data.catalog[0].sha256 = digest(bytes);
  const { loadEncoder, assertRequests } = await setup(t, data);
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL, encoderURL('qwen'));
});

test('loadEncoder rejects malformed JSON with valid gzip integrity metadata', async (t) => {
  const data = fixture();
  const file = artifact(Buffer.from('{"version":1,', 'utf8'));
  data.files.set('qwen', file.bytes);
  Object.assign(data.catalog[0], file.metadata);
  const { loadEncoder, assertRequests } = await setup(t, data);
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL, encoderURL('qwen'));
});

for (const [description, fail] of [
  ['a network failure', () => { throw new TypeError('Synthetic network failure'); }],
  ['an HTTP failure', (data) => new Response(JSON.stringify(data.catalog), { status: 503 })],
  ['malformed JSON', () => new Response('[')],
  ['invalid catalog metadata', (data) => {
    const catalog = structuredClone(data.catalog);
    catalog[0].rawSize = 0;
    return jsonResponse(catalog);
  }],
]) {
  test(`getCatalog allows retry after ${description}`, async (t) => {
    const { getCatalog, data, routes, assertRequests } = await setup(t);
    routes.set(catalogURL, () => fail(data));
    await assert.rejects(async () => getCatalog());
    assertRequests(catalogURL);

    routes.set(catalogURL, () => jsonResponse(data.catalog));
    const catalog = await getCatalog();
    assert.deepEqual(catalog, data.catalog);
    assertDeeplyFrozen(catalog);
    await getCatalog();
    assertRequests(catalogURL, catalogURL);
  });
}

for (const [description, fail] of [
  ['a network failure', () => { throw new TypeError('Synthetic network failure'); }],
  ['an HTTP failure', (bytes) => new Response(bytes, { status: 503 })],
  ['a truncated response', (bytes) => gzipResponse(bytes.subarray(0, bytes.length - 1))],
  ['a digest mismatch', (bytes) => {
    const changed = Buffer.from(bytes);
    changed[4] ^= 1;
    return gzipResponse(changed);
  }],
]) {
  test(`loadEncoder allows retry after ${description}`, async (t) => {
    const { loadEncoder, data, routes, assertRequests } = await setup(t);
    const url = encoderURL('qwen');
    const bytes = data.files.get('qwen');
    routes.set(url, () => fail(bytes));
    await assert.rejects(async () => loadEncoder('qwen'));
    assertRequests(catalogURL, url);

    routes.set(url, () => gzipResponse(bytes));
    await assertTokenizer(loadEncoder, 'qwen');
    assertRequests(catalogURL, url, url);
  });
}

test('loadEncoder allows retry when the initial catalog request fails', async (t) => {
  const { loadEncoder, data, routes, assertRequests } = await setup(t);
  routes.set(catalogURL, () => new Response(null, { status: 503 }));
  await assert.rejects(async () => loadEncoder('qwen'));
  assertRequests(catalogURL);

  routes.set(catalogURL, () => jsonResponse(data.catalog));
  await assertTokenizer(loadEncoder, 'qwen');
  assertRequests(catalogURL, catalogURL, encoderURL('qwen'));
});

import { expandProfile } from './expand.mjs';
import { compile } from './bpe.mjs';

const MiB = 1024 * 1024;
const gzipLimit = 12 * MiB;
const rawLimit = 40 * MiB;
const catalogLimit = 64 * 1024;

const families = Object.freeze({
  qwen: Object.freeze({
    repo: 'Qwen/Qwen2.5-7B-Instruct',
    license: 'apache-2.0',
    file: './encoders/qwen.json.gz',
  }),
  phi: Object.freeze({
    repo: 'microsoft/phi-4',
    license: 'mit',
    file: './encoders/phi.json.gz',
  }),
  glimmer: Object.freeze({
    repo: 'meta-models/Muse-Glimmer-1.5-30B',
    license: 'apache-2.0',
    file: './encoders/glimmer.json.gz',
  }),
});

const encoders = new Map();
let catalogPromise;

function failure() {
  return new Error('Encoder unavailable');
}

function knownProfile(profile) {
  return typeof profile === 'string' && Object.hasOwn(families, profile);
}

function validSize(value, limit) {
  return Number.isSafeInteger(value) && value > 0 && value < limit;
}

async function fetchStream(file) {
  const response = await fetch(new URL(file, import.meta.url), {
    mode: 'same-origin',
    redirect: 'error',
    credentials: 'omit',
  });
  if (!response.ok || !response.body) throw failure();
  return response.body;
}

async function readBytes(stream, maximum, exact = false) {
  const reader = stream.getReader();
  try {
    const bytes = new Uint8Array(maximum);
    let length = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (!(value instanceof Uint8Array) || value.length > maximum - length) {
        throw failure();
      }
      bytes.set(value, length);
      length += value.length;
    }
    if (exact && length !== maximum) throw failure();
    return bytes.subarray(0, length);
  } catch {
    await reader.cancel().catch(() => {});
    throw failure();
  } finally {
    reader.releaseLock();
  }
}

function parseJSON(bytes) {
  return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
}

async function readCatalog() {
  const entries = parseJSON(await readBytes(
    await fetchStream('./encoders/index.json'), catalogLimit,
  ));
  if (!Array.isArray(entries) || entries.length !== 3) throw failure();

  const seen = new Set();
  return Object.freeze(entries.map(entry => {
    if (!entry || typeof entry !== 'object') throw failure();
    const { profile, repo, revision, license, size, sha256, rawSize } = entry;
    if (!knownProfile(profile) || seen.has(profile)) throw failure();
    const family = families[profile];
    if (
      repo !== family.repo || license !== family.license ||
      typeof revision !== 'string' || !/^[0-9a-f]{40}$/.test(revision) ||
      typeof sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(sha256) ||
      !validSize(size, gzipLimit) || !validSize(rawSize, rawLimit)
    ) throw failure();
    seen.add(profile);
    return Object.freeze({ profile, repo, revision, license, size, sha256, rawSize });
  }));
}

export function getCatalog() {
  return catalogPromise ??= readCatalog().catch(() => {
    catalogPromise = undefined;
    throw failure();
  });
}

async function readEncoder(profile) {
  const entry = (await getCatalog()).find(item => item.profile === profile);
  const compressed = await readBytes(
    await fetchStream(families[profile].file), entry.size, true,
  );
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', compressed));
  const hash = Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('');
  if (hash !== entry.sha256) throw failure();

  const stream = new Blob([compressed]).stream().pipeThrough(new DecompressionStream('gzip'));
  const model = expandProfile(parseJSON(await readBytes(stream, entry.rawSize, true)));
  if (model?.version !== 1 || model.profile !== profile) throw failure();
  const tokenize = compile(model);
  if (typeof tokenize !== 'function') throw failure();
  return text => {
    if (typeof text !== 'string' || text.length > 4096) throw failure();
    try {
      return tokenize(text);
    } catch {
      throw failure();
    }
  };
}

export function loadEncoder(profile) {
  if (!knownProfile(profile)) return Promise.reject(failure());
  if (!encoders.has(profile)) {
    encoders.set(profile, readEncoder(profile).catch(() => {
      encoders.delete(profile);
      throw failure();
    }));
  }
  return encoders.get(profile);
}

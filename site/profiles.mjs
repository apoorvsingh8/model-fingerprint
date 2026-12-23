import { readStrict } from './strict-json.mjs';
import { parseEvidence } from './compare.mjs';
import { compileLocal } from './local-tokenizer.mjs';

const schema = 'local-reference-v1';
const fields = ['schema', 'name', 'reference', 'source', 'repo', 'revision', 'sha256', 'values'];
const profileLimit = 64 * 1024;
const tokenizerLimit = 32 * 1024 * 1024;

function invalid() {
  throw new Error('Invalid profile data.');
}

function dataField(object, key) {
  const descriptor = Object.getOwnPropertyDescriptor(object, key);
  if (!descriptor || !Object.hasOwn(descriptor, 'value')) invalid();
  return descriptor.value;
}

function cleanName(value) {
  if (typeof value !== 'string' || /[\p{Cc}\p{Bidi_Control}\p{Cs}]/u.test(value)) invalid();
  const name = value.trim();
  if (name.length < 1 || name.length > 80) invalid();
  return name;
}

function snapshot(value, ref) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) invalid();
  if (Reflect.ownKeys(value).length !== fields.length) invalid();
  const profile = Object.fromEntries(fields.map(key => [key, dataField(value, key)]));
  if (profile.schema !== schema || typeof profile.reference !== 'string' ||
      profile.reference !== ref.version) invalid();
  profile.name = cleanName(profile.name);
  const { source, repo, revision, sha256, values } = profile;
  if (source === 'tokenizer') {
    if (typeof sha256 !== 'string' || sha256.length !== 64 || /[^0-9a-f]/.test(sha256)) invalid();
    if (repo !== null || revision !== null) {
      if (typeof repo !== 'string' || repo.length > 193 || !/^[A-Za-z0-9_-][A-Za-z0-9._-]*\/[A-Za-z0-9_-][A-Za-z0-9._-]*$/.test(repo) ||
          typeof revision !== 'string' || revision.length !== 40 || /[^0-9a-f]/.test(revision)) invalid();
    }
  } else if (source !== 'cli' || repo !== null || revision !== null || sha256 !== null) {
    invalid();
  }

  if (!Array.isArray(values) || values.length !== 120 || Reflect.ownKeys(values).length !== 121) invalid();
  let observed = false;
  const copy = [];
  for (let i = 0; i < 120; i++) {
    const delta = dataField(values, i);
    if (delta === null && source === 'cli') {
      copy.push(null);
    } else {
      if (!Number.isInteger(delta) || Math.abs(delta) > 1000000000) invalid();
      copy.push(delta === 0 ? 0 : delta);
      observed = true;
    }
  }
  if (!observed) invalid();
  profile.values = Object.freeze(copy);
  return Object.freeze(profile);
}

export function validateProfile(value, ref) {
  try {
    return snapshot(value, ref);
  } catch {
    invalid();
  }
}

export function parseProfile(text, ref) {
  try {
    if (typeof text !== 'string' || text.length > profileLimit ||
        new TextEncoder().encode(text).length > profileLimit) invalid();
    return snapshot(readStrict(text), ref);
  } catch {
    invalid();
  }
}

export function serializeProfile(value, ref) {
  return JSON.stringify(validateProfile(value, ref));
}

export function fromEvidence(name, text, ref) {
  try {
    if (typeof text !== 'string') invalid();
    const { set, counts } = parseEvidence(text, ref);
    if (!Number.isInteger(set) || set < 0 || set >= ref.sets.length ||
        !Array.isArray(counts) || counts.length !== 13) invalid();
    const indices = ref.sets[set];
    if (!Array.isArray(indices) || indices.length !== 12) invalid();
    const baseline = dataField(counts, 0);
    if (!Number.isSafeInteger(baseline) || baseline < 0) invalid();
    const values = Array(120).fill(null);
    for (let i = 0; i < indices.length; i++) {
      const index = indices[i];
      const count = dataField(counts, i + 1);
      if (!Number.isInteger(index) || index < 0 || index >= values.length) invalid();
      if (count === null) continue;
      if (!Number.isSafeInteger(count) || count < 0) invalid();
      const delta = count - baseline;
      if (values[index] !== null && values[index] !== delta) invalid();
      values[index] = delta;
    }
    return snapshot({ schema, name, reference: ref.version, source: 'cli',
      repo: null, revision: null, sha256: null, values }, ref);
  } catch {
    invalid();
  }
}

export async function fromTokenizer(name, bytes, ref, repo = null, revision = null) {
  try {
    if (!(bytes instanceof Uint8Array) || !ArrayBuffer.isView(bytes)) invalid();
    const typedArray = Object.getPrototypeOf(Uint8Array.prototype);
    const length = Object.getOwnPropertyDescriptor(typedArray, 'length').get.call(bytes);
    if (length < 1 || length > tokenizerLimit) invalid();
    const original = new Uint8Array(length);
    original.set(bytes);
    const { version: reference, prefix, suffix, probes } = ref;
    if (typeof prefix !== 'string' || typeof suffix !== 'string' ||
        !Array.isArray(probes) || probes.length !== 120) invalid();
    const digest = await crypto.subtle.digest('SHA-256', original);
    const sha256 = Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, '0')).join('');
    const tokenize = compileLocal(original);
    function count(input) {
      const tokens = tokenize(input);
      if (!Array.isArray(tokens)) invalid();
      return tokens.length;
    }
    const baseline = count(prefix + suffix);
    const values = [];
    for (let i = 0; i < 120; i++) {
      const probe = dataField(probes, i);
      if (typeof probe !== 'string') invalid();
      values.push(count(prefix + probe + suffix) - baseline);
    }
    return snapshot({ schema, name, reference, source: 'tokenizer', repo, revision, sha256, values }, ref);
  } catch {
    invalid();
  }
}

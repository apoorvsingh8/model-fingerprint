const MAX_KEY_LENGTH = 4096;
const MAX_VOCAB_LENGTH = 16 * 1024 * 1024;
const MAX_MERGE_VALUES = 3_000_000;
const BYTE_KEY = /^[\x21-\x7e\xa1-\xac\xae-\xff\u0100-\u0143]+$/u;

function requireArray(value, name, maxLength) {
  if (!Array.isArray(value) || value.length > maxLength) {
    throw new TypeError(`Invalid ${name} array`);
  }
  return value;
}

function item(array, index) {
  if (!Object.hasOwn(array, index)) {
    throw new TypeError(`Missing array entry at ${index}`);
  }
  return array[index];
}

function tuple(value, length, name) {
  requireArray(value, name, length);
  if (value.length !== length) throw new TypeError(`Invalid ${name} tuple`);
  return value;
}

function vocabId(value, size) {
  if (!Number.isInteger(value) || value < 0 || value >= size) {
    throw new RangeError("Vocabulary index out of bounds");
  }
  return value;
}

export function expandProfile(data) {
  if (data === null || typeof data !== "object" || data.version !== 2) {
    throw new TypeError("Expected a version 2 profile");
  }
  const { profile, size, seeds, merges, added } = data;
  if (profile !== "glimmer" && profile !== "phi" && profile !== "qwen") {
    throw new TypeError("Unknown profile");
  }
  if (!Number.isInteger(size) || size < 256 || size > 260000) {
    throw new RangeError("Invalid vocabulary size");
  }
  if (Object.hasOwn(data, "order") && data.order !== "dependency") {
    throw new TypeError("Unknown merge order");
  }
  const dependencyOrder = Object.hasOwn(data, "order");

  requireArray(seeds, "seeds", size);
  requireArray(merges, "merges", MAX_MERGE_VALUES);
  requireArray(added, "added", 260000);
  if (merges.length % 3 !== 0) throw new TypeError("Incomplete merge triple");

  const vocab = new Array(size).fill(null);
  const seedKeys = new Set();
  let totalLength = 0;
  let assigned = 0;

  function assign(id, key) {
    if (totalLength + key.length > MAX_VOCAB_LENGTH) {
      throw new RangeError("Vocabulary exceeds total length limit");
    }
    vocab[id] = key;
    totalLength += key.length;
    assigned++;
  }

  for (let i = 0; i < seeds.length; i++) {
    const seed = tuple(item(seeds, i), 2, "seed");
    const id = vocabId(item(seed, 0), size);
    const key = item(seed, 1);
    if (typeof key !== "string" || key.length > MAX_KEY_LENGTH || !BYTE_KEY.test(key)) {
      throw new TypeError("Invalid seed key");
    }
    if (vocab[id] !== null || seedKeys.has(key)) throw new TypeError("Duplicate seed");
    seedKeys.add(key);
    assign(id, key);
  }

  function applyMerge(left, right, target) {
    const a = vocab[left];
    const b = vocab[right];
    if (a === null || b === null) throw new TypeError("Unresolved merge input");
    if (a.length + b.length > MAX_KEY_LENGTH) throw new RangeError("Merge key too long");

    const key = a + b;
    if (vocab[target] === null) assign(target, key);
    else if (vocab[target] !== key) throw new TypeError("Conflicting merge target");
  }

  const expandedMerges = new Array(merges.length);
  const firstProducer = dependencyOrder ? new Int32Array(size).fill(-1) : null;
  for (let i = 0; i < merges.length; i += 3) {
    const left = vocabId(item(merges, i), size);
    const right = vocabId(item(merges, i + 1), size);
    const target = vocabId(item(merges, i + 2), size);
    expandedMerges[i] = left;
    expandedMerges[i + 1] = right;
    expandedMerges[i + 2] = target;

    if (dependencyOrder) {
      if (vocab[target] !== null) throw new TypeError("Merge target is a seed");
      if (firstProducer[target] === -1) firstProducer[target] = i;
    } else {
      applyMerge(left, right, target);
    }
  }

  if (dependencyOrder) {
    const active = new Uint8Array(size);
    const stack = [];
    for (let root = 0; root < size; root++) {
      if (vocab[root] !== null) continue;
      stack.push(root);
      active[root] = 1;
      while (stack.length > 0) {
        const target = stack[stack.length - 1];
        const i = firstProducer[target];
        if (i === -1) throw new TypeError("Unresolved vocabulary entry");
        const left = expandedMerges[i];
        const right = expandedMerges[i + 1];
        if (vocab[left] === null || vocab[right] === null) {
          const input = vocab[left] === null ? left : right;
          if (active[input]) throw new TypeError("Cyclic merge dependency");
          active[input] = 1;
          stack.push(input);
        } else {
          applyMerge(left, right, target);
          active[target] = 0;
          stack.pop();
        }
      }
    }

    for (let i = 0; i < expandedMerges.length; i += 3) {
      const target = expandedMerges[i + 2];
      if (firstProducer[target] !== i) {
        applyMerge(expandedMerges[i], expandedMerges[i + 1], target);
      }
    }
  }
  if (assigned !== size) throw new TypeError("Unresolved vocabulary entries");

  const expandedAdded = [];
  for (let i = 0; i < added.length; i++) {
    const entry = tuple(item(added, i), 4, "added");
    const literal = item(entry, 0);
    const id = item(entry, 1);
    const lstrip = item(entry, 2);
    const rstrip = item(entry, 3);
    if (typeof literal !== "string" || literal.length === 0 ||
        !Number.isSafeInteger(id) || id < 0 ||
        typeof lstrip !== "boolean" || typeof rstrip !== "boolean") {
      throw new TypeError("Invalid added token");
    }
    expandedAdded.push([literal, id, lstrip, rstrip]);
  }

  return { version: 1, profile, vocab, merges: expandedMerges, added: expandedAdded };
}

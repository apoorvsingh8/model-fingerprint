const WORDS = {
  qwen: /'(?:[sS]|[tT]|[rR][eE]|[vV][eE]|[mM]|[lL][lL]|[dD])|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}| ?[^\p{White_Space}\p{L}\p{N}]+[\r\n]*|\p{White_Space}*[\r\n]+|\p{White_Space}+(?![^\p{White_Space}])|\p{White_Space}+/gu,
  phi: /'(?:[sS]|[tT]|[rR][eE]|[vV][eE]|[mM]|[lL][lL]|[dD])|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\p{White_Space}\p{L}\p{N}]+[\r\n]*|\p{White_Space}*[\r\n]+|\p{White_Space}+(?![^\p{White_Space}])|\p{White_Space}+/gu,
  glimmer: /[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?:'(?:[sS]|[tT]|[rR][eE]|[vV][eE]|[mM]|[lL][lL]|[dD]))?|[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?:'(?:[sS]|[tT]|[rR][eE]|[vV][eE]|[mM]|[lL][lL]|[dD]))?|\p{N}{1,3}| ?[^\p{White_Space}\p{L}\p{N}]+[\r\n/]*|\p{White_Space}*[\r\n]+|\p{White_Space}+(?![^\p{White_Space}])|\p{White_Space}+/gu
};

const encoder = new TextEncoder();
const whitespace = /\p{White_Space}/u;
const alphabet = [];
const byteOf = new Map();
let extension = 256;
for (let b = 0; b < 256; b++) {
  const visible = (b >= 33 && b <= 126) || (b >= 161 && b <= 172) || b >= 174;
  const symbol = String.fromCharCode(visible ? b : extension++);
  alphabet.push(symbol);
  byteOf.set(symbol, b);
}

function requireValue(condition, message) {
  if (!condition) throw new TypeError(message);
}

function wellFormed(text) {
  return !/[\uD800-\uDFFF]/u.test(text);
}

// Heap entries contain a merge rank and its original left byte offset.
function earlier(a, b) {
  return a.rank < b.rank || (a.rank === b.rank && a.left < b.left);
}

function push(heap, entry) {
  let i = heap.length;
  heap.push(entry);
  while (i > 0) {
    const parent = (i - 1) >> 1;
    if (!earlier(entry, heap[parent])) break;
    heap[i] = heap[parent];
    i = parent;
  }
  heap[i] = entry;
}

function pop(heap) {
  const first = heap[0];
  const last = heap.pop();
  if (heap.length) {
    let i = 0;
    while (2 * i + 1 < heap.length) {
      let child = 2 * i + 1;
      if (child + 1 < heap.length && earlier(heap[child + 1], heap[child])) child++;
      if (!earlier(heap[child], last)) break;
      heap[i] = heap[child];
      i = child;
    }
    heap[i] = last;
  }
  return first;
}

export function compile(model) {
  requireValue(model && model.version === 1, "Expected tokenizer model version 1");
  const { profile, vocab, merges, added } = model;
  requireValue(typeof profile === "string" && Object.hasOwn(WORDS, profile), "Unknown profile");
  requireValue(Array.isArray(vocab) && vocab.length >= 256 && vocab.length <= 260000,
    "Invalid vocabulary size");
  requireValue(Array.isArray(merges) && merges.length % 3 === 0 && merges.length <= 1500000,
    "Invalid merge table");
  requireValue(Array.isArray(added), "Invalid added token table");

  const size = vocab.length;
  const ids = new Map();
  for (let id = 0; id < size; id++) {
    const key = vocab[id];
    requireValue(typeof key === "string" && key.length > 0 && !ids.has(key),
      "Invalid or duplicate vocabulary key");
    for (const symbol of key) requireValue(byteOf.has(symbol), "Invalid byte alphabet symbol");
    ids.set(key, id);
  }

  const byteIds = alphabet.map(symbol => {
    requireValue(ids.has(symbol), "Missing single-byte token");
    return ids.get(symbol);
  });

  const ranks = new Map();
  const targets = new Int32Array(merges.length / 3);
  const baseId = id => Number.isInteger(id) && id >= 0 && id < size;
  for (let offset = 0; offset < merges.length; offset += 3) {
    const left = merges[offset];
    const right = merges[offset + 1];
    const target = merges[offset + 2];
    requireValue(baseId(left) && baseId(right) && baseId(target), "Invalid merge ID");
    requireValue(vocab[left] + vocab[right] === vocab[target], "Merge target mismatch");
    const pair = left * size + right;
    requireValue(!ranks.has(pair), "Duplicate merge pair");
    ranks.set(pair, offset / 3);
    targets[offset / 3] = target;
  }

  const trie = new Map();
  const addedIds = new Set();
  const literals = new Set();
  for (const row of added) {
    requireValue(Array.isArray(row) && row.length === 4, "Invalid added token row");
    const [literal, id, lstrip, rstrip] = row;
    requireValue(typeof literal === "string" && literal.length > 0 && wellFormed(literal),
      "Invalid added literal");
    requireValue(Number.isSafeInteger(id) && id >= 0 && !addedIds.has(id),
      "Invalid or duplicate added token ID");
    requireValue(typeof lstrip === "boolean" && typeof rstrip === "boolean",
      "Invalid added token whitespace flags");
    requireValue(!literals.has(literal), "Duplicate added literal");
    literals.add(literal);
    addedIds.add(id);
    if (literal.length > 4096) continue;
    let node = trie;
    for (let i = 0; i < literal.length; i++) {
      const unit = literal.charCodeAt(i);
      if (!node.has(unit)) node.set(unit, new Map());
      node = node.get(unit);
    }
    node.set(-1, { id, lstrip: profile === "phi" && lstrip, rstrip: profile === "phi" && rstrip });
  }

  function encodePiece(piece, output) {
    const bytes = encoder.encode(piece);
    if (profile === "glimmer") {
      const key = Array.from(bytes, b => alphabet[b]).join("");
      const id = ids.get(key);
      if (id !== undefined) {
        output.push({ id, bytes: Array.from(bytes), added: false });
        return;
      }
    }

    const n = bytes.length;
    const token = Int32Array.from(bytes, b => byteIds[b]);
    const next = new Int32Array(n);
    const prev = new Int32Array(n);
    const heap = [];

    function schedule(left) {
      if (left < 0 || next[left] >= n) return;
      const right = next[left];
      const pair = token[left] * size + token[right];
      const rank = ranks.get(pair);
      if (rank !== undefined) push(heap, { left, right, pair, rank });
    }

    for (let i = 0; i < n; i++) {
      next[i] = i + 1;
      prev[i] = i - 1;
      schedule(i);
    }
    while (heap.length) {
      const { left, right, pair, rank } = pop(heap);
      if (next[left] !== right || token[left] * size + token[right] !== pair) continue;
      token[left] = targets[rank];
      next[left] = next[right];
      next[right] = -1;
      if (next[left] < n) prev[next[left]] = left;
      schedule(prev[left]);
      schedule(left);
    }
    for (let i = 0; i < n; i = next[i]) {
      output.push({ id: token[i], bytes: Array.from(bytes.subarray(i, next[i])), added: false });
    }
  }

  function encodeSegment(segment, output) {
    if (profile === "qwen") segment = segment.normalize("NFC");
    for (const match of segment.matchAll(WORDS[profile])) encodePiece(match[0], output);
  }

  return function tokenize(text) {
    requireValue(typeof text === "string" && text.length <= 4096 && wellFormed(text),
      "Expected Unicode text of at most 4096 UTF-16 units");
    const output = [];
    let segmentStart = 0;
    let position = 0;
    while (position < text.length && trie.size) {
      let node = trie;
      let end = position;
      let match;
      for (let i = position; i < text.length; i++) {
        node = node.get(text.charCodeAt(i));
        if (!node) break;
        if (node.has(-1)) {
          match = node.get(-1);
          end = i + 1;
        }
      }
      if (!match) {
        position += text.codePointAt(position) > 0xffff ? 2 : 1;
        continue;
      }
      let start = position;
      if (match.lstrip) {
        while (start > segmentStart && whitespace.test(text[start - 1])) start--;
      }
      if (match.rstrip) {
        while (end < text.length && whitespace.test(text[end])) end++;
      }
      encodeSegment(text.slice(segmentStart, start), output);
      output.push({ id: match.id, bytes: Array.from(encoder.encode(text.slice(start, end))), added: true });
      position = segmentStart = end;
    }
    encodeSegment(text.slice(segmentStart), output);
    return output;
  };
}

const byteCeiling = 32 * 1024 * 1024;
const valueCeiling = 2_000_000;

function invalid() {
  throw new SyntaxError("Invalid strict JSON");
}

function checkSize(text, limit) {
  if (!Number.isSafeInteger(limit) || limit < 0 || limit > byteCeiling) {
    throw new RangeError("Invalid byte limit");
  }
  let bytes = text.length;
  if (bytes > limit) throw new RangeError("JSON exceeds byte limit");
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (c < 0x80) continue;
    if (c < 0x800) {
      bytes++;
    } else {
      bytes += 2;
      if (c >= 0xd800 && c <= 0xdbff) {
        const low = text.charCodeAt(i + 1);
        if (low >= 0xdc00 && low <= 0xdfff) i++;
      }
    }
    if (bytes > limit) throw new RangeError("JSON exceeds byte limit");
  }
}

function checkString(value) {
  for (let i = 0; i < value.length; i++) {
    const c = value.charCodeAt(i);
    if (c < 0xd800 || c > 0xdfff) continue;
    const low = value.charCodeAt(++i);
    if (c > 0xdbff || !(low >= 0xdc00 && low <= 0xdfff)) invalid();
  }
  return value;
}

export function readStrict(text, maxBytes = 65536) {
  if (typeof text !== "string") throw new TypeError("Expected a string");
  checkSize(text, maxBytes);

  let pos = 0;
  let count = 0;
  const stack = [];
  const number = /-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/y;

  function skipSpace() {
    while (pos < text.length) {
      const c = text.charCodeAt(pos);
      if (c !== 32 && c !== 9 && c !== 10 && c !== 13) break;
      pos++;
    }
  }

  function string() {
    const start = ++pos;
    let escaped = false;
    while (pos < text.length) {
      const c = text.charCodeAt(pos++);
      if (c === 34) {
        const value = escaped
          ? JSON.parse(text.slice(start - 1, pos))
          : text.slice(start, pos - 1);
        return checkString(value);
      }
      if (c < 32) invalid();
      if (c === 92) {
        escaped = true;
        pos++;
      }
    }
    invalid();
  }

  function value() {
    if (++count > valueCeiling) throw new RangeError("Too many JSON values");
    const c = text[pos];
    if (c === "[" || c === "{") {
      if (stack.length >= 32) throw new RangeError("JSON nesting exceeds 32");
      pos++;
      const array = c === "[";
      const data = array ? [] : Object.create(null);
      stack.push({ data, array, first: true });
      return data;
    }
    if (c === '"') return string();
    if (c === "t" && text.startsWith("true", pos)) {
      pos += 4;
      return true;
    }
    if (c === "f" && text.startsWith("false", pos)) {
      pos += 5;
      return false;
    }
    if (c === "n" && text.startsWith("null", pos)) {
      pos += 4;
      return null;
    }
    number.lastIndex = pos;
    const match = number.exec(text);
    if (!match) invalid();
    pos = number.lastIndex;
    const n = Number(match[0]);
    if (!Number.isFinite(n) || (Number.isInteger(n) && !Number.isSafeInteger(n))) {
      invalid();
    }
    return n;
  }

  skipSpace();
  const root = value();
  while (stack.length) {
    const frame = stack[stack.length - 1];
    skipSpace();
    if (text[pos] === (frame.array ? "]" : "}")) {
      pos++;
      stack.pop();
      continue;
    }
    if (!frame.first) {
      if (text[pos++] !== ",") invalid();
      skipSpace();
    }
    frame.first = false;
    if (frame.array) {
      frame.data.push(value());
    } else {
      if (text[pos] !== '"') invalid();
      const key = string();
      if (Object.hasOwn(frame.data, key)) invalid();
      skipSpace();
      if (text[pos++] !== ":") invalid();
      skipSpace();
      frame.data[key] = value();
    }
  }
  skipSpace();
  if (pos !== text.length) invalid();
  return root;
}

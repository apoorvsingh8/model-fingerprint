const SLOTS = 12;
const THRESHOLD = 9;
const LIMIT = 1_000_000_000;

function requireObject(value, label) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new TypeError(`${label} must be an object`);
  }
}

function requireArray(value, label) {
  if (!Array.isArray(value)) throw new TypeError(`${label} must be an array`);
  for (let i = 0; i < value.length; i++) {
    if (!Object.hasOwn(value, i)) throw new TypeError(`${label} must be dense`);
  }
}

function requireInteger(value, min, max, label) {
  if (!Number.isSafeInteger(value) || value < min || value > max) {
    throw new RangeError(`Invalid ${label}`);
  }
}

function validateReference(ref, index) {
  requireObject(ref, 'ref');
  requireArray(ref.groups, 'groups');
  requireArray(ref.sets, 'sets');
  requireInteger(index, 0, ref.sets.length - 1, 'set index');
  if (ref.groups.length < 2) throw new RangeError('At least two groups are required');

  const names = new Set();
  let commonLength = Infinity;
  for (const group of ref.groups) {
    requireObject(group, 'group');
    if (typeof group.name !== 'string' || group.name.length === 0 || names.has(group.name)) {
      throw new TypeError('Group names must be unique nonempty strings');
    }
    names.add(group.name);
    requireArray(group.values, 'values');
    for (const delta of group.values) requireInteger(delta, -LIMIT, LIMIT, 'reference delta');
    commonLength = Math.min(commonLength, group.values.length);
  }

  for (const probes of ref.sets) {
    requireArray(probes, 'probe set');
    if (probes.length !== SLOTS) throw new RangeError('Expected twelve probes per set');
    for (const probe of probes) requireInteger(probe, 0, commonLength - 1, 'probe index');
    if (new Set(probes).size !== SLOTS) throw new RangeError('Duplicate probe in set');
  }
}

function chooseSlot(groups, probes, observed) {
  let bestSlot = null;
  let bestCost = null;
  for (let slot = 0; slot < SLOTS; slot++) {
    if (observed.has(slot)) continue;
    const buckets = new Map();
    for (const group of groups) {
      const delta = group.values[probes[slot]];
      buckets.set(delta, (buckets.get(delta) ?? 0) + 1);
    }

    // For N viable groups, entropy is log2(N) - log2(product(n^n))/N.
    // Compare integer products so even different histograms tie exactly.
    let cost = 1n;
    for (const n of buckets.values()) cost *= BigInt(n) ** BigInt(n);
    if (bestCost === null || cost < bestCost) {
      bestCost = cost;
      bestSlot = slot;
    }
  }
  return bestSlot;
}

export function plan(ref, index, base, observations) {
  validateReference(ref, index);
  requireInteger(base, 0, LIMIT, 'base');
  requireArray(observations, 'observations');

  const observed = new Map();
  for (const observation of observations) {
    requireObject(observation, 'observation');
    const { slot, count } = observation;
    requireInteger(slot, 0, SLOTS - 1, 'slot');
    requireInteger(count, 0, LIMIT, 'count');
    if (observed.has(slot)) throw new RangeError('Duplicate observed slot');
    observed.set(slot, count - base);
  }

  const probes = ref.sets[index];
  const remaining = SLOTS - observed.size;
  const rows = ref.groups.map(({ name, values }) => {
    let exact = 0;
    let error = 0;
    for (const [slot, delta] of observed) {
      const difference = Math.abs(values[probes[slot]] - delta);
      if (difference === 0) exact++;
      error += difference;
    }
    // Each unobserved slot can add at most one exact match.
    return { name, exact, error, upper: exact + remaining };
  });

  // Stable sorting preserves reference order on exact and error ties.
  rows.sort((a, b) => b.exact - a.exact || a.error - b.error);
  const result = (status, slot = null, group = null) => ({
    status, slot, group, requests: observations.length + 1, rows
  });

  const leader = rows[0];
  if (leader.upper < THRESHOLD) return result('unknown');
  if (remaining === 0) return result('matched', null, leader.name);

  // The runner-up has the largest upper bound among all rivals.
  if (leader.exact >= THRESHOLD && leader.exact > rows[1].upper) {
    return result('matched', null, leader.name);
  }

  const cutoff = Math.max(THRESHOLD, leader.exact);
  const eligible = new Set(rows.filter(row => row.upper >= cutoff).map(row => row.name));
  const groups = ref.groups.filter(group => eligible.has(group.name));
  return result('next', chooseSlot(groups, probes, observed));
}

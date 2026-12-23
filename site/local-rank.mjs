import { validateProfile } from './profiles.mjs';

const probeCount = 120;
const setSize = 12;

function requireValid(condition) {
  if (!condition) throw new TypeError('Invalid local ranking input.');
}

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function arrayMatches(value, length, predicate) {
  if (!Array.isArray(value) || value.length !== length) return false;
  for (let i = 0; i < length; i++) {
    if (!Object.hasOwn(value, i) || !predicate(value[i])) return false;
  }
  return true;
}

export function localRanking(ref, set, counts, profiles) {
  requireValid(isRecord(ref) && typeof ref.version === 'string' &&
    typeof ref.prefix === 'string' && typeof ref.suffix === 'string' &&
    arrayMatches(ref.probes, probeCount, probe => typeof probe === 'string') &&
    arrayMatches(ref.sets, 50, indices => arrayMatches(indices, setSize, index =>
      Number.isInteger(index) && index >= 0 && index < probeCount
    )) && Array.isArray(ref.groups) &&
    arrayMatches(ref.groups, ref.groups.length, group =>
      isRecord(group) && typeof group.name === 'string' &&
      Array.isArray(group.models) && Array.isArray(group.values)
    ));

  requireValid(Number.isInteger(set) && set >= 0 && set < ref.sets.length &&
    arrayMatches(counts, setSize + 1, count =>
      count === null || (Number.isSafeInteger(count) && count >= 0)
    ) && Array.isArray(profiles) &&
    arrayMatches(profiles, profiles.length, () => true));

  const baseline = counts[0];
  const observed = counts.slice(1).filter(count => count !== null).length;
  const rows = profiles.map(profile => {
    const { name, source, values } = validateProfile(profile, ref);
    let compared = 0;
    let exact = 0;
    let error = 0;

    for (let slot = 0; slot < setSize; slot++) {
      const count = counts[slot + 1];
      const expected = values[ref.sets[set][slot]];
      if (baseline === null || count === null || expected === null) continue;
      const difference = count - baseline - expected;
      compared++;
      if (difference === 0) exact++;
      error += Math.abs(difference);
      requireValid(Number.isSafeInteger(error));
    }

    return { name, source, observed, compared, exact, error,
      complete: observed > 0 && compared === observed };
  });

  return rows.sort((a, b) =>
    Number(b.complete) - Number(a.complete) ||
    b.compared - a.compared ||
    b.exact - a.exact ||
    a.error - b.error ||
    (a.name < b.name ? -1 : a.name > b.name ? 1 : 0)
  );
}

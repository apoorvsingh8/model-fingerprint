const isRecord = value =>
  value !== null && typeof value === "object" && !Array.isArray(value);

const isCount = value => Number.isSafeInteger(value) && value >= 0;
const isHash = value =>
  typeof value === "string" && value.length === 64 && /^[0-9a-f]+$/.test(value);

function listOf(value, length, test) {
  if (!Array.isArray(value) || value.length !== length) return false;
  for (let i = 0; i < length; i++) {
    if (!Object.hasOwn(value, i) || !test(value[i], i)) return false;
  }
  return true;
}

function validMember(member, markerCount) {
  if (!isRecord(member)) return false;
  if (member.encoder_status === "available") {
    return listOf(member.selected_deltas, markerCount, pair =>
      listOf(pair, 2, Number.isSafeInteger)
    );
  }
  return ["asset_missing", "asset_unlisted", "runtime_unavailable", "encoder_load_failed",
    "measurement_failed"].includes(member.encoder_status) &&
    (member.selected_deltas == null ||
      listOf(member.selected_deltas, markerCount, value => value === null));
}

function validSample(sample) {
  return isRecord(sample) &&
    (sample.base === null || isCount(sample.base)) &&
    (sample.control === null || isCount(sample.control)) &&
    (sample.probe === null || sample.probe === "rejected" || isCount(sample.probe));
}

function stable([first, second]) {
  return isCount(first.base) && first.base === second.base &&
    isCount(first.control) && first.control === second.control &&
    first.probe !== null && first.probe === second.probe;
}

function measure({ hash, carriers }, index, available) {
  const row = { hash, status: "inconclusive", deltas: null };
  if (!carriers.every(stable)) return row;

  const samples = carriers.map(([first]) => first);
  if (samples.every(sample => sample.probe === "rejected")) {
    row.status = "rejected";
    return row;
  }
  if (samples.some(sample => sample.probe === "rejected")) return row;

  row.deltas = samples.map(sample => sample.probe - sample.base);
  const equalsControl = samples.map(sample => sample.probe === sample.control);
  if (equalsControl.every(Boolean)) {
    row.status = "neutralized";
  } else if (!equalsControl.some(Boolean) &&
    available.some(member => matches(member, index, row.deltas))) {
    row.status = "observable";
  }
  return row;
}

function matches(member, index, deltas) {
  const expected = member.selected_deltas[index];
  return expected[0] === deltas[0] && expected[1] === deltas[1];
}

export function validPanel(group, allowEmpty = false) {
  if (!isRecord(group)) return false;
  const { selected_count: count, selected_marker_hashes: hashes } = group;
  return isCount(count) && count <= 8 && (allowEmpty || count > 0) &&
    listOf(hashes, count, isHash) && new Set(hashes).size === count;
}

export function classify(group, observations) {
  const invalid = { rows: [], candidates: [], decision: "inconclusive" };
  if (!validPanel(group, true)) return invalid;
  const { members, selected_count: count, selected_marker_hashes: hashes } = group;
  if (!Array.isArray(members) || members.length < 2 ||
      !listOf(members, members.length, member => validMember(member, count))) {
    return invalid;
  }

  if (!listOf(observations, count, (observation, index) =>
    isRecord(observation) && observation.hash === hashes[index] &&
    listOf(observation.carriers, 2, repeats => listOf(repeats, 2, validSample))
  )) return invalid;

  const available = members.filter(member => member.encoder_status === "available");
  const rows = observations.map((observation, index) => measure(observation, index, available));
  const evidence = rows.map((row, index) => ({ row, index }))
    .filter(({ row }) => row.status === "observable");
  const candidates = members.map((_, index) => index).filter(index =>
    members[index].encoder_status !== "available" ||
    evidence.every(({ row, index: marker }) => matches(members[index], marker, row.deltas))
  );

  let decision = "inconclusive";
  if (evidence.length > 0) {
    if (!candidates.some(index => members[index].encoder_status === "available")) {
      decision = "conflict";
    } else if (available.length === members.length) {
      // Require a two-carrier witness against every alternative.
      const covered = available.every((member, i) => candidates.includes(i) ||
        evidence.some(({ row, index }) =>
          member.selected_deltas[index].every((value, k) => value !== row.deltas[k])));
      if (covered) decision = candidates.length === 1 ? "unique" : "ambiguous";
    }
  }
  return { rows, candidates, decision };
}

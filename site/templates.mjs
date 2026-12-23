const probes = ["user", "system", "multi", "prefill", "tools"];
const observedFields = [...probes, "repeat"];

function validateObserved(observed) {
  if (!Array.isArray(observed) || observed.length !== 2) {
    throw new TypeError("Invalid observed variants");
  }

  for (const variant of observed) {
    if (variant === null || typeof variant !== "object" || Array.isArray(variant)) {
      throw new TypeError("Invalid observed variant");
    }
    if (Reflect.ownKeys(variant).length !== observedFields.length) {
      throw new TypeError("Invalid observed fields");
    }
    for (const field of observedFields) {
      if (!Object.hasOwn(variant, field)) {
        throw new TypeError("Invalid observed fields");
      }
      const value = variant[field];
      if (value !== null && (!Number.isSafeInteger(value) || value < 0 || value > 1e9)) {
        throw new TypeError("Invalid observed count");
      }
    }
  }
}

function compareCandidate(candidate, observed) {
  const row = {
    repo: candidate.repo,
    state: "insufficient",
    offset: null,
    compared: 0,
    conflicts: [],
  };
  if (candidate.status !== "ready") return row;

  let offset = null;
  for (let i = 0; i < observed.length; i++) {
    const user = candidate.variants[i]?.user;
    if (user?.status === "ok" && Number.isInteger(user.count)) {
      offset = observed[i].user - user.count;
      break;
    }
  }

  let missing = false;
  for (let i = 0; i < observed.length; i++) {
    for (const probe of probes) {
      const value = observed[i][probe];
      if (value === null) continue;

      const reference = candidate.variants[i]?.[probe];
      if (reference?.status !== "ok" || !Number.isInteger(reference.count)) {
        missing = true;
        continue;
      }

      row.compared++;
      if (offset !== null && value - reference.count !== offset) {
        row.conflicts.push(`${i}:${probe}`);
      }
    }
  }

  if (row.conflicts.length > 0) {
    row.state = "conflict";
  } else if (!missing) {
    row.state = "compatible";
    row.offset = offset;
  }
  return row;
}

export function compareTemplates(catalog, observed) {
  validateObserved(observed);
  if (!Array.isArray(catalog) || catalog.length === 0) {
    throw new TypeError("Invalid template catalog");
  }

  const names = new Set();
  for (const candidate of catalog) {
    const repo = candidate?.repo;
    if (typeof repo !== "string" || repo.trim() === "" || names.has(repo)) {
      throw new TypeError("Invalid repository name");
    }
    names.add(repo);
  }

  if (observed.some(v => v.user !== null && v.repeat !== null && v.user !== v.repeat)) {
    return { status: "unstable", matches: [], rows: [] };
  }

  const shared = probes.filter(probe =>
    probe !== "user" && observed.every(v => v[probe] !== null)
  );
  if (shared.length < 2 || observed.some(v => v.user === null || v.repeat === null)) {
    return { status: "insufficient", matches: [], rows: [] };
  }

  const rows = catalog.map(candidate => compareCandidate(candidate, observed));
  const matches = rows.filter(row => row.state === "compatible").map(row => row.repo);
  let status = "insufficient";
  if (matches.length === 1) status = "unique";
  else if (matches.length > 1) status = "tie";
  else if (rows.every(row => row.state === "conflict")) status = "none";
  return { status, matches, rows };
}

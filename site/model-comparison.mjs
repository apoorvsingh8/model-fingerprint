function invalid(message) {
  throw new TypeError(message);
}

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function list(value, name) {
  if (!Array.isArray(value)) invalid(`Expected an array for ${name}`);
  return value;
}

function nameOf(value, field) {
  if (typeof value !== "string" || !value.trim()) invalid(`Invalid ${field}`);
  return value;
}

function nullableString(value, field) {
  if (value !== null && typeof value !== "string") invalid(`Invalid ${field}`);
}

function count(value, field) {
  if (!Number.isSafeInteger(value) || value < 0) invalid(`Invalid ${field}`);
  return value;
}

function indexLineage(lineage) {
  const byRepo = new Map();
  for (const [index, row] of list(lineage, "lineage").entries()) {
    if (!isRecord(row)) invalid("Invalid lineage row");
    const repo = nameOf(row.repo, "lineage repo");
    if (byRepo.has(repo)) invalid(`Duplicate lineage repo ${repo}`);
    nullableString(row.revision, "revision");
    nullableString(row.relation, "relation");
    if (row.parents !== null) {
      const seen = new Set();
      for (const parent of list(row.parents, "parents")) {
        nameOf(parent, "parent repo");
        if (seen.has(parent)) invalid(`Duplicate parent of ${repo}`);
        seen.add(parent);
      }
    }
    byRepo.set(repo, { row, index });
  }
  return byRepo;
}

function select(byRepo, repo) {
  if (!byRepo.has(repo)) invalid(`Unknown repo ${repo}`);
  return byRepo.get(repo);
}

function compareVocabulary(vocabulary, lineage, left, right) {
  if (!isRecord(vocabulary)) invalid("Invalid vocabulary");
  const sources = list(vocabulary.sources, "vocabulary sources");
  if (sources.length !== lineage.length) invalid("Misaligned vocabulary sources");
  for (const [index, source] of sources.entries()) {
    if (source === null) continue;
    if (!isRecord(source) || source.repo !== lineage[index].repo) {
      invalid("Misaligned vocabulary source");
    }
    count(source.size, "source size");
    count(source.added, "added tokens");
  }

  const seen = new Set();
  let result = null;
  for (const pair of list(vocabulary.pairs, "vocabulary pairs")) {
    if (!Array.isArray(pair) || pair.length !== 6) invalid("Invalid vocabulary pair");
    const [i, j, shared, union, sameId, sharedAdded] = pair;
    count(i, "first pair index");
    count(j, "second pair index");
    if (i >= j || j >= sources.length || !sources[i] || !sources[j]) {
      invalid("Invalid vocabulary pair indices or coverage");
    }
    const key = `${i},${j}`;
    if (seen.has(key)) invalid("Duplicate vocabulary pair");
    seen.add(key);
    count(shared, "shared tokens");
    count(union, "union");
    count(sameId, "same-ID tokens");
    count(sharedAdded, "shared added tokens");
    const a = sources[i];
    const b = sources[j];
    if (shared > Math.min(a.size, b.size) || union !== a.size - shared + b.size ||
        sameId > shared || sharedAdded > Math.min(a.added, b.added)) {
      invalid("Inconsistent vocabulary counts");
    }
    if (i === Math.min(left, right) && j === Math.max(left, right)) {
      result = {
        leftSize: sources[left].size,
        rightSize: sources[right].size,
        leftAdded: sources[left].added,
        rightAdded: sources[right].added,
        shared, union, sameId, sharedAdded
      };
    }
  }
  return result;
}

function compareProbes(reference, leftRepo, rightRepo) {
  if (!isRecord(reference)) invalid("Invalid reference");
  const probes = list(reference.probes, "reference probes");
  for (const probe of probes) {
    if (typeof probe !== "string") invalid("Invalid probe");
  }
  const byRepo = new Map();
  for (const group of list(reference.groups, "reference groups")) {
    if (!isRecord(group)) invalid("Invalid probe group");
    const values = list(group.values, "probe values");
    if (values.length !== probes.length) invalid("Misaligned probe values");
    for (const value of values) count(value, "probe count");
    for (const model of list(group.models, "reference models")) {
      if (!isRecord(model)) invalid("Invalid reference model");
      const repo = nameOf(model.repo, "reference repo");
      if (byRepo.has(repo)) invalid(`Duplicate reference repo ${repo}`);
      byRepo.set(repo, values);
    }
  }
  const left = byRepo.get(leftRepo);
  const right = byRepo.get(rightRepo);
  if (!left || !right) return null;

  const differences = [];
  for (let index = 0; index < probes.length; index++) {
    const gap = Math.abs(left[index] - right[index]);
    if (gap) differences.push({ index, gap });
  }
  differences.sort((a, b) => b.gap - a.gap || a.index - b.index);
  return {
    total: probes.length,
    different: differences.length,
    examples: differences.slice(0, 5).map(({ index }) => ({
      probe: probes[index], left: left[index], right: right[index]
    }))
  };
}

function matchTemplates(templates, left, right) {
  const byRepo = new Map();
  for (const row of list(templates, "templates")) {
    if (!isRecord(row)) invalid("Invalid template row");
    const repo = nameOf(row.repo, "template repo");
    nullableString(row.revision, "template revision");
    nullableString(row.status, "template status");
    for (const variant of list(row.variants, "template variants")) {
      if (!isRecord(variant)) invalid("Invalid template variant");
      for (const field of ["user", "multi", "system", "tools", "prefill"]) {
        const entry = variant[field];
        if (!isRecord(entry)) invalid(`Invalid template field ${field}`);
        if (entry.count !== null) count(entry.count, "template count");
        if (entry.delta !== null && !Number.isSafeInteger(entry.delta)) {
          invalid("Invalid template delta");
        }
        nullableString(entry.status, "template field status");
      }
    }
    if (!byRepo.has(repo)) byRepo.set(repo, new Map());
    const revisions = byRepo.get(repo);
    if (revisions.has(row.revision)) invalid(`Duplicate template revision for ${repo}`);
    revisions.set(row.revision, row);
  }
  function match(row) {
    if (row.revision === null) return null;
    return byRepo.get(row.repo)?.get(row.revision) ?? null;
  }
  return { left: match(left), right: match(right) };
}

export function compareModels(data, leftRepo, rightRepo) {
  if (!isRecord(data)) invalid("Invalid comparison data");
  const byRepo = indexLineage(data.lineage);
  const left = select(byRepo, leftRepo);
  const right = select(byRepo, rightRepo);
  if (left === right) invalid("Select two distinct repos");
  return {
    left: left.row,
    right: right.row,
    overlap: compareVocabulary(data.vocabulary, data.lineage, left.index, right.index),
    probes: compareProbes(data.reference, leftRepo, rightRepo),
    templates: matchTemplates(data.templates, left.row, right.row)
  };
}

export function ancestry(lineage, repo) {
  const byRepo = indexLineage(lineage);
  select(byRepo, repo);
  const path = new Set();
  let visited = 0;

  function visit(current) {
    if (++visited > 10000 || path.size > 256) {
      throw new RangeError("Ancestry traversal limit exceeded");
    }
    const row = byRepo.get(current)?.row;
    const state = path.has(current) ? "cycle" : row ? "recorded" : "external";
    const node = {
      repo: current,
      revision: row?.revision ?? null,
      relation: row?.relation ?? null,
      parents: [],
      state
    };
    if (state === "recorded" && row.parents !== null) {
      path.add(current);
      node.parents = row.parents.map(visit);
      path.delete(current);
    }
    return node;
  }

  return visit(repo);
}

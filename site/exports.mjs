import { parseEvidence, summarize, compareEvidence } from './compare.mjs';
import { localRanking } from './local-rank.mjs';

const templateFields = ['user', 'system', 'multi', 'repeat', 'prefill', 'tools'];
const summaryFields = ['group', 'exact', 'error', 'observed', 'stable'];
const localFields = ['name', 'source', 'observed', 'compared', 'exact', 'error', 'complete'];

function prepare(a, b, ref, profiles) {
  const baseline = parseEvidence(JSON.stringify(a), ref);
  const current = b === null ? null : parseEvidence(JSON.stringify(b), ref);

  const result = {
    version: 1,
    baseline,
    current,
    comparison: current === null ? null : compareEvidence(baseline, current, ref),
    summaries: {
      baseline: summarize(baseline, ref),
      current: current === null ? null : summarize(current, ref),
    },
  };

  if (profiles.length > 0) {
    result.version = 2;
    result.local = {
      baseline: localRanking(ref, baseline.set, baseline.counts, profiles),
      current: current === null ? null : localRanking(ref, current.set, current.counts, profiles),
    };
  }

  return result;
}

export function bundle(a, b, ref, profiles = []) {
  return JSON.stringify(prepare(a, b, ref, profiles));
}

function csvCell(value) {
  if (value == null) return '';
  let text = String(value);
  if (typeof value === 'string' && /^(?:[\s\p{Cc}\p{Cf}]*[=+\-@＝＋－＠]|[\s\p{Cf}]*[\t\r\n])/u.test(text)) {
    text = "'" + text;
  }
  return '"' + text.replace(/"/g, '""') + '"';
}

export function toCSV(a, b, ref, profiles = []) {
  const { baseline, current, comparison, summaries, local } = prepare(a, b, ref, profiles);
  const header = [
    'slot', 'template_variant', 'template_field', 'baseline_count', 'current_count',
    'match_status', 'baseline_set', 'current_set',
  ];
  const metadata = [comparison?.status, baseline.set, current?.set];

  for (const side of ['baseline', 'current']) {
    for (const field of summaryFields) {
      header.push(`${side}_${field}`);
      metadata.push(summaries[side]?.[field]);
    }
  }

  const evidenceColumns = header.length;
  if (local) {
    header.push('local_side', ...localFields.map(field => `local_${field}`));
    metadata.push(...Array(header.length - evidenceColumns).fill(null));
  }

  const rows = [header];
  for (const [slot, count] of baseline.counts.entries()) {
    rows.push([slot, null, null, count, current?.counts[slot], ...metadata]);
  }

  const variants = Math.max(baseline.templates?.length ?? 0, current?.templates?.length ?? 0);
  for (let index = 0; index < variants; index++) {
    for (const field of templateFields) {
      rows.push([
        null,
        index + 1,
        field,
        baseline.templates?.[index]?.[field],
        current?.templates?.[index]?.[field],
        ...metadata,
      ]);
    }
  }

  if (local) {
    const blankEvidence = Array(evidenceColumns).fill(null);
    for (const side of ['baseline', 'current']) {
      for (const score of local[side] ?? []) {
        rows.push([...blankEvidence, side, ...localFields.map(field => score[field])]);
      }
    }
  }

  return rows.map(row => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

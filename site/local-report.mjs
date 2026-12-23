import { localRanking } from './local-rank.mjs';

export function renderLocal(container, ref, set, counts, profiles) {
  container.replaceChildren();
  container.hidden = true;
  if (profiles.length === 0) return;

  const rows = localRanking(ref, set, counts, profiles);
  if (rows.length === 0) return;

  const doc = container.ownerDocument;
  const table = doc.createElement('table');
  table.createCaption().textContent = 'Custom references';

  const header = table.createTHead().insertRow();
  for (const label of ['Name', 'Source', 'Compared / observed', 'Exact matches', 'Total absolute error', 'Completeness']) {
    const cell = doc.createElement('th');
    cell.scope = 'col';
    cell.textContent = label;
    header.appendChild(cell);
  }

  const body = table.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    const name = doc.createElement('th');
    name.scope = 'row';
    name.textContent = row.name;
    tr.appendChild(name);

    const overlap = row.compared > 0;
    tr.insertCell().textContent = row.source;
    tr.insertCell().textContent = `${row.compared} / ${row.observed}`;
    tr.insertCell().textContent = overlap ? String(row.exact) : '—';
    tr.insertCell().textContent = overlap ? String(row.error) : '—';
    tr.insertCell().textContent = row.complete
      ? 'Complete'
      : overlap ? 'Incomplete' : 'Incomplete (no overlap)';
  }

  const note = doc.createElement('p');
  note.textContent = 'Unverified profiles. Complete means all observed probes overlap. A matching count pattern cannot establish model identity.';
  container.append(table, note);
  container.tabIndex = 0;
  container.hidden = false;
}

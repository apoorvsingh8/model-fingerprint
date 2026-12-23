import { parseEvidence, summarize, compareEvidence } from './compare.mjs';
import { toCSV, bundle } from './exports.mjs';

import { renderLocal } from './local-report.mjs';

const limit = 65536;
const storageKey = 'model-fingerprint.cli-panel.saved-baseline.v1';
const fields = ['user', 'system', 'multi', 'repeat', 'prefill', 'tools'];

function element(tag, value) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = String(value);
  return node;
}

function table(caption, headings, rows) {
  const node = element('table');
  node.append(element('caption', caption));
  const head = node.createTHead().insertRow();
  for (const heading of headings) {
    const cell = element('th', heading);
    cell.scope = 'col';
    head.append(cell);
  }
  const body = node.createTBody();
  for (const [label, ...values] of rows) {
    const row = body.insertRow();
    const key = element('th', label);
    key.scope = 'row';
    row.append(key);
    for (const value of values) row.insertCell().textContent = value ?? 'Unmeasured';
  }
  return node;
}

function download(contents, filename, type) {
  const url = URL.createObjectURL(new Blob([contents], { type }));
  const link = element('a');
  link.href = url;
  link.download = filename;
  try {
    link.click();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
}

export function setupComparison(reference, registry) {
  const profiles = () => registry?.list() ?? [];
  let ref = typeof reference === 'function' ? null : reference;
  async function ready() {
    if (!ref) ref = await reference();
  }
  const panel = document.querySelector('#cli-panel');
  const report = panel.querySelector('[data-report]');
  const article = panel.querySelector('#cli-evidence');
  const notice = panel.querySelector('[data-notice]');
  const rows = { a: null, b: null };
  const revision = { a: 0, b: 0 };
  const pending = { a: false, b: false };
  const input = id => panel.querySelector(`[data-file="${id}"]`);
  const action = name => panel.querySelector(`[data-action="${name}"]`);
  const clear = id => panel.querySelector(`[data-clear="${id}"]`);
  const tell = message => { notice.textContent = message; };

  function render() {
    const ids = ['a', 'b'].filter(id => rows[id]);
    const busy = pending.a || pending.b;
    const fragment = document.createDocumentFragment();
    if (ids.length === 2) {
      const diff = compareEvidence(rows.a, rows.b, ref);
      const verdict = element('p', diff.status);
      verdict.className = diff.status === 'no change' ? 'good' : 'warn';
      verdict.dataset.verdict = '';
      fragment.append(element('h3', 'Comparison'), verdict);
      if (diff.status === 'insufficient evidence') {
        fragment.append(element('p', 'Use the same set and collection options. Check repeat stability and whether at least nine counts match a reference.'));
      } else {
        fragment.append(element('p', diff.status === 'no change'
          ? 'All collected counts agree. Different models can share this fingerprint.'
          : 'A count or measured slot changed. Check the prompt format and server settings before attributing this to a model change.'));
      }
      if (diff.changed_slots.length) {
        fragment.append(element('p', `Changed slots: ${diff.changed_slots.map(n => n === 0 ? 'baseline (0)' : n).join(', ')}.`));
      }
      if (diff.changed_templates.length) {
        const changes = diff.changed_templates.map(([i, field]) => `${i + 1} ${field}`);
        fragment.append(element('p', `Changed template measurements by variant: ${changes.join(', ')}.`));
      }
    }
    for (const id of ids) {
      const row = rows[id];
      const s = summarize(row, ref);
      fragment.append(
        element('h3', id === 'a' ? 'A · Baseline' : 'B · Current'),
        element('p', `Reference ${row.reference} · Set ${row.set} · ${row.adaptive ? 'Adaptive' : 'Full'} collection`),
        element('p', `Reference group: ${s.group ?? 'No qualifying match'}. Exact matches: ${s.exact} of ${s.observed} observed. Absolute error sum: ${s.error}. Repeat stability: ${row.templates ? (s.stable ? 'stable' : 'unstable') : 'unmeasured'}.`)
      );
      const local = element('div');
      local.className = 'local-results';
      renderLocal(local, ref, row.set, row.counts, profiles());
      fragment.append(local);
    }
    if (ids.length) {
      fragment.append(table('Raw counts', ['Slot', ...ids.map(id => id.toUpperCase())],
        Array.from({ length: 13 }, (_, i) => [
          i === 0 ? 'Baseline (0)' : i, ...ids.map(id => rows[id].counts[i])
        ])));
      const measured = ids.filter(id => rows[id].templates);
      if (measured.length) {
        for (let i = 0; i < 2; i++) {
          fragment.append(table(`Template variant ${i + 1}`, ['Field', ...measured.map(id => id.toUpperCase())],
            fields.map(field => [field, ...measured.map(id => rows[id].templates[i][field])])));
        }
      }
    }
    report.replaceChildren(fragment);
    article.hidden = !ids.length || busy;
    for (const id of ['a', 'b']) {
      clear(id).disabled = !rows[id] && !pending[id];
      action(id).disabled = !rows[id] || busy;
    }
    action('save').disabled = !rows.a;
    action('print').disabled = article.hidden;
    for (const name of ['csv', 'bundle']) action(name).disabled = article.hidden || !rows.a;
  }

  function reset(id) {
    revision[id]++;
    pending[id] = false;
    rows[id] = null;
    input(id).value = '';
  }

  for (const id of ['a', 'b']) {
    const label = id.toUpperCase();
    clear(id).addEventListener('click', () => {
      reset(id);
      render();
      tell(`${label} cleared.`);
    });
    input(id).addEventListener('change', async () => {
      const file = input(id).files[0];
      if (!file) return;
      reset(id);
      const ticket = revision[id];
      pending[id] = true;
      render();
      tell(`Reading ${label}.`);
      try {
        if (file.size > limit) throw new Error();
        await ready();
        if (ticket !== revision[id]) return;
        const bytes = await file.arrayBuffer();
        if (ticket !== revision[id]) return;
        if (bytes.byteLength > limit) throw new Error();
        rows[id] = parseEvidence(new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes), ref);
        tell(`${label} ready.`);
      } catch {
        if (ticket === revision[id]) tell(`${label} could not be read as a supported result within 64 KiB.`);
      } finally {
        if (ticket === revision[id]) {
          pending[id] = false;
          render();
        }
      }
    });
  }

  panel.addEventListener('click', async event => {
    const button = event.target.closest('button[data-action]');
    if (!button || button.disabled) return;
    const name = button.dataset.action;
    try {
      if (name === 'save') {
        localStorage.setItem(storageKey, JSON.stringify(rows.a));
        tell('Baseline saved in this browser.');
      } else if (name === 'delete') {
        localStorage.removeItem(storageKey);
        tell('Saved baseline cleared.');
      } else if (name === 'load') {
        const ticket = revision.a;
        await ready();
        if (ticket !== revision.a) return;
        const text = localStorage.getItem(storageKey);
        if (text === null) return tell('No saved baseline was found.');
        if (text.length > limit || new Blob([text]).size > limit) throw new Error();
        const saved = parseEvidence(text, ref);
        reset('a');
        rows.a = saved;
        render();
        tell('Saved baseline loaded as A.');
      } else if (name === 'print') {
        window.print();
      } else {
        const first = rows.a;
        const second = rows.b;
        if (name === 'csv') download(toCSV(first, second, ref, profiles()), 'cli-evidence.csv', 'text/csv;charset=utf-8');
        else if (name === 'bundle') download(bundle(first, second, ref, profiles()), 'cli-bundle.json', 'application/json');
        else download(JSON.stringify(rows[name]), `cli-result-${name}.json`, 'application/json');
        tell('Download requested.');
      }
    } catch {
      tell({
        load: 'Saved baseline unavailable or invalid.',
        save: 'This browser could not save the baseline.',
        delete: 'This browser could not delete the saved baseline.'
      }[name] ?? 'Report action unavailable.');
    }
  });
  registry?.subscribe(render);
  render();
}

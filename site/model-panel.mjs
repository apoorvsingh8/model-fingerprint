import {compareModels, ancestry} from './model-comparison.mjs';

const panels = new WeakMap();

export function setupModels(root) {
  if (panels.has(root)) return panels.get(root);

  const doc = root.ownerDocument;
  const element = (tag, text) => {
    const node = doc.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const known = value => value == null || value === '' ? 'Unknown' : String(value);
  const signed = value => Number.isFinite(value)
    ? `${value > 0 ? '+' : ''}${value}`
    : 'Unknown';

  function selector(caption, initial) {
    const label = element('label');
    const select = element('select');
    select.append(element('option', initial));
    select.disabled = true;
    label.append(element('span', caption), ' ', select);
    return {label, select};
  }

  const controls = element('div');
  controls.className = 'model-controls';
  const left = selector('Left model', 'Muse Glimmer');
  const right = selector('Right model', 'Spark');
  const button = element('button', 'Compare');
  button.type = 'button';
  controls.append(left.label, right.label, button);

  const status = element('p', 'Choose Compare to load the model evidence.');
  status.setAttribute('role', 'status');
  const results = element('div');
  results.className = 'model-results';
  root.append(controls, status, results);
  panels.set(root, root);

  const files = {
    lineage: './lineage.json',
    vocabulary: './vocabulary.json',
    reference: './reference.json',
    templates: './template-reference.json'
  };
  const downloads = new Map();
  let data;
  let busy = false;
  let displayed;

  function download(key) {
    if (!downloads.has(key)) {
      const url = new URL(files[key], import.meta.url);
      const pending = fetch(url, {
        mode: 'same-origin',
        credentials: 'omit',
        redirect: 'error'
      }).then(response => {
        if (!response.ok) throw new Error('Download failed');
        return response.json();
      }).catch(error => {
        downloads.delete(key);
        throw error;
      });
      downloads.set(key, pending);
    }
    return downloads.get(key);
  }

  function populate(select, rows, index) {
    const options = rows.map(row => {
      const option = element('option', row.repo);
      option.value = row.repo;
      return option;
    });
    select.replaceChildren(...options);
    select.selectedIndex = index;
    select.disabled = false;
  }

  function pinned(row) {
    const name = known(row?.repo);
    if (!row?.repo || !row.revision) {
      return doc.createTextNode(`${name} (revision unknown)`);
    }
    const parts = row.repo.split('/');
    if (parts.some(part => !part || part === '.' || part === '..') ||
        ['.', '..'].includes(row.revision)) return doc.createTextNode(name);
    const link = element('a', name);
    link.href = `https://huggingface.co/${parts.map(encodeURIComponent).join('/')}/tree/${encodeURIComponent(row.revision)}`;
    link.rel = 'noreferrer';
    return link;
  }

  function cell(tag, content, scope) {
    const node = element(tag);
    if (scope) node.scope = scope;
    node.append(content?.nodeType ? content : known(content));
    return node;
  }

  function table(container, title, headings) {
    const node = element('table');
    node.className = 'model-table';
    node.append(element('caption', title));
    const header = node.createTHead().insertRow();
    header.append(...headings.map(label => cell('th', label, 'col')));
    const body = node.createTBody();
    const scroll = element('div');
    scroll.className = 'model-scroll';
    scroll.tabIndex = 0;
    scroll.setAttribute('role', 'region');
    scroll.setAttribute('aria-label', title);
    scroll.append(node);
    container.append(scroll);
    return (label, ...values) => {
      const tr = body.insertRow();
      tr.append(cell('th', label, 'row'), ...values.map(value => cell('td', value)));
    };
  }

  function branch(tree) {
    const item = element('li');
    item.append(pinned(tree));
    if (tree.state === 'external') item.append(' · Outside this catalog');
    if (tree.state === 'cycle') item.append(' · Circular reference');
    if (tree.state === 'recorded') {
      item.append(tree.parents.length ? ' · Parent relationship ' + (tree.relation || 'unspecified') : ' · No parent recorded');
    }
    if (tree.parents.length) {
      const list = element('ul');
      list.append(...tree.parents.map(branch));
      item.append(list);
    }
    return item;
  }

  function render(comparison, evidence) {
    const fragment = doc.createDocumentFragment();
    const {left: a, right: b, overlap, probes, templates} = comparison;
    const sides = [a, b];
    const profile = table(fragment, 'Model configuration and vocabulary', [
      'Field', pinned(a), pinned(b)
    ]);
    profile('Architecture', a.architecture, b.architecture);
    profile('Configured position count (endpoint window unknown)', a.context, b.context);
    profile('Context source', a.context_source, b.context_source);
    profile('Modality configuration signals (capability unverified)', ...sides.map(
      row => row.modality_signals?.length ? row.modality_signals.join(', ') :
        row.modality_signals == null ? 'Unknown' : 'None recorded'
    ));
    profile('License tag (grant unverified)', a.license, b.license);
    const sources = sides.map(model =>
      evidence.vocabulary.sources.find(source => source?.repo === model.repo));
    profile('Base vocabulary size', ...sources.map(source => source?.size));
    profile('Distinct added strings', ...sources.map(source => source?.added));

    const similarity = table(fragment, 'Tokenizer similarity', ['Measure', 'Value']);
    similarity('Shared base vocabulary entries', overlap?.shared);
    similarity('Base vocabulary union', overlap?.union);
    similarity('Base vocabulary Jaccard similarity', overlap?.union > 0
      ? `${(100 * overlap.shared / overlap.union).toFixed(2)}%` : 'Unknown');
    similarity('Shared entries with the same ID', overlap?.sameId);
    similarity('Shared added strings', overlap?.sharedAdded);

    fragment.append(element('p', probes
      ? `Of ${probes.total} wrapped probes, ${probes.different} differ in token count after subtracting the baseline.`
      : 'Wrapped probe counts are unavailable.'));
    if (probes?.examples.length) {
      const example = table(fragment, 'Largest differences after subtracting the baseline', [
        'Probe', a.repo, b.repo, 'Token delta (right minus left)'
      ]);
      for (const entry of probes.examples) {
        example(entry.probe, entry.left, entry.right, signed(entry.right - entry.left));
      }
    }

    const details = element('details');
    details.append(element('summary', 'Compare chat template counts'));
    details.append(element('p', 'Each change is relative to the user message for that variant. Missing or ignored inputs provide no count evidence.'));
    fragment.append(details);
    const variants = table(details, 'Template evidence by model and variant', [
      'Model', 'Variant', 'Input', 'Token count', 'Recorded delta', 'Status'
    ]);
    for (const [model, record] of [[a, templates.left], [b, templates.right]]) {
      variants(model.repo, 'Template', '—', '—', '—', record ? known(record.status) : 'Missing');
      for (const [index, variant] of (record?.variants ?? []).entries()) {
        for (const field of ['user', 'tools', 'system', 'multi', 'prefill']) {
          const result = variant?.[field];
          variants(model.repo, index + 1, field, result?.count, signed(result?.delta),
            result ? known(result.status) : 'Missing');
        }
      }
    }

    const trees = element('section');
    trees.className = 'model-trees';
    trees.append(element('h3', 'Declared ancestry'));
    trees.append(element('p', 'Only model card parent declarations appear here. A shared tokenizer cannot establish training ancestry.'));
    for (const model of sides) {
      const list = element('ul');
      list.append(branch(ancestry(evidence.lineage, model.repo)));
      trees.append(list);
    }
    fragment.append(trees);
    results.replaceChildren(fragment);
  }

  function sync() {
    const same = data && left.select.value === right.select.value;
    button.disabled = Boolean(busy || same || displayed);
    if (same) status.textContent = 'Choose two different models.';
  }

  for (const {select} of [left, right]) {
    select.addEventListener('change', () => {
      displayed = false;
      results.replaceChildren();
      status.textContent = 'Choose Compare to show the selected models.';
      sync();
    });
  }

  button.addEventListener('click', async () => {
    if (busy || button.disabled) return;
    busy = true;
    sync();
    try {
      if (!data) {
        status.textContent = 'Loading model evidence…';
        const keys = Object.keys(files);
        const values = await Promise.all(keys.map(download));
        const evidence = Object.fromEntries(keys.map((key, index) => [key, values[index]]));
        const rows = evidence.lineage;
        if (!Array.isArray(rows) || rows.length !== 42 ||
            rows.some(row => typeof row?.repo !== 'string' || !row.repo) ||
            new Set(rows.map(row => row.repo)).size !== rows.length) {
          downloads.delete('lineage');
          throw new Error('Invalid lineage');
        }
        populate(left.select, rows, 1);
        populate(right.select, rows, 41);
        data = evidence;
      }
      button.textContent = 'Compare';
      const comparison = compareModels(data, left.select.value, right.select.value);
      render(comparison, data);
      displayed = true;
      status.textContent = `Showing ${left.select.value} and ${right.select.value}.`;
    } catch {
      results.replaceChildren();
      if (data) {
        downloads.clear();
        data = undefined;
        button.textContent = 'Retry load';
        status.textContent = 'Comparison unavailable. Retry loading the model evidence.';
      } else {
        button.textContent = 'Retry load';
        status.textContent = 'Could not load the model evidence. Choose Retry load to try again.';
      }
    } finally {
      busy = false;
      sync();
    }
  });

  return root;
}

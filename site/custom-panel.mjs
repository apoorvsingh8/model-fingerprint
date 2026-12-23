export function setupCustom(root, registry) {
  const previous = panels.get(root);
  if (previous) previous();

  const doc = root.ownerDocument;
  const element = (tag, text) => {
    const node = doc.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const form = element('form');
  const fields = element('fieldset');
  fields.append(element('legend', 'Import a local profile'));
  form.append(fields);

  function field(labelText, control) {
    const wrapper = element('div');
    const label = element('label');
    label.append(element('span', labelText), control);
    wrapper.append(label);
    fields.append(wrapper);
    return wrapper;
  }

  const kind = element('select');
  for (const [value, title] of [
    ['profile', 'Saved profile JSON'],
    ['tokenizer', 'Local tokenizer.json'],
    ['hub', 'User-fetched Hub tokenizer.json'],
    ['cli', 'CLI result JSON'],
  ]) {
    const option = element('option', title);
    option.value = value;
    kind.append(option);
  }
  field('Import type', kind);

  function textInput() {
    const input = element('input');
    input.type = 'text';
    input.autocomplete = 'off';
    input.spellcheck = false;
    return input;
  }

  const name = textInput();
  const repo = textInput();
  const revision = textInput();
  const nameField = field('Display name', name);
  const repoField = field('Repository ID', repo);
  const revisionField = field('Pinned revision', revision);
  repo.placeholder = 'owner/name';
  revision.placeholder = '40 lowercase hexadecimal characters';
  revision.pattern = '[0-9a-f]{40}';

  const help = element('p');
  fields.append(help);
  const file = element('input');
  file.type = 'file';
  file.accept = '.json,application/json';
  file.required = true;
  field('Local JSON file', file);
  const submit = element('button', 'Import');
  submit.type = 'submit';
  fields.append(submit);

  const clear = element('button', 'Clear all');
  clear.type = 'button';
  const status = element('p');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-atomic', 'true');
  const list = element('ul');
  list.setAttribute('aria-label', 'Session profiles');
  root.replaceChildren(form, clear, status, list);

  let active = true;
  let busy = false;

  function configure() {
    const hub = kind.value === 'hub';
    const tokenizer = hub || kind.value === 'tokenizer';
    for (const [wrapper, input, applicable] of [
      [nameField, name, kind.value !== 'profile'],
      [repoField, repo, hub],
      [revisionField, revision, hub],
    ]) {
      wrapper.hidden = !applicable;
      input.disabled = !applicable;
      input.required = applicable;
    }
    help.textContent = tokenizer
      ? `${hub ? 'Select the tokenizer.json you fetched for the specified repository and pinned revision. ' : ''}Only Qwen/Phi/Glimmer-compatible BPE configurations are supported. Use a CLI result for unsupported configurations.`
      : kind.value === 'cli'
        ? 'Select a CLI result JSON file. Unmeasured probes retain their missing values.'
        : 'Select a saved profile JSON file. Its embedded display name and metadata will be used.';
  }

  function download(profileName) {
    const blob = new Blob([registry.download(profileName)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = element('a');
    try {
      link.href = url;
      link.download = 'local-reference-profile.json';
      link.hidden = true;
      root.append(link);
      link.click();
    } finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  }

  function rowButton(row, label, profileName, action) {
    const button = element('button', label);
    button.type = 'button';
    button.disabled = busy;
    button.setAttribute('aria-label', `${label} for ${profileName}`);
    button.addEventListener('click', () => {
      if (!active || busy || !list.contains(button)) return;
      try {
        action(profileName);
      } catch {
        status.textContent = 'The profile action could not be completed.';
      }
    });
    row.append(button);
  }

  function render() {
    if (!active) return;
    const profiles = registry.list();
    const rows = doc.createDocumentFragment();
    for (const profile of profiles) {
      const row = element('li');
      const title = element('bdi', profile.name);
      const measured = profile.values.filter(value => value !== null).length;
      row.append(title, element('p', `Coverage: ${measured} of 120 probes. Source: ${profile.source} (unverified).`));
      row.append(element('p', profile.repo
        ? `Claimed provenance (unverified): ${profile.repo} at ${profile.revision}`
        : 'Claimed provenance: none supplied.'));
      if (profile.sha256) row.append(element('p', `Reported SHA-256: ${profile.sha256}`));
      rowButton(row, 'Remove', profile.name, key => {
        registry.remove(key);
        render();
        (list.querySelector('button') || kind).focus();
        status.textContent = 'Profile removed.';
      });
      rowButton(row, 'Export JSON', profile.name, download);
      rows.append(row);
    }
    list.replaceChildren(rows);
    fields.disabled = busy;
    clear.disabled = busy || profiles.length === 0;
  }

  kind.addEventListener('change', () => {
    configure();
    file.value = '';
    status.textContent = '';
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!active || busy || !form.reportValidity()) return;
    const selected = file.files[0];
    if (!selected) return;
    const type = kind.value;
    const metadata = {
      name: type === 'profile' ? '' : name.value.trim(),
      repo: type === 'hub' ? repo.value : '',
      revision: type === 'hub' ? revision.value : '',
    };
    busy = true;
    render();
    status.textContent = 'Importing profile…';
    try {
      await registry.add(type, selected, metadata);
      if (!active) return;
      file.value = '';
      status.textContent = 'Profile imported for this session.';
    } catch {
      if (active) status.textContent = 'Import failed. Check the file and import details.';
    } finally {
      busy = false;
      render();
    }
  });

  clear.addEventListener('click', () => {
    if (!active || busy) return;
    try {
      registry.clear();
      render();
      kind.focus();
      status.textContent = 'All session profiles cleared.';
    } catch {
      status.textContent = 'The profiles could not be cleared.';
    }
  });

  configure();
  const unsubscribe = registry.subscribe(render);
  render();
  function dispose() {
    if (!active) return;
    active = false;
    unsubscribe();
    panels.delete(root);
    root.replaceChildren();
  }
  panels.set(root, dispose);
  return dispose;
}

const panels = new WeakMap();

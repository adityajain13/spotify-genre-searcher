'use strict';

const { invoke } = window.__TAURI__.core;
const here = window.__TAURI__.window.getCurrentWindow();
const el = (id) => document.getElementById(id);
const OPTIONS = ['start_menu', 'desktop', 'with_windows'];
const ID_PATTERN = /^[0-9a-fA-F]{32}$/;
const REDIRECT = 'http://127.0.0.1:8888/callback';
const STAYS = el('remove_lead').textContent;
let folder = '';
let clientId = '';
let installed = false;
let connectFirst = false;
let busy = false;
let copyTimer = 0;

function showFolder({ folder: path, asks }) {
  folder = path;
  el('asks').hidden = !asks;
  el('folder').textContent = path;
  el('folder').title = path;
}

function show(id) {
  for (const part of ['connect', 'choose', 'remove', 'working', 'done']) el(part).hidden = part !== id;
}

// The connect step. Opened first on a first install, or from Change Client ID on an update.
function showConnect(from) {
  el('client_id').value = clientId;
  el('connect_problem').textContent = '';
  el('connect_back').hidden = from !== 'choose';
  if (from == null) connectFirst = true;
  show('connect');
  el('client_id').focus();
}

function showChoose() {
  el('problem').textContent = '';
  el('go').textContent = installed ? 'Update' : 'Install';
  el('back').hidden = !connectFirst || installed;
  el('change_id').hidden = !installed;
  show('choose');
  el('go').focus();
}

const leave = () => busy || invoke('finish', { open: null });

el('hide').onclick = () => here.minimize();
el('close').onclick = leave;
el('leave').onclick = leave;
el('keep').onclick = leave;
el('open').onclick = () => invoke('finish', { open: folder });
addEventListener('keydown', (e) => e.key === 'Escape' && leave());
addEventListener('contextmenu', (e) => e.preventDefault());

el('dashboard').onclick = () => {
  invoke('open_dashboard').catch((why) => {
    el('connect_problem').textContent = String(why);
  });
};

el('copy').onclick = async () => {
  let copied = false;
  try {
    await navigator.clipboard.writeText(REDIRECT);
    copied = true;
  } catch (_) {
    const field = el('redirect');
    field.focus();
    field.select();
    copied = document.execCommand('copy');
  }
  if (!copied) return;
  el('copy').textContent = 'Copied';
  clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    el('copy').textContent = 'Copy';
  }, 2000);
};

// Pasted text is trimmed, so a space or a line break from the dashboard does not get in.
el('client_id').addEventListener('paste', (e) => {
  e.preventDefault();
  const text = (e.clipboardData || window.clipboardData).getData('text').trim();
  const field = e.target;
  field.setRangeText(text, field.selectionStart, field.selectionEnd, 'end');
});

el('connect').onsubmit = (e) => {
  e.preventDefault();
  const id = el('client_id').value.trim();
  if (!ID_PATTERN.test(id)) {
    el('connect_problem').textContent = 'That is not a Client ID. It is 32 letters and numbers.';
    el('client_id').focus();
    return;
  }
  clientId = id;
  showChoose();
};

el('connect_back').onclick = () => showChoose();
el('back').onclick = () => showConnect(null);
el('change_id').onclick = () => showConnect('choose');

el('change').onclick = async () => {
  const picked = await invoke('pick_folder', { now: folder });
  if (picked) showFolder(picked);
};

el('choose').onsubmit = async (e) => {
  e.preventDefault();
  busy = true;
  el('problem').textContent = '';
  show('working');
  el('working_title').textContent = 'Installing';
  try {
    const choices = { folder, client_id: clientId };
    for (const o of OPTIONS) choices[o] = el(o).checked;
    await invoke('install', { choices });
    el('done_title').textContent = installed ? 'Updated' : 'Installed';
    el('done_lead').textContent = 'Spotify Genre Searcher is ready.';
    show('done');
    el('open').focus();
  } catch (why) {
    el('problem').textContent = String(why);
    show('choose');
  }
  busy = false;
};

// The settings go only when they are asked for: the box, and then a button that says so.
el('delete_settings').onchange = () => {
  const all = el('delete_settings').checked;
  el('danger').hidden = !all;
  el('remove_lead').textContent = all ? 'This takes the app and its settings off this PC.' : STAYS;
  el('remove_go').textContent = all ? 'Uninstall and delete settings' : 'Uninstall';
  el('remove_go').className = all ? 'bad' : 'main';
};

el('remove').onsubmit = async (e) => {
  e.preventDefault();
  busy = true;
  el('remove_problem').textContent = '';
  show('working');
  el('working_title').textContent = 'Uninstalling';
  const deleteSettings = el('delete_settings').checked;
  try {
    await invoke('uninstall', { deleteSettings });
    el('done_lead').textContent = deleteSettings
      ? 'The app and its settings are gone from this PC.'
      : 'Your settings are still on this PC. Install the app again to go on with them.';
    show('done');
    el('leave').focus();
  } catch (why) {
    el('remove_problem').textContent = String(why);
    show('remove');
  }
  busy = false;
};

invoke('facts').then((f) => {
  showFolder(f.folder);
  for (const o of OPTIONS) el(o).checked = f[o];
  el('version').textContent = `Version ${f.version}`;
  if (f.uninstaller) {
    el('working_title').textContent = 'Uninstalling';
    el('done_title').textContent = 'Uninstalled';
    el('open').hidden = true;
    show('remove');
    el('keep').focus();
    return;
  }
  installed = f.installed;
  clientId = f.client_id || '';
  if (installed) {
    el('lead').textContent = 'You have it already. This updates it and keeps your settings.';
  }
  if (ID_PATTERN.test(clientId)) {
    showChoose();
  } else {
    showConnect(null);
  }
});

// とらのすけの画面。録音（1 つ、または話者ごとの複数のファイル）を並べ、共通の設定で、まとめてキューに入れる。
import { applyIcons, icon, iconButton } from '/icons.js';

const $ = id => document.getElementById(id);
const SETTINGS_KEY = 'tranosuke-settings';
const RECORDINGS_KEY = 'tranosuke-recordings';
const SPEAKERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

let recordings = JSON.parse(localStorage.getItem(RECORDINGS_KEY) || '[]');  // [{files: [{path, name, ok}]}]
let settings = Object.assign({
  task: 'corpus', group: 'auto', recording_mode: 'auto', remove_bleed: true, denoise: false,
  denoise_method: 'auto', model_name: 'ruby-subtitle',
  num_speakers: 0, context: '', formats: ['csv', 'eaf'], output_dir: '', last_dir: '',
  editing_dir: '', order: 'time', export_formats: ['eaf', 'stats'],
}, JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}'));
let models = [];
let stopped = false;

async function request(url, options = {}) {
  if (options.body && typeof options.body !== 'string') {
    options = {...options, method: options.method || 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(options.body)};
  }
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `${response.status}`);
  return data;
}

function status(text = '', error = false) {
  $('status').textContent = text;
  $('status').classList.toggle('error', error);
}

function save() {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  localStorage.setItem(RECORDINGS_KEY, JSON.stringify(recordings));
}

const baseName = path => path.split(/[\\/]/).pop();
const dirName = path => path.replace(/[\\/][^\\/]*$/, '');
const stem = name => name.replace(/\.[^.]+$/, '');

// 「名前でまとめる」: 末尾の話者の札（_A・-B・_1・_IC01・_ch1・_spk2 など）を除いた名前が同じファイルを 1 つの録音にする。
// 札のないファイル（denoise_mfg_sample.wav など）はまとめない
const SPEAKER_TAG = /[-_. ](?:[A-Za-z]|\d{1,2}|[A-Za-z]{1,4}\d{1,3})$/;
function groupKey(file) {
  const name = stem(file.name);
  return SPEAKER_TAG.test(name) ? dirName(file.path) + '/' + name.replace(SPEAKER_TAG, '') : file.path;
}

// 録音の名前: 話者ごとのファイル名から話者の札を除いた共通部分（会話1_A.wav・会話1_B.wav → 会話1、
// C002_008_IC01.wav・C002_008_IC02.wav → C002_008）。サーバの tranosuke.recording._common_name と同じ考え方
function commonName(files) {
  if (files.length === 1) return stem(files[0].name);
  const stems = files.map(file => stem(file.name).replace(SPEAKER_TAG, ''));
  let prefix = stems[0];
  for (const other of stems.slice(1)) while (!other.startsWith(prefix)) prefix = prefix.slice(0, -1);
  return prefix.replace(/[-_. ]+$/, '') || stem(files[0].name);
}

function addFiles(files) {
  const usable = files.filter(file => file.ok);
  if (!usable.length) return;
  const known = new Set(recordings.flatMap(rec => rec.files.map(file => file.path)));
  const fresh = usable.filter(file => !known.has(file.path));
  if (settings.group === 'one') {
    recordings.push({files: fresh});
  } else if (settings.group === 'each') {
    for (const file of fresh) recordings.push({files: [file]});
  } else {
    const groups = new Map();
    for (const file of fresh) {
      const key = groupKey(file);
      groups.set(key, [...(groups.get(key) || []), file]);
    }
    for (const group of groups.values()) recordings.push({files: group});
  }
  recordings = recordings.filter(rec => rec.files.length);
  if (fresh.length) settings.last_dir = dirName(fresh[fresh.length - 1].path);
  save();
  render();
}

async function addPaths(paths) {
  if (!paths.length) return;
  try {
    const {files} = await request('/api/check', {body: {paths}});
    const bad = files.filter(file => !file.ok);
    addFiles(files);
    status(bad.length ? `読めないファイル: ${bad.map(file => file.name || file.path).join('、')}` : '', Boolean(bad.length));
  } catch (error) {
    status(error.message, true);
  }
}

function render() {
  const list = $('recordings');
  list.replaceChildren(...recordings.map((rec, index) => {
    const card = document.createElement('div');
    card.className = 'recording';
    const head = document.createElement('div');
    head.className = 'recording-head';
    head.innerHTML = `<span class="recording-number">${index + 1}</span><span class="recording-name"></span>`;
    head.querySelector('.recording-name').textContent = commonName(rec.files);
    head.querySelector('.recording-name').title = rec.files.length > 1 ? `話者ごとのファイル ${rec.files.length} 本` : rec.files[0].path;
    const actions = [];
    if (index > 0) actions.push(['merge', '上の録音とまとめる', () => { recordings[index - 1].files.push(...rec.files); recordings.splice(index, 1); }]);
    if (rec.files.length > 1) actions.push(['split', '別々の録音に分ける', () => { recordings.splice(index, 1, ...rec.files.map(file => ({files: [file]}))); }]);
    actions.push(['close', 'この録音を外す', () => { recordings.splice(index, 1); }]);
    for (const [name, label, action] of actions) {
      const button = iconButton(document.createElement('button'), name, label);
      button.onclick = () => { action(); save(); render(); };
      head.append(button);
    }
    const files = document.createElement('div');
    files.className = 'files';
    rec.files.forEach((file, fileIndex) => {
      const row = document.createElement('div');
      row.className = 'file-row';
      row.title = file.path;
      if (rec.files.length > 1) {
        const speaker = document.createElement('span');
        speaker.className = 'speaker';
        speaker.textContent = SPEAKERS[fileIndex] || '?';
        speaker.title = `話者 ${SPEAKERS[fileIndex]}`;
        row.append(speaker);
      }
      const name = document.createElement('span');
      name.className = 'file-name';
      name.textContent = file.name;
      row.append(name);
      if (rec.files.length > 1) {
        const remove = iconButton(document.createElement('button'), 'close', 'このファイルを外す');
        remove.onclick = () => { rec.files.splice(fileIndex, 1); save(); render(); };
        row.append(remove);
      }
      files.append(row);
    });
    card.append(head, files);
    return card;
  }));
  $('emptyRecordings').hidden = recordings.length > 0;
  list.hidden = recordings.length === 0;
  $('recCount').textContent = recordings.length ? `${recordings.length}` : '';
  $('run').disabled = stopped || recordings.length === 0;
  $('clearRecordings').disabled = recordings.length === 0;
}

// --- 設定 ---
function pressed(buttons, test) {
  for (const button of buttons) button.setAttribute('aria-pressed', String(test(button)));
}

function showSettings() {
  // する処理に関わる行だけを出す（data-for にその処理の名前が書いてある）
  for (const element of document.querySelectorAll('[data-for]')) {
    const tasks = element.dataset.for.split(' ');
    const show = tasks.includes(settings.task) || (settings.task === 'corpus' && tasks.includes('denoise') && settings.denoise);
    element.hidden = !show;
  }
  pressed(document.querySelectorAll('[data-task]'), button => button.dataset.task === settings.task);
  pressed(document.querySelectorAll('[data-method]'), button => button.dataset.method === settings.denoise_method);
  $('denoise').setAttribute('aria-pressed', String(settings.denoise));
  pressed(document.querySelectorAll('[data-group]'), button => button.dataset.group === settings.group);
  pressed(document.querySelectorAll('[data-mode]'), button => button.dataset.mode === settings.recording_mode);
  pressed(document.querySelectorAll('[data-format]'), button => settings.formats.includes(button.dataset.format));
  $('bleed').setAttribute('aria-pressed', String(settings.remove_bleed));
  $('speakers').value = settings.num_speakers || 0;
  $('context').value = settings.context;
  $('outputDir').value = settings.output_dir;
  $('contextButton').classList.toggle('toggle', Boolean(settings.context));
  $('contextButton').setAttribute('aria-pressed', String(Boolean(settings.context.trim())));
  if (models.length) $('model').value = settings.model_name;
}

for (const button of document.querySelectorAll('[data-task]')) {
  button.onclick = () => { settings.task = button.dataset.task; save(); showSettings(); render(); };
}
for (const button of document.querySelectorAll('[data-method]')) {
  button.onclick = () => { settings.denoise_method = button.dataset.method; save(); showSettings(); };
}
$('denoise').onclick = () => { settings.denoise = !settings.denoise; save(); showSettings(); };
for (const button of document.querySelectorAll('[data-group]')) {
  button.onclick = () => { settings.group = button.dataset.group; save(); showSettings(); };
}
for (const button of document.querySelectorAll('[data-mode]')) {
  button.onclick = () => { settings.recording_mode = button.dataset.mode; save(); showSettings(); };
}
for (const button of document.querySelectorAll('[data-format]')) {
  button.onclick = () => {
    const format = button.dataset.format;
    const next = settings.formats.includes(format) ? settings.formats.filter(item => item !== format) : [...settings.formats, format];
    if (!next.length) return status('書き出す形式を 1 つ以上選んでください', true);
    settings.formats = next;
    save(); showSettings();
  };
}
$('bleed').onclick = () => { settings.remove_bleed = !settings.remove_bleed; save(); showSettings(); };
$('speakers').onchange = () => { settings.num_speakers = Math.max(0, parseInt($('speakers').value, 10) || 0); save(); showSettings(); };
$('model').onchange = () => { settings.model_name = $('model').value; save(); };
$('outputDir').onchange = () => { settings.output_dir = $('outputDir').value.trim(); save(); };
$('contextButton').onclick = () => $('contextDialog').showModal();
$('closeContext').onclick = () => $('contextDialog').close();
$('contextDialog').onclose = () => { settings.context = $('context').value; save(); showSettings(); };

// --- ファイルの追加 ---
$('pathForm').onsubmit = event => {
  event.preventDefault();
  const paths = $('pathInput').value.split(/[\n;]+/).map(text => text.trim()).filter(Boolean);
  $('pathInput').value = '';
  addPaths(paths);
};
$('pathInput').addEventListener('paste', event => {
  // 複数行を貼りつけたら、そのまま追加する
  const text = event.clipboardData.getData('text');
  if (text.includes('\n')) {
    event.preventDefault();
    addPaths(text.split(/[\n;]+/).map(line => line.trim()).filter(Boolean));
  }
});

async function systemPick(kind, start) {
  try {
    const result = await request('/api/pick', {body: {kind, start: start ?? (kind === 'folder' ? settings.output_dir || settings.last_dir : settings.last_dir)}});
    if (result.unsupported) return null;
    return result.paths || [];
  } catch (error) {
    status(error.message, true);
    return [];
  }
}

$('pickFiles').onclick = async () => {
  const paths = await systemPick('files');
  if (paths === null) openBrowser('files');
  else addPaths(paths);
};
$('browseFiles').onclick = () => openBrowser('files');
$('pickOutput').onclick = async () => {
  const paths = await systemPick('folder');
  if (paths === null) openBrowser('folder');
  else if (paths.length) { settings.output_dir = paths[0]; save(); showSettings(); }
};
$('clearRecordings').onclick = () => { recordings = []; save(); render(); };

// --- 画面の中のファイル一覧 ---
let browserKind = 'files';
let browserState = null;
const selected = new Set();

function openBrowser(kind) {
  browserKind = kind;
  selected.clear();
  iconButton($('browserAdd'), kind === 'folder' ? 'check' : 'plus', kind === 'folder' ? 'このフォルダにする' : '追加');
  $('browserAll').hidden = kind === 'folder';
  $('browser').showModal();
  browse(kind === 'folder' ? settings.output_dir || settings.last_dir : settings.last_dir);
}

function formatSize(bytes) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.ceil(bytes / 1e3)} KB`;
}

function entry(kind, name, extra = '') {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = `entry ${kind}`;
  button.innerHTML = `<span class="entry-icon">${icon(kind === 'dir' ? 'folder' : 'addAudio')}</span><span class="entry-name"></span><span class="entry-size">${extra}</span>`;
  button.querySelector('.entry-name').textContent = name;
  return button;
}

function showBrowserCount() {
  $('browserCount').textContent = browserKind === 'files' && selected.size ? `${selected.size}` : '';
  $('browserAdd').disabled = browserKind === 'files' ? selected.size === 0 : !browserState;
}

async function browse(path) {
  try {
    browserState = await request('/api/browse?path=' + encodeURIComponent(path || ''));
  } catch (error) {
    status(error.message, true);
    if (!browserState) browserState = await request('/api/browse');
  }
  $('browserPath').value = browserState.path;
  const join = name => browserState.path.replace(/[\\/]$/, '') + (browserState.path.includes('\\') ? '\\' : '/') + name;
  const items = browserState.directories.map(name => {
    const button = entry('dir', name);
    button.onclick = () => browse(join(name));
    return button;
  });
  if (browserKind === 'files') {
    for (const file of browserState.files) {
      const button = entry('file', file.name, formatSize(file.size));
      button.setAttribute('aria-pressed', String(selected.has(file.path)));
      button.onclick = () => {
        selected.has(file.path) ? selected.delete(file.path) : selected.add(file.path);
        button.setAttribute('aria-pressed', String(selected.has(file.path)));
        showBrowserCount();
      };
      button.ondblclick = () => { selected.add(file.path); $('browserAdd').click(); };
      items.push(button);
    }
  }
  $('browserList').replaceChildren(...items);
  showBrowserCount();
}

$('browserForm').onsubmit = event => { event.preventDefault(); browse($('browserPath').value); };
$('browserUp').onclick = () => browserState && browse(browserState.parent);
$('browserHome').onclick = () => browse(browserState?.home || '');
$('closeBrowser').onclick = () => $('browser').close();
$('browserAll').onclick = () => {
  const files = browserState?.files || [];
  const all = files.every(file => selected.has(file.path));
  for (const file of files) all ? selected.delete(file.path) : selected.add(file.path);
  browse(browserState.path);
};
$('browserAdd').onclick = () => {
  if (browserKind === 'folder') {
    settings.output_dir = browserState.path;
    save(); showSettings();
  } else {
    settings.last_dir = browserState.path;
    addPaths([...selected]);
  }
  $('browser').close();
};

// --- キュー ---
const JOB_ICONS = {waiting: ['hourglass', '待ち'], running: ['play', '処理中'], done: ['check', '完了'], failed: ['close', '失敗'], interrupted: ['stop', '中断']};

function jobName(job) {
  if (job.result_dir) return baseName(job.result_dir);
  if (job.options?.output_dir) return baseName(job.options.output_dir);
  return commonName(job.inputs.map(path => ({path, name: baseName(path)})));
}

function renderJobs({jobs, worker}) {
  $('worker').textContent = worker ? '●' : '';
  $('worker').title = worker ? `処理しています（プロセス ${worker}）` : '';
  $('worker').classList.toggle('on', Boolean(worker));
  const rows = [...jobs].reverse().map(job => {
    const row = document.createElement('div');
    row.className = 'job';
    row.dataset.status = job.status;
    const [stateIcon, stateLabel] = JOB_ICONS[job.status] || ['help', job.status];
    row.innerHTML = `<span class="job-state" title="${stateLabel}">${icon(stateIcon)}</span><span class="job-name"></span><span class="job-actions"></span>`;
    row.querySelector('.job-name').textContent = jobName(job);
    row.querySelector('.job-name').title = job.inputs.join('\n');
    const actions = row.querySelector('.job-actions');
    const folder = job.result_dir || job.options?.output_dir;
    if (job.status === 'done' && folder) {
      const open = iconButton(document.createElement('button'), 'folderOpen', '結果のフォルダを開く', folder);
      open.onclick = () => request('/api/reveal', {body: {path: folder}}).catch(error => status(error.message, true));
      actions.append(open);
    }
    if (job.status === 'done' && folder && (job.task === 'corpus' || job.task === 'redo')) {
      const edit = iconButton(document.createElement('button'), 'edit', '書き起こしを直す', folder);
      edit.onclick = () => openEditor(folder);
      actions.append(edit);
    }
    if (job.status === 'failed' || job.status === 'interrupted') {
      const retry = iconButton(document.createElement('button'), 'retry', 'やり直す');
      retry.onclick = () => request('/api/jobs/retry', {body: {ids: [job.id]}}).then(refreshJobs).catch(error => status(error.message, true));
      actions.append(retry);
    }
    if (job.status !== 'running') {
      const remove = iconButton(document.createElement('button'), 'close', '一覧から消す');
      remove.onclick = () => request('/api/jobs/remove', {body: {ids: [job.id]}}).then(refreshJobs).catch(error => status(error.message, true));
      actions.append(remove);
    }
    if (job.status === 'running' || job.status === 'waiting') {
      const bar = document.createElement('div');
      bar.className = 'progress';
      bar.innerHTML = `<i style="width:${Math.round((job.progress || 0) * 100)}%"></i>`;
      row.append(bar);
    }
    const detail = document.createElement('div');
    detail.className = 'job-detail';
    detail.textContent = job.error || job.message || '';
    if (detail.textContent) row.append(detail);
    return row;
  });
  $('jobs').replaceChildren(...rows);
}

async function refreshJobs() {
  if (stopped) return;
  try {
    renderJobs(await request('/api/jobs'));
  } catch (error) {
    // サーバが止まったとき
  }
}

$('clearFinished').onclick = () => request('/api/jobs/clear', {body: {}}).then(refreshJobs).catch(error => status(error.message, true));

$('run').onclick = async () => {
  $('run').disabled = true;
  const model = models.find(item => item.model_name === settings.model_name);
  try {
    const {added} = await request('/api/jobs', {body: {
      recordings: recordings.map(rec => rec.files.map(file => file.path)),
      settings: {...settings, beam_size: model?.beam_size ?? null},
    }});
    recordings = [];
    save(); render();
    status(`${added.length} 件をキューに入れました`);
    refreshJobs();
  } catch (error) {
    status(error.message, true);
  } finally {
    render();
  }
};

// --- 書き起こしの修正（IPU.csv を表で直し、音声で確かめ、解析と書き出しをやり直す）---
// 書き出す形式のボタンに出す短い札
const EXPORT_TEXT = {eaf: 'EAF', textgrid: 'TextGrid', ca: 'CA', stats: '統計'};

let editing = null;    // {dir, hidden, rows, formats, context_margin, low_confidence}
let editingView = [];  // 表に出す順（editing.rows の添え字）
let editingRow = -1;   // 選んでいる発話（editing.rows の添え字）
let editingDirty = false;

function editorStatus(text = '', error = false) {
  $('editorStatus').textContent = text;
  $('editorStatus').classList.toggle('error', error);
}

const fixed = value => (typeof value === 'number' ? value.toFixed(3) : '');

function hint(text) {
  const element = document.createElement('p');
  element.className = 'detail-hint';
  element.textContent = text;
  return element;
}

function sortView() {
  const rows = editing.rows;
  const byTime = (a, b) => (rows[a].start ?? 0) - (rows[b].start ?? 0) || String(rows[a].speaker).localeCompare(String(rows[b].speaker));
  editingView = rows.map((_, index) => index);
  if (settings.order === 'confidence') {
    // 生成トークン確率の低い（怪しい）発話から。確率のないものは最後
    editingView.sort((a, b) => {
      const first = rows[a].confidence, second = rows[b].confidence;
      if (first === null && second === null) return byTime(a, b);
      if (first === null) return 1;
      if (second === null) return -1;
      return first - second || byTime(a, b);
    });
  } else {
    editingView.sort(byTime);
  }
}

function cell(index, key, type, label) {
  const input = document.createElement('input');
  input.className = `cell ${key}`;
  input.type = type;
  input.setAttribute('aria-label', label);
  if (type === 'number') { input.step = '0.001'; input.min = '0'; }
  // 重なって書き起こせなかった区間は中身が空なので、空欄だと分かるようにしておく
  if (key === 'text') input.placeholder = '（書き起こしなし）';
  const value = editing.rows[index][key];
  input.value = value === null || value === undefined ? '' : value;
  input.oninput = () => {
    const row = editing.rows[index];
    if (type === 'number') {
      const number = parseFloat(input.value);
      row[key] = Number.isFinite(number) ? number : null;
    } else {
      row[key] = input.value;
    }
    if (key === 'text') row.scores = null;  // 直した文には文字ごとの確率がないので、印を消す
    editingDirty = true;
    if (index === editingRow) renderHighlight();
  };
  input.onfocus = () => select(index);
  return input;
}

function renderEditor() {
  const table = $('editorTable');
  $('editorCount').textContent = editing ? `${editing.rows.length}` : '';
  for (const id of ['editorSave', 'editorRedo', 'editorAdd', 'editorStats', 'editorExportButton']) $(id).disabled = !editing;
  if (!editing) { table.replaceChildren(); $('editorDetail').replaceChildren(); return; }
  const head = document.createElement('div');
  head.className = 'editor-row head';
  head.innerHTML = '<span>話者</span><span>開始（秒）</span><span>終了（秒）</span><span>書き起こし</span><span title="その発話でいちばん低い生成トークン確率">確率</span><span></span>';
  const rows = editingView.map(index => {
    const row = editing.rows[index];
    const element = document.createElement('div');
    element.className = 'editor-row';
    element.dataset.index = index;
    element.setAttribute('aria-selected', String(index === editingRow));
    const score = document.createElement('span');
    score.className = 'cell score';
    score.textContent = row.confidence === null ? '' : row.confidence.toFixed(3);
    if (row.confidence !== null && row.confidence < editing.low_confidence) score.classList.add('low');
    const remove = iconButton(document.createElement('button'), 'close', 'この発話を消す');
    remove.onclick = () => {
      editing.rows.splice(index, 1);
      if (editingRow > index) editingRow -= 1;
      else if (editingRow === index) editingRow = Math.min(index, editing.rows.length - 1);
      editingDirty = true;
      sortView(); renderEditor(); renderDetail();
    };
    element.append(cell(index, 'speaker', 'text', '話者'), cell(index, 'start', 'number', '開始（秒）'),
                   cell(index, 'end', 'number', '終了（秒）'), cell(index, 'text', 'text', '書き起こし'), score, remove);
    return element;
  });
  table.replaceChildren(head, ...rows);
}

function select(index) {
  if (index === editingRow) return;
  editingRow = index;
  for (const element of $('editorTable').querySelectorAll('.editor-row[data-index]')) {
    element.setAttribute('aria-selected', String(Number(element.dataset.index) === index));
  }
  renderDetail();
}

function scrollToRow(index) {
  $('editorTable').querySelector(`.editor-row[data-index="${index}"]`)?.scrollIntoView({block: 'nearest'});
}

function clipUrl(row, whole) {
  const query = new URLSearchParams({dir: editing.dir, speaker: row.speaker ?? '', start: String(row.start ?? 0), end: String(row.end ?? 0)});
  if (whole) query.set('whole', '1');
  return '/api/clip?' + query;
}

function audioElement(url) {
  const audio = document.createElement('audio');
  audio.controls = true;
  audio.preload = 'none';  // 再生を押したときに読む（長い会話でも開くのが遅くならない）
  audio.src = url;
  audio.onerror = () => editorStatus('音声を読めませんでした。録音のファイルを動かしていないか確かめてください', true);
  return audio;
}

// 文字ごとの生成トークン確率が低いところに印を付ける（書き起こしを直すと確率がなくなるので消える）
function renderHighlight() {
  const box = $('editorHighlight');
  if (!box) return;
  const row = editing.rows[editingRow];
  const chars = [...(row?.text || '')];
  const scores = Array.isArray(row?.scores) && row.scores.length === chars.length ? row.scores : null;
  box.hidden = !scores;
  if (!scores) return;
  box.replaceChildren(...chars.map((char, position) => {
    const score = scores[position];
    const element = document.createElement('span');
    element.textContent = char;
    if (typeof score === 'number' && score >= 0 && score < editing.low_confidence) {
      element.className = 'low';
      element.title = `生成トークン確率 ${score.toFixed(2)}`;
    }
    return element;
  }));
}

function contextList(row) {
  const margin = editing.context_margin;
  const list = document.createElement('div');
  list.className = 'context-list';
  const near = editing.rows
    .map((item, index) => ({item, index}))
    .filter(({item, index}) => index === editingRow
      || (typeof item.start === 'number' && typeof item.end === 'number'
          && item.start < (row.end ?? 0) + margin && item.end > (row.start ?? 0) - margin))
    .sort((a, b) => (a.item.start ?? 0) - (b.item.start ?? 0));
  list.replaceChildren(...near.map(({item, index}) => {
    const line = document.createElement('button');
    line.type = 'button';
    line.className = 'context-row';
    line.setAttribute('aria-selected', String(index === editingRow));
    line.innerHTML = '<span class="context-time"></span><span class="speaker"></span><span class="context-text"></span>';
    line.querySelector('.context-time').textContent = fixed(item.start);
    line.querySelector('.speaker').textContent = item.speaker;
    line.querySelector('.context-text').textContent = item.text;
    line.onclick = () => { select(index); scrollToRow(index); };
    return line;
  }));
  return list;
}

function renderDetail() {
  const box = $('editorDetail');
  const row = editing && editingRow >= 0 ? editing.rows[editingRow] : null;
  if (!row) { box.replaceChildren(); return; }
  const title = document.createElement('div');
  title.className = 'detail-title';
  title.textContent = `${row.speaker} ${fixed(row.start)} 〜 ${fixed(row.end)} 秒`;
  const highlight = document.createElement('p');
  highlight.id = 'editorHighlight';
  highlight.className = 'detail-text';
  box.replaceChildren(
    title,
    hint(`色の付いた文字は、生成トークン確率が ${Math.round(editing.low_confidence * 100)}% 未満です`),
    highlight,
    hint('選んだ発話の音声'), audioElement(clipUrl(row, false)),
    hint(`前後 ${editing.context_margin} 秒を含む、全話者の音声`), audioElement(clipUrl(row, true)),
    hint('前後の発話'), contextList(row),
  );
  renderHighlight();
  // 確率がないときは、説明も隠す
  box.querySelector('.detail-hint').hidden = $('editorHighlight').hidden;
}

async function loadEditing(dir, {report = true, keepRow = false} = {}) {
  try {
    const data = await request('/api/editing?dir=' + encodeURIComponent(dir || ''));
    const previous = keepRow ? editingRow : -1;
    editing = data;
    editingDirty = false;
    settings.editing_dir = editing.dir;
    save();
    $('editorDir').value = editing.dir;
    editingRow = editing.rows.length ? Math.min(Math.max(previous, 0), editing.rows.length - 1) : -1;
    sortView(); renderEditor(); renderDetail();
    if (report) editorStatus(`${editing.rows.length} 件の発話を読み込みました${editing.hidden ? '（隠しフォルダの CSV を出しました）' : ''}`);
  } catch (error) {
    editorStatus(error.message, true);
  }
}

function openEditor(dir) {
  if (!$('editor').open) $('editor').showModal();
  const target = dir || settings.editing_dir;
  if (target && (!editing || editing.dir !== target)) loadEditing(target);
  else if (!editing) editorStatus('IPU.csv のあるフォルダを選んでください');
}

async function saveEditing(redo) {
  if (!editing) return;
  const buttons = [$('editorSave'), $('editorRedo')];
  for (const button of buttons) button.disabled = true;
  try {
    const result = await request('/api/editing/save', {
      body: {dir: editing.dir, hidden: editing.hidden, rows: editing.rows, redo},
    });
    editingDirty = false;
    const backup = result.backup ? `（元のファイルの控え: ${result.backup}）` : '';
    editorStatus(`保存しました${backup}${redo ? '。やり直しをキューに入れました' : ''}`);
    if (redo) refreshJobs();
    await loadEditing(editing.dir, {report: false, keepRow: true});
  } catch (error) {
    editorStatus(error.message, true);
  } finally {
    for (const button of buttons) button.disabled = false;
  }
}

function renderStats(tables) {
  const body = $('statsBody');
  if (!tables || !tables.length) {
    body.replaceChildren(hint('基礎統計量はまだありません。「書き出す」で「統計」を選ぶと作れます'));
    return;
  }
  body.replaceChildren(...tables.flatMap(table => {
    const title = document.createElement('h3');
    title.textContent = table.title;
    const element = document.createElement('table');
    element.className = 'stats-table';
    const head = document.createElement('tr');
    head.append(...table.columns.map(name => {
      const th = document.createElement('th');
      th.textContent = name;
      return th;
    }));
    const rows = table.rows.map(values => {
      const line = document.createElement('tr');
      line.append(...values.map(value => {
        const field = document.createElement('td');
        field.textContent = typeof value === 'number' && !Number.isInteger(value) ? value.toFixed(3) : value;
        return field;
      }));
      return line;
    });
    element.append(head, ...rows);
    return [title, element];
  }));
}

function renderExportFormats() {
  $('exportFormats').replaceChildren(...Object.entries(editing?.formats || {}).map(([name, label]) => {
    const button = iconButton(document.createElement('button'), 'download', label, '', EXPORT_TEXT[name] || name);
    button.classList.add('toggle');
    button.setAttribute('aria-pressed', String(settings.export_formats.includes(name)));
    button.onclick = () => {
      settings.export_formats = settings.export_formats.includes(name)
        ? settings.export_formats.filter(item => item !== name)
        : [...settings.export_formats, name];
      save();
      button.setAttribute('aria-pressed', String(settings.export_formats.includes(name)));
    };
    return button;
  }));
}

$('review').onclick = () => openEditor();
$('closeEditor').onclick = () => {
  if (editingDirty && !window.confirm('保存していない直しがあります。閉じますか？')) return;
  $('editor').close();
};
$('editorForm').onsubmit = event => { event.preventDefault(); loadEditing($('editorDir').value); };
$('editorPick').onclick = async () => {
  const paths = await systemPick('folder', $('editorDir').value || settings.editing_dir || settings.output_dir);
  if (paths === null) editorStatus('フォルダのパスを欄に書いて、読み込んでください');
  else if (paths.length) loadEditing(paths[0]);
};
for (const button of document.querySelectorAll('[data-order]')) {
  button.onclick = () => {
    settings.order = button.dataset.order;
    save();
    pressed(document.querySelectorAll('[data-order]'), item => item.dataset.order === settings.order);
    if (editing) { sortView(); renderEditor(); }
  };
}
$('editorAdd').onclick = () => {
  if (!editing) return;
  const base = editing.rows[editingRow];
  const start = base && typeof base.end === 'number' ? base.end : 0;
  editing.rows.push({speaker: base ? base.speaker : 'A', start, end: start + 1, text: '', confidence: null, scores: null});
  editingRow = editing.rows.length - 1;
  editingDirty = true;
  sortView(); renderEditor(); renderDetail(); scrollToRow(editingRow);
};
$('editorSave').onclick = () => saveEditing(false);
$('editorRedo').onclick = () => saveEditing(true);
$('editorStats').onclick = () => { renderStats(editing?.stats); $('statsDialog').showModal(); };
$('closeStats').onclick = () => $('statsDialog').close();
$('editorExportButton').onclick = () => { renderExportFormats(); $('exportDialog').showModal(); };
$('closeExport').onclick = () => $('exportDialog').close();
$('exportRun').onclick = async () => {
  if (!editing) return;
  $('exportRun').disabled = true;
  try {
    const result = await request('/api/editing/export', {
      body: {dir: editing.dir, hidden: editing.hidden, formats: settings.export_formats},
    });
    editing.stats = result.stats;
    editorStatus('書き出しました: ' + Object.values(result.written).map(baseName).join('、'));
    $('exportDialog').close();
  } catch (error) {
    editorStatus(error.message, true);
  } finally {
    $('exportRun').disabled = false;
  }
};

// --- 終了・使い方 ---
$('shutdown').onclick = async () => {
  if (!window.confirm('とらのすけを終了しますか？\nキューに入れた処理は、終了したあとも続きます。')) return;
  try {
    await request('/api/shutdown', {body: {}});
  } catch (error) {
    // 止まる途中で接続が切れても終了している
  }
  stopped = true;
  document.querySelectorAll('button, input, select, textarea').forEach(element => { element.disabled = true; });
  status('とらのすけを終了しました。この画面は閉じてかまいません。');
};

const inline = name => `<span class="inline-icon">${icon(name, 16)}</span>`;
$('helpBody').innerHTML = `
<h3>1. 録音を並べる</h3>
<ul>
  <li>${inline('addAudio')} ファイルを選ぶ、${inline('addFolder')} フォルダの中を見て選ぶ、または上の欄にパスを書いて ${inline('plus')}（フォルダを書くと中の音声・動画をすべて追加）。</li>
  <li>話者ごとに別々のマイクで録ったファイルは、1 つの録音にまとめます。${inline('wand')} は名前（例: 会話1_A.wav・会話1_B.wav）でまとめ、${inline('group')} は選んだものをすべて 1 つに、${inline('single')} は 1 ファイルずつ別の録音にします。</li>
  <li>あとから ${inline('merge')} で上の録音とまとめ、${inline('split')} で分けられます。カードの丸い文字（A・B…）が話者です。</li>
</ul>
<h3>2. 設定</h3>
<ul>
  <li>する処理: ${inline('corpus')} コーパス作成（書き起こしから書き出しまでひと通り）、${inline('bleed')} 回り込み除去だけ、${inline('noise')} ノイズ除去だけ。あとの 2 つは wav を作るだけなので、音を聞き比べたいときに使います。</li>
  <li>録り方: ${inline('wand')} 自動、${inline('mixed')} 全員を 1 本で録った、${inline('channels')} 1 つのファイルの各チャンネルが 1 人ずつ。話者ごとのファイルが 2 本以上ある録音は、いつも「話者ごとのファイル」として処理します。</li>
  <li>${inline('bleed')} 1 人 1 マイクのとき、ほかの人の声の回り込みを取り除きます（書き起こしの誤りが減ります。勧めます）。</li>
  <li>${inline('noise')} ノイズ除去（空調・サーという音・電源のハムなど、ずっと鳴っている音を小さくする）。GPU か MPS があれば MossFormerGAN（上限 12dB）、なければ ffmpeg の afftdn2 を使います。<b>書き起こしは良くならない</b>ので既定では行いません（2026-12 の比較。F0 や句末の音調を見たいとき、雑音が大きすぎて発話が見つからないときに使います）。回り込み除去のあとにかけます。</li>
  <li>${inline('people')} 話者の人数（0 は自動）。${inline('note')} 文脈（話題・人名・専門用語）。</li>
  <li>書き出す形式: CSV（表）と EAF（ELAN）。EAF には音声へのリンクが入るので、ELAN で開くとすぐ再生できます。CSV を選ばなくても、直すときのために出力の中の隠しフォルダ（.tranosuke）に残します。</li>
  <li>${inline('output')} 出力先。録音ごとに「録音の名前」のフォルダを作ります。空なら入力ファイルと同じフォルダです。</li>
</ul>
<h3>3. ${inline('play')} で始める</h3>
<ul>
  <li>録音は上から順にキューに入り、1 件ずつ処理されます。とらのすけを閉じても処理は続き、次に開いたときに結果が見られます。</li>
  <li>${inline('folderOpen')} 結果のフォルダを開く、${inline('edit')} 書き起こしを直す、${inline('retry')} 失敗したものをやり直す、${inline('broom')} 終わったものを一覧から片づける。</li>
</ul>
<h3>4. ${inline('edit')} 書き起こしを直す</h3>
<ul>
  <li>上の ${inline('edit')}、またはキューの完了したジョブの ${inline('edit')} で開きます。作業用フォルダ（IPU.csv のあるフォルダ）を読み込むと、発話が表になります。</li>
  <li>話者・開始と終了の時刻・書き起こしを直し、${inline('plus')} で発話を足し、行の ${inline('close')} で消せます。${inline('analyze')} を押すと、書き起こしの怪しい順（生成トークン確率の低い順）に並びます。</li>
  <li>発話を選ぶと右に出ます: 確率の低い文字の印、その発話の音声、前後 5 秒を含む全話者の音声、前後の発話。</li>
  <li>${inline('save')} 保存（元の IPU.csv は日時つきの控えを残します）。${inline('retry')} 保存してやり直す（直した発話だけ形態素解析とアラインメントをやり直し、書き出しも作り直します。キューで進みます）。</li>
  <li>${inline('download')} 書き出す（ELAN・Praat・会話分析の書式・基礎統計量）、${inline('stats')} 基礎統計量を見る。</li>
  <li>数字や記号は、形態素解析で扱えるように読みへ直して保存します（例: 3時 → 三時）。</li>
  <li>ほかの人の発話にすっぽり入っていて書き起こせなかった区間は、中身が空・確率 0 で並びます。音を聞いて埋めてください。</li>
</ul>`;
$('help').onclick = () => $('helpDialog').showModal();
$('closeHelp').onclick = () => $('helpDialog').close();

// --- 始める ---
applyIcons();
(async () => {
  try {
    const info = await request('/api/info');
    models = info.models;
    $('model').replaceChildren(...models.map(model => new Option(model.label, model.model_name)));
    if (!models.some(model => model.model_name === settings.model_name)) settings.model_name = models[0]?.model_name;
    if (info.model_errors?.length) status(info.model_errors.join(' / '), true);
  } catch (error) {
    status(error.message, true);
  }
  showSettings();
  pressed(document.querySelectorAll('[data-order]'), button => button.dataset.order === settings.order);
  renderEditor();
  render();
  refreshJobs();
  setInterval(refreshJobs, 2000);
})();

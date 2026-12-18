// とらのすけの画面。録音（1 つ、または話者ごとの複数のファイル）を並べ、共通の設定で、まとめてキューに入れる。
import { applyIcons, icon, iconButton } from '/icons.js';

const $ = id => document.getElementById(id);
const SETTINGS_KEY = 'tranosuke-settings';
const RECORDINGS_KEY = 'tranosuke-recordings';
const SPEAKERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

let recordings = JSON.parse(localStorage.getItem(RECORDINGS_KEY) || '[]');  // [{files: [{path, name, ok}]}]
let settings = Object.assign({
  group: 'auto', recording_mode: 'auto', remove_bleed: true, model_name: 'ruby-subtitle',
  num_speakers: 0, context: '', formats: ['csv', 'eaf'], output_dir: '', last_dir: '',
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
// 札のないファイル（sample_cafe_denoised.wav など）はまとめない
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

async function systemPick(kind) {
  try {
    const result = await request('/api/pick', {body: {kind, start: kind === 'folder' ? settings.output_dir || settings.last_dir : settings.last_dir}});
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
  <li>録り方: ${inline('wand')} 自動、${inline('mixed')} 全員を 1 本で録った、${inline('channels')} 1 つのファイルの各チャンネルが 1 人ずつ。話者ごとのファイルが 2 本以上ある録音は、いつも「話者ごとのファイル」として処理します。</li>
  <li>${inline('bleed')} 1 人 1 マイクのとき、ほかの人の声の回り込みを取り除きます（書き起こしの誤りが減ります。勧めます）。</li>
  <li>${inline('people')} 話者の人数（0 は自動）。${inline('note')} 文脈（話題・人名・専門用語）。</li>
  <li>書き出す形式: CSV（表）と EAF（ELAN）。EAF には音声へのリンクが入るので、ELAN で開くとすぐ再生できます。CSV を選ばなくても、直すときのために出力の中の隠しフォルダ（.tranosuke）に残します。</li>
  <li>${inline('output')} 出力先。録音ごとに「録音の名前」のフォルダを作ります。空なら入力ファイルと同じフォルダです。</li>
</ul>
<h3>3. ${inline('play')} で始める</h3>
<ul>
  <li>録音は上から順にキューに入り、1 件ずつ処理されます。とらのすけを閉じても処理は続き、次に開いたときに結果が見られます。</li>
  <li>${inline('folderOpen')} 結果のフォルダを開く、${inline('retry')} 失敗したものをやり直す、${inline('broom')} 終わったものを一覧から片づける。</li>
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
  render();
  refreshJobs();
  setInterval(refreshJobs, 2000);
})();

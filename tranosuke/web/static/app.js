// とらのすけの画面。左の一覧で処理を選び、右で入れるもの・設定を決めて始める。処理は 1 件ずつ。
import { applyIcons, icon, iconButton } from '/icons.js';

const $ = id => document.getElementById(id);
const SETTINGS_KEY = 'tranosuke-settings';
const INPUTS_KEY = 'tranosuke-inputs';
const SPEAKERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
// 画面の言葉（日本語か英語）。右上のボタンで切り替え、読み込み直す
const LANG_KEY = 'tranosuke-lang';
// アドレスに ?lang=en（または ja）を付けても選べる（選んだものは次からも使う）
const langParam = new URLSearchParams(location.search).get('lang');
if (langParam === 'en' || langParam === 'ja') localStorage.setItem(LANG_KEY, langParam);
const lang = localStorage.getItem(LANG_KEY) === 'en' ? 'en' : 'ja';
const L = (ja, en) => (lang === 'en' ? en : ja);
const LIST = L('、', ', ');   // 名前を並べるときの区切り

// --- 処理の一覧 ---
// inputs: 入れるもの（下の SLOTS の名前）。settings: 出す設定（下の FIELDS の名前）。
// outputs: named なら出力先の中に「録音の名前」のフォルダを作り、plain なら出力先にそのまま書く
const TASKS = [
  {id: 'corpus', group: L('まとめて', 'All in one'), icon: 'corpus', label: L('コーパスを作る', 'Build a corpus'),
   lead: L('会話の音声や動画から、書き起こし・形態素解析・音素と単語のアラインメント・書き出しまで、ひと通り行います。',
           'From conversation audio or video, runs everything: transcription, morphological analysis, phoneme and word alignment, and export.'),
   inputs: ['media'], settings: ['recording_mode', 'remove_bleed', 'denoise', 'model_name', 'num_speakers', 'context', 'formats', 'output_dir'],
   outputs: 'named'},
  {id: 'convert', group: L('音声の準備', 'Prepare audio'), icon: 'convert', label: L('wav に変換', 'Convert to wav'),
   lead: L('音声や動画を 16 kHz の wav にします。複数チャンネルのファイルなら、チャンネルごとの wav も作ります。',
           'Converts audio or video to 16 kHz wav. For a multichannel file, also writes one wav per channel.'),
   inputs: ['media'], settings: ['split_channels', 'output_dir'], outputs: 'plain'},
  {id: 'bleed', icon: 'bleed', label: L('回り込み除去', 'Remove crosstalk'),
   lead: L('1 人 1 マイクで同時に録ったファイルから、ほかの人の声が自分のマイクに入った分（回り込み）を取り除きます。',
           'From files recorded at the same time with one microphone per person, removes the other people\'s voices that leaked into each microphone (crosstalk).'),
   inputs: ['media'], settings: ['output_dir'], outputs: 'named', minMedia: 2},
  {id: 'denoise', icon: 'noise', label: L('ノイズ除去', 'Remove noise'),
   lead: L('空調の音・サーという音・電源のハムなど、ずっと鳴っている音を小さくします。書き起こしは良くならないので、F0 や句末の音調を見たいときに使います。',
           'Reduces steady sounds such as air conditioning, hiss and mains hum. It does not improve transcription; use it when you want to look at F0 or phrase-final intonation.'),
   inputs: ['media'], settings: ['denoise_method', 'output_dir'], outputs: 'named'},
  {id: 'transcribe', group: L('書き起こし', 'Transcription'), icon: 'transcribe', label: L('書き起こす', 'Transcribe'),
   lead: L('話者分離と書き起こしをして、IPU.csv を作ります。書き起こしを直してから解析したいときに使います。',
           'Runs speaker diarization and transcription and writes IPU.csv. Use it when you want to fix the transcript before analysis.'),
   inputs: ['media'], settings: ['recording_mode', 'remove_bleed', 'model_name', 'num_speakers', 'context', 'output_dir'], outputs: 'named'},
  {id: 'editor', icon: 'edit', label: L('書き起こしを直す', 'Fix the transcript'), view: 'editor'},
  {id: 'normalize', icon: 'wand', label: L('書き起こしを整える', 'Clean up the transcript'),
   lead: L('IPU.csv の数字や記号を読みに直し（例: 3時 → 三時）、空になった発話と短すぎる発話を除きます。自分で作った IPU.csv や古い IPU.csv を解析する前に使います。元のファイルは日時つきの控えを残して上書きします。',
           'Rewrites numbers and symbols in IPU.csv as their readings (e.g. 3時 → 三時) and drops utterances that became empty or are too short. Use it before analysing an IPU.csv you made yourself or an old one. The file is overwritten, and a dated backup of the original is kept.'),
   inputs: ['ipu'], settings: ['min_ipu_ms']},
  {id: 'morph', group: L('解析', 'Analysis'), icon: 'morph', label: L('形態素解析', 'Morphological analysis'),
   lead: L('IPU.csv の書き起こしを形態素に分け、読みと音素を付けた morpheme.csv を作ります（UniDic-CSJ）。',
           'Splits the transcript in IPU.csv into morphemes and writes morpheme.csv with readings and phonemes (UniDic-CSJ).'),
   inputs: ['ipu'], settings: ['output_dir'], outputs: 'plain'},
  {id: 'align', icon: 'align', label: L('アラインメント', 'Alignment'),
   lead: L('IPU.csv と音声から、音素・単語・モーラの時刻を求めます（強制アラインメント）。morpheme.csv がなければ、先に形態素解析もします。',
           'Finds the times of phonemes, words and morae from IPU.csv and the audio (forced alignment). Without morpheme.csv, morphological analysis runs first.'),
   inputs: ['ipu', 'morpheme', 'media'], settings: ['output_dir'], outputs: 'plain'},
  {id: 'luu', icon: 'luu', label: L('LUU を作る', 'Build LUUs'),
   lead: L('アラインメントでできた word.csv から、長い発話単位（LUU）を作ります。『発話単位ラベリングマニュアル』の規則のうち、品詞・活用形とポーズ・話者交替で決められるものを使います。',
           'Builds long utterance units (LUUs) from the word.csv made by alignment. It uses the rules of the Utterance Unit Labeling Manual that can be decided from part of speech, conjugation form, pauses and turn changes.'),
   inputs: ['word'], settings: ['output_dir'], outputs: 'plain',
   rules: {
     split: [
       [L('感動詞の後（うん・はい・へえ）。同じ感動詞の繰り返しは 1 つにまとめる',
          'After an interjection (うん, はい, へえ). Repeats of the same interjection make one unit'), 'INTERJECTION'],
       [L('文末の述語・終助詞の後（行くんですか・すごいよね）。引用（〜と思う）と連体形では区切らない',
          'After a sentence-final predicate or final particle (行くんですか, すごいよね). Not before a quotation (〜と思う) or after an attributive form'), 'SENTENCE_END'],
       [L('「が・けど・し」の後', 'After が, けど or し'), 'STRONG_CLAUSE'],
       [L('「から・て・たら」などの後で、同じ人の感動詞・接続詞が続くか、話者交替が起きたとき',
          'After から, て, たら and the like, when the same person goes on with an interjection or a conjunction, or the turn changes'), 'WEAK_CLAUSE'],
       [L('「そうそう・そうか・なるほど」の後', 'After そうそう, そうか or なるほど'), 'RESPONSE'],
       [L('ポーズの間に、ほかの人があいづち以外を話し始めたとき（話者交替）',
          'When someone else starts saying more than a backchannel during the pause (turn change)'), 'TURN'],
       [L('ポーズの後に「だよね」などを付け足したとき、その前', 'Before an addition such as だよね after a pause'), 'ADDITION'],
       [L('「〜のは」「〜ことは」の後にポーズが続くとき', 'After 〜のは or 〜ことは followed by a pause'), 'TOPIC'],
     ],
     cannot: [
       L('笑いなどの非言語音（X）と、言いさし（F）。書き起こしに印がないため。ただし話者交替の前の言い止めは TURN で区切る',
         'Nonverbal sounds such as laughter (X) and abandoned utterances (F), because the transcript does not mark them. A stop right before a turn change is still split as TURN'),
       L('話者交替のない体言止めや「名詞＋ね」（「外ではね」）。間投的な「あのね」と形で区別できないため',
         'Noun endings and noun + ね (外ではね) without a turn change, because their form cannot be told apart from an interjectory あのね'),
       L('引用節・連体節・挿入・言い直しの中の文末表現（引用の助詞が続くときと、連体形のときを除く）',
         'Sentence-final expressions inside quotations, relative clauses, insertions and restarts (except when a quotation particle follows or the form is attributive)'),
       L('倒置、話題の切れ目、まとめ表現、発話途中の働き掛けや応答',
         'Inversions, topic breaks, summarizing expressions, and appeals or responses in the middle of an utterance'),
     ],
   }},
  {id: 'export', group: L('仕上げ', 'Finish'), icon: 'download', label: L('書き出す', 'Export'),
   lead: L('作業用フォルダの CSV を、ELAN（EAF）・Praat（TextGrid）・会話分析の書式に書き出します。',
           'Exports the CSV files in the working folder to ELAN (EAF), Praat (TextGrid) and conversation-analysis formats.'),
   inputs: ['folder'], settings: ['export_formats']},
  {id: 'anonymize', icon: 'redact', label: L('伏せ字にする', 'Anonymize'),
   lead: L('音声を聞いて伏せたい区間を決め、その時間をピー音に置き換えたコピーを、作業用フォルダの anonymized/ に作ります。固有名詞などの候補の語を選ぶと、書き起こしも ■ にします。公開する前には、候補に出なかった名前や内容も確かめてください。',
           'Listen to the audio and choose spans to hide; a copy with those times replaced by a beep is written to anonymized/ in the working folder. Choosing candidate words such as proper nouns also turns them into ■ in the transcript. Before publishing, also check for names and content that were not offered as candidates.'),
   inputs: ['folder'], settings: ['all_words'], candidates: true},
  {id: 'check_model', group: L('モデル', 'Models'), icon: 'flask', label: L('自分のモデルを試す', 'Try your own model'),
   lead: L('tranosuke.yaml を置いた自分のモデルで、音声の先頭 60 秒を 10 秒ずつ書き起こし、モデルの生の出力と後処理後の文を並べます。',
           'Transcribes the first 60 seconds of the audio in 10-second pieces with your own model (a folder with tranosuke.yaml) and shows the raw model output next to the post-processed text.'),
   inputs: ['model', 'media'], settings: []},
];
const taskById = Object.fromEntries(TASKS.map(task => [task.id, task]));

// 入れるもの。kind は選ぶものの種類（media: 音声・動画、csv: 表、folder: フォルダ）
const SLOTS = {
  media: {kind: 'media', multiple: true, label: L('会話の音声・動画', 'Conversation audio or video')},
  ipu: {kind: 'csv', label: 'IPU.csv', hint: L('発話の表（列: speaker・startTime・endTime・IPU など。とらのすけが作ったものと同じ形）',
                                              'Table of utterances (columns speaker, startTime, endTime, IPU and so on, as Tranosuke makes it)')},
  morpheme: {kind: 'csv', label: 'morpheme.csv', optional: true, hint: L('任意。なければ IPU.csv から形態素解析します',
                                                                         'Optional. Without it, IPU.csv is analysed first')},
  word: {kind: 'csv', label: 'word.csv', hint: L('アラインメントでできた単語の表', 'Word table made by alignment')},
  folder: {kind: 'folder', label: L('作業用フォルダ', 'Working folder'), hint: L('IPU.csv などがあるフォルダ（コーパスを作ったときの出力先）',
                                                                              'Folder with IPU.csv and the other files (where the corpus was written)')},
  model: {kind: 'folder', label: L('モデルのフォルダ', 'Model folder'), hint: L('tranosuke.yaml を置いたフォルダ', 'Folder with tranosuke.yaml')},
};
// 処理ごとの、音声・動画の説明
const PER_MIC = L('一つの会話を個別のピンマイクで録った場合は、全て入れてください（入れた順に話者 A・B・C…）。',
                  'If one conversation was recorded with a separate lapel microphone per person, add all of the files (speakers A, B, C… in the order added).');
const MEDIA_HINTS = {
  corpus: PER_MIC,
  transcribe: PER_MIC,
  convert: L('何本でも入れられます。1 本ずつ wav にします。', 'Add as many as you like. Each one becomes a wav.'),
  bleed: L('同じ会話を同時に録った、話者ごとのファイルを 2 本以上入れてください。',
           'Add two or more files, one per speaker, recorded at the same time in the same conversation.'),
  denoise: L('何本でも入れられます。1 本ずつノイズを取り除きます。', 'Add as many as you like. Noise is removed from each one.'),
  align: L('1 本の音声、または IPU.csv の話者と同じ数の話者ごとの音声（話者の名前の順に A・B・C…）。',
           'One audio file, or one file per speaker in IPU.csv (A, B, C… in the order of the speaker names).'),
  check_model: L('任意。入れなければ、付属のサンプル音声（sample/sample.wav）で試します。',
                 'Optional. Without it, the bundled sample (sample/sample.wav) is used.'),
};
// サーバが日本語で返す名前の英語（自分で足したモデルは、サーバの名前のまま）
const MODEL_LABELS = {
  'ruby-subtitle': 'Ruby-ASR for subtitles (subtitle)', 'ruby-verbatim': 'Ruby-ASR verbatim (verbatim)',
  turbo: 'Whisper turbo (speed first)', 'large-v3': 'Whisper large-v3 (quality first)',
};
const FORMAT_LABELS = {eaf: 'ELAN (.eaf)', textgrid: 'Praat (.TextGrid)', ca: 'Conversation-analysis format (_ca.txt)'};
const modelLabel = model => L(model.label, MODEL_LABELS[model.model_name] || model.label);
const formatLabel = (name, label) => L(label, FORMAT_LABELS[name] || label);
const MEDIA_OPTIONAL = new Set(['check_model']);

let settings = Object.assign({
  task: 'corpus', recording_mode: 'auto', remove_bleed: true, denoise: false, denoise_method: 'auto',
  model_name: 'ruby-subtitle', num_speakers: 0, context: '', formats: ['csv', 'eaf'], output_dir: '',
  split_channels: true, min_ipu_ms: 100, export_formats: ['eaf'], all_words: false,
  last_dir: '', order: 'time',
}, JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}'));
// 入れたもの（処理をまたいで使い回す）。media は [{path, name}]、ほかはパスの文字列
let inputs = Object.assign({media: [], ipu: '', morpheme: '', word: '', folder: '', model: ''},
                           JSON.parse(localStorage.getItem(INPUTS_KEY) || '{}'));
// キューがあったころの保存を片づける
for (const key of ['tranosuke-recordings', 'tranosuke-recording']) localStorage.removeItem(key);
delete settings.group;
// 文脈は会話ごとに違うので、前の値を持ち越さず、開くたびに空から始める
settings.context = '';
// アドレスの # で処理を選べる（例: http://127.0.0.1:8770/#align）
if (taskById[location.hash.slice(1)]) settings.task = location.hash.slice(1);
if (!taskById[settings.task]) settings.task = 'corpus';
if (settings.editing_dir && !inputs.folder) inputs.folder = settings.editing_dir;
delete settings.editing_dir;
// 前に保存した設定に、なくした基礎統計量（stats）が残っていれば外す
settings.export_formats = (settings.export_formats || []).filter(name => name !== 'stats');
if (!settings.export_formats.length) settings.export_formats = ['eaf'];

let models = [];
let exportFormats = {};
let stopped = false;
let job = null;            // いまの（または最後の）処理
let dismissedJob = null;   // 結果を閉じた処理の ID
let candidates = null;     // 伏せ字の画面で読み込んだもの {dir, words, exists, audio: [{key, label, name, duration}]}
const chosenWords = new Set();
let spans = [];            // 時間で指定して伏せる区間 [{start, end, targets: Set(音声のキー)}]（start・end は入力欄の文字）
let activeSpan = -1;       // 「ここを始まりに／終わりに」で時刻を入れる区間
let lastPlayer = null;     // 最後に使った音声の再生バー（区間を足すときの時刻に使う）

async function request(url, options = {}) {
  if (options.body && typeof options.body !== 'string') {
    options = {...options, method: options.method || 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(options.body)};
  }
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `${response.status}`);
  return data;
}

function save() {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify({...settings, context: ''}));
  localStorage.setItem(INPUTS_KEY, JSON.stringify(inputs));
}

const baseName = path => String(path).split(/[\\/]/).pop();
const dirName = path => String(path).replace(/[\\/][^\\/]*$/, '');
const element = (tag, className = '', text = '') => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
};
const button = (iconName, label, hint = '', {primary = false, text = label} = {}) => {
  const node = iconButton(document.createElement('button'), iconName, label, hint, text);
  node.type = 'button';
  if (primary) node.classList.add('primary');
  return node;
};
const running = () => job?.status === 'running';
const currentTask = () => taskById[settings.task];

let message = {text: '', error: false};
function status(text = '', error = false) {
  message = {text, error};
  renderRunbar();
}

// --- 左の一覧 ---
function renderNav() {
  const nav = $('nav');
  const items = [];
  for (const task of TASKS) {
    if (task.group) items.push(element('h2', 'nav-group', task.group));
    const item = element('button', 'nav-item');
    item.type = 'button';
    item.innerHTML = `${icon(task.icon)}<span></span>`;
    item.querySelector('span').textContent = task.label;
    if (task.id === settings.task) item.setAttribute('aria-current', 'page');
    if (running() && job.task === task.id) item.classList.add('busy');
    item.onclick = () => chooseTask(task.id);
    items.push(item);
  }
  nav.replaceChildren(...items);
}

function chooseTask(id) {
  if (id === settings.task) return;
  if (settings.task === 'editor' && editingDirty && !window.confirm(L('保存していない直しがあります。ほかの画面に移りますか？', 'You have unsaved changes. Leave this screen?'))) return;
  settings.task = id;
  message = {text: '', error: false};
  history.replaceState(null, '', '#' + id);
  save();
  renderAll();
  if (id === 'editor') openEditor(inputs.folder);
}

// --- 入れるもの ---
async function systemPick(kind, start) {
  try {
    const result = await request('/api/pick', {body: {kind, start: start || settings.last_dir}});
    if (result.unsupported) return null;
    return result.paths || [];
  } catch (error) {
    status(error.message, true);
    return [];
  }
}

// OS の窓で選ぶ（使えなければ、とらのすけの中の一覧）。選んだパスを onPick に渡す
async function pickPaths(slot, onPick, start) {
  const kind = slot.kind === 'folder' ? 'folder' : slot.multiple ? 'files' : 'file';
  const paths = await systemPick(kind, start);
  if (paths === null) openBrowser(slot.kind, slot.multiple, onPick, start);
  else if (paths.length) onPick(paths);
}

async function addMedia(paths) {
  try {
    const found = (await request('/api/check', {body: {paths, kind: 'media'}})).files;
    const known = new Set(inputs.media.map(file => file.path));
    const fresh = found.filter(file => file.ok && !known.has(file.path));
    inputs.media.push(...fresh.map(({path, name}) => ({path, name})));
    if (fresh.length) settings.last_dir = dirName(fresh[fresh.length - 1].path);
    const bad = found.filter(file => !file.ok);
    save(); renderInputs();
    status(bad.length ? L('音声や動画として読めないもの: ', 'Not readable as audio or video: ') + bad.map(file => file.name || file.path).join(LIST) : '', Boolean(bad.length));
  } catch (error) {
    status(error.message, true);
  }
}

function setPath(key, path) {
  inputs[key] = path;
  if (path) settings.last_dir = SLOTS[key].kind === 'folder' ? path : dirName(path);
  if (key === 'folder') resetAnonymize();
  save(); renderInputs(); renderCandidates(); renderRunbar();
}

function slotRow(task, key) {
  const slot = SLOTS[key];
  const optional = slot.optional || (key === 'media' && MEDIA_OPTIONAL.has(task.id));
  const row = element('div', 'field');
  const label = element('div', 'field-label', slot.label);
  if (optional) label.append(element('span', 'optional', L('任意', 'optional')));
  const body = element('div', 'field-body');
  const hint = key === 'media' ? MEDIA_HINTS[task.id] : slot.hint;

  if (key === 'media') {
    const list = element('div', 'file-list');
    if (!inputs.media.length) {
      list.append(element('p', 'file-empty', L('まだ入っていません', 'Nothing added yet')));
    }
    const speakerLetters = inputs.media.length > 1 && ['corpus', 'transcribe', 'bleed', 'align'].includes(task.id);
    inputs.media.forEach((file, index) => {
      const line = element('div', 'file-row');
      line.title = file.path;
      if (speakerLetters) {
        const speaker = element('span', 'speaker', SPEAKERS[index] || '?');
        speaker.title = L('話者 ', 'Speaker ') + SPEAKERS[index];
        line.append(speaker);
      }
      line.append(element('span', 'file-name', file.name), element('span', 'file-dir', `\u200e${dirName(file.path)}\u200e`));
      const remove = button('close', L('このファイルを外す', 'Remove this file'), '', {text: ''});
      remove.classList.add('ghost');
      remove.onclick = () => { inputs.media.splice(index, 1); save(); renderInputs(); renderRunbar(); };
      line.append(remove);
      list.append(line);
    });
    const actions = element('div', 'row-actions');
    const pick = button('addAudio', L('ファイルを選ぶ', 'Choose files'));
    pick.onclick = () => pickPaths(slot, addMedia);
    const browseButton = button('addFolder', L('一覧から選ぶ', 'Browse'), L('フォルダの中を見て選びます', 'Look inside folders and choose'));
    browseButton.onclick = () => openBrowser('media', true, addMedia);
    const pathForm = element('form', 'path-row grow');
    const pathInput = element('input');
    pathInput.placeholder = L('パスを書いて Enter（フォルダも可。改行や ; で複数）', 'Type a path and press Enter (folders too; several with new lines or ;)');
    pathInput.setAttribute('aria-label', L('音声・動画のパス', 'Path of audio or video'));
    pathInput.autocomplete = 'off';
    pathForm.append(pathInput);
    pathForm.onsubmit = event => {
      event.preventDefault();
      const paths = pathInput.value.split(/[\n;]+/).map(text => text.trim()).filter(Boolean);
      pathInput.value = '';
      if (paths.length) addMedia(paths);
    };
    pathInput.addEventListener('paste', event => {
      const text = event.clipboardData.getData('text');
      if (text.includes('\n')) {
        event.preventDefault();
        addMedia(text.split(/[\n;]+/).map(line => line.trim()).filter(Boolean));
      }
    });
    actions.append(pick, browseButton, pathForm);
    if (inputs.media.length) {
      const clear = button('trash', L('すべて外す', 'Remove all'));
      clear.classList.add('ghost');
      clear.onclick = () => { inputs.media = []; save(); renderInputs(); renderRunbar(); };
      actions.append(clear);
    }
    body.append(list, actions);
  } else {
    const form = element('form', 'path-row');
    const input = element('input');
    input.value = inputs[key] || '';
    input.placeholder = slot.kind === 'folder' ? L('フォルダのパス', 'Folder path') : L(`${slot.label} のパス`, `Path of ${slot.label}`);
    input.setAttribute('aria-label', slot.label);
    input.autocomplete = 'off';
    input.onchange = () => setPath(key, input.value.trim());
    form.onsubmit = event => { event.preventDefault(); setPath(key, input.value.trim()); };
    const pick = button(slot.kind === 'folder' ? 'folderOpen' : 'note', L('選ぶ', 'Choose'), L(`${slot.label}を選びます`, `Choose the ${slot.label}`));
    pick.onclick = () => pickPaths(slot, paths => setPath(key, paths[0]), inputs[key] ? dirName(inputs[key]) : '');
    form.append(input, pick);
    if (inputs[key]) {
      const clear = button('close', L('外す', 'Remove'), '', {text: ''});
      clear.classList.add('ghost');
      clear.onclick = () => setPath(key, '');
      form.append(clear);
    }
    body.append(form);
  }
  if (hint) body.append(element('p', 'hint', hint));
  row.append(label, body);
  return row;
}

function renderInputs() {
  const task = currentTask();
  if (task.view) return;
  $('inputs').replaceChildren(...task.inputs.map(key => slotRow(task, key)));
}

// --- 設定 ---
function segmented(key, options, onChange) {
  const group = element('div', 'segmented');
  group.setAttribute('role', 'radiogroup');
  for (const [value, label, hint] of options) {
    const choice = element('button', '', label);
    choice.type = 'button';
    choice.setAttribute('aria-pressed', String(settings[key] === value));
    if (hint) choice.title = hint;
    choice.onclick = () => { settings[key] = value; save(); renderSettings(); onChange?.(); };
    group.append(choice);
  }
  return group;
}

function checkbox(key, label, onChange) {
  const wrap = element('label', 'check');
  const input = element('input');
  input.type = 'checkbox';
  input.checked = Boolean(settings[key]);
  input.onchange = () => { settings[key] = input.checked; save(); onChange?.(); };
  wrap.append(input, element('span', '', label));
  return wrap;
}

function multiChoice(key, choices, required) {
  const group = element('div', 'choices');
  for (const [value, label, hint] of choices) {
    const wrap = element('label', 'check');
    if (hint) wrap.title = hint;
    const input = element('input');
    input.type = 'checkbox';
    input.checked = settings[key].includes(value);
    input.onchange = () => {
      const next = input.checked ? [...settings[key], value] : settings[key].filter(item => item !== value);
      if (required && !next.length) { input.checked = true; status(required, true); return; }
      settings[key] = next; save(); renderRunbar();
    };
    wrap.append(input, element('span', '', label));
    group.append(wrap);
  }
  return group;
}

// 設定の行。返すのは [ラベル, 中身, 説明]
const FIELDS = {
  recording_mode: () => [L('録り方', 'Recording'), segmented('recording_mode', [
    ['auto', L('自動で判定', 'Detect'), L('1 つのファイルなら、チャンネルの中身から録り方を判定します', 'For one file, decides from what the channels contain')],
    ['mixed', L('全員を 1 本で録った', 'Everyone on one track'), L('混ぜた音声を話者分離します', 'Diarizes the mixed audio')],
    ['channels', L('チャンネルごとに 1 人', 'One person per channel'), L('1 つのファイルの各チャンネルが 1 人ずつのマイク', 'Each channel of one file is one person\'s microphone')],
  ]), L('話者ごとのファイルを 2 本以上入れたときは、いつも「話者ごとのファイル」として処理します。',
        'When you add two or more files, they are always treated as one file per speaker.')],
  remove_bleed: () => [L('回り込み', 'Crosstalk'), checkbox('remove_bleed', L('1 人 1 マイクのとき、ほかの人の声の回り込みを取り除く', 'With one microphone per person, remove the other people\'s voices that leaked in')),
    L('書き起こしの誤りが減るので、勧めます。', 'Recommended: it reduces transcription errors.')],
  denoise: () => [L('ノイズ', 'Noise'), checkbox('denoise', L('回り込みを取り除いたあとに、ノイズも取り除く', 'Also remove noise after removing crosstalk'), renderSettings),
    L('書き起こしは良くならないので、既定では行いません。', 'Off by default, because it does not improve transcription.')],
  model_name: () => {
    const select = element('select');
    select.setAttribute('aria-label', L('書き起こしのモデル', 'Transcription model'));
    select.append(...models.map(model => new Option(modelLabel(model), model.model_name)));
    select.value = settings.model_name;
    select.onchange = () => { settings.model_name = select.value; save(); };
    return [L('書き起こしのモデル', 'Transcription model'), select, ''];
  },
  num_speakers: () => {
    const select = element('select', 'narrow');
    select.setAttribute('aria-label', L('話者の人数', 'Number of speakers'));
    select.append(new Option(L('自動で推定', 'Estimate'), '0'), ...Array.from({length: 10}, (_, n) => new Option(L(`${n + 1} 人`, `${n + 1}`), String(n + 1))));
    select.value = String(settings.num_speakers || 0);
    select.onchange = () => { settings.num_speakers = parseInt(select.value, 10) || 0; save(); };
    return [L('話者の人数', 'Speakers'), select, L('全員を 1 本で録ったとき、わかっていれば入れると話者分離が正しくなりやすくなります。',
                                                'When everyone is on one track, giving the number if you know it helps diarization.')];
  },
  context: () => {
    const area = element('textarea');
    area.rows = 2;
    area.value = settings.context;
    area.placeholder = L('例: 歯磨きについての雑談。フッ素、歯間ブラシ、山田先生', 'e.g. 歯磨きについての雑談。フッ素、歯間ブラシ、山田先生');
    area.setAttribute('aria-label', L('文脈', 'Context'));
    area.oninput = () => { settings.context = area.value; save(); };
    return [L('文脈', 'Context'), area, L('話題や人名・専門用語を書いておくと、書き起こしの手がかりになります（任意。短く）。',
                                       'Topics, names and technical terms written here (in Japanese) help the transcription. Optional; keep it short.')];
  },
  formats: () => [L('書き出す形式', 'Formats'), multiChoice('formats', [
    ['csv', L('CSV（表）', 'CSV (tables)'), L('IPU・形態素・単語・モーラ・音素の表', 'Tables of IPUs, morphemes, words, morae and phonemes')],
    ['eaf', L('ELAN（EAF）', 'ELAN (EAF)'), L('音声へのリンクつき。ELAN で開くとすぐ再生できます', 'Linked to the audio, so it plays as soon as you open it in ELAN')],
  ], L('書き出す形式を 1 つ以上選んでください', 'Choose at least one format')),
    L('CSV を選ばなくても、直すときのために出力の中の隠しフォルダ（.tranosuke）に残します。',
      'Even without CSV, the tables are kept in a hidden folder (.tranosuke) in the output so that you can fix them later.')],
  export_formats: () => [L('書き出す形式', 'Formats'), multiChoice('export_formats',
    Object.entries(exportFormats).map(([name, label]) => [name, formatLabel(name, label)]), L('書き出す形式を 1 つ以上選んでください', 'Choose at least one format')), ''],
  denoise_method: () => [L('しかた', 'Method'), segmented('denoise_method', [
    ['auto', L('自動で選ぶ', 'Automatic'), L('GPU・MPS があれば MossFormerGAN、なければ afftdn2', 'MossFormerGAN with a GPU or MPS, otherwise afftdn2')],
    ['mossformergan', 'MossFormerGAN', L('学習したモデル。よく消えて声を崩さないが、GPU か MPS がないと遅い', 'A trained model. Removes a lot without harming the voice, but is slow without a GPU or MPS')],
    ['afftdn2', L('afftdn2（ffmpeg）', 'afftdn2 (ffmpeg)'), L('ffmpeg のフィルタ。CPU でも速いが、定常でない雑音は取れません', 'An ffmpeg filter. Fast on a CPU, but does not remove noise that changes over time')],
  ]), L('MossFormerGAN は上限 12 dB で、GPU・MPS があるときの既定です。', 'MossFormerGAN is capped at 12 dB and is the default when a GPU or MPS is available.')],
  split_channels: () => [L('チャンネル', 'Channels'), checkbox('split_channels', L('複数チャンネルなら、チャンネルごとの wav も作る', 'For a multichannel file, also write one wav per channel')), ''],
  min_ipu_ms: () => {
    const input = element('input', 'narrow');
    input.type = 'number'; input.min = '0'; input.step = '10';
    input.value = settings.min_ipu_ms;
    input.setAttribute('aria-label', L('短すぎる発話（ミリ秒）', 'Shortest utterance (ms)'));
    input.onchange = () => { settings.min_ipu_ms = Math.max(0, parseInt(input.value, 10) || 0); save(); };
    const wrap = element('div', 'inline');
    wrap.append(input, element('span', 'unit', L('ミリ秒より短い発話を除く', 'ms: drop shorter utterances')));
    return [L('短すぎる発話', 'Short utterances'), wrap, ''];
  },
  all_words: () => [L('候補の語', 'Candidate words'), checkbox('all_words', L('固有名詞でない語も候補に出す', 'Also offer words that are not proper nouns'), () => { if (candidates) loadAnonymize(); }), ''],
  output_dir: () => {
    const form = element('form', 'path-row');
    const input = element('input');
    input.value = settings.output_dir;
    input.placeholder = L('入力と同じフォルダ', 'Same folder as the input');
    input.setAttribute('aria-label', L('出力先のフォルダ', 'Output folder'));
    input.autocomplete = 'off';
    input.onchange = () => { settings.output_dir = input.value.trim(); save(); };
    form.onsubmit = event => { event.preventDefault(); input.onchange(); };
    const pick = button('folderOpen', L('選ぶ', 'Choose'), L('出力先のフォルダを選びます', 'Choose the output folder'));
    pick.onclick = () => pickPaths({kind: 'folder'}, paths => { settings.output_dir = paths[0]; save(); renderSettings(); }, settings.output_dir);
    form.append(input, pick);
    const named = currentTask().outputs === 'named';
    return [L('出力先', 'Output'), form, named
      ? L('この中に「録音の名前」のフォルダを作ります。空なら入力ファイルと同じフォルダの中に作ります。',
          'A folder named after the recording is made in here. If empty, it is made in the input file\'s folder.')
      : L('空なら入力ファイルと同じフォルダに書きます。', 'If empty, files are written next to the input file.')];
  },
};

function renderSettings() {
  const task = currentTask();
  if (task.view) return;
  const keys = task.settings.filter(key => key !== 'denoise_method' || task.id === 'denoise');
  $('settingsBlock').hidden = keys.length === 0;
  $('settings').replaceChildren(...keys.map(key => {
    const [label, control, hint] = FIELDS[key]();
    const row = element('div', 'field');
    const body = element('div', 'field-body');
    body.append(control);
    if (hint) body.append(element('p', 'hint', hint));
    row.append(element('div', 'field-label', label), body);
    return row;
  }));
}

// --- 伏せ字: 音声を聞いて区間を決める・候補の語を選ぶ ---
function resetAnonymize() {
  candidates = null; chosenWords.clear(); spans = []; activeSpan = -1; lastPlayer = null;
}

const seconds = value => value === '' || value === null || value === undefined ? NaN : Number(value);
const formatSeconds = value => (Math.round(value * 100) / 100).toFixed(2);

// 区間の誤り（なければ空）。画面の下の「始めるには…」にも出す
function spanProblems() {
  const problems = [];
  spans.forEach((span, index) => {
    const start = seconds(span.start), end = seconds(span.end);
    const longest = Math.max(...(candidates?.audio || []).filter(item => span.targets.has(item.key)).map(item => item.duration), 0);
    const n = index + 1;
    if (!Number.isFinite(start) || !Number.isFinite(end)) problems.push(L(`区間 ${n} の時刻`, `the times of span ${n}`));
    else if (!(start >= 0 && start < end)) problems.push(L(`区間 ${n} の時刻（終わりを始まりより後に）`, `the times of span ${n} (the end after the start)`));
    else if (longest && start >= longest) problems.push(L(`区間 ${n} の時刻（音声は ${formatSeconds(longest)} 秒まで）`, `the times of span ${n} (the audio ends at ${formatSeconds(longest)} s)`));
    if (!span.targets.size) problems.push(L(`区間 ${n} のピー音を入れる音声`, `the audio to beep for span ${n}`));
  });
  return problems;
}

function players() {
  return [...document.querySelectorAll('#players audio')];
}

function playerFor(key) {
  return players().find(player => player.dataset.key === key);
}

// 再生バーで start から end まで聞く（ほかの再生バーは止める）
function playRange(player, start, end) {
  if (!player) return;
  for (const other of players()) if (other !== player) other.pause();
  player.dataset.stopAt = String(end);
  player.currentTime = start;
  player.play().catch(() => {});
}

function addSpan(start = '', end = '') {
  spans.push({start, end, targets: new Set((candidates?.audio || []).map(item => item.key))});
  activeSpan = spans.length - 1;
  renderSpans(); renderRunbar();
}

// 再生バーの位置を、選んでいる区間の始まり・終わりにする（区間がなければ足す）
function takeTime(player, which) {
  const time = formatSeconds(player.currentTime);
  if (activeSpan < 0 || !spans[activeSpan]) addSpan();
  spans[activeSpan][which] = time;
  if (which === 'start' && seconds(spans[activeSpan].end) <= Number(time)) spans[activeSpan].end = '';
  renderSpans(); renderRunbar();
}

function renderPlayers() {
  const box = $('players');
  if (!candidates) {
    delete box.dataset.source;
    box.replaceChildren(element('p', 'hint', inputs.folder ? L('「読み込む」を押すと、作業用フォルダの音声が出ます。', 'Press Load to show the audio in the working folder.') : L('先に作業用フォルダを入れてください。', 'Add the working folder first.')));
    return;
  }
  // 同じ音声なら再生バーを作り直さない（聞いている途中の位置を残す）
  const source = [candidates.dir, ...candidates.audio.map(item => `${item.key}:${item.name}`)].join('|');
  if (box.dataset.source === source) return;
  box.dataset.source = source;
  const several = candidates.audio.length > 1;
  const rows = candidates.audio.map(item => {
    const row = element('div', 'player');
    const label = element('div', 'player-label');
    label.append(element('strong', '', item.label), element('span', 'player-name', `${item.name}${L('・', ' · ')}${formatSeconds(item.duration)} ${L('秒', 's')}`));
    const player = document.createElement('audio');
    player.controls = true;
    player.preload = 'metadata';
    player.dataset.key = item.key;
    player.src = `/api/anonymize/audio?dir=${encodeURIComponent(candidates.dir)}&key=${encodeURIComponent(item.key)}`;
    player.onplay = () => { lastPlayer = player; for (const other of players()) if (other !== player) other.pause(); };
    player.onseeked = () => { lastPlayer = player; };
    player.ontimeupdate = () => {
      const stopAt = Number(player.dataset.stopAt);
      if (stopAt && player.currentTime >= stopAt) { player.pause(); delete player.dataset.stopAt; }
    };
    player.onpause = () => { if (player.currentTime < Number(player.dataset.stopAt || 0)) delete player.dataset.stopAt; };
    const from = button('markIn', L('ここを始まりに', 'Set as start'), L('再生バーの位置を、選んでいる区間の始まりにします', 'Uses the player position as the start of the selected span'), {text: L('始まり', 'Start')});
    from.onclick = () => takeTime(player, 'start');
    const to = button('markOut', L('ここを終わりに', 'Set as end'), L('再生バーの位置を、選んでいる区間の終わりにします', 'Uses the player position as the end of the selected span'), {text: L('終わり', 'End')});
    to.onclick = () => takeTime(player, 'end');
    const actions = element('div', 'player-actions');
    actions.append(from, to);
    row.append(label, player, actions);
    return row;
  });
  if (several) rows.push(element('p', 'hint', L('マイクごとの音声です。ほかの人のマイクにも声が回り込んでいることがあるので、区間ごとにピー音を入れる音声を選べます。',
                                               'One track per microphone. A voice can leak into other people\'s microphones, so you can choose which tracks to beep for each span.')));
  box.replaceChildren(...rows);
}

function renderSpans() {
  const box = $('spans');
  $('spansCount').textContent = candidates && spans.length ? L(`${spans.length} か所`, `${spans.length} spans`) : '';
  if (!candidates) { box.replaceChildren(); return; }
  const audio = candidates.audio;
  const rows = spans.map((span, index) => {
    const row = element('div', 'span-row' + (index === activeSpan ? ' active' : ''));
    row.onclick = event => {
      if (activeSpan === index || event.target.closest('button')) return;
      activeSpan = index;
      for (const [other, node] of [...box.querySelectorAll('.span-row')].entries()) node.classList.toggle('active', other === index);
    };
    const number = element('span', 'span-number', String(index + 1));
    const timeInput = which => {
      const input = element('input', 'span-time');
      input.type = 'number'; input.min = '0'; input.step = '0.01'; input.inputMode = 'decimal';
      input.placeholder = which === 'start' ? L('始まり', 'Start') : L('終わり', 'End');
      input.setAttribute('aria-label', L(`区間 ${index + 1} の${which === 'start' ? '始まり' : '終わり'}（秒）`, `Span ${index + 1} ${which} (s)`));
      input.value = span[which];
      input.oninput = () => { span[which] = input.value; renderRunbar(); };
      input.onfocus = () => { activeSpan = index; };
      return input;
    };
    const times = element('div', 'span-times');
    times.append(timeInput('start'), element('span', 'span-dash', '〜'), timeInput('end'), element('span', 'span-unit', L('秒', 's')));
    const targets = element('div', 'span-targets');
    for (const item of audio) {
      const wrap = element('label', 'check small');
      const input = element('input');
      input.type = 'checkbox';
      input.checked = span.targets.has(item.key);
      input.onchange = () => { input.checked ? span.targets.add(item.key) : span.targets.delete(item.key); renderRunbar(); };
      wrap.append(input, element('span', '', audio.length > 1 ? item.key : item.label));
      targets.append(wrap);
    }
    const listen = button('play', L('聞く', 'Listen'), L('この区間を、ピー音を入れる最初の音声で聞きます', 'Plays this span on the first track to be beeped'), {text: L('聞く', 'Listen')});
    listen.onclick = () => {
      const start = seconds(span.start), end = seconds(span.end);
      if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) { status(L('区間の始まりと終わりを入れてください', 'Enter the start and end of the span'), true); return; }
      const key = audio.find(item => span.targets.has(item.key))?.key ?? audio[0]?.key;
      playRange(playerFor(key), start, end);
    };
    const remove = button('close', L('区間を消す', 'Delete span'), '', {text: ''});
    remove.onclick = () => {
      spans.splice(index, 1);
      activeSpan = Math.min(activeSpan, spans.length - 1);
      renderSpans(); renderRunbar();
    };
    row.append(number, times, targets, listen, remove);
    return row;
  });
  const head = element('div', 'span-head');
  head.append(element('span', '', ''), element('span', '', L('区間（秒）', 'Span (s)')),
              element('span', '', audio.length > 1 ? L('ピー音を入れるマイク', 'Microphones to beep') : L('ピー音を入れる音声', 'Audio to beep')), element('span', '', ''));
  const add = button('plus', L('区間を足す', 'Add span'), L('最後に聞いていた再生バーの位置から始まる区間を足します', 'Adds a span starting at the position of the last player you used'), {text: L('区間を足す', 'Add span')});
  add.onclick = () => addSpan(lastPlayer ? formatSeconds(lastPlayer.currentTime) : '');
  const foot = element('div', 'span-foot');
  foot.append(add, element('span', 'hint', L('時間で指定した区間は、音声だけをピー音にします（書き起こしは変えません）。', 'Spans given by time beep only the audio (the transcript is not changed).')));
  const warn = candidates.exists
    ? [element('p', 'hint warn', L('このフォルダにはもう anonymized/ があります。作り直すときは、先にそのフォルダを動かすか消してください。', 'This folder already has anonymized/. To make it again, move or delete that folder first.'))] : [];
  box.replaceChildren(...warn, ...(spans.length ? [head, ...rows] : []), foot);
}

function renderCandidates() {
  const task = currentTask();
  $('spansBlock').hidden = $('candidatesBlock').hidden = !task.candidates;
  if (!task.candidates) return;
  $('loadCandidates').disabled = !inputs.folder;
  renderPlayers();
  renderSpans();
  const box = $('candidates');
  const chosenCount = () => L(`${chosenWords.size} / ${candidates.words.length} 語を選んでいます`, `${chosenWords.size} of ${candidates.words.length} words chosen`);
  $('candidatesCount').textContent = candidates ? chosenCount() : '';
  if (!candidates) {
    box.replaceChildren(element('p', 'hint', inputs.folder ? L('「読み込む」を押すと、伏せる語の候補が出ます。', 'Press Load to show candidate words to hide.') : L('先に作業用フォルダを入れてください。', 'Add the working folder first.')));
    return;
  }
  if (!candidates.words.length) {
    box.replaceChildren(element('p', 'hint', L('候補の語はありません。「固有名詞でない語も候補に出す」を選ぶと、全部の語が出ます。', 'No candidate words. Choose "Also offer words that are not proper nouns" to see every word.')));
    return;
  }
  const rows = candidates.words.map(word => {
    const line = element('label', 'candidate');
    const input = element('input');
    input.type = 'checkbox';
    input.checked = chosenWords.has(word.key);
    input.onchange = () => {
      input.checked ? chosenWords.add(word.key) : chosenWords.delete(word.key);
      $('candidatesCount').textContent = chosenCount();
      renderRunbar();
    };
    // 語を言った人のマイク（IPU の ID の最後の文字が話者）。なければ最初の音声で聞く
    const speaker = word.key.split(':')[0].slice(-1);
    const listen = button('play', L(`「${word.text}」を聞く`, `Listen to "${word.text}"`), L('語を言った人のマイクで、前後を少し含めて聞きます', 'Plays it with a little context on the microphone of the person who said it'), {text: ''});
    listen.onclick = event => {
      event.preventDefault();
      playRange(playerFor(speaker) || players()[0], Math.max(0, word.start - 0.3), word.end + 0.3);
    };
    line.append(input, element('span', 'candidate-text', word.text),
                element('span', 'candidate-time', `${word.start.toFixed(2)}–${word.end.toFixed(2)} ${L('秒', 's')}`),
                element('span', 'candidate-key', word.key), listen);
    return line;
  });
  const note = element('p', 'hint', L('選んだ語は、書き起こしを ■ にし、全部の音声でピー音にします。', 'Chosen words become ■ in the transcript and are beeped in every track.'));
  box.replaceChildren(note, ...rows);
}

async function loadAnonymize() {
  $('loadCandidates').disabled = true;
  status(L('読み込んでいます…', 'Loading…'));
  try {
    const loaded = await request(`/api/anonymize?dir=${encodeURIComponent(inputs.folder)}&all=${settings.all_words ? 1 : 0}`);
    const same = candidates && candidates.dir === loaded.dir;
    // 同じフォルダを読み直したときは、決めた区間と選んだ語（候補に残っているもの）を残す
    if (!same) { spans = []; activeSpan = -1; lastPlayer = null; }
    const keys = new Set(loaded.words.map(word => word.key));
    for (const key of [...chosenWords]) if (!same || !keys.has(key)) chosenWords.delete(key);
    candidates = loaded;
    status('');
  } catch (error) {
    status(error.message, true);
  } finally {
    renderCandidates(); renderRunbar();
  }
}

$('loadCandidates').onclick = loadAnonymize;

// --- 始める・進み具合・結果 ---
const TASK_LABELS = Object.fromEntries(TASKS.map(task => [task.id, task.label]));
TASK_LABELS.redo = L('直した書き起こしの反映', 'Applying the fixed transcript');
const STATUS_LABELS = {done: L('終わりました', 'done'), failed: L('失敗しました', 'failed'), cancelled: L('中止しました', 'cancelled'), interrupted: L('途中で止まりました', 'interrupted')};

function elapsed(from, to) {
  const seconds = Math.max(0, Math.round(((to ? new Date(to) : new Date()) - new Date(from)) / 1000));
  return seconds >= 60 ? L(`${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`, `${Math.floor(seconds / 60)} min ${seconds % 60} s`) : L(`${seconds} 秒`, `${seconds} s`);
}

// 始めるのに足りないもの（なければ空）
function missing(task) {
  const need = [];
  for (const key of task.inputs) {
    if (key === 'media') {
      const least = MEDIA_OPTIONAL.has(task.id) ? 0 : task.minMedia || 1;
      if (inputs.media.length < least) need.push(least > 1 ? L(`${SLOTS.media.label}（${least} 本以上）`, `${SLOTS.media.label} (${least} or more)`) : SLOTS.media.label);
    } else if (!SLOTS[key].optional && !inputs[key]) {
      need.push(SLOTS[key].label);
    }
  }
  if (task.candidates) {
    if (!chosenWords.size && !spans.length) need.push(L('伏せる区間か語', 'a span or word to hide'));
    need.push(...spanProblems());
  }
  return need;
}

function payload(task) {
  const model = models.find(item => item.model_name === settings.model_name);
  return {
    task: task.id,
    inputs: {...inputs, media: inputs.media.map(file => file.path)},
    settings: {...settings, beam_size: model?.beam_size ?? null, selected: [...chosenWords],
               spans: spans.map(span => ({start: Number(span.start), end: Number(span.end), targets: [...span.targets]}))},
  };
}

async function start() {
  const task = currentTask();
  try {
    job = (await request('/api/job', {body: payload(task)})).job;
    message = {text: '', error: false};
  } catch (error) {
    status(error.message, true);
  }
  renderAll();
}

async function cancelJob() {
  if (!window.confirm(L('処理を中止しますか？\n途中までの結果は使えません。', 'Stop the task?\nPartial results cannot be used.'))) return;
  try {
    job = (await request('/api/job/cancel', {body: {}})).job;
  } catch (error) {
    status(error.message, true);
  }
  renderAll();
}

function resultCard() {
  const card = element('div', 'result');
  card.dataset.status = job.status;
  const head = element('div', 'result-head');
  head.innerHTML = `<span class="result-icon">${icon(job.status === 'done' ? 'check' : job.status === 'failed' ? 'close' : 'stop')}</span>`;
  head.append(element('strong', '', `${TASK_LABELS[job.task] || job.task}: ${STATUS_LABELS[job.status] || job.status}`));
  head.append(element('span', 'muted', `${job.name}${L('・', ' · ')}${elapsed(job.started, job.finished)}`), element('span', 'spacer'));
  const close = button('close', L('閉じる', 'Close'), '', {text: ''});
  close.classList.add('ghost');
  close.onclick = () => { dismissedJob = job.id; renderRunbar(); };
  head.append(close);
  card.append(head);
  if (job.error) {
    card.append(element('p', 'result-error', job.error));
    if (job.log) card.append(element('p', 'hint', L('くわしい記録: ', 'Full log: ') + job.log));
  }
  if (job.report?.length) card.append(element('pre', 'report', job.report.join('\n')));
  if (job.status === 'done' && job.outputs?.length) {
    const list = element('p', 'outputs');
    list.textContent = L('できたもの: ', 'Made: ') + job.outputs.map(baseName).join(LIST);
    list.title = job.outputs.join('\n');
    card.append(list);
  }
  const actions = element('div', 'row-actions');
  const folder = job.result_dir;
  if (job.status === 'done' && folder) {
    const open = button('folderOpen', L('結果のフォルダを開く', 'Open the result folder'), folder);
    open.onclick = () => request('/api/reveal', {body: {path: folder}}).catch(error => status(error.message, true));
    actions.append(open);
  }
  if (job.status === 'done' && folder && ['corpus', 'transcribe', 'align', 'normalize', 'redo'].includes(job.task) && settings.task !== 'editor') {
    const edit = button('edit', L('書き起こしを直す', 'Fix the transcript'), folder);
    edit.onclick = () => { inputs.folder = folder; save(); chooseTask('editor'); openEditor(folder); };
    actions.append(edit);
  }
  if (actions.childElementCount) card.append(actions);
  return card;
}

// 処理中に横で動く、とらのすけの GIF。進み具合の欄は 2 秒ごとに作り直すので、
// 同じ要素を使い回して、アニメーションが頭に戻らないようにする
const workingImage = Object.assign(document.createElement('img'), {
  src: '/tranosuke-working.gif', alt: '', width: 96, height: 96, className: 'working-image',
});

function renderRunbar() {
  const bar = $('runbar');
  const task = currentTask();
  const parts = [];
  if (running()) {
    const progress = element('div', 'running');
    const line = element('div', 'running-line');
    line.append(element('span', 'pulse-dot'),
                element('strong', '', `${TASK_LABELS[job.task] || job.task}: ${job.name}`),
                element('span', 'muted', `${Math.round((job.progress || 0) * 100)}%　${job.message || ''}`),
                element('span', 'spacer'),
                element('span', 'muted', elapsed(job.started)));
    const cancel = button('stop', L('中止', 'Stop'), L('この処理を止めます', 'Stops this task'));
    cancel.onclick = cancelJob;
    line.append(cancel);
    const meter = element('div', 'meter');
    meter.innerHTML = `<i style="width:${Math.round((job.progress || 0) * 100)}%"></i>`;
    const body = element('div', 'running-body');
    body.append(line, meter);
    progress.append(workingImage, body);
    parts.push(progress);
  } else if (job && job.id !== dismissedJob && (job.task === task.id || (job.task === 'redo' && task.id === 'editor'))) {
    parts.push(resultCard());
  }
  if (!task.view) {
    const line = element('div', 'start-line');
    const need = missing(task);
    const go = button('play', L('処理を始める', 'Start'), '', {primary: true});
    go.classList.add('start');
    go.disabled = stopped || running() || need.length > 0;
    go.onclick = start;
    const note = element('p', 'note' + (message.error ? ' error' : ''));
    note.textContent = message.text
      || (running() ? L('いまの処理が終わるまで、次の処理は始められません。', 'The next task can start when the current one has finished.')
        : need.length ? L(`始めるには、${need.join('・')}を入れてください。`, `To start, add ${need.join(', ')}.`) : '');
    line.append(go, note);
    parts.push(line);
  } else if (message.text) {
    parts.push(element('p', 'note' + (message.error ? ' error' : ''), message.text));
  }
  bar.replaceChildren(...parts);
  bar.hidden = parts.length === 0;
}

async function refreshJob() {
  if (stopped) return;
  try {
    const before = job;
    job = (await request('/api/job')).job;
    const changed = before?.status !== job?.status || before?.id !== job?.id;
    if (job && changed && job.status === 'done') useOutputs(job);
    if (changed) renderNav();
    // 伏せ字が終わったら、そのフォルダにはもう anonymized/ がある
    if (job && changed && job.status === 'done' && job.task === 'anonymize' && candidates && job.inputs?.[0] === candidates.dir) {
      candidates.exists = true;
      renderCandidates();
    }
    renderRunbar();
    if (job?.task === 'redo' && settings.task === 'editor' && editing && changed && before?.status === 'running' && job.status === 'done') {
      editorStatus(L('やり直しが終わりました', 'Redo finished'));
      loadEditing(editing.dir, {report: false, keepRow: true});
    }
  } catch (error) {
    // サーバが止まったとき
  }
}

// できたものを、空いている「入れるもの」に入れておく（続けて次の処理ができるように）
function useOutputs(done) {
  let filled = false;
  for (const path of done.outputs || []) {
    const name = baseName(path);
    if (name === 'IPU.csv' && !inputs.ipu) { inputs.ipu = path; filled = true; }
    if (name === 'word.csv' && !inputs.word) { inputs.word = path; filled = true; }
  }
  if (done.result_dir && !inputs.folder && ['corpus', 'transcribe', 'align'].includes(done.task)) { inputs.folder = done.result_dir; filled = true; }
  if (filled) { save(); renderInputs(); }
}

// --- 画面の中のファイル一覧 ---
let browserState = null;
let browserTarget = {kind: 'media', multiple: true, onPick: null};
const selected = new Set();

function openBrowser(kind, multiple, onPick, start) {
  browserTarget = {kind, multiple, onPick};
  selected.clear();
  $('browserTitle').textContent = kind === 'folder' ? L('フォルダを選ぶ', 'Choose a folder') : kind === 'csv' ? L('表（CSV）を選ぶ', 'Choose a table (CSV)') : L('音声・動画を選ぶ', 'Choose audio or video');
  const addLabel = kind === 'folder' ? L('このフォルダにする', 'Use this folder') : L('選ぶ', 'Choose');
  iconButton($('browserAdd'), kind === 'folder' ? 'check' : 'plus', addLabel, '', addLabel);
  $('browserAll').hidden = !multiple;
  $('browser').showModal();
  browse(start || settings.last_dir);
}

function formatSize(bytes) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.ceil(bytes / 1e3)} KB`;
}

function entry(kind, name, extra = '') {
  const node = document.createElement('button');
  node.type = 'button';
  node.className = `entry ${kind}`;
  node.innerHTML = `<span class="entry-icon">${icon(kind === 'dir' ? 'folder' : browserTarget.kind === 'csv' ? 'note' : 'addAudio')}</span><span class="entry-name"></span><span class="entry-size">${extra}</span>`;
  node.querySelector('.entry-name').textContent = name;
  return node;
}

function showBrowserCount() {
  const files = browserTarget.kind !== 'folder';
  $('browserCount').textContent = files && selected.size ? L(`${selected.size} 個を選んでいます`, `${selected.size} selected`) : '';
  $('browserAdd').disabled = files ? selected.size === 0 : !browserState;
}

async function browse(path) {
  try {
    browserState = await request(`/api/browse?kind=${browserTarget.kind}&path=${encodeURIComponent(path || '')}`);
  } catch (error) {
    status(error.message, true);
    if (!browserState) browserState = await request(`/api/browse?kind=${browserTarget.kind}`);
  }
  $('browserPath').value = browserState.path;
  const join = name => browserState.path.replace(/[\\/]$/, '') + (browserState.path.includes('\\') ? '\\' : '/') + name;
  const items = browserState.directories.map(name => {
    const node = entry('dir', name);
    node.onclick = () => browse(join(name));
    return node;
  });
  for (const file of browserState.files) {
    const node = entry('file', file.name, formatSize(file.size));
    node.setAttribute('aria-pressed', String(selected.has(file.path)));
    node.dataset.path = file.path;
    node.onclick = () => {
      const on = !selected.has(file.path);
      if (!browserTarget.multiple) selected.clear();
      on ? selected.add(file.path) : selected.delete(file.path);
      for (const other of $('browserList').querySelectorAll('.entry.file')) other.setAttribute('aria-pressed', String(selected.has(other.dataset.path)));
      showBrowserCount();
    };
    node.ondblclick = () => { selected.add(file.path); $('browserAdd').click(); };
    items.push(node);
  }
  if (!items.length) items.push(element('p', 'hint', L('ここには選べるものがありません', 'Nothing to choose here')));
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
  const picked = browserTarget.kind === 'folder' ? [browserState.path] : [...selected];
  settings.last_dir = browserState.path;
  save();
  $('browser').close();
  if (picked.length) browserTarget.onPick?.(picked);
};

// --- 書き起こしの修正（IPU.csv を表で直し、音声で確かめ、解析と書き出しをやり直す）---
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
  return element('p', 'detail-hint', text);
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
  if (key === 'text') input.placeholder = L('（書き起こしなし）', '(no transcript)');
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
  $('editorCount').textContent = editing ? L(`${editing.rows.length} 発話`, `${editing.rows.length} utterances`) : '';
  for (const id of ['editorSave', 'editorRedo', 'editorAdd', 'editorExportButton']) $(id).disabled = !editing;
  $('editorRedo').disabled = !editing || running();
  if (!editing) {
    table.replaceChildren(element('p', 'table-empty', L('作業用フォルダ（IPU.csv のあるフォルダ）を選んで「読み込む」を押すと、発話が表になります。', 'Choose the working folder (the folder with IPU.csv) and press Load to list the utterances.')));
    $('editorDetail').replaceChildren();
    return;
  }
  const head = document.createElement('div');
  head.className = 'editor-row head';
  head.innerHTML = L('<span>話者</span><span>開始（秒）</span><span>終了（秒）</span><span>書き起こし</span><span title="その発話でいちばん低い生成トークン確率">確率</span><span></span>',
                     '<span>Speaker</span><span>Start (s)</span><span>End (s)</span><span>Transcript</span><span title="Lowest token probability in the utterance">Prob.</span><span></span>');
  const rows = editingView.map(index => {
    const row = editing.rows[index];
    const line = document.createElement('div');
    line.className = 'editor-row';
    line.dataset.index = index;
    line.setAttribute('aria-selected', String(index === editingRow));
    const score = document.createElement('span');
    score.className = 'cell score';
    score.textContent = row.confidence === null ? '' : row.confidence.toFixed(3);
    if (row.confidence !== null && row.confidence < editing.low_confidence) score.classList.add('low');
    const remove = iconButton(document.createElement('button'), 'close', L('この発話を消す', 'Delete this utterance'));
    remove.classList.add('ghost');
    remove.onclick = () => {
      editing.rows.splice(index, 1);
      if (editingRow > index) editingRow -= 1;
      else if (editingRow === index) editingRow = Math.min(index, editing.rows.length - 1);
      editingDirty = true;
      sortView(); renderEditor(); renderDetail();
    };
    line.append(cell(index, 'speaker', 'text', L('話者', 'Speaker')), cell(index, 'start', 'number', L('開始（秒）', 'Start (s)')),
                cell(index, 'end', 'number', L('終了（秒）', 'End (s)')), cell(index, 'text', 'text', L('書き起こし', 'Transcript')), score, remove);
    return line;
  });
  table.replaceChildren(head, ...rows);
}

function select(index) {
  if (index === editingRow) return;
  editingRow = index;
  for (const line of $('editorTable').querySelectorAll('.editor-row[data-index]')) {
    line.setAttribute('aria-selected', String(Number(line.dataset.index) === index));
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
  audio.onerror = () => editorStatus(L('音声を読めませんでした。録音のファイルを動かしていないか確かめてください', 'Could not read the audio. Check that the recording has not been moved'), true);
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
    const span = document.createElement('span');
    span.textContent = char;
    if (typeof score === 'number' && score >= 0 && score < editing.low_confidence) {
      span.className = 'low';
      span.title = L('生成トークン確率 ', 'Token probability ') + score.toFixed(2);
    }
    return span;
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
  const title = element('div', 'detail-title', `${row.speaker} ${fixed(row.start)} – ${fixed(row.end)} ${L('秒', 's')}`);
  const highlight = element('p', 'detail-text');
  highlight.id = 'editorHighlight';
  box.replaceChildren(
    title,
    hint(L(`色の付いた文字は、生成トークン確率が ${Math.round(editing.low_confidence * 100)}% 未満です`,
           `Coloured characters have a token probability below ${Math.round(editing.low_confidence * 100)}%`)),
    highlight,
    hint(L('選んだ発話の音声', 'Audio of the selected utterance')), audioElement(clipUrl(row, false)),
    hint(L(`前後 ${editing.context_margin} 秒を含む、全話者の音声`, `All speakers, with ${editing.context_margin} s before and after`)), audioElement(clipUrl(row, true)),
    hint(L('前後の発話', 'Nearby utterances')), contextList(row),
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
    inputs.folder = editing.dir;
    save();
    $('editorDir').value = editing.dir;
    sortView();
    // 開いたときは、いまの並べ方でいちばん上の発話（怪しい順なら、いちばん怪しいもの）を選ぶ
    editingRow = !editing.rows.length ? -1 : previous >= 0 ? Math.min(previous, editing.rows.length - 1) : editingView[0];
    renderEditor(); renderDetail();
    if (report) editorStatus(L(`${editing.rows.length} 件の発話を読み込みました${editing.hidden ? '（隠しフォルダの CSV を出しました）' : ''}`,
                                `Loaded ${editing.rows.length} utterances${editing.hidden ? ' (the CSV was restored from the hidden folder)' : ''}`));
  } catch (error) {
    editorStatus(error.message, true);
  }
}

function openEditor(dir) {
  const target = dir || inputs.folder;
  $('editorDir').value = target || '';
  if (target && (!editing || editing.dir !== target)) loadEditing(target);
  else if (!editing) editorStatus('');
}

async function saveEditing(redo) {
  if (!editing) return;
  const buttons = [$('editorSave'), $('editorRedo')];
  for (const node of buttons) node.disabled = true;
  try {
    const result = await request('/api/editing/save', {
      body: {dir: editing.dir, hidden: editing.hidden, rows: editing.rows, redo},
    });
    editingDirty = false;
    const backup = result.backup ? L(`（元のファイルの控え: ${result.backup}）`, ` (backup of the original: ${result.backup})`) : '';
    editorStatus(L(`保存しました${backup}${redo ? '。やり直しを始めました（進み具合は下に出ます）' : ''}`,
                   `Saved${backup}${redo ? '. The redo has started (progress is shown below)' : ''}`));
    if (redo) await refreshJob();
    await loadEditing(editing.dir, {report: false, keepRow: true});
  } catch (error) {
    editorStatus(error.message, true);
  } finally {
    renderEditor();
  }
}

function renderExportFormats() {
  $('exportFormats').replaceChildren(...Object.entries(editing?.formats || exportFormats).map(([name, label]) => {
    const wrap = element('label', 'check');
    const input = element('input');
    input.type = 'checkbox';
    input.checked = settings.export_formats.includes(name);
    input.onchange = () => {
      settings.export_formats = input.checked ? [...settings.export_formats, name] : settings.export_formats.filter(item => item !== name);
      save();
    };
    wrap.append(input, element('span', '', formatLabel(name, label)));
    return wrap;
  }));
}

// アドレスの # を書き換えたとき（戻る・進むも）は、その処理に移る
window.addEventListener('hashchange', () => { if (taskById[location.hash.slice(1)]) chooseTask(location.hash.slice(1)); });
$('editorForm').onsubmit = event => { event.preventDefault(); loadEditing($('editorDir').value); };
$('editorPick').onclick = () => pickPaths({kind: 'folder'}, paths => loadEditing(paths[0]), $('editorDir').value || inputs.folder);
for (const node of document.querySelectorAll('[data-order]')) {
  node.onclick = () => {
    settings.order = node.dataset.order;
    save();
    for (const other of document.querySelectorAll('[data-order]')) other.setAttribute('aria-pressed', String(other.dataset.order === settings.order));
    if (editing) { sortView(); renderEditor(); }
  };
}
$('editorAdd').onclick = () => {
  if (!editing) return;
  const base = editing.rows[editingRow];
  const begin = base && typeof base.end === 'number' ? base.end : 0;
  editing.rows.push({speaker: base ? base.speaker : 'A', start: begin, end: begin + 1, text: '', confidence: null, scores: null});
  editingRow = editing.rows.length - 1;
  editingDirty = true;
  sortView(); renderEditor(); renderDetail(); scrollToRow(editingRow);
};
$('editorSave').onclick = () => saveEditing(false);
$('editorRedo').onclick = () => saveEditing(true);
$('editorExportButton').onclick = () => { renderExportFormats(); $('exportDialog').showModal(); };
$('closeExport').onclick = () => $('exportDialog').close();
$('exportRun').onclick = async () => {
  if (!editing) return;
  $('exportRun').disabled = true;
  try {
    const result = await request('/api/editing/export', {
      body: {dir: editing.dir, hidden: editing.hidden, formats: settings.export_formats},
    });
    editorStatus(L('書き出しました: ', 'Exported: ') + Object.values(result.written).map(baseName).join(LIST));
    $('exportDialog').close();
  } catch (error) {
    editorStatus(error.message, true);
  } finally {
    $('exportRun').disabled = false;
  }
};

// --- 区切り方（LUU を作る） ---
function renderRules(task) {
  $('rulesBlock').hidden = !task.rules;
  if (!task.rules) return;
  const column = (title, items) => {
    const box = element('div', 'rules-column');
    const list = element('ul');
    list.append(...items);
    box.append(element('h4', '', title), list);
    return box;
  };
  const split = task.rules.split.map(([text, code]) => {
    const item = element('li', '', text + ' ');
    item.append(element('code', '', code));
    return item;
  });
  const cannot = task.rules.cannot.map(text => element('li', '', text));
  $('rules').replaceChildren(
    column(L('区切るところ（luu.csv の boundaryType）', 'Where it splits (boundaryType in luu.csv)'), split),
    column(L('判定できないところ（区切らない）', 'What it cannot decide (not split)'), cannot),
  );
}

// --- 画面全体 ---
function renderAll() {
  const task = currentTask();
  renderNav();
  $('taskView').hidden = Boolean(task.view);
  $('editorView').hidden = task.view !== 'editor';
  if (!task.view) {
    $('taskTitle').textContent = task.label;
    $('taskLead').textContent = task.lead;
    renderInputs();
    renderSettings();
    renderRules(task);
    renderCandidates();
  } else {
    renderEditor();
  }
  renderRunbar();
}

// --- 終了・使い方 ---
// 使い方（英語）
const HELP_EN = `
<h3>How to use</h3>
<ol>
  <li>Choose a task in the list on the left.</li>
  <li>Add audio, video, CSV files or folders under "Inputs": use Choose files or Browse, or type a path and press Enter.</li>
  <li>Check the "Settings" and press Start at the bottom.</li>
</ol>
<p>One task runs at a time. While it runs, its progress is shown at the bottom and you can stop it. You can look at other screens and fix transcripts meanwhile, but the next task cannot start. Quitting Tranosuke also stops the running task.</p>
<h3>How the tasks connect</h3>
<p>"Build a corpus" runs Transcribe → Morphological analysis → Alignment → Export in one go. To run them one at a time, transcribe, fix the result in "Fix the transcript", then go on with "Morphological analysis", "Alignment" and "Export". If you bring your own IPU.csv, run "Clean up the transcript" first.</p>
<p>When a task finishes, the IPU.csv, word.csv and working folder it made fill any empty inputs.</p>
<h3>Fix the transcript</h3>
<ul>
  <li>Load the working folder (the folder with IPU.csv) to list the utterances. Fix speakers, times and text; add rows with Add utterance and delete them with ×.</li>
  <li>"Least confident" sorts by the lowest token probability. Utterances left empty because they overlapped someone else (probability 0) come first. Select an utterance to hear it and see its neighbours on the right.</li>
  <li>Stretches that lay entirely inside someone else's utterance could not be transcribed; they appear empty with probability 0. Listen and fill them in.</li>
  <li>Save writes IPU.csv (a dated backup of the original is kept). Save and redo also reruns morphological analysis, alignment and export for the changed utterances.</li>
</ul>
<h3>Anonymize</h3>
<ul>
  <li>Add the working folder and press Load to show the audio players and the candidate words to hide.</li>
  <li>While listening, use Start and End next to a player to set the times of the selected span (the outlined row). You can also type seconds. Spans beep only the audio; the transcript is not changed.</li>
  <li>With one microphone per person, each microphone has its own player. Voices leak into other microphones, so you can choose the microphones to beep for each span (several are allowed).</li>
  <li>Chosen candidate words become ■ in the transcript and are beeped at their times in every track.</li>
</ul>
<p>Settings not on screen (shortest IPU, loudness normalization, which GPU to use and so on) are available from the command line (docs/cli.md).</p>
<p>Messages from the processing itself (progress, errors and reports) are in Japanese.</p>`;

$('shutdown').onclick = async () => {
  const question = running() ? L('とらのすけを終了しますか？\n処理中のものも止まります。', 'Quit Tranosuke?\nThe running task will stop too.') : L('とらのすけを終了しますか？', 'Quit Tranosuke?');
  if (!window.confirm(question)) return;
  try {
    await request('/api/shutdown', {body: {}});
  } catch (error) {
    // 止まる途中で接続が切れても終了している
  }
  stopped = true;
  document.querySelectorAll('button, input, select, textarea').forEach(node => { node.disabled = true; });
  job = null;
  status(L('とらのすけを終了しました。この画面は閉じてかまいません。', 'Tranosuke has quit. You can close this page.'));
};

$('helpBody').innerHTML = lang === 'en' ? HELP_EN : `
<h3>使い方</h3>
<ol>
  <li>左の一覧から、する処理を選びます。</li>
  <li>「入れるもの」に、音声・動画や CSV、フォルダを入れます。「ファイルを選ぶ」・「一覧から選ぶ」のほか、パスを書いて Enter でも入れられます。</li>
  <li>「設定」を確かめて、下の「処理を始める」を押します。</li>
</ol>
<p>処理は 1 件ずつです。処理中は下に進み具合が出て、中止もできます。処理中も、ほかの画面を見たり書き起こしを直したりできますが、次の処理は始められません。とらのすけを終了すると、処理中のものも止まります。</p>
<h3>処理のつながり</h3>
<p>「コーパスを作る」は、書き起こす → 形態素解析 → アラインメント → 書き出す をまとめて行います。1 つずつ行うときは、書き起こしてから「書き起こしを直す」で直し、「形態素解析」・「アラインメント」・「書き出す」と進めます。自分で作った IPU.csv を使うときは、先に「書き起こしを整える」をかけてください。</p>
<p>処理が終わると、できた IPU.csv・word.csv・作業用フォルダを、空いている「入れるもの」に入れておきます。</p>
<h3>書き起こしを直す</h3>
<ul>
  <li>作業用フォルダ（IPU.csv のあるフォルダ）を読み込むと、発話が表になります。話者・時刻・書き起こしを直し、「発話を足す」や行の × で足し引きします。</li>
  <li>「怪しい順」で、書き起こしの生成トークン確率の低い発話から並びます。ほかの人の発話と重なって書き起こせず空欄になった発話（確率 0）がいちばん上に来ます。発話を選ぶと、右にその音声と前後の発話が出ます。</li>
  <li>ほかの人の発話にすっぽり入っていて書き起こせなかった区間は、中身が空・確率 0 で並びます。音を聞いて埋めてください。</li>
  <li>「保存する」で IPU.csv に保存し（元のファイルは日時つきの控えを残します）、「保存してやり直す」で直した発話の形態素解析とアラインメント、書き出しを作り直します。</li>
</ul>
<h3>伏せ字にする</h3>
<ul>
  <li>作業用フォルダを入れて「読み込む」を押すと、音声の再生バーと伏せる語の候補が出ます。</li>
  <li>音声を聞きながら、再生バーの横の「始まり」「終わり」で、選んでいる区間（枠の付いた行）の時刻を入れます。秒を直接書いてもかまいません。区間は音声だけをピー音にし、書き起こしは変えません。</li>
  <li>1 人 1 マイクで録った場合は、マイクごとの音声が並びます。ほかの人のマイクにも声が回り込むので、区間ごとに「ピー音を入れるマイク」を選べます（複数可）。</li>
  <li>候補の語を選ぶと、書き起こしを ■ にし、全部の音声のその語の時刻をピー音にします。</li>
</ul>
<p>画面にない細かい設定（最小 IPU 長、音量をそろえる、使う GPU など）は、コマンドラインから使えます（docs/cli.md）。</p>`;
$('help').onclick = () => $('helpDialog').showModal();
$('closeHelp').onclick = () => $('helpDialog').close();

// --- 言葉の切り替え ---
// index.html の固定の文言は、data-en（中身）・data-label-en など（ボタン）・data-aria-en・data-placeholder-en に英語を書いておく
function localizeStatic() {
  if (lang !== 'en') return;
  document.documentElement.lang = 'en';
  document.title = 'Tranosuke';
  for (const node of document.querySelectorAll('[data-en]')) node.textContent = node.dataset.en;
  for (const key of ['label', 'text', 'hint']) {
    const english = key + 'En';
    for (const node of document.querySelectorAll(`[data-${key}-en]`)) node.dataset[key] = node.dataset[english];
  }
  for (const node of document.querySelectorAll('[data-aria-en]')) node.setAttribute('aria-label', node.dataset.ariaEn);
  for (const node of document.querySelectorAll('[data-placeholder-en]')) node.placeholder = node.dataset.placeholderEn;
}

$('lang').textContent = L('English', '日本語');
$('lang').lang = L('en', 'ja');
$('lang').title = L('画面を英語にします', 'Switch the screen to Japanese');
$('lang').onclick = () => {
  if (editingDirty && !window.confirm(L('保存していない直しがあります。画面を英語にしますか？（直しは消えます）', 'You have unsaved changes. Switch to Japanese? (The changes will be lost)'))) return;
  localStorage.setItem(LANG_KEY, lang === 'en' ? 'ja' : 'en');
  location.reload();
};

// --- 始める ---
localizeStatic();
applyIcons();
(async () => {
  try {
    const info = await request('/api/info');
    models = info.models;
    exportFormats = info.export_formats || {};
    if (!models.some(model => model.model_name === settings.model_name)) settings.model_name = models[0]?.model_name;
    if (info.model_errors?.length) status(info.model_errors.join(' / '), true);
  } catch (error) {
    status(error.message, true);
  }
  for (const node of document.querySelectorAll('[data-order]')) node.setAttribute('aria-pressed', String(node.dataset.order === settings.order));
  renderAll();
  if (currentTask().view === 'editor') openEditor(inputs.folder);
  await refreshJob();
  setInterval(() => {
    refreshJob();
    if (running()) renderNav();
  }, 2000);
})();

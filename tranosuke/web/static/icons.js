// アイコンのボタン（PANDA・CAMO・EAGLE・とらのすけで共通にするためのファイル）。
// PANDA の lineIcons と同じ描き方（16×16、線 1.6、角は丸）。名前はボタンの title（ツールチップ）と aria-label に入れ、
// ボタンの中には文字を入れない（入れるとしても CSV・EAF のような短い札だけ）。
// アイコンを足すときは、ほかのアプリと名前が重ならないようにし、同じ名前なら同じ形にする。
export const ICONS = {
  // --- PANDA と同じもの ---
  analyze: '<circle cx="8" cy="3" r="1.7"/><path d="M8 5.2v4.8M4.2 7.2 8 6l3.8 1.2M8 10l-2.6 4M8 10l2.6 4"/>',
  sliders: '<path d="M2 4h6.5M12.5 4H14M2 8h1.5M7.5 8H14M2 12h8.5M14 12h0"/><circle cx="10.5" cy="4" r="1.6"/><circle cx="5.5" cy="8" r="1.6"/><circle cx="12.4" cy="12" r="1.6"/>',
  folder: '<path d="M1.8 4.3a1 1 0 0 1 1-1h3.4l1.5 1.6h5.5a1 1 0 0 1 1 1v6.4a1 1 0 0 1-1 1H2.8a1 1 0 0 1-1-1z"/>',
  power: '<path d="M8 1.8v6M4.3 4.1a5.3 5.3 0 1 0 7.4 0"/>',
  addVideo: '<rect x="1.5" y="3.5" width="9" height="9" rx="1.6"/><path d="M10.5 7.1 14.5 5v6l-4-2.1M6 6v4M4 8h4"/>',
  zoom: '<circle cx="7" cy="7" r="4.6"/><path d="M10.4 10.4 14.2 14.2M7 5v4M5 7h4"/>',
  clearRange: '<path d="M2 3v10M14 3v10M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8"/>',
  reference: '<rect x="1.5" y="1.8" width="8.5" height="10.4" rx="1.2"/><path d="M6.5 14.2h6.8a1.2 1.2 0 0 0 1.2-1.2V5.2M3.8 5h4M3.8 7.6h4M3.8 10.2h2.4"/>',
  download: '<path d="M8 2v8M4.5 6.6 8 10l3.5-3.4M2.5 13.6h11"/>',
  upload: '<path d="M8 10.2V2M4.5 5.4 8 2l3.5 3.4M2.5 13.6h11"/>',
  trash: '<path d="M2.5 4h11M6.2 4V2.4h3.6V4M4 4l.8 9.6h6.4L12 4M6.8 6.6v4.6M9.2 6.6v4.6"/>',
  fit: '<path d="M2 6V2h4M14 6V2h-4M2 10v4h4M14 10v4h-4"/>',
  plus: '<path d="M8 2.5v11M2.5 8h11"/>',
  stop: '<rect x="3.5" y="3.5" width="9" height="9" rx="1.6" fill="currentColor"/>',
  wand: '<path d="M2.4 13.6 10 6M9.6 1.8v2.4M13.2 3.1l-1.7 1.7M14.2 6.4h-2.4M5.4 2.4l.6 1.7M2.2 5.8l1.7.6"/>',
  // --- ここから追加（とらのすけ） ---
  play: '<path d="M4.5 2.5v11l9-5.5z" fill="currentColor"/>',
  addAudio: '<path d="M6 12.2V3.4l6-1.4v3.6"/><circle cx="4.3" cy="12.2" r="1.8"/><path d="M12 8.5v5M9.5 11h5"/>',
  addFolder: '<path d="M1.8 4.3a1 1 0 0 1 1-1h3.4l1.5 1.6h5.5a1 1 0 0 1 1 1v6.4a1 1 0 0 1-1 1H2.8a1 1 0 0 1-1-1z"/><path d="M8 7v4M6 9h4"/>',
  folderOpen: '<path d="M1.8 12.3V4.3a1 1 0 0 1 1-1h3.4l1.5 1.6h4.5a1 1 0 0 1 1 1v1.2"/><path d="M1.8 12.3 3.6 7.6a1 1 0 0 1 .9-.6h9.1a.6.6 0 0 1 .6.8l-1.6 4.5H1.8z"/>',
  output: '<path d="M1.8 4.3a1 1 0 0 1 1-1h3.4l1.5 1.6h5.5a1 1 0 0 1 1 1v6.4a1 1 0 0 1-1 1H2.8a1 1 0 0 1-1-1z"/><path d="M6 9.2h4.4M8.6 7.4l1.8 1.8-1.8 1.8"/>',
  up: '<path d="M8 13V3M4 7l4-4 4 4"/>',
  home: '<path d="M2 7.4 8 2.4l6 5M3.6 6.2v7.4h3.2V10h2.4v3.6h3.2V6.2"/>',
  check: '<path d="M2.8 8.4 6.4 12l6.8-7.6"/>',
  checkAll: '<rect x="1.8" y="1.8" width="12.4" height="12.4" rx="2"/><path d="M4.6 8.2 7 10.6l4.4-5"/>',
  retry: '<path d="M13.2 8a5.2 5.2 0 1 1-1.6-3.8M13.4 1.8v3h-3"/>',
  broom: '<path d="M10.8 1.8 7.6 7M4.2 8.2l4.6 2.6M3.8 8.6c-.8 1.8-1.5 3.6-1.6 5.6 1.8-.3 3.8-1.2 5.4-2.6"/>',
  close: '<path d="M3.5 3.5l9 9M12.5 3.5l-9 9"/>',
  mic: '<rect x="5.6" y="1.6" width="4.8" height="8" rx="2.4"/><path d="M3.4 7.6a4.6 4.6 0 0 0 9.2 0M8 12.2v2.4"/>',
  mixed: '<rect x="5.6" y="1.6" width="4.8" height="7" rx="2.4"/><path d="M3.6 7a4.4 4.4 0 0 0 8.8 0M8 11.4v2.8"/><circle cx="2" cy="12.6" r="1.1"/><circle cx="14" cy="12.6" r="1.1"/>',
  channels: '<path d="M2 5.2h3l3.4-3v11.6L5 10.8H2z"/><path d="M11 5.2a3.6 3.6 0 0 1 0 5.6M12.8 3.2a6.2 6.2 0 0 1 0 9.6"/>',
  files: '<rect x="1.6" y="4" width="4.2" height="6.6" rx="2.1"/><rect x="10.2" y="4" width="4.2" height="6.6" rx="2.1"/><path d="M3.7 10.6v3M12.3 10.6v3"/>',
  bleed: '<rect x="1.4" y="2.6" width="3.8" height="6.4" rx="1.9"/><path d="M3.3 9v2.6"/><path d="M8.2 4.2a3.6 3.6 0 0 1 0 3.4M10.6 2.8a6 6 0 0 1 0 6.2M13 1.6a8.4 8.4 0 0 1 0 8.6"/><path d="M7.4 13.8 14.4 6.8"/>',
  people: '<circle cx="5.6" cy="4.8" r="2.2"/><path d="M1.6 13.4a4 4 0 0 1 8 0"/><circle cx="11.4" cy="5.6" r="1.8"/><path d="M10.6 9.6a3.4 3.4 0 0 1 3.8 3.8"/>',
  note: '<path d="M3 1.8h7.2l2.8 2.8v9.6H3z"/><path d="M5.4 6.6h5.2M5.4 9h5.2M5.4 11.4h3"/>',
  split: '<path d="M8 2v4.4M8 6.4 3.6 11v3M8 6.4l4.4 4.6v3"/>',
  merge: '<path d="M3.6 2v3l4.4 4.6v4.6M12.4 2v3L8 9.6"/>',
  group: '<rect x="1.6" y="2" width="12.8" height="12" rx="2"/><path d="M4.4 5.4h7.2M4.4 8h7.2M4.4 10.6h4.4"/>',
  single: '<rect x="1.6" y="2" width="5.6" height="12" rx="1.6"/><rect x="8.8" y="2" width="5.6" height="12" rx="1.6"/>',
  pick: '<rect x="1.6" y="2.4" width="12.8" height="11.2" rx="1.6"/><path d="M1.6 5.4h12.8M3.6 4h.1M5.4 4h.1"/>',
  textPath: '<path d="M2.4 4h11.2M2.4 8h7M2.4 12h4.6M12.2 8.6v5M9.7 11.1h5"/>',
  noise: '<path d="M1.6 8h1.2l.9-3.4.9 6.2.9-5 .9 3.4.6-1.8h1.1"/><path d="M9.4 8h5"/><path d="M12.6 5.6 14.8 8l-2.2 2.4"/>',
  corpus: '<rect x="1.6" y="2.4" width="12.8" height="11.2" rx="1.4"/><path d="M1.6 6h12.8M6 6v7.6M10 6v7.6"/>',
  transcribe: '<path d="M2 3.4a1.4 1.4 0 0 1 1.4-1.4h9.2A1.4 1.4 0 0 1 14 3.4v6.2a1.4 1.4 0 0 1-1.4 1.4H7l-3.4 3v-3h-.2A1.4 1.4 0 0 1 2 9.6z"/><path d="M4.8 5.2h6.4M4.8 7.8h4"/>',
  hourglass: '<path d="M4 1.8h8M4 14.2h8M4.8 1.8c0 3.4 6.4 3.4 6.4 6.2S4.8 10.8 4.8 14.2M11.2 1.8c0 3.4-6.4 3.4-6.4 6.2s6.4 2.8 6.4 6.2"/>',
  help: '<circle cx="8" cy="8" r="6.2"/><path d="M6.2 6.2a1.9 1.9 0 1 1 2.6 1.8c-.5.2-.8.6-.8 1.2v.6M8 11.6h.01"/>',
  edit: '<path d="M2.6 13.4 3.4 10.2 10.6 3a1.8 1.8 0 0 1 2.5 2.5l-7.2 7.2z"/><path d="M9.4 4.2 11.8 6.6"/>',
  // 処理の一覧と、伏せ字・修正の画面のためのもの
  morph: '<rect x="1.6" y="3.6" width="12.8" height="5.6" rx="1.2"/><path d="M5.8 3.6v5.6M10.2 3.6v5.6M2.8 12.4h2M7 12.4h2M11.2 12.4h2"/>',
  align: '<path d="M2 4.2v1.2M4 2.8v4M6 3.6v2.4M8 2.2v5.2M10 3.4v2.8M12 2.8v4M14 4.2v1.2"/><rect x="1.6" y="9.4" width="12.8" height="4.6" rx="1"/><path d="M6 9.4v4.6M10.6 9.4v4.6"/>',
  luu: '<path d="M3.2 4.2H1.8v7.6h1.4M5.8 4.2h1.4v7.6H5.8M10.2 4.2H8.8v7.6h1.4M12.8 4.2h1.4v7.6h-1.4M3.6 8h1.8M10.6 8h1.8"/>',
  convert: '<path d="M2.4 5.2h10.4M10.4 2.8l2.4 2.4-2.4 2.4M13.6 10.8H3.2M5.6 8.4 3.2 10.8l2.4 2.4"/>',
  redact: '<path d="M1.6 3.6h12.8M1.6 12.4h7.6"/><rect x="1.6" y="6.4" width="9.6" height="3.2" rx=".6" fill="currentColor"/>',
  flask: '<path d="M5.8 1.8h4.4M6.6 1.8v4.6L2.7 12.9a.9.9 0 0 0 .8 1.3h9a.9.9 0 0 0 .8-1.3L9.4 6.4V1.8M4.4 10.2h7.2"/>',
  clock: '<circle cx="8" cy="8" r="6.2"/><path d="M8 4.6V8l2.4 1.6"/>',
  warn: '<path d="M8 2.2 14.4 13.4H1.6z"/><path d="M8 6.6v3.2M8 11.4h.01"/>',
  markIn: '<path d="M6 2.4H3.6v11.2H6"/><path d="M8 5l4.4 3L8 11z" fill="currentColor"/>',
  markOut: '<path d="M10 2.4h2.4v11.2H10"/><path d="M8 5 3.6 8 8 11z" fill="currentColor"/>',
  save: '<path d="M2.4 3.6a1.2 1.2 0 0 1 1.2-1.2h7L13.6 5v7.4a1.2 1.2 0 0 1-1.2 1.2H3.6a1.2 1.2 0 0 1-1.2-1.2z"/><path d="M5.4 2.4v3.8h4.8V2.4M5.4 13.6V9.8h5.2v3.8"/>',
  sound: '<path d="M2 6.2h2.4L7.6 3.4v9.2L4.4 9.8H2z"/><path d="M10.2 6a3 3 0 0 1 0 4M12.4 4.2a6 6 0 0 1 0 7.6"/>',
};

export function icon(name, size = 18) {
  return `<svg viewBox="0 0 16 16" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;
}

// ボタンにアイコンを入れ、名前（と説明）をツールチップにする。text は CSV のような短い札（任意）。
export function iconButton(element, name, label, hint = '', text = '') {
  if (!element) return element;
  element.innerHTML = icon(name) + (text ? `<span class="icon-text">${text}</span>` : '');
  element.classList.add('icon-button');
  element.title = hint ? `${label} — ${hint}` : label;
  element.setAttribute('aria-label', label);
  return element;
}

// data-icon・data-label・data-hint・data-text を書いた要素を、まとめてアイコンのボタンにする。
export function applyIcons(root = document) {
  for (const element of root.querySelectorAll('[data-icon]')) {
    iconButton(element, element.dataset.icon, element.dataset.label || '', element.dataset.hint || '', element.dataset.text || '');
  }
}

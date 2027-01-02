import { t } from './i18n.js';
import { captureStage } from './mechanism-capture.js';
import { $, toast } from './ui.js';

export const videoDialog = $<HTMLDialogElement>('#video-dialog');
export const exportVideo = $<HTMLButtonElement>('#export-video');
const form = $<HTMLFormElement>('#video-form');
const start = $<HTMLInputElement>('#video-start');
const end = $<HTMLInputElement>('#video-end');
const speed = $<HTMLInputElement>('#video-speed');
const format = $<HTMLSelectElement>('#video-format');
const name = $<HTMLInputElement>('#video-name');
const browse = $<HTMLButtonElement>('#video-directory');
const submit = $<HTMLButtonElement>('#video-submit');
const progress = $<HTMLProgressElement>('#video-progress');
const message = $('#video-message');
const encoderLabel = $('#video-encoder');
const error = $('#video-error');
const fps = 30;
const extension = /\.(mp4|avi)$/i;

interface Recording {
  path: string;
  duration: number;
  speed: number;
  render(time: number): void;
  restore(): void;
  close(): void;
}

interface DirectoryPicker {
  showDirectoryPicker?(options: { mode: 'readwrite' }): Promise<FileSystemDirectoryHandle>;
}

function size() {
  const { width, height } = $<HTMLCanvasElement>('#viewport');
  // H.264 with 4:2:0 chroma needs even dimensions. Preserve the viewport aspect ratio.
  const scale = Math.min(1, 4096 / width, 4096 / height, Math.sqrt(8847360 / (width * height)));
  const even = (n: number) => Math.max(2, 2 * Math.floor(n * scale / 2));
  return { width: even(width), height: even(height) };
}

function frameCount() {
  const seconds = (end.valueAsNumber - start.valueAsNumber) / speed.valueAsNumber;
  return Math.max(1, Math.ceil(seconds * fps - 1e-9));
}

function summary() {
  const count = frameCount();
  const { width, height } = size();
  $('#video-suffix').textContent = '.' + format.value;
  $('#video-suffix').hidden = extension.test(name.value.trim());
  $('#video-format-hint').textContent = t(format.value === 'avi' ? 'mechanism.videoAviHint' : 'mechanism.videoMp4Hint');
  $('#video-resolution').textContent = width + ' × ' + height + ' · ' + fps + ' fps';
  $('#video-length').textContent = start.valueAsNumber < end.valueAsNumber && speed.valueAsNumber > 0
    ? t('mechanism.videoLength', { seconds: (count / fps).toFixed(2) }) : '';
}

function validate(duration: number, stem: string) {
  if (!(0 <= start.valueAsNumber && start.valueAsNumber < end.valueAsNumber && end.valueAsNumber <= duration))
    return t('mechanism.videoInvalidRange', { end: duration });
  if (!(speed.valueAsNumber > 0)) return t('mechanism.videoInvalidSpeed');
  if (frameCount() > 3600 * fps) return t('mechanism.videoTooLong');
  if (!stem || /[<>:"/\\|?*\x00-\x1f]|[. ]$/.test(stem) || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(stem))
    return t('mechanism.videoInvalidName');
  return '';
}

async function request(url: string, options: RequestInit) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw Error(data.error || t('mechanism.videoFailed'));
  }
  return response;
}

function jpeg(canvas: HTMLCanvasElement) {
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(Error(t('mechanism.videoFailed'))), 'image/jpeg', 0.96);
  });
}

async function encode(scene: Recording, signal: AbortSignal) {
  const canvas = Object.assign(document.createElement('canvas'), size());
  const context = canvas.getContext('2d', { alpha: false })!;
  const frames = frameCount();
  const from = start.valueAsNumber, until = end.valueAsNumber;
  async function capture(index: number) {
    signal.throwIfAborted();
    // Sample both endpoints independently of rendering and encoding latency.
    scene.render(frames === 1 ? from : from + (until - from) * index / (frames - 1));
    captureStage(context);
    return jpeg(canvas);
  }
  // Always collect the job ID so an immediate cancellation can release the encoder.
  signal.throwIfAborted();
  const response = await request('/api/mechanism/videos', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ frames, width: canvas.width, height: canvas.height, format: format.value }),
  });
  const { id, encoder } = await response.json();
  const url = '/api/mechanism/videos/' + id;
  encoderLabel.textContent = encoder === 'h264_nvenc' ? 'GPU · NVIDIA NVENC'
    : encoder === 'mjpeg' ? 'Motion JPEG' : 'CPU · libx264';
  const stage = $('#stage');
  // Keep the camera aspect and overlay layout stable if the window is resized.
  const rect = stage.getBoundingClientRect();
  stage.style.width = rect.width + 'px';
  stage.style.height = rect.height + 'px';
  try {
    progress.max = frames;
    let frame = await capture(0);
    for (let i = 0; i < frames; i++) {
      signal.throwIfAborted();
      // Prepare one frame ahead, with at most one upload in flight and no reordering.
      const [, next] = await Promise.all([
        request(url + '/' + i, { method: 'PUT', body: frame, signal }),
        i + 1 < frames ? capture(i + 1) : null,
      ]);
      if (next) frame = next;
      progress.value = i + 1;
      message.textContent = t('mechanism.videoProgress', { percent: Math.floor(100 * (i + 1) / frames) });
    }
    message.textContent = t('mechanism.videoFinishing', { format: format.value.toUpperCase() });
    return await request(url + '/finish', { method: 'POST', signal });
  } catch (err) {
    await fetch(url, { method: 'DELETE', keepalive: true }).catch(() => {});
    throw err;
  } finally {
    stage.style.width = stage.style.height = '';
    scene.restore();
  }
}

async function canWrite(folder: FileSystemDirectoryHandle, filename: string) {
  try {
    await folder.getFileHandle(filename);
    return window.confirm(t('mechanism.videoReplace', { name: filename }));
  } catch (err) {
    if (err instanceof DOMException && err.name === 'NotFoundError') return true;
    throw err;
  }
}

async function save(response: Response, filename: string, folder: FileSystemDirectoryHandle | undefined, signal: AbortSignal) {
  signal.throwIfAborted();
  if (folder) {
    const file = await folder.getFileHandle(filename, { create: true });
    await response.body!.pipeTo(await file.createWritable(), { signal });
  } else {
    // The desktop host routes ordinary downloads through its native Save As dialog.
    const blob = await response.blob();
    signal.throwIfAborted();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  }
}

function setupMenu() {
  const toggle = $('#file-menu-button');
  const menu = $('#file-actions');
  function show(open: boolean) {
    menu.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
  }
  toggle.onclick = () => show(menu.hidden);
  toggle.onkeydown = menu.onkeydown = event => {
    if (event.key === 'Escape') {
      show(false);
      toggle.focus();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      show(true);
      exportVideo.focus();
    } else return;
    event.preventDefault();
  };
  for (const type of ['pointerdown', 'focusin']) {
    document.addEventListener(type, e => {
      if (!toggle.contains(e.target as Node) && !menu.contains(e.target as Node)) show(false);
    });
  }
  return () => show(false);
}

export function initVideoExport(begin: () => Recording) {
  const hideMenu = setupMenu();
  const picker = window as DirectoryPicker;
  const desktop = videoDialog.hasAttribute('data-desktop');
  browse.hidden = desktop || !picker.showDirectoryPicker;
  let folder: FileSystemDirectoryHandle | undefined;
  let recording: Recording;
  let job: AbortController | undefined;
  function showError(text = '') {
    error.hidden = !text;
    error.textContent = text;
  }
  exportVideo.onclick = () => {
    hideMenu();
    recording = begin();
    start.value = '0';
    end.value = start.max = end.max = String(recording.duration);
    speed.value = String(recording.speed);
    format.value = 'mp4';
    name.value = recording.path.split('/').at(-1)?.replace(extension, '') || 'video';
    folder = undefined;
    $('#video-folder').textContent = t(desktop ? 'mechanism.videoNative' : 'mechanism.videoDownloads');
    showError();
    summary();
    videoDialog.showModal();
  };
  form.oninput = event => {
    // A typed extension selects the format. A later selection replaces it.
    if (event.target === format) name.value = name.value.trimEnd().replace(extension, '');
    if (event.target === name) {
      const typed = name.value.trim().match(extension);
      if (typed) format.value = typed[1].toLowerCase();
    }
    showError();
    summary();
  };
  window.addEventListener('resize', () => { if (videoDialog.open && !job) summary(); });
  browse.onclick = async () => {
    try {
      folder = await picker.showDirectoryPicker!({ mode: 'readwrite' });
      $('#video-folder').textContent = folder.name;
      showError();
    } catch (err) {
      if ((err as Error).name !== 'AbortError') showError((err as Error).message);
    }
  };

  function cancel() {
    if (job) job.abort();
    else videoDialog.close();
  }
  $('#video-cancel').onclick = $('#video-close').onclick = cancel;
  videoDialog.oncancel = e => { e.preventDefault(); cancel(); };
  videoDialog.onclose = () => recording.close();
  window.addEventListener('pagehide', () => job?.abort());
  form.onsubmit = async event => {
    event.preventDefault();
    if (job) return;
    const stem = name.value.trim().replace(extension, '');
    const invalid = validate(recording.duration, stem);
    if (invalid) return showError(invalid);
    const filename = stem + '.' + format.value;
    const fields = $<HTMLFieldSetElement>('#video-form fieldset');
    job = new AbortController();
    const { signal } = job;
    submit.disabled = fields.disabled = true;
    try {
      if (folder && !await canWrite(folder, filename)) return;
      showError();
      progress.value = 0;
      encoderLabel.textContent = '';
      message.textContent = t('mechanism.videoProgress', { percent: 0 });
      $('#video-status').hidden = false;
      const result = await encode(recording, signal);
      await save(result, filename, folder, signal);
      videoDialog.close();
      if (!desktop) toast(t('mechanism.videoDone', { name: filename }));
    } catch (err) {
      if (signal.aborted) videoDialog.close();
      else showError((err as Error).message || t('mechanism.videoFailed'));
    } finally {
      job = undefined;
      submit.disabled = fields.disabled = false;
      $('#video-status').hidden = true;
    }
  };
}

import { t } from './i18n.js';
import { Canvas } from './canvas.js';
import { config, Diagram, emptyDiagram, model } from './model.js';
import { setPanelVisible } from './panels.js';
import { $, dialog, escape, icon, modal, toast } from './ui.js';

interface Project { path: string; diagram: Diagram; revision: string }
interface Progress { completed: number; total: number }
interface Listing { root: string; path: string; folders: { name: string; project: boolean }[] }
type Mode = 'open' | 'new' | 'saveAs';

async function api<T>(route: string, method = 'GET', data?: unknown, signal?: AbortSignal): Promise<T> {
  try {
    const response = await fetch('/api/' + route, {
      method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), signal,
    });
    if (!response.headers.get('Content-Type')?.includes('application/json')) throw Error(t('editor.file.server'));
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    return result;
  } catch (error) {
    if (error instanceof TypeError || error instanceof SyntaxError) throw Error(t('editor.file.server'));
    throw error;
  }
}

function watchProgress(path: string) {
  const meter = $('#run-meter');
  const bar = $<HTMLProgressElement>('#run-progress');
  const label = $('#run-percent');
  const controller = new AbortController();
  const url = 'projects/progress?path=' + encodeURIComponent(path);
  bar.removeAttribute('value');
  label.dataset.i18n = 'editor.preparing';
  label.textContent = t('editor.preparing');
  meter.hidden = false;
  let waiting = false;
  const timer = window.setInterval(async () => {
    if (waiting) return;
    waiting = true;
    try {
      const { progress } = await api<{ progress: Progress | null }>(url, 'GET', undefined, controller.signal);
      if (!progress || controller.signal.aborted) return;
      const { completed, total } = progress;
      const saving = completed === total;
      bar.value = saving ? 100 : 100 * completed / total;
      if (saving) label.dataset.i18n = 'editor.savingResults';
      else delete label.dataset.i18n;
      label.textContent = saving ? t('editor.savingResults') : Math.floor(bar.value * 10) / 10 + '%';
    } catch {
      // Keep the last sample and retry next second. The run request reports failures.
    } finally {
      waiting = false;
    }
  }, 1000);
  return () => {
    window.clearInterval(timer);
    controller.abort();
    meter.hidden = true;
  };
}

const basename = (path: string) => path.split('/').at(-1) || path;
const input = $<HTMLInputElement>('#import-input');
const join = (base: string, name: string) => base ? base + '/' + name : name;

export class Files {
  private pending?: 'file' | 'save' | 'waiting' | 'run';
  private completed?: { path: string; diagram: Diagram };

  get running() { return this.pending === 'waiting' || this.pending === 'run'; }

  constructor(private view: Canvas) {
    input.onchange = async () => {
      const file = input.files?.[0];
      if (!file || this.pending) return;
      this.pending = 'file';
      input.value = '';
      try {
        if (file.size > config.maxBytes) throw Error(t('editor.file.size', { size: config.maxBytes / 1024 ** 2 }));
        const diagram = await api<Diagram>('validate', 'POST', JSON.parse(await file.text()));
        const load = () => this.discard(() => {
          this.view.cancel();
          model.load(diagram, file.name.replace(/\.json$/i, '') || 'diagram');
          this.view.fit(true);
          toast(t('editor.file.loaded'));
        });
        if (!diagram.controller_code?.trim()) return load();
        modal(t('editor.import'), `<p class="trust-note">${t('editor.file.python')}</p>
          <pre id="controller-code"></pre>
          <div class="buttons"><button class="secondary" id="cancel" autofocus>${t('editor.cancel')}</button>
          <button class="primary" id="import-code">${t('editor.import')}</button></div>`);
        $('#controller-code').textContent = diagram.controller_code;
        $('#cancel').onclick = () => dialog.close();
        $('#import-code').onclick = () => {
          dialog.close();
          load();
        };
      } catch (error) {
        toast(error instanceof SyntaxError ? t('editor.file.invalid') : (error as Error).message, true);
      } finally {
        this.pending = undefined;
      }
    };
    window.addEventListener('beforeunload', e => {
      const field = document.querySelector<HTMLInputElement>('#inspector input:focus');
      if (this.running || model.dirty || (field && field.value !== field.defaultValue) || document.querySelector('#inspector input:invalid')) {
        e.preventDefault();
        e.returnValue = true;
      }
    });
  }

  runStatus() {
    if (this.completed && (this.completed.diagram !== model.diagram || this.completed.path !== model.path)) {
      this.completed = undefined;
    }
    if (this.pending === 'save') return t('editor.saving');
    if (this.pending === 'waiting') return t('editor.waitingForSave');
    return this.running ? t('editor.running') : this.completed ? t('editor.completed') : '';
  }

  command(action: string) {
    const queueRun = action === 'run' && this.pending === 'save';
    if (this.pending && !queueRun) return;
    document.querySelector<HTMLInputElement>('#inspector input:focus')?.blur();
    const invalid = document.querySelector<HTMLInputElement>('#inspector input:invalid');
    if (invalid && ['save', 'saveAs', 'export', 'run'].includes(action)) {
      setPanelVisible('properties', true);
      invalid.focus();
      toast(invalid.validationMessage, true);
      return;
    }
    if (queueRun) {
      // The in-flight save will continue with this run only if it succeeds.
      this.beginRun('waiting');
      return;
    }
    switch (action) {
      case 'close':
        this.discard(() => {
          this.view.cancel();
          model.load(emptyDiagram(), '');
          this.view.fit();
        });
        break;
      case 'new': case 'open':
        this.discard(() => this.picker(action));
        break;
      case 'saveAs': this.picker('saveAs'); break;
      case 'save': case 'run':
        if (model.path === null) this.picker('saveAs', action === 'run');
        else void this.submit(model.path, action);
        break;
      case 'import': input.click(); break;
      case 'export': {
        const a = document.createElement('a');
        const url = URL.createObjectURL(new Blob([JSON.stringify(model.diagram, null, 2)], { type: 'application/json' }));
        a.href = url;
        a.download = model.title + '.json';
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        break;
      }
    }
  }

  private discard(next: () => void) {
    if (!model.dirty) return next();
    modal(t('editor.file.unsaved'), `<p>${t('editor.file.confirm', { name: escape(model.title) })}</p>
      <div class="buttons"><button class="secondary" id="back" autofocus>${t('editor.cancel')}</button>
      <button class="danger" id="discard">${t('editor.file.discard')}</button></div>`);
    $('#back').onclick = () => dialog.close();
    $('#discard').onclick = () => {
      dialog.close();
      next();
    };
  }

  private beginRun(state: 'waiting' | 'run') {
    this.pending = state;
    this.completed = undefined;
    $('#toast').hidden = true;
    this.view.cancel();
    model.onChange(false);
  }

  private async save(path: string) {
    const result = await api<Project>('projects', 'PUT', { path, diagram: model.diagram, revision: model.revision });
    model.saved = JSON.stringify(result.diagram);
    model.revision = result.revision;
  }

  private async submit(path: string, action: 'save' | 'run') {
    let stopProgress: (() => void) | undefined;
    try {
      if (action === 'save') {
        this.pending = 'save';
        model.onChange(false);
        await this.save(path);
      } else this.beginRun(model.dirty ? 'waiting' : 'run');
      if (this.running) {
        // Include edits made between starting a manual save and pressing Run.
        if (model.dirty) await this.save(path);
        if (this.pending !== 'run') {
          this.pending = 'run';
          model.onChange(false);
        }
        stopProgress = watchProgress(path);
        const { result } = await api<{ result: string }>('projects/run', 'POST', { path, revision: model.revision });
        this.completed = { path, diagram: model.diagram };
        toast(t('editor.file.results', { path: result }));
      } else toast(t('editor.file.saved'));
    } catch (error) {
      const message = (error as Error).message;
      if (this.running) {
        modal(t('editor.file.runError'), `<pre id="run-error" role="alert"></pre>
          <div class="buttons"><button class="primary" id="dismiss-error" autofocus>${t('editor.button.ok')}</button></div>`);
        $('#run-error').textContent = message;
        $('#dismiss-error').onclick = () => dialog.close();
      } else toast(message, true);
    } finally {
      stopProgress?.();
      this.pending = undefined;
      model.onChange(false);
    }
  }

  private async picker(mode: Mode, runAfterSave = false) {
    const open = mode === 'open';
    let selected: string | null = null;
    let location = '';
    if (config.desktop) {
      this.pending = 'file';
      try {
        const { path } = await api<{ path: string | null }>('desktop/pick', 'POST', {
          mode: open ? 'open' : 'parent',
        });
        if (path === null) return;
        location = path;
        if (open) selected = path;
      } catch (error) {
        toast((error as Error).message, true);
        return;
      } finally {
        this.pending = undefined;
      }
    }
    const title = t('editor.' + mode);
    const submit = t('editor.button.' + (open ? 'open' : mode === 'new' ? 'create' : runAfterSave ? 'saveAndRun' : 'save'));
    const folderPicker = config.desktop
      ? `<div class="location picked">${icon('folder')}<span id="path">${escape(location)}</span></div>`
      : `<div class="location"><button id="parent" title="${t('editor.file.up')}" type="button">${icon('up')}</button><span id="path"></span></div>
         <div id="folders"></div>`;
    const hint = open
      ? `<p class="trust-note"><strong>${t('editor.file.trust')}</strong><br>${t('editor.file.code')}</p>`
      : `<p class="muted">${t('editor.file.destinationHint')}</p>`;
    modal(title, `<form id="picker">
      <label>${open ? t('editor.file.folder') : t('editor.file.destination')}</label>
      ${open && !config.desktop ? `<span class="muted">${t('editor.file.choose')}</span>` : ''}
      ${folderPicker}
      ${open ? '' : `<label>${config.desktop ? t('editor.file.projectName') : t('editor.file.name')}
        <input id="dirname" placeholder="${t('editor.file.placeholder')}" required autocomplete="off" autofocus></label>`}
      ${hint}
      <p id="error" role="alert"></p>
      <div class="buttons"><button class="secondary" id="cancel" type="button">${t('editor.cancel')}</button>
      <button class="primary" id="submit" type="submit">${submit}</button></div>
    </form>`);

    const form = $<HTMLFormElement>('#picker');
    const name = $<HTMLInputElement>('#dirname');
    const submitButton = $<HTMLButtonElement>('#submit');
    const error = $('#error');
    if (mode === 'saveAs') {
      name.value = model.name;
      name.select();
    }
    async function browse(path: string, project = false) {
      const folders = $('#folders');
      const parent = $<HTMLButtonElement>('#parent');
      submitButton.disabled = true;
      parent.disabled = true;
      error.textContent = '';
      folders.textContent = t('editor.file.loading');
      selected = null;
      try {
        const listing = await api<Listing>('folders?path=' + encodeURIComponent(path));
        if (!form.isConnected) return;
        location = listing.path;
        $('#path').textContent = join(listing.root, location);
        parent.disabled = !location;
        parent.onclick = () => void browse(location.split('/').slice(0, -1).join('/'));
        if (project && open) selected = location;
        submitButton.disabled = open && selected === null;
        folders.innerHTML = '';
        for (const entry of listing.folders) {
          const folder = document.createElement('button');
          const target = join(location, entry.name);
          folder.type = 'button';
          folder.innerHTML = `${icon('folder')}<span>${escape(entry.name)}</span>${entry.project ? '<small>diagram.json</small>' : ''}${icon('right')}`;
          folder.onclick = e => {
            if (open && entry.project && !(e.target as Element).closest('svg:last-child')) {
              selected = target;
              folders.querySelector('.chosen')?.classList.remove('chosen');
              folder.classList.add('chosen');
              submitButton.disabled = false;
            } else void browse(target, entry.project);
          };
          if (open && entry.project) folder.ondblclick = () => form.requestSubmit();
          folders.append(folder);
        }
        if (!folders.childElementCount) folders.textContent = t('editor.file.empty');
      } catch (ex) {
        error.textContent = (ex as Error).message;
        folders.textContent = '';
        parent.disabled = !path;
        parent.onclick = () => void browse('');
      }
    }
    $('#cancel').onclick = () => dialog.close();
    if (!config.desktop) void browse(model.path?.split('/').slice(0, -1).join('/') ?? '');
    form.onsubmit = async e => {
      e.preventDefault();
      if (this.pending || submitButton.disabled) return;
      this.pending = 'file';
      form.inert = true;
      try {
        const result = open
          ? await api<Project>('projects?path=' + encodeURIComponent(selected!))
          : await api<Project>('projects', 'POST', {
            parent: location, name: name.value.trim(), diagram: mode === 'new' ? emptyDiagram() : model.diagram,
            sourcePath: mode === 'saveAs' ? model.path : null,
          });
        if (!form.isConnected || !dialog.open) return;
        dialog.close();
        this.view.cancel();
        if (mode === 'saveAs') {
          model.path = result.path;
          model.revision = result.revision;
          model.name = basename(result.path);
          model.saved = JSON.stringify(result.diagram);
          model.onChange();
        } else {
          model.load(result.diagram, basename(result.path), result.path, result.revision);
          this.view.fit(true);
        }
        if (!runAfterSave) toast(open ? t('editor.file.opened') : mode === 'new' ? t('editor.file.created') : t('editor.file.saved'));
      } catch (ex) {
        error.textContent = (ex as Error).message;
        return;
      } finally {
        this.pending = undefined;
        form.inert = false;
      }
      if (runAfterSave) this.command('run');
    };
  }
}

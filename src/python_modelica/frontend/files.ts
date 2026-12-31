import { t } from './i18n.js';
import { Canvas } from './canvas.js';
import { config, Diagram, emptyDiagram, IsothermalProperties, model, RootDiagram, uniqueId } from './model.js';
import { setPanelVisible } from './panels.js';
import { $, dialog, escape, icon, modal, toast } from './ui.js';

interface Project { path: string; diagram: RootDiagram; revision: string }
interface SaveRequest { diagram: RootDiagram; destination?: { parent: string; name: string } }
interface Progress { completed: number; total: number }
type JobResult = { result: string; elapsedSeconds: number; warning?: string } | { compiled: true } | { cancelled: true };
interface Listing { root: string; path: string; project: boolean; folders: { name: string; project: boolean }[] }
type Mode = 'open' | 'new' | 'saveAs';
type Action = 'save' | 'compile' | 'run';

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

function watchProgress(path: string, runId: string, compiling: boolean) {
  const meter = $('#run-meter');
  const bar = $<HTMLProgressElement>('#run-progress');
  const label = $('#run-percent');
  const cancel = $<HTMLButtonElement>('#cancel-run');
  const controller = new AbortController();
  const url = 'projects/progress?path=' + encodeURIComponent(path);
  bar.removeAttribute('value');
  bar.dataset.i18nAriaLabel = compiling ? 'editor.compiling' : 'ui.progress';
  bar.setAttribute('aria-label', t(bar.dataset.i18nAriaLabel));
  label.dataset.i18n = 'editor.preparing';
  label.textContent = t('editor.preparing');
  meter.hidden = false;
  cancel.disabled = false;
  let retry: number | undefined;
  async function requestCancel() {
    try {
      const { cancelled } = await api<{ cancelled: boolean }>(
        'projects/cancel', 'POST', { path, runId }, controller.signal);
      // A click during startup can reach the server before the run request.
      if (!cancelled && !controller.signal.aborted) retry = window.setTimeout(requestCancel, 250);
    } catch (error) {
      if (controller.signal.aborted) return;
      cancel.disabled = false;
      label.dataset.i18n = 'editor.preparing';
      label.textContent = t('editor.preparing');
      toast((error as Error).message, true);
    }
  }
  cancel.onclick = () => {
    cancel.disabled = true;
    label.dataset.i18n = 'editor.cancelling';
    label.textContent = t('editor.cancelling');
    void requestCancel();
  };
  let waiting = false;
  // Compilation can be cancelled, but has no simulation steps to poll.
  const timer = compiling ? undefined : window.setInterval(async () => {
    if (waiting || cancel.disabled) return;
    waiting = true;
    try {
      const { progress } = await api<{ progress: Progress | null }>(url, 'GET', undefined, controller.signal);
      if (!progress || controller.signal.aborted || cancel.disabled) return;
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
    window.clearTimeout(retry);
    controller.abort();
    cancel.onclick = null;
    meter.hidden = true;
  };
}

const basename = (path: string) => path.split('/').at(-1) || path;
const readProject = (path: string) => api<Project>('projects?path=' + encodeURIComponent(path));
function loadProject({ diagram, path, revision }: Project) {
  model.load(diagram, basename(path), path, revision);
}

export async function openInitialProject(path: string) {
  try {
    loadProject(await readProject(path));
  } catch (error) {
    toast((error as Error).message, true);
  }
}

const input = $<HTMLInputElement>('#import-input');
const join = (base: string, name: string) => base && !base.endsWith('/') ? base + '/' + name : base + name;

function confirmDeletion(form: HTMLFormElement, name: string): Promise<boolean> {
  const prompt = document.createElement('dialog');
  prompt.setAttribute('aria-labelledby', 'delete-title');
  prompt.setAttribute('aria-describedby', 'delete-message');
  prompt.innerHTML = `<h3 id="delete-title">${t('editor.file.deleteTitle')}</h3>
    <p id="delete-message"></p>
    <div class="buttons">
      <button id="cancel-delete" type="button" class="secondary" autofocus>${t('editor.cancel')}</button>
      <button id="confirm-delete" type="button" class="danger">${t(config.desktop ? 'editor.file.trash' : 'editor.delete')}</button>
    </div>`;
  form.append(prompt);
  $('#delete-message').textContent = t(config.desktop ? 'editor.file.confirmTrash' : 'editor.file.confirmDelete', { name });
  $('#cancel-delete').onclick = () => prompt.close();
  $('#confirm-delete').onclick = () => prompt.close('delete');
  return new Promise(resolve => {
    prompt.onclose = () => {
      prompt.remove();
      resolve(prompt.returnValue === 'delete');
    };
    prompt.showModal();
  });
}

export class Files {
  private pending?: 'file' | Action;
  private runDiagram?: RootDiagram;
  private queuedSave?: SaveRequest;
  private lastRun?: { path: string; diagram?: RootDiagram; elapsedSeconds: number };

  get running() { return !!this.runDiagram; }
  get compiling() { return this.pending === 'compile'; }
  get busy() { return this.running || this.compiling; }
  get saving() { return this.pending === 'save'; }
  get saveQueued() { return !!this.queuedSave; }
  get lastRunSeconds() { return this.lastRun?.elapsedSeconds; }

  constructor(private view: Canvas) {
    model.fetchLibrary = async (path, name) => {
      const result = await api<{ diagram: Diagram | null }>('projects/library?' + new URLSearchParams({ path, name }));
      return result.diagram;
    };
    model.fetchMesh = (path, file) => api('projects/mesh?' + new URLSearchParams({ path, file }));
    model.fetchExampleMeshes = (path, example) => api('projects/example-meshes?' + new URLSearchParams({ path, example }));
    // The inspector shows this preview on every deselection, even for non-liquid projects.
    let preview: { key: string; result: Promise<IsothermalProperties> } | undefined;
    model.fetchIsothermalProperties = pressure => {
      const data = { config: model.isothermalConfig, pressure };
      const key = JSON.stringify(data);
      if (preview?.key !== key) {
        const result = api<IsothermalProperties>('isothermal-liquid/properties', 'POST', data);
        preview = { key, result };
        result.catch(() => { if (preview?.result === result) preview = undefined; });
      }
      return preview.result;
    };
    model.fetchGasProperties = (config, temperature, pressure) =>
      api('gas/preview', 'POST', { config, temperature, pressure });
    model.fetchLiquidProperties = temperature => api('thermal-liquid/properties', 'POST', {
      fluid: model.thermalLiquid.id, concentration: model.liquidConcentration,
      basis: model.thermalLiquid.volume ? model.liquidBasis : undefined, temperature,
    });
    input.onchange = async () => {
      const file = input.files?.[0];
      if (!file || this.pending) return;
      this.pending = 'file';
      input.value = '';
      try {
        if (file.size > config.maxBytes) throw Error(t('editor.file.size', { size: config.maxBytes / 1024 ** 2 }));
        const diagram = await api<RootDiagram>('validate', 'POST', JSON.parse(await file.text()));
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
      if (this.busy || this.saving || model.dirty || (field && field.value !== field.defaultValue) || document.querySelector('#inspector input:invalid')) {
        e.preventDefault();
        e.returnValue = true;
      }
    });
  }

  runStatus() {
    if (this.lastRun && this.lastRun.path !== model.path) this.lastRun = undefined;
    if (this.lastRun?.diagram && (this.lastRun.diagram !== model.root || model.dirty)) {
      // Editing invalidates the completion status, but not the last successful duration.
      this.lastRun.diagram = undefined;
    }
    if (this.running) return t(this.saving ? 'editor.waitingForSave' : 'editor.running');
    if (this.compiling) return t('editor.compiling');
    if (this.saving) return t('editor.saving');
    return this.lastRun?.diagram ? t('editor.completed') : '';
  }

  command(action: string) {
    const queueRun = action === 'run' && this.saving && !this.running;
    if (this.pending && !queueRun && !(this.busy && ['save', 'saveAs', 'export'].includes(action))) return;
    document.querySelector<HTMLInputElement>('#inspector input:focus')?.blur();
    // A shortcut may have just committed a path whose definition is still loading.
    if (model.pendingReference) {
      void model.pendingReference.then(ok => { if (ok) this.command(action); });
      return;
    }
    const invalid = document.querySelector<HTMLInputElement>('#inspector input:invalid');
    if (invalid && ['save', 'saveAs', 'export', 'compile', 'run'].includes(action)) {
      setPanelVisible('properties', true);
      invalid.focus();
      toast(invalid.validationMessage, true);
      return;
    }
    if (queueRun) {
      // The in-flight save will continue with this run only if it succeeds.
      this.beginJob('run');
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
      case 'save': case 'compile': case 'run':
        if (model.path === null) this.picker('saveAs', action);
        else if (this.busy) this.deferSave();
        else void this.submit(model.path, action, action === 'run' ? undefined : { diagram: model.root });
        break;
      case 'import': input.click(); break;
      case 'export': {
        const a = document.createElement('a');
        const url = URL.createObjectURL(new Blob([JSON.stringify(model.document, null, 2)], { type: 'application/json' }));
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

  private beginJob(action: 'compile' | 'run') {
    if (action === 'compile') this.pending = 'compile';
    else {
      // As with undo history, edits replace the root rather than mutating it.
      // Keep the exact run request even while a manual save is still in flight.
      this.runDiagram = model.root;
      if (!this.pending) this.pending = model.dirty ? 'save' : 'run';
      if (this.lastRun) this.lastRun.diagram = undefined;
    }
    $('#toast').hidden = true;
    this.view.cancel();
    model.onChange(false);
  }

  private deferSave(destination = this.queuedSave?.destination) {
    this.queuedSave = { diagram: model.root, destination };
    model.onChange(false);
    toast(t(this.compiling ? 'editor.file.compileSaveQueued' : 'editor.file.saveQueued'));
  }

  private async save(path: string, { diagram, destination }: SaveRequest, beforeRun?: boolean) {
    const exampleNavball = model.exampleNavball;
    const submitted = exampleNavball === undefined ? diagram : { ...diagram, camera: model.camera };
    const result = destination
      ? await api<Project>('projects', 'POST', { ...destination, sourcePath: path, diagram: submitted, exampleNavball })
      : await api<Project>('projects', 'PUT', { path, diagram: submitted, exampleNavball, beforeRun, revision: model.revision });
    if (destination) {
      model.path = result.path;
      model.name = basename(result.path);
    }
    // Keep newer, unsaved edits visible and dirty.
    model.markSaved(result.diagram, result.revision, diagram);
    return result.path;
  }

  private reportError(message: string, operation?: 'run' | 'compile') {
    if (dialog.open) {
      // Leave an active dialog intact, including a run error preceding a save error.
      dialog.addEventListener('close', () => this.reportError(message, operation), { once: true });
      return;
    }
    if (!operation) return toast(message, true);
    modal(t('editor.file.' + operation + 'Error'), `<pre id="${operation}-error" role="alert"></pre>
      <div class="buttons"><button class="primary" id="dismiss-error" autofocus>${t('editor.button.ok')}</button></div>`);
    $('#' + operation + '-error').textContent = message;
    $('#dismiss-error').onclick = () => dialog.close();
  }

  private async submit(path: string, action: Action | 'queued', save?: SaveRequest) {
    let stopProgress: (() => void) | undefined;
    try {
      if (action === 'run' || action === 'compile') this.beginJob(action);
      else {
        this.pending = 'save';
        model.onChange(false);
      }
      // Compile regenerates even a clean project's scripts. A new project
      // already went through the writer in the initial save dialog.
      if (save) path = await this.save(path, save, this.compiling);
      const diagram = this.runDiagram;
      if (diagram) {
        // Include edits made between starting a manual save and pressing Run.
        // The automatic model save before Run must not commit waveform edits.
        if (model.saved !== JSON.stringify(diagram)) await this.save(path, { diagram }, true);
        if (this.pending !== 'run') {
          this.pending = 'run';
          model.onChange(false);
        }
      }
      if (this.busy) {
        const runId = uniqueId();
        stopProgress = watchProgress(path, runId, this.compiling);
        const response = await api<JobResult>(this.compiling ? 'projects/compile' : 'projects/run',
          'POST', { path, revision: model.revision, runId });
        if ('cancelled' in response) {
          toast(t(this.compiling ? 'editor.compileCancelled' : 'editor.cancelled'));
          return;
        }
        if ('compiled' in response) {
          toast(t('editor.file.compiled'));
          return;
        }
        this.lastRun = { path, diagram, elapsedSeconds: response.elapsedSeconds };
        const saved = t('editor.file.results', { path: response.result });
        toast(response.warning ? saved + ' ' + response.warning : saved, !!response.warning);
      } else if (action !== 'queued') toast(t('editor.file.saved'));
    } catch (error) {
      this.reportError((error as Error).message, this.compiling ? 'compile' : this.running ? 'run' : undefined);
    } finally {
      stopProgress?.();
      this.runDiagram = undefined;
      this.pending = undefined;
      const queued = this.queuedSave;
      this.queuedSave = undefined;
      // The server releases the project before returning success, cancellation or error.
      // Keep the run outcome visible while the status bar reports the save.
      if (queued) void this.submit(path, 'queued', queued);
      else model.onChange(false);
    }
  }

  private async picker(mode: Mode, action: Action = 'save') {
    const open = mode === 'open';
    let selected: string | null = null;
    let location = '';
    if (config.desktop) {
      if (!this.busy) this.pending = 'file';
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
        if (this.pending === 'file') this.pending = undefined;
      }
    }
    const title = t('editor.' + mode);
    const saveLabel = { save: 'save', compile: 'saveAndCompile', run: 'saveAndRun' }[action];
    const submit = t('editor.button.' + (open ? 'open' : mode === 'new' ? 'create' : saveLabel));
    const showList = !config.desktop || !open;
    const folderPicker = !showList
      ? `<div class="location picked">${icon('folder')}<span id="path">${escape(location)}</span></div>`
      : `<div class="location">
           ${config.desktop ? icon('folder') : `<button id="parent" title="${t('editor.file.up')}" type="button">${icon('up')}</button>`}
           <span id="path">${escape(location)}</span>
           <button id="refresh-folders" type="button">${icon('refresh')}${t('editor.file.refresh')}</button>
         </div>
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
    const refresh = form.querySelector<HTMLButtonElement>('#refresh-folders');
    const error = $('#error');
    if (mode === 'saveAs') {
      name.value = this.queuedSave?.destination?.name ?? model.name;
      name.select();
    }
    function deleteButton(project: string, target: string) {
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'delete-project';
      remove.innerHTML = icon('trash') + t('editor.delete');
      remove.setAttribute('aria-label', t('editor.file.deleteProject', { name: project }));
      remove.disabled = model.path === target || !!model.path?.startsWith(target + '/');
      if (remove.disabled) remove.title = t('editor.file.deleteSource');
      remove.onclick = () => void removeProject(project);
      return remove;
    }
    async function removeProject(project: string) {
      if (!await confirmDeletion(form, project)) return;
      form.inert = true;
      error.textContent = '';
      try {
        await api('projects', 'DELETE', showList ? { parent: location, name: project } : { path: location });
        if (!form.isConnected || !dialog.open) return;
        if (showList) await browse(location, true);
        else dialog.close();
      } catch (ex) {
        error.textContent = (ex as Error).message;
      } finally {
        form.inert = false;
        if (form.isConnected && dialog.open) (open ? refresh : name)?.focus();
      }
    }
    async function listingFor(path: string): Promise<Listing> {
      if (!config.desktop) return api<Listing>('folders?path=' + encodeURIComponent(path));
      const { projects } = await api<{ projects: string[] }>('desktop/projects?parent=' + encodeURIComponent(path));
      return { root: '', path, project: false, folders: projects.map(name => ({ name, project: true })) };
    }
    async function browse(path: string, refreshing = false) {
      const folders = $('#folders');
      const parent = form.querySelector<HTMLButtonElement>('#parent');
      const previous = refreshing ? selected : null;
      const scrollTop = refreshing ? folders.scrollTop : 0;
      // The native picker has already fixed the destination, even if listing fails.
      if (!config.desktop) submitButton.disabled = true;
      if (parent) parent.disabled = true;
      if (refresh) refresh.disabled = true;
      error.textContent = '';
      folders.textContent = t('editor.file.loading');
      selected = null;
      try {
        const listing = await listingFor(path);
        if (!form.isConnected) return;
        location = listing.path;
        $('#path').textContent = join(listing.root, location);
        if (open && listing.project && (!previous || previous === location)) selected = location;
        folders.innerHTML = '';
        for (const entry of listing.folders) {
          const folder = document.createElement(config.desktop ? 'div' : 'button');
          const target = join(location, entry.name);
          folder.className = 'folder-entry';
          folder.title = entry.name;
          folder.innerHTML = `${icon('folder')}<span>${escape(entry.name)}</span>${entry.project ? '<small>diagram.json</small>' : ''}`;
          if (folder instanceof HTMLButtonElement) {
            folder.type = 'button';
            folder.insertAdjacentHTML('beforeend', icon('right'));
            folder.onclick = e => {
              if (open && entry.project && !(e.target as Element).closest('svg:last-child')) {
                selected = target;
                folders.querySelector('.chosen')?.classList.remove('chosen');
                folder.classList.add('chosen');
                submitButton.disabled = false;
              } else void browse(target);
            };
          }
          if (open && entry.project) {
            folder.ondblclick = () => form.requestSubmit();
            if (target === previous) {
              selected = target;
              folder.classList.add('chosen');
            }
          }
          if (entry.project) {
            const row = document.createElement('div');
            row.className = 'project-row';
            row.append(folder, deleteButton(entry.name, target));
            folders.append(row);
          } else folders.append(folder);
        }
        submitButton.disabled = open && selected === null;
        folders.scrollTop = scrollTop;
        if (!folders.childElementCount) folders.textContent = t(config.desktop ? 'editor.file.noProjects' : 'editor.file.empty');
      } catch (ex) {
        error.textContent = (ex as Error).message;
        folders.textContent = '';
      } finally {
        if (parent) {
          parent.disabled = !path || path === config.projectHome;
          parent.onclick = () => void browse(path.split('/').slice(0, -1).join('/'));
        }
        if (refresh) refresh.disabled = false;
      }
    }
    $('#cancel').onclick = () => dialog.close();
    if (!showList) $('.location.picked').append(deleteButton(basename(location), location));
    if (refresh) refresh.onclick = () => void browse(location, true);
    if (showList) void browse(config.desktop ? location
      : this.queuedSave?.destination?.parent ?? model.path?.split('/').slice(0, -1).join('/') ?? '');
    form.onsubmit = async e => {
      e.preventDefault();
      if (submitButton.disabled) return;
      if (mode === 'saveAs' && this.busy) {
        this.deferSave({ parent: location, name: name.value.trim() });
        dialog.close();
        return;
      }
      if (this.pending) return;
      this.pending = 'file';
      form.inert = true;
      try {
        const submitted = model.root;
        const result = open
          ? await readProject(selected!)
          : await api<Project>('projects', 'POST', {
            parent: location, name: name.value.trim(), diagram: mode === 'new' ? emptyDiagram() : model.document,
            sourcePath: mode === 'saveAs' ? model.path : null,
            exampleNavball: mode === 'saveAs' ? model.exampleNavball : undefined,
          });
        if (!form.isConnected || !dialog.open) return;
        dialog.close();
        this.view.cancel();
        if (mode === 'saveAs') {
          model.path = result.path;
          model.name = basename(result.path);
          model.markSaved(result.diagram, result.revision, submitted);
          model.onChange();
        } else {
          loadProject(result);
          this.view.fit(true);
        }
        if (action === 'save') toast(open ? t('editor.file.opened') : mode === 'new' ? t('editor.file.created') : t('editor.file.saved'));
      } catch (ex) {
        error.textContent = (ex as Error).message;
        return;
      } finally {
        this.pending = undefined;
        form.inert = false;
      }
      if (action !== 'save') void this.submit(model.path!, action);
    };
  }
}

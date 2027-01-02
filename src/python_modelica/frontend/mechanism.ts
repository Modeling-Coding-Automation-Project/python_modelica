import { navigation } from './navigation.js';
import { onLanguageChange, t } from './i18n.js';
import { drawMarkers } from './mechanism-markers.js';
import { drawNavball } from './mechanism-navball.js';
import { PartsPane } from './mechanism-parts.js';
import { fetchVectors, Playback, PlaybackChanged } from './mechanism-playback.js';
import { compass, renderer } from './mechanism-render.js';
import { add, Camera, fetchMesh, loadVectors, MarkerPose, markerPoses, Pose, poses, Scene } from './mechanism-scene.js';
import { exportVideo, initVideoExport, videoDialog } from './mechanism-video.js';
import { onThemeChange } from './theme.js';
import { $, dialog, toast } from './ui.js';

const viewport = $<HTMLCanvasElement>('#viewport');
const markers = $<HTMLCanvasElement>('#joint-markers');
const triad = $<HTMLCanvasElement>('#compass').getContext('2d')!;
const project = $<HTMLSelectElement>('#project');
const saveCamera = $<HTMLButtonElement>('#save-camera');
const speed = $<HTMLSelectElement>('#camera-speed');
const playback = $<HTMLSelectElement>('#playback-speed');
const seek = $<HTMLInputElement>('#seek');
const play = $<HTMLButtonElement>('#play');
const stop = $<HTMLButtonElement>('#stop');
const focusBody = $<HTMLButtonElement>('#focus-body');
const focusOrigin = $<HTMLButtonElement>('#focus-origin');
const fit = $<HTMLButtonElement>('#fit');
const follow = $<HTMLButtonElement>('#follow');
const followPosition = $<HTMLButtonElement>('#follow-position');
const followRotation = $<HTMLButtonElement>('#follow-rotation');
const grid = $('#grid');
const highlight = $('#highlight');
const navball = $<HTMLButtonElement>('#toggle-navball');
const proxies = $('#proxies');
const forces = $('#force-vectors');
const torques = $('#torque-vectors');
const camera = new Camera();
let savedView: Camera['view'] | undefined;
// Toggling the instruments during playback download does not move the camera.
const cameraPose = () => JSON.stringify([camera.target, camera.distance, camera.yaw, camera.pitch]);
const keys = new Set<string>();
let scene: Scene = { path: '', revision: '', bodies: [], time: [], frames: [] };
let pendingPlayback: Playback | undefined;
let vectorRequest: AbortController | undefined;
let initialView: string | undefined;
let bodies: Pose[] = [];
let frames: MarkerPose[] = [];
const parts = new PartsPane(() => { updateSelection(); showPose(); paint(); }, focus);
let seconds = 0;
let playing = false;
let previous = 0;
let animation = 0;
let flying = false;
let path = new URL(location.href).searchParams.get('path') ?? '';
let draw: ReturnType<typeof renderer>;
const pressed = (button: HTMLElement) => button.getAttribute('aria-pressed') === 'true';
const set = (button: HTMLElement, value: boolean) => button.setAttribute('aria-pressed', String(value));
const partPose = (name: string) => bodies.find(item => item.name === name) ?? frames.find(item => item.name === name);
const anchor = (item: Pose | MarkerPose) => 'center' in item ? item.center : item.position;
const duration = () => scene.time.at(-1) ?? 0;
const timeText = (value: number) => value.toFixed(duration() < 0.1 && duration() > 0 ? 6 : 3) + ' s';

function paint() {
  const showOutline = pressed(highlight);
  const selection = { checked: parts.checked, active: showOutline ? parts.active : '' };
  draw?.(camera, bodies, selection, pressed(grid), pressed(proxies) ? scene.proxies : undefined);
  const vectors = loadVectors(scene, seconds, bodies, frames, parts.checked, pressed(forces), pressed(torques));
  drawMarkers(markers, camera, frames.filter(item => parts.checked.has(item.name)), parts.active, triad.canvas,
    showOutline, vectors);
  compass(triad, camera);
  drawNavball(camera.navball ? partPose(parts.active) : undefined);
}
onThemeChange(paint);

function followActivePart(position: boolean, rotate: boolean) {
  const item = partPose(parts.active);
  if (item && (position || rotate)) {
    camera.following = { name: item.name, anchor: anchor(item), position, quaternion: rotate ? item.quaternion : undefined };
    camera.track(scene, seconds, item, false);
  } else camera.following = undefined;
}

function updateSelection() {
  if (camera.following) {
    const { name, position, quaternion } = camera.following;
    if (!parts.checked.has(name)) camera.following = undefined;
    // Start both measurements at the new part's pose without moving the camera.
    else if (name !== parts.active) followActivePart(position, Boolean(quaternion));
  }
  const following = camera.following;
  const active = Boolean(following);
  if (active || !parts.active) set(follow, false);
  set(followPosition, Boolean(following?.position));
  set(followRotation, Boolean(following?.quaternion));
  for (const button of [navball, focusBody, follow, followPosition, followRotation]) button.disabled = !parts.active;
  $('#following strong').textContent = following?.name ?? '';
  $('#following').hidden = $('#follow-hint').hidden = !active;
  $('#navigation-hint').hidden = active;
}

function showPose(track = true) {
  parts.update(bodies);
  parts.update(frames);
  const following = camera.following;
  const item = partPose(following?.name ?? parts.active);
  if (!item) return;
  if (following) camera.track(scene, seconds, item, track);
  else if (track && pressed(follow)) camera.target = anchor(item);
}

function sample(value: number, track?: boolean) {
  seconds = Math.max(0, Math.min(value, duration()));
  seek.value = String(seconds);
  $('#time').textContent = timeText(seconds);
  bodies = poses(scene, seconds);
  frames = markerPoses(scene, seconds);
  showPose(track);
}

function schedule() {
  if (animation) return;
  previous = performance.now();
  animation = requestAnimationFrame(frame);
}

function setPlaying(value: boolean) {
  playing = value;
  play.classList.toggle('playing', playing);
  const action = t(playing ? 'mechanism.pause' : 'mechanism.play');
  play.title = action;
  play.setAttribute('aria-label', action);
  if (playing) schedule();
}

function frame(now: number) {
  const dt = Math.max(0, now - previous) / 1000;
  previous = now;
  if (playing) {
    sample(seconds + dt * Number(playback.value));
    if (seconds >= duration()) setPlaying(false);
  }
  if (flying && keys.size) {
    const signed = (a: string, b: string) => Number(keys.has(a)) - Number(keys.has(b));
    const forward = signed('w', 's'), right = signed('d', 'a'), up = signed('e', 'q');
    set(follow, false);
    camera.fly(forward, right, up, Math.min(dt, 0.1) * Number(speed.value));
  }
  paint();
  animation = playing || (flying && keys.size) ? requestAnimationFrame(frame) : 0;
}

play.onclick = () => {
  if (!playing && seconds >= duration()) sample(0);
  setPlaying(!playing);
};
stop.onclick = () => { setPlaying(false); sample(0); paint(); };
seek.oninput = () => { setPlaying(false); sample(seek.valueAsNumber); paint(); };

// After a pointer click, Space should control playback instead of repeating
// the last camera, part or transport command. Keep keyboard focus for Tab users.
document.addEventListener('click', event => {
  if (event.detail > 0 && event.target instanceof Element && event.target.closest('main button, #refresh, #save-camera')) {
    viewport.focus({ preventScroll: true });
  }
});
for (const select of [project, speed, playback]) {
  let pointer = false;
  select.addEventListener('pointerdown', () => { pointer = true; });
  select.addEventListener('keydown', () => { pointer = false; });
  select.addEventListener('change', () => {
    if (pointer) viewport.focus({ preventScroll: true });
  });
}

function resize() {
  const width = Math.max(1, viewport.clientWidth), height = Math.max(1, viewport.clientHeight);
  const ratio = Math.min(2, window.devicePixelRatio);
  markers.width = viewport.width = Math.round(width * ratio);
  markers.height = viewport.height = Math.round(height * ratio);
  camera.aspect = width / height;
  paint();
}

function setupRenderer() {
  try {
    draw = renderer(viewport);
  } catch (error) {
    console.error(error);
  }
  resize();
}
viewport.addEventListener('webglcontextlost', event => {
  event.preventDefault();
  draw = undefined;
  setPlaying(false);
  labels();
});
viewport.addEventListener('webglcontextrestored', () => { setupRenderer(); labels(); });
new ResizeObserver(resize).observe(viewport);

function focus() {
  const item = partPose(parts.active);
  if (item && 'center' in item) {
    const diameter = item.shape === 'sphere' ? Math.max(...item.size) : Math.hypot(...item.size);
    camera.focus(item.center, diameter / 2);
  } else if (item) {
    // A frame has no dimensions. Center its origin without changing the zoom.
    camera.target = item.position;
  }
  paint();
}
focusBody.onclick = focus;
focusOrigin.onclick = () => {
  set(follow, false);
  camera.target = [0, 0, 0];
  paint();
};
fit.onclick = () => {
  set(follow, false);
  camera.fit(scene);
  paint();
};
for (const axis of ['X', 'Y', 'Z'] as const) {
  const look = (sign: 1 | -1) => {
    set(follow, false);
    camera.lookAlong(axis, sign);
    paint();
  };
  $('#look-' + axis.toLowerCase()).onclick = () => look(1);
  $('#look-negative-' + axis.toLowerCase()).onclick = () => look(-1);
}
follow.onclick = () => {
  if (camera.following) {
    camera.following = undefined;
    updateSelection();
  }
  set(follow, !pressed(follow));
  if (pressed(follow)) focus();
};
for (const button of [followPosition, followRotation]) {
  button.onclick = () => {
    release();
    set(button, !pressed(button));
    followActivePart(pressed(followPosition), pressed(followRotation));
    updateSelection();
  };
}
navball.onclick = () => {
  camera.navball = !camera.navball;
  set(navball, camera.navball);
  paint();
};
for (const toggle of [grid, highlight, proxies]) {
  toggle.onclick = () => { set(toggle, !pressed(toggle)); paint(); };
}

const vectorsEnabled = () => pressed(forces) || pressed(torques);
async function requestVectors() {
  if (!vectorsEnabled() || !scene.time.length || scene.vectors || vectorRequest) return;
  vectorRequest = new AbortController();
  const { signal } = vectorRequest;
  try {
    const tracks = await fetchVectors(scene, signal);
    if (!signal.aborted) scene.vectors = tracks;
  } catch (error) {
    if (signal.aborted) return;
    if (error instanceof PlaybackChanged) {
      void poll();
      return;
    }
    if (vectorsEnabled()) {
      console.warn(t('mechanism.vectorError'), error);
      set(forces, false);
      set(torques, false);
      toast(t('mechanism.vectorError'), true);
    }
  } finally {
    if (!signal.aborted) {
      vectorRequest = undefined;
      labels();
      paint();
    }
  }
}
for (const toggle of [forces, torques]) {
  toggle.onclick = () => {
    set(toggle, !pressed(toggle));
    void requestVectors();
    labels();
    paint();
  };
}

let drag: { button: number; x: number; y: number } | undefined;
function release() {
  flying = false;
  drag = undefined;
  keys.clear();
}
viewport.oncontextmenu = event => event.preventDefault();
viewport.onpointerdown = event => {
  viewport.focus();
  viewport.setPointerCapture(event.pointerId);
  drag = { button: event.button, x: event.clientX, y: event.clientY };
  flying = event.button === 2;
};
viewport.onpointermove = event => {
  if (!drag) return;
  const dx = event.movementX, dy = event.movementY;
  if (!dx && !dy) return;
  if (drag.button === 1 || event.buttons === 3) {
    set(follow, false);
    const [right, up] = camera.basis;
    const scale = 2 * camera.distance * camera.tangent / viewport.clientHeight;
    camera.target = add(add(camera.target, right, -dx * scale), up, dy * scale);
  } else {
    const orbit = drag.button === 0;
    if (!orbit) set(follow, false);
    camera.turn(dx, dy, orbit);
  }
  paint();
};
viewport.onpointerup = event => {
  if (drag?.button === 0 && Math.hypot(drag.x - event.clientX, drag.y - event.clientY) < 4) {
    const rect = viewport.getBoundingClientRect();
    const visible = bodies.filter(body => parts.checked.has(body.name));
    const name = camera.pick(visible, 2 * (event.clientX - rect.left) / rect.width - 1,
      1 - 2 * (event.clientY - rect.top) / rect.height);
    if (name) parts.select(name);
  }
  release();
};
viewport.ondblclick = focus;
viewport.onlostpointercapture = release;
viewport.onpointercancel = release;
window.addEventListener('blur', release);
viewport.onwheel = event => {
  event.preventDefault();
  if (flying) {
    const index = speed.selectedIndex - Math.sign(event.deltaY);
    speed.selectedIndex = Math.max(0, Math.min(index, speed.length - 1));
    return;
  }
  const ticks = event.deltaMode === 0 ? event.deltaY / 100 : Math.sign(event.deltaY);
  camera.distance = Math.max(1e-6, Math.min(1e12, camera.distance * Math.exp(0.15 * ticks)));
  paint();
};
saveCamera.onclick = async () => {
  const path = scene.path;
  try {
    const response = await fetch('/api/mechanism/camera', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, camera: camera.view }),
    });
    if (!response.ok) throw Error((await response.json()).error);
    if (path === scene.path) toast(t('mechanism.cameraSaved'));
  } catch (error) {
    toast(t('mechanism.cameraSaveError') + ' ' + (error as Error).message, true);
  }
};

// Editor saves request a live snapshot, including while playback follows a part.
let lastActive = Date.now();
for (const action of ['focus', 'pointerdown', 'wheel', 'keydown']) {
  window.addEventListener(action, () => lastActive = Date.now());
}
const events = new EventSource('/api/mechanism/events');
events.addEventListener('camera-request', event => {
  const { id } = JSON.parse(event.data);
  void fetch('/api/mechanism/camera/reply', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id, path: bodies.length ? scene.path : '', camera: savedView ?? camera.view, active: lastActive }),
  }).catch(error => console.warn(t('mechanism.cameraSaveError'), error));
});

window.addEventListener('keydown', event => {
  if (videoDialog.open) {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') event.preventDefault();
    return;
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
    event.preventDefault();
    if (!event.repeat) saveCamera.click();
    return;
  }
  if (event.ctrlKey || event.metaKey || dialog.open || event.isComposing) return;
  const key = event.key.toLowerCase();
  const stopShortcut = key === 'b';
  if (flying && ['w', 'a', 's', 'd', 'q', 'e'].includes(key)) {
    keys.add(key);
    schedule();
  } else if (event.target instanceof HTMLSelectElement) {
    return;
  } else if (key === 'f') focus();
  else if (key === 'o') focusOrigin.click();
  else if (stopShortcut || key === ' ' || event.code === 'Space') {
    if (event.altKey || event.shiftKey || event.defaultPrevented) return;
    if (event.target instanceof Element) {
      if (event.target.matches('input:not(#seek, [type=checkbox]), textarea, [contenteditable]')) return;
      if (!stopShortcut && event.target.matches('button:not(#play), summary, input[type=checkbox]')) return;
    }
    if (!event.repeat) (stopShortcut ? stop : play).click();
  } else return;
  event.preventDefault();
});
window.addEventListener('keyup', event => keys.delete(event.key.toLowerCase()));
$('#guide').onclick = () => dialog.showModal();
$('#cancel-x').onclick = () => dialog.close();

function vectorLoadingStatus() {
  // A click can precede the end of the playback download that supplies the time grid.
  if (!pendingPlayback && !vectorRequest) return;
  if (pressed(forces)) return pressed(torques) ? 'mechanism.loadingVectors' : 'mechanism.loadingForceVectors';
  if (pressed(torques)) return 'mechanism.loadingTorqueVectors';
}

function labels() {
  const loading = vectorLoadingStatus();
  exportVideo.disabled = !draw || !duration() || !bodies.length || Boolean(loading);
  const status = loading ?? (!scene.revision ? 'ui.loading' : !bodies.length ? 'mechanism.empty'
    : pendingPlayback ? 'mechanism.loadingPlayback' : scene.time.length ? 'mechanism.result' : 'mechanism.initial');
  $('#status').classList.toggle('loading-vectors', Boolean(loading));
  $('#status span').textContent = t(status);
  $('#empty-model').hidden = Boolean(draw && bodies.length);
  $('#empty-model h2').textContent = t(draw ? status : 'mechanism.graphicsError');
  $('#empty-model p').textContent = draw && scene.revision ? t('mechanism.emptyHint') : '';
  const hint = $('#no-results');
  hint.hidden = !bodies.length || Boolean(pendingPlayback || scene.time.length);
  hint.textContent = t(scene.stale ? 'mechanism.staleResults' : 'mechanism.noResults');
  project.options[0].text = t('mechanism.latest') + (!path && scene.path ? ' · ' + scene.path : '');
  setPlaying(playing);
}
onLanguageChange(labels);

function timeline(keepView = false) {
  play.disabled = stop.disabled = playback.disabled = seek.disabled = !duration();
  seek.max = String(duration());
  $('#duration').textContent = timeText(duration());
  // Reopening starts at t=0 even if the offset was saved mid-playback.
  // A live model edit instead keeps the current eye and resets the anchor.
  sample(0, !keepView && Boolean(camera.following));
  void requestVectors();
  labels();
  paint();
}

function load(data: Scene & { playback?: boolean }) {
  setPlaying(false);
  vectorRequest?.abort();
  vectorRequest = undefined;
  const keepView = scene.path === data.path && scene.bodies.length > 0;
  if (!keepView) camera.restore(data);
  else if (camera.navball === scene.camera?.navball) {
    // An example can update this preference without moving the live camera.
    camera.navball = data.camera?.navball;
  }
  set(navball, Boolean(camera.navball));
  const keep = keepView ? parts.active : '';
  scene = data;
  updateLinks(data.path || path);
  pendingPlayback = data.playback ? new Playback(data) : undefined;
  proxies.hidden = !data.proxies?.length;
  parts.load(data, keepView);
  if (!keep || parts.active !== keep) set(follow, false);
  updateSelection();
  saveCamera.disabled = !data.path || !data.bodies.length;
  // Fit the trajectory only if the user has not moved the initial camera.
  initialView = !keepView && !data.camera && pendingPlayback ? cameraPose() : undefined;
  timeline(keepView);
}

async function projects() {
  try {
    const response = await fetch('/api/mechanism/projects');
    if (!response.ok) return;
    const list: string[] = (await response.json()).projects;
    if (path && !list.includes(path)) list.unshift(path);
    project.replaceChildren(project.options[0], ...list.map(item => new Option(item, item)));
    project.value = path;
  } catch {
    // The scene request reports server availability and retries.
  }
}

// URLs include the project and file version. Keep successful transfers even
// when a different file fails and the scene cannot yet be displayed.
const meshes = new Map<string, Float32Array>();
async function loadMeshes(data: Scene, signal: AbortSignal) {
  const imports = data.bodies.filter(body => body.shape === 'import');
  const urls = new Set(imports.map(body => body.mesh));
  for (const url of meshes.keys()) if (!urls.has(url)) meshes.delete(url);
  const downloads = await Promise.allSettled(Array.from(urls, async url => {
    if (!url) throw new Error(t('mechanism.loadError'));
    if (meshes.has(url)) return;
    const vertices = await fetchMesh(url, signal);
    if (!signal.aborted) meshes.set(url, vertices);
  }));
  for (const result of downloads) if (result.status === 'rejected') throw result.reason;
  for (const body of imports) body.vertices = meshes.get(body.mesh!);
}

let timer: number;
let active: AbortController | undefined;
let refreshPending = false;
async function poll() {
  if (videoDialog.open) return;
  // Refreshing or returning to this tab must not restart a large download.
  if (active) {
    refreshPending = true;
    return;
  }
  refreshPending = false;
  clearTimeout(timer);
  active = new AbortController();
  const { signal } = active;
  const params = new URLSearchParams({ preview: '1' });
  let failure = 'mechanism.loadError';
  if (path) params.set('path', path);
  if (scene.revision) params.set('revision', scene.revision);
  try {
    const response = await fetch('/api/mechanism?' + params, { signal });
    if (signal.aborted) return;
    if (response.status !== 204) {
      const data = await response.json();
      if (signal.aborted) return;
      if (!response.ok) throw new Error(data.error || t('mechanism.loadError'));
      failure = 'mechanism.meshError';
      await loadMeshes(data, signal);
      if (signal.aborted) return;
      load(data);
      $('#warning').hidden = true;
      void projects();
    }
    if (pendingPlayback) {
      failure = 'mechanism.playbackError';
      const tracks = await pendingPlayback.download(signal);
      if (signal.aborted) return;
      Object.assign(scene, tracks);
      pendingPlayback = undefined;
      if (initialView && !camera.following && initialView === cameraPose()) camera.fit(scene);
      timeline();
    }
    $('#warning').hidden = true;
  } catch (error) {
    if (signal.aborted) return;
    if (error instanceof PlaybackChanged) {
      pendingPlayback = undefined;
      refreshPending = true;
      return;
    }
    $('#warning').textContent = error instanceof TypeError ? t(failure) : String(error);
    $('#warning').hidden = false;
  } finally {
    if (!signal.aborted) {
      active = undefined;
      timer = window.setTimeout(poll, refreshPending ? 0 : document.hidden ? 3000 : 800);
    }
  }
}
const updateLinks = navigation(next => {
  if (path !== next && !videoDialog.open) selectProject(next);
});
updateLinks(path);
project.onchange = () => selectProject(project.value);
function selectProject(next: string) {
  active?.abort();
  active = undefined;
  meshes.clear();
  path = next;
  const url = new URL(location.href);
  if (path) url.searchParams.set('path', path);
  else url.searchParams.delete('path');
  history.replaceState(null, '', url);
  load({ path: '', revision: '', bodies: [], time: [], frames: [] });
  void poll();
}
$('#refresh').onclick = () => { void projects(); void poll(); };
document.addEventListener('visibilitychange', () => {
  if (document.hidden) setPlaying(false);
  else void poll();
});

initVideoExport(() => {
  // Keep one complete playback and the user's viewpoint for the entire export.
  clearTimeout(timer);
  active?.abort();
  active = undefined;
  const wasPlaying = playing;
  setPlaying(false);
  release();
  const time = seconds, view = camera.view;
  savedView = view;
  return {
    path: scene.path, duration: duration(), speed: Number(playback.value),
    render(time) {
      if (!draw) throw Error(t('mechanism.graphicsError'));
      sample(time);
      paint();
    },
    restore() {
      camera.restore({ ...scene, camera: view });
      sample(time, false);
      paint();
    },
    close() {
      savedView = undefined;
      if (wasPlaying && !document.hidden && draw) setPlaying(true);
      void poll();
    },
  };
});

setupRenderer();
labels();
void projects();
void poll();

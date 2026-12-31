import { add, BodyProxy, Camera, ContactProxy, dot, Pose, Vec } from './mechanism-scene.js';
import { isDark } from './theme.js';

// Each vertex stores position and normal, plus material RGB for imported meshes.
// Grid lines supply their RGB instead of a normal.
function box() {
  const vertices: number[] = [];
  for (let i = 0; i < 3; ++i) {
    const a = (i + 1) % 3, b = (i + 2) % 3;
    for (const direction of [-1, 1]) {
      const point = [0, 0, 0], normal = [0, 0, 0];
      point[i] = direction / 2;
      normal[i] = direction;
      for (const corner of [0, 1, 3, 0, 3, 2]) {
        point[a] = (corner & 1) - 0.5;
        point[b] = (corner >> 1) - 0.5;
        vertices.push(...point, ...normal);
      }
    }
  }
  return vertices;
}

function cylinder() {
  const vertices: number[] = [];
  const segments = 80;
  const radial = (i: number) => {
    const angle = (2 * Math.PI * i) / segments;
    return [Math.cos(angle), Math.sin(angle)];
  };
  for (let i = 0; i < segments; ++i) {
    const a = radial(i), b = radial(i + 1);
    for (const sign of [-1, 1]) {
      const z = sign / 2;
      for (const [x, y] of [a, b, [0, 0]]) vertices.push(x/2, y/2, z, 0, 0, sign);
      for (const [x, y] of [a, b]) vertices.push(x/2, y/2, z, x, y, 0);
      const [x, y] = sign > 0 ? a : b;
      vertices.push(x/2, y/2, -z, x, y, 0);
    }
  }
  return vertices;
}

function sphere() {
  const vertices: number[] = [];
  const bands = 48, segments = 96;
  // Each latitude strip ends at the first vertex of the next strip.
  for (let i = 0; i < bands; i++) {
    for (let j = 0; j <= segments; j++) {
      const longitude = -2 * Math.PI * (j % segments) / segments;
      for (const row of [i, i + 1]) {
        const latitude = Math.PI * (row / bands - 0.5);
        const r = Math.cos(latitude);
        const x = r * Math.cos(longitude), y = r * Math.sin(longitude), z = Math.sin(latitude);
        // Unit diameter, scaled along the local axes by the three specified diameters.
        vertices.push(x/2, y/2, z/2, x, y, z);
      }
    }
  }
  return vertices;
}

const radius = 80;
function grid(dark: boolean) {
  const vertices: number[] = [];
  const minor = dark ? [0.15, 0.20, 0.27] : [0.80, 0.85, 0.91];
  const major = dark ? [0.23, 0.30, 0.40] : [0.66, 0.73, 0.82];
  for (let i = -radius; i <= radius; i++) {
    const color = i % 5 ? minor : major;
    for (let j = -radius; j < radius; j += 8) {
      vertices.push(j, i, 0, ...color, j + 8, i, 0, ...color);
      vertices.push(i, j, 0, ...color, i, j + 8, 0, ...color);
    }
  }
  return vertices;
}

// Centred unit wireframes share the solid meshes' per-body size and transform.
function wireframe(shape: Pose['shape']) {
  const vertices: number[] = [];
  const orange = [1, 0.44, 0.03];
  const line = (a: Vec, b: Vec) => vertices.push(...a, ...orange, ...b, ...orange);
  if (shape === 'box') {
    for (const a of [-0.5, 0.5]) for (const b of [-0.5, 0.5]) {
      line([-0.5, a, b], [0.5, a, b]);
      line([a, -0.5, b], [a, 0.5, b]);
      line([a, b, -0.5], [a, b, 0.5]);
    }
    return vertices;
  }
  const circle = (i: number) => [Math.cos(i * Math.PI / 32) / 2, Math.sin(i * Math.PI / 32) / 2];
  for (let i = 0; i < 64; i++) {
    const [x, y] = circle(i), [u, v] = circle(i + 1);
    if (shape === 'cylinder') {
      for (const z of [-0.5, 0.5]) line([x, y, z], [u, v, z]);
      if (i % 8 === 0) line([x, y, -0.5], [x, y, 0.5]);
    } else {
      line([x, y, 0], [u, v, 0]);
      line([x, 0, y], [u, 0, v]);
      line([0, x, y], [0, u, v]);
    }
  }
  return vertices;
}

function proxyPlane() {
  const vertices: number[] = [];
  const teal = [0.0, 0.57, 0.50];
  for (let i = -6; i <= 6; i++) {
    vertices.push(i, -6, 0, ...teal, i, 6, 0, ...teal, -6, i, 0, ...teal, 6, i, 0, ...teal);
  }
  vertices.push(0, 0, 0, ...teal, 0, 0, 1, ...teal);
  for (const v of [-0.15, 0.15]) {
    vertices.push(v, 0, .75, ...teal, 0, 0, 1, ...teal, 0, v, .75, ...teal, 0, 0, 1, ...teal);
  }
  return vertices;
}

const worldAxes = [
  0, 0, 0, 0.92, 0.19, 0.20,  1, 0, 0, 0.92, 0.19, 0.20,
  0, 0, 0, 0.06, 0.62, 0.36,  0, 1, 0, 0.06, 0.62, 0.36,
  0, 0, 0, 0.11, 0.36, 0.97,  0, 0, 1, 0.11, 0.36, 0.97,
];

const vertex = `#version 300 es
layout(location=0) in vec3 point;
layout(location=1) in vec3 normal;
layout(location=2) in vec3 material;
uniform mat3 axes, camera;
uniform vec3 size, offset;
uniform vec2 tangent;
uniform float nearPlane;
uniform bool lines;
out vec3 local, surface, towardEye, tint;
flat out int cap;
void main() {
  vec3 world = axes * (point * size) + offset;
  vec3 view = transpose(camera) * world;
  // Perspective projection with a positive forward coordinate and infinite far plane.
  gl_Position = vec4(view.xy / tangent, view.z - 2.0 * nearPlane, view.z);
  gl_PointSize = 6.0;
  tint = material;
  local = point;
  cap = normal.z != 0.0 ? 1 : 0;
  towardEye = -world;
  // Inverse transpose preserves surface normals under non-uniform scaling.
  surface = lines ? normal : axes * (normal / size);
}`;

const fragment = `#version 300 es
precision highp float;
in vec3 local, surface, towardEye, tint;
flat in int cap;
uniform vec3 color;
uniform bool lines, cylinder, sphere, selected, imported, writingMask;
uniform highp sampler2D silhouette;
uniform float strokeWidth;
out vec4 pixel;
vec3 shaded() {
  vec3 N = normalize(surface);
  vec3 V = normalize(towardEye);
  if (imported && dot(N, V) < 0.0) N = -N;
  vec3 L = normalize(vec3(-0.5, -0.45, 0.85));
  float diffuse = max(0.0, dot(N, L));
  float specular = pow(max(0.0, dot(N, normalize(V+L))), 26.0);
  if (imported) {
    // Leave headroom for highlights on white materials against the sky.
    vec3 base = tint.r >= 0.0 ? tint : color;
    vec3 paint = base * (0.53 + 0.32 * diffuse + 0.07 * N.z)
               + vec3(0.03 + 0.12 * specular);
    float rim = 0.6 * (1.0 - smoothstep(0.0, 0.25, dot(N, V)));
    return mix(paint, paint * 0.6, rim);
  }
  vec3 paint = color * (0.66 + 0.30 * diffuse + 0.12 * N.z)
             + vec3(0.03 + 0.16 * specular);
  // Screen-space antialiasing keeps edges legible independently of camera distance.
  vec3 d = abs(0.5 - abs(local)) / max(fwidth(local), vec3(1e-6));
  float edge;
  if (sphere) {
    float facing = abs(dot(N, V));
    edge = facing / max(2.0 * fwidth(facing), 1e-6);
    // A small mark on local +X makes the rotation of a perfect sphere visible.
    float mark = length(local - vec3(0.5, 0.0, 0.0));
    float feather = max(fwidth(mark), 1e-6);
    paint = mix(paint, vec3(1.0), 0.55 * (1.0 - smoothstep(0.03-feather, 0.03+feather, mark)));
  } else if (cylinder) {
    float r = length(local.xy);
    edge = cap == 1 ? abs(r-0.5) / max(fwidth(r), 1e-6) : d.z;
    // A subtle index mark makes axial spin visible even for a circular cylinder.
    float line = abs(local.y) / max(fwidth(local.y), 1e-6);
    if (local.x > 0.23) paint = mix(paint, vec3(1.0), 0.45 * (1.0-smoothstep(0.6, 1.6, line)));
  } else {
    edge = min(max(d.x,d.y), min(max(d.y,d.z), max(d.z,d.x)));
  }
  return mix(paint * 0.45, paint, smoothstep(0.0, 1.45, edge));
}
void main() {
  if (writingMask) {
    pixel = vec4(1.0);
    return;
  }
  if (lines) {
    float fade = imported ? 1.0 : 1.0 - smoothstep(25.0, 80.0, length(local));
    pixel = vec4(imported ? vec3(1.0, 0.44, 0.03) : surface, fade);
    return;
  }
  vec3 paint = shaded();
  if (selected) {
    // Erode the silhouette by a few screen pixels. Only visible fragments
    // of the selected body receive the stroke, including around mesh holes.
    vec2 texel = 1.0 / vec2(textureSize(silhouette, 0));
    float inside = 1.0;
    for (int i = 0; i < 8; ++i) {
      float angle = radians(45.0 * float(i));
      vec2 sampleAt = gl_FragCoord.xy + strokeWidth * vec2(cos(angle), sin(angle));
      inside = min(inside, texture(silhouette, sampleAt * texel).r);
    }
    paint = mix(vec3(0.0, 0.82, 1.0), paint, inside);
  }
  pixel = vec4(paint, 1.0);
}`;

function program(gl: WebGL2RenderingContext) {
  const result = gl.createProgram()!;
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) ?? '');
    gl.attachShader(result, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(result);
  if (!gl.getProgramParameter(result, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(result) ?? '');
  gl.useProgram(result);
  return result;
}

// Use the imported mesh layout even for the first grid draw to avoid a Windows
// Qt WebEngine / ANGLE crash. Generated geometry leaves the material RGB at zero.
function withMaterial(vertices: number[]) {
  const data = new Float32Array(vertices.length / 6 * 9);
  for (let i = 0, j = 0; i < vertices.length; i += 6, j += 9) {
    for (let k = 0; k < 6; ++k) data[j + k] = vertices[i + k];
  }
  return data;
}

function mesh(gl: WebGL2RenderingContext, vertices: number[] | Float32Array, mode: number) {
  const vao = gl.createVertexArray();
  const buffer = gl.createBuffer();
  gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  const data = vertices instanceof Float32Array ? vertices : withMaterial(vertices);
  const count = data.length / 9;
  gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
  for (let i = 0; i < 3; i++) {
    gl.enableVertexAttribArray(i);
    gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 36, i * 12);
  }
  const draw = () => {
    gl.bindVertexArray(vao);
    gl.drawArrays(mode, 0, count);
  };
  draw.vao = vao;
  draw.dispose = () => {
    gl.deleteVertexArray(vao);
    gl.deleteBuffer(buffer);
  };
  return draw;
}

// Use the imported solid's existing vertex layout, file origin and GPU buffer.
// As in Mesh.contact_surface, filter by geometric normals, not shading normals.
function surfaceEdges(gl: WebGL2RenderingContext, vao: WebGLVertexArrayObject, data: Float32Array, road: boolean) {
  const indices = new Uint32Array(data.length / 27 * 6);
  let count = 0;
  for (let i = 0; i < data.length; i += 27) {
    const ax = data[i+9]-data[i], ay = data[i+10]-data[i+1], az = data[i+11]-data[i+2];
    const bx = data[i+18]-data[i], by = data[i+19]-data[i+1], bz = data[i+20]-data[i+2];
    const nx = ay*bz - az*by, ny = az*bx - ax*bz, nz = ax*by - ay*bx;
    const length = Math.sqrt(nx*nx + ny*ny + nz*nz);
    if (!length || (road && Math.abs(nz) < .5 * length)) continue;
    const a = i / 9;
    indices.set([a, a+1, a+1, a+2, a+2, a], count);
    count += 6;
  }
  const buffer = gl.createBuffer();
  gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices.subarray(0, count), gl.STATIC_DRAW);
  const draw = () => {
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffer);
    gl.drawElements(gl.LINES, count, gl.UNSIGNED_INT, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, null);
  };
  draw.vao = vao;
  draw.dispose = () => gl.deleteBuffer(buffer);
  return draw;
}

interface PartSelection {
  checked: ReadonlySet<string>;
  active: string;
}

// Render just the active solid into a single-channel texture. This uses the
// original triangles, so a flat imported face has an outline at any angle.
function selectionMask(gl: WebGL2RenderingContext) {
  const texture = gl.createTexture();
  const target = gl.createFramebuffer();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.bindFramebuffer(gl.FRAMEBUFFER, target);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
  let width = 0, height = 0;
  return (draw: () => void) => {
    if (width !== gl.drawingBufferWidth || height !== gl.drawingBufferHeight) {
      width = gl.drawingBufferWidth;
      height = gl.drawingBufferHeight;
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, width, height, 0, gl.RED, gl.UNSIGNED_BYTE, null);
    }
    gl.bindTexture(gl.TEXTURE_2D, null);
    gl.bindFramebuffer(gl.FRAMEBUFFER, target);
    gl.clear(gl.COLOR_BUFFER_BIT);
    draw();
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.bindTexture(gl.TEXTURE_2D, texture);
  };
}

export function renderer(canvas: HTMLCanvasElement) {
  const diagnostics = canvas.hasAttribute('data-diagnostics');
  if (diagnostics) console.info('[mechanism] Creating WebGL2 context');
  const gl = canvas.getContext('webgl2', { antialias: true });
  if (!gl) {
    if (diagnostics) console.warn('[mechanism] WebGL2 unavailable');
    return;
  }
  if (diagnostics) {
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    console.info('[mechanism]', gl.getParameter(gl.VERSION),
      gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
  }
  const shaders = program(gl);
  let dark = isDark();
  const objects = {
    box: mesh(gl, box(), gl.TRIANGLES),
    cylinder: mesh(gl, cylinder(), gl.TRIANGLES),
    sphere: mesh(gl, sphere(), gl.TRIANGLE_STRIP),
    grid: mesh(gl, grid(dark), gl.LINES),
    axes: mesh(gl, worldAxes, gl.LINES),
    proxyPlane: mesh(gl, proxyPlane(), gl.LINES),
  };
  const outlines = {
    box: mesh(gl, wireframe('box'), gl.LINES),
    cylinder: mesh(gl, wireframe('cylinder'), gl.LINES),
    sphere: mesh(gl, wireframe('sphere'), gl.LINES),
  };
  const location = (name: string) => gl.getUniformLocation(shaders, name);
  const axes = location('axes'), size = location('size'), offset = location('offset');
  const camera = location('camera'), tangent = location('tangent'), nearPlane = location('nearPlane');
  const color = location('color'), selected = location('selected');
  const writingMask = location('writingMask'), strokeWidth = location('strokeWidth');
  let mask: ReturnType<typeof selectionMask> | undefined;
  const isCylinder = location('cylinder'), isSphere = location('sphere');
  const isImported = location('imported');
  const lines = location('lines');
  const geometry = new Map<Float32Array | Vec[] | BodyProxy, ReturnType<typeof mesh>>();
  gl.enable(gl.BLEND);
  gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

  return (view: Camera, bodies: Pose[], parts: PartSelection, showGrid: boolean, proxies: ContactProxy[] = []) => {
    // Only grid vertices contain theme-dependent colors. Keep body meshes on the GPU.
    if (dark !== isDark()) {
      dark = isDark();
      objects.grid.dispose();
      objects.grid = mesh(gl, grid(dark), gl.LINES);
    }
    // Reuse buffers while only the pose changes. Release them when a mesh
    // disappears or is replaced and when the proxy overlay is turned off.
    const unused = new Set(geometry.keys());
    const render = (data: Float32Array | Vec[], proxy?: BodyProxy) => {
      const key = proxy ?? data;
      unused.delete(key);
      let draw = geometry.get(key);
      if (!draw) {
        if (!(data instanceof Float32Array)) draw = mesh(gl, data.flatMap(point => [...point, 1, 0.44, 0.03]), gl.POINTS);
        else if (proxy) draw = surfaceEdges(gl, geometry.get(data)!.vao, data, proxy.contactShape === 1);
        else draw = mesh(gl, data, gl.TRIANGLES);
        geometry.set(key, draw);
      }
      draw();
    };
    const eye = view.eye;
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix3fv(camera, false, view.basis.flat());
    gl.uniform2f(tangent, view.tangent * view.aspect, view.tangent);
    gl.uniform1f(nearPlane, view.distance / 5000);
    if (showGrid) {
      gl.uniform1i(isImported, 0);
      gl.uniform1i(lines, 1);
      gl.uniformMatrix3fv(axes, false, [1, 0, 0, 0, 1, 0, 0, 0, 1]);
      const spacing = 2 ** Math.round(Math.log2(view.distance / 25));
      const snap = (x: number) => 5 * spacing * Math.round(x / (5 * spacing));
      const origin: Vec = [snap(view.target[0]), snap(view.target[1]), 0];
      gl.uniform3fv(offset, add(origin, eye, -1));
      gl.uniform3f(size, spacing, spacing, spacing);
      gl.disable(gl.DEPTH_TEST);
      objects.grid();
      gl.enable(gl.DEPTH_TEST);
      const length = view.distance / 4;
      gl.uniform3f(size, length, length, length);
      gl.uniform3f(offset, -eye[0], -eye[1], -eye[2]);
      objects.axes();
    }
    gl.enable(gl.DEPTH_TEST);
    gl.uniform1i(lines, 0);
    const place = (body: Pose) => {
      const mesh = body.shape === 'import' || body.shape === 'beam';
      gl.uniform1i(isImported, Number(mesh));
      gl.uniformMatrix3fv(axes, false, body.axes.flat());
      if (mesh) {
        gl.uniform3f(size, 1, 1, 1);
        gl.uniform3fv(offset, add(body.position, eye, -1));
      } else {
        gl.uniform3fv(size, body.size);
        gl.uniform3fv(offset, add(body.center, eye, -1));
      }
    };
    const solid = (body: Pose) => {
      place(body);
      if (body.shape === 'import' || body.shape === 'beam') render(body.vertices!);
      else objects[body.shape]();
    };
    const active = parts.checked.has(parts.active) ? bodies.find(b => b.name === parts.active) : undefined;
    if (active) {
      mask ??= selectionMask(gl);
      gl.uniform1i(writingMask, 1);
      mask(() => solid(active));
      gl.uniform1i(writingMask, 0);
      gl.uniform1f(strokeWidth, 3 * Math.min(2, devicePixelRatio));
    }
    // Proxies use indices into the full body array, even when a body is hidden.
    for (const body of bodies) {
      if (!parts.checked.has(body.name)) continue;
      gl.uniform1i(isCylinder, Number(body.shape === 'cylinder'));
      gl.uniform1i(isSphere, Number(body.shape === 'sphere'));
      gl.uniform1i(selected, Number(active === body));
      gl.uniform3fv(color, body.color.map(channel => channel / 255));
      solid(body);
    }
    gl.uniform1i(lines, 1);
    for (const proxy of proxies) {
      if (proxy.body === null) {
        // Draw a camera-sized portion of the infinite plane, aligned with its own frame.
        const { center, axes: basis } = proxy;
        gl.uniform1i(isImported, 0);
        gl.uniformMatrix3fv(axes, false, basis.flat());
        gl.enable(gl.DEPTH_TEST);
        const spacing = 2 ** Math.round(Math.log2(view.distance / 7));
        const shift = add(view.target, center, -1);
        let origin = center;
        for (const axis of basis.slice(0, 2)) {
          origin = add(origin, axis, spacing * Math.round(dot(shift, axis) / spacing));
        }
        gl.uniform3fv(offset, add(origin, eye, -1));
        gl.uniform3f(size, spacing, spacing, spacing);
        objects.proxyPlane();
      } else {
        const body = bodies[proxy.body];
        if (!parts.checked.has(body.name)) continue;
        // Keep the far side of the wireframe visible through the solid.
        gl.disable(gl.DEPTH_TEST);
        place(body);
        if (body.shape === 'beam') {
          if (!body.sections || !proxy.radius) continue;
          const diameter = 2 * proxy.radius;
          gl.uniform1i(isImported, 0);
          gl.uniform3f(size, diameter, diameter, diameter);
          for (const section of [...body.sections, body]) {
            gl.uniform3fv(offset, add(section.position, eye, -1));
            gl.uniformMatrix3fv(axes, false, section.axes.flat());
            outlines.sphere();
          }
        } else if (body.shape === 'import') {
          if (proxy.contactShape) render(body.vertices!, proxy);
          else if (proxy.points?.length) render(proxy.points);
        } else outlines[body.shape]();
      }
    }
    for (const key of unused) {
      geometry.get(key)!.dispose();
      geometry.delete(key);
    }
  };
}

export const lightMarkers = {
  axes: ['#d43c41', '#03804b', '#2d63d8'], WorldForce: '#007c78', WorldTorque: '#b74f0a', FixedWingForce: '#7340b3',
  JetForce: '#147a41', IntakeDrag: '#bd354f', accent: '#2459dc', ink: '#20375b', backdrop: 'white',
};
export const darkMarkers = {
  axes: ['#ff858a', '#67dfac', '#82adff'], WorldForce: '#59d7cc', WorldTorque: '#feb578', FixedWingForce: '#c59aff',
  JetForce: '#86e4a3', IntakeDrag: '#ff89a3', accent: '#82adff', ink: '#e4ebf6', backdrop: '#101725',
};
export const markerColors = () => isDark() ? darkMarkers : lightMarkers;

// Fixed-size world triad remains visible even when the origin is off screen.
export function compass(ctx: CanvasRenderingContext2D, view: Camera) {
  const [right, up, front] = view.basis;
  const colors = markerColors();
  ctx.clearRect(0, 0, 208, 208);
  ctx.font = 'bold 20px sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineWidth = 4;
  ctx.lineCap = 'round';
  for (const axis of [0, 1, 2].sort((a, b) => front[b] - front[a])) {
    const x = 104 + right[axis] * 76, y = 104 - up[axis] * 76;
    ctx.strokeStyle = ctx.fillStyle = colors.axes[axis];
    ctx.beginPath();
    ctx.moveTo(104, 104);
    ctx.lineTo(x, y);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(x, y, 19, 0, 2 * Math.PI);
    ctx.fill();
    ctx.fillStyle = colors.backdrop;
    ctx.fillText('XYZ'[axis], x, y + 1);
  }
}

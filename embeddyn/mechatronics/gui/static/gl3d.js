// The WebGL2 renderer behind paint() of render3d.js: the same bodies and camera, with rounded edges, soft shadows,
// contact shading, metal, plastic and clear lenses, light from glowing parts, and bloom. No library.
//
// One WebGL context serves every 3-D view of the page: a frame is rendered off screen and copied into the view's own 2-D
// canvas, where the caller draws its labels. Without WebGL2 (or with ?painter in the address) render() returns null and
// paint() lets the processor draw the same picture (soft3d.js: a change of the light here belongs there too).
//
// A body may say more than its mesh, place and colour:
//   mat: 'metal' | 'gloss' | 'matte' | 'rubber' | 'lens'; alpha: 0..1 (a lens); light: 0..n (it lights what is around it);
//   bevel: edge radius in metres; lit: a textured quad that takes the light (a board's photo) instead of glowing itself.

export const MATERIALS = { metal: [0.3, 1], gloss: [0.22, 0], plastic: [0.46, 0], matte: [0.8, 0], rubber: [0.62, 0], lens: [0.08, 0] };
const FLOATS = 24;                                     // an instance: matrix, colour + alpha, roughness + metal + glow + bevel
const MAX_LIGHTS = 8;

const HEAD = '#version 300 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2DShadow;\n';
const VERTEX = `${HEAD}
layout(location=0) in vec3 aPos; layout(location=1) in vec3 aOff; layout(location=2) in vec3 aNor;
layout(location=3) in mat4 iM; layout(location=7) in vec4 iColor; layout(location=8) in vec4 iMat;
uniform mat4 uView; out vec3 vPos; out vec3 vNor; out vec4 vColor; out vec4 vMat; out vec2 vUv;
void main() {
  vec3 s = vec3(length(iM[0].xyz), length(iM[1].xyz), length(iM[2].xyz));
  float r = min(iMat.w, 0.3 * min(s.x, min(s.y, s.z)));
  vec3 local = aPos * s + aOff * r;
  mat3 R = mat3(iM[0].xyz / s.x, iM[1].xyz / s.y, iM[2].xyz / s.z);
  vPos = R * local + iM[3].xyz; vNor = R * normalize(aNor / s); vColor = iColor; vMat = iMat; vUv = vec2(0.0);
  gl_Position = uView * vec4(vPos, 1.0);
}`;
const QUAD_VERTEX = `${HEAD}
layout(location=0) in vec3 aPos; layout(location=1) in vec2 aUv; layout(location=2) in vec3 aNor;
uniform mat4 uView; out vec3 vPos; out vec3 vNor; out vec4 vColor; out vec4 vMat; out vec2 vUv;
void main() { vPos = aPos; vNor = aNor; vColor = vec4(1.0); vMat = vec4(0.55, 0.0, 0.0, 0.0); vUv = aUv; gl_Position = uView * vec4(aPos, 1.0); }`;
const DEPTH_FRAGMENT = `${HEAD}void main() {}`;
const FRAGMENT = `${HEAD}
in vec3 vPos; in vec3 vNor; in vec4 vColor; in vec4 vMat; in vec2 vUv; out vec4 color;
uniform vec3 uEye; uniform vec3 uSun; uniform mat4 uSunView; uniform sampler2DShadow uShadow; uniform sampler2D uAo; uniform sampler2D uTex;
uniform vec2 uSize; uniform float uTexel; uniform int uMode; uniform bool uHasAo; uniform int uLights;
uniform vec4 uLightPos[${MAX_LIGHTS}]; uniform vec3 uLightColor[${MAX_LIGHTS}]; uniform vec4 uFloor; uniform float uRoom;
vec3 linear(vec3 c) { return pow(c, vec3(2.2)); }
float box(vec3 d, vec3 at, float size, float soft) { return smoothstep(size - soft, size + soft, dot(d, normalize(at))); }
// a photo studio: bright walls all round, so that metal is light from each side, two soft boxes, a dim floor. Nothing in it is
// so bright that a face which mirrors it burns out: a thing is turned, and each of its faces does that once
vec3 studio(vec3 d, float rough) {
  vec3 c = mix(vec3(0.24, 0.235, 0.23), mix(vec3(0.78, 0.8, 0.84), vec3(0.58, 0.61, 0.66), clamp(d.y, 0.0, 1.0)), smoothstep(-0.25 - rough * 0.5, 0.25 + rough * 0.5, d.y));
  float soft = 0.03 + rough * 0.3;
  c += vec3(0.7, 0.68, 0.64) * box(d, vec3(0.45, 0.9, 0.25), 0.93, soft) * (1.0 - rough * 0.75);
  c += vec3(0.4, 0.45, 0.52) * box(d, vec3(-0.9, 0.5, -0.5), 0.95, soft) * (1.0 - rough * 0.8);
  return c;
}
float shadow(vec3 p, vec3 n) {
  vec4 q = uSunView * vec4(p + n * uTexel * 1.6, 1.0); vec3 c = q.xyz * 0.5 + 0.5;
  if (c.x < 0.0 || c.y < 0.0 || c.x > 1.0 || c.y > 1.0 || c.z > 1.0) return 1.0;
  float a = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) * 6.2832, sum = 0.0, step = 1.0 / float(textureSize(uShadow, 0).x);
  for (int i = 0; i < 12; i++) { float r = sqrt((float(i) + 0.5) / 12.0) * 3.2, t = float(i) * 2.39996 + a; sum += texture(uShadow, vec3(c.xy + vec2(cos(t), sin(t)) * r * step, c.z - 0.0006)); }
  return sum / 12.0;
}
void main() {
  vec4 base = vColor; float rough = vMat.x, metal = vMat.y, glow = vMat.z;
  if (uMode > 0) base = texture(uTex, vUv);
  if (uMode == 1 && base.a < 0.004) discard;
  if (uMode == 2) { if (base.a < 0.004) discard; color = vec4(linear(base.rgb) * 1.15, base.a); return; }   // a display, a halo: its own light
  vec3 N = normalize(vNor), V = normalize(uEye - vPos);
  if (dot(N, V) < 0.0) N = -N;
  vec3 albedo = linear(base.rgb);
  if (uFloor.w > 0.0) {                                // the desk: a fine grid that fades out with the desk itself
    vec2 g = abs(fract(vPos.xz / uFloor.w + 0.5) - 0.5) * uFloor.w, w = fwidth(vPos.xz);
    float line = 1.0 - min(min(smoothstep(0.0, w.x * 1.5, g.x), smoothstep(0.0, w.y * 1.5, g.y)), 1.0);
    albedo *= 1.0 + 0.16 * line;
    base.a = 1.0 - smoothstep(0.35, 1.0, length(vPos.xz - uFloor.xy) / uFloor.z);
  }
  vec3 f0 = mix(vec3(0.04), albedo, metal), diffuse = albedo * (1.0 - metal), L = uSun, H = normalize(L + V);
  float nl = max(dot(N, L), 0.0), nv = max(dot(N, V), 0.001), nh = max(dot(N, H), 0.0), vh = max(dot(V, H), 0.0);
  float a = max(rough * rough, 0.01), a2 = a * a, d = nh * nh * (a2 - 1.0) + 1.0, D = a2 / (3.14159 * d * d), k = (rough + 1.0) * (rough + 1.0) / 8.0;
  float G = 1.0 / ((nl * (1.0 - k) + k) * (nv * (1.0 - k) + k) * 4.0);
  vec3 F = f0 + (1.0 - f0) * pow(1.0 - vh, 5.0);
  float ao = uHasAo ? texture(uAo, gl_FragCoord.xy / uSize).r : 1.0;
  float lightHere = nl > 0.0 ? shadow(vPos, N) : 0.0;
  vec3 c = (diffuse * 0.33 + min(D * G, 0.5) * F) * vec3(2.3, 2.23, 2.12) * nl * lightHere;
  vec3 sky = mix(vec3(0.24, 0.235, 0.23), vec3(0.6, 0.63, 0.7), N.y * 0.5 + 0.5);
  vec3 FR = f0 + (max(vec3(1.0 - rough), f0) - f0) * pow(1.0 - nv, 5.0);
  c += (diffuse * sky * 0.72 + studio(reflect(-V, N), rough) * FR * mix(1.0, 1.1, metal)) * ao;
  c *= uRoom;
  for (int i = 0; i < uLights; i++) {
    vec3 to = uLightPos[i].xyz - vPos; float r2 = dot(to, to), reach = uLightPos[i].w;
    float fall = 1.0 / (1.0 + r2 / (reach * reach) * 6.0); fall *= fall;
    c += diffuse * uLightColor[i] * fall * (0.25 + 0.75 * max(dot(N, to / sqrt(r2 + 1e-9)), 0.0));
  }
  c += albedo * glow * 3.2;
  if (base.a < 1.0 && uFloor.w == 0.0 && uMode == 0) base.a = clamp(base.a + pow(1.0 - nv, 3.0) * 0.6 + glow * 0.3, 0.0, 1.0);   // a clear lens: edges show more
  color = vec4(c, base.a);
}`;
const SCREEN_VERTEX = `${HEAD}out vec2 uv; void main() { uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0); }`;
const AO_FRAGMENT = `${HEAD}in vec2 uv; out vec4 color; uniform sampler2D uDepth; uniform vec4 uLens; uniform float uReach;
// uLens: near, far, focal / half width, focal / half height
vec3 at(vec2 p) { float z = texture(uDepth, p).r * 2.0 - 1.0; float d = 2.0 * uLens.x * uLens.y / (uLens.y + uLens.x - z * (uLens.y - uLens.x)); return vec3((p * 2.0 - 1.0) / uLens.zw * d, d); }
void main() {
  if (texture(uDepth, uv).r >= 1.0) { color = vec4(1.0); return; }
  vec3 p = at(uv); vec2 px = 1.0 / vec2(textureSize(uDepth, 0));
  vec3 l = p - at(uv - vec2(px.x, 0.0)), r = at(uv + vec2(px.x, 0.0)) - p, b = p - at(uv - vec2(0.0, px.y)), t = at(uv + vec2(0.0, px.y)) - p;
  vec3 n = normalize(cross(abs(l.z) < abs(r.z) ? l : r, abs(b.z) < abs(t.z) ? b : t)); if (n.z > 0.0) n = -n;
  float spin = fract(sin(dot(floor(gl_FragCoord.xy), vec2(12.9898, 78.233))) * 43758.5453) * 6.2832, sum = 0.0;
  for (int i = 0; i < 14; i++) {
    float f = sqrt((float(i) + 0.5) / 14.0), a = float(i) * 2.39996 + spin;
    vec2 q = uv + vec2(cos(a), sin(a)) * f * uReach / p.z * uLens.zw * 0.5;
    vec3 d = at(q) - p; float far = dot(d, d);
    sum += max(0.0, dot(d, n) - 0.02 * uReach) / (far + 1e-9) * sqrt(far) * smoothstep(1.0, 0.0, sqrt(far) / (uReach * 1.6));
  }
  color = vec4(vec3(clamp(1.0 - sum / 14.0 * 2.6, 0.0, 1.0)), 1.0);
}`;
const BLUR_FRAGMENT = `${HEAD}in vec2 uv; out vec4 color; uniform sampler2D uImage; uniform vec2 uStep; uniform int uKind;
void main() {
  if (uKind == 0) { vec4 s = vec4(0.0); for (int x = 0; x < 4; x++) for (int y = 0; y < 4; y++) s += texture(uImage, uv + (vec2(x, y) - 1.5) * uStep); color = s / 16.0; return; }
  vec3 s = vec3(0.0); float w = 0.0;
  for (int i = -5; i <= 5; i++) { float g = exp(-float(i * i) / 10.0); vec3 c = texture(uImage, uv + uStep * float(i)).rgb; if (uKind == 2) c = max(c - 2.2, 0.0); s += min(c, 8.0) * g; w += g; }
  color = vec4(s / w, 1.0);
}`;
const FINAL_FRAGMENT = `${HEAD}in vec2 uv; out vec4 color; uniform sampler2D uImage; uniform sampler2D uNear; uniform sampler2D uWide; uniform bool uBloom;
void main() {
  vec3 c = texture(uImage, uv).rgb; if (uBloom) c += texture(uNear, uv).rgb * 0.5 + texture(uWide, uv).rgb * 0.45;
  float x = min(c.r, min(c.g, c.b)), off = x < 0.08 ? x - 6.25 * x * x : 0.04; c -= off;                   // Khronos' neutral tone map
  float peak = max(c.r, max(c.g, c.b)), start = 0.76;
  if (peak > start) { float d = 1.0 - start, p2 = 1.0 - d * d / (peak + d - start); c *= p2 / peak; c = mix(vec3(p2), c, 1.0 / (0.15 * (peak - p2) + 1.0)); }
  color = vec4(pow(c, vec3(1.0 / 2.2)), 1.0);
}`;
const SKY_FRAGMENT = `${HEAD}in vec2 uv; out vec4 color; uniform vec3 uTop; uniform vec3 uBottom; void main() { color = vec4(pow(mix(uBottom, uTop, uv.y), vec3(2.2)), 1.0); }`;

let gl = null, canvas = null, failed = false, programs = null, float16 = false, samples = 0, simple = false, frame = 0;
const meshes = new WeakMap(), textures = new Map(), targets = [];
let shadowMap = null, instances = null, instanceRoom = 0, quadBuffer = null, quadArray = null, emptyArray = null;

/** Why there is no WebGL picture, or the name of the graphics unit: for the tests and for a bug report. */
export const status = () => ({ ready: !!gl, failed, simple, samples, renderer: gl ? gl.getParameter(gl.RENDERER) : null, frame });

function compile(vertex, fragment) {
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source); gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  const at = {};
  for (let i = 0; i < gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS); i++) { const name = gl.getActiveUniform(program, i).name.replace('[0]', ''); at[name] = gl.getUniformLocation(program, name); }
  return { program, at };
}

function start() {
  if (gl || failed) return !!gl;
  if (new URLSearchParams(location.search).has('painter')) { failed = true; return false; }
  canvas = document.createElement('canvas');
  gl = canvas.getContext('webgl2', { antialias: false, alpha: false, powerPreference: 'high-performance' });
  if (!gl) { failed = true; return false; }
  try {
    float16 = !!gl.getExtension('EXT_color_buffer_float') || !!gl.getExtension('EXT_color_buffer_half_float');
    simple = /swiftshader|llvmpipe|software|basic render/i.test(String(gl.getParameter(gl.RENDERER)));     // drawn by the processor
    samples = simple ? 0 : Math.min(4, gl.getParameter(gl.MAX_SAMPLES));
    programs = { body: compile(VERTEX, FRAGMENT), quad: compile(QUAD_VERTEX, FRAGMENT), depth: compile(VERTEX, DEPTH_FRAGMENT), sky: compile(SCREEN_VERTEX, SKY_FRAGMENT),
      ao: compile(SCREEN_VERTEX, AO_FRAGMENT), blur: compile(SCREEN_VERTEX, BLUR_FRAGMENT), final: compile(SCREEN_VERTEX, FINAL_FRAGMENT) };
    instances = gl.createBuffer(); quadBuffer = gl.createBuffer(); quadArray = gl.createVertexArray(); emptyArray = gl.createVertexArray();
    gl.bindVertexArray(quadArray); gl.bindBuffer(gl.ARRAY_BUFFER, quadBuffer);
    for (const [k, n, o] of [[0, 3, 0], [1, 2, 12], [2, 3, 20]]) { gl.enableVertexAttribArray(k); gl.vertexAttribPointer(k, n, gl.FLOAT, false, 32, o); }
    gl.bindVertexArray(null);
    const size = simple ? 1024 : 2048, texture = gl.createTexture(), buffer = gl.createFramebuffer();
    gl.bindTexture(gl.TEXTURE_2D, texture); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, size, size);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE], [gl.TEXTURE_COMPARE_FUNC, gl.LEQUAL]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.bindFramebuffer(gl.FRAMEBUFFER, buffer); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, texture, 0);
    shadowMap = { texture, buffer, size };
    canvas.addEventListener('webglcontextlost', () => { gl = null; failed = true; });        // the processor takes over (soft3d.js)
  } catch (error) { console.warn('3-D without WebGL:', error.message); gl = null; failed = true; }
  return !!gl;
}

// -- geometry --------------------------------------------------------------------------------------------------------
// A vertex is a point of the unit mesh, its way along a rounded edge (times the bevel radius) and its normal.

function boxGeometry() {
  const data = [], at = new Map(), index = [];
  const vertex = (corner, axis) => {                   // the corner as the face of this axis has it
    const key = `${corner}|${axis}`;
    if (!at.has(key)) { const n = [0, 0, 0]; n[axis] = corner[axis]; at.set(key, data.length / 9); data.push(...corner.map((c) => c / 2), ...corner.map((c, k) => n[k] - c), ...n); }
    return at.get(key);
  };
  for (let axis = 0; axis < 3; axis++) for (const s of [-1, 1]) {
    const c = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => { const p = [0, 0, 0]; p[axis] = s; p[(axis + 1) % 3] = a; p[(axis + 2) % 3] = b; return vertex(p, axis); });
    index.push(c[0], c[1], c[2], c[0], c[2], c[3]);
  }
  for (let axis = 0; axis < 3; axis++) for (const a of [-1, 1]) for (const b of [-1, 1]) {              // the twelve edges
    const u = (axis + 1) % 3, v = (axis + 2) % 3, p = [0, 0, 0], q = [0, 0, 0];
    p[axis] = -1; q[axis] = 1; p[u] = q[u] = a; p[v] = q[v] = b;
    const c = [vertex(p, u), vertex(q, u), vertex(q, v), vertex(p, v)];
    index.push(c[0], c[1], c[2], c[0], c[2], c[3]);
  }
  for (const x of [-1, 1]) for (const y of [-1, 1]) for (const z of [-1, 1]) index.push(vertex([x, y, z], 0), vertex([x, y, z], 1), vertex([x, y, z], 2));
  return { data, index };
}

function roundGeometry(n) {
  const data = [], index = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2, c = Math.cos(a), s = Math.sin(a);
    for (const y of [-1, 1]) {
      data.push(c / 2, y / 2, s / 2, 0, -y, 0, c, 0, s);               // the side
      data.push(c / 2, y / 2, s / 2, -c, 0, -s, 0, y, 0);              // the cap
    }
    const p = i * 4, q = ((i + 1) % n) * 4;
    index.push(p, p + 2, q + 2, p, q + 2, q, p + 1, p, q, p + 1, q, q + 1, p + 2, p + 3, q + 3, p + 2, q + 3, q + 2);
  }
  for (const y of [-1, 1]) {
    const centre = data.length / 9, o = y < 0 ? 1 : 3;
    data.push(0, y / 2, 0, 0, 0, 0, 0, y, 0);
    for (let i = 0; i < n; i++) index.push(centre, i * 4 + o, ((i + 1) % n) * 4 + o);
  }
  return { data, index };
}

function ownGeometry(mesh) {
  const data = [], index = [];
  if (mesh.n) {
    mesh.v.forEach((p, k) => data.push(...p, 0, 0, 0, ...mesh.n[k]));
    for (const f of mesh.f) for (let k = 2; k < f.length; k++) index.push(f[0], f[k - 1], f[k]);
    return { data, index };
  }
  for (const f of mesh.f) {
    const [a, b, c] = f.map((k) => mesh.v[k]), u = b.map((x, k) => x - a[k]), w = c.map((x, k) => x - a[k]);
    const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], l = Math.hypot(...n) || 1, first = data.length / 9;
    for (const k of f) data.push(...mesh.v[k], 0, 0, 0, ...n.map((x) => x / l));
    for (let k = 2; k < f.length; k++) index.push(first, first + k - 1, first + k);
  }
  return { data, index };
}

const forms = new WeakMap();
/** The points of a mesh: {data: 9 floats a vertex (above), index, box: [low, high]}. */
export function geometryOf(mesh) {
  let form = forms.get(mesh);
  if (form) return form;
  // a mesh made elsewhere (exact3d.js): its vertices already in this layout
  const { data, index } = mesh.raw ? mesh : mesh.kind === 'box' ? boxGeometry() : mesh.kind === 'round' ? roundGeometry(mesh.sides) : ownGeometry(mesh);
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  for (let k = 0; k < data.length; k += 9) for (let c = 0; c < 3; c++) { if (data[k + c] < low[c]) low[c] = data[k + c]; if (data[k + c] > high[c]) high[c] = data[k + c]; }
  form = { data: data instanceof Float32Array ? data : new Float32Array(data), index: index instanceof Uint32Array ? index : new Uint32Array(index), box: [low, high] };
  forms.set(mesh, form);
  return form;
}
function geometry(mesh) {
  let g = meshes.get(mesh);
  if (g) return g;
  const { data, index } = geometryOf(mesh);
  g = { array: gl.createVertexArray(), count: index.length, buffers: [gl.createBuffer(), gl.createBuffer()] };
  gl.bindVertexArray(g.array);
  gl.bindBuffer(gl.ARRAY_BUFFER, g.buffers[0]); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
  for (let k = 0; k < 3; k++) { gl.enableVertexAttribArray(k); gl.vertexAttribPointer(k, 3, gl.FLOAT, false, 36, k * 12); }
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, g.buffers[1]); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, index, gl.STATIC_DRAW);
  for (let k = 0; k < 6; k++) { gl.enableVertexAttribArray(3 + k); gl.vertexAttribDivisor(3 + k, 1); }
  gl.bindVertexArray(null);
  meshes.set(mesh, g);
  return g;
}

/** A textured mesh (a board's face, exact3d.js): {data: 8 floats a vertex (point, picture's u v, normal), index}. */
function pictureGeometry(tri) {
  let g = meshes.get(tri);
  if (g) return g;
  g = { array: gl.createVertexArray(), count: tri.index.length, buffers: [gl.createBuffer(), gl.createBuffer()] };
  gl.bindVertexArray(g.array);
  gl.bindBuffer(gl.ARRAY_BUFFER, g.buffers[0]); gl.bufferData(gl.ARRAY_BUFFER, tri.data, gl.STATIC_DRAW);
  for (const [k, n, o] of [[0, 3, 0], [1, 2, 12], [2, 3, 20]]) { gl.enableVertexAttribArray(k); gl.vertexAttribPointer(k, n, gl.FLOAT, false, 32, o); }
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, g.buffers[1]); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, tri.index, gl.STATIC_DRAW);
  gl.bindVertexArray(null);
  meshes.set(tri, g);
  return g;
}

/** Is there a graphics processor to draw with? Without one soft3d.js does it: keep it simple for it. */
export const usable = () => start();

/** Free the buffers of a mesh made for one drawing (a wire that moved). */
export function forget(mesh) {
  const g = gl && meshes.get(mesh);
  if (!g) return;
  gl.deleteVertexArray(g.array); g.buffers.forEach((b) => gl.deleteBuffer(b)); meshes.delete(mesh);
}

// -- targets and textures ----------------------------------------------------------------------------------------------
function image(w, h, format, filter = gl.LINEAR) {
  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture); gl.texStorage2D(gl.TEXTURE_2D, 1, format, w, h);
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  return texture;
}
function surface(w, h, format, depth = null) {
  const buffer = gl.createFramebuffer(), texture = format ? image(w, h, format) : null;
  gl.bindFramebuffer(gl.FRAMEBUFFER, buffer);
  if (texture) gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
  if (depth) gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, depth, 0);
  return { buffer, texture, depth, w, h };
}

function targetFor(w, h) {
  const found = targets.find((t) => t.w === w && t.h === h);
  if (found) { found.used = frame; return found; }
  if (targets.length > 3) {                            // views of other sizes: the one unused for longest goes
    const old = targets.splice(targets.indexOf(targets.reduce((a, b) => (a.used < b.used ? a : b))), 1)[0];
    for (const s of old.surfaces) { gl.deleteFramebuffer(s.buffer); if (s.texture) gl.deleteTexture(s.texture); if (s.depth) gl.deleteTexture(s.depth); }
    old.render.forEach((r) => gl.deleteRenderbuffer(r)); gl.deleteFramebuffer(old.main);
  }
  const format = float16 ? gl.RGBA16F : gl.RGBA8, half = [Math.max(1, w >> 1), Math.max(1, h >> 1)], quarter = [Math.max(1, w >> 2), Math.max(1, h >> 2)], small = [Math.max(1, w >> 4), Math.max(1, h >> 4)];
  const main = gl.createFramebuffer(), colour = gl.createRenderbuffer(), depth = gl.createRenderbuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, main);
  for (const [buffer, kind, point] of [[colour, format, gl.COLOR_ATTACHMENT0], [depth, gl.DEPTH_COMPONENT24, gl.DEPTH_ATTACHMENT]]) {
    gl.bindRenderbuffer(gl.RENDERBUFFER, buffer); gl.renderbufferStorageMultisample(gl.RENDERBUFFER, samples, kind, w, h);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, point, gl.RENDERBUFFER, buffer);
  }
  const t = { w, h, used: frame, main, render: [colour, depth], result: surface(w, h, format) };
  if (!simple) {
    t.depth = surface(...half, null, image(...half, gl.DEPTH_COMPONENT24, gl.NEAREST));
    t.ao = surface(...half, gl.RGBA8); t.aoSoft = surface(...half, gl.RGBA8);
    t.near = [surface(...quarter, format), surface(...quarter, format)]; t.wide = [surface(...small, format), surface(...small, format)];
  }
  t.surfaces = [t.result, t.depth, t.ao, t.aoSoft, ...(t.near || []), ...(t.wide || [])].filter(Boolean);
  targets.push(t);
  return t;
}

function textureOf(source, fresh) {
  let t = textures.get(source);
  if (t && !fresh) { t.used = frame; return t.texture; }
  if (!t) { t = { texture: gl.createTexture() }; textures.set(source, t); }
  t.used = frame;
  gl.bindTexture(gl.TEXTURE_2D, t.texture);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
  gl.generateMipmap(gl.TEXTURE_2D);
  const anisotropic = gl.getExtension('EXT_texture_filter_anisotropic');
  if (anisotropic) gl.texParameterf(gl.TEXTURE_2D, anisotropic.TEXTURE_MAX_ANISOTROPY_EXT, 8);
  const dots = source.width < 2000 && !source.smooth;   // the dots of a display stay dots; a photo is smoothed
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR], [gl.TEXTURE_MAG_FILTER, dots && !fresh ? gl.LINEAR : gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  return t.texture;
}

// -- a frame -----------------------------------------------------------------------------------------------------------
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const viewMatrix = (right, up, fwd, e, sx, sy, zz, zw, perspective) => [
  sx * right[0], sy * up[0], zz * fwd[0], perspective ? fwd[0] : 0, sx * right[1], sy * up[1], zz * fwd[1], perspective ? fwd[1] : 0,
  sx * right[2], sy * up[2], zz * fwd[2], perspective ? fwd[2] : 0, -sx * dot(right, e), -sy * dot(up, e), zw - zz * dot(fwd, e), perspective ? -dot(fwd, e) : 1];

// silver, tin, gold and bare copper of the catalog shapes, which only carry a colour
const metalTone = new Map();
export function metalLook([r, g, b]) {
  const key = (r << 16) | (g << 8) | b;
  if (!metalTone.has(key)) {
    const high = Math.max(r, g, b), low = Math.min(r, g, b);
    metalTone.set(key, (high - low < 14 && low > 168 && high < 224) || (r > 180 && r < 225 && g > 140 && g < 185 && b < 100 && b > 40));
  }
  return metalTone.get(key);
}

function material(body) {
  if (body.mat) return MATERIALS[body.mat] || MATERIALS.plastic;
  return metalLook(body.color) ? MATERIALS.metal : MATERIALS.plastic;
}

/** Render bodies as paint() describes them. view: {eye, fwd, right, up, focal (pixels)}. Returns the canvas with the picture, or null. */
export function render(bodies, view, w, h, dpr, { sky, floor, room = 1 }) {
  if (!start()) return null;
  frame += 1;
  if (!simple && w * h * dpr * dpr < 9e5) dpr *= 2;       // four points to a pixel: thin edges and bright rims stay whole lines
  const W = Math.max(2, Math.round(w * dpr)), H = Math.max(2, Math.round(h * dpr));
  if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; }
  const t = targetFor(W, H), { eye, fwd, right, up } = view;

  // sort the bodies by mesh: solid ones, clear ones (far to near), pictures
  const groups = new Map(), clear = [], quads = [], lights = [], pictures = [];
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  let count = 0;
  for (const body of bodies) {
    if (body.tri) { pictures.push(body); continue; }
    if (body.quad) { quads.push(body); continue; }
    if (body.light > 0) lights.push(body);
    const m = body.m;
    const [a, b] = body.mesh.box || geometryOf(body.mesh).box;     // a mesh may be of its own size: the corners of its box
    for (let n = 0; n < 8; n++) {
      const x = n & 1 ? b[0] : a[0], y = n & 2 ? b[1] : a[1], z = n & 4 ? b[2] : a[2];
      for (let k = 0; k < 3; k++) { const p = m[k] * x + m[4 + k] * y + m[8 + k] * z + m[12 + k]; if (p < low[k]) low[k] = p; if (p > high[k]) high[k] = p; }
    }
    if (body.alpha !== undefined && body.alpha < 1) { clear.push(body); continue; }
    if (!groups.has(body.mesh)) groups.set(body.mesh, []);
    groups.get(body.mesh).push(body); count += 1;
  }
  if (!Number.isFinite(low[0])) { low.fill(-0.05); high.fill(0.05); }
  clear.sort((a, b) => dot([b.m[12] - a.m[12], b.m[13] - a.m[13], b.m[14] - a.m[14]], fwd));
  const total = count + clear.length + 1, data = new Float32Array(total * FLOATS), runs = [];
  let at = 0;
  const put = (body) => {
    const o = at * FLOATS, [rough, metal] = material(body);
    data.set(body.m, o);
    data[o + 16] = body.color[0] / 255; data[o + 17] = body.color[1] / 255; data[o + 18] = body.color[2] / 255; data[o + 19] = body.alpha ?? 1;
    data[o + 20] = rough; data[o + 21] = metal; data[o + 22] = body.emissive ? body.glow ?? 1 : 0; data[o + 23] = body.bevel ?? 0.00035;
    at += 1;
  };
  for (const [mesh, list] of groups) { runs.push({ mesh, from: at, count: list.length }); list.forEach(put); }
  const clearRuns = clear.map((body) => { put(body); return { mesh: body.mesh, from: at - 1, count: 1 }; });
  gl.bindBuffer(gl.ARRAY_BUFFER, instances);
  if (data.byteLength > instanceRoom) { instanceRoom = data.byteLength * 2; gl.bufferData(gl.ARRAY_BUFFER, instanceRoom, gl.DYNAMIC_DRAW); }
  gl.bufferSubData(gl.ARRAY_BUFFER, 0, data);
  const draw = (run) => {
    const g = geometry(run.mesh);
    gl.bindVertexArray(g.array); gl.bindBuffer(gl.ARRAY_BUFFER, instances);
    for (let k = 0; k < 6; k++) gl.vertexAttribPointer(3 + k, 4, gl.FLOAT, false, FLOATS * 4, run.from * FLOATS * 4 + k * 16);
    gl.drawElementsInstanced(gl.TRIANGLES, g.count, gl.UNSIGNED_INT, 0, run.count);
  };

  // the camera, and the sun's camera around what is drawn
  const centre = low.map((v, k) => (v + high[k]) / 2), radius = Math.max(0.005, Math.hypot(...low.map((v, k) => (high[k] - v) / 2)));
  const away = Math.hypot(...centre.map((v, k) => v - eye[k])), desk = floor ? floor.size * 0.9 : 0;
  const near = Math.max(1e-4, (away - radius) * 0.5, away * 0.01), far = away + Math.max(radius, desk) * 2 + 0.05;
  const lens = [near, far, (2 * view.focal) / w, (2 * view.focal) / h];
  const camera = viewMatrix(right, up, fwd, eye, lens[2], lens[3], (far + near) / (far - near), (-2 * far * near) / (far - near), true);
  const sun = [0.42, 0.86, 0.3].map((v) => v / Math.hypot(0.42, 0.86, 0.3)), sf = sun.map((v) => -v), sr = [sun[2], 0, -sun[0]].map((v) => v / Math.hypot(sun[2], sun[0]));
  const su = [sr[1] * sf[2] - sr[2] * sf[1], sr[2] * sf[0] - sr[0] * sf[2], sr[0] * sf[1] - sr[1] * sf[0]], span = radius * 1.02;
  const light = viewMatrix(sr, su, sf, centre, 1 / span, 1 / span, 1 / (span * 1.5), 0, false);

  gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.depthMask(true); gl.disable(gl.BLEND); gl.disable(gl.CULL_FACE);
  gl.useProgram(programs.depth.program);
  gl.bindFramebuffer(gl.FRAMEBUFFER, shadowMap.buffer); gl.viewport(0, 0, shadowMap.size, shadowMap.size); gl.clear(gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1.5, 2);
  gl.uniformMatrix4fv(programs.depth.at.uView, false, light); runs.forEach(draw);
  gl.disable(gl.POLYGON_OFFSET_FILL);
  const pass = (program, surfaceTo, set) => {          // a picture made from pictures
    gl.bindFramebuffer(gl.FRAMEBUFFER, surfaceTo ? surfaceTo.buffer : null); gl.viewport(0, 0, surfaceTo ? surfaceTo.w : W, surfaceTo ? surfaceTo.h : H);
    gl.useProgram(program.program); set(program.at); gl.bindVertexArray(emptyArray); gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  const bind = (unit, texture, where) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, texture); gl.uniform1i(where, unit); };
  if (!simple) {
    gl.bindFramebuffer(gl.FRAMEBUFFER, t.depth.buffer); gl.viewport(0, 0, t.depth.w, t.depth.h); gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix4fv(programs.depth.at.uView, false, camera); runs.forEach(draw);
    gl.disable(gl.DEPTH_TEST);
    pass(programs.ao, t.ao, (u) => { bind(0, t.depth.depth, u.uDepth); gl.uniform4f(u.uLens, ...lens); gl.uniform1f(u.uReach, Math.max(0.0025, Math.min(0.02, away * 0.02))); });
    pass(programs.blur, t.aoSoft, (u) => { bind(0, t.ao.texture, u.uImage); gl.uniform2f(u.uStep, 1 / t.ao.w, 1 / t.ao.h); gl.uniform1i(u.uKind, 0); });
  }

  // the picture itself
  gl.bindFramebuffer(gl.FRAMEBUFFER, t.main); gl.viewport(0, 0, W, H); gl.disable(gl.DEPTH_TEST);
  gl.clear(gl.DEPTH_BUFFER_BIT);
  gl.useProgram(programs.sky.program); gl.uniform3f(programs.sky.at.uTop, ...sky[0]); gl.uniform3f(programs.sky.at.uBottom, ...sky[1]);
  gl.bindVertexArray(emptyArray); gl.drawArrays(gl.TRIANGLES, 0, 3);
  gl.enable(gl.DEPTH_TEST);
  const bright = lights.sort((a, b) => b.light - a.light).slice(0, MAX_LIGHTS);
  const setup = (program) => {
    const u = program.at;
    gl.useProgram(program.program);
    gl.uniformMatrix4fv(u.uView, false, camera); gl.uniform3f(u.uEye, ...eye); gl.uniform3f(u.uSun, ...sun); gl.uniformMatrix4fv(u.uSunView, false, light);
    bind(1, shadowMap.texture, u.uShadow); gl.uniform1f(u.uTexel, (2 * span) / shadowMap.size); gl.uniform2f(u.uSize, W, H);
    gl.uniform1i(u.uHasAo, simple ? 0 : 1); bind(2, simple ? null : t.aoSoft.texture, u.uAo); gl.uniform1i(u.uTex, 3);
    gl.uniform4f(u.uFloor, 0, 0, 0, 0); gl.uniform1i(u.uMode, 0); gl.uniform1i(u.uLights, bright.length); gl.uniform1f(u.uRoom, room);
    if (bright.length) {
      gl.uniform4fv(u.uLightPos, bright.flatMap((b) => [b.m[12], b.m[13], b.m[14], b.reach ?? 0.02]));
      gl.uniform3fv(u.uLightColor, bright.flatMap((b) => b.color.map((c) => (c / 255) ** 2.2 * b.light * 5)));
    }
    return u;
  };
  const quadData = [], addQuad = (corners, n) => corners.forEach((p, k) => quadData.push(...p, k === 1 || k === 2 ? 1 : 0, k > 1 ? 1 : 0, ...n));
  if (floor) {
    const s = floor.size * 0.9, y = floor.y || 0, [cx, , cz] = centre;
    addQuad([[cx - s, y, cz - s], [cx + s, y, cz - s], [cx + s, y, cz + s], [cx - s, y, cz + s]], [0, 1, 0]);
  }
  for (const q of quads) {
    const [a, b, , d] = q.quad, u = b.map((x, k) => x - a[k]), v = d.map((x, k) => x - a[k]), n = [v[1] * u[2] - v[2] * u[1], v[2] * u[0] - v[0] * u[2], v[0] * u[1] - v[1] * u[0]], l = Math.hypot(...n) || 1;
    addQuad(q.quad, n.map((x) => x / l));
  }
  gl.bindBuffer(gl.ARRAY_BUFFER, quadBuffer); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(quadData), gl.DYNAMIC_DRAW);
  let u = setup(programs.quad);
  gl.enable(gl.BLEND); gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE);
  gl.bindVertexArray(quadArray);
  if (floor) {                                         // before the rest: what is transparent at its rim shows the sky
    gl.uniform4f(u.uFloor, centre[0], centre[2], floor.size * 0.9, floor.tile); gl.uniform1i(u.uMode, 1);
    gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, textureOf(deskTexture(floor.color || '#4a5058')));
    gl.drawArrays(gl.TRIANGLE_FAN, 0, 4);
  }
  gl.disable(gl.BLEND);
  setup(programs.body); runs.forEach(draw);
  u = setup(programs.quad);
  gl.enable(gl.BLEND); gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-1, -2);
  gl.bindVertexArray(quadArray); gl.activeTexture(gl.TEXTURE3);
  quads.forEach((q, k) => {
    const source = textureOf(q.texture, q.fresh);
    gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, source);
    gl.uniform1i(u.uMode, q.lit ? 1 : 2); gl.depthMask(!!q.lit);
    const [a, b, , d] = q.quad, uu = b.map((x, i) => x - a[i]), vv = d.map((x, i) => x - a[i]);
    const n = [vv[1] * uu[2] - vv[2] * uu[1], vv[2] * uu[0] - vv[0] * uu[2], vv[0] * uu[1] - vv[1] * uu[0]];
    if (dot(n, a.map((x, i) => eye[i] - x)) > 0) gl.drawArrays(gl.TRIANGLE_FAN, (k + (floor ? 1 : 0)) * 4, 4);       // seen from its front only
  });
  if (pictures.length) {                              // textured meshes: lit like a body, over their plain stand-in
    gl.depthMask(true); gl.uniform1i(u.uMode, 1);
    for (const p of pictures) {
      const g = pictureGeometry(p.tri);
      gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, textureOf(p.texture, p.fresh));
      gl.bindVertexArray(g.array); gl.drawElements(gl.TRIANGLES, g.count, gl.UNSIGNED_INT, 0);
    }
  }
  gl.depthMask(true); gl.disable(gl.POLYGON_OFFSET_FILL);
  if (clearRuns.length) { setup(programs.body); gl.depthMask(false); gl.enable(gl.CULL_FACE); for (const run of clearRuns) for (const side of [gl.FRONT, gl.BACK]) { gl.cullFace(side); draw(run); } gl.disable(gl.CULL_FACE); gl.depthMask(true); }      // its far side, then its near one
  gl.disable(gl.BLEND); gl.disable(gl.DEPTH_TEST);

  gl.bindFramebuffer(gl.READ_FRAMEBUFFER, t.main); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, t.result.buffer);
  gl.blitFramebuffer(0, 0, W, H, 0, 0, W, H, gl.COLOR_BUFFER_BIT, gl.NEAREST);
  if (!simple) {
    let from = t.result;
    for (const [pair, kind] of [[t.near, 2], [t.wide, 1]]) {
      pass(programs.blur, pair[0], (p) => { bind(0, from.texture, p.uImage); gl.uniform2f(p.uStep, 1 / pair[0].w, 0); gl.uniform1i(p.uKind, kind); });
      pass(programs.blur, pair[1], (p) => { bind(0, pair[0].texture, p.uImage); gl.uniform2f(p.uStep, 0, 1 / pair[0].h); gl.uniform1i(p.uKind, 1); });
      from = pair[1];
    }
  }
  pass(programs.final, null, (p) => {
    bind(0, t.result.texture, p.uImage); gl.uniform1i(p.uBloom, simple ? 0 : 1);
    bind(1, simple ? t.result.texture : t.near[1].texture, p.uNear); bind(2, simple ? t.result.texture : t.wide[1].texture, p.uWide);
  });
  gl.bindVertexArray(null); gl.activeTexture(gl.TEXTURE0);
  if (frame % 64 === 0) for (const [source, held] of textures) if (held.used < frame - 64) { gl.deleteTexture(held.texture); textures.delete(source); }
  return canvas;
}

const desks = new Map();
function deskTexture(color) {
  if (!desks.has(color)) { const c = document.createElement('canvas'); c.width = c.height = 4; const ctx = c.getContext('2d'); ctx.fillStyle = color; ctx.fillRect(0, 0, 4, 4); desks.set(color, c); }
  return desks.get(color);
}

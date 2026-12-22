// Standard symbols of circuit parts. A symbol is drawn round (0, 0) on a grid of 10: {pins: [{x, y, d}], paths, solid,
// texts, box}; d is the way a wire leaves the pin. Resistors come as a box (IEC) or a zigzag (ANSI).

const LEFT = [-1, 0], RIGHT = [1, 0], UP = [0, -1], DOWN = [0, 1];
const across = [{ x: -30, y: 0, d: LEFT }, { x: 30, y: 0, d: RIGHT }], upright = [{ x: 0, y: -30, d: UP }, { x: 0, y: 30, d: DOWN }];
const circle = (r, x = 0, y = 0) => `M${x - r},${y}a${r},${r} 0 1,0 ${2 * r},0a${r},${r} 0 1,0 ${-2 * r},0`;
const LIGHT_OUT = 'M2,-12l7,-8m-4,1l4,-1l0,4M9,-10l7,-8m-4,1l4,-1l0,4', LIGHT_IN = 'M-14,-22l7,8m-4,-1l4,1l0,-4M-7,-24l7,8m-4,-1l4,1l0,-4';
const three = (extra) => [{ x: 10, y: -30, d: UP }, { x: -30, y: 0, d: LEFT }, { x: 10, y: 30, d: DOWN }, ...(extra ? [{ x: 30, y: 0, d: RIGHT }] : [])];

const two = {
  resistor: (part, style) => ({ paths: [style === 'ansi' ? 'M-30,0H-18l3,-7l6,14l6,-14l6,14l6,-14l6,14l3,-7H30' : 'M-30,0H-16M16,0H30M-16,-6H16V6H-16Z'] }),
  capacitor: () => ({ paths: ['M-30,0H-4M4,0H30M-4,-11V11M4,-11V11'] }),
  electrolytic: () => ({ paths: ['M-30,0H-6M5,0H30M-6,-11H-2V11H-6Z', 'M-16,-9h6m-3,-3v6'], solid: ['M2,-11H6V11H2Z'] }),
  inductor: () => ({ paths: ['M-30,0H-20a5,5 0 0,1 10,0a5,5 0 0,1 10,0a5,5 0 0,1 10,0a5,5 0 0,1 10,0H30'] }),
  diode: () => ({ paths: ['M-30,0H-8M8,0H30M8,-8V8'], solid: ['M-8,-8L8,0L-8,8Z'] }),
  led: () => ({ paths: ['M-30,0H-8M8,0H30M8,-8V8', LIGHT_OUT], lamp: 'M-8,-8L8,0L-8,8Z' }),
  photodiode: () => ({ paths: ['M-30,0H-8M8,0H30M8,-8V8', LIGHT_IN], solid: ['M-8,-8L8,0L-8,8Z'] }),
  ammeter: () => ({ paths: ['M-30,0H-13M13,0H30', circle(13)], texts: [[0, 4, 'A']] }),
  ldr: (part, style) => ({ paths: [circle(20), LIGHT_IN, ...two.resistor(part, style).paths] }),
  buzzer: () => ({ paths: ['M-30,0H-12M12,0H30M-12,8V-4a12,12 0 0,1 24,0V8Z'] }),
  motor: () => ({ paths: ['M-30,0H-14M14,0H30', circle(14)], texts: [[0, 4, 'M']] }),
};
const source = {
  supply: () => ({ paths: ['M0,-30V-14M0,14V30', circle(14), 'M-3,-7h6m-3,-3v6M-3,7h6'] }),
  battery: () => ({ paths: ['M0,-30V-8M0,8V30M-12,-8H12M-6,-3H6M-12,3H12M-6,8H6', 'M8,-16h6m-3,-3v6'] }),
  generator: () => ({ paths: ['M0,-30V-14M0,14V30', circle(14), 'M-8,4h4v-8h6v8h6', 'M8,-20h6m-3,-3v6'] }),
  signal: () => ({ paths: ['M0,-30V-14M0,14V30', circle(14), 'M-8,0h13m-4,-4l4,4l-4,4', 'M8,-20h6m-3,-3v6'] }),
  current_source: () => ({ paths: ['M0,-30V-14M0,14V30', circle(14), 'M0,-8V8m-4,-5l4,5l4,-5'] }),
  behavioral: () => ({ paths: ['M0,-30V-16M0,16V30M0,-16L16,0L0,16L-16,0Z', 'M-3,-6h6m-3,-3v6M-3,6h6'] }),
};
source.current_signal = source.current_source;

const bipolar = (inward, light) => (part) => ({ pins: three(part.pins.length > 3), paths: ['M-30,0H-6M-6,-10V10M-6,-4L10,-14V-30M-6,4L10,14V30', circle(18, 1), ...(light ? ['M-26,-24l8,8m-4,-1l4,1l0,-4M-18,-27l8,8m-4,-1l4,1l0,-4'] : []), ...(part.pins.length > 3 ? ['M19,0H30'] : [])],
  solid: [inward ? 'M-4,5l7,1l-4,6Z' : 'M9,13.5l-7,-1l4,-6Z'] });
const mosfet = (p) => (part) => ({ pins: three(part.pins.length > 3), paths: [`M-30,0H-9M-9,-10V10M-4,-12V-5M-4,-3V3M-4,5V12M-4,-8.5H10V-30M-4,8.5H10V30${part.pins.length > 3 ? 'M-4,0H30' : 'M-4,0H10V8.5'}`, circle(18, 1)],
  solid: [p ? 'M6,0l-6,-3.5v7Z' : 'M-3,0l6,-3.5v7Z'] });
const jfet = (part) => ({ pins: [{ x: 10, y: -30, d: UP }, { x: -30, y: 0, d: LEFT }, { x: 10, y: 30, d: DOWN }].slice(0, part.pins.length), paths: ['M-30,0H-4M-4,-11V11M-4,-7H10V-30M-4,7H10V30', circle(18, 1)], solid: ['M-5,0l-7,-3.5v7Z'] });

const by = (part, places) => part.pins.map((pin) => places[pin.name] || { x: 0, y: 0, d: RIGHT });
const units = {
  opamp: (part) => ({
    pins: by(part, { 'IN1-': { x: -30, y: -40, d: LEFT }, 'IN1+': { x: -30, y: -20, d: LEFT }, OUT1: { x: 40, y: -30, d: RIGHT }, 'IN2-': { x: -30, y: 20, d: LEFT }, 'IN2+': { x: -30, y: 40, d: LEFT }, OUT2: { x: 40, y: 30, d: RIGHT },
      VCC: { x: 0, y: -70, d: UP }, GND: { x: 0, y: 70, d: DOWN } }),
    paths: [-30, 30].flatMap((y) => [`M-20,${y - 22}L26,${y}L-20,${y + 22}ZM-30,${y - 10}H-20M-30,${y + 10}H-20M26,${y}H40`, `M-16,${y - 10}h6M-16,${y + 10}h6m-3,-3v6`]).concat('M0,-70V-42M0,70V42') }),
  gate: (part) => {
    const places = { VCC: { x: 0, y: -130, d: UP }, GND: { x: 0, y: 130, d: DOWN } }, paths = ['M0,-130V-105M0,130V105'];
    [-90, -30, 30, 90].forEach((y, k) => {
      Object.assign(places, { [`${k + 1}A`]: { x: -30, y: y - 10, d: LEFT }, [`${k + 1}B`]: { x: -30, y: y + 10, d: LEFT }, [`${k + 1}Y`]: { x: 40, y, d: RIGHT } });
      paths.push(`M-18,${y - 16}H4a16,16 0 0,1 0,32H-18ZM-30,${y - 10}H-18M-30,${y + 10}H-18M26,${y}H40`, circle(3, 23, y));
    });
    return { pins: by(part, places), paths };
  },
  switch: (part) => ({ pins: by(part, { 1: { x: -30, y: 0, d: LEFT }, 2: { x: 30, y: 0, d: RIGHT }, 'C+': { x: -10, y: 30, d: DOWN }, 'C-': { x: 10, y: 30, d: DOWN } }), paths: ['M-30,0H-12M12,0H30M-12,0L9,-10M-16,10H16V20H-16ZM-10,20V30M10,20V30M0,10V-4', circle(1.6, -12), circle(1.6, 12)] }),
  dependent: (part) => ({ pins: by(part, { 'C+': { x: -30, y: -10, d: LEFT }, 'C-': { x: -30, y: 10, d: LEFT }, '+': { x: 30, y: -20, d: RIGHT }, '-': { x: 30, y: 20, d: RIGHT } }), paths: ['M-30,-10H-20M-30,10H-20M10,-14V-20H30M10,14V20H30M10,-14L24,0L10,14L-4,0Z', 'M7,-6h6m-3,-3v6M7,6h6M-18,-10h5m-2.5,-2.5v5M-18,10h5'] }),
  button: (part, style, at) => ({ pins: by(part, { '1a': { x: -30, y: -10, d: LEFT }, '1b': { x: -30, y: 10, d: LEFT }, '2a': { x: 30, y: -10, d: RIGHT }, '2b': { x: 30, y: 10, d: RIGHT } }),
    paths: ['M-30,-10H-20V10H-30M30,-10H20V10H30M-20,0H-9M20,0H9', circle(1.6, -9), circle(1.6, 9), at > 0.5 ? 'M-11,-2H11M0,-2V-12M-5,-12H5' : 'M-11,-8H11M0,-8V-18M-5,-18H5'] }),
  slide_switch: (part, style, at) => ({ pins: by(part, { C: { x: -30, y: 0, d: LEFT }, A: { x: 30, y: -10, d: RIGHT }, B: { x: 30, y: 10, d: RIGHT } }), paths: [`M-30,0H-12M30,-10H12M30,10H12M-12,0L11,${at > 0.5 ? 9 : -9}`, circle(1.6, -12), circle(1.6, 12, -10), circle(1.6, 12, 10)], texts: [[20, -13, 'A'], [20, 20, 'B']] }),
  potentiometer: (part, style, at) => ({ pins: by(part, { 1: { x: -30, y: 0, d: LEFT }, 3: { x: 30, y: 0, d: RIGHT }, W: { x: 0, y: 30, d: DOWN } }), paths: [...two.resistor(part, style).paths, `M0,30V18H${(at - 0.5) * 26}V9`], solid: [`M${(at - 0.5) * 26},7l-3.5,6h7Z`] }),
  npn: bipolar(false), pnp: bipolar(true), phototransistor: bipolar(false, true), nmos: mosfet(false), pmos: mosfet(true), nmos_power: mosfet(false), pmos_power: mosfet(true), jfet,
};

// a box with named pins: supply on top, ground below, the rest left and right
const SIDES = { timer555: { left: ['RESET', 'TRIG', 'THRES', 'CTRL'], right: ['OUT', 'DISCH'] } };
function box(part) {
  const up = /^(v\+|vcc\d*|vdd\w*|vin|3v3|5v|vbat)$/i, down = /^(v-|a?d?gnd\d*|vss\w*|vee|k\d)$/i, pins = part.pins.map((p) => p.name), side = SIDES[part.type];
  const top = pins.filter((n) => up.test(n)), bottom = pins.filter((n) => down.test(n)), rest = pins.filter((n) => !up.test(n) && !down.test(n));
  const left = side ? side.left.filter((n) => rest.includes(n)) : rest.slice(0, Math.ceil(rest.length / 2)), right = side ? rest.filter((n) => !left.includes(n)) : rest.slice(left.length);
  const longest = Math.max(4, ...rest.map((n) => n.length)), half = Math.max(40, Math.ceil((longest * 12 + 24) / 20) * 10, Math.max(top.length, bottom.length) * 10), tall = Math.max(left.length, right.length, 2) * 10 + 10;
  const places = {}, texts = [], paths = [`M${-half},${-tall}H${half}V${tall}H${-half}Z`];
  const column = (names, x, d) => names.forEach((n, k) => { const y = Math.round((k * 20 - (names.length - 1) * 10) / 10) * 10; places[n] = { x: x + d[0] * 10, y, d }; paths.push(`M${x},${y}h${d[0] * 10}`); texts.push([x - d[0] * 4, y + 3, n, d[0] < 0 ? 'start' : 'end']); });
  column(left, -half, LEFT); column(right, half, RIGHT);
  const row = (names, y, d) => names.forEach((n, k) => { const x = Math.round((k * 20 - (names.length - 1) * 10) / 10) * 10; places[n] = { x, y: y + d[1] * 10, d }; paths.push(`M${x},${y}v${d[1] * 10}`); texts.push([x, y - d[1] * 5 + (d[1] < 0 ? 5 : 0), n, 'middle']); });
  row(top, -tall, UP); row(bottom, tall, DOWN);
  return { pins: by(part, places), paths, texts };
}

const turnPoint = ([x, y], turn, flip) => { if (flip) x = -x; for (let k = 0; k < turn; k++) [x, y] = [-y, x]; return [x + 0, y + 0]; };

/** The symbol of a part turned as it stands: {pins: [{name, x, y, d}], x0, y0, x1, y1, paths, solid, lamp, texts, transform}. */
export function symbol(part, { turn = 0, flip = false } = {}, style = 'iec', at = 0) {
  const pair = part.pins.length === 2;
  const made = units[part.type] ? units[part.type](part, style, at) : pair && source[part.type] ? { pins: upright, ...source[part.type](part) } : pair && two[part.type] ? { pins: across, ...two[part.type](part, style) } : box(part);
  const pins = part.pins.map((pin, k) => { const p = made.pins[k], [x, y] = turnPoint([p.x, p.y], turn, flip), d = turnPoint(p.d, turn, flip); return { name: pin.name, x, y, d }; });
  // what wires go round: the body with its leads, up to just before the pins' ends
  const xs = [], ys = [];
  const body = made.pins.map((p) => [p.x - p.d[0] * 2, p.y - p.d[1] * 2]).concat(pair ? (source[part.type] ? [[-14, 0], [14, 0]] : [[0, -9], [0, 9]]) : units[part.type] ? [[-18, 0], [18, 0], [0, -12], [0, 12]] : []);
  for (const point of body) { const [x, y] = turnPoint(point, turn, flip); xs.push(x); ys.push(y); }
  return { pins, x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys), paths: made.paths, solid: made.solid || [], lamp: made.lamp, texts: (made.texts || []).map(([x, y, t, anchor]) => ({ at: [x, y], text: t, anchor: anchor || 'middle' })),
    transform: `rotate(${turn * 90})${flip ? ' scale(-1,1)' : ''}`, turnPoint: (p) => turnPoint(p, turn, flip), flip, turn };
}

// Is this photo good enough to read a board from? Size, focus and glare, before a scan of several minutes.

const SMALL = 2000;                                        // pixels of the long side under which chip markings are lost

/** Halves a grey picture, averaging four pixels. */
function half({ width, height, data }) {
  const w = width >> 1, h = height >> 1, out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = 2 * y * width + 2 * x;
    out[y * w + x] = (data[i] + data[i + 1] + data[i + width] + data[i + width + 1]) / 4;
  }
  return { width: w, height: h, data: out };
}

/** Gradient energy of each tile: many small steps have less of it than one large step of the same height. */
function energy({ width, height, data }, tile, columns, rows) {
  const out = new Float32Array(columns * rows);
  for (let ty = 0; ty < rows; ty++) for (let tx = 0; tx < columns; tx++) {
    let sum = 0;
    for (let y = ty * tile; y < (ty + 1) * tile; y++) for (let x = tx * tile; x < (tx + 1) * tile; x++) {
      const i = y * width + x, across = data[i] - data[i + 1], down = data[i] - data[i + width];
      sum += across * across + down * down;
    }
    out[ty * columns + tx] = sum / (tile * tile);
  }
  return out;
}

/** Energy at full size against that at a quarter of it, where most happens: 1/16 for a blur, 0.3 for hard edges. */
function sharpnessOf(grey) {
  const tile = 32, columns = Math.floor((grey.width - 4) / tile), rows = Math.floor((grey.height - 4) / tile);
  if (columns < 1 || rows < 1) return null;
  const fine = energy(grey, tile, columns, rows), coarse = energy(half(half(grey)), tile / 4, columns, rows);
  const pairs = [...fine].map((value, i) => [coarse[i], value / coarse[i]]).filter((pair) => pair[0] > 40).sort((a, b) => b[0] - a[0]);
  if (!pairs.length) return null;
  const best = pairs.slice(0, Math.ceil(pairs.length / 5)).map((pair) => pair[1]).sort((a, b) => a - b);
  return best[best.length >> 1];
}

/** {sharpness, detail, glare, problems}; ``detail`` is the long side of the smallest picture that would show as much. */
export function judge(grey) {
  const problems = [], long = Math.max(grey.width, grey.height), sharpness = sharpnessOf(grey);
  let detail = long;
  for (let picture = grey, now = sharpness; now !== null && now < 0.1 && detail > 250; now = sharpnessOf(picture)) { picture = half(picture); detail /= 2; }
  if (sharpness === null) problems.push('no structure found: is the board in the picture?');
  else if (long < SMALL) problems.push(`only ${grey.width} × ${grey.height} pixels: chip markings need about ${SMALL} on the long side`);
  else if (detail < SMALL) problems.push(`out of focus or shaken: it shows no more than a picture of ${Math.round(detail)} pixels, and small print needs about ${SMALL}`);
  // glare: fully white blocks inside the middle of the picture, where the board is
  let white = 0, blocks = 0;
  for (let y = grey.height >> 3; y + 8 < grey.height * 7 / 8; y += 8) for (let x = grey.width >> 3; x + 8 < grey.width * 7 / 8; x += 8) {
    let low = 255;
    for (let k = 0; k < 64; k += 9) low = Math.min(low, grey.data[(y + (k >> 3)) * grey.width + x + (k & 7)]);
    blocks++;
    if (low >= 252) white++;
  }
  const glare = blocks ? white / blocks : 0;
  if (glare > 0.02) problems.push(`${Math.round(glare * 100)} % of the middle is burnt to white: glare hides what lies under it`);
  return { sharpness, detail, glare, problems };
}

/** The picture of a file as grey values; null when the browser cannot show the format (HEIC, TIFF). */
export async function check(blob) {
  let bitmap;
  try { bitmap = await createImageBitmap(blob); } catch (_) { return null; }
  const { width, height } = bitmap;
  const canvas = new OffscreenCanvas(width, height), context = canvas.getContext('2d', { willReadFrequently: true });
  context.drawImage(bitmap, 0, 0);
  bitmap.close();
  const rgba = context.getImageData(0, 0, width, height).data, data = new Float32Array(width * height);
  for (let i = 0; i < data.length; i++) data[i] = 0.299 * rgba[4 * i] + 0.587 * rgba[4 * i + 1] + 0.114 * rgba[4 * i + 2];
  return { width, height, ...judge({ width, height, data }) };
}

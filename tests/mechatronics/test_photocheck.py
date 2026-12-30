"""The photo check of the Scan workspace: focus, glare and size, judged on pictures drawn here."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[2] / "embeddyn" / "mechatronics" / "gui" / "static" / "photocheck.js"
SCRIPT = """
import { readFileSync } from 'node:fs';
const source = readFileSync(process.argv[1], 'utf8');
const { judge } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
let seed = 7;
const random = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
function board(width, height) {
  const data = new Float32Array(width * height).fill(60);
  for (let k = 0; k < width * height / 250; k++) {
    const x = Math.floor(random() * (width - 20)), y = Math.floor(random() * (height - 20)), w = 2 + Math.floor(random() * 14), h = 2 + Math.floor(random() * 14), v = 20 + 200 * random();
    for (let j = y; j < y + h; j++) data.fill(v, j * width + x, j * width + x + w);
  }
  return { width, height, data };
}
function blur(p, times) {
  let { width, height, data } = p;
  for (let k = 0; k < times; k++) for (const step of [1, width]) {
    const out = new Float32Array(data);
    for (let i = step; i < data.length - step; i++) out[i] = (data[i - step] + 2 * data[i] + data[i + step]) / 4;
    data = out;
  }
  return { width, height, data };
}
const sharp = board(2400, 600), lens = blur(sharp, 1), soft = blur(sharp, 12), glare = board(2400, 600);
for (let y = 200; y < 400; y++) glare.data.fill(255, y * 2400 + 900, y * 2400 + 1500);
console.log(JSON.stringify({ sharp: judge(sharp), lens: judge(lens), soft: judge(soft), glare: judge(glare), small: judge(board(800, 600)),
  empty: judge({ width: 2400, height: 600, data: new Float32Array(2400 * 600).fill(90) }) }));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_blur_glare_size_and_an_empty_picture():
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT, str(MODULE)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout)
    assert seen["sharp"]["problems"] == [] and seen["lens"]["problems"] == [], seen
    assert "out of focus" in seen["soft"]["problems"][0] and seen["soft"]["sharpness"] < seen["lens"]["sharpness"] - 0.05, seen
    assert ["burnt to white" in p for p in seen["glare"]["problems"]] == [True], seen
    assert "800 × 600" in seen["small"]["problems"][0] and "no structure" in seen["empty"]["problems"][0]

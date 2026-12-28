// The "FPGA beside an MCU on SPI" tutorial: screenshots for docs/guides/fpga-mcu-spi.md and its video.
//
//   node tools/docs/fpga_spi_tutorial.mjs http://127.0.0.1:8700/ [--out docs] [--no-video]
//
// The Lab must be running with the HDL designer, Renode, the C2000 platform, Verilator and Yosys set up, and the
// designer's data folder must hold the project examples/spartan6-spi-bridge (copied there as
// spartan6-spi-bridge/project.ohdl.json). See docs/guides/docs.md.
import path from 'node:path';
import { launch, sleep } from './capture.mjs';

const args = process.argv.slice(2);
const LAB = args.find((a) => a.startsWith('http')) ?? 'http://127.0.0.1:8700/';
const OUT = path.resolve(args.includes('--out') ? args[args.indexOf('--out') + 1] : 'docs');
const VIDEO = !args.includes('--no-video');
const PROJECT = 'spartan6-spi-bridge/project.ohdl.json';
// CAPTURE_HIDE="/home/me/work=~/work,/tmp/x=..." rewrites folders of this computer where the page shows them
const HIDE = (process.env.CAPTURE_HIDE ?? '').split(',').filter((p) => p.includes('=')).map((p) => p.split('='));
const image = (name) => path.join(OUT, 'images', `fpga-spi-${name}.png`);

const { page, close } = await launch({ width: 1600, height: 900 });
const say = (text, detail = '', hold = 2600) => page.caption(text, detail, hold);
try {
  await page.goto(LAB, 2500);
  await page.scrub(HIDE);
  if (VIDEO) await page.startVideo(path.join(process.env.TMPDIR || '/tmp', 'fpga-spi-frames'));
  await page.card('An FPGA beside an MCU, on SPI', 'A Spartan-6 design and TMS320F28069 firmware, emulated together in the embeddyn Lab', 4200);
  await page.card('');

  // 1 the designer
  await say('The HDL workspace holds the FPGA designer', 'Start runs it as a child process of the Lab');
  await page.click('button[data-ws="hdl"]');
  await sleep(700);
  if (await page.eval(`document.getElementById('hdl-state').textContent`) !== 'running') {
    await page.click('#hdl-start');
    await page.lapse(4, () => page.waitUntil(`document.getElementById('hdl-state').textContent === 'running'`, { timeout: 90000 }));
  }
  await sleep(2500);
  await say('Open the project', 'spartan6-spi-bridge: an SPI register bank for an XC6SLX9', 1500);
  const select = await page.locate('#hdl-project');
  await page.pointer(select.cx, select.cy);
  await page.eval(`(() => { const s = document.getElementById('hdl-project'); s.value = ${JSON.stringify(PROJECT)}; s.dispatchEvent(new Event('change')); })()`);
  await sleep(3200);
  const D = new URL(await page.eval(`document.getElementById('hdl-frame').src`)).origin;
  const F = { frame: D, frameElement: '#hdl-frame' };
  await page.waitFor('button[title="Ports, bus interfaces, memory maps"]', F);

  await page.click('button[title="Ports, bus interfaces, memory maps"]', F);
  await say('The top unit and its ports', 'clock, reset, four SPI pins, four buttons, eight LEDs and an interrupt line');
  await page.shot(image('component'));
  await page.click('button[title="Generated files"]', F);
  await say('The Verilog', 'frame {write, address[6:0], data[7:0]}, answer {0xA6, register}');
  await page.shot(image('hdl'));
  await page.click('button[title="Device, pins and clocks"]', F);
  // the page of pin_configurator, in a frame of the designer
  await page.waitUntil(`[...document.querySelectorAll('iframe')].some((f) => f.offsetParent)`, { frame: D, timeout: 20000 });
  await sleep(4000);
  await say('Device and pins', 'Spartan-6 XC6SLX9 in TQG144, a 12 MHz clock; the pin table exports as UCF');
  await page.shot(image('pins'));

  // 2 build
  await page.click('button[title="Compile"]', F);
  await say('Compile: Yosys synthesises to Spartan-6 cells', 'place and route needs the vendor tool, so the flow stops after synthesis', 1800);
  await page.click('button', { ...F, text: 'Start compilation' });
  await page.lapse(3, () => page.waitUntil(`document.body.innerText.includes('Successful')`, { frame: D, timeout: 180000 }));
  await page.click('button', { ...F, text: 'Resource usage' });
  await say('The design as device cells', 'flip-flops, LUTs, carry chains and I/O buffers');
  await page.shot(image('build'));

  // 3 debug on the emulator
  await page.click('button[title="Run on the emulator or on the device"]', F);
  await say('Debug: run the synthesised netlist', 'the emulator simulates the device cells that Yosys produced', 1800);
  await page.click('button[title="Launch"]', F);
  await page.lapse(3, () => page.waitUntil(`!!document.querySelector('.pin-lamp')`, { frame: D, timeout: 180000 }));
  await sleep(900);
  await page.shot(image('debug-pins'));
  await page.click('.tabs button', { ...F, text: 'SPI' });
  await say('An SPI master plays the microcontroller', 'frame 0x0000 reads the ID register', 1500);
  const frames = [['0000', 'Answer 0xA6A6: the ID', ''], ['8255', 'Frame 0x8255 writes 0x55 to the LED register', ''], ['0200', 'Reading it back gives 0xA655', '']];
  for (const [i, [word, text, detail]] of frames.entries()) {
    await page.click('.debug-spi-send input', F);
    await page.type(word);
    await page.click('button[title="Send"]', F);
    await page.lapse(2, () => page.waitUntil(`document.querySelectorAll('.debug-spi-log tbody tr').length >= ${i + 1}`, { frame: D, timeout: 60000 }));
    await say(text, detail, 2000);
  }
  await page.shot(image('debug-spi'));
  await page.click('.tabs button', { ...F, text: 'Pins' });
  await say('The LED pins show 0x55', 'inputs can be driven from here: press btn[0]', 2000);
  await page.click('button.pin-switch[title^="btn[0]"]', F);
  await sleep(1500);
  await say('The irq output went high', 'the design reports a changed button until the MCU reads the register');
  await page.shot(image('debug-irq'));
  await page.click('.tabs button', { ...F, text: 'Waves' });
  await page.click('button[title="Read waves"]', F);
  await sleep(2200);
  await say('Every pin is recorded as a waveform');
  await page.shot(image('debug-waves'));
  await page.click('button[title="Stop"]', F).catch(() => undefined);

  // 4 the Lab
  await say('Now the microcontroller', 'Use in the Lab makes this project the FPGA of the F28069M + Spartan-6 board', 2200);
  await page.click('#hdl-emulate');
  await sleep(1800);
  await page.shot(image('use-in-lab'), { overlays: false });
  await page.click('button[data-ws="design"]');
  await sleep(500);
  await page.click('input[type=search]');
  await page.type('Spartan');
  await sleep(700);
  await say('Drop the board from Dev boards', 'a LAUNCHXL-F28069M with the FPGA on SPI-A (GPIO16-19), irq on GPIO25', 1500);
  const item = await page.locate('[draggable=true]');
  const box = await page.eval(`(() => { const r = document.getElementById('schematic').getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; })()`);
  const tx = box.x + box.w * 0.4, ty = box.y + box.h * 0.2;
  await page.pointer(item.cx, item.cy);
  await page.pointer(tx, ty, 800);
  await page.eval(`(() => { const from = document.querySelector('[draggable=true]'); const to = document.getElementById('schematic'); const dt = new DataTransfer();
    from.dispatchEvent(new DragEvent('dragstart', { dataTransfer: dt, bubbles: true }));
    to.dispatchEvent(new DragEvent('dragover', { dataTransfer: dt, bubbles: true, cancelable: true, clientX: ${tx}, clientY: ${ty} }));
    to.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true, clientX: ${tx}, clientY: ${ty} })); })()`);
  await sleep(2500);
  await page.click('button', { text: 'Fit' });
  await page.clickAt(box.x + 14, box.y + box.h - 14);      // nothing selected: the side panel shows the project
  await say('The FPGA pins arrive as parts', 'a lamp for each output, a switch for each input, and the serial console');
  await page.shot(image('board'));

  const monitor = async () => {                         // the serial monitor card of the board, in the dock
    await page.click('button[data-dock="instruments"]');
    await sleep(500);
    await page.eval(`document.querySelector('pre.serial')?.closest('.card')?.scrollIntoView({ block: 'start' })`);
    await sleep(700);
  };
  const run = async () => {
    await page.click('#btn-run');
    await sleep(1500);
    await page.lapse(6, () => page.waitUntil(`/done|error|failed/i.test(document.querySelector('header').innerText)`, { timeout: 300000, every: 500 }));
    await sleep(600);
  };
  await say('Run', 'the model is compiled with Verilator, Renode starts the firmware, both advance in step', 1800);
  await run();
  await say('The firmware walks a light over the FPGA LEDs', 'every LED change is an SPI write from the F28069');
  await page.shot(image('run'));
  await monitor();
  await say('The console of the MCU', 'it read the FPGA ID over SPI and checked the scratch register', 3200);
  await page.shot(image('console'));

  await page.eval(`(() => { const card = [...document.querySelectorAll('.card')].find((c) => /FPGA btn0/.test(c.innerText)); card?.scrollIntoView({ block: 'center' }); })()`);
  await sleep(500);
  const toggle = await page.eval(`(() => { const card = [...document.querySelectorAll('.card')].find((c) => /FPGA btn0/.test(c.innerText)); const r = card.querySelector('.toggle').getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`);
  await say('Run again and switch FPGA button 0 on while it runs', 'the switch drives the FPGA input pin live', 1800);
  await page.click('#btn-run');
  await page.pointer(toggle.x, toggle.y);
  await page.lapse(6, () => page.waitUntil(`parseFloat(document.querySelector('header').innerText.match(/t = ([0-9.]+)/)?.[1] ?? '0') >= 0.7 && /running/i.test(document.querySelector('header').innerText)`, { timeout: 120000, every: 200 }));
  await page.clickAt(toggle.x, toggle.y);
  await page.lapse(6, () => page.waitUntil(`/done|error|failed/i.test(document.querySelector('header').innerText)`, { timeout: 300000, every: 500 }));
  await sleep(600);
  await monitor();
  await say('The interrupt reached the firmware', 'irq on GPIO25: the line "irq: buttons 0x01" is the MCU reading the button register over SPI', 3800);
  await page.shot(image('irq'));
  await page.caption('');
  await page.card('FPGA and MCU, emulated together', 'docs/guides/fpga-mcu-spi.md has every step and the command-line way', 3500);
  if (VIDEO) {
    const video = path.join(OUT, 'embeddyn-tutorial', 'video', 'embeddyn-fpga-spi-tutorial.mp4');
    console.log(await page.stopVideo(video, { subtitles: video.replace(/\.mp4$/, '.vtt') }));
  }
} catch (error) {
  console.error('FAILED:', error.message);
  await page.shot(path.join(process.env.TMPDIR || '/tmp', 'fpga-spi-failed.png'), { overlays: true }).catch(() => undefined);
  process.exitCode = 1;
} finally {
  await close();
}

"""lecture.md -> lecture.pdf: A4 lecture notes, printed by a headless Firefox (geckodriver).

    GECKODRIVER=/snap/bin/geckodriver python build.py          # needs markdown, pygments and selenium

[[fig:NAME]] in the text is a figure of FIGURES. The page breaks are made in the browser (PAGES), so that a heading stays
with its text and the contents know their pages.
"""
import base64
import html
import re
import sys
import time
from pathlib import Path

import markdown
from pygments.formatters import HtmlFormatter

HERE = Path(__file__).resolve().parent
INK, SOFT, LINE, BLUE, AMBER, GREEN, RED, PALE = "#1b2430", "#5c6775", "#c9d0d8", "#1f6fa8", "#b9770e", "#2b8a4b", "#b3372f", "#f3f6f9"


def text(x, y, s, size=12, fill=INK, anchor="middle", bold=False, mono=False):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{" font-weight=\'700\'" if bold else ""}'
            f'{" font-family=\'DejaVu Sans Mono\'" if mono else ""}>{html.escape(s)}</text>')


def box(x, y, w, h, title, sub="", fill=PALE, edge=LINE, size=12.5):
    mid = y + h / 2
    out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{edge}" stroke-width="1.4"/>'
    out += text(x + w / 2, mid + (-2 if sub else 4.5), title, size, bold=True)
    return out + (text(x + w / 2, mid + 13, sub, 10, SOFT) if sub else "")


def arrow(points, label="", at=None, colour=SOFT, dash=False, anchor="middle", both=False):
    d = "M" + " L".join(f"{x} {y}" for x, y in points)
    out = (f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="1.6"{" stroke-dasharray=\'5 4\'" if dash else ""} '
           f'marker-end="url(#tip)"{" marker-start=\'url(#tip)\'" if both else ""}/>')
    return out + (text(*at, label, 10.5, colour, anchor) if label else "")


def svg(w, h, body, caption):
    tip = (f'<defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
           f'<path d="M0 0L8 4L0 8z" fill="{SOFT}"/></marker></defs>')
    return f'<figure><svg viewBox="0 0 {w} {h}" role="img">{tip}{body}</svg><figcaption>{caption}</figcaption></figure>'


def picture(name):
    return "data:image/png;base64," + base64.b64encode((HERE / "pictures" / f"{name}.png").read_bytes()).decode()


def photo(name, caption):
    return f'<figure><img src="{picture(name)}"><figcaption>{caption}</figcaption></figure>'


def screens(items, caption):
    return ('<figure><div class="screens">' + "".join(f'<div><img src="{picture(n)}"><p>{t}</p></div>' for n, t in items)
            + f"</div><figcaption>{caption}</figcaption></figure>")


def wiring():
    b = box(20, 62, 150, 96, "ESP32", "on the T-Beam", "#e8f1f8", BLUE)
    for y, name, colour in ((88, "SDA  GPIO21", BLUE), (120, "SCL  GPIO22", GREEN)):
        b += f'<path d="M170 {y}H640" stroke="{colour}" stroke-width="2.4"/>' + text(178, y - 6, name, 10.5, colour, "start")
    for x, title, sub in ((290, "SSD1306 display", "address 0x3C"), (440, "MPR121 touch", "address 0x5A"), (575, "power chip", "address 0x34")):
        w = 120 if x < 500 else 100
        b += box(x, 160, w, 50, title, sub, size=11.5)
        for dx, y, colour in ((w * .35, 88, BLUE), (w * .65, 120, GREEN)):
            b += f'<path d="M{x + dx} {y}V160" stroke="{colour}" stroke-width="1.8"/><circle cx="{x + dx}" cy="{y}" r="3.4" fill="{colour}"/>'
    b += arrow([(500, 210), (500, 244), (95, 244), (95, 160)], "IRQ → GPIO25, optional: “a touch changed”", (300, 238), AMBER, True)
    for i, key in enumerate(("Up 1", "Back 3", "Enter 4", "Down 7")):
        b += f'<rect x="{360 + i * 72}" y="272" width="62" height="30" rx="5" fill="#fdf3e1" stroke="{AMBER}"/>' + text(391 + i * 72, 291, key, 11)
        b += f'<path d="M{391 + i * 72} 272V256H520V210" fill="none" stroke="{AMBER}" stroke-width="1"/>'
    b += text(350, 291, "four pads", 11, SOFT, "end") + text(405, 52, "one bus: two wires for all chips", 11.5, SOFT)
    return svg(700, 312, b, "<b>Figure 1.</b> The parts. The display and the touch chip share the two wires of the I²C bus.")


def touch():
    x0, y0, w, h = 60, 20, 580, 170
    def Y(delta): return y0 + h - delta / 20 * h
    values = [0, 1, 0, 3, 9, 14, 17, 16, 13, 10, 8, 11, 9, 7, 5, 2, 0, 1, 0]
    def X(i): return x0 + i * w / (len(values) - 1)
    on = False; spans = []
    for i, v in enumerate(values):
        new = v > 12 if not on else v >= 6
        if new and not on: start = i
        if on and not new: spans.append((start, i))
        on = new
    b = "".join(f'<rect x="{X(a)}" y="{y0}" width="{X(z) - X(a)}" height="{h}" fill="#fdf0d5"/>' + text((X(a) + X(z)) / 2, y0 + 15, "touched", 12, AMBER, bold=True) for a, z in spans)
    for level, name, colour in ((12, "touch 12", RED), (6, "release 6", GREEN)):
        b += f'<path d="M{x0} {Y(level)}H{x0 + w}" stroke="{colour}" stroke-width="1.4" stroke-dasharray="6 4"/>' + text(x0 + w + 6, Y(level) + 4, name, 11, colour, "start")
    b += '<path d="M' + " L".join(f"{X(i):.1f} {Y(v):.1f}" for i, v in enumerate(values)) + f'" fill="none" stroke="{BLUE}" stroke-width="2.2"/>'
    b += "".join(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="3" fill="{BLUE}"/>' for i, v in enumerate(values))
    b += f'<path d="M{x0} {y0}V{y0 + h}H{x0 + w}" fill="none" stroke="{SOFT}"/>' + "".join(text(x0 - 8, Y(v) + 4, str(v), 10.5, SOFT, "end") for v in (0, 5, 10, 15, 20))
    b += text(x0 + w / 2, y0 + h + 20, "readings of the chip, one after the other →", 11, SOFT) + f'<g transform="rotate(-90 22 {y0 + h / 2})">' + text(22, y0 + h / 2, "delta (counts)", 11, SOFT) + "</g>"
    return svg(710, 218, b, "<b>Figure 2.</b> Two thresholds (drawn example). In the middle the delta falls below 12 several times, but the pad stays “touched”: only below 6 is it released.")


def tree():
    b = box(20, 92, 100, 40, "T-Beam", "main menu", "#e8f1f8", BLUE)
    rows = [(20, "Display", ["Contrast  0…255"]), (70, "LED", ["LED on  0…1", "Blink ms  100…2000"]), (136, "Info", ["Uptime", "Memory", "Touch chip"]), (196, "Restart", [])]
    for y, name, leaves in rows:
        b += arrow([(120, 112), (160, 112), (160, y + 15), (200, y + 15)])
        b += box(200, y, 110, 30, name, fill="#e8f1f8" if leaves else "#eaf5ed", edge=BLUE if leaves else GREEN)
        for i, leaf in enumerate(leaves):
            number = "…" in leaf
            x = 370 + i * 112 if not number else 370 + i * 170
            b += arrow([(310, y + 15), (x, y + 15)]) if i == 0 else ""
            b += box(x, y, 158 if number else 102, 30, leaf, fill="#fdf3e1" if number else "#eaf5ed", edge=AMBER if number else GREEN, size=11)
    for i, (name, colour, fill) in enumerate((("opens a menu", BLUE, "#e8f1f8"), ("does something", GREEN, "#eaf5ed"), ("holds a number", AMBER, "#fdf3e1"))):
        b += f'<rect x="{370 + i * 112}" y="204" width="13" height="13" rx="3" fill="{fill}" stroke="{colour}"/>' + text(388 + i * 112, 215, name, 10.5, SOFT, "start")
    return svg(720, 236, b, "<b>Figure 3.</b> The menu as a tree. Every entry has one of three kinds.")


def states():
    b = box(265, 70, 170, 56, "Walking", "the cursor moves in a list", "#e8f1f8", BLUE)
    b += box(30, 70, 140, 56, "Editing", "a number changes", "#fdf3e1", AMBER) + box(545, 70, 140, 56, "Message", "for example “Up 4 s”", "#eaf5ed", GREEN)
    b += arrow([(265, 86), (170, 86)], "Enter on a number", (217, 64)) + arrow([(170, 112), (265, 112)], "Enter: keep", (217, 132)) + text(217, 146, "Back: restore", 10.5, SOFT)
    b += arrow([(435, 86), (545, 86)], "Enter on an action", (490, 64)) + arrow([(545, 112), (435, 112)], "any key", (490, 132))
    b += arrow([(310, 70), (310, 36), (390, 36), (390, 70)], "Up, Down: move · Enter on a menu: open · Back: menu above", (350, 26))
    b += arrow([(70, 126), (70, 158), (130, 158), (130, 126)], "Up, Down: change", (100, 174))
    return svg(710, 184, b, "<b>Figure 4.</b> The behaviour as a state machine. The arrows show which key leads from state to state.")


def layers():
    b = ""
    steps = [("finger", "pad 7", "#fdf3e1", AMBER), ("MPR121", "bit 7 = 1", PALE, LINE), ("driver", "input_mpr121.c", PALE, LINE), ("input event", "KEY_DOWN", PALE, LINE), ("LVGL keypad", "LV_KEY_DOWN", PALE, LINE), ("menu.c", "cursor + 1", "#e8f1f8", BLUE)]
    for i, (a, c, fill, edge) in enumerate(steps):
        b += box(8 + i * 118, 18, 100, 46, a, c, fill, edge, 11.5) + (arrow([(108 + i * 118, 41), (125 + i * 118, 41)]) if i < 5 else "")
    b += arrow([(648, 64), (648, 104)])
    for i, (a, c, fill, edge) in enumerate([("the eye", "", "#fdf3e1", AMBER), ("OLED", "pixels", PALE, LINE), ("driver", "ssd1306.c", PALE, LINE), ("LVGL", "draws what changed", PALE, LINE)]):
        x = 126 + i * 118 + (118 if i == 3 else 0)
        w = 218 if i == 3 else 100
        x = {0: 126, 1: 244, 2: 362, 3: 480}[i]
        b += box(x, 104, w, 46, a, c, fill, edge, 11.5) + (arrow([({1: 244, 2: 362, 3: 480}[i], 127), ({1: 227, 2: 345, 3: 463}[i], 127)]) if i else "")
    return svg(716, 160, b, "<b>Figure 6.</b> The way of one key press through the layers, from the finger to the eye. Our own code is <code>input_mpr121.c</code> and <code>menu.c</code>.")


def bus():
    def row(y, name, spans):
        out = text(150, y + 17, name, 11.5, INK, "end")
        for x, w, s, fill, edge in spans:
            out += f'<rect x="{x}" y="{y}" width="{w}" height="26" rx="4" fill="{fill}" stroke="{edge}"/>' + text(x + w / 2, y + 17, s, 10.5)
        return out
    b = row(14, "touch (urgent)", [(300, 270, "waits for a free bus, keeps the processor", "#fbe5e3", RED), (570, 110, "error −16", "#fbe5e3", RED)])
    b += row(54, "display (less urgent)", [(165, 135, "sends the picture", "#e8f1f8", BLUE), (300, 270, "cannot go on: gets no processor time", "#eceff2", LINE)])
    b += row(94, "the bus", [(165, 515, "busy: the transfer was begun and not finished", "#fdf3e1", AMBER)])
    b += arrow([(165, 142), (690, 142)], "time", (680, 158)) + arrow([(300, 134), (570, 134)], "half a second", (435, 158), RED, both=True)
    return svg(710, 166, b, "<b>Figure 7.</b> Two threads block each other (not to scale). The more urgent one waits for something that only the other one can finish.")


def cost():
    def bar(y, title, parts, total):
        x, out = 20, text(20, y - 8, title, 12, INK, "start", True)
        for value, name, fill in parts:
            w = value / total * 670
            out += f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="34" fill="{fill}" stroke="#fff" stroke-width="1.5"/>'
            if w > 75:
                out += text(x + w / 2, y + 15, name, 11, "#fff", bold=True) + text(x + w / 2, y + 28, f"{value} k", 10.5, "#fff")
            else:
                out += f'<path d="M{x + w / 2:.1f} {y + 34}v7" stroke="{SOFT}"/>' + text(x + w / 2, y + 52, f"{name} {value} k", 10, SOFT, "end")
            x += w
        return out
    b = bar(26, "One idle second: 527,000 instructions of the menu", [(185, "resetting the I²C block", RED), (209, "rest of reading the touch chip", "#c9665f"), (69, "LVGL + LED", BLUE), (64, "scheduling", "#7b8794")], 527)
    b += bar(114, "One key press: 881,000 instructions", [(405, "setting single pixels", BLUE), (409, "rest of drawing", "#5b95c0"), (67, "sending to the display and other", "#7b8794")], 881)
    return svg(710, 172, b, "<b>Figure 10.</b> Where the instructions go. Red: the touch chip. Blue: the user interface. The idle thread is left out above.")


FIGURES = {
    "wiring": wiring, "touch": touch, "tree": tree, "states": states, "layers": layers, "bus": bus, "cost": cost,
    "screens": lambda: screens([("start", "after the start"), ("down", "Down"), ("led_menu", "Enter: opens LED"), ("editing", "Down, Enter, Up: 500 → 600"), ("uptime", "a message (Info, Uptime)")],
                               "<b>Figure 5.</b> The finished menu, taken from the emulated display. Below each picture: what led to it."),
    "lab": lambda: photo("lab", "<b>Figure 8.</b> Two parts of the Lab’s window during the run: the emulated board with its display, and one of the push buttons. After four presses of Down the cursor is at “Display” again: it went around the end."),
    "perf": lambda: photo("flame", "<b>Figure 9.</b> The flame graph of the Performance tab, start included. Each bar is a function, as wide as the instructions spent in it and in what it calls below. Find <code>mpr121_read</code> and, below it, the reset <code>i2c_hw_fsm_r…</code>"),
    "sound": lambda: screens([("sound", "Sound, while editing"), ("scrolled", "the list has scrolled to its end")], "The solution of exercise 4 in the emulator."),
}

STYLE = """
@page{size:210mm 297mm;margin:0}*{box-sizing:border-box}
body{margin:0;background:#777;color:#1b2430;font:10.4pt/1.5 "Noto Sans","DejaVu Sans",sans-serif}
.page{position:relative;width:210mm;height:297mm;background:#fff;padding:19mm 20mm 0;overflow:hidden;break-after:page}
.page:last-child{break-after:auto}.in{height:253mm}
.foot{position:absolute;left:20mm;right:20mm;bottom:10mm;border-top:1px solid #c9d0d8;padding-top:2mm;display:flex;justify-content:space-between;font-size:8.5pt;color:#5c6775}
h1{font-size:19pt;line-height:1.2;margin:0 0 4mm;padding-top:6mm;color:#154e78}.in>h1:first-child{padding-top:0}
h2{font-size:13pt;line-height:1.25;margin:5.5mm 0 2mm;color:#1f6fa8}p{margin:0 0 2.8mm}ul,ol{margin:0 0 3mm;padding-left:6mm}li{margin:.8mm 0}
code{font:8.9pt "DejaVu Sans Mono",monospace;background:#eef2f5;padding:0 .8mm;border-radius:2px}
pre{font:7.9pt/1.45 "DejaVu Sans Mono",monospace;background:#f6f8fa;border:1px solid #d9dfe5;border-left:3px solid #1f6fa8;border-radius:3px;padding:2.4mm 3.2mm;margin:0 0 3.4mm;white-space:pre-wrap}
pre code{font:inherit;background:none;padding:0}
table{border-collapse:collapse;width:100%;margin:0 0 3.6mm;font-size:9.4pt;line-height:1.4}th{background:#e8f1f8;text-align:left;color:#154e78}
th,td{padding:1.3mm 2.4mm;border:1px solid #d3dae1;vertical-align:top}
figure{margin:1.5mm 0 4mm;text-align:center}figure svg{width:100%;display:block}svg text{font-family:"Noto Sans","DejaVu Sans",sans-serif}
figure img{max-width:100%;border:1px solid #c9d0d8}figcaption{font-size:8.8pt;color:#5c6775;margin-top:1mm;text-align:left}
.screens{display:flex;gap:3mm;justify-content:center}.screens div{flex:0 1 52mm}.screens img{width:100%;image-rendering:pixelated;border:2px solid #000;display:block}.screens p{font-size:8pt;line-height:1.3;margin:1mm 0 0;color:#1b2430}
.check,.warn,.rule,.calc{border-radius:4px;padding:2.6mm 4mm;margin:0 0 3.8mm}.check p:last-child,.warn p:last-child,.rule p:last-child,.calc p:last-child{margin:0}
.check{background:#eaf5ed;border-left:4px solid #2b8a4b}.warn{background:#fdf3e1;border-left:4px solid #b9770e}.rule{background:#e8f1f8;border-left:4px solid #1f6fa8}
.calc{background:#f3f6f9;text-align:center;font-size:11pt}
.cover{background:#154e78;color:#fff;margin:-19mm -20mm 7mm;padding:22mm 20mm 10mm}.cover h1{color:#fff;font-size:27pt;padding:0;margin:0 0 3mm}.cover p{margin:0;font-size:12.5pt;color:#d6e6f2}.cover .kind{font-size:9.5pt;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:3mm}
.toc{columns:2;column-gap:9mm;font-size:9.8pt}.toc a{display:flex;justify-content:space-between;color:#1b2430;text-decoration:none;border-bottom:1px dotted #c9d0d8;padding:.9mm 0;break-inside:avoid}
"""

COVER = """<div class="cover"><p class="kind">Lecture notes · embeddyn</p><h1>A touch menu on a small display</h1>
<p>From the finger to the pixel on a LilyGO T-Beam: designing, writing, debugging and measuring an embedded user interface</p></div>
<h2>What you can do afterwards</h2>
<ul><li><b>explain</b> how a capacitive pad becomes a clean key press, and why it needs two thresholds</li>
<li><b>design</b> a menu as a tree and a state machine before you write code</li>
<li><b>compare</b> a simple loop (Arduino) with a layered system (Zephyr and LVGL), and say what each costs</li>
<li><b>find</b> an error layer by layer instead of by trial</li>
<li><b>measure</b> where the instructions go, and check a prediction about an improvement</li></ul>
<h2>What you should know already</h2>
<p>C or C++ at the level of structs, pointers and bit operations; what a GPIO pin is. You need no knowledge of I²C, Zephyr or LVGL, and no board: everything up to chapter 8 runs in the emulator.</p>
<h2>Contents</h2><nav class="toc"></nav>"""

PAGES = """
const flow=[...document.getElementById('flow').children],deck=document.getElementById('deck');let page,inner;
const open=()=>{page=document.createElement('section');page.className='page';page.innerHTML='<div class="in"></div>';deck.append(page);inner=page.firstChild};
const end=()=>{const last=inner.lastElementChild;return last?last.getBoundingClientRect().bottom-inner.getBoundingClientRect().top:0};
const glued=(e)=>/^H[12]$/.test(e.tagName)||(e.tagName==='P'&&/:$/.test(e.textContent.trim()));
open();const heads=[];
const toc=document.querySelector('.toc');const chapters=flow.filter(e=>e.tagName==='H1');
chapters.forEach((h,i)=>{h.id='c'+i;const a=document.createElement('a');a.href='#c'+i;a.innerHTML='<span>'+h.textContent+'</span><span></span>';toc.append(a)});
for(const e of flow){if(e.className==='break'){open();continue}
 inner.append(e);if(end()>inner.clientHeight&&inner.children.length>1){const move=[e];
  while(e.previousElementSibling&&glued(move[0].previousElementSibling||e)&&move[0].previousElementSibling){move.unshift(move[0].previousElementSibling)}
  open();inner.append(...move)}}
const pages=[...document.querySelectorAll('.page')];pages.forEach((p,i)=>{if(i)p.insertAdjacentHTML('beforeend','<div class="foot"><span>A touch menu on a small display</span><span>'+(i+1)+' / '+pages.length+'</span></div>')});
chapters.forEach((h,i)=>{toc.children[i].lastChild.textContent=pages.indexOf(h.closest('.page'))+1});
document.getElementById('flow').remove();
window.report=pages.map((p,i)=>{const n=p.firstChild,l=n.lastElementChild;return [i+1,Math.round((l.getBoundingClientRect().bottom-n.getBoundingClientRect().top)/n.clientHeight*100),
 [...p.querySelectorAll('pre,table,.calc')].filter(e=>e.scrollWidth>e.clientWidth+1).length]});
"""


def main():
    from selenium import webdriver
    from selenium.webdriver.common.print_page_options import PrintOptions
    from selenium.webdriver.firefox.service import Service
    import os
    source = (HERE / "lecture.md").read_text(encoding="utf-8")
    body = markdown.markdown(source, extensions=["tables", "fenced_code", "codehilite", "md_in_html"], extension_configs={"codehilite": {"guess_lang": False}})
    body = re.sub(r"<p>\[\[fig:(\w+)\]\]</p>", lambda m: FIGURES[m[1]](), body)
    if "[[" in body:
        sys.exit("a [[mark]] is left in the text")
    colours = HtmlFormatter(style="friendly").get_style_defs(".codehilite").replace("background: #f0f0f0", "")
    page = HERE / "lecture.html"
    page.write_text(f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>A touch menu on a small display</title><style>{colours}{STYLE}</style>'
                    f'<body><div id="deck"></div><div id="flow" style="width:170mm"><div>{COVER}</div><div class="break"></div>{body}</div>'
                    f'<script>document.fonts.ready.then(()=>{{{PAGES}}})</script></body></html>', encoding="utf-8")
    options = webdriver.FirefoxOptions()
    options.add_argument("-headless")
    path = os.environ.get("GECKODRIVER")
    driver = webdriver.Firefox(options=options, service=Service(executable_path=path) if path else Service())
    try:
        driver.get(page.as_uri())
        time.sleep(2)
        report = driver.execute_script("return window.report")
        for number, filled, wide in report:
            print(f"page {number}: {filled} % full" + (" TOO LONG" if filled > 100 else "") + (f", {wide} blocks too wide" if wide else ""))
        o = PrintOptions()
        o.page_width, o.page_height, o.background, o.shrink_to_fit = 21.0, 29.7, True, False
        o.margin_top = o.margin_bottom = o.margin_left = o.margin_right = 0
        (HERE / "lecture.pdf").write_bytes(base64.b64decode(driver.print_page(o)))
    finally:
        try:
            driver.quit()
        except PermissionError:                         # a snap Firefox's geckodriver cannot be stopped from here
            pass
    page.unlink()


if __name__ == "__main__":
    main()

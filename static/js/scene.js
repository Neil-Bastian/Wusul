// The journey line: one bold route that the worker's request travels along.
// Everything here is SVG. The scene never decides anything; it only draws what really happened.

const NS = 'http://www.w3.org/2000/svg';
import { stage } from './ui.js';

const calm = matchMedia('(prefers-reduced-motion: reduce)');

const el = (name, attrs = {}, parent) => {
  const node = document.createElementNS(NS, name);
  for (const key in attrs) node.setAttribute(key, attrs[key]);
  if (parent) parent.append(node);
  return node;
};

export const wait = ms => new Promise(done => setTimeout(done, calm.matches ? Math.min(ms, 60) : ms));

const easeOut = t => 1 - (1 - t) ** 3;
const easeInOut = t => (t < 0.5 ? 4 * t ** 3 : 1 - ((-2 * t + 2) ** 3) / 2);

function tween(ms, step, ease = easeInOut) {
  if (!(ms > 0) || calm.matches || document.hidden) { step(1); return Promise.resolve(); }
  return new Promise(done => {
    let over = false;
    const start = performance.now();
    const end = () => { if (!over) { over = true; step(1); done(); } };
    const frame = now => {
      if (over) return;
      const t = Math.min(1, (now - start) / ms);
      if (t >= 1) return end();
      step(ease(t));
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    setTimeout(end, ms + 400); // never leave the app waiting if the tab was put away
  });
}

/** A metro style path: straight runs joined by soft corners. */
function route(points, radius = 34) {
  let d = `M${points[0][0]} ${points[0][1]}`;
  for (let i = 1; i < points.length - 1; i++) {
    const [a, b, c] = [points[i - 1], points[i], points[i + 1]];
    const toward = (from, to) => {
      const len = Math.hypot(to[0] - from[0], to[1] - from[1]);
      const cut = Math.min(radius, len / 2) / len;
      return [from[0] + (to[0] - from[0]) * cut, from[1] + (to[1] - from[1]) * cut];
    };
    const p = toward(b, a), q = toward(b, c);
    d += `L${p[0]} ${p[1]}Q${b[0]} ${b[1]} ${q[0]} ${q[1]}`;
  }
  const last = points[points.length - 1];
  return `${d}L${last[0]} ${last[1]}`;
}

const START = [0, 0], SAFE = [380, 90], COVERED = [770, 0], FOUND = [1040, 0];
const TO_SAFE = [START, [150, 0], [240, 90], SAFE];
const TO_COVERED = [SAFE, [510, 90], [600, 0], COVERED];
const TO_FOUND = [COVERED, FOUND];
// Where each clinic can stand, as routes that leave the "Clinic found" stop.
const SIDES = [
  [[0, 0], [34, 0], [130, -104], [214, -104]],
  [[0, 0], [34, 0], [130, 104], [214, 104]],
  [[0, 0], [372, 0]],
];
const WELCOME = [0, -2400];

const ICONS = {
  safe: 'M-7 0 L-2 6 L8 -6',
  covered: 'M-9 -6 H9 V7 H-9 Z M-9 -1 H9',
  found: 'M0 9 C-8 0 -7 -8 0 -8 C7 -8 8 0 0 9 Z M0 -2.5 V-2',
  booked: 'M-7 0 L-2 6 L8 -6',
  start: 'M0 -8 V1 M-6 -1 C-6 8 6 8 6 -1 M0 6 V9',
};

export class Scene {
  constructor(svg, flood) {
    this.svg = svg;
    this.flood = flood;
    this.dir = 1;
    this.view = { x: 0, y: 0, w: 390, h: 300 };
    this.area = { left: 0, top: 0, right: stage().width, bottom: stage().height };
    this.onStop = () => {};
    this.reset();
  }

  // Setup ------------------------------------------------------------------

  reset(dir = this.dir) {
    this.dir = dir;
    this.svg.replaceChildren();
    this.world = el('g', { class: 'world' }, this.svg);
    this.city = el('g', { class: 'city' }, this.world);
    this.ghost = el('g', { class: 'ghost' }, this.world);
    this.lines = el('g', { class: 'lines' }, this.world);
    this.houses = el('g', { class: 'houses' }, this.world);
    this.bead = el('g', { class: 'bead' }, this.world);
    this.marks = el('g', { class: 'marks' }, this.world);
    el('circle', { class: 'halo', r: 17 }, this.bead);
    el('circle', { class: 'dot', r: 9 }, this.bead);
    this.ribbon = el('g', { class: 'ribbon' }, this.svg);
    this.strand = el('path', { class: 'strand' }, this.ribbon);
    this.band = el('path', { class: 'band' }, this.ribbon);
    this.reached = new Set();
    this.segments = new Map();
    this.sides = new Map();
    this.clinics = new Map();
    this.active = null;
    this.gate = null;
    this.drawCity();
    this.drawGhost();
    this.home(this.p([-176, -30]));
    this.segment('lead', [[-1600, 0], START]);
    this.moveBead(START);
    this.svg.classList.remove('stopped', 'waiting', 'settled');
    this.clearFlood();
    this.place(false);
  }

  p([x, y]) { return [x * this.dir, y]; }

  drawCity() {
    // A quiet street map in two tones of the ground colour, with a creek running through it.
    let blocks = '';
    const seed = n => { const s = Math.sin(n * 127.1) * 43758.5; return s - Math.floor(s); };
    for (let i = -14; i < 27; i++) {
      for (let j = -9; j < 10; j++) {
        const r = seed(i * 31 + j * 17);
        if (r < 0.16) continue;
        const x = i * 92 + (j % 2 ? 22 : 0), y = j * 92;
        const w = r > 0.72 ? 74 : 36 + r * 26, h = r > 0.45 ? 72 : 34;
        blocks += `M${x} ${y}h${w}v${h}h${-w}z`;
        if (w < 60) blocks += `M${x + w + 8} ${y}h${66 - w}v${h}h${-(66 - w)}z`;
      }
    }
    const spun = el('g', { transform: `scale(${this.dir} 1) rotate(-14)` }, this.city);
    el('path', { class: 'blocks', d: blocks }, spun);
    el('path', { class: 'blocks', d: blocks }, el('g', { transform: `translate(${WELCOME[0]} ${WELCOME[1]}) scale(${this.dir} 1) rotate(-14)` }, this.city));
    const water = el('g', { transform: `scale(${this.dir} 1)` }, this.city);
    const creek = 'M250 -900 C330 -520 610 -420 560 -190 S470 120 600 330 S880 640 820 1000';
    el('path', { class: 'bank', d: creek }, water);
    el('path', { class: 'creek', d: creek }, water);
    // A dhow, because this is Dubai.
    const dhow = el('g', { class: 'dhow', transform: 'translate(545 -150)' }, water);
    el('path', { class: 'hull', d: 'M-34 8 H36 C32 22 22 26 10 26 H-14 C-26 26 -32 18 -34 8 Z' }, dhow);
    el('path', { class: 'sail', d: 'M-4 2 V-46 C22 -34 30 -14 30 2 Z' }, dhow);
    el('path', { class: 'sail two', d: 'M-9 2 V-34 C-22 -24 -28 -10 -28 2 Z' }, dhow);
  }

  drawGhost() {
    const all = [START, [150, 0], [240, 90], SAFE, [510, 90], [600, 0], COVERED, FOUND].map(q => this.p(q));
    el('path', { d: route(all) }, this.ghost);
  }

  /** The picture on the first screen: a worker's room, the line, and a clinic. */
  welcome() {
    this.svg.classList.add('is-welcome');
    const at = (x, y) => this.p([WELCOME[0] + x, WELCOME[1] + y]);
    if (!this.welcomed) {
      this.home(at(-128, 60));
      this.building('welcome', [WELCOME[0] + 118, WELCOME[1] - 40], '', 0, 1.4);
    }
    this.view = { x: WELCOME[0], y: WELCOME[1] - 22, w: 390, h: 290 };
    this.place(false);
    const points = [[-44, 92], [-24, 92], [62, -10], [118, -10]].map(q => at(...q));
    if (this.welcomed) return;
    this.welcomed = true;
    const path = this.segment('welcome', points, true);
    const ends = [points[0], at(19, 41), points[3]].map(([x, y]) => this.ring(x, y));
    ends[0].classList.add('on');
    wait(350)
      .then(() => this.drawAlong(path, 1300, t => t > 0.52 && ends[1].classList.add('on')))
      .then(() => { ends[2].classList.add('on'); this.clinics.get('welcome')?.classList.add('lit'); });
  }

  ring(x, y) {
    const g = el('g', { transform: `translate(${x} ${y})`, class: 'ring' }, this.marks);
    el('circle', { r: 17 }, g);
    return g;
  }

  /** Workers' housing: a long block with many small windows. */
  home([x, y]) {
    const g = el('g', { class: 'house home', transform: `translate(${x} ${y}) scale(1.3)` }, this.houses);
    el('path', { class: 'cast', d: 'M-44 0 H58 L74 8 H-28 Z' }, g);
    el('path', { class: 'wall', d: 'M-44 -62 H44 V0 H-44 Z' }, g);
    el('path', { class: 'shade', d: 'M26 -62 H44 V0 H26 Z' }, g);
    el('path', { class: 'roof', d: 'M-49 -70 H49 V-61 H-49 Z' }, g);
    let windows = '';
    for (let r = 0; r < 2; r++) for (let c = 0; c < 4; c++) windows += `M${-37 + c * 16} ${-53 + r * 18}h10v11h-10z`;
    el('path', { class: 'glass', d: windows }, g);
    el('path', { class: 'glass lamp', d: 'M-21 -35h10v11h-10z' }, g);
    el('path', { class: 'door', d: 'M-6 -16h12v16h-12z' }, g);
    el('path', { class: 'tank', d: 'M20 -82h15v12h-15z' }, g);
  }

  building(id, point, name, look = 0, scale = 1) {
    const [x, y] = this.p(point);
    const outer = el('g', { transform: `translate(${x} ${y}) scale(${scale})` }, this.houses);
    const g = el('g', { class: `house clinic look${look % 3}` }, outer);
    el('path', { class: 'cast', d: 'M-36 0 H50 L66 8 H-20 Z' }, g);
    el('path', { class: 'wall', d: 'M-36 -52 H36 V0 H-36 Z' }, g);
    el('path', { class: 'shade', d: 'M20 -52 H36 V0 H20 Z' }, g);
    el('path', { class: 'roof', d: 'M-41 -60 H41 V-51 H-41 Z' }, g);
    el('path', { class: 'glass', d: 'M-28 -42h13v13h-13z M15 -42h13v13h-13z M-28 -20h13v12h-13z M15 -20h13v12h-13z' }, g);
    el('path', { class: 'door', d: 'M-9 -25h18v25h-18z' }, g);
    el('path', { class: 'awning', d: 'M-14 -32h28l5 9h-38z' }, g);
    el('circle', { class: 'sign', cy: -72, r: 13 }, g);
    el('path', { class: 'plus', d: 'M0 -79v14M-7 -72h14' }, g);
    this.clinics.set(id, g);
    if (name) this.label(outer, name, 74, 'name');
    return g;
  }

  label(parent, text, y, kind = '') {
    const words = text.split(' ');
    const lines = [''];
    for (const word of words) {
      const last = lines.length - 1;
      if ((lines[last] + ' ' + word).trim().length > 15 && lines[last]) lines.push(word);
      else lines[last] = (lines[last] + ' ' + word).trim();
    }
    const node = el('text', { y, class: `label ${kind}` }, parent);
    lines.slice(0, 2).forEach((line, i) => { el('tspan', { x: 0, dy: i ? 20 : 0 }, node).textContent = line; });
    return node;
  }

  // Camera -----------------------------------------------------------------

  setArea(area) { this.area = area; this.place(); }

  look(x, y, w, h, move = true) { this.view = { x, y, w, h }; this.fixed = null; this.place(move); }

  /** Put the current stop exactly under a point on the screen, such as the microphone. */
  pin(screenX, screenY, move = true) {
    const at = this.last || START;
    this.fixed = { sx: screenX, sy: screenY, x: at[0], y: at[1] };
    this.place(move);
  }

  place(move = true) {
    if (!this.world) return;
    let x, y, s;
    if (this.fixed) {
      s = 1;
      x = this.fixed.sx - this.fixed.x * this.dir;
      y = this.fixed.sy - this.fixed.y;
    } else {
      const a = this.area, v = this.view;
      s = Math.min((a.right - a.left) / v.w, (a.bottom - a.top) / v.h, 1.5);
      s = Math.max(s, 0.35);
      x = (a.left + a.right) / 2 - v.x * this.dir * s;
      y = (a.top + a.bottom) / 2 - v.y * s;
    }
    this.cam = { x, y, s };
    this.svg.classList.toggle('tiny', s < 0.52);
    this.world.classList.toggle('jump', !move);
    this.world.style.transform = `translate(${x}px, ${y}px) scale(${s})`;
    if (!move) { this.world.getBoundingClientRect(); this.world.classList.remove('jump'); }
  }

  screenPoint([x, y]) {
    return [this.cam.x + x * this.dir * this.cam.s, this.cam.y + y * this.cam.s];
  }

  // Lines ------------------------------------------------------------------

  segment(id, points, hidden = false) {
    this.segments.get(id)?.remove();
    const mapped = points[0].length && id === 'welcome' ? points : points.map(q => this.p(q));
    const path = el('path', { class: 'line', d: route(mapped) }, this.lines);
    this.segments.set(id, path);
    if (hidden) { path.style.visibility = 'hidden'; }
    return path;
  }

  moveBead([x, y]) { this.last = [x, y]; this.bead.setAttribute('transform', `translate(${x * this.dir} ${y})`); }

  async drawAlong(path, ms, each = () => {}) {
    const length = path.getTotalLength();
    path.style.strokeDasharray = `${length} ${length + 60}`;
    path.style.visibility = '';
    this.bead.classList.add('on');
    await tween(ms, t => {
      path.style.strokeDashoffset = length * (1 - t);
      const at = path.getPointAtLength(length * t);
      this.bead.setAttribute('transform', `translate(${at.x} ${at.y})`);
      each(t);
    });
    path.style.strokeDasharray = '';
    path.style.strokeDashoffset = '';
    this.bead.classList.remove('on');
  }

  stop(id, [x, y], label, kind = '') {
    const outer = el('g', { transform: `translate(${x * this.dir} ${y})`, class: 'spot' }, this.marks);
    const g = el('g', { class: `stop ${kind}`, 'data-stop': id }, outer);
    el('circle', { class: 'hit', r: 40 }, g);
    el('circle', { class: 'disc', r: 23 }, g);
    if (ICONS[id]) el('path', { class: 'glyph', d: ICONS[id] }, g);
    if (label) this.label(outer, label, 52);
    g.addEventListener('click', () => this.onStop(id));
    requestAnimationFrame(() => g.classList.add('on'));
    this.reached.add(id);
    return g;
  }

  has(id) { return this.reached.has(id); }

  async begin(label) {
    if (this.has('start')) return;
    this.stop('start', START, label);
    this.moveBead(START);
  }

  /** One real agent step adds one stop. */
  async reach(id, label, instant = false) {
    if (this.has(id)) return;
    const plan = { safe: [TO_SAFE, SAFE], covered: [TO_COVERED, COVERED], found: [TO_FOUND, FOUND] }[id];
    const [points, at] = plan;
    this.svg.classList.remove('waiting');
    this.look(at[0] + (id === 'found' ? 110 : 0), at[1] + 10, 380, 260, !instant);
    const path = this.segment(id, points, true);
    await this.drawAlong(path, instant ? 0 : 800);
    this.moveBead(at);
    this.stop(id, at, label);
    if (!instant) await wait(260);
  }

  freeSide() {
    const used = new Set(this.sides.values());
    return SIDES.findIndex((_, i) => !used.has(i));
  }

  sideFor(clinicId) {
    if (!this.sides.has(clinicId)) {
      let free = this.freeSide();
      if (free < 0) { // no place left: a clinic that said no makes room
        const out = [...this.sides.keys()].find(id => id !== this.active);
        free = this.sides.get(out);
        this.forget(out);
        this.gate?.remove();
        this.gate = null;
      }
      this.sides.set(clinicId, free);
    }
    return SIDES[this.sides.get(clinicId)].map(([x, y]) => [FOUND[0] + x, FOUND[1] + y]);
  }

  forget(id) {
    this.sides.delete(id);
    this.clinics.get(id)?.parentNode.remove();
    this.clinics.delete(id);
  }

  /** The chosen clinic always gets a place; the others only if there is room to read them. */
  showClinics(offers, chosen) {
    offers.forEach((offer, i) => {
      if (offer.clinic_id !== chosen && !this.sides.has(offer.clinic_id) && this.freeSide() < 0) return;
      const points = this.sideFor(offer.clinic_id);
      if (this.clinics.has(offer.clinic_id)) return;
      const end = points[points.length - 1];
      const g = this.building(offer.clinic_id, [end[0], end[1] - 32], offer.clinic, i);
      setTimeout(() => g.classList.add('on'), calm.matches ? 0 : 90 * i);
    });
  }

  overview(move = true) { this.look(FOUND[0] + 182, -16, 486, 404, move); }

  /** Draw the way to one clinic. The stop stays hollow until the clinic says yes. */
  async routeTo(clinicId, instant = false) {
    if (this.active === clinicId) return;
    if (this.active) await this.pullBack(instant ? 0 : 320);
    this.active = clinicId;
    const points = this.sideFor(clinicId);
    this.end = points[points.length - 1];
    for (const [id, g] of this.clinics) g.classList.toggle('chosen', id === clinicId);
    this.branch = this.segment('branch', points, true);
    await this.drawAlong(this.branch, instant ? 0 : 620);
    this.moveBead(this.end);
    this.target = this.stop('target', this.end, '', 'hollow');
  }

  async pullBack(ms) {
    const path = this.branch;
    this.target?.parentNode.remove();
    this.target = null;
    this.reached.delete('target');
    if (path) {
      const length = path.getTotalLength();
      path.style.strokeDasharray = `${length} ${length + 60}`;
      await tween(ms, t => {
        path.style.strokeDashoffset = length * t;
        const at = path.getPointAtLength(length * (1 - t));
        this.bead.setAttribute('transform', `translate(${at.x} ${at.y})`);
      });
      path.remove();
    }
    this.moveBead(FOUND);
    this.branch = null;
    this.active = null;
  }

  asking(on) { this.svg.classList.toggle('waiting', on); this.bead.classList.toggle('on', on); }

  /** The hero moment, first half: coral, a barrier, and the clinic goes dark. */
  async refuse() {
    if (!this.branch) return;
    const id = this.active, clinic = this.clinics.get(id);
    this.asking(false);
    this.branch.classList.add('refused');
    this.target?.classList.add('refused');
    clinic?.classList.add('shut');
    clinic?.classList.remove('chosen');
    const mid = this.sideFor(id);
    const at = mid.length > 2 ? [mid[2][0] + 40, mid[2][1]] : [FOUND[0] + 300, 0];
    const gate = el('g', { class: 'gate', transform: `translate(${at[0] * this.dir} ${at[1] - 40}) scale(${this.dir} 1)` }, this.marks);
    const arm = el('g', { class: 'arm' }, gate);
    el('path', { class: 'bar', d: 'M-9 0h18v66a4 4 0 0 1 -4 4h-10a4 4 0 0 1 -4 -4z' }, arm);
    el('path', { class: 'stripe', d: 'M-9 14l18 -8v13l-18 8z M-9 40l18 -8v13l-18 8z' }, arm);
    el('circle', { class: 'pin', r: 12 }, gate);
    this.gate?.remove();
    this.gate = gate;
    requestAnimationFrame(() => requestAnimationFrame(() => gate.classList.add('down')));
    await wait(620);
    await this.pullBack(420);
    gate.classList.add('gone');
  }

  book() {
    this.asking(false);
    this.target?.classList.add('booked');
    if (this.target && !this.target.querySelector('.glyph')) {
      el('path', { class: 'glyph', d: ICONS.booked }, this.target);
    }
    this.target?.setAttribute('data-stop', 'booked');
    this.reached.add('booked');
    const g = this.clinics.get(this.active);
    g?.classList.add('lit', 'chosen');
    this.svg.classList.add('settled');
    for (const [id, other] of this.clinics) other.parentNode.classList.toggle('away', id !== this.active);
  }

  closeUp(move = true) { if (this.end) this.look(this.end[0] - 30, this.end[1] - 22, 380, 250, move); }

  // Voice ------------------------------------------------------------------

  /** While the worker speaks, the line itself moves. level() is 0 to 1. */
  listen(centerY, level) {
    this.listening = true;
    this.svg.classList.add('listening');
    let size = 0;
    const width = stage().width, steps = 44;
    const shape = (t, gain, thick, shift, speed) => {
      const top = [], low = [];
      for (let i = 0; i <= steps; i++) {
        const x = (i / steps) * width;
        const near = Math.min(1, 1.25 * Math.exp(-(((x - width / 2) / (width * 0.5)) ** 2)));
        const wave = Math.sin(x / 47 + t * speed + shift) * 0.62 + Math.sin(x / 23 - t * speed * 1.35 + shift) * 0.38;
        const y = centerY + wave * gain * near;
        const half = (thick + Math.abs(wave) * gain * 0.34 * near) / 2;
        top.push(`${x.toFixed(1)} ${(y - half).toFixed(1)}`);
        low.unshift(`${x.toFixed(1)} ${(y + half).toFixed(1)}`);
      }
      return `M${top.join('L')}L${low.join('L')}Z`;
    };
    const frame = now => {
      const goal = this.listening ? 12 + level() * 118 : 0;
      size += (goal - size) * (this.listening ? 0.2 : 0.16);
      const t = now / 1000;
      this.band.setAttribute('d', shape(t, size, 22, 0, 6.5));
      this.strand.setAttribute('d', shape(t, size * 1.25, 9, 2.1, -5));
      if (this.listening || size > 0.8) requestAnimationFrame(frame);
      else this.finishListening?.();
    };
    if (calm.matches) {
      this.band.setAttribute('d', shape(0, 0, 22, 0, 0));
    } else requestAnimationFrame(frame);
  }

  async quiet() {
    if (!this.listening) return;
    this.listening = false;
    if (!calm.matches && !document.hidden) {
      await Promise.race([new Promise(done => { this.finishListening = done; }), wait(900)]);
    }
    this.finishListening = null;
    this.svg.classList.remove('listening');
  }

  // Whole screen colour ------------------------------------------------------

  async fill(colour, from) {
    const [x, y] = from || this.screenPoint(this.last);
    this.flood.style.setProperty('--x', `${x}px`);
    this.flood.style.setProperty('--y', `${y}px`);
    this.flood.dataset.colour = colour;
    this.flood.getBoundingClientRect();
    this.flood.classList.add('on');
    await wait(620);
  }

  clearFlood() { this.flood.classList.remove('on'); }
}

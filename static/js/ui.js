// Small shared pieces: icons, sheets, voice, dates and the drawn sample photos.

import { LANGS, getLang, t } from './words.js';

export const $ = (query, root = document) => root.querySelector(query);
/** The stage is the whole window or, in the phone view, a phone in the middle of it. Everything is measured from its corner. */
export const stage = () => { const r = $('#stage').getBoundingClientRect(); return { left: r.left, top: r.top, width: r.width, height: r.height }; };
export const boxOf = node => {
  const s = stage(), r = node.getBoundingClientRect();
  return { left: r.left - s.left, right: r.right - s.left, top: r.top - s.top, bottom: r.bottom - s.top, width: r.width, height: r.height };
};
export const esc = text => String(text ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

const PATHS = {
  mic: 'M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3z M5.5 11a6.5 6.5 0 0 0 13 0 M12 17.5V21 M8.5 21h7',
  speak: 'M4 9.5v5h3.5L12 18.5v-13L7.500 9.500z M15.500 9a4 4 0 0 1 0 6 M18 6.500a8 8 0 0 1 0 11',
  type: 'M3 7h18v10H3z M7 10.500v.01 M10.500 10.500v.01 M14 10.500v.01 M17 10.500v.01 M8 14h8',
  camera: 'M3 8h4l2-3h6l2 3h4v11H3z M12 16.500a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7z',
  card: 'M3 5.500h18v13H3z M3 10h18 M6.500 14.500h4',
  sun: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M12 2.500v2 M12 19.500v2 M2.500 12h2 M19.500 12h2 M5.300 5.300l1.400 1.400 M17.300 17.300l1.400 1.400 M5.300 18.700l1.400-1.400 M17.300 6.700l1.400-1.400',
  moon: 'M19.500 14.500A8 8 0 0 1 9.500 4.500a8 8 0 1 0 10 10z',
  free: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M8 12h8',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 7v5l3.500 2',
  tick: 'M4.500 12.500l5 5 10-11', cross: 'M6 6l12 12 M18 6L6 18', chev: 'M9 5l7 7-7 7',
  hand: 'M7 12V6.500a1.500 1.500 0 0 1 3 0V11 M10 10.500v-6a1.500 1.500 0 0 1 3 0v6 M13 11V6a1.500 1.500 0 0 1 3 0v6 M16 11.500V9a1.500 1.500 0 0 1 3 0v5.500c0 4-2.500 6.500-6 6.500-3 0-4.500-1.500-6-4l-2.500-4.300a1.500 1.500 0 0 1 2.500-1.600L8.500 13',
  hide: 'M4 4l16 16 M9.500 6.200A9.500 9.500 0 0 1 12 6c5 0 8.500 4 9.500 6a14 14 0 0 1-2.700 3.400 M6 7.800A13 13 0 0 0 2.500 12c1 2 4.500 6 9.500 6a9.500 9.500 0 0 0 4-.9',
  bag: 'M5 8h14l1 12H4z M9 8V6.500a3 3 0 0 1 6 0V8', id: 'M3 5h18v14H3z M8.500 12.500a2 2 0 1 0 0-4 2 2 0 0 0 0 4z M5.500 16c.500-2 5.500-2 6 0 M14.500 10h4 M14.500 14h4',
  coins: 'M9 13a5 5 0 1 0 0-10 5 5 0 0 0 0 10z M14.500 8.300a5.500 5.500 0 1 1-6 7.200', chat: 'M4 5h16v11h-9l-4 4v-4H4z',
  paper: 'M6 3h9l4 4v14H6z M9.500 11h6 M9.500 15h6', worse: 'M3 12.500h4l2.500-6 4 11.500 2.500-5.500H21',
  phone: 'M6 3.500h3.500l1.700 4.500-2.200 1.700a12 12 0 0 0 5.300 5.300l1.700-2.200 4.500 1.700V18a2.500 2.500 0 0 1-2.700 2.500A16 16 0 0 1 3.500 6.200 2.500 2.500 0 0 1 6 3.500z',
  menu: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M12 2.500l1 3 2.700 1.100 2.800-1.400 1.800 1.800-1.400 2.800L20 12.500l2 0 M4 12h1.500 M12 18.500V21 M6.500 6.500L5 5 M17.500 17.500L19 19 M6.500 17.500L5 19',
  person: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4.500 20.500c.800-4 4-6 7.500-6s6.700 2 7.500 6', pill: 'M10 20a5 5 0 0 1-7-7l6-6a5 5 0 0 1 7 7z M6.500 9.500l7 7',
  desktop: 'M3 4.500h18v11.500H3z M9 20h6 M12 16v4', mobile: 'M7 2.500h10v19H7z M11 18.500h2', steps: 'M5 5.500v.01 M5 12v.01 M5 18.500v.01 M9.500 5.500H20 M9.500 12H20 M9.500 18.500H20',
  bin: 'M4 7h16 M9.500 7V4.500h5V7 M6.500 7l1 13h9l1-13', pay: 'M3 7h18v10H3z M12 14.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z', again: 'M5 12a7 7 0 1 1 2 5 M5 19v-4.500h4.500', eye: 'M2.500 12C4 9 7.500 6 12 6s8 3 9.500 6c-1.500 3-5 6-9.500 6s-8-3-9.500-6z M12 14.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z',
};
export const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${PATHS[name]}"/></svg>`;

// Dates ---------------------------------------------------------------------

/** long: the whole name of the day, for reading aloud. */
export function dayWord(slot, now, long = false) {
  const day = text => Date.parse(`${text.slice(0, 10)}T00:00:00Z`) / 864e5;
  const gap = day(slot) - day(now);
  return gap === 0 ? t('today') : gap === 1 ? t('tomorrow') : long ? new Intl.DateTimeFormat(LANGS[getLang()].voice, { weekday: 'long', timeZone: 'UTC' }).format(new Date(`${slot.slice(0, 10)}T00:00:00Z`)) : dateWord(slot);
}
export const dateWord = text => new Intl.DateTimeFormat(`${LANGS[getLang()].voice}-u-nu-latn`, { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
  .format(new Date(`${text.slice(0, 10)}T00:00:00Z`));

// Reading aloud ---------------------------------------------------------------
// Three voices, best first: our own recordings (every fixed sentence, all three languages), Groq (new English sentences),
// and the best voice this phone has. Many computers have no Hindi or Urdu voice at all, which is why the recordings exist.

/** "20:30" as the recorded pieces of a spoken time. */
export function clockParts(time) {
  const [h, m] = time.split(':').map(Number), text = `${(h % 12) || 12}`;
  if (getLang() !== 'en') return m ? [{ key: `H${h}`, text: time }, { key: `M${m}`, text: '' }] : [{ key: `H${h}.`, text: time }];
  const half = h < 12 ? 'AM' : 'PM';
  return m ? [{ key: `H${h % 12}`, text }, { key: `M${m}${half}`, text: `${String(m).padStart(2, '0')} ${half}` }] : [{ key: `H${h}.`, text: `${text} ${half}` }];
}
export const moneyPart = n => ({ key: `AED${n}`, text: `${n} dirhams` });

/** A free sentence is cut at full stops, so each piece can use its own recording. */
const pieces = parts => [parts].flat().filter(Boolean).flatMap(p => (typeof p === 'string' ? { key: p.trim(), text: p.trim() } : p));

class Reader {
  lists = {};
  sounds = new Map();
  turn = 0;

  stop() {
    this.turn += 1;
    this.source?.stop?.();
    this.source = null;
    window.speechSynthesis?.cancel();
    this.onChange?.(false);
  }

  /** True if everything was read out, false if some of it could not be. */
  async say(parts, engine) {
    this.stop();
    const turn = this.turn, lang = getLang();
    this.onChange?.(true);
    let all = true;
    try {
      const list = await this.list(lang, engine);
      this.context ??= new (window.AudioContext || window.webkitAudioContext)();
      await this.context.resume();
      if (lang === 'en' && await this.oneVoice(pieces(parts), list, engine, turn)) return true;
      if (turn !== this.turn) return true;
      const todo = pieces(parts).map(p => ({ ...p, id: list[p.key] }));
      const ready = todo.map(p => (p.id === undefined ? null : this.recording(lang, p.id).catch(() => null))); // fetched together, so there are no gaps
      for (const [n, p] of todo.entries()) {
        if (turn !== this.turn) return true;
        const sound = await ready[n];
        if (turn !== this.turn) return true;
        if (sound) await this.play(sound, turn);
        else if (p.text) all = (await this.fresh(p.text, lang, engine, turn)) && all;
      }
    } catch (error) { console.warn('Reading aloud stopped:', error.name); all = false; }
    if (turn === this.turn) this.onChange?.(false);
    return all;
  }

  /** English in one voice from start to end: the app's sentences and the worker's own words alike.
   *  False if that voice does not answer. Then the recordings take over, so nobody waits. */
  async oneVoice(todo, list, engine, turn) {
    if (!engine?.config?.speaks || Date.now() < (this.quietUntil || 0)) return false;
    const runs = [];
    for (const [n, p] of todo.entries()) {
      const fixed = list[p.key] !== undefined, joined = p.key.startsWith('H') && todo[n + 1]?.key.startsWith('M') && !p.text.includes(' ');
      const text = joined ? `${p.text}:` : p.text && !/[.?!:]$/.test(p.text) ? `${p.text}.` : p.text;
      if (!text) continue;
      const last = runs[runs.length - 1];
      if (fixed && last?.fixed && last.text.length + text.length < 180) last.text += last.text.endsWith(':') ? text : ` ${text}`; else runs.push({ fixed, text }); // own words stay apart, so the server never saves them
    }
    const soon = (sound, seconds) => Promise.race([sound, new Promise((_, no) => setTimeout(() => no(new Error('slow')), seconds * 1000))]);
    const sounds = runs.map(r => engine.speak(r.text).then(wav => this.context.decodeAudioData(wav)));
    sounds.forEach(s => s.catch(() => {}));
    try {
      const ready = await soon(Promise.all(sounds), document.body.classList.contains('on-coral') ? 1.5 : 6); // all of it first, so the voice never changes half way
      for (const sound of ready) { if (turn !== this.turn) return true; await this.play(sound, turn); }
      if (turn === this.turn) this.onChange?.(false);
      return true;
    } catch { this.quietUntil = Date.now() + 60000; return false; }
  }

  async list(lang, engine) {
    if (!engine?.hears) return {}; // the page version has no recordings with it
    this.lists[lang] ??= fetch(`voice/${lang}/list.json`).then(r => (r.ok ? r.json() : {})).catch(() => ({}));
    return this.lists[lang];
  }

  async recording(lang, id) {
    const path = `voice/${lang}/${id}.mp3`;
    if (!this.sounds.has(path)) {
      const answer = await fetch(path);
      if (!answer.ok) throw new Error('No recording');
      this.sounds.set(path, await this.context.decodeAudioData(await answer.arrayBuffer()));
    }
    return this.sounds.get(path);
  }

  play(sound, turn) {
    return new Promise(done => {
      if (turn !== this.turn) return done();
      const source = this.source = this.context.createBufferSource();
      source.buffer = sound;
      source.connect(this.context.destination);
      source.onended = done;
      source.start();
    });
  }

  /** A sentence with no recording, such as the worker's own words. */
  async fresh(text, lang, engine, turn) {
    return phoneVoice(text, () => turn !== this.turn);
  }
}
export const reader = new Reader();

/** The most natural voice for this language. The first one in the list is often the oldest and most robotic. */
export function bestVoice(voices, lang) {
  const score = v => (/natural|neural/i.test(v.name) ? 8 : 0) + (/online/i.test(v.name) ? 3 : 0) + (/^google/i.test(v.name) ? 5 : 0) + (/premium|enhanced|siri/i.test(v.name) ? 4 : 0)
    + (v.lang.replace('_', '-') === LANGS[lang].voice ? 2 : 0) - (/espeak|compact/i.test(v.name) ? 5 : 0);
  return voices.filter(v => v.lang.toLowerCase().startsWith(lang)).sort((a, b) => score(b) - score(a))[0] || null;
}

async function phoneVoice(text, stopped) {
  const synth = window.speechSynthesis;
  if (!synth) return false;
  if (!synth.getVoices().length) await new Promise(done => { synth.addEventListener('voiceschanged', done, { once: true }); setTimeout(done, 1200); });
  const lang = getLang(), voice = bestVoice(synth.getVoices(), lang);
  if (!voice) return false; // an English voice reading Hindi or Urdu is only noise
  for (const part of text.match(/[^.?!।۔؟]+[.?!।۔؟]*\s*/g) || [text]) { // short pieces, because Chrome goes silent in long ones
    if (stopped()) return true;
    const ok = await new Promise(done => {
      const speech = Object.assign(new SpeechSynthesisUtterance(part), { voice, lang: voice.lang, rate: 0.95, onend: () => done(true), onerror: () => done(false) });
      synth.speak(speech);
      setTimeout(() => done(true), 1500 + part.length * 130);
    });
    if (!ok) return stopped();
  }
  return true;
}

// Voice -----------------------------------------------------------------------

/** Listens to the worker. level() drives the moving line; finish() gives the words. */
export class Voice {
  constructor(engine) { this.engine = engine; this.now = 0; }

  level() {
    if (this.example) {
      const s = (performance.now() - this.began) / 1000;
      return Math.max(0, 0.5 + 0.35 * Math.sin(s * 7.3) + 0.3 * Math.sin(s * 3.1 + 1)) * (s < 0.2 ? s * 5 : 1);
    }
    if (!this.meter) return 0;
    this.meter.getByteTimeDomainData(this.samples);
    let sum = 0;
    for (const v of this.samples) sum += ((v - 128) / 128) ** 2;
    const now = Math.min(1, Math.sqrt(sum / this.samples.length) * 5);
    this.loudest = Math.max(this.loudest || 0, now);
    return now;
  }

  /** Practice without a microphone: an example sentence is read aloud, and the page says so. */
  async playExample(text) {
    this.example = text;
    this.began = performance.now();
    const least = 2300;
    await Promise.race([
      reader.say([text], this.engine).then(ok => new Promise(done => setTimeout(done, ok ? Math.max(0, least - (performance.now() - this.began)) : least))),
      new Promise(done => setTimeout(done, 5200)),
    ]);
    reader.stop();
    return text;
  }

  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    this.context = new AudioContext();
    this.meter = this.context.createAnalyser();
    this.meter.fftSize = 512;
    this.samples = new Uint8Array(this.meter.fftSize);
    this.context.createMediaStreamSource(this.stream).connect(this.meter);
    if (this.engine.config.voice !== 'browser' && window.MediaRecorder) {
      const type = ['audio/webm', 'audio/mp4', 'audio/ogg'].find(x => MediaRecorder.isTypeSupported(x));
      this.recorder = new MediaRecorder(this.stream, type ? { mimeType: type } : {});
      this.parts = [];
      this.recorder.ondataavailable = e => this.parts.push(e.data);
      this.recorder.start();
      return;
    }
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) { this.close(); throw new Error('No speech recognition'); }
    this.words = '';
    this.recognition = new Recognition();
    Object.assign(this.recognition, { lang: LANGS[getLang()].voice, continuous: true, interimResults: true });
    this.recognition.onresult = e => { this.words = [...e.results].map(r => r[0].transcript).join(' ').trim(); };
    this.ended = new Promise(done => { this.recognition.onend = done; this.recognition.onerror = done; });
    this.recognition.start();
  }

  async finish() {
    let words = '';
    if (this.recorder) {
      const stopped = new Promise(done => { this.recorder.onstop = done; });
      this.recorder.stop();
      await stopped;
      this.close();
      const heard = new Blob(this.parts, { type: this.recorder.mimeType });
      this.parts = [];
      if (!heard.size || (this.loudest || 0) < 0.02) return ''; // silence: a speech model would invent words for it
      const answer = await this.engine.transcribe(heard);
      if (answer.error) throw Object.assign(new Error('voice_failed'), { status: 503 }); // not the same as hearing nothing
      words = answer.text;
    } else if (this.recognition) {
      this.recognition.stop();
      await Promise.race([this.ended, new Promise(done => setTimeout(done, 1800))]);
      words = this.words;
    }
    this.close();
    return words;
  }

  close() {
    this.stream?.getTracks().forEach(track => track.stop());
    if (this.context?.state !== 'closed') this.context?.close();
    this.stream = this.meter = null;
  }
}

// Sheet and toast ---------------------------------------------------------------

export class Sheet {
  constructor(root) {
    this.root = root;
    root.addEventListener('click', e => { if (e.target.closest('.dim, [data-close]')) this.close(); });
    addEventListener('keydown', e => { if (e.key === 'Escape') this.close(); });
  }
  open(html, kind = '') {
    this.from ??= document.activeElement;
    this.root.innerHTML = `<div class="dim"></div><section class="leaf ${kind}" role="dialog" aria-modal="true" tabindex="-1">${html}</section>`;
    this.root.getBoundingClientRect();
    this.root.classList.add('open');
    $('.leaf', this.root).focus({ preventScroll: true });
    return $('.leaf', this.root);
  }
  close() {
    if (!this.root.classList.contains('open')) return;
    this.root.classList.remove('open');
    this.from?.focus?.({ preventScroll: true });
    this.from = null;
  }
}
export const sheetHead = title => `<div class="head"><h1>${esc(title)}</h1><button class="round" data-close aria-label="${esc(t('close'))}">${icon('cross')}</button></div>`;

let toastTimer;
export function toast(text) {
  const node = $('#toast');
  node.textContent = text;
  node.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove('on'), Math.max(3200, text.length * 75)); // long enough to read
}

// Photos ------------------------------------------------------------------------

/** Shrinks a photo in the page, so a slow phone connection can send it. */
export async function shrink(file, most = 1600) {
  const image = await createImageBitmap(file, { imageOrientation: 'from-image' });
  const scale = Math.min(1, most / Math.max(image.width, image.height));
  const canvas = Object.assign(document.createElement('canvas'), { width: Math.round(image.width * scale), height: Math.round(image.height * scale) });
  canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.86));
}

/** Invented sample papers, drawn as real pictures so a live agent truly reads them. */
export function samplePhoto(kind, now) {
  const canvas = Object.assign(document.createElement('canvas'), { width: 1000, height: kind === 'card' ? 630 : 1200 });
  const c = canvas.getContext('2d');
  const line = (text, x, y, size, weight = 600) => { c.font = `${weight} ${size}px Arial, sans-serif`; c.fillText(text, x, y); };
  c.fillStyle = kind === 'card' ? '#8fe0c5' : '#ffffff';
  c.fillRect(0, 0, canvas.width, canvas.height);
  c.fillStyle = '#042427';
  if (kind === 'card') {
    line('Health insurance card (sample, invented)', 50, 80, 32, 400);
    line('Plan: Sandline Basic', 50, 210, 66);
    line('Network: SandNet', 50, 320, 52);
    line('Copay: from AED 15', 50, 420, 52);
    line('Expiry: 2028-12-31', 50, 520, 52);
  } else {
    const follow = new Date(Date.parse(`${now.slice(0, 10)}T00:00:00Z`) + 7 * 864e5).toISOString().slice(0, 10);
    line('Prescription (sample, invented)', 60, 100, 44, 400);
    line('1. Samplomed 500', 60, 260, 58); line('Dose: 500 mg', 100, 340, 44, 400); line('2 times a day, after food, for 5 days', 100, 410, 44, 400);
    line('2. Demovit', 60, 560, 58); line('Dose: 1 tablet', 100, 640, 44, 400); line('1 time a day, in the morning, for 10 days', 100, 710, 44, 400);
    line(`Follow up date: ${follow}`, 60, 900, 48);
  }
  return new Promise(done => canvas.toBlob(done, 'image/png'));
}

/** The clinic, large, for the moment of arrival. */
export const clinicArt = `<svg class="door-art houses" viewBox="-70 -94 140 94" aria-hidden="true"><g class="house clinic lit on">
<path class="wall" d="M-52 -58H52V0H-52Z"/><path class="shade" d="M32 -58H52V0H32Z"/><path class="roof" d="M-58 -66H58V-57H-58Z"/>
<path class="glass" d="M-43 -48h16v14h-16z M27 -48h16v14h-16z M-43 -26h16v14h-16z M27 -26h16v14h-16z"/><path class="door" d="M-15 -34h30v34h-30z"/>
<path d="M-15 -34h14v34h-14z" fill="#fff9ec"/><path class="awning" d="M-20 -43h40l6 11h-52z"/><circle class="sign" cy="-76" r="14"/><path class="plus" d="M0 -84v16M-8 -76h16"/></g></svg>`;

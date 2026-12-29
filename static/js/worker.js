// The worker's journey. The screen always follows the saved case; nothing is shown that did not happen.

import { LANGS, STEPS, getLang, problemText, setLang, t } from './words.js';
import { $, Voice, boxOf, clinicArt, clockParts, dateWord, dayWord, esc, icon, moneyPart, reader, samplePhoto, sheetHead, shrink, stage, toast } from './ui.js';
import { wait } from './scene.js';

const STOPS = ['start', 'safe', 'covered', 'found', 'booked', 'visited'];
const SHIFTS = { day: ['08:00', '17:00', 'sun'], night: ['20:00', '05:00', 'moon'] };
const wide = () => stage().width >= 860;
const middle = () => [stage().width / 2, stage().height / 2];

export class Worker {
  constructor(app) {
    Object.assign(this, app); // engine, scene, main, sheet, track
    this.draft = {};
    this.queue = Promise.resolve();
    this.scene.onStop = id => this.why(id);
    this.sizes = new ResizeObserver(() => this.fit());
    new ResizeObserver(() => this.fit()).observe($('#stage')); // the window changed, or the phone view was switched
    reader.onChange = on => { this.reading = on; this.main.querySelectorAll('[data-act=listen]').forEach(b => { b.classList.toggle('talking', on); b.setAttribute('aria-pressed', on); }); };
  }

  async show() {
    this.active = true;
    if (!this.opened) {
      this.opened = true;
      const state = await this.engine.resume();
      if (!state) return this.welcome();
      setLang(state.language);
      this.scene.reset(LANGS[state.language].dir === 'rtl' ? -1 : 1);
      return this.follow(state, true);
    }
    if (this.state) {
      const next = await this.engine.poll();
      if (next && this.stamp(next) !== this.stamp(this.state)) return this.follow(next);
      return this.follow(next, true);
    }
    return this.welcome();
  }

  hide() { this.active = false; reader.stop(); clearTimeout(this.timer); $('#worse').hidden = true; this.ground(''); this.scene.clearFlood(); }

  /** Changes whenever the case has news. The visit details count too, so the booked screen can never wait for something already here. */
  stamp = s => [s.status, s.refusals.length, s.activity.length, s.offer?.id, !!s.visit_pack, !!s.leave_request, !!s.med_schedule].join('|');

  // Drawing a screen ---------------------------------------------------------

  /** speak is a list. Each entry that is a fixed sentence has its own recording. */
  mount(html, { head = '', speak = [head] } = {}) {
    reader.stop();
    this.sizes.disconnect();
    this.main.innerHTML = html;
    const place = $('[data-head]', this.main);
    if (place) {
      place.outerHTML = `<div class="head"><h1 tabindex="-1">${esc(head)}</h1><button type="button" class="round" data-act="listen" aria-label="${esc(t('listen'))}">${icon('speak')}</button></div>`;
      this.speech = speak;
    }
    const panel = $('.panel, .voice', this.main);
    if (panel) this.sizes.observe(panel);
    this.strip();
    this.lifeline();
    this.fit();
    $('h1', this.main)?.focus?.({ preventScroll: true });
  }

  /** From the first message until the end, one button is always there for "I feel worse". */
  lifeline() {
    const s = this.state, button = $('#worse');
    const inside = $('[data-act=worse], form, .voice, .full', this.main); // the screen has its own, or the worker is already telling
    button.hidden = !s || !s.activity.length || s.escalated || !!inside;
    this.scene.svg.classList.toggle('telling', !!this.worsening && !!$('.voice', this.main));
    button.innerHTML = `${icon('worse')}${esc(t('worse'))}`;
  }

  /** Tell the map which part of the screen is free. */
  fit() {
    if (!this.active) return;
    const top = boxOf($('header')).bottom;
    const mic = $('.mic', this.main), panel = $('.panel', this.main);
    if (mic && $('.voice', this.main)) {
      const box = boxOf(mic);
      this.scene.pin(box.left + box.width / 2, box.top + box.height / 2, this.placed);
    } else if (panel) {
      const box = boxOf(panel);
      this.scene.fixed = null;
      this.scene.setArea(wide()
        ? { left: 24, right: box.left - 64, top: top + 10, bottom: stage().height - 24 }
        : { left: 0, right: stage().width, top: top + 2, bottom: Math.max(box.top + 20, top + 100) });
    }
    this.placed = true;
  }

  ground(kind) { document.body.classList.toggle('on-sun', kind === 'sun'); document.body.classList.toggle('on-coral', kind === 'coral'); }

  strip() {
    const s = this.state;
    const started = s && s.activity.length > 0 && !s.escalated;
    this.track.hidden = !started;
    if (!started) return;
    const done = { start: true, safe: this.isSafe(s), covered: !!s.card, found: !!(s.offer || s.booked), booked: !!s.booked, visited: s.status === 'completed' };
    const now = STOPS.filter(id => done[id]).pop();
    this.track.innerHTML = STOPS.map(id => `<button data-stop="${id}" class="${done[id] ? 'done' : ''} ${id === now ? 'now' : ''}" ${done[id] ? '' : 'disabled'} aria-label="${esc(t(id))}"><i></i></button>`).join('');
  }

  busy(head, note = '') {
    this.mount(`<div class="panel enter" aria-live="polite"><div class="head"><h1>${esc(head)}</h1></div>${note ? `<p class="note">${esc(note)}</p>` : ''}</div>`);
  }

  // First visit --------------------------------------------------------------

  welcome() {
    this.state = null;
    this.ground('');
    this.mount(`<div class="panel enter"><div class="word" aria-label="Wusul">Wusul</div><p class="note">${esc(t('tagline'))}</p>
      <div class="names">${Object.entries(LANGS).map(([id, l]) => `<button data-act="lang" data-id="${id}" lang="${id}">${l.own}${icon('chev')}</button>`).join('')}</div>
      ${this.engine.signIn ? `<button class="alt" data-act="have">${icon('person')}${esc(t('haveOne'))}</button>` : ''}<p class="small">${esc(t('test'))}</p></div>`);
    this.scene.welcome();
  }

  /** Username and PIN: to come back, or to finish joining. */
  askAccount(isNew) {
    this.joining = isNew;
    if (!isNew) { this.scene.reset(LANGS[getLang()].dir === 'rtl' ? -1 : 1); this.scene.svg.classList.remove('is-welcome'); this.scene.welcomed = false; }
    this.mount(`<form class="panel enter" data-form="account"><div data-head></div>${isNew ? `<p class="note">${esc(t('makeHint'))}</p>` : ''}
      <label class="lined">${esc(t('username'))}<input class="field mid" id="username" name="username" maxlength="30" autocomplete="username" autocapitalize="none" spellcheck="false" required dir="ltr"></label>
      <label class="lined">${esc(t('pin'))}<input class="field mid pin" id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{6}" minlength="6" maxlength="6" autocomplete="${isNew ? 'new-password' : 'current-password'}" required dir="ltr"></label>
      <button class="go">${esc(t(isNew ? 'agree' : 'signIn'))}</button><button type="button" class="alt" data-act="${isNew ? 'have' : 'fresh'}">${esc(t(isNew ? 'haveOne' : 'newHere'))}</button></form>`,
    { head: t(isNew ? 'makeQ' : 'accountQ') });
    this.setupMap();
  }

  async account({ username, pin }) {
    if (this.joining) { await this.engine.join({ username, secret: pin, name: this.draft.name }); return this.startCase(); }
    const me = await this.engine.signIn(username, pin);
    if (me.case) { const state = await this.engine.poll(); setLang(state.language); this.scene.reset(LANGS[state.language].dir === 'rtl' ? -1 : 1); return this.follow(state, true); }
    this.draft.name = me.name;
    return this.askName();
  }

  lang(id) {
    setLang(id);
    this.scene.reset(LANGS[id].dir === 'rtl' ? -1 : 1);
    this.scene.svg.classList.remove('is-welcome');
    this.scene.welcomed = false;
    this.askName();
  }

  setupMap() { this.scene.look(-96, -26, 390, 250); }

  askName() {
    this.mount(`<form class="panel enter" data-form="name"><div data-head></div><p class="note">${esc(t('nameHint'))}</p>
      <input class="field" id="name" name="name" maxlength="30" autocomplete="given-name" required value="${esc(this.draft.name || (this.engine.practice ? 'Neil' : ''))}" aria-label="${esc(t('nameQ'))}">
      <button class="go">${esc(t('next'))}</button></form>`, { head: t('nameQ'), speak: [t('nameQ'), t('nameHint')] });
    this.setupMap();
  }

  askShift() {
    const option = (id, label, small, art) => `<button class="pick" data-act="shift" data-id="${id}">${icon(art)}<span>${esc(label)}${small ? `<small>${esc(small)}</small>` : ''}</span></button>`;
    this.mount(`<div class="panel enter"><div data-head></div><p class="note">${esc(t('shiftHint'))}</p>
      ${['day', 'night'].map(id => option(id, t(id), t('to', { a: SHIFTS[id][0], b: SHIFTS[id][1] }), SHIFTS[id][2])).join('')}
      ${option('none', t('none'), '', 'free')}<button class="alt" data-act="hours">${esc(t('other'))}</button></div>`, { head: t('shiftQ'), speak: [t('shiftQ'), t('shiftHint')] });
    this.setupMap();
  }

  askHours() {
    this.mount(`<form class="panel enter" data-form="hours"><div data-head></div><div class="hours">
      <label>${esc(t('from'))}<input type="time" id="from" name="from" required value="07:00"></label><label>${esc(t('until'))}<input type="time" id="until" name="until" required value="16:00"></label></div>
      <button class="go">${esc(t('next'))}</button></form>`, { head: t('shiftQ') });
    this.setupMap();
  }

  askConsent() {
    const line = (art, key) => `<li>${icon(art)}<span>${esc(t(key))}</span></li>`;
    this.mount(`<div class="panel enter"><div data-head></div><ul class="promise">${line('mic', 'agree1')}${line('hand', 'agree2')}${line('hide', 'agree3')}</ul>
      <button class="go" data-act="agree">${esc(t('agree'))}</button><p class="small">${esc(t('test'))}</p></div>`,
    { head: t('agreeQ'), speak: ['agreeQ', 'agree1', 'agree2', 'agree3'].map(k => t(k)) });
    this.setupMap();
  }

  async agree() {
    if (this.engine.signIn && !this.engine.me.role) { // a real account, or a throwaway one in Practice mode
      if (!this.engine.practice || this.draft.fresh) return this.askAccount(true);
      await this.engine.guest();
    }
    return this.startCase();
  }

  async startCase() {
    const [shift_start, shift_end] = this.draft.shift || [null, null];
    const state = await this.engine.start({ consent: true, language: getLang(), name: this.draft.name, shift_start, shift_end });
    return this.follow(state);
  }

  // Speaking -----------------------------------------------------------------

  /** The microphone sits on the line. question is set when Wusul needs to know more. */
  askVoice(question = '') {
    this.scene.svg.classList.remove('waiting');
    this.mount(`<div class="voice enter"><div class="top"><h1 tabindex="-1">${esc(question || t('tell'))}</h1>
      <button type="button" class="round" data-act="listen" aria-label="${esc(t('listen'))}">${icon('speak')}</button></div>
      <button class="mic" data-act="mic" aria-label="${esc(t('hold'))}">${icon('mic')}</button>
      <div class="low"><p class="note" id="mic-note" aria-live="polite">${esc(t('hold'))}</p><div><button class="alt" data-act="type">${icon('type')}${esc(t('type'))}</button>
      ${this.worsening ? `<button class="alt" data-act="calm">${esc(t('back'))}</button>` : ''}<a class="alt urgent" href="tel:998">${icon('phone')}${esc(t('urgent'))}</a></div></div></div>`);
    this.speech = [question || t('tell')];
  }

  async mic() {
    if (this.voice) return this.voice.example ? null : this.endVoice();
    reader.stop();
    const voice = this.voice = new Voice(this.engine);
    const button = $('.mic', this.main), note = $('#mic-note');
    const live = label => {
      button.classList.add('live');
      button.innerHTML = '<span class="square"></span>';
      button.setAttribute('aria-label', t('stop'));
      note.textContent = label;
      const box = boxOf(button);
      this.scene.listen(box.top + box.height / 2, () => { const v = voice.level(); button.style.setProperty('--level', v.toFixed(2)); return v; });
    };
    if (!this.engine.hears) { // the page version: no microphone, so an example is played and named as one
      const text = t(this.correcting ? 'exMeant' : this.worsening ? 'ex3' : 'ex1');
      live(t('example'));
      await voice.playExample(text);
      return this.afterVoice(text);
    }
    try { await voice.start(); live(t('stop')); } catch {
      this.voice = null;
      toast(t('noVoice'));
      this.askType();
    }
  }

  async endVoice() {
    const voice = this.voice;
    $('#mic-note').textContent = '';
    try { return await this.afterVoice(await voice.finish()); } catch (error) {
      voice.close();
      await this.scene.quiet();
      this.voice = null;
      if (error.status === 401) return this.lostSession();
      this.askType(); // the voice service failed, which is not the same as silence, so say so and offer the keyboard
      return toast(t(error.message === 'limit' ? 'limit' : 'voice_failed'));
    }
  }

  async afterVoice(words) {
    await this.scene.quiet();
    this.voice = null;
    if (!words) { this.tellAgain(); toast(t('silent')); return; }
    this.review(words);
  }

  review(words) {
    if (!this.scene.has('start')) this.scene.begin(t('start'));
    this.mount(`<form class="panel enter" data-form="send"><div data-head></div>
      <textarea class="quote" id="words" name="words" rows="2" maxlength="2000" required aria-label="${esc(t('heard'))}">${esc(words)}</textarea>
      <button class="go">${icon('tick')}${esc(t('yesRight'))}</button><button type="button" class="alt" data-act="again">${icon('again')}${esc(t('again'))}</button></form>`,
    { head: t('heard'), speak: [t('heard'), words] });
    if (!this.scene.has('safe')) this.scene.look(40, 30, 420, 280);
  }

  askType() {
    const examples = this.engine.practice ? `<p class="note">${esc(t('tryOne'))}</p><div class="tries">${(this.correcting ? ['exMeant'] : this.worsening ? ['exWorse', 'ex3'] : ['ex1', 'ex2', 'ex3']).map(k => `<button type="button" data-act="example" data-id="${k}">${esc(t(k))}</button>`).join('')}</div>` : '';
    this.mount(`<form class="panel enter" data-form="send"><div data-head></div>
      <textarea class="quote" id="words" name="words" rows="2" maxlength="2000" required aria-label="${esc(t('writeQ'))}"></textarea>
      <button class="go">${esc(t('send'))}</button>${examples}<button type="button" class="alt" data-act="again">${esc(t('back'))}</button></form>`, { head: t('writeQ') });
    $('#words').focus({ preventScroll: true });
    if (!this.scene.has('safe')) this.scene.look(40, 30, 420, 280);
  }

  async send(words) {
    this.scene.begin(t('start'));
    this.scene.asking(true);
    if (!this.scene.has('safe')) this.scene.look(110, 40, 420, 260);
    this.busy(t('checking'));
    const worsening = this.worsening, next = await (this.correcting ? this.engine.correct(words) : this.engine.message(words));
    this.scene.asking(false);
    this.worsening = this.correcting = false;
    if (!worsening || next.escalated) return this.follow(next);
    if (next.question) { this.worsening = true; this.state = next; return this.askVoice(next.question); }
    await this.follow(next, true);
    this.sheet.open(`${sheetHead(t('stillQ'))}<p>${esc(t('stillHint'))}</p>${this.callButton()}<button class="alt" data-close>${esc(t('goOn'))}</button>`);
  }

  // Feeling worse --------------------------------------------------------------

  callButton = () => `<a class="go coral" href="tel:998">${icon('phone')}${esc(t('call'))}</a>`;

  /** Calling comes first, because it does not depend on Wusul understanding anything. */
  worse() {
    this.sheet.open(`${sheetHead(t('worseQ'))}<p>${esc(t('worseHint'))}</p>${this.callButton()}<button class="alt" data-act="changed">${icon('mic')}${esc(t('changed'))}</button>`);
  }

  changed() {
    clearTimeout(this.timer); // nothing may pull the screen away while the worker is telling
    this.sheet.close();
    this.scene.clearFlood();
    this.ground('');
    this.worsening = true;
    this.askVoice(t('changedQ'));
  }

  tellAgain() { return this.worsening ? this.askVoice(this.correcting ? t('notMeantQ') : this.state.question || t('changedQ')) : this.open(); }

  async calm() { this.worsening = this.correcting = false; return this.follow(await this.engine.poll(), true); }

  // Following the case ---------------------------------------------------------

  isSafe = s => s.activity.some(a => a.tool === 'safety_check' && a.result === 'ok');

  /** Play what changed, one real step at a time, then show the right screen. */
  follow(next, instant = false) {
    this.queue = this.queue.catch(() => {}).then(() => this.step(next, instant));
    return this.queue;
  }

  async step(next, instant) {
    const { scene } = this, before = this.state;
    clearTimeout(this.timer);
    this.state = next;
    if (this.worsening && !next.escalated) return; // the worker is telling us something more urgent
    this.worsening = this.correcting = false;
    if (next.escalated) return next.emergency ? this.emergency(instant) : this.human();
    this.ground('');
    if (next.status !== 'completed' || next.rx_pending) scene.clearFlood();

    if (next.activity.length) await scene.begin(t('start'));
    if (this.isSafe(next) && !scene.has('safe')) {
      if (!instant) this.busy(t('checking'));
      await scene.reach('safe', t('safe'), instant);
      if (!instant) { this.busy(t('safeOk')); await wait(650); }
    }
    if (next.card && scene.has('safe') && !scene.has('covered')) {
      if (!instant) this.busy(t('coveredOk'));
      await scene.reach('covered', t('covered'), instant);
      if (!instant) await wait(350);
    }

    const said = next.refusals[next.refusals.length - 1];
    const refused = !instant && before && next.refusals.length > before.refusals.length;
    if (refused && said.reply !== 'declined') {
      this.busy(said.reply === 'time_gone' ? t('gone') : t('plan_no'), said.clinic);
      scene.overview();
      await scene.refuse();
      this.busy(t('rerouting'));
    }

    const place = next.booked || next.offer;
    if (place) {
      if (!scene.has('found')) {
        if (!instant) this.busy(t('searching'));
        await scene.reach('found', t('found'), instant);
      }
      scene.showClinics([place, ...next.options], place.clinic_id);
      if (next.status !== 'booked' || !scene.active) scene.overview(!instant);
      await scene.routeTo(place.clinic_id, instant);
    }

    switch (next.status) {
      case 'offered': return next.gp_first && !this.toldFirst ? this.generalFirst() : this.offer(next.refusals.length > 0, instant);
      case 'requested': return this.waiting();
      case 'booked': return this.booked((before?.status === 'requested' || this.preparing) && !instant);
      case 'completed': return this.after(instant);
      default: return this.between(next) ? null : this.open();
    }
  }

  /** A clinic has said no and the agent is still choosing the next one. Wait for it, but not for ever. */
  between(s) {
    if (!s.refusals.length || !s.card) { this.patience = 0; return false; }
    this.patience = (this.patience || Date.now() + 25000);
    if (Date.now() > this.patience) { this.patience = 0; return false; }
    this.busy(t('rerouting'));
    this.poll(true);
    return true;
  }

  open() {
    const s = this.state;
    if (s.card_pending) return this.confirmCard();
    const last = s.messages[s.messages.length - 1];
    if (!s.messages.length) return this.askVoice();
    if (this.isSafe(s) && !s.card) return this.askCard();
    return this.askVoice(last.from === 'wusul' ? last.text : '');
  }

  // Insurance card --------------------------------------------------------------

  photoButtons(kind) {
    const sample = kind === 'card' ? t('sampleCard') : t('sampleRx');
    const real = this.engine.readsPhotos ? `<label class="go">${icon('camera')}${esc(t('photo'))}<input class="sr" type="file" accept="image/*" capture="environment" id="photo-${kind}" data-photo="${kind}"></label>` : '';
    const example = this.engine.practice ? `<button class="${real ? 'alt' : 'go'}" data-act="sample" data-id="${kind}">${icon(kind === 'card' ? 'card' : 'paper')}${esc(sample)}</button>` : '';
    return real + example;
  }

  askCard() {
    this.mount(`<div class="panel enter"><div data-head></div><p class="note">${esc(t('cardHint'))}</p>${this.photoButtons('card')}</div>`, { head: t('cardQ'), speak: [t('cardQ'), t('cardHint')] });
  }

  plastic(card, extra = '') {
    return `<div class="plastic ${extra}"><b>${esc(card.plan_name)}</b><dl><div><dt>${esc(t('network'))}</dt><dd>${esc(card.network)}</dd></div>
      <div><dt>${esc(t('copay'))}</dt><dd>AED ${esc(card.copay)}</dd></div><div><dt>${esc(t('expiry'))}</dt><dd>${esc(card.expiry.slice(5, 7))}/${esc(card.expiry.slice(0, 4))}</dd></div></dl></div>`;
  }

  /** Reads the screen out. Tapping again stops it. */
  async listen() {
    if (this.reading) return reader.stop();
    if (!await reader.say(this.speech, this.engine)) toast(t('no_speech'));
  }

  async photo(kind, blob, sample = false) {
    this.mount(`<div class="panel enter" aria-live="polite"><div class="head"><h1>${esc(t(kind === 'card' ? 'reading' : 'rxDone'))}</h1></div><div class="plastic empty scan">${icon(kind === 'card' ? 'card' : 'paper')}</div></div>`);
    const result = await this.engine[kind === 'card' ? 'card' : 'prescription'](blob, sample);
    this.sampled = result.sample;
    this.state = result.state;
    if (result.message) { toast(result.message); return kind === 'card' ? this.askCard() : this.askRx(); }
    return kind === 'card' ? this.confirmCard() : this.confirmRx();
  }

  confirmCard() {
    this.mount(`<div class="panel enter"><div data-head></div>${this.plastic(this.state.card_pending)}${this.sampled ? `<p class="small">${esc(t('sampleRead'))}</p>` : ''}
      <button class="go" data-act="card-yes">${icon('tick')}${esc(t('cardYes'))}</button><button class="alt" data-act="card-no">${esc(t('cardNo'))}</button></div>`,
    { head: t('cardRight'), speak: [t('cardRight'), this.state.card_pending.plan_name] });
  }

  async cardYes() {
    this.scene.asking(true);
    this.busy(t('coveredOk'));
    return this.follow(await this.engine.confirmCard());
  }

  // General doctor first ----------------------------------------------------------

  generalFirst() {
    this.mount(`<div class="panel enter"><div data-head></div><p class="note">${esc(t('gpWhy'))}</p><button class="go" data-act="gp-yes">${esc(t('gpYes'))}</button>
      <button class="alt" data-act="letter">${icon('paper')}${esc(t('letter'))}</button></div>`, { head: t('gpQ'), speak: [t('gpQ'), t('gpWhy')] });
  }

  // The offer ----------------------------------------------------------------------

  offer(isNew, instant) {
    const s = this.state, o = s.offer, mine = t('reads')[s.language];
    const others = s.options.filter(x => x.id !== o.id && !['refused', 'cancelled'].includes(x.status));
    const money = o.copay + o.fare;
    const good = (ok, yes, no, art) => `<span class="${ok ? '' : 'no'}">${icon(ok ? 'tick' : art)}${esc(ok ? yes : no)}</span>`;
    const head = isNew ? t('foundNew') : t('foundQ');
    this.mount(`<div class="panel"><div data-head></div>
      <article class="ticket ${instant ? '' : 'slide'}"><div class="body">${this.invented()}<div class="when"><b>${esc(o.slot.slice(11, 16))}</b><span>${esc(dayWord(o.slot, s.now))}</span></div>
      <p class="where">${esc(o.clinic)}<small>${esc(o.area)}</small></p>
      <div class="sums"><div><small>${esc(t('total'))}</small><b>AED ${money}</b><small>${esc(t('split', { a: o.copay, b: o.fare }))}</small></div><div><small>${esc(t('away'))}</small><b>${esc(t('min', { n: o.travel_min }))}</b></div></div></div>
      <div class="stub">${good(!o.cost.lost_pay, t('payOk'), t('payNo'), 'clock')}${good(o.speaks_language, t('speaks', { l: mine }), t('speaksNo', { l: mine }), 'chat')}</div></article>
      <button class="go" data-act="book" data-id="${o.id}">${icon('tick')}${esc(t('yesBook'))}</button>
      <div class="pair" ${others.length ? '' : 'style="grid-template-columns:1fr"'}><button class="alt" data-act="other" data-id="${o.id}">${esc(t('noOther'))}</button>
      ${others.length ? `<button class="alt" data-act="more" aria-expanded="false">${esc(t('more', { n: others.length }))}</button>` : ''}</div>
      <div id="others" hidden>${others.map(x => `<button class="slim" data-act="choose" data-id="${x.id}" style="margin-top:8px"><b>${esc(x.slot.slice(11, 16))}</b><span>${esc(x.clinic)}<small>${esc(dayWord(x.slot, s.now))}, ${esc(t('min', { n: x.travel_min }))}</small></span><em>AED ${x.copay + x.fare}</em></button>`).join('')}</div></div>`,
    { head, speak: [head, o.clinic, dayWord(o.slot, s.now, true), ...clockParts(o.slot.slice(11, 16)), t('total'), moneyPart(money), t(o.cost.lost_pay ? 'payNo' : 'payOk')] });
    this.scene.overview();
  }

  /** Practice only, on every ticket, so a picture of one screen still says the clinic is not real. */
  invented = () => (this.engine.practice ? `<p class="made-up">${esc(t('invented'))}</p>` : '');

  more(button) {
    const box = $('#others');
    box.hidden = !box.hidden;
    button.setAttribute('aria-expanded', !box.hidden);
    button.textContent = box.hidden ? t('more', { n: box.children.length }) : t('less');
    if (!box.hidden) box.scrollIntoView({ block: 'end', behavior: 'smooth' });
  }

  async book(id) {
    this.scene.asking(true);
    this.busy(t('asking', { c: this.state.offer.clinic }), t('askingHint'));
    return this.follow(await this.engine.approve(id));
  }

  waiting() {
    const s = this.state;
    this.scene.asking(true);
    this.scene.overview();
    this.busy(t('asking', { c: s.offer.clinic }), t('askingHint'));
    this.poll();
  }

  poll(again = false) {
    clearTimeout(this.timer);
    this.timer = setTimeout(async () => {
      if (!this.active) return;
      try {
        const next = await this.engine.poll();
        if (next && this.stamp(next) !== this.stamp(this.state)) { this.patience = next.status === 'open' ? this.patience : 0; return this.follow(next); }
        this.lost = false;
        if (again && Date.now() > this.patience) return this.follow(next);
      } catch { if (!this.lost) toast(t('offline')); this.lost = true; }
      this.poll(again);
    }, this.engine.name === 'practice' ? 500 : 2000);
  }

  // Booked ---------------------------------------------------------------------------

  async booked(fresh) {
    const s = this.state, pack = s.visit_pack;
    this.scene.book();
    if (fresh) navigator.vibrate?.([40, 50, 90]);
    this.preparing = !pack || !s.leave_request;
    if (this.preparing) { this.busy(t('bookedQ')); return this.poll(); } // the agent is still writing the visit details
    const row = (act, art, label) => `<button data-act="${act}">${icon(art)}${esc(label)}${icon('chev').replace('icon', 'icon chev')}</button>`;
    this.mount(`<div class="panel ${fresh ? 'enter' : ''}"><div data-head></div>${this.invented()}
      <div class="leave-by"><span>${esc(t('leaveBy'))}</span><b>${esc(pack.leave_by.slice(11, 16))}</b><span>${esc(dayWord(pack.leave_by, s.now))}, <bdi>${esc(pack.clinic)}</bdi><br>${esc(t('seenAt', { t: pack.slot.slice(11, 16) }))}</span></div>
      <div class="rows">${row('bring', 'bag', t('bring'))}${row('reception', 'chat', t('reception'))}${row('leave', 'paper', t('leave'))}${row('worse', 'worse', t('worse'))}</div>
      <button class="go" data-act="seen">${icon('tick')}${esc(t('wasSeen'))}</button></div>`,
    { head: t('bookedQ'), speak: [t('bookedQ'), t('leaveBy'), dayWord(pack.leave_by, s.now, true), ...clockParts(pack.leave_by.slice(11, 16)), pack.clinic] });
    this.scene.closeUp();
  }

  bring() {
    const b = this.state.booked, items = [['card', t('bring1')], ['id', t('bring2')], ['coins', t('bring3', { n: b.copay + b.fare })]];
    this.sheet.open(`${sheetHead(t('bring'))}<ul class="bring">${items.map(([art, label]) => `<li>${icon(art)}${esc(label)}</li>`).join('')}</ul>`);
  }

  reception(at = 0) {
    const all = this.state.visit_pack.phrases, phrase = all[at], next = (at + 1) % all.length;
    this.sheet.open(`<div class="head"><p class="own" style="flex:1">${esc(t('showThis'))}</p><button class="round" data-close aria-label="${esc(t('close'))}">${icon('cross')}</button></div>
      <p class="say" lang="en">${esc(phrase.en)}</p><div style="display:grid;gap:16px">${getLang() === 'en' ? '' : `<p class="own">${esc(phrase.own)}</p>`}<button class="go" data-act="phrase" data-id="${next}">${esc(t('nextOne'))} (${at + 1}/${all.length})</button></div>`, 'sun');
  }

  leave() {
    const l = this.state.leave_request;
    this.sheet.open(`${sheetHead(t('leave'))}<div class="slip" lang="en"><b>Leave request</b><div><span>Name</span><span>${esc(l.name)}</span></div><div><span>Date</span><span>${esc(l.date.split('-').reverse().join('/'))}</span></div><div><span>Time away</span><span>${esc(l.from)} to ${esc(l.to)}</span></div></div>
      <p class="note">${icon('hide')} ${esc(t('leaveHint'))}</p><button class="go" data-act="copy">${esc(t('copy'))}</button>`);
  }

  async copy(button) {
    try { await navigator.clipboard.writeText(this.state.leave_request.text); button.textContent = t('copied'); } catch { toast(t('problem')); }
  }

  // Arrival and medicine ------------------------------------------------------------------

  async seen() {
    const state = await this.engine.complete();
    this.finished = false;
    return this.follow(state);
  }

  async after(instant) {
    const s = this.state;
    if (s.rx_pending) return this.confirmRx();
    if (s.med_schedule) return this.medicine();
    await this.scene.fill('sun', instant ? middle() : null);
    this.ground('sun');
    this.mount(`<div class="full arrive enter"><h1 tabindex="-1">${esc(t('arrived'))}</h1><p class="big-name">${esc(s.booked.clinic)}</p><p class="note">${esc(t('arrivedHint'))}</p>
      ${clinicArt}<div class="base"><button class="go" data-act="rx">${icon('pill')}${esc(t('rx'))}</button><div class="pair"><button class="alt" data-act="worse">${icon('worse')}${esc(t('worse'))}</button><button class="alt" data-act="finish">${esc(t('finish'))}</button></div></div></div>`);
  }

  askRx() {
    this.scene.clearFlood();
    this.ground('');
    this.mount(`<div class="panel enter"><div data-head></div><p class="note">${esc(t('rxHint'))}</p>${this.photoButtons('rx')}</div>`, { head: t('rxQ'), speak: [t('rxQ'), t('rxHint')] });
    this.scene.closeUp();
  }

  often = n => (n === 1 ? t('once') : t('times', { n }));

  confirmRx() {
    const rx = this.state.rx_pending;
    this.scene.clearFlood();
    this.ground('');
    this.mount(`<div class="panel enter"><div data-head></div>${rx.medicines.map(m => `<div class="pill-row"><b>${esc(m.name)}</b><span><bdi dir="ltr" lang="en">${esc(m.dose)}, ${esc(m.instructions)}</bdi><br>${esc(this.often(m.times_per_day))}${m.days ? `, ${esc(t('days', { n: m.days }))}` : ''}</span></div>`).join('')}
      ${this.sampled ? `<p class="small">${esc(t('sampleRead'))}</p>` : ''}<button class="go" data-act="rx-yes">${icon('tick')}${esc(t('rxYes'))}</button><button class="alt" data-act="rx">${esc(t('cardNo'))}</button></div>`, { head: t('rxRight') });
    this.scene.closeUp();
  }

  medicine() {
    const plan = this.state.med_schedule, times = {};
    for (const item of plan.items) for (const time of item.times) (times[time] ??= []).push(item);
    this.scene.clearFlood();
    this.ground('');
    this.mount(`<div class="panel enter"><div data-head></div><ul class="day-line">${Object.keys(times).sort().map(time => `<li class="dose"><b>${time}</b><i></i><div>${times[time].map(m => `<p>${esc(m.name)}<small><bdi dir="ltr" lang="en">${esc(m.dose)}, ${esc(m.instructions)}</bdi></small></p>`).join('')}</div></li>`).join('')}</ul>
      <div class="pair">${plan.last_day ? `<p class="small">${esc(t('lastDay'))}<br><b style="font-size:21px">${esc(dateWord(plan.last_day))}</b></p>` : ''}${plan.follow_up_date ? `<p class="small">${esc(t('follow'))}<br><b style="font-size:21px">${esc(dateWord(plan.follow_up_date))}</b></p>` : ''}</div>
      <p class="small">${esc(t('askPharm'))}</p><button class="go" data-act="finish">${esc(t('finish'))}</button></div>`, { head: t('rxPlan') });
    this.scene.closeUp();
  }

  finish() {
    this.scene.clearFlood();
    this.ground('');
    this.mount(`<div class="panel enter"><div data-head></div><button class="go" data-act="new">${esc(t('newCase'))}</button><button class="alt" data-act="remove">${icon('bin')}${esc(t('remove'))}</button></div>`, { head: t('thanks') });
    this.scene.closeUp();
  }

  // Stopping -------------------------------------------------------------------------------

  async emergency(instant) {
    this.scene.svg.classList.add('stopped');
    this.sheet.close();
    await this.scene.fill('coral', instant ? middle() : null);
    this.ground('coral');
    this.mount(`<div class="full" role="alert"><h1>${esc(t('danger'))}</h1><a class="call" href="tel:998">${icon('phone')}${esc(t('call'))}<small>${esc(t('callHint'))}</small></a>${this.whyStopped()}
      <div class="outs">${this.state.stop?.can_correct ? `<button class="alt" data-act="meant">${icon('chat')}${esc(t('notMeant'))}</button>` : ''}<button class="alt" data-act="safe">${esc(t('safeNow'))}</button></div></div>`);
    const stop = this.state.stop;
    if (!instant) reader.say([t('danger'), t('call'), t('callHint'), ...(stop ? [t('whyStop'), t(`sign_${stop.sign}`), t('notDoctor')] : [])], this.engine); // said aloud at once, for someone who cannot read it
  }

  /** Never a stop without a reason: the worker's own words, what they can mean, and that Wusul can be wrong. */
  whyStopped() {
    const stop = this.state.stop;
    if (!stop) return '';
    const line = (label, words) => (words ? `<p class="heard"><span>${esc(label)}</span><q dir="auto">${esc(words.length > 130 ? `${words.slice(0, 127)}...` : words)}</q></p>` : '');
    return `<section class="why-stop"><h2>${esc(t('whyStop'))}</h2>${line(t('iAsked'), stop.question)}${line(t('youSaid'), stop.text)}<p class="means">${esc(t(`sign_${stop.sign}`))}</p><p class="small">${esc(t('notDoctor'))}</p></section>`;
  }

  /** "You misunderstood me": the worker explains, and both checks look again at the old and the new words together. */
  meant() {
    clearTimeout(this.timer);
    reader.stop();
    this.scene.svg.classList.remove('stopped');
    this.scene.clearFlood();
    this.ground('');
    this.worsening = this.correcting = true;
    this.askVoice(t('notMeantQ'));
  }

  /** The way out asks once more, so nobody leaves an emergency by a wrong tap. The stopped case stays with a person. */
  safe() {
    this.sheet.open(`${sheetHead(t('safeQ'))}<p>${esc(t('safeHint'))}</p>${this.callButton()}<button class="alt" data-act="safe-yes">${esc(t('safeYes'))}</button>`);
  }

  human() {
    const none = this.state.no_clinics, why = this.state.stopped, text = t(none ? 'noClinics' : why && why !== 'other' ? why : 'human', { n: 4 }), head = t(none ? 'noClinicsQ' : 'humanQ');
    this.ground('');
    this.scene.asking(false);
    this.mount(`<div class="panel enter"><div data-head></div><p class="note">${esc(text)}</p><a class="go" href="tel:998">${icon('phone')}${esc(t('call'))}</a></div>`, { head, speak: [head, text] });
  }

  // Why? --------------------------------------------------------------------------------------

  why(id) {
    const s = this.state, o = s?.booked || s?.offer;
    if (!s) return;
    if (id === 'target') id = 'found';
    const text = {
      start: () => t('whyStart'), safe: () => t('whySafe'), covered: () => t('whyCovered', { p: s.card.plan_name, n: s.card.network }),
      found: () => t('whyFound', { c: o.clinic, m: o.copay + o.fare, t: o.travel_min }), booked: () => t('whyBooked', { c: o.clinic }), visited: () => t('whyVisited'),
    }[id]();
    const first = id === 'start' ? `<p class="own" style="font-weight:700">${esc(s.messages.find(m => m.from === 'worker')?.text)}</p>` : '';
    this.sheet.open(`${sheetHead(t(id))}<p style="font-size:21px">${esc(text)}</p>${first}<button class="go" data-act="log">${icon('eye')}${esc(t('log'))}</button>`);
  }

  log() {
    this.sheet.open(`${sheetHead(t('log'))}<ol class="steps">${this.state.activity.map(a => `<li class="${/danger|blocked|failed/.test(a.result) ? 'bad' : ''}">${esc(STEPS[a.tool]?.[getLang()] || a.tool)}<small lang="en" dir="auto">${esc(a.result)}</small></li>`).join('')}</ol>`);
  }

  askRemove() {
    this.sheet.open(`${sheetHead(t('removeQ'))}<p>${esc(t('removeHint'))}</p><button class="go" data-act="remove-yes">${icon('bin')}${esc(t('removeYes'))}</button><button class="alt" data-close>${esc(t('keep'))}</button>`);
  }

  async restart(remove = true) {
    clearTimeout(this.timer);
    this.sheet.close();
    if (remove && (this.state || this.engine.me?.role)) await this.engine.remove();
    this.state = null;
    this.toldFirst = this.worsening = this.correcting = this.preparing = false;
    this.draft = {};
    this.ground('');
    this.scene.welcomed = false;
    this.scene.svg.classList.remove('is-welcome');
    this.scene.reset();
    this.welcome();
  }

  // Taps --------------------------------------------------------------------------------------

  async tap(act, id, button) {
    const actions = {
      listen: () => this.listen(), lang: () => this.lang(id),
      shift: () => { this.draft.shift = SHIFTS[id]?.slice(0, 2) || null; this.askConsent(); }, hours: () => this.askHours(), agree: () => this.agree(),
      mic: () => this.mic(), type: () => this.askType(), again: () => this.tellAgain(), calm: () => this.calm(), worse: () => this.worse(), safe: () => this.safe(), meant: () => this.meant(), 'safe-yes': () => { this.sheet.close(); reader.stop(); return this.again(); }, changed: () => this.changed(), example: () => { $('#words').value = t(id); $('#words').focus(); },
      have: () => this.askAccount(false), fresh: () => { this.draft.fresh = true; this.askName(); }, 'sign-out': async () => { await this.engine.signOut(); return this.restart(false); },
      'gp-yes': () => { this.toldFirst = true; return this.offer(this.state.refusals.length > 0, false); }, letter: async () => this.follow(await this.engine.referral()),
      sample: async () => this.photo(id, await samplePhoto(id, this.state.now), true), 'card-yes': () => this.cardYes(), 'card-no': () => this.askCard(),
      book: () => this.book(+id), more: () => this.more(button),
      other: async () => { this.busy(t('declined')); this.scene.asking(true); return this.follow(await this.engine.decline(+id)); },
      choose: async () => this.follow(await this.engine.choose(+id)),
      bring: () => this.bring(), reception: () => this.reception(), phrase: () => this.reception(+id), leave: () => this.leave(), copy: () => this.copy(button),
      seen: () => this.seen(), rx: () => this.askRx(), 'rx-yes': async () => this.follow(await this.engine.confirmPrescription()), finish: () => this.finish(),
      log: () => this.log(), new: () => this.again(), remove: () => this.askRemove(), 'remove-yes': () => this.restart(),
    };
    if (!actions[act]) return;
    const slow = ['agree', 'calm', 'safe-yes', 'letter', 'sign-out', 'book', 'other', 'choose', 'seen', 'rx-yes', 'card-yes', 'remove-yes', 'sample'].includes(act);
    if (slow && this.working) return;
    this.working = slow || this.working;
    try { await actions[act](); } catch (error) { console.error(error.message); toast(problemText(error.message)); if (error.status === 401) return this.lostSession(slow); if (this.state) this.follow(await this.engine.poll().catch(() => this.state), true); }
    if (slow) this.working = false;
  }

  /** Signed out somewhere else, or after a long time: ask to sign in again. */
  lostSession() { this.working = false; this.state = null; this.askAccount(false); }

  /** A new request keeps the language, name and shift, and asks for everything else again. */
  async again() {
    const { language, name, shift_start, shift_end } = this.state;
    this.scene.reset();
    this.placed = this.toldFirst = this.worsening = this.correcting = this.preparing = false;
    this.state = null;
    return this.follow(await this.engine.start({ consent: true, language, name, shift_start, shift_end }));
  }

  async submit(kind, form) {
    const data = Object.fromEntries(new FormData(form));
    if (kind === 'name') { if (!data.name.trim()) return; this.draft.name = data.name.trim(); return this.askShift(); }
    if (kind === 'hours') { this.draft.shift = [data.from, data.until]; return this.askConsent(); }
    if (this.working) return;
    if (kind === 'account') {
      this.working = true;
      try { await this.account(data); } catch (error) { toast(problemText(error.message)); form.pin.value = ''; form.pin.focus(); }
      this.working = false;
      return;
    }
    if (!data.words.trim()) return;
    this.working = true;
    try { await this.send(data.words.trim()); } catch (error) { console.error(error.message); toast(problemText(error.message)); this.scene.asking(false); this.review(data.words); }
    this.working = false;
  }

  async picked(input) {
    const file = input.files[0];
    if (!file) return;
    try { await this.photo(input.dataset.photo, await shrink(file)); } catch (error) { console.error(error.message); toast(problemText(error.message)); input.dataset.photo === 'card' ? this.askCard() : this.askRx(); }
  }
}

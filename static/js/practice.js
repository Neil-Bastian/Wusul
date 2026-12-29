// Practice engine: the same rules as tools.py, running inside the page with invented clinics.
// Nothing here is Claude. It exists so the journey can be tried without a server or a key.

const VISIT = 45, LOST_PAY = 60, LANGUAGE_PENALTY = 15, LEAVE_EARLY = 10;
const DOSES = { 1: ['08:00'], 2: ['08:00', '20:00'], 3: ['08:00', '14:00', '20:00'], 4: ['07:00', '12:00', '17:00', '22:00'] };
const pause = ms => new Promise(done => setTimeout(done, ms));

// UAE time, held in the UTC fields of a Date so the viewer's own time zone never matters.
const MINUTE = 60000;
const uae = () => new Date(Date.now() + 240 * MINUTE);
const stamp = date => date.toISOString().slice(0, 16);
const parse = text => new Date(`${text}:00Z`);
const dayPlus = (date, days) => new Date(date.getTime() + days * 1440 * MINUTE).toISOString().slice(0, 10);

function visitWindow(slot, travel) {
  const start = parse(slot).getTime();
  return [new Date(start - (travel + LEAVE_EARLY) * MINUTE), new Date(start + (VISIT + travel) * MINUTE)];
}

function lostPay(from, until, slot, travel) {
  if (!from || !until) return 0;
  const [leave, back] = visitWindow(slot, travel);
  for (let day = -1; day <= 1; day++) {
    const date = dayPlus(leave, day);
    const on = parse(`${date}T${from}`);
    const off = parse(`${until <= from ? dayPlus(on, 1) : date}T${until}`);
    if (leave < off && on < back) return LOST_PAY;
  }
  return 0;
}

// The same word list check as the server.
const MARKS = /[\u0610-\u061a\u0640\u064b-\u065f\u0670\u06d6-\u06ed\u093c\u200b-\u200f'\u2019`]/g;
const LETTERS = { 'ي': 'ی', 'ى': 'ی', 'ك': 'ک', 'ه': 'ہ', 'ة': 'ہ', 'ۃ': 'ہ', 'ھ': 'ہ', 'ں': 'ن', 'ء': '', '\u0901': '\u0902' };
const SAME = { 'नहीं': 'नही' };
for (const w of ['nahin', 'nahen', 'nahe', 'nhi', 'nhin', 'nai', 'nhai']) SAME[w] = 'nahi';
const normalise = text => text.normalize('NFKD').toLowerCase().replace(MARKS, '')
  .replace(/./gu, c => LETTERS[c] ?? c).replace(/[\p{P}\p{S}\p{C}\p{Z}]/gu, ' ')
  .replace(/([a-z])\1+/g, '$1').split(/\s+/).filter(Boolean).map(w => SAME[w] ?? w);

/** What kind of doctor the worker named, never what may be wrong. The same rule as tools.asked_kind. */
function askedKind(text, list) {
  const words = normalise(text);
  for (const kind of ['specialist', 'dental']) {
    for (const term of list[kind].map(normalise)) {
      if (words.some((w, i) => w === term[0] && term.every(x => words.slice(i, i + term.length + (term.length > 1)).includes(x)))) return kind;
    }
  }
  return null;
}

/** Too little to act on, so one question comes first. The same rule as tools.unclear. */
function unclear(text, list) {
  const said = normalise(text), filler = new Set(list.filler.map(w => normalise(w).join(' ')));
  if (list.unclear.some(v => ` ${said.join(' ')} `.includes(` ${normalise(v).join(' ')} `))) return true;
  return said.filter(w => !filler.has(w)).length <= 2 && !askedKind(text, list);
}

const QUESTIONS = { en: 'What hurts, and since when?', hi: 'क्या तकलीफ़ है, और कब से?', ur: 'کیا تکلیف ہے، اور کب سے؟' };
const CLINIC_NOS = 4;

function danger(text, flags) {
  const words = normalise(text);
  for (const [category, languages] of Object.entries(flags.categories)) {
    for (const entry of Object.values(languages).flat()) {
      const groups = (Array.isArray(entry) ? entry : [entry]).map(g => g.split('|').map(normalise));
      const spots = groups.map(group => group.flatMap(term => words.flatMap((_, i) =>
        (term.length && term.every((w, k) => words[i + k] === w) ? [[i, i + term.length - 1]] : []))));
      if (spots.some(s => !s.length)) continue;
      const close = (chosen, rest) => {
        if (!rest.length) {
          const size = Math.max(...chosen.map(([a, b]) => b - a + 1));
          return Math.max(...chosen.map(c => c[1])) - Math.min(...chosen.map(c => c[0])) < Math.max(flags.window, size);
        }
        return rest[0].some(spot => close([...chosen, spot], rest.slice(1)));
      };
      if (close([], spots)) return category;
    }
  }
  return null;
}

export class PracticeEngine {
  name = 'practice';
  practice = true;
  hears = false;
  readsPhotos = false;
  config = { ai: 'demo', voice: 'browser' };

  async open() {
    this.clinicList = WUSUL_DATA.clinics; // put into the page by build_page.py
    this.flags = WUSUL_DATA.red_flags;
    this.kinds = WUSUL_DATA.visit_words;
    this.me = { role: 'worker', guest: true, practice: true, auto: true };
    this.auto = true;
    this.nextId = 1;
    this.case = null;
    try { Object.assign(this, JSON.parse(localStorage.getItem('wusul.practice') || '{}')); } catch { /* start clean */ }
    if (this.case?.status === 'requested') this.askClinic();
    return this;
  }

  save() {
    try { localStorage.setItem('wusul.practice', JSON.stringify({ case: this.case, auto: this.auto, nextId: this.nextId })); } catch { /* private window */ }
  }

  log(tool, result, ranking) {
    this.case.activity.push({ id: this.case.activity.length + 1, tool, result, at: stamp(uae()).slice(11) });
    if (tool === 'safety_check') return result.startsWith('danger') ? null : this.step('ai', 'safety', { verdict: result });
    if (['get_case', 'search_clinics', 'make_offer'].includes(tool)) this.step('ai', 'choose', { tool });
    this.step('code', 'result', { tool, text: ranking ? '' : result, ranking });
  }
  step(by, kind, data = {}) { this.case.trace.push({ id: this.case.trace.length + 1, at: stamp(uae()).slice(11), by, kind, data }); }
  say(from, text) { this.case.messages.push({ id: this.case.messages.length + 1, from, text }); }

  state() {
    this.save();
    if (!this.case) return null;
    const c = this.case;
    const offers = c.offers;
    const pick = id => offers.find(o => o.id === id) || null;
    return structuredClone({ ...c, offers: undefined, offer: offers.find(o => o.status === 'requested') || pick(c.shown), booked: pick(c.bookedId), options: c.options.map(pick), now: `${stamp(uae())}:00` });
  }

  async start(fields) {
    this.case = {
      ...fields, status: 'open', escalated: false, emergency: false, card: null, card_pending: null, rx_pending: null, rx: null,
      visit_kind: 'general', gp_first: false, no_clinics: false, refusals: [], offers: [], options: [], shown: null, bookedId: null, requests: 0, question: null, stopped: null, visit_pack: null, leave_request: null,
      med_schedule: null, messages: [], activity: [], trace: [],
    };
    return this.state();
  }

  async resume() { return this.state(); }
  async poll() { return this.state(); }

  async message(text) {
    const c = this.case;
    this.say('worker', text);
    this.step('worker', 'said', { text });
    await pause(900);
    const found = danger(text, this.flags);
    this.step('code', 'words', { sign: found });
    if (found) {
      this.log('safety_check', 'danger: stopped');
      const self = found === 'self_harm';
      Object.assign(c, { escalated: true, emergency: true, status: 'escalated', shown: null, options: [], stop: { sign: found, by: 'words', text: self ? null : text, question: self ? null : c.question, can_correct: !self && (c.corrected || 0) < 2 } });
      this.log('escalate_to_human', `Emergency words: ${found}`);
      this.say('wusul', this.flags.message[c.language]);
      return this.state();
    }
    if (!c.question && unclear(text, this.kinds)) { // ask once only
      this.log('safety_check', 'unclear');
      c.question = QUESTIONS[c.language];
      this.say('wusul', c.question);
      return this.state();
    }
    c.question = null;
    this.log('safety_check', 'ok');
    const kind = askedKind(text, this.kinds);
    if (kind && c.status === 'open') c.visit_kind = kind;
    if (c.card && c.status === 'open') this.search();
    return this.state();
  }

  async correct(text) {
    const { language, name, shift_start, shift_end, consent, card, visit_kind, corrected } = this.case;
    await this.start({ consent, language, name, shift_start, shift_end });
    Object.assign(this.case, { card, visit_kind, corrected: (corrected || 0) + 1, question: '?' });
    return this.message(text);
  }

  async card() {
    await pause(1500);
    this.case.card_pending = { plan_name: 'Sandline Basic', network: 'SandNet', copay: 15, expiry: '2028-12-31', problem: null };
    this.step('ai', 'read', { what: 'card', text: 'Sandline Basic, SandNet' });
    return { state: this.state(), sample: true };
  }

  async confirmCard() {
    const { problem, ...card } = this.case.card_pending;
    Object.assign(this.case, { card, card_pending: null });
    if (this.case.messages.length) { await pause(500); this.search(); }
    return this.state();
  }

  rank() {
    const c = this.case, now = uae();
    const out = new Set(c.refusals.filter(r => r.reply !== 'time_gone').map(r => r.clinic_id));
    const slotsGone = new Set(c.refusals.filter(r => r.reply === 'time_gone').map(r => `${r.clinic_id}|${r.slot}`));
    const saidNo = new Set(c.refusals.map(r => r.clinic_id));
    const service = c.visit_kind === 'dental' ? 'dental' : 'general';
    const best = [];
    for (const clinic of this.clinicList) {
      if (!clinic.networks.includes(c.card.network) || !clinic.services.includes(service) || out.has(clinic.id)) continue;
      const choices = clinic.slots.map(s => `${dayPlus(now, s.day)}T${s.time}`)
        .filter(slot => !slotsGone.has(`${clinic.id}|${slot}`) && visitWindow(slot, clinic.travel_min)[0] > now)
        .map(slot => {
          const speaks = clinic.languages.includes(c.language);
          const cost = { copay: clinic.copay, fare: clinic.fare, lost_pay: lostPay(c.shift_start, c.shift_end, slot, clinic.travel_min), language_penalty: speaks ? 0 : LANGUAGE_PENALTY, travel_penalty: 0.2 * clinic.travel_min };
          cost.score = Object.values(cost).reduce((a, b) => a + b, 0);
          return { clinic_id: clinic.id, clinic: clinic.name, area: clinic.area, slot, travel_min: clinic.travel_min, copay: clinic.copay, fare: clinic.fare, speaks_language: speaks, cost };
        })
        .sort((a, b) => a.cost.score - b.cost.score || a.slot.localeCompare(b.slot));
      if (choices.length) best.push(choices[0]);
    }
    // A clinic that has just said no goes behind the others, so the worker is not refused twice by the same place.
    return best.sort((a, b) => saidNo.has(a.clinic_id) - saidNo.has(b.clinic_id) || a.cost.score - b.cost.score || a.slot.localeCompare(b.slot)).slice(0, 3);
  }

  search() {
    const c = this.case;
    this.log('get_case', `${c.card.plan_name}, ${c.refusals.length} refusal${c.refusals.length === 1 ? '' : 's'}`);
    const offers = this.rank().map(o => ({ ...o, id: this.nextId++, status: 'found' }));
    c.gp_first = c.visit_kind === 'specialist';
    this.log('search_clinics', (c.gp_first ? 'general doctor first. ' : '') + (offers.map(o => `${o.clinic} ${o.slot.slice(11)}`).join('; ') || 'nothing left, sent to a person'),
      offers.map(o => ({ clinic: o.clinic, time: o.slot.replace('T', ' '), score: +o.cost.score.toFixed(1), pay: o.copay + o.fare, minutes: o.travel_min, lost_pay: o.cost.lost_pay > 0, speaks: o.speaks_language })));
    if (!offers.length) { Object.assign(c, { escalated: true, status: 'escalated', stopped: 'none_left', options: [] }); return; }
    c.offers.push(...offers);
    c.options = offers.map(o => o.id);
    this.offer(offers[0].id);
  }

  offer(id) {
    const c = this.case;
    for (const o of c.offers) if (o.status === 'shown') o.status = 'found';
    const offer = c.offers.find(o => o.id === id);
    offer.status = 'shown';
    Object.assign(c, { shown: id, status: 'offered' });
    this.log('make_offer', `offer shown: ${offer.clinic} ${offer.slot.replace('T', ' ')}`);
  }

  async referral() {
    Object.assign(this.case, { escalated: true, status: 'escalated', stopped: 'has_letter', shown: null, options: [] });
    this.log('escalate_to_human', 'Has a referral letter');
    return this.state();
  }

  async choose(id) { this.offer(id); return this.state(); }

  async approve(id) {
    const c = this.case, offer = c.offers.find(o => o.id === id);
    if (c.shown !== id || offer.status !== 'shown') throw new Error('Only the offer on screen can be approved');
    await pause(350);
    offer.status = 'requested';
    this.step('worker', 'yes', { text: `${offer.clinic} ${offer.slot.replace('T', ' ')}` });
    Object.assign(c, { status: 'requested', requests: c.requests + 1 });
    this.log('request_booking', `request sent: ${offer.clinic} ${offer.slot.replace('T', ' ')}`);
    this.askClinic();
    return this.state();
  }

  async decline(id) {
    const c = this.case, offer = c.offers.find(o => o.id === id);
    offer.status = 'refused';
    c.refusals.push({ clinic_id: offer.clinic_id, clinic: offer.clinic, slot: offer.slot, reply: 'declined' });
    Object.assign(c, { shown: null, status: 'open' });
    await pause(400);
    this.search();
    return this.state();
  }

  // The invented clinic -----------------------------------------------------

  askClinic() {
    const mine = this.case;
    const answer = () => {
      if (Date.now() - (this.deskAt || 0) < 3000) return setTimeout(answer, 1000); // someone is at the clinic desk, so they answer
      if (!this.auto || this.case !== mine || mine.status !== 'requested') return;
      const open = mine.offers.find(o => o.status === 'requested');
      this.reply(open.id, mine.requests <= 1 ? 'time_gone' : 'accept');
    };
    setTimeout(answer, 2400);
  }

  requests() {
    this.deskAt = Date.now();
    const c = this.case;
    const list = !c ? [] : c.offers.filter(o => o.status === 'requested').map(o => ({
      offer_id: o.id, clinic: o.clinic, area: o.area, slot: o.slot, worker_name: c.name, language: c.language, plan_name: c.card.plan_name, network: c.card.network, copay: o.copay,
    }));
    return Promise.resolve({ auto: this.auto, requests: list });
  }

  async reply(id, answer) {
    const c = this.case, offer = c?.offers.find(o => o.id === id);
    if (offer?.status !== 'requested') return this.requests();
    this.step('clinic', 'clinic', { reply: answer, text: `${offer.clinic} ${offer.slot.replace('T', ' ')}` });
    if (answer === 'accept') {
      offer.status = 'accepted';
      Object.assign(c, { status: 'booked', bookedId: id });
      this.pack(offer);
    } else {
      offer.status = 'refused';
      c.refusals.push({ clinic_id: offer.clinic_id, clinic: offer.clinic, slot: offer.slot, reply: answer });
      Object.assign(c, { shown: null, status: 'open' });
      if (c.refusals.filter(r => r.reply !== 'declined').length >= CLINIC_NOS) {
        Object.assign(c, { escalated: true, status: 'escalated', stopped: 'clinics_no', options: [] });
        this.log('escalate_to_human', `Clinics said no ${CLINIC_NOS} times`);
      } else this.search();
    }
    this.save();
    return this.requests();
  }

  async setAuto(on) { this.auto = this.me.auto = on; this.save(); if (on && this.case?.status === 'requested') this.askClinic(); return { auto: on }; }

  pack(offer) {
    const c = this.case;
    const [out, back] = visitWindow(offer.slot, offer.travel_min);
    const time = offer.slot.slice(11);
    const names = { en: 'English', hi: 'Hindi', ur: 'Urdu' };
    const own = {
      en: [`Hello, I have a booking at ${time}. My name is ${c.name}.`, 'Here is my insurance card.', 'Please speak slowly. My language is English.'],
      hi: [`नमस्ते, मेरी ${time} बजे की बुकिंग है। मेरा नाम ${c.name} है।`, 'यह मेरा बीमा कार्ड है।', 'कृपया धीरे बोलिए। मेरी भाषा हिंदी है।'],
      ur: [`السلام علیکم، میری ${time} بجے کی بکنگ ہے۔ میرا نام ${c.name} ہے۔`, 'یہ میرا انشورنس کارڈ ہے۔', 'براہ کرم آہستہ بولیں۔ میری زبان اردو ہے۔'],
    };
    const english = [...own.en]; english[2] = `Please speak slowly. My language is ${names[c.language]}.`;
    c.visit_pack = { clinic: offer.clinic, area: offer.area, slot: offer.slot, leave_by: stamp(out), phrases: own[c.language].map((text, i) => ({ own: text, en: english[i] })) };
    this.log('make_visit_pack', `leave by ${stamp(out).replace('T', ' ')}`);
    c.leave_request = { name: c.name, date: stamp(out).slice(0, 10), from: stamp(out).slice(11), to: stamp(back).slice(11) };
    c.leave_request.text = `Leave request\nName: ${c.name}\nDate: ${c.leave_request.date}\nTime away: ${c.leave_request.from} to ${c.leave_request.to}`;
    this.log('draft_leave_request', `${c.leave_request.date}, ${c.leave_request.from} to ${c.leave_request.to}`);
  }

  // After the visit ---------------------------------------------------------

  async complete() { this.case.status = 'completed'; return this.state(); }

  async prescription() {
    await pause(1500);
    this.case.rx_pending = {
      medicines: [
        { name: 'Samplomed 500', dose: '500 mg', times_per_day: 2, instructions: 'after food', days: 5 },
        { name: 'Demovit', dose: '1 tablet', times_per_day: 1, instructions: 'in the morning', days: 10 }],
      follow_up_date: dayPlus(uae(), 7), unreadable: false,
    };
    this.step('ai', 'read', { what: 'rx', text: 'Samplomed 500, Demovit' });
    return { state: this.state(), sample: true };
  }

  async confirmPrescription() {
    const c = this.case, rx = c.rx_pending;
    c.rx_pending = null;
    c.med_schedule = {
      items: rx.medicines.map(m => ({ name: m.name, dose: m.dose, times: DOSES[m.times_per_day], instructions: m.instructions, days: m.days })),
      last_day: dayPlus(uae(), Math.max(...rx.medicines.map(m => m.days)) - 1), follow_up_date: rx.follow_up_date,
    };
    this.log('make_med_schedule', `${rx.medicines.length} medicines`);
    return this.state();
  }

  async remove() { this.case = null; this.save(); }

  /** Finished months only, like the server. A running month would move just after a worker took leave. */
  async totals() { return (await this.history()).at(-1); }
  async history() {
    const past = [18, 21, 19, 26, 24, 31, 28, 35, 33, 38, 36, 41];
    const now = uae();
    return past.map((completed_visits, i) => ({ month: new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 12 + i, 1)).toISOString().slice(0, 7), completed_visits, workers_covered: 180 }));
  }
}

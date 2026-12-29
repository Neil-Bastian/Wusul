// The clinic's departures board and the employer's single number.

import { $, dayWord, esc, icon } from './ui.js';

const LANGUAGE = { en: 'English', hi: 'Hindi', ur: 'Urdu' };
const nowUae = () => new Date(Date.now() + 144e5).toISOString().slice(0, 16);

export class Clinic {
  constructor(app) { Object.assign(this, app); }

  async show() {
    this.active = true;
    this.main.innerHTML = `<div class="full board"><div class="title"><h1>Requests</h1><b id="clock"></b></div>${this.engine.practice ? '<p class="note">Practice: invented clinics and requests</p>' : ''}<div id="rows" aria-live="polite"></div></div>`;
    this.seen = new Map();
    await this.refresh();
  }

  hide() { this.active = false; clearTimeout(this.timer); }

  async refresh() {
    clearTimeout(this.timer);
    if (!this.active) return;
    try { this.draw((await this.engine.requests()).requests); } catch { $('#clock').textContent = 'Reconnecting'; }
    this.timer = setTimeout(() => this.refresh(), this.engine.name === 'practice' ? 700 : 2000);
  }

  draw(requests) {
    if (!this.active) return;
    $('#clock').textContent = nowUae().slice(11);
    const rows = $('#rows'), ids = new Set(requests.map(r => r.offer_id));
    for (const [id, row] of this.seen) if (!ids.has(id)) { row.classList.add('left'); setTimeout(() => row.remove(), 360); this.seen.delete(id); }
    for (const r of requests) {
      if (this.seen.has(r.offer_id)) continue;
      const row = document.createElement('article');
      row.className = 'flight';
      row.innerHTML = `<div class="t"><b>${esc(r.slot.slice(11, 16))}</b><span>${esc(dayWord(r.slot, nowUae()))}</span></div>
        <div class="w"><b>${esc(r.worker_name)}</b><span>Speaks ${LANGUAGE[r.language]}</span><span>${esc(r.plan_name)}, pays AED&nbsp;${esc(r.copay)}</span><span>For ${esc(r.clinic)}, ${esc(r.area)}</span></div>
        <div class="answers"><button data-reply="accept" data-id="${r.offer_id}">Accept</button><button data-reply="time_gone" data-id="${r.offer_id}">Time gone</button><button data-reply="plan_not_accepted" data-id="${r.offer_id}">Plan not accepted</button></div>`;
      rows.append(row);
      this.seen.set(r.offer_id, row);
    }
    const empty = $('.quiet-board', rows);
    if (!requests.length && !empty) rows.insertAdjacentHTML('beforeend', '<div class="quiet-board"><b>No one is waiting</b><span class="note">New requests slide in here by themselves.</span></div>');
    if (requests.length) empty?.remove();
  }

  async reply(button) {
    const row = button.closest('.flight');
    row.querySelectorAll('button').forEach(b => { b.disabled = true; });
    try { this.draw((await this.engine.reply(+button.dataset.id, button.dataset.reply)).requests); } catch { row.querySelectorAll('button').forEach(b => { b.disabled = false; }); }
  }
}

export class Employer {
  constructor(app) { Object.assign(this, app); }

  async show() {
    this.active = true;
    document.body.classList.add('on-sun');
    this.flood.dataset.colour = 'sun';
    this.flood.classList.add('on');
    const [now, year] = await Promise.all([this.engine.totals(), this.engine.history()]);
    if (!this.active) return;
    const month = new Intl.DateTimeFormat('en-GB', { month: 'long', timeZone: 'UTC' }).format(new Date(`${now.month}-01T00:00:00Z`));
    const [y, m] = nowUae().split('-').map(Number), name = (at, extra) => new Intl.DateTimeFormat('en-GB', { month: 'long', timeZone: 'UTC', ...extra }).format(new Date(Date.UTC(y, at, 1)));
    const few = typeof now.completed_visits !== 'number';
    this.year = year;
    this.main.innerHTML = `<div class="full boss"><p class="huge ${few ? 'words' : ''}">${esc(now.completed_visits)}</p>
      <h1 class="what">clinic visits completed in ${month}, by a team of ${esc(now.workers_covered)} covered workers</h1><svg class="year" role="img" aria-label="Completed visits for each of the last 12 months"></svg><p class="note wait-month">${icon('clock')}<span>${name(m - 1)} appears on ${name(m, { day: 'numeric' })}. The running month is never shown, so this number does not move when someone takes time off.</span></p>
      <p class="small">${this.engine.practice ? 'Sample data. ' : ''}Months with fewer than 10 visits are never shown.</p>
      <section class="never"><h2>You will never see</h2><ul>${['Who went', 'Which clinic', 'What was wrong', 'What medicine', 'What they told Wusul'].map(x => `<li>${icon('hide')}${x}</li>`).join('')}</ul></section></div>`;
    this.draw();
    this.watch = new ResizeObserver(() => this.draw());
    this.watch.observe($('.year'));
  }

  draw() {
    const svg = $('.year', this.main), w = svg?.clientWidth;
    if (!w || w === this.width) return;
    this.width = w;
    const h = 148, pad = 20, values = this.year.map(m => (typeof m.completed_visits === 'number' ? m.completed_visits : 0));
    const most = Math.max(...values, 1);
    const at = values.map((v, i) => [pad + (i * (w - pad * 2)) / (values.length - 1), 104 - (v / most) * 74]);
    const letters = this.year.map(m => new Intl.DateTimeFormat('en-GB', { month: 'narrow', timeZone: 'UTC' }).format(new Date(`${m.month}-01T00:00:00Z`)));
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    svg.style.height = `${h}px`;
    svg.innerHTML = `<path d="M${at.map(p => p.join(' ')).join('L')}" fill="none" stroke="#042427" stroke-width="13" stroke-linejoin="round" stroke-linecap="round"/>
      ${at.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="${i === at.length - 1 ? 13 : 5}" fill="${i === at.length - 1 ? '#fff9ec' : '#ffc22e'}" ${i === at.length - 1 ? 'stroke="#042427" stroke-width="6"' : ''}/>
      <text x="${p[0]}" y="${h - 6}">${letters[i]}</text>`).join('')}<text x="${at[0][0] + 2}" y="${at[0][1] - 16}">${values[0]}</text>`;
  }

  hide() { this.active = false; this.width = 0; this.watch?.disconnect(); document.body.classList.remove('on-sun'); this.flood.classList.remove('on'); }
}

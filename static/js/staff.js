// Sign in for clinics, employers and the admin, and the admin's own page. English only.

import { $, esc, icon, toast } from './ui.js';

const PROBLEMS = {
  bad_login: 'That username or password is not right.', locked: 'Too many tries. Please wait a few minutes.', taken: 'That username is already used.',
  bad_username: 'Use 3 to 30 letters or numbers, with no spaces.', weak_password: 'Use at least 10 characters for the password.',
  bad_invite: 'That code is wrong, already used or too old. Ask for a new one.', no_admin: 'No admin password is set yet. See DEPLOY.md.',
  pick_clinic: 'Choose which clinic this code is for.', sign_in: 'Please sign in again.', not_allowed: 'This page is not for your account.',
};
export const say = error => toast(PROBLEMS[error.message] || 'That did not work. Please try again.');

const TITLES = { clinic: 'Clinic desk', employer: 'Employer', admin: 'Admin' };

export class Gate {
  constructor(app) { Object.assign(this, app); }

  /** done runs after someone is signed in. */
  show(role, done) {
    Object.assign(this, { role, done });
    this.draw(false);
  }

  draw(joining) {
    this.joining = joining;
    const box = (id, label, extra) => `<label class="lined">${label}<input class="field mid" id="${id}" name="${id}" required autocapitalize="none" spellcheck="false" ${extra}></label>`;
    this.main.innerHTML = `<form class="full gatehouse" data-gate="1"><h1 tabindex="-1">${TITLES[this.role]}</h1>
      ${joining ? box('invite', 'Invite code', 'autocomplete="one-time-code" maxlength="14"') : ''}
      ${this.role === 'admin' ? '' : box('username', 'Username', 'autocomplete="username" maxlength="30"')}
      ${box('secret', 'Password', `type="password" autocomplete="${joining ? 'new-password' : 'current-password'}" maxlength="200"`)}
      <button class="go">${joining ? 'Join' : 'Sign in'}</button>
      ${this.role === 'admin' ? '' : `<button type="button" class="alt" data-gate-act="switch">${joining ? 'I already have an account' : 'I have an invite code'}</button>`}</form>`;
  }

  async submit(form) {
    const { username = '', secret, invite } = Object.fromEntries(new FormData(form));
    try {
      if (this.joining) await this.engine.join({ username, secret, invite });
      else await this.engine.signIn(username, secret);
      this.done();
    } catch (error) { say(error); form.secret.value = ''; }
  }
}

const LANGUAGES = { en: 'English', hi: 'Hindi', ur: 'Urdu' };

export class Admin {
  constructor(app) { Object.assign(this, app); }

  async show() { this.active = true; this.code = null; this.data = await this.engine.overview(); this.draw(); }
  hide() { this.active = false; }

  draw() {
    const d = this.data;
    const clinicPick = `${d.practice ? '<option value="">All practice clinics</option>' : ''}${d.clinics.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}`;
    const field = (id, label, extra) => `<label>${label}<input id="${id}" name="${id}" required ${extra}></label>`;
    const ticks = (id, label, options) => `<fieldset class="ticks"><legend>${label}</legend><div>${Object.entries(options).map(([v, words]) => `<label><input type="checkbox" name="${id}" value="${v}" checked>${words}</label>`).join('')}</div></fieldset>`;
    this.main.innerHTML = `<div class="full keeper"><h1 tabindex="-1">Admin</h1>
      <section><h2>Waiting for a person</h2>${d.waiting.length ? `<ul class="wait-list">${d.waiting.map(w => `<li><b>${esc(w.case)}</b><span>${esc(w.reason)}</span><span>${esc((w.at || '').replace('T', ' '))}</span></li>`).join('')}</ul>` : '<p class="note">No one is waiting.</p>'}</section>
      <section><h2>Invite someone</h2>${this.code ? `<p class="code" id="code">${esc(this.code.code)}</p><p class="note">For one ${esc(this.code.role)} account. It works once, for ${esc(this.code.days)} days, and is not shown again.</p>` : ''}
        <div class="grid"><label>Clinic<select id="invite-clinic">${clinicPick || '<option value="none">Add a clinic first</option>'}</select></label></div>
        <div class="grid"><button class="go" data-admin="clinic">Make a clinic code</button><button class="go" data-admin="employer">Make an employer code</button></div></section>
      <section><h2>Clinics</h2>${d.practice ? `<p class="note">Practice mode uses ${esc(d.invented)} invented clinics. Clinics added here are used only when Practice mode is off.</p>` : ''}
        ${d.clinics.length ? `<ul class="wait-list">${d.clinics.map(c => `<li><b>${esc(c.times.length)} times</b><span>${esc(c.name)}, ${esc(c.area)}<br><small>${esc(c.networks.join(', '))}</small></span><button class="alt" data-admin="drop" data-id="${esc(c.id)}">${icon('bin')}Remove</button></li>`).join('')}</ul>` : '<p class="note">No clinics have been added yet.</p>'}
        <form class="keeper-form" data-admin-form="1"><div class="grid">${field('name', 'Clinic name', 'maxlength="60"')}${field('area', 'Area', 'maxlength="40"')}${field('networks', 'Insurance networks, with commas', '')}${field('times', 'Daily times, with commas', 'placeholder="08:30, 17:30"')}
          ${field('copay', 'Copay in AED', 'type="number" min="0" max="1000"')}${field('fare', 'Travel fare in AED', 'type="number" min="0" max="500"')}${field('travel_min', 'Travel in minutes', 'type="number" min="1" max="240"')}
          ${ticks('languages', 'Languages', LANGUAGES)}${ticks('services', 'Services', { general: 'General doctor', dental: 'Dentist' })}</div><br><button class="go">Add clinic</button></form></section>
      <section><h2>Today</h2><p class="note">${esc(d.ai_calls_today)} of ${esc(d.ai_limit)} AI calls used. ${d.ai === 'demo' ? 'Replies are scripted because no Claude key is set.' : 'Live Claude is on.'}</p></section></div>`;
  }

  async act(button) {
    const kind = button.dataset.admin;
    try {
      if (kind === 'drop') this.data = await this.engine.dropClinic(button.dataset.id);
      else {
        const clinic = $('#invite-clinic').value;
        this.code = { ...(await this.engine.invite(kind, kind === 'clinic' ? clinic || null : null)), role: kind };
      }
      this.draw();
      if (kind !== 'drop') $('#code').scrollIntoView({ block: 'center' });
    } catch (error) { say(error); }
  }

  async add(form) {
    const f = new FormData(form), list = id => f.get(id).split(',').map(x => x.trim()).filter(Boolean);
    try {
      this.data = await this.engine.addClinic({ name: f.get('name').trim(), area: f.get('area').trim(), networks: list('networks'), times: list('times'), copay: +f.get('copay'), fare: +f.get('fare'), travel_min: +f.get('travel_min'), languages: f.getAll('languages'), services: f.getAll('services') });
      this.draw();
      toast('Clinic added');
    } catch (error) { say(error); }
  }
}

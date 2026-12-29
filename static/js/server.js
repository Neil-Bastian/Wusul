// Server engine: talks to app.py, where the real agent runs. Same methods as practice.js.

async function call(method, path, body, type) {
  const options = { method, headers: {} };
  if (body instanceof Blob) { options.body = body; options.headers['Content-Type'] = type || body.type; }
  else if (body !== undefined) { options.body = JSON.stringify(body); options.headers['Content-Type'] = 'application/json'; }
  const response = await fetch(path, options);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw Object.assign(new Error(typeof problem.detail === 'string' ? problem.detail : 'Request failed'), { status: response.status });
  }
  return response.json();
}

export class ServerEngine {
  name = 'server';
  hears = true;

  /** role is the page we are on. Sign in lives in a cookie the page itself cannot read. */
  async open(role = 'worker') {
    this.role = role;
    [this.config, this.me] = await Promise.all([call('GET', '/config'), call('GET', `/me?role=${role}`)]);
    this.practice = this.me.practice;
    this.readsPhotos = !!this.config.photos || !this.practice; // without any AI, Practice reads only its own sample
    this.token = this.me.case;
    return this;
  }

  async refresh() { this.me = await call('GET', `/me?role=${this.role}`); this.token = this.me.case; return this.me; }

  async signIn(username, secret) { await call('POST', '/sign-in', { role: this.role, username, secret }); return this.refresh(); }
  async join(fields) { await call('POST', '/join', { role: this.role, ...fields }); return this.refresh(); }
  async guest() { await call('POST', '/guest'); return this.refresh(); }
  async signOut() { await call('POST', '/sign-out', { role: this.role === 'admin' || !this.me.guest ? this.role : 'worker' }); return this.refresh(); }

  async start(fields) {
    const made = await call('POST', '/cases', fields);
    this.token = made.token;
    return made.state;
  }

  async resume() { return this.token ? this.poll() : null; }

  poll() { return call('GET', `/cases/${this.token}`); }
  message(text) { return call('POST', `/cases/${this.token}/message`, { text }); }
  /** "You misunderstood me": a new case that keeps the card, name and shift, and checks the new words with the old ones. */
  async correct(text) { const made = await call('POST', `/cases/${this.token}/correct`, { text }); this.token = made.token; return made.state; }
  approve(offer_id) { return call('POST', `/cases/${this.token}/approve`, { offer_id }); }
  decline(offer_id) { return call('POST', `/cases/${this.token}/decline`, { offer_id }); }
  choose(offer_id) { return call('POST', `/cases/${this.token}/choose`, { offer_id }); }
  confirmCard() { return call('POST', `/cases/${this.token}/card/confirm`); }
  confirmPrescription() { return call('POST', `/cases/${this.token}/prescription/confirm`); }
  complete() { return call('POST', `/cases/${this.token}/complete`); }

  async card(image, sample) { const out = await call('POST', `/cases/${this.token}/card${sample ? '?sample=1' : ''}`, image); return { ...out, state: await this.poll() }; }
  async prescription(image, sample) { const out = await call('POST', `/cases/${this.token}/prescription${sample ? '?sample=1' : ''}`, image); return { ...out, state: await this.poll() }; }
  transcribe(audio) { return call('POST', `/cases/${this.token}/transcribe`, audio, audio.type.split(';')[0]); }

  /** The sound of a new English sentence. */
  async speak(text) {
    const answer = await fetch('/speak', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: text.slice(0, 600) }) });
    if (!answer.ok) throw new Error('no_speech');
    return answer.arrayBuffer();
  }
  async settings() { this.config = await call('GET', '/config'); return this.config; }

  referral() { return call('POST', `/cases/${this.token}/referral`); }
  async remove() { await call('DELETE', '/me'); return this.refresh(); }

  requests() { return call('GET', '/clinic/requests'); }
  reply(id, reply) { return call('POST', `/clinic/requests/${id}/reply`, { reply }); }
  async setAuto(on) { this.me.auto = on; return call('POST', '/clinic/auto', { on }); }
  totals() { return call('GET', '/employer/totals'); }
  history() { return call('GET', '/employer/history'); }

  overview() { return call('GET', '/admin/overview'); }
  invite(role, clinic_id) { return call('POST', '/admin/invites', { role, clinic_id }); }
  addClinic(clinic) { return call('POST', '/admin/clinics', clinic); }
  dropClinic(id) { return call('DELETE', `/admin/clinics/${id}`); }
}

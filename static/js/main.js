// Starts Wusul: picks the engine, shows one role at a time, and passes taps on.

import { Scene } from './scene.js';
import { PracticeEngine } from './practice.js';
import { ServerEngine } from './server.js';
import { Clinic, Employer } from './desks.js';
import { Admin, Gate } from './staff.js';
import { Worker } from './worker.js';
import { Trace } from './trace.js';
import { $, Sheet, esc, icon, sheetHead, toast } from './ui.js';
import { t } from './words.js';

const root = document.documentElement;
// Viewers on a wide screen can see Wusul as a phone or in full. One button always shows the other one.
const viewButton = $('#view');
function view(kind) {
  const phone = kind === 'phone', words = phone ? 'Show the full screen' : 'Show the phone';
  root.classList.toggle('phone', phone);
  viewButton.innerHTML = icon(phone ? 'desktop' : 'mobile');
  viewButton.title = words;
  viewButton.setAttribute('aria-label', words);
  viewButton.dataset.next = phone ? 'wide' : 'phone';
  try { localStorage.setItem('wusul.view', kind); } catch { /* private window */ }
}
let savedView = null;
try { savedView = localStorage.getItem('wusul.view'); } catch { /* private window */ }
view(savedView || (root.dataset.role && root.dataset.role !== 'worker' ? 'wide' : 'phone'));
viewButton.addEventListener('click', () => view(viewButton.dataset.next));
const ROLES = { worker: 'Worker', clinic: 'Clinic desk', employer: 'Employer' };
const inPage = root.dataset.engine === 'practice'; // the page version has no server behind it
const home = root.dataset.role || 'worker';

async function begin() {
  const engine = await (inPage ? new PracticeEngine() : new ServerEngine()).open(home);
  const flood = $('#flood'), svg = $('#scene'), main = $('main'), track = $('.track'), menu = $('#menu');
  const sheet = new Sheet($('#sheet'));
  const scene = new Scene(svg, flood);
  const app = { engine, scene, main, sheet, track, flood };
  const desks = { worker: new Worker(app), clinic: new Clinic(app), employer: new Employer(app), admin: new Admin(app) };
  const gate = new Gate(app);
  const trace = home === 'worker' && engine.practice ? new Trace(engine, desks.worker) : null;
  let role = null;

  menu.innerHTML = engine.practice ? 'Practice' : icon('menu');
  menu.className = engine.practice ? 'tag' : 'round';
  menu.setAttribute('aria-label', engine.practice ? 'Practice options' : t('settings'));

  // A practice guest can look at all three sides of their own request. Everyone else sees one role.
  const mayLook = () => home === 'worker' && engine.practice && engine.me?.guest;
  const wanted = () => (mayLook() && ROLES[location.hash.slice(1)] ? location.hash.slice(1) : home);

  async function go(next) {
    if (role === next) return;
    if (role) desks[role].hide();
    role = next;
    sheet.close();
    track.hidden = true;
    if (trace) { trace.button.hidden = role !== 'worker'; root.classList.toggle('at-desk', role !== 'worker'); }
    svg.style.display = role === 'worker' ? '' : 'none';
    if (role !== 'worker') { root.lang = 'en'; root.dir = 'ltr'; } else if (desks.worker.state) { root.lang = desks.worker.state.language; root.dir = root.lang === 'ur' ? 'rtl' : 'ltr'; }
    main.replaceChildren();
    if (role !== 'worker' && !engine.me?.role) { role = null; return gate.show(next, () => go(next)); }
    await desks[role].show();
  }

  async function options() {
    if (engine.settings) await engine.settings().catch(() => {}); // the free AI may have run out since the page opened
    const me = engine.me || {}, parts = [sheetHead(engine.practice ? 'Practice' : t('settings'))];
    if (engine.practice) {
      parts.push(`<p>Every person, clinic and price here is invented. ${engine.config.used_up ? 'The free live AI for today is used up, so replies follow a script until 04:00.' : engine.config.ai === 'demo' ? 'Replies follow a script, not live AI.' : 'Replies come from live AI.'}</p>`);
      if (mayLook()) parts.push(`<div class="seg" role="group" aria-label="View as">${Object.entries(ROLES).map(([id, name]) => `<button data-role="${id}" class="${id === role ? 'on' : ''}" aria-pressed="${id === role}">${name}</button>`).join('')}</div>`);
    } else parts.push(`<p>${esc(t('test'))}</p>`);
    if (home === 'worker' && me.role) {
      parts.push(me.guest ? `<button class="go" data-act="remove-yes">${icon('again')}Start from the beginning</button>`
        : `<button class="go" data-act="sign-out">${esc(t('signOut'))}</button><button class="alt" data-act="remove">${icon('bin')}${esc(t('remove'))}</button>`);
    } else if (me.role && !me.guest) parts.push('<button class="go" id="leave">Sign out</button>');
    sheet.open(parts.join('')).setAttribute('dir', engine.practice ? 'ltr' : root.dir);
  }

  document.addEventListener('click', async event => {
    const button = event.target.closest('button');
    if (!button || button.disabled) return;
    const d = button.dataset;
    if (button.id === 'view') return;
    if (button.id === 'steps') return trace.set(!trace.on);
    if (button === menu) return options();
    if (button.form && button.type === 'submit' && !d.act) { // Enter in a field also presses this button
      event.preventDefault();
      const form = button.form;
      if (!form.reportValidity()) return;
      if (form.dataset.gate) return gate.submit(form);
      if (form.dataset.adminForm) return desks.admin.add(form);
      return desks.worker.submit(form.dataset.form, form);
    }
    if (d.gateAct) return gate.draw(!gate.joining);
    if (d.admin) return desks.admin.act(button);
    if (button.id === 'leave') { await engine.signOut(); location.reload(); return; }
    if (d.role) { if (location.hash.slice(1) === d.role || (!location.hash && d.role === role)) return sheet.close(); location.hash = d.role; return; }
    if (d.reply) return desks.clinic.reply(button);
    if (d.stop) return desks.worker.why(d.stop);
    if (d.act) return desks.worker.tap(d.act, d.id, button);
  });
  document.addEventListener('submit', event => event.preventDefault()); // handled on the click, because sealed frames block forms
  document.addEventListener('change', event => { if (event.target.dataset.photo) desks.worker.picked(event.target); });
  addEventListener('hashchange', () => go(wanted()));

  await go(wanted());
  root.classList.add('ready');
}

begin().catch(error => { console.error(error); toast(t('problem')); });

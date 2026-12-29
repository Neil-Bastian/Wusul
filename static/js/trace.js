// Agent steps: every decision as it happens. Who acted, which tool was chosen, how long it took and what came back.
// It is always in English, because it is for people who want to check the agent, not for the worker.

import { $, esc, icon } from './ui.js';

const WHO = { ai: 'AI', code: 'Code', worker: 'Worker', clinic: 'Clinic' };
const TOOL = {
  get_case: 'Read the request', search_clinics: 'Compare clinics', make_offer: 'Make an offer', request_booking: 'Ask the clinic',
  make_visit_pack: 'Prepare the visit', draft_leave_request: 'Write the time off request', make_med_schedule: 'Make the medicine timetable', escalate_to_human: 'Pass to a person',
};
const DONE = {
  get_case: 'Request read', search_clinics: 'Clinics compared, lowest total first', make_offer: 'Offer shown, now it must wait for a yes', request_booking: 'Request sent to the clinic',
  make_visit_pack: 'Visit prepared', draft_leave_request: 'Time off request written', make_med_schedule: 'Timetable made', escalate_to_human: 'Passed to a person',
};
const REPLY = { accept: 'Accepted', time_gone: 'Said no: that time is gone', plan_not_accepted: 'Said no: plan not accepted' };
/** A date becomes the word people use for it. */
const day = date => {
  const days = Math.round((Date.parse(date) - Date.parse(new Date(Date.now() + 144e5).toISOString().slice(0, 10))) / 864e5);
  return days === 0 ? 'today' : days === 1 ? 'tomorrow' : new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(date));
};
const when = text => String(text || '').replace(/(\d{4}-\d\d-\d\d),? ?/g, (_, date) => `${day(date)} `);
/** Labels that the title already gives are left out. */
const tidy = text => when(text).replace(/^(offer shown|request sent): /, '').replace(/^leave/, 'Leave');
const words = text => String(text || '').replaceAll('_', ' ');
const call = d => `${d.tool}(${Object.entries(d.args || {}).map(([k, v]) => `${k}: ${v}`).join(', ')})`;

/** [title, detail, bad] for one line. */
function tell(r) {
  const d = r.data;
  switch (r.kind) {
    case 'said': return [`“${d.text}”`];
    case 'words': return d.sign ? [`Word list found danger: ${words(d.sign)}`, 'Agent switched off', true] : ['Word list: no danger words'];
    case 'safety': return d.verdict === 'danger' ? [`Emergency? Yes: ${words(d.sign)}`, 'Agent switched off', true]
      : d.verdict === 'unclear' ? ['Emergency? Not clear, so it asks', d.question] : d.verdict === 'ok' ? ['Emergency? No'] : ['The check did not work', 'It stops to be careful', true];
    case 'ask_card': return ['No insurance card yet, so it asks for one'];
    case 'read': return d.problem ? [`Could not use the ${d.what === 'rx' ? 'prescription' : 'card'} photo`, words(d.problem), true] : [d.what === 'rx' ? 'Read the prescription' : 'Read the insurance card', d.text];
    case 'card': return ['Confirmed the card', `${d.plan}, ${d.network}`];
    case 'rx': return ['Confirmed the prescription'];
    case 'choose': return [`Decided: ${TOOL[d.tool] || words(d.tool)}`, call(d)];
    case 'answer': return ['Decided: nothing more to do'];
    case 'failed': return ['No answer from the AI', '', true];
    case 'result': return [d.blocked ? `Stopped by a rule: ${TOOL[d.tool] || words(d.tool)}` : DONE[d.tool] || words(d.tool), d.blocked ? d.text : tidy(d.text), d.blocked];
    case 'yes': return ['Said yes', when(d.text)];
    case 'no': return ['Said no to the offer', when(d.text)];
    case 'clinic': return [REPLY[d.reply] || words(d.reply), when(d.text), d.reply !== 'accept'];
    case 'stop': return ['Agent stopped', d.reason, true];
    default: return [words(r.kind), d.text];
  }
}

const ranking = list => `<ol class="rank">${list.map(o => `<li><b>${esc(o.clinic)} ${esc(when(o.time))}</b><i>${esc(o.score)}</i><small>AED ${esc(o.pay)}, ${esc(o.minutes)} min${o.lost_pay ? ', loses pay' : ', no lost pay'}${o.speaks ? '' : ', other language'}</small></li>`).join('')}</ol>`;

export class Trace {
  constructor(engine, worker) {
    Object.assign(this, { engine, worker, box: $('#trace'), button: $('#steps'), seen: '', quiet: 0 });
    let saved = null;
    try { saved = localStorage.getItem('wusul.steps'); } catch { /* private window */ }
    this.button.innerHTML = `${icon('steps')}<span>Agent steps</span>`;
    this.set(saved ? saved === 'on' : matchMedia('(min-width: 860px)').matches, false);
    this.tick();
  }

  set(on, save = true) {
    this.on = on;
    document.documentElement.classList.toggle('tracing', on);
    this.button.setAttribute('aria-pressed', on);
    if (save) try { localStorage.setItem('wusul.steps', on ? 'on' : 'off'); } catch { /* private window */ }
    this.seen = '';
    this.draw(this.worker.state?.trace || []);
    this.quiet = 0;
  }

  /** The app waits for a whole answer. This looks in between, so each step appears when it happens. */
  async tick() {
    clearTimeout(this.timer);
    if (this.on && !document.hidden && this.worker.active !== false) {
      const token = this.engine.token || this.engine.case;
      if (!token) this.draw([]);
      else try { this.draw((await this.engine.poll())?.trace || []); } catch { /* the app itself reports a lost connection */ }
    }
    this.quiet += 1;
    this.timer = setTimeout(() => this.tick(), this.busy() || this.quiet < 12 ? 700 : 2500);
  }

  /** Who it waits for now, or what it is doing. A clear answer to "why does nothing happen?". */
  now(rows) {
    const last = rows.at(-1), after = last?.kind === 'result' && !last.data.blocked ? last.data.tool : last?.kind;
    if (after === 'request_booking') return 'Waiting for the clinic';
    if (after === 'make_offer') return 'Waiting for the worker to say yes or no';
    if (after === 'read' && !last.data.problem) return 'Waiting for the worker to check it';
    if (after === 'ask_card') return 'Waiting for the card';
    return this.busy() && last ? 'Working' : '';
  }

  busy() { return !!this.worker.working || this.worker.state?.status === 'requested'; }

  draw(rows) {
    const now = this.now(rows), key = `${rows.map(r => r.id).join()}|${now}`;
    if (key === this.seen) return;
    this.seen = key;
    this.quiet = 0;
    const old = this.count || 0, model = this.engine.config?.ai === 'demo' ? 'Scripted replies' : `Live AI: ${(this.engine.config?.model || '').split('/').pop()}`;
    this.count = rows.length;
    this.box.innerHTML = `<header><h2>Agent steps</h2><small>${esc(model)}</small></header><ol class="rows">${rows.map((r, n) => {
      const [title, detail, bad] = tell(r), d = r.data;
      return `<li class="by-${r.by}${bad ? ' bad' : ''}${n >= old && old ? ' new' : ''}"><div><em>${WHO[r.by]}</em><time>${esc(r.at)}</time>${d.seconds !== undefined ? `<span>${Number(d.seconds).toFixed(1)} s</span>` : ''}</div><b dir="auto">${esc(title)}</b>${detail ? (r.kind === 'choose' ? `<code>${esc(detail)}</code>` : `<p dir="auto">${esc(detail)}</p>`) : ''}${d.ranking ? ranking(d.ranking) : ''}</li>`;
    }).join('')}${now ? `<li class="wait${now === 'Working' ? '' : ' hold'}"><b>${now}${now === 'Working' ? '<i></i><i></i><i></i>' : ''}</b></li>` : ''}</ol>${rows.length ? '' : '<p class="none">Each step the agent takes will appear here, as it happens.</p>'}`;
    const list = $('.rows', this.box);
    list.scrollTop = list.scrollHeight;
  }
}

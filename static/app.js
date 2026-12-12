const CSRF = document.querySelector('meta[name=csrf]')?.content || '';
const $ = s => document.querySelector(s);

// ---------------- Toast ----------------
function toast(text) {
  const t = document.createElement('div');
  t.className = 'toast'; t.textContent = text;
  document.body.appendChild(t);
  setTimeout(() => t.classList.add('show'), 10);
  setTimeout(() => { t.classList.remove('show'); setTimeout(() => t.remove(), 300); }, 2600);
}

// Маягт: data-confirm, data-autosubmit (гулсуур, checkbox өөрчлөгдөхөд хадгална)
document.querySelectorAll('form[data-confirm]').forEach(f => f.addEventListener('submit', e => {
  if (!confirm(f.dataset.confirm)) e.preventDefault();
}));
document.querySelectorAll('form[data-autosubmit]').forEach(f => {
  f.addEventListener('change', e => { if (e.target.matches('input,select')) f.requestSubmit(); });
});
// Гулсуурын утгыг шууд харуулах
document.querySelectorAll('input[type=range][data-out]').forEach(r => {
  const o = document.getElementById(r.dataset.out);
  r.addEventListener('input', () => { if (o) o.textContent = r.value; });
});

async function postJSON(url, body) {
  const res = await fetch(url, {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF': CSRF},
    body: JSON.stringify(body || {}),
  });
  return res.json();
}

// ---------------- AI туслах ----------------
function chatPage() {
  const form = $('#askbar'), msgs = $('#msgs');
  const add = (cls, text, small) => {
    const d = document.createElement('div');
    d.className = 'msg ' + cls; d.textContent = text;
    if (small) { const s = document.createElement('small'); s.textContent = small; d.appendChild(s); }
    msgs.appendChild(d); d.scrollIntoView({block: 'end'});
    return d;
  };
  async function ask(q) {
    q = (q || '').trim(); if (!q) return;
    add('user', q);
    const wait = add('assistant', ''); wait.innerHTML = '<span class="spin"></span> Бодож байна…';
    try {
      const r = await postJSON('/api/chat', {q});
      wait.textContent = r.text;
      if (r.rule) { const s = document.createElement('small'); s.textContent = r.note ? 'Дүрмийн хариулт · ' + r.note : 'Дүрмийн хариулт'; wait.appendChild(s); }
    } catch (e) { wait.textContent = 'Сервертэй холбогдож чадсангүй.'; }
  }
  form.addEventListener('submit', e => { e.preventDefault(); const i = form.querySelector('input'); const q = i.value; i.value = ''; ask(q); });
  document.querySelectorAll('[data-q]').forEach(b => b.addEventListener('click', () => ask(b.dataset.q)));
  msgs.lastElementChild?.scrollIntoView({block: 'end'});
}

// ---------------- Залилангийн AI тайлбар ----------------
function scamAI() {
  const b = $('#scanAI'); if (!b) return;
  b.addEventListener('click', async () => {
    const out = $('#scanOut');
    out.style.display = ''; out.innerHTML = '<span class="spin"></span> AI шинжилж байна';
    b.disabled = true;
    try { const r = await postJSON('/api/ai/scam', {text: b.dataset.text}); out.textContent = r.text; }
    catch (e) { out.textContent = 'Сервертэй холбогдож чадсангүй.'; }
    b.remove();
  });
}

// ---------------- Хуулах ----------------
function copyText(id, btn) {
  const t = document.getElementById(id)?.textContent || '';
  navigator.clipboard?.writeText(t).then(() => { btn.textContent = 'Хуулсан'; }).catch(() => { btn.textContent = 'Гараар сонгож хуулна уу'; });
}

// ---------------- Өрийн төсөөллийн график (SVG) ----------------
function drawDebtChart() {
  const s = $('#chart'); if (!s) return;
  const D = JSON.parse(s.dataset.series || '{}');
  const W = s.clientWidth, H = s.clientHeight; if (!W || !D.n) return;
  const N = D.n, pad = {l: 46, r: 8, t: 10, b: 26};
  const mx = Math.max(...D.base, ...D.debt, ...D.sav) * 1.05 || 1;
  const x = m => pad.l + (W - pad.l - pad.r) * m / N;
  const nice = v => { const p = Math.pow(10, Math.floor(Math.log10(v))); const f = v / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p; };
  const st = nice(mx / 4), top = Math.ceil(mx / st) * st;
  const y = v => pad.t + (H - pad.t - pad.b) * (1 - v / top);
  const line = arr => arr.map((v, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1)).join('');
  let g = '';
  for (let v = 0; v <= top + 1; v += st) g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end" font-size="13" fill="var(--mute)">${Math.round(v / 1e5) / 10}</text>`;
  const step = N > 36 ? 12 : 6;
  for (let m = 0; m <= N; m += step) g += `<text x="${x(m)}" y="${H - 6}" text-anchor="middle" font-size="13" fill="var(--mute)">${m}</text>`;
  s.innerHTML = g + `<path d="${line(D.base)}" fill="none" stroke="var(--red)" stroke-width="2.5" stroke-dasharray="6 4"/>`
    + `<path d="${line(D.sav)}" fill="none" stroke="var(--ok)" stroke-width="2.5"/>`
    + `<path d="${line(D.debt)}" fill="none" stroke="var(--slate)" stroke-width="3"/>`;
}
if ($('#chart')) { drawDebtChart(); new ResizeObserver(drawDebtChart).observe($('#chart')); }
if ($('#askbar')) chatPage();
scamAI();

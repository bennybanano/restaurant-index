{
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = n => Number(n).toLocaleString('en-US').replace(/,/g, ' ');
const OVERALL = ['google','tripadvisor','wolt','foodora'];
const PLAT = {google:{label:'Google',col:'var(--g)'}, tripadvisor:{label:'Tripadvisor',col:'var(--t)'},
  wolt:{label:'Wolt',col:'var(--w)'}, foodora:{label:'foodora',col:'var(--f)'}};
const SIGLBL = {google:'Google',tripadvisor:'Tripadvisor',wolt:'Wolt',foodora:'foodora',ta_food:'Tripadvisor · food',
  ta_service:'Tripadvisor · service',ta_value:'Tripadvisor · value',ta_atmosphere:'Tripadvisor · atmosphere'};
const SIGCOL = s => s.startsWith('ta_') ? 'color-mix(in srgb,var(--t) 55%,var(--bg))' : PLAT[s].col;
const TYPES = [['all','All'],['restaurant','Restaurants'],['fast_food','Fast food'],['cafe','Cafés'],['bar','Bars'],['bakery','Bakeries'],['dessert','Dessert']];
const TYPE1 = {restaurant:'place',fast_food:'fast-food place',cafe:'café',bar:'bar',bakery:'bakery',dessert:'dessert place'};
const LENSES = [
  {id:'overall',label:'Best overall',say:'top-rated {t}'}, {id:'food',label:'Best food',say:'top {t} for food',mix:{food:1}},
  {id:'value',label:'Best value',say:'best-value {t}',mix:{value:1}}, {id:'gems',label:'Hidden gems',say:'top hidden gem'},
  {id:'consistent',label:'Most consistent',say:'most consistent {t}'}, {id:'fine',label:'Fine dining',say:'top fine-dining {t}'},
  {id:'casual',label:'Casual',say:'top casual {t}'}, {id:'reliable',label:'Most reliable',say:'safest bet'},
  {id:'improved',label:'Most improved',say:'most improved {t}'}];
const CONF = [[0,'Bold','Ranks by the best estimate. Promising places with little evidence can rank high.'],
  [0.5,'Balanced','Subtracts half the uncertainty: a little caution with thin evidence.'],
  [1,'Cautious','Ranks by a cautious estimate: places need solid evidence to lead.'],
  [1.64,'Strict','Ranks by the score each place almost surely beats (95%).']];
const FLAGS = {few_reviews:'Few reviews', delivery_only:'Delivery ratings only', not_on_google:'No Google rating found', foodora_copies_google:'foodora shows the Google rating', closed:'Closed',
  'too_perfect':p => `Few low ratings on ${SIGLBL[p]}`, 'high_vs_others':p => `${SIGLBL[p]} higher than others`,
  'low_vs_others':p => `${SIGLBL[p]} lower than others`};
const FLAGTXT = {too_perfect:'Almost no 1–3 star reviews, far fewer than even the best places here get. Often a sign of reviews solicited from happy guests, so this platform counts less.',
  high_vs_others:'This platform rates it much higher than the others do, so it is down-weighted.',
  low_vs_others:'This platform rates it much lower than the others do, so it is down-weighted.',
  few_reviews:'Under 20 reviews in total: the score leans towards a typical place.',
  delivery_only:'Only Wolt/foodora ratings: they mostly reflect takeaway food and delivery.',
  not_on_google:'No Google listing was matched. It may be outside the area searched on Google, or listed under another name.',
  foodora_copies_google:'foodora displays the Google rating for this place (same score, same number of reviews), so it is counted once, as Google.'};
const DEF = {lens:'overall', type:'all', q:'', cuisine:'', price:'', area:'', near:'', walk:20, k:0.5, minrev:5, robust:true, showclosed:false,
  pw:{google:1,tripadvisor:1,wolt:1,foodora:1}, qw:{food:0,service:0,atmosphere:0,value:0}, compare:[]};
const clone = o => JSON.parse(JSON.stringify(o));
let S = clone(DEF), B = null, V = [], API = false, shown = 40, maps = {}, me = null;
const lsGet = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} };
let cityId = new URLSearchParams(location.search).get('city') || lsGet('ri-city') || 'alesund', CITIES = null;
const stateKey = () => 'ri-state-' + cityId;   /* filters and compare lists are per city */
const restore = () => { try { S = Object.assign(clone(DEF), JSON.parse(localStorage.getItem(stateKey()) || '{}')); } catch (e) {} };
const save = () => { try { localStorage.setItem(stateKey(), JSON.stringify(S)); } catch (e) {} };

/* ---------- model (mirrors ri/model.py) ---------- */
const score = t => Math.max(0, Math.min(100, 60 + 15 * t));
const phi = x => { const t = 1 / (1 + .2316419 * Math.abs(x)), d = .3989423 * Math.exp(-x * x / 2);
  const p = d * t * (.3193815 + t * (-.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); return x > 0 ? 1 - p : p; };
function multFor() {
  const lens = LENSES.find(l => l.id === S.lens) || LENSES[0];
  const mix = Object.assign({overall: lens.mix ? 0 : 1}, lens.mix || {});
  for (const [a, w] of Object.entries(S.qw)) if (w > 0) mix[a] = (mix[a] || 0) + w;
  const tot = Object.values(mix).reduce((a, b) => a + b, 0) || 1, mult = {};
  for (const [l, s] of Object.entries(mix)) for (const [p, w] of Object.entries(B.lens_weights[l] || {}))
    mult[p] = (mult[p] || 0) + s / tot * w;
  for (const p in mult) mult[p] *= S.pw[p.startsWith('ta_') ? 'tripadvisor' : p] ?? 1;
  return mult;
}
function post(v, mult) {
  /* mirrors ri/model.py _terms(): Wolt and foodora share a lean, so they are combined by
     generalised least squares with correlation B.params._delivery_rho */
  const rho = B.params._delivery_rho || 0, parts = [], block = [];
  for (const [p, [y, e]] of Object.entries(v.sig)) {
    const P = B.params[p]; if (!P || p[0] === '_') continue;
    const u = (mult[p] || 0) * (S.robust && typeof v.robust[p] === 'number' ? v.robust[p] : 1);
    if (u <= 0) continue;
    const t = {p, y, implied: (y - P.a) / P.b, noise: e / (P.b * P.b) / u, lean: P.delta2 / (P.b * P.b) / u};
    if (rho > 0 && (p === 'wolt' || p === 'foodora')) block.push(t); else { t.w = 1 / (t.noise + t.lean); parts.push(t); }
  }
  if (block.length === 1) { const t = block[0]; t.w = 1 / (t.noise + t.lean); parts.push(t); }
  else if (block.length === 2) {
    const [a, b] = block, v1 = a.noise + a.lean, v2 = b.noise + b.lean, c = rho * Math.sqrt(a.lean * b.lean);
    const w1 = Math.max(0, Math.min(1, (v2 - c) / (v1 + v2 - 2 * c))), w2 = 1 - w1;
    const vr = w1 * w1 * v1 + w2 * w2 * v2 + 2 * w1 * w2 * c;
    a.w = w1 / vr; b.w = w2 / vr; parts.push(a, b);
  }
  const ev = parts.reduce((s, x) => s + x.w, 0), num = parts.reduce((s, x) => s + x.w * x.implied, 0);
  parts.forEach(x => x.share = ev > 0 ? x.w / ev : 0);
  return {m: num / (1 + ev), sd: Math.sqrt(1 / (1 + ev)), parts, ok: OVERALL.some(p => (mult[p] || 0) > 0 && v.sig[p])};
}

/* ---------- helpers ---------- */
const nice = n => { let s = n.replace(/\s+(AS|As|A\/S|ANS|DA)$/,'').trim();
  if (s.length > 4 && s === s.toUpperCase()) s = s.toLowerCase().replace(/(^|[\s\-'(&.])\p{L}/gu, c => c.toUpperCase());
  return s; };
const plateCls = sc => sc >= 80 ? ['var(--s1)',''] : sc >= 72 ? ['var(--s2)',''] : sc >= 64 ? ['var(--s3)','lt'] :
  sc >= 56 ? ['var(--s4)','lt'] : sc >= 48 ? ['var(--s5)','lt'] : ['var(--s6)',''];
const plate = (sc, big) => { const [c, l] = plateCls(sc); return `<div class="plate ${l}" style="background:${c}" aria-label="Score ${Math.round(sc)}">${Math.round(sc)}</div>`; };
const priceTxt = p => p ? 'kr '.repeat(Math.max(1, Math.min(4, Math.round(p)))).trim() : '';
const priceBand = p => !p ? 0 : p < 1.75 ? 1 : p < 2.75 ? 2 : 3;
const rt = (p, o) => p === 'wolt' ? `${(+o.rating).toFixed(1)}/10` : (+o.rating).toFixed(1);
function areaOf(v) {
  let best = '', bd = 2.6;
  for (const [n, la, lo] of B.city.areas || []) {
    const d = Math.hypot((v.lat - la) * 111, (v.lon - lo) * 111 * Math.cos(la * Math.PI / 180));
    if (d < bd) { bd = d; best = n; }
  }
  return best;
}
/* walking time: 5 km/h is ~83 m/min on streets; streets run ~1.2x the straight line */
const WALK_M_PER_MIN = 70;
function nearPt() {
  if (!S.near) return null;
  if (S.near === 'me') return me;
  const l = (B.city.landmarks || [])[+S.near.slice(1)];
  return l ? {name: l[0], lat: l[1], lon: l[2]} : null;
}
const distM = (a, b) => Math.hypot((a.lat - b.lat) * 111320, (a.lon - b.lon) * 111320 * Math.cos(b.lat * Math.PI / 180));
const walkMin = v => { const p = nearPt(); return p ? distM(v, p) / WALK_M_PER_MIN : null; };
const isFine = v => (v.price && v.price >= 2.75) || (v.guides || []).length || /fine dining|french|european/i.test(v.category);
function flagList(v) {
  return v.flags.map(f => { const [k, p] = f.split(':'); const t = FLAGS[k]; return t ? (typeof t === 'function' ? t(p) : t) : null; }).filter(Boolean);
}

/* ---------- ranking ---------- */
function filtered() {
  const q = S.q.trim().toLowerCase();
  return V.filter(v => (S.showclosed || !v.closed) && (S.type === 'all' || v.type === S.type) &&
    (!S.cuisine || v.cuisines.includes(S.cuisine)) && (!S.price || priceBand(v.price) === +S.price) &&
    (!S.area || v._area === S.area) && v.reviews >= S.minrev && (!nearPt() || walkMin(v) <= S.walk) &&
    (!q || (v._name + ' ' + v.category + ' ' + v.cuisines.join(' ') + ' ' + (v.address || '')).toLowerCase().includes(q)));
}
function ranked() {
  const mult = multFor();
  let rows = filtered().map(v => Object.assign({v}, post(v, mult))).filter(r => r.ok);
  const k = S.k, lens = S.lens;
  rows.forEach(r => r.key = r.m - k * r.sd);
  if (lens === 'value') {
    const pr = rows.filter(r => r.v.price);
    const mp = pr.reduce((a, r) => a + r.v.price, 0) / (pr.length || 1);
    const sxy = pr.reduce((a, r) => a + (r.v.price - mp) * r.m, 0), sxx = pr.reduce((a, r) => a + (r.v.price - mp) ** 2, 0);
    const slope = sxx ? Math.max(0, sxy / sxx) : 0;
    rows = pr; rows.forEach(r => { r.adj = -slope * (r.v.price - mp); r.key = r.m + r.adj - k * r.sd; });
  } else if (lens === 'gems') {
    const revs = rows.map(r => r.v.reviews).sort((a, b) => a - b);
    const cut = Math.max(60, revs[Math.floor(revs.length * .4)] || 0);
    rows = rows.filter(r => r.v.reviews <= cut && score(r.m) >= 68); rows.forEach(r => r.key = r.m);
  } else if (lens === 'consistent') {
    const ws = rows.map(r => r.v.within_sd).filter(x => x).sort((a, b) => a - b), med = ws[ws.length >> 1] || 1;
    rows = rows.filter(r => r.v.within_sd); rows.forEach(r => r.key = r.m - r.sd - 1.2 * (r.v.within_sd - med));
  } else if (lens === 'fine') rows = rows.filter(r => isFine(r.v));
  else if (lens === 'casual') rows = rows.filter(r => !isFine(r.v));
  else if (lens === 'reliable') { rows = rows.filter(r => OVERALL.filter(p => r.v.sig[p]).length >= 2); rows.forEach(r => r.key = r.m - 1.64 * r.sd); }
  else if (lens === 'improved') {
    rows = rows.filter(r => OVERALL.some(p => r.v.obs[p] && r.v.obs[p].recent && r.v.obs[p].recent.n >= 8));
    rows.forEach(r => { const d = OVERALL.filter(p => r.v.obs[p] && r.v.obs[p].recent).map(p => (r.v.obs[p].recent.rating - B.params[p].a) / B.params[p].b - r.m);
      r.key = d.reduce((a, b) => a + b, 0) / d.length; });
  }
  return rows.sort((a, b) => b.key - a.key);
}

/* ---------- rendering: list ---------- */
let current = [];
function renderList() {
  current = ranked();
  const lens = LENSES.find(l => l.id === S.lens);
  const top = current[0], typeWord = S.type === 'all' ? 'place' : TYPE1[S.type];
  const nrev = current.reduce((a, r) => a + r.v.reviews, 0);
  const np = nearPt(), where = np ? ` within ${S.walk} min walk of ${np.name}` : '';
  $('#finding').innerHTML = top ? (np ? `<b>${esc(top.v._name)} is the ${esc(lens.say.replace('{t}', typeWord))}${esc(where)}</b>`
      : `<b>${esc(top.v._name)} is ${esc(B.city.name)}'s ${esc(lens.say.replace('{t}', typeWord))}</b>`) +
    `${current.length} places ranked from ${fmt(nrev)} reviews on ${Object.keys(B.sources).filter(s => s !== 'osm').length} platforms`
    : `<b>Nothing matches${esc(where)}</b>Loosen a filter, walk further or lower the minimum reviews.`;
  if (S.lens === 'improved' && !current.length) $('#finding').innerHTML = `<b>Trends need a second snapshot</b>Most improved compares reviews added between two monthly refreshes. The first comparison is possible about a month after the first refresh.`;
  const rows = current.slice(0, shown).map((r, i) => rowHtml(r, i + 1)).join('');
  $('#list').innerHTML = rows;
  $('#more').hidden = current.length <= shown;
  $('#more').textContent = `Show more (${current.length - shown})`;
  drawMap(maps.mini, current.slice(0, 80));
  if (!$('#v-map').hidden) drawMap(maps.big, current);
  $('#maphint').textContent = current.length ? `Top ${Math.min(80, current.length)} on the map. Darker plate = higher score.` : '';
  $('#ccount').textContent = S.compare.length || '';
  const changed = JSON.stringify([S.pw, S.qw, S.k, S.minrev, S.robust]) !== JSON.stringify([DEF.pw, DEF.qw, DEF.k, DEF.minrev, DEF.robust]);
  $('#tunedot').hidden = !changed;
  save();
}
function rowHtml(r, n) {
  const v = r.v, sc = score(r.m), pm = Math.round(15 * 1.28 * r.sd);
  const ev = r.parts.filter(x => x.share > .01).sort((a, b) => OVERALL.indexOf(a.p) - OVERALL.indexOf(b.p))
    .map(x => `<i style="width:${(x.share * 100).toFixed(1)}%;background:${SIGCOL(x.p)}" title="${esc(SIGLBL[x.p])} ${Math.round(x.share * 100)}%"></i>`).join('');
  const plats = OVERALL.filter(p => v.obs[p] && v.obs[p].rating).map(p =>
    `<span class="plat"><i class="dot" style="background:${PLAT[p].col}"></i>${PLAT[p].label} ${rt(p, v.obs[p])} <em>(${fmt(v.obs[p].count)})</em></span>`).join('');
  const fl = flagList(v).map(t => `<span class="flag">${esc(t)}</span>`).join('');
  const wm = walkMin(v);
  const meta = [v.category, priceTxt(v.price), v._area, wm != null && `${Math.max(1, Math.round(wm))} min walk`].filter(Boolean).map(esc).join(' · ');
  const inC = S.compare.includes(v.id);
  return `<li class="row" data-id="${esc(v.id)}"><span class="n">${n}</span><div><h3>${esc(v._name)}</h3><div class="meta">${meta}</div>
    <div class="ev" aria-label="Evidence by platform">${ev}</div><div class="plats">${plats}</div>${fl ? `<div class="flags">${fl}</div>` : ''}
    <button class="cmp${inC ? ' on' : ''}" data-cmp="${esc(v.id)}" type="button">${inC ? 'In compare' : '+ Compare'}</button></div>
    <div>${plate(sc)}<div class="pm">±${pm}</div></div></li>`;
}

/* ---------- detail ---------- */
function openDetail(id) {
  const v = V.find(x => x.id === id); if (!v) return;
  const mult = multFor(), r = post(v, mult), sc = score(r.m), lo = score(r.m - 1.28 * r.sd), hi = score(r.m + 1.28 * r.sd);
  const pos = current.findIndex(x => x.v.id === id);
  $('#dname').textContent = v._name;
  const sigRows = r.parts.sort((a, b) => b.share - a.share).map(x => {
    const o = v.obs[x.p.startsWith('ta_') ? 'tripadvisor' : x.p] || {};
    const raw = x.p.startsWith('ta_') ? `${(+x.y).toFixed(1)}` : `${rt(x.p, o)} <small>${fmt(o.count)} reviews</small>`;
    const h = !x.p.startsWith('ta_') && o.hist ? `<div class="hist">${o.hist.map(c => `<i style="height:${Math.max(4, 100 * c / Math.max(...o.hist))}%"></i>`).join('')}</div>` : '';
    const dw = typeof v.robust[x.p] === 'number' && S.robust ? `<small>counted at ${Math.round(v.robust[x.p] * 100)}%</small>` : '';
    return `<tr><td><i class="dot" style="background:${SIGCOL(x.p)}"></i>${esc(SIGLBL[x.p])}${dw}${h}</td><td class="num">${raw}</td>
      <td class="num">${Math.round(score(x.implied))}<small>means</small></td>
      <td style="width:28%"><div class="bar"><i style="width:${(x.share * 100).toFixed(1)}%;background:${SIGCOL(x.p)}"></i></div><small>${Math.round(x.share * 100)}% of weight</small></td></tr>`;
  }).join('');
  const notes = v.flags.map(f => { const [k, p] = f.split(':'); return FLAGTXT[k] ? `<div class="note w"><b>${esc(flagList({flags:[f]})[0] || k)}.</b> ${esc(FLAGTXT[k])}</div>` : ''; }).join('');
  const ta = v.obs.tripadvisor;
  const merged = OVERALL.flatMap(p => (v.obs[p] && v.obs[p].merged || []).map(m => `${PLAT[p].label} listed it twice; "${m.name}" (${m.count} reviews) is merged in.`));
  const links = OVERALL.filter(p => v.obs[p] && v.obs[p].url).map(p => `<a href="${esc(v.obs[p].url)}" target="_blank" rel="noopener">${PLAT[p].label} ↗</a>`).join('')
    + (v.obs.osm ? `<a href="${esc(v.obs.osm.url)}" target="_blank" rel="noopener">OpenStreetMap ↗</a>` : '');
  const recent = OVERALL.filter(p => v.obs[p] && v.obs[p].recent).map(p => { const x = v.obs[p].recent;
    return `<div class="note">${PLAT[p].label}: ${x.n} new reviews since ${esc(x.since.slice(0, 10))}, averaging ${p === 'wolt' ? x.rating.toFixed(1) + '/10' : x.rating.toFixed(2)}.</div>`; }).join('');
  $('#dbody').innerHTML = `
    <div class="meta">${[v.category, v.cuisines.join(', '), priceTxt(v.price), v._area].filter(Boolean).map(esc).join(' · ')}</div>
    <div class="meta">${esc(v.address || '')}</div>
    <div class="dscore">${plate(sc)}<div><p><b>${pos >= 0 ? `#${pos + 1} in ${esc(LENSES.find(l => l.id === S.lens).label.toLowerCase())}` : 'Not in the current list'}</b></p>
      <p>Likely between ${Math.round(lo)} and ${Math.round(hi)} (80% range). Better than about ${Math.round(100 * phi(r.m))}% of places in ${esc(B.city.name)}.</p>
      <div class="range"><i style="left:${lo}%;width:${Math.max(1, hi - lo)}%"></i><b style="left:calc(${sc}% - 2px)"></b></div>
      <p class="hint">Score scale: 60 = a typical place here, every 15 points = one standard deviation better.</p></div></div>
    <h3>How the score is built</h3>
    <div class="tblwrap"><table class="sigs"><tbody>${sigRows || '<tr><td>No ratings yet</td></tr>'}</tbody></table></div>
    <p class="hint">"Means" converts each rating to this scale using that platform's own spread in ${esc(B.city.name)}. Weight grows with review count, then levels off.</p>
    ${ta && ta.aspects ? `<h3>Tripadvisor sub-scores</h3><div class="plats">${Object.entries(ta.aspects).map(([k, x]) => `<span class="plat">${esc(k[0].toUpperCase() + k.slice(1))} ${(+x).toFixed(1)}</span>`).join('')}</div>` : ''}
    ${ta && ta.ranking ? `<p class="hint">${esc(ta.ranking)} on Tripadvisor.</p>` : ''}
    ${notes}${merged.map(t => `<div class="note">${esc(t)}</div>`).join('')}${recent}
    <div class="links">${links}</div>
    <button class="btn" data-cmp="${esc(v.id)}" type="button">${S.compare.includes(v.id) ? 'Remove from compare' : 'Add to compare'}</button>`;
  openSheet('#detail');
}

/* ---------- map ---------- */
function makeMap(el) {
  if (!window.L) return null;
  const m = L.map(el, {zoomControl: true, attributionControl: API}).setView(B.city.center, B.city.zoom || 13);
  if (API) L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19, attribution: '© OpenStreetMap'}).addTo(m);
  else for (const [n, la, lo] of B.city.areas || []) L.marker([la, lo], {icon: L.divIcon({className: 'arealbl', html: esc(n), iconSize: null}), interactive: false}).addTo(m);
  m._layer = L.layerGroup().addTo(m);
  return m;
}
function drawMap(m, rows) {
  if (!m) return;
  m._layer.clearLayers();
  const np = nearPt();
  if (np) {
    m._layer.addLayer(L.circle([np.lat, np.lon], {radius: S.walk * WALK_M_PER_MIN, color: '#0f4a35', weight: 1.5, dashArray: '4 4', fill: false, interactive: false}));
    m._layer.addLayer(L.circleMarker([np.lat, np.lon], {radius: 5, color: '#0f4a35', weight: 2, fillColor: '#f2b134', fillOpacity: 1})
      .bindTooltip(esc(np.name), {className: 'vlabel', direction: 'bottom', permanent: true}));
    if (m._np !== `${np.lat},${np.lon},${S.walk}`) { m._np = `${np.lat},${np.lon},${S.walk}`; m.fitBounds(L.latLng(np.lat, np.lon).toBounds(2 * S.walk * WALK_M_PER_MIN + 100)); }
  } else if (m._np) { m._np = null; m.setView(B.city.center, B.city.zoom || 13); }
  rows.slice().reverse().forEach((r, i) => {
    const n = rows.length - i, sc = score(r.m), [c] = plateCls(sc);
    const col = getComputedStyle(document.documentElement).getPropertyValue(c.slice(4, -1)).trim() || '#2f8f4e';
    const mk = L.circleMarker([r.v.lat, r.v.lon], {radius: n <= 10 ? 9 : 6, color: '#fff', weight: 1.5, fillColor: col, fillOpacity: .95})
      .bindTooltip(`${n}. ${esc(r.v._name)} · ${Math.round(sc)}`, {className: 'vlabel', direction: 'top', permanent: n <= 5 && m === maps.mini});
    mk.on('click', () => openDetail(r.v.id));
    m._layer.addLayer(mk);
  });
}

/* ---------- compare ---------- */
function renderCompare() {
  const mult = multFor(), vs = S.compare.map(id => V.find(v => v.id === id)).filter(Boolean);
  if (!vs.length) { $('#compare').innerHTML = `<h1>Compare places</h1><p class="lead">Tap "+ Compare" on up to four places in the ranking to see them side by side.</p>`; return; }
  const rs = vs.map(v => post(v, mult));
  const row = (label, f) => `<tr><th>${label}</th>${vs.map((v, i) => `<td class="num">${f(v, rs[i])}</td>`).join('')}</tr>`;
  const plat = p => row(PLAT[p].label, v => v.obs[p] && v.obs[p].rating ? `${rt(p, v.obs[p])} <small>(${fmt(v.obs[p].count)})</small>` : '–');
  const asp = a => row(`Tripadvisor ${a}`, v => v.obs.tripadvisor && v.obs.tripadvisor.aspects && v.obs.tripadvisor.aspects[a] ? (+v.obs.tripadvisor.aspects[a]).toFixed(1) : '–');
  $('#compare').innerHTML = `<h1>Compare places</h1><div class="tblwrap"><table class="tbl"><thead><tr><th></th>${vs.map(v => `<th class="num">${esc(v._name)}<br><button class="cmp on" data-cmp="${esc(v.id)}" type="button">Remove</button></th>`).join('')}</tr></thead><tbody>
    ${row('Score', (v, r) => `<b>${Math.round(score(r.m))}</b>`)}${row('80% range', (v, r) => `${Math.round(score(r.m - 1.28 * r.sd))}–${Math.round(score(r.m + 1.28 * r.sd))}`)}
    ${row('Type', v => esc(v.category))}${row('Price', v => priceTxt(v.price) || '–')}${row('Area', v => esc(v._area) || '–')}
    ${OVERALL.map(plat).join('')}${['food', 'service', 'value', 'atmosphere'].map(asp).join('')}
    ${row('Total reviews', v => fmt(v.reviews))}${row('Star spread (SD)', v => v.within_sd ? v.within_sd.toFixed(2) : '–')}
    ${row('Flags', v => flagList(v).map(esc).join('<br>') || '–')}</tbody></table></div>`;
}

/* ---------- method ---------- */
function renderMethod() {
  const st = B.stats.platforms, P = B.params, ps = OVERALL.filter(p => st[p]);
  const lv = [[0, 'Typical (60)'], [.674, 'Top 25% (70)'], [1.2816, 'Top 10% (79)'], [2.054, 'Top 2% (91)']];
  const eq = ps.map(p => `<tr><td>${PLAT[p].label}</td>${lv.map(([t]) => `<td class="num">${(P[p].a + P[p].b * t).toFixed(2)}${p === 'wolt' ? '' : ''}</td>`).join('')}<td class="num">${fmt(st[p].venues)}</td></tr>`).join('');
  const srcs = Object.entries(B.sources).map(([k, s]) => `<tr><td>${esc(s.label)}</td><td class="num">${fmt(s.venues)}</td><td class="num">${esc((s.collected || '').slice(0, 10))}</td><td class="num">${s.cost_usd ? '$' + s.cost_usd.toFixed(2) : 'free'}</td></tr>`).join('');
  const pairs = Object.entries(B.stats.pairs).map(([k, x]) => { const [a, b] = k.split('|'); return `<tr><td>${PLAT[a].label} vs ${PLAT[b].label}</td><td class="num">${x.r.toFixed(2)}</td><td class="num">${x.n}</td></tr>`; }).join('');
  $('#method').innerHTML = `<h1>One calibrated score from four platforms</h1>
    <p class="lead">Each platform rates on its own curve. ${esc(B.city.name)}'s Google ratings bunch between ${st.google ? st.google.quantiles[0] : '?'} and ${st.google ? st.google.quantiles[4] : '?'}, while Tripadvisor spreads much wider. The index learns each platform's curve from places rated on several platforms, converts every rating to one scale, and weighs it by how much evidence it carries.</p>
    <h2>What a rating is worth on each platform</h2><p>The rating a place needs on each platform to reach a given score. Wolt is out of 10.</p>
    <div class="tblwrap"><table class="tbl"><thead><tr><th>Platform</th>${lv.map(([, l]) => `<th class="num">${l}</th>`).join('')}<th class="num">Places</th></tr></thead><tbody>${eq}</tbody></table></div>
    <div class="grid2"><div><h2>How ratings are spread</h2><p>Each dot is one place with 10+ reviews, on that platform's own scale.</p><div class="fig" id="f-dist" style="min-height:${ps.length * 74 + 30}px"><svg></svg></div></div>
    <div><h2>More reviews, less extra weight</h2><p>Weight of one platform's average by review count. It levels off because each platform also has its own bias that more reviews cannot remove.</p><div class="fig" id="f-sat" style="min-height:280px"><svg></svg></div></div></div>
    <div class="grid2"><div><h2>Star mix</h2><p>All reviews pooled. Google hands out 5 stars more freely than Tripadvisor.</p><div id="f-mix"></div></div>
    <div><h2>Do the platforms agree?</h2><p>Correlation of ratings for places both platforms rate (10+ reviews each).</p><div class="tblwrap"><table class="tbl"><thead><tr><th>Pair</th><th class="num">r</th><th class="num">Places</th></tr></thead><tbody>${pairs}</tbody></table></div></div></div>
    <h2>The model in plain words</h2>
    <p>Every place has one hidden "true quality". Each platform's average is that quality seen through the platform's own lens (its typical rating and spread), plus noise. The noise shrinks with more reviews, but never below the platform's own bias: delivery apps judge takeaway food, Tripadvisor leans on tourists, Google on locals. The score combines all platforms in proportion to how informative they are for that place, and starts from "typical" so a handful of perfect reviews cannot top the list. The ± shows how sure it is.</p>
    <p>Checks against manipulation: a platform whose rating disagrees sharply with the others for the same place is down-weighted, and so is a listing with far fewer 1–3 star reviews than even the best places here get (often a sign of solicited reviews). Both are flagged, never hidden.</p>
    <h2>Sources in this snapshot</h2><div class="tblwrap"><table class="tbl"><thead><tr><th>Source</th><th class="num">Listings</th><th class="num">Collected</th><th class="num">Cost</th></tr></thead><tbody>${srcs}</tbody></table></div>
    <p class="hint">Not yet included: Restaurant Guru, Facebook, Foursquare, Michelin, White Guide and other critics (they block automated access from the cloud server used to build this; most should work from a home server), and review recency (needs two monthly snapshots).</p>`;
  drawDist(ps); drawSat(ps); drawMix(ps);
}
function drawDist(ps) {
  const box = $('#f-dist'), s = box.querySelector('svg');
  const draw = () => { const W = box.clientWidth, H = box.clientHeight, L0 = 92, R0 = 16, row = (H - 26) / ps.length;
    let h = '';
    ps.forEach((p, i) => { const st = B.stats.platforms[p], lo = p === 'wolt' ? 6 : 3, hi = p === 'wolt' ? 10 : 5;
      const x = r => L0 + (Math.max(lo, Math.min(hi, r)) - lo) / (hi - lo) * (W - L0 - R0), y = 10 + i * row + row / 2;
      h += `<text x="0" y="${y + 4}">${PLAT[p].label}</text><line class="ax" x1="${L0}" x2="${W - R0}" y1="${y + 14}" y2="${y + 14}"/>`;
      for (let t = lo; t <= hi; t += (p === 'wolt' ? 1 : .5)) h += `<text x="${x(t)}" y="${y + 29}" text-anchor="middle" style="font-size:11px;fill:var(--soft)">${t}</text>`;
      let seed = 7; const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
      st.ratings_10plus.forEach(r => h += `<circle cx="${x(r)}" cy="${y + (rnd() - .5) * 18}" r="3" fill="${PLAT[p].col}" opacity=".6"/>`);
      const P = B.params[p]; h += `<line x1="${x(P.a)}" x2="${x(P.a)}" y1="${y - 14}" y2="${y + 14}" stroke="var(--ink)" stroke-width="2"/>`;
    });
    s.innerHTML = h + `<text x="${W - 16}" y="${H - 2}" text-anchor="end" style="font-size:12px;fill:var(--soft)">black tick = typical place</text>`; };
  new ResizeObserver(draw).observe(box);
}
function drawSat(ps) {
  const box = $('#f-sat'), s = box.querySelector('svg'), P = B.params;
  const wt = (p, n) => P[p].b ** 2 / (P[p].s2 / n + P[p].delta2);
  const mx = Math.max(...ps.map(p => wt(p, 1e6)));
  const draw = () => { const W = box.clientWidth, H = box.clientHeight, L0 = 34, R0 = W < 520 ? 70 : 96, T = 10, Bm = 34;
    const x = n => L0 + Math.log10(n) / 3.3 * (W - L0 - R0), y = w => T + (1 - w / mx) * (H - T - Bm);
    let h = `<line class="ax" x1="${L0}" x2="${W - R0}" y1="${H - Bm}" y2="${H - Bm}"/>`;
    [1, 10, 100, 1000].forEach(n => h += `<text x="${x(n)}" y="${H - Bm + 18}" text-anchor="middle" style="font-size:12px">${n}</text>`);
    h += `<text x="${L0}" y="${H - 2}" style="font-size:12px;fill:var(--soft)">reviews on the platform</text>`;
    const ends = [];
    ps.forEach(p => { let d = ''; for (let k = 0; k <= 66; k++) { const n = 10 ** (k / 20); d += (k ? 'L' : 'M') + x(n).toFixed(1) + ',' + y(wt(p, n)).toFixed(1); }
      h += `<path d="${d}" stroke="${PLAT[p].col}" stroke-width="3"/>`; ends.push([y(wt(p, 10 ** 3.3)), p]); });
    ends.sort((a, b) => a[0] - b[0]); let last = -99;
    ends.forEach(([yy, p]) => { yy = Math.max(yy, last + 15); last = yy; h += `<text x="${W - R0 + 6}" y="${yy + 4}">${PLAT[p].label}</text>`; });
    s.innerHTML = h; };
  new ResizeObserver(draw).observe(box);
}
function drawMix(ps) {
  $('#f-mix').innerHTML = ps.filter(p => B.stats.platforms[p].star_hist).map(p => { const h = B.stats.platforms[p].star_hist, t = h.reduce((a, b) => a + b, 0);
    return `<p style="margin:12px 0 4px"><b>${PLAT[p].label}</b> <span class="hint">${fmt(t)} reviews</span></p><div class="ev" style="height:22px;max-width:none">${h.map((c, i) =>
      `<i style="width:${100 * c / t}%;background:color-mix(in srgb,${PLAT[p].col} ${20 + i * 20}%,var(--bg))" title="${i + 1} star: ${(100 * c / t).toFixed(1)}%"></i>`).join('')}</div>
      <div class="hint">${h.map((c, i) => `${i + 1}★ ${(100 * c / t).toFixed(0)}%`).join(' · ')}</div>`; }).join('');
}

/* ---------- sources (self-hosted only) ---------- */
async function renderSources() {
  const st = await (await fetch('api/status')).json();
  const s = st.settings, runs = st.runs.slice(0, 15).map(r => `<tr><td>${esc(r.source)}</td><td>${esc(r.status)}</td><td class="num">${fmt(r.n || 0)}</td><td class="num">${r.cost_usd ? '$' + r.cost_usd.toFixed(2) : ''}</td><td class="num">${esc((r.finished || r.started || '').replace('T', ' ').slice(0, 16))}</td></tr>`).join('');
  $('#sources').innerHTML = `<h1>Sources and refresh</h1>
    <p class="lead">Wolt, foodora and OpenStreetMap refresh free every week. Google and Tripadvisor come through Apify about once a month, when Apify's free monthly credit has renewed (refreshing known places costs about $1–2 per city; a full Google search for new places runs about every three months).</p>
    <div class="grid2"><div class="card"><h3>Refresh now</h3><p class="hint">${st.job.running ? 'Running: ' + esc(st.job.what) : 'Idle.'} ${st.credit ? `Apify credit: $${st.credit.left.toFixed(2)} of $${st.credit.limit.toFixed(2)} left, renews ${esc((st.credit.cycle_end || '').slice(0, 10))}.` : `Spent this month: $${st.month_cost_usd.toFixed(2)} of $${(+s.apify_monthly_budget_usd).toFixed(2)}.`}</p>
      <div class="field"><button class="btn" data-refresh="wolt,foodora,osm" ${st.job.running ? 'disabled' : ''}>Free sources: ${esc(B.city.name)}</button>
      <button class="btn alt" data-refresh="google,tripadvisor" ${st.job.running || !s.apify_token_set ? 'disabled' : ''}>Google + Tripadvisor: ${esc(B.city.name)} (≈$1–2)</button></div>
      <div class="log" id="joblog">${esc((st.job.log || []).join('\n') || 'No job output yet.')}</div></div>
    <div class="card"><h3>Apify token</h3><p class="hint">${s.apify_token_set ? 'Saved (ends …' + esc(s.apify_token_hint) + ').' : 'Not set: Google and Tripadvisor stay on the last snapshot.'} Find it at console.apify.com → Settings → API &amp; Integrations.</p>
      <form id="setf"><div class="field"><input id="tok" type="password" placeholder="apify_api_…" autocomplete="off"><button class="btn">Save</button></div>
      <div class="field"><label for="bud">Monthly budget (USD)</label><input id="bud" type="number" min="0" max="5" step="0.5" value="${esc(s.apify_monthly_budget_usd)}" style="min-width:6em"></div></form></div></div>
    <h2>Recent runs</h2><div class="tblwrap"><table class="tbl"><thead><tr><th>Source</th><th>Status</th><th class="num">Listings</th><th class="num">Cost</th><th class="num">When (UTC)</th></tr></thead><tbody>${runs}</tbody></table></div>`;
  if (st.job.running) setTimeout(() => !$('#v-sources').hidden && renderSources(), 4000);
}

/* ---------- sheets, views, controls ---------- */
function openSheet(sel) { $('#scrim').hidden = false; document.querySelectorAll('.sheet').forEach(x => x.hidden = '#' + x.id !== sel); }
function closeSheets() { $('#scrim').hidden = true; document.querySelectorAll('.sheet').forEach(x => x.hidden = true); }
function route() {
  const v = (location.hash || '#rank').slice(1), ok = ['rank', 'map', 'compare', 'method', 'sources'].includes(v) ? v : 'rank';
  document.querySelectorAll('.view').forEach(x => x.hidden = x.id !== 'v-' + ok);
  document.querySelectorAll('#tabs a').forEach(a => a.classList.toggle('on', a.dataset.v === ok));
  document.querySelector('.lenses').style.display = document.querySelector('.filters').style.display = ['rank', 'map'].includes(ok) ? '' : 'none';
  if (ok === 'map') { if (!maps.big) maps.big = makeMap($('#bigmap')); setTimeout(() => { maps.big && maps.big.invalidateSize(); drawMap(maps.big, current); }, 30); }
  if (ok === 'rank' && maps.mini) setTimeout(() => maps.mini.invalidateSize(), 30);
  if (ok === 'compare') renderCompare();
  if (ok === 'method') renderMethod();
  if (ok === 'sources' && API) renderSources();
}
function buildControls() {
  $('#lenses').innerHTML = LENSES.map(l => `<button class="lens${S.lens === l.id ? ' on' : ''}" data-lens="${l.id}" type="button">${l.label}</button>`).join('');
  $('#types').innerHTML = TYPES.map(([id, l]) => `<button class="chip${S.type === id ? ' on' : ''}" data-type="${id}" type="button">${l}</button>`).join('');
  const cu = {}; V.forEach(v => v.cuisines.forEach(c => cu[c] = (cu[c] || 0) + 1));
  $('#cuisine').innerHTML = `<option value="">Any cuisine</option>` + Object.entries(cu).filter(([, n]) => n >= 2).sort()
    .map(([c, n]) => `<option value="${esc(c)}">${esc(c.replace('_', ' ').replace(/^./, x => x.toUpperCase()))} (${n})</option>`).join('');
  const ar = {}; V.forEach(v => v._area && (ar[v._area] = (ar[v._area] || 0) + 1));
  $('#area').innerHTML = `<option value="">Whole ${esc(B.city.name)}</option>` + Object.entries(ar).sort((a, b) => b[1] - a[1]).map(([a, n]) => `<option value="${esc(a)}">${esc(a)} (${n})</option>`).join('');
  $('#near').innerHTML = `<option value="">Any distance</option>` + (B.city.landmarks || []).map((l, i) => `<option value="l${i}">${esc(l[0])}</option>`).join('') +
    /* browsers only give a location to https pages, and the hosted preview's frame never does */
    (API && window.isSecureContext && navigator.geolocation ? `<option value="me">My location</option>` : '');
  if (S.near === 'me' && !me) S.near = '';
  $('#q').value = S.q; $('#cuisine').value = S.cuisine; $('#price').value = S.price; $('#area').value = S.area;
  $('#near').value = S.near; $('#walk').value = S.walk; $('#walk').hidden = !S.near;
  $('#pw').innerHTML = OVERALL.filter(p => B.params[p]).map(p => `<div class="slider"><label for="pw-${p}"><i class="dot" style="background:${PLAT[p].col}"></i>${PLAT[p].label}</label><input type="range" id="pw-${p}" data-pw="${p}" min="0" max="2" step="0.25" value="${S.pw[p]}"><output>${S.pw[p]}×</output></div>`).join('');
  $('#qw').innerHTML = ['food', 'service', 'atmosphere', 'value'].map(a => `<div class="slider"><label for="qw-${a}">${a[0].toUpperCase() + a.slice(1)}</label><input type="range" id="qw-${a}" data-qw="${a}" min="0" max="3" step="0.5" value="${S.qw[a]}"><output>${S.qw[a]}</output></div>`).join('');
  $('#conf').innerHTML = CONF.map(([k, l]) => `<button type="button" role="radio" aria-checked="${S.k === k}" class="${S.k === k ? 'on' : ''}" data-k="${k}">${l}</button>`).join('');
  $('#confhint').textContent = (CONF.find(c => c[0] === S.k) || CONF[1])[2];
  $('#minrev').value = S.minrev; $('#minrevo').textContent = S.minrev; $('#robust').checked = S.robust; $('#showclosed').checked = S.showclosed;
}
function bind() {
  document.addEventListener('click', e => {
    const t = e.target.closest('[data-lens],[data-type],[data-k],[data-cmp],[data-close],[data-refresh],.row,#tunebtn,#scrim,#more,#reset');
    if (!t) return;
    if (t.dataset.lens) { S.lens = t.dataset.lens; shown = 40; buildControls(); renderList(); if (location.hash !== '#rank' && location.hash !== '#map') location.hash = '#rank'; }
    else if (t.dataset.type) { S.type = t.dataset.type; shown = 40; buildControls(); renderList(); }
    else if (t.dataset.k) { S.k = +t.dataset.k; buildControls(); renderList(); }
    else if (t.dataset.cmp) { e.stopPropagation(); const id = t.dataset.cmp, i = S.compare.indexOf(id);
      if (i >= 0) S.compare.splice(i, 1); else { S.compare.push(id); if (S.compare.length > 4) S.compare.shift(); }
      renderList(); if (!$('#detail').hidden) openDetail(id); if (!$('#v-compare').hidden) renderCompare(); }
    else if (t.dataset.refresh) fetch(`api/refresh/${cityId}`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({sources: t.dataset.refresh.split(',')})}).then(() => renderSources());
    else if (t.hasAttribute('data-close') || t.id === 'scrim') closeSheets();
    else if (t.id === 'tunebtn') openSheet('#tune');
    else if (t.id === 'more') { shown += 60; renderList(); }
    else if (t.id === 'reset') { const c = S.compare; S = clone(DEF); S.compare = c; buildControls(); renderList(); }
    else if (t.classList.contains('row')) openDetail(t.dataset.id);
  });
  document.addEventListener('input', e => {
    const t = e.target;
    if (t.dataset.pw) { S.pw[t.dataset.pw] = +t.value; t.nextElementSibling.textContent = t.value + '×'; }
    else if (t.dataset.qw) { S.qw[t.dataset.qw] = +t.value; t.nextElementSibling.textContent = t.value; }
    else if (t.id === 'minrev') { S.minrev = +t.value; $('#minrevo').textContent = t.value; }
    else if (t.id === 'q') { S.q = t.value; shown = 40; }
    else return;
    renderList();
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (['cuisine', 'price', 'area'].includes(t.id)) { S[t.id] = t.value; shown = 40; renderList(); }
    else if (t.id === 'walk') { S.walk = +t.value; shown = 40; renderList(); }
    else if (t.id === 'near') {
      shown = 40;
      if (t.value !== 'me') { S.near = t.value; $('#walk').hidden = !S.near; renderList(); return; }
      $('#finding').innerHTML = '<b>Finding your location…</b>';
      navigator.geolocation.getCurrentPosition(p => { me = {name: 'you', lat: p.coords.latitude, lon: p.coords.longitude}; S.near = 'me'; $('#walk').hidden = false; renderList(); },
        () => { S.near = ''; t.value = ''; renderList(); $('#finding').innerHTML = '<b>Location not available</b>Pick a landmark instead, or allow location access.'; },
        {enableHighAccuracy: false, timeout: 10000, maximumAge: 300000});
    }
    else if (t.id === 'city') { cityId = t.value; lsSet('ri-city', cityId); shown = 40; me = null; closeSheets(); load(); }
    else if (t.id === 'robust' || t.id === 'showclosed') { S[t.id] = t.checked; renderList(); }
  });
  document.addEventListener('submit', async e => { if (e.target.id !== 'setf') return; e.preventDefault();
    await fetch('api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({apify_token: $('#tok').value.trim(), apify_monthly_budget_usd: +$('#bud').value})});
    renderSources(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeSheets(); });
  window.addEventListener('hashchange', route);
}
async function load() {
  let raw = null;
  if (!CITIES) {
    try { const r = await fetch('api/cities'); if (r.ok) CITIES = await r.json(); } catch (e) {}
    if (!CITIES) try { const r = await fetch('static/cities.json'); if (r.ok) CITIES = await r.json(); } catch (e) {}
    CITIES = CITIES || [{id: cityId, name: cityId}];
  }
  const cities = CITIES;
  if (!cities.some(c => c.id === cityId)) cityId = cities[0].id;
  restore();
  try { const r = await fetch(`api/bundle/${cityId}`); if (r.ok) { raw = await r.json(); API = true; } } catch (e) {}
  if (!raw) { const r = await fetch(`static/bundle-${cityId}.json`); raw = await r.json(); }
  B = raw; V = B.venues; V.forEach(v => { v._name = nice(v.name); v._area = areaOf(v); });
  if (S.area && !V.some(v => v._area === S.area)) S.area = '';
  S.compare = S.compare.filter(id => V.some(v => v.id === id));
  if ($('#loading')) $('#loading').remove();
  $('#tab-sources').hidden = !API;
  $('#city').innerHTML = cities.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('');
  $('#city').value = cityId; lsSet('ri-city', cityId); document.title = `Restaurant Index · ${B.city.name}`;
  if (!B.params.tripadvisor) LENSES.forEach(l => 0);
  buildControls();
  for (const k of ['mini', 'big']) if (maps[k]) { maps[k].remove(); maps[k] = null; }
  maps.mini = makeMap($('#minimap'));
  renderList(); route();
}
bind();
load().catch(err => { $('#loading').textContent = 'Could not load ratings: ' + err.message; });
}

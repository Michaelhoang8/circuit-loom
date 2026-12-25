const book = JSON.parse(document.getElementById('book').textContent);
const $ = (id) => document.getElementById(id);
const DAYS = {
  ff: ['Cold, with extra power', '−40°C, 1.95 volts'],
  tt: ['Ordinary', '25°C, 1.8 volts'],
  ss: ['Hot, with weak power', '100°C, 1.6 volts'],
};
const WIRES = ['Short', 'Medium', 'Long'];
const TEAMS = [
  { name: 'The real race', color: '#ffd23f' },
  { name: 'Plan 1: add up solo times', color: '#ffffff' },
  { name: 'Plan 2: count slow handoffs too', color: '#62cdf7' },
];
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
let day = 'tt', mix = '1201', now = 0, frame = 0;

const teams = () => [real(book, day, mix), plan(book, day, mix, false), plan(book, day, mix, true)];
const ps = (x) => `${Math.round(x).toLocaleString('en-CA')} ps`;
const pressed = (yes) => `aria-pressed="${yes}"`;

function controls() {
  $('days').innerHTML = Object.entries(DAYS)
    .map(([key, [name, note]]) => `<button data-day="${key}" ${pressed(key === day)}>${name}<small>${note}</small></button>`).join('');
  $('bibs').innerHTML = [...mix].map((wire, i) => `<div class="bib"><b>${i + 1}</b><span>${['First runner', 'Second runner', 'Third runner', 'Last runner'][i]}, wire:</span><div>${
    WIRES.map((name, w) => `<button data-runner="${i}" data-wire="${w}" ${pressed(String(w) === wire)} aria-label="Runner ${i + 1}: ${name.toLowerCase()} wire">${name}</button>`).join('')}</div></div>`).join('');
}

// The track is two straights and two half circles. Give it 0 to 1 and a lane, get a point.
const W = 1720, H = 970, MID = 505, LANES = [238, 304, 370];
function spot(part, r) {
  const left = 470, right = W - 470, straight = right - left, bend = Math.PI * r, lap = 2 * straight + 2 * bend;
  let d = ((((part % 1) + 1) % 1) * lap + straight * 0.5) % lap;
  if (d < straight) return [left + d, MID + r, 1];
  d -= straight;
  if (d < bend) { const a = Math.PI / 2 - d / r; return [right + r * Math.cos(a), MID + r * Math.sin(a), a > 0 ? 1 : -1]; }
  d -= bend;
  if (d < straight) return [right - d, MID - r, -1];
  d -= straight;
  const a = -Math.PI / 2 - d / r;
  return [left + r * Math.cos(a), MID + r * Math.sin(a), a < -Math.PI ? 1 : -1];
}

function person(c, [x, y, way], color, stride, moving, wire, lane, part) {
  if (moving) {
    c.strokeStyle = color; c.lineWidth = 5; c.beginPath();
    const long = [0.012, 0.035, 0.085][wire];
    for (let k = 0; k <= 14; k++) { const [a, b] = spot(part - (long * k) / 14, lane); c[k ? 'lineTo' : 'moveTo'](a, b + 4); }
    c.stroke();
  }
  c.save(); c.translate(x, y); c.scale(way * size, size);
  const limb = (ax, ay, bx, by, cx, cy) => { c.beginPath(); c.moveTo(ax, ay); c.lineTo(bx, by); c.lineTo(cx, cy); c.stroke(); };
  for (const [ink, wide] of [['#1c1a33', 15], [color, 8]]) {
    c.strokeStyle = c.fillStyle = ink; c.lineWidth = wide; c.lineCap = c.lineJoin = 'round';
    const s = moving ? Math.sin(stride) : 0.15, lean = moving ? 7 : 0;
    limb(0, -26, 12 * s + 5, -13, 22 * s - (s > 0 ? 0 : 6), s > 0 ? 0 : -7);
    limb(0, -26, -12 * s + 5, -13, -22 * s - (s < 0 ? 0 : 6), s < 0 ? 0 : -7);
    limb(0, -26, lean / 2, -40, lean, -53);
    limb(lean, -51, lean - 11 * s, -40, lean - 11 * s + 11, -37);
    limb(lean, -51, lean + 11 * s, -40, lean + 11 * s + 11, -39);
    c.beginPath(); c.arc(lean + 4, -67, ink === color ? 8 : 11.5, 0, 7); c.fill();
  }
  if (moving) {
    const s = Math.sin(stride), hand = 7 + 11 * s + 11;
    c.strokeStyle = '#cf4630'; c.lineWidth = 6; c.beginPath(); c.moveTo(hand - 5, -44); c.lineTo(hand + 9, -36); c.stroke();
  }
  c.restore();
}

let size = 1.25;
function draw() {
  const small = $('track').clientWidth < 600;
  size = small ? 2 : 1.25;
  const c = $('track').getContext('2d'), all = teams();
  const oval = (r) => { c.beginPath(); c.arc(W - 470, MID, r, -Math.PI / 2, Math.PI / 2); c.arc(470, MID, r, Math.PI / 2, -Math.PI / 2); c.closePath(); };
  c.fillStyle = '#4b9b3c'; c.fillRect(0, 0, W, H);
  oval(403); c.fillStyle = '#cf4630'; c.fill();
  oval(205); c.fillStyle = '#4b9b3c'; c.fill();
  c.strokeStyle = '#fff'; c.lineWidth = 4;
  for (const r of [205, 271, 337, 403]) { oval(r); c.stroke(); }
  for (let k = 0; k < 4; k++) {
    const [ax, ay] = spot(k / 4, 205), [bx, by] = spot(k / 4, 403);
    c.lineWidth = k ? 8 : 16; c.strokeStyle = k ? '#ffd23f' : '#fff'; c.beginPath(); c.moveTo(ax, ay); c.lineTo(bx, by); c.stroke();
  }
  c.textAlign = 'center'; c.fillStyle = '#fff';
  c.font = `${small ? 150 : 92}px Graduate`; c.fillText(ps(now), W / 2, MID + 12);
  c.font = `600 ${small ? 56 : 30}px Instrument`; c.fillText('on the clock', W / 2, MID + (small ? 90 : 60));
  const crowd = [];
  all.forEach((passed, t) => {
    const at = place(passed, now), leg = Math.min(3, Math.floor(at));
    for (let k = leg + 1; k < 4; k++) crowd.push([spot(k / 4 + 0.004, LANES[t]), TEAMS[t].color, 0, false]);
    const part = Math.min(at, 4) / 4;
    crowd.push([spot(part, LANES[t]), TEAMS[t].color, at * 34 + t, at < 4 && now > 0, +mix[leg], LANES[t], part]);
  });
  crowd.sort((a, b) => a[0][1] - b[0][1]).forEach((one) => person(c, ...one));
}

function results() {
  const all = teams(), finish = all[0][3], top = Math.max(...all.map((t) => t[3]));
  $('rows').innerHTML = '<h2>Finish times</h2>' + all.map((t, i) => {
    const off = Math.round((Math.abs(t[3] - finish) / finish) * 100);
    const say = !i ? '' : off ? `, ${off}% too ${t[3] < finish ? 'early' : 'late'}` : ', spot on';
    return `<div class="row"><div><span>${TEAMS[i].name}</span><em>${ps(t[3])}${say}</em></div><i style="width:${(100 * t[3]) / top}%;background:${TEAMS[i].color}"></i></div>`;
  }).join('');
  const early = all[1][3], where = place(all[0], early), runner = Math.min(4, Math.floor(where) + 1), off = Math.round((100 * (finish - early)) / finish);
  const order = ['first', 'second', 'third', 'last'][runner - 1];
  $('verdict').textContent = off > 1
    ? `A chip gives every team the same time, then a bell rings. Set the bell by plan 1 and it rings at ${ps(early)}, with the ${order} runner still ${Math.round((4 - where) * 100)} m from the line. The chip reads the wrong answer.`
    : 'With short wires, every handoff is quick, so plan 1 gets away with it. Give one of the first three runners a long wire.';
  waves();
}

function waves() {
  const race = book.races[day][mix], names = ['Start', '1', '2', '3', '4'], ink = ['#9b97b5', '#cf4630', '#e08a00', '#3a8a2c', '#1b7fb0'];
  const x = (i) => 56 + (i * 624) / (race.picture[0].length - 1), y = (v) => 340 - v * 0.2923;
  const first = -20, at = (t) => 56 + ((t - first) / (race.end - first)) * 624;
  let s = `<path d="M56 ${y(499.5)}H680" stroke="#1c1a33" stroke-dasharray="3 6"/><text x="684" y="${y(499.5) + 5}">half</text><text x="46" y="${y(999) + 5}" text-anchor="end">On</text><text x="46" y="${y(0) + 5}" text-anchor="end">Off</text>`;
  race.picture.forEach((line, k) => {
    s += `<path d="M${line.map((v, i) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('L')}" fill="none" stroke="${ink[k]}" stroke-width="${k ? 5 : 3}" stroke-linejoin="round"/>`;
  });
  race.passed.forEach((t, k) => {
    s += `<circle cx="${at(t)}" cy="${y(499.5)}" r="13" fill="${ink[k + 1]}" stroke="#fff" stroke-width="3"/><text x="${at(t)}" y="${y(499.5) + 5}" text-anchor="middle" style="fill:#fff">${names[k + 1]}</text>`;
  });
  const step = [20, 50, 100, 200, 500].find((n) => race.end / n < 7);
  for (let t = 0; t < race.end; t += step) s += `<text x="${at(t)}" y="376" text-anchor="middle">${t}${t ? '' : ' ps'}</text>`;
  $('waves').innerHTML = s;
  $('waves').setAttribute('aria-label', `Voltage over time. Batons are passed at ${race.passed.map(ps).join(', ')}.`);
}

function misses() {
  const sets = [score(book, false), score(book, true)], x = (v) => 760 + v * 1700;
  let s = `<path d="M${x(0)} 20V286" stroke="#1c1a33" stroke-width="2"/><text x="${x(0)}" y="312" text-anchor="middle">Right on time</text>`;
  for (const v of [-0.4, -0.3, -0.2, -0.1, 0.1]) s += `<path d="M${x(v)} 20V286" stroke="#eab9ab"/><text x="${x(v)}" y="312" text-anchor="middle">${Math.abs(v) * 100}% ${v < 0 ? 'early' : 'late'}</text>`;
  sets.forEach((set, k) => {
    const piles = {}, floor = [138, 276][k];
    for (const v of [...set.off].sort((a, b) => a - b)) {
      const bin = Math.round(v * 170), high = (piles[bin] = (piles[bin] || 0) + 1);
      s += `<rect x="${(x(bin / 170) - 4.4).toFixed(1)}" y="${(floor - high * (k ? 2.55 : 6)).toFixed(1)}" width="8.8" height="${k ? 2.55 : 5}" fill="${k ? '#1b7fb0' : '#cf4630'}"/>`;
    }
    s += `<text x="940" y="${floor - 60}">Plan ${k + 1}</text><text x="940" y="${floor - 38}" style="font-weight:400">off by ${(set.average * 100).toFixed(k ? 1 : 0)}% on average,</text><text x="940" y="${floor - 17}" style="font-weight:400">${(set.worst * 100).toFixed(0)}% at worst</text>`;
  });
  $('misses').innerHTML = s;
  $('misses').setAttribute('aria-label', 'How early or late each plan was, for every race');
  $('every').textContent = `Every mix of wires, on all three days. Plan 1 was too early in ${sets[0].off.filter((v) => v < 0).length} of them. Early is the bad way to be wrong: the bell rings before the runners are home.`;
}

function finish() { cancelAnimationFrame(frame); now = Math.max(...teams().map((t) => t[3])); draw(); }
function race() {
  cancelAnimationFrame(frame);
  if (still) return finish();
  const end = Math.max(...teams().map((t) => t[3])), began = performance.now();
  const tick = (t) => { now = Math.max(0, Math.min(end, ((t - began) / 6000) * end)); draw(); if (now < end) frame = requestAnimationFrame(tick); };
  frame = requestAnimationFrame(tick);
}
function change() { controls(); results(); race(); }

document.addEventListener('click', (e) => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.day) { day = b.dataset.day; change(); $('days').querySelector(`[data-day=${day}]`).focus(); }
  if (b.dataset.wire) {
    const i = +b.dataset.runner; mix = mix.slice(0, i) + b.dataset.wire + mix.slice(i + 1); change();
    $('bibs').querySelector(`[data-runner="${i}"][data-wire="${b.dataset.wire}"]`).focus();
  }
  if (b.id === 'run') race();
  if (b.id === 'skip') finish();
});
document.fonts.ready.then(() => { controls(); results(); misses(); race(); });
Object.assign(window, { relay: { stop: (part) => { cancelAnimationFrame(frame); now = part * Math.max(...teams().map((t) => t[3])); draw(); }, set: (d, m) => { day = d; mix = m; controls(); results(); } } });

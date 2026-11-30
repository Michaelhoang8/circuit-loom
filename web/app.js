const $ = (id) => document.getElementById(id);
const state = {
  run: null,
  report: null,
  point: null,
  runs: [],
  source: null,
  arc: 'inv-a',
  corner: 'tt',
  slew: 80,
  load: 10,
  zoom: 'fall',
  edge: 'fall',
  view: 'wave',
  serial: 0,
  listSerial: 0,
  cursor: 360,
  activeJob: null,
  cancellingTarget: null,
};
const colors = {
  grid: '#353c30',
  muted: '#aab49d',
  input: '#8cc6c5',
  output: '#ef9a62',
  cursor: '#d8dfca',
};

async function api(path, value) {
  const response = await fetch(
    path,
    value === undefined
      ? {}
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Circuit-Request': '1' },
          body: JSON.stringify(value),
        },
  );
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}
function message(text) {
  $('run-status').textContent = text;
}
function selectedSpec() {
  return {
    arc: state.arc,
    corner: state.corner,
    slew_ps: state.slew,
    load_ff: state.load,
    profile: $('profile').value,
    scope: $('scope').value,
  };
}
function fmt(value, digits = 2) {
  return Number.isFinite(value) ? value.toFixed(digits) : '—';
}
function link(id, href) {
  const element = $(id);
  element.setAttribute('aria-disabled', String(!href));
  if (href) element.href = href;
  else element.removeAttribute('href');
}
function exports() {
  const base = state.report ? `/api/runs/${state.run}` : null;
  const point = base && state.point ? `${base}/point/${state.point.id}` : null;
  link('export-report', base ? `${base}/export` : null);
  link('export-csv', point ? `${point}/csv` : null);
  link('export-raw', point ? `${point}/raw` : null);
  link(
    'export-lib',
    base && state.report.accepted && state.report.specification.scope === 'grid'
      ? `${base}/${state.corner}.lib`
      : null,
  );
}
function schematic() {
  const nand = state.arc !== 'inv-a';
  const pin = state.arc === 'nand-b' ? 'B' : 'A';
  $('cell-name').textContent = `sky130_fd_sc_hd__${nand ? 'nand2' : 'inv'}_1`;
  $('schematic').setAttribute(
    'aria-label',
    nand
      ? `NAND two-input pin schematic; ${pin} switches and the other input is held at VDD`
      : 'Inverter pin schematic',
  );
  // Authored pin symbols only; source/netlist strings are rendered as text below.
  $('schematic').innerHTML = nand
    ? `<path d="M145 38H190C250 38 250 108 190 108H145Z"/><circle cx="247" cy="73" r="7"/><path d="M80 54H145M80 92H145M254 73H344"/><text x="55" y="59">A</text><text x="55" y="97">B</text><text x="354" y="78">Y</text><text class="secondary" x="140" y="23">${pin === 'A' ? 'B = VDD' : 'A = VDD'}</text><text class="secondary" x="150" y="133">4 transistors</text>`
    : '<path d="M145 33L235 73L145 113Z"/><circle cx="244" cy="73" r="8"/><path d="M76 73H145M252 73H345"/><text x="53" y="78">A</text><text x="355" y="78">Y</text><text class="secondary" x="140" y="23">VDD / GND</text><text class="secondary" x="145" y="133">2 transistors</text>';
}
function sourcePanel() {
  const panel = $('source-details');
  panel.replaceChildren();
  const values = [
    ['Publisher', 'SkyWater PDK Authors · Apache-2.0'],
    ['Primitive source', state.source?.manifest.repositories.pr.commit],
    ['Cell source', state.source?.manifest.repositories.hd.commit],
    ['Source inventory SHA256', state.report?.source_sha256 || state.source?.sha256],
    ['Method SHA256', state.report?.implementation.sha256],
    ['Native provider SHA256', state.report?.provider.sha256],
    [
      'Execution',
      state.report ? `${state.report.host} / ${state.report.started_utc}` : 'No report selected',
    ],
    ['Conditions', 'Authored FF −40°C / 1.95V, TT 25°C / 1.80V, SS 100°C / 1.60V'],
  ];
  for (const [name, value] of values) {
    const dt = document.createElement('dt');
    dt.textContent = name;
    const dd = document.createElement('dd');
    dd.textContent = value || '—';
    panel.append(dt, dd);
  }
  const cell = state.arc === 'inv-a' ? 'inv' : 'nand2';
  $('netlist').textContent =
    state.source?.netlists[`hd/cells/${cell}/sky130_fd_sc_hd__${cell}_1.spice`] || '';
}
function range() {
  if (state.zoom === 'all') return [0, state.point?.requested_stop_s || 8e-9];
  const rising = state.zoom === 'rise';
  const thresholds = state.point?.thresholds_s;
  const output = thresholds?.[rising ? 'output-rise' : 'output-fall'];
  const end = output ? Math.max(...Object.values(output)) + 0.15e-9 : rising ? 4.75e-9 : 1.75e-9;
  return [rising ? 3.85e-9 : 0.85e-9, Math.max(rising ? 4.65e-9 : 1.65e-9, end)];
}
function nearestRow() {
  const rows = state.point?.display.rows;
  if (!rows?.length) return null;
  const [min, max] = range();
  const target = min + (state.cursor / 1000) * (max - min);
  let lo = 0,
    hi = rows.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (rows[mid][0] < target) lo = mid;
    else hi = mid;
  }
  return Math.abs(rows[lo][0] - target) <= Math.abs(rows[hi][0] - target) ? rows[lo] : rows[hi];
}
function voltageRange(rows, voltage) {
  let minimum = 0,
    maximum = voltage;
  for (const row of rows) {
    minimum = Math.min(minimum, row[1], row[2]);
    maximum = Math.max(maximum, row[1], row[2]);
  }
  const padding = 0.05 * voltage;
  return [minimum - padding, maximum + padding];
}
function plot(canvas, current = false) {
  const bounds = canvas.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(bounds.width * scale);
  canvas.height = Math.round(bounds.height * scale);
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  const width = bounds.width,
    height = bounds.height;
  const margin = { left: 54, right: 18, top: current ? 20 : 28, bottom: current ? 30 : 35 };
  const plotWidth = width - margin.left - margin.right,
    plotHeight = height - margin.top - margin.bottom;
  const [xmin, xmax] = range();
  const rows = state.point?.display.rows || [];
  const visible = rows.filter((row) => row[0] >= xmin && row[0] <= xmax);
  const volts = state.point?.condition.voltage_v || 1.8;
  const currents = visible.map((row) => -row[3] * 1e6);
  const [voltageMin, voltageMax] = voltageRange(visible, volts);
  const ymin = current ? Math.min(0, ...currents) * 1.1 : voltageMin;
  const ymax = current ? Math.max(1, ...currents) * 1.1 : voltageMax;
  const x = (value) => margin.left + ((value - xmin) / (xmax - xmin)) * plotWidth;
  const y = (value) => margin.top + ((ymax - value) / (ymax - ymin)) * plotHeight;
  ctx.font = '12px "Fira Mono"';
  ctx.lineWidth = 1;
  ctx.strokeStyle = colors.grid;
  ctx.fillStyle = colors.muted;
  for (let tick = 0; tick <= 4; tick++) {
    const value = ymin + (tick / 4) * (ymax - ymin),
      yy = y(value);
    ctx.beginPath();
    ctx.moveTo(margin.left, yy);
    ctx.lineTo(width - margin.right, yy);
    ctx.stroke();
    if (!current || tick === 0 || tick === 4) {
      ctx.textAlign = 'right';
      ctx.fillText(fmt(value, current ? 0 : 1), margin.left - 9, yy + 4);
    }
  }
  for (let tick = 0; tick <= 5; tick++) {
    const value = xmin + (tick / 5) * (xmax - xmin),
      xx = x(value);
    ctx.beginPath();
    ctx.moveTo(xx, margin.top);
    ctx.lineTo(xx, height - margin.bottom);
    ctx.stroke();
    ctx.textAlign = 'center';
    ctx.fillText(fmt(value * 1e9, 2), xx, height - 10);
  }
  ctx.textAlign = 'left';
  ctx.fillText(current ? '−I(VDD) µA' : 'V', margin.left, 14);
  ctx.textAlign = 'right';
  ctx.fillText('ns', width - margin.right, 14);
  if (visible.length) {
    ctx.save();
    ctx.beginPath();
    ctx.rect(margin.left, margin.top, plotWidth, plotHeight);
    ctx.clip();
    for (const [column, color] of current
      ? [[3, colors.output]]
      : [
          [1, colors.input],
          [2, colors.output],
        ]) {
      ctx.beginPath();
      visible.forEach((row, index) => {
        const xx = x(row[0]),
          yy = y(current ? -row[3] * 1e6 : row[column]);
        if (index) ctx.lineTo(xx, yy);
        else ctx.moveTo(xx, yy);
      });
      ctx.strokeStyle = color;
      ctx.lineWidth = current ? 1.5 : 2.1;
      ctx.stroke();
    }
    const selected = nearestRow();
    if (selected) {
      ctx.strokeStyle = colors.cursor;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.moveTo(x(selected[0]), margin.top);
      ctx.lineTo(x(selected[0]), height - margin.bottom);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    if (!current && state.point.thresholds_s && state.zoom !== 'all') {
      const rising = state.zoom === 'rise';
      const first = state.point.thresholds_s[rising ? 'input-fall' : 'input-rise']['50'];
      const last = state.point.thresholds_s[rising ? 'output-rise' : 'output-fall']['50'];
      for (const [time, color] of [
        [first, colors.input],
        [last, colors.output],
      ]) {
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(x(time), y(volts * 0.5), 4, 0, 2 * Math.PI);
        ctx.fill();
      }
      ctx.strokeStyle = colors.output;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x(first), y(volts * 0.68));
      ctx.lineTo(x(last), y(volts * 0.68));
      ctx.stroke();
      ctx.fillStyle = colors.output;
      ctx.textAlign = 'left';
      ctx.fillText(`${fmt((last - first) * 1e12, 1)} ps`, x(last) + 7, y(volts * 0.68) - 5);
    }
    ctx.restore();
  } else {
    ctx.fillStyle = colors.muted;
    ctx.textAlign = 'center';
    ctx.fillText('No verified waveform selected', width / 2, height / 2);
  }
  canvas.setAttribute(
    'aria-label',
    state.point
      ? `${current ? 'Supply current' : 'Voltage'} from native point ${state.point.id}, ${fmt(xmin * 1e9, 2)} to ${fmt(xmax * 1e9, 2)} ns`
      : 'No verified waveform selected',
  );
}
function draw() {
  plot($('wave'));
  plot($('current'), true);
  const row = nearestRow();
  $('cursor-readout').textContent = row
    ? `${fmt(row[0] * 1e9, 4)} ns · Input ${fmt(row[1], 3)} V · Y ${fmt(row[2], 3)} V`
    : 'No verified point selected';
}
function surface() {
  const panel = $('surface');
  panel.replaceChildren();
  const values = (state.report?.cases || [])
    .filter(
      (row) =>
        row.accepted &&
        row.specification.arc === state.arc &&
        row.specification.corner === state.corner,
    )
    .map((row) => row.metrics[$('edge').value]);
  const low = Math.min(...values),
    high = Math.max(...values);
  $('surface-scale').textContent = values.length
    ? `${fmt(low, 1)}–${fmt(high, 1)} ps · linear delay scale within selected arc / corner`
    : 'No accepted delay values';
  for (const text of ['ps / fF', '3 fF', '10 fF', '30 fF']) {
    const node = document.createElement('span');
    node.className = 'surface-label';
    node.textContent = text;
    panel.append(node);
  }
  for (const slew of [20, 80, 200]) {
    const label = document.createElement('span');
    label.className = 'surface-label';
    label.textContent = `${slew} ps`;
    panel.append(label);
    for (const load of [3, 10, 30]) {
      const point = state.report?.cases.find(
        (row) =>
          row.specification.arc === state.arc &&
          row.specification.corner === state.corner &&
          row.specification.slew_ps === slew &&
          row.specification.load_ff === load,
      );
      const button = document.createElement('button');
      button.className = 'surface-cell';
      button.disabled = !point?.accepted;
      button.setAttribute('aria-pressed', String(state.slew === slew && state.load === load));
      const value = point?.metrics?.[$('edge').value];
      button.textContent = fmt(value, 1);
      if (Number.isFinite(value) && point.accepted) {
        const fraction = high === low ? 0.5 : (value - low) / (high - low);
        button.style.setProperty('--delay-lightness', `${19 + 47 * fraction}%`);
        button.style.setProperty('--delay-text', fraction > 0.48 ? '#1c140e' : '#fff4e5');
        button.dataset.delayPs = String(value);
        button.dataset.scaleFraction = String(fraction);
      }
      const unit = document.createElement('small');
      unit.textContent = 'ps';
      button.append(unit);
      button.setAttribute(
        'aria-label',
        `${slew} ps input slew, ${load} fF output load, ${Number.isFinite(value) ? fmt(value, 2) + ' ps delay' : 'unavailable'}`,
      );
      button.onclick = () => {
        state.slew = slew;
        state.load = load;
        $('slew').value = slew;
        $('load').value = load;
        choosePoint();
        setView('wave');
      };
      panel.append(button);
    }
  }
}
function render() {
  const fullWindow = document.querySelector('[data-zoom="all"]');
  fullWindow.textContent = state.point
    ? state.point.requested_stop_s === 8e-9
      ? '8 ns cycle'
      : `${fmt(state.point.requested_stop_s * 1e9, 2)} ns window`
    : 'Full window';
  $('edge').value = state.edge === 'rise' ? 'delay_rise_ps' : 'delay_fall_ps';
  document
    .querySelectorAll('[data-zoom]')
    .forEach((button) =>
      button.setAttribute('aria-pressed', String(button.dataset.zoom === state.zoom)),
    );
  $('delay-label').textContent =
    `Propagation delay · ${state.edge === 'rise' ? 'rising' : 'falling'} output`;
  $('transition-label').textContent =
    `Transition · ${state.edge === 'rise' ? 'rising' : 'falling'} output`;
  schematic();
  exports();
  sourcePanel();
  surface();
  const point = state.point,
    metric = point?.metrics,
    rising = state.edge === 'rise';
  $('delay').textContent = metric
    ? `${fmt(metric[rising ? 'delay_rise_ps' : 'delay_fall_ps'])} ps`
    : '—';
  $('transition').textContent = metric
    ? `${fmt(metric[rising ? 'transition_rise_ps' : 'transition_fall_ps'])} ps`
    : '—';
  $('energy').textContent = metric ? `${fmt(metric.delivered_energy_fj)} fJ` : '—';
  $('gate').textContent = point ? (point.accepted ? 'Accepted' : 'Withheld') : '—';
  $('resolution').textContent = point
    ? `Maximum step ${fmt(point.maximum_step_s * 1e12, 3)} ps`
    : 'Native sample interval';
  $('failure').hidden = !point || point.accepted;
  $('failure').textContent = point?.failures.join(' · ') || '';
  $('point-meta').textContent = point
    ? `${point.rows.toLocaleString()} native samples · display every ${point.display.stride} sample${point.display.stride === 1 ? '' : 's'} · modeled response`
    : 'Modeled transistor-level responses';
  document
    .querySelectorAll('[data-corner]')
    .forEach((button) =>
      button.setAttribute('aria-pressed', String(button.dataset.corner === state.corner)),
    );
  draw();
}
async function choosePoint() {
  const serial = ++state.serial;
  state.point = null;
  render();
  const choice = state.report?.cases.find(
    (row) =>
      row.specification.arc === state.arc &&
      row.specification.corner === state.corner &&
      row.specification.slew_ps === state.slew &&
      row.specification.load_ff === state.load,
  );
  if (!choice) {
    if (state.report) message('No recorded point for these conditions');
    return;
  }
  try {
    const point = await api(`/api/runs/${state.run}/point/${choice.id}`);
    if (serial !== state.serial) return;
    state.point = point;
    message(point.accepted ? 'Native measurements reconciled' : 'Quality gate rejected');
    render();
  } catch (error) {
    if (serial === state.serial) message(error.message);
  }
}
async function chooseRun(ident) {
  const serial = ++state.serial;
  state.run = ident;
  state.report = state.point = null;
  render();
  const record = state.runs.find((row) => row.id === ident);
  $('run-name').textContent = record?.label || `Local ${ident.slice(0, 8)}`;
  if (record && !['completed', 'review'].includes(record.status)) {
    message(`${record.status} · ${record.completed || 0}/${record.total || 1} points`);
    return;
  }
  try {
    const report = await api(`/api/runs/${ident}`);
    if (serial !== state.serial) return;
    state.report = report;
    if (report.cases.length === 1) {
      const spec = report.cases[0].specification;
      state.arc = spec.arc;
      state.corner = spec.corner;
      state.slew = spec.slew_ps;
      state.load = spec.load_ff;
      $('arc').value = spec.arc;
      $('slew').value = spec.slew_ps;
      $('load').value = spec.load_ff;
    }
    await choosePoint();
  } catch (error) {
    if (serial === state.serial) message(error.message);
  }
}
function runRows() {
  const panel = $('runs');
  panel.replaceChildren();
  for (const row of state.runs) {
    const button = document.createElement('button');
    button.className = 'run';
    button.setAttribute('aria-pressed', String(state.run === row.id));
    const name = document.createElement('span');
    const strong = document.createElement('strong');
    strong.textContent = row.label || `Local ${row.id.slice(0, 8)}`;
    const small = document.createElement('small');
    small.textContent = row.retained ? 'Retained native characterization' : row.created;
    name.append(strong, small);
    const status = document.createElement('span');
    status.textContent = row.status + (row.total ? ` · ${row.completed}/${row.total}` : '');
    button.append(name, status);
    button.onclick = () => {
      $('history').close();
      chooseRun(row.id);
    };
    panel.append(button);
  }
}
async function refresh() {
  const revision = ++state.listSerial;
  const rows = await api('/api/runs');
  if (revision !== state.listSerial) return;
  state.runs = rows;
  runRows();
  if (!state.run && rows.length) await chooseRun(rows[0].id);
  const active = rows.find((row) => row.id === state.activeJob);
  $('cancel').disabled =
    !active || !['queued', 'running'].includes(active.status) || state.cancellingTarget !== null;
  if (active) {
    $('job-feedback').textContent = ['completed', 'review'].includes(active.status)
      ? `Terminal evidence verified: ${active.status}.`
      : `${active.status} · ${active.completed}/${active.total} points${active.error ? ' · ' + active.error : ''}`;
    if (state.run === active.id && !state.report && ['completed', 'review'].includes(active.status))
      await chooseRun(active.id);
    else if (state.run === active.id && !state.report) message($('job-feedback').textContent);
  }
}
function selectEdge(edge) {
  state.edge = edge;
  if (state.zoom !== 'all') state.zoom = edge;
  render();
}
async function cancelActiveRun() {
  const target = state.activeJob;
  if (!target || state.cancellingTarget !== null) return;
  state.cancellingTarget = target;
  $('cancel').disabled = true;
  $('job-feedback').textContent = 'Requesting cancellation…';
  try {
    for (let attempt = 0; attempt < 3; attempt++) {
      // Keep the user's intent bound to this run, even if selection changes.
      const current = await api(`/api/runs/${target}/state`);
      if (!['queued', 'running'].includes(current.status)) {
        await refresh();
        return;
      }
      try {
        await api(`/api/runs/${target}/cancel`, { revision: current.revision });
        await refresh();
        return;
      } catch (error) {
        // Claiming a queued run can advance its revision between GET and POST.
        // Re-observe the same target; never retry network errors or other statuses.
        if (error.status !== 409 || attempt === 2) throw error;
      }
    }
  } catch (error) {
    if (state.activeJob === target) $('job-feedback').textContent = error.message;
  } finally {
    state.cancellingTarget = null;
    const active = state.runs.find((row) => row.id === state.activeJob);
    $('cancel').disabled = !active || !['queued', 'running'].includes(active.status);
  }
}
function setView(view) {
  state.view = view;
  $('wave-view').hidden = view !== 'wave';
  $('surface-view').hidden = view !== 'surface';
  $('zoom-controls').hidden = view !== 'wave';
  document
    .querySelectorAll('[data-view]')
    .forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.view === view)));
  render();
}
for (const id of ['history', 'source']) {
  $(`${id}-open`).onclick = () => $(id).showModal();
  $(`${id}-close`).onclick = () => $(id).close();
}
$('configure-open').onclick = () => {
  $('selected-condition').textContent =
    `${state.arc.toUpperCase()} / ${state.corner.toUpperCase()} / ${state.slew} ps / ${state.load} fF`;
  $('configuration').showModal();
};
$('configure-close').onclick = () => $('configuration').close();
$('arc').onchange = () => {
  state.arc = $('arc').value;
  choosePoint();
};
$('slew').onchange = () => {
  state.slew = Number($('slew').value);
  choosePoint();
};
$('load').onchange = () => {
  state.load = Number($('load').value);
  choosePoint();
};
document.querySelectorAll('[data-corner]').forEach(
  (button) =>
    (button.onclick = () => {
      state.corner = button.dataset.corner;
      choosePoint();
    }),
);
document
  .querySelectorAll('[data-view]')
  .forEach((button) => (button.onclick = () => setView(button.dataset.view)));
document.querySelectorAll('[data-zoom]').forEach(
  (button) =>
    (button.onclick = () => {
      state.zoom = button.dataset.zoom;
      if (state.zoom === 'all') render();
      else selectEdge(state.zoom);
    }),
);
$('edge').onchange = () => selectEdge($('edge').value === 'delay_rise_ps' ? 'rise' : 'fall');
$('cursor').oninput = () => {
  state.cursor = Number($('cursor').value);
  draw();
};
for (const id of ['wave', 'current'])
  $(id).onpointerdown = (event) => {
    const bounds = $(id).getBoundingClientRect();
    state.cursor = Math.round(
      Math.max(0, Math.min(1, (event.clientX - bounds.left - 54) / (bounds.width - 72))) * 1000,
    );
    $('cursor').value = state.cursor;
    draw();
  };
$('scope').onchange = () => {
  if ($('scope').value === 'grid') $('profile').value = 'standard';
  $('profile').disabled = $('scope').value === 'grid';
};
$('run-form').onsubmit = async (event) => {
  event.preventDefault();
  const serial = state.serial;
  $('submit').disabled = true;
  try {
    const accepted = await api('/api/runs', {
      key: crypto.randomUUID(),
      specification: selectedSpec(),
    });
    state.activeJob = accepted.id;
    await refresh();
    if (serial === state.serial) await chooseRun(accepted.id);
    $('configuration').close();
  } catch (error) {
    $('job-feedback').textContent = error.message;
  } finally {
    $('submit').disabled = false;
  }
};
$('cancel').onclick = cancelActiveRun;
new ResizeObserver(draw).observe($('wave').parentElement);
try {
  await document.fonts.ready;
  state.source = await api('/api/source');
  await refresh();
  render();
  setInterval(() => refresh().catch((error) => message(error.message)), 1000);
} catch (error) {
  message(error.message);
}

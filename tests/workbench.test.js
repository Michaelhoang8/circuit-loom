import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../web/app.js', import.meta.url), 'utf8');
function deferred() {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
}
function functionBody(name, next) {
  const start = source.indexOf(`async function ${name}(`);
  const end = source.indexOf(`${next}(`, start);
  assert.ok(start >= 0 && end > start);
  return source.slice(start, source.lastIndexOf('\n', end));
}
function sandbox() {
  const requests = [];
  const state = {
    serial: 0,
    run: 'first',
    point: null,
    arc: 'inv-a',
    corner: 'tt',
    slew: 80,
    load: 10,
    report: {
      cases: [
        { id: 'point', specification: { arc: 'inv-a', corner: 'tt', slew_ps: 80, load_ff: 10 } },
      ],
    },
  };
  const context = {
    state,
    render() {},
    message(value) {
      context.notice = value;
    },
    api() {
      const item = deferred();
      requests.push(item);
      return item.promise;
    },
  };
  vm.createContext(context);
  vm.runInContext(functionBody('choosePoint', 'async function chooseRun'), context);
  return { state, context, requests };
}

test('late point response cannot replace a more recent selection', async () => {
  const { state, context, requests } = sandbox();
  const first = context.choosePoint();
  const second = context.choosePoint();
  requests[1].resolve({ id: 'new', accepted: true });
  await second;
  requests[0].resolve({ id: 'old', accepted: true });
  await first;
  assert.equal(state.point.id, 'new');
});

test('point failure from a superseded selection cannot overwrite current feedback', async () => {
  const { state, context, requests } = sandbox();
  const first = context.choosePoint();
  state.serial++;
  state.point = { id: 'explicit' };
  context.notice = 'current';
  requests[0].resolve({ id: 'stale', accepted: false });
  await first;
  assert.equal(state.point.id, 'explicit');
  assert.equal(context.notice, 'current');
});

test('the actual shared-edge selector synchronizes edge views and preserves full-cycle zoom', () => {
  const body = source.slice(
    source.indexOf('function selectEdge('),
    source.indexOf('function setView('),
  );
  const snapshots = [];
  const context = {
    state: { edge: 'fall', zoom: 'fall' },
    render() {
      snapshots.push({ ...context.state });
    },
  };
  vm.createContext(context);
  vm.runInContext(body, context);
  context.selectEdge('rise');
  assert.equal(context.state.edge, 'rise');
  assert.equal(context.state.zoom, 'rise');
  context.selectEdge('fall');
  assert.equal(context.state.edge, 'fall');
  assert.equal(context.state.zoom, 'fall');
  context.state.zoom = 'all';
  context.selectEdge('rise');
  assert.equal(context.state.edge, 'rise');
  assert.equal(context.state.zoom, 'all');
  assert.equal(snapshots.length, 3);
});

test('actual readout rendering labels the selected edge and native recording duration', () => {
  const body = source.slice(
    source.indexOf('function render('),
    source.indexOf('async function choosePoint('),
  );
  const nodes = new Map();
  const node = (id) => {
    if (!nodes.has(id)) nodes.set(id, {});
    return nodes.get(id);
  };
  const point = {
    requested_stop_s: 1.05e-9,
    maximum_step_s: 5e-12,
    metrics: null,
    accepted: false,
    failures: ['Missing crossing'],
    rows: 221,
    display: { stride: 1 },
  };
  const context = {
    state: { point, edge: 'fall', zoom: 'all' },
    $: node,
    document: { querySelector: () => node('full-window'), querySelectorAll: () => [] },
    fmt: (value, digits = 2) => (Number.isFinite(value) ? value.toFixed(digits) : '—'),
    schematic() {},
    exports() {},
    sourcePanel() {},
    surface() {},
    draw() {},
  };
  vm.createContext(context);
  vm.runInContext(body, context);
  context.render();
  assert.equal(node('full-window').textContent, '1.05 ns window');
  assert.equal(node('delay').textContent, '—');
  point.requested_stop_s = 8e-9;
  point.metrics = {
    delay_fall_ps: 55.811,
    delay_rise_ps: 103.858,
    transition_fall_ps: 61.318,
    transition_rise_ps: 144.482,
    delivered_energy_fj: 35.859,
  };
  context.state.edge = 'rise';
  context.render();
  assert.equal(node('full-window').textContent, '8 ns cycle');
  assert.equal(node('edge').value, 'delay_rise_ps');
  assert.equal(node('delay').textContent, '103.86 ps');
  assert.match(node('delay-label').textContent, /rising output/);
});

test('voltage axis includes modeled undershoot, overshoot and rails with padding', () => {
  const body = source.slice(
    source.indexOf('function voltageRange('),
    source.indexOf('function plot('),
  );
  const context = {};
  vm.createContext(context);
  vm.runInContext(body, context);
  const [minimum, maximum] = context.voltageRange(
    [
      [0, 0, -0.2],
      [1, 1.6, 1.9],
    ],
    1.6,
  );
  assert.ok(Math.abs(minimum + 0.28) < 1e-12);
  assert.ok(Math.abs(maximum - 1.98) < 1e-12);
  const empty = context.voltageRange([], 1.8);
  assert.ok(empty[0] < 0 && empty[1] > 1.8);
});

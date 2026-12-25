import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loads, look, place, plan, real, score } from './time.js';

const book = JSON.parse(readFileSync(new URL('recorded.json', import.meta.url)));

test('a lookup lands on the measured times and goes straight in between', () => {
  const small = { handoffs: [0, 10], weights: [1, 3] }, values = [5, 9, 25, 29];
  assert.equal(look(small, values, 0, 1), 5);
  assert.equal(look(small, values, 10, 3), 29);
  assert.equal(look(small, values, 5, 2), 17);
});

test('each runner carries a wire and the next runner’s hand, and the last has no next', () => {
  const [a, , , d] = loads(book, 'tt', '1002');
  assert.equal(a, 8 + book.pins.tt.nand);
  assert.equal(d, 27);
});

test('both plans agree on the first runner, who gets a clean baton', () => {
  assert.equal(plan(book, 'ss', '2201', false)[0], plan(book, 'ss', '2201', true)[0]);
});

test('every race was run, and batons are passed in order', () => {
  for (const day of ['ff', 'tt', 'ss']) {
    assert.equal(Object.keys(book.races[day]).length, 81);
    for (const mix in book.races[day]) {
      const t = real(book, day, mix);
      assert.ok(t[0] > 0 && t[1] > t[0] && t[2] > t[1] && t[3] > t[2], `${day} ${mix}`);
    }
  }
});

test('counting slow handoffs beats adding up solo times', () => {
  const simple = score(book, false), careful = score(book, true);
  assert.equal(simple.off.length, 243);
  assert.equal(simple.off.filter((v) => v < 0).length, 240);
  assert.equal(Math.round(simple.average * 100), 21);
  assert.equal(Math.round(simple.worst * 100), 39);
  assert.equal(Math.round(careful.average * 1000), 14);
  assert.ok(careful.worst < 0.055);
});

test('hot days with weak power are slower than cold ones with extra', () => {
  for (const mix in book.races.tt) {
    assert.ok(real(book, 'ff', mix)[3] < real(book, 'tt', mix)[3]);
    assert.ok(real(book, 'tt', mix)[3] < real(book, 'ss', mix)[3]);
  }
});

test('a runner is on the line exactly when the baton is passed', () => {
  assert.equal(place([10, 30, 40, 80], 0), 0);
  assert.equal(place([10, 30, 40, 80], 10), 1);
  assert.equal(place([10, 30, 40, 80], 20), 1.5);
  assert.equal(place([10, 30, 40, 80], 99), 4);
});

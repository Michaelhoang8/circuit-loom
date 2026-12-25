// Works out how long a relay takes from each runner's solo times. No page code in here.

const between = (list, x) => {
  let i = 0;
  while (i < list.length - 2 && x > list[i + 1]) i++;
  return [i, (x - list[i]) / (list[i + 1] - list[i])];
};

// Solo times were only measured for some handoffs and weights. Go in between for the rest.
export function look(book, values, handoff, weight) {
  const [i, a] = between(book.handoffs, handoff), [j, b] = between(book.weights, weight), n = book.weights.length;
  const at = (r, c) => values[r * n + c];
  return (1 - a) * ((1 - b) * at(i, j) + b * at(i, j + 1)) + a * ((1 - b) * at(i + 1, j) + b * at(i + 1, j + 1));
}

// What each runner carries: their own wire, plus the next runner's hand.
export function loads(book, day, mix) {
  return [...mix].map((w, i) => book.wires[w] + (i < 3 ? book.pins[day][book.team[i + 1]] : 0));
}

// Handoff times for the whole team. careful = false pretends every handoff is perfect.
export function plan(book, day, mix, careful) {
  let handoff = book.handoffs[0], total = 0;
  return loads(book, day, mix).map((weight, i) => {
    const solo = book.solo[day][book.team[i]][i % 2 ? 'rises' : 'falls'];
    total += look(book, solo.time, handoff, weight);
    if (careful) handoff = look(book, solo.sweep, handoff, weight);
    return total;
  });
}

export const real = (book, day, mix) => book.races[day][mix].passed;

// How far off a plan is, over every race.
export function score(book, careful) {
  const off = [];
  for (const day in book.races) {
    for (const mix in book.races[day]) {
      const finish = real(book, day, mix)[3];
      off.push((plan(book, day, mix, careful)[3] - finish) / finish);
    }
  }
  const size = off.map(Math.abs);
  return { off, average: size.reduce((a, b) => a + b, 0) / size.length, worst: Math.max(...size) };
}

// Where a runner is at a moment, from 0 at the gun to 4 at the line.
export function place(passed, now) {
  let start = 0;
  for (let i = 0; i < passed.length; i++) {
    if (now < passed[i]) return Math.max(0, i + (now - start) / (passed[i] - start));
    start = passed[i];
  }
  return passed.length;
}

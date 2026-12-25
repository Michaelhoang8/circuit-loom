# Four switches, one relay race

Inside a chip, one switch flips the next, which flips the next. How long does the whole team take? Adding up their solo times says 21% too little on average. This shows where the rest goes, and how chip designers get it back.

![Three relay teams lap a running track, then their finish times and every race on one chart](docs/images/relay.webp)

**Try it:** download [`relay/index.html`](relay/index.html) and open it. It’s one file and works offline.

Give each runner a short, medium or long wire, pick a hot or cold day, and race. There are 243 races, and every one was run in a real circuit simulator with the published models for SkyWater’s chip process.

- **Plan 1** adds up what each runner does alone. It was early in 240 of 243 races, by up to 39%. Set the clock by it and the chip reads the answer before it’s ready.
- **Plan 2** also counts how slowly each baton arrives. It was off by 1.4% on average, and 5% at worst.

## The switch timer

Where do solo times come from? This is the bench that measures them. Pick a switch, how slowly it’s pushed and how much it has to fill, and see its voltages.

![The switch timer: a switch, its settings, and its voltage over time](docs/images/timer.webp)

It comes with 81 finished runs. You only need Python 3.13:

```sh
python run.py --port 8923
```

Open http://127.0.0.1:8923. To run your own, get the simulator first with `python scripts/bootstrap.py`, which downloads ngspice 47 and checks it. Linux also needs a C compiler, make, bison and flex.

- **Every time is measured twice,** by the simulator and by separate code that reads the voltages.
- **Bad runs are refused.** Stop one too early and you get a reason, not a number.
- **Cancel means cancel.** A stopped run can never export a result.
- **Timing tables export as Liberty files,** the format chip design tools use. A separate reader checks all 324 values.

There’s also a small [logic bench](docs/LEGACY.md) at `/legacy`, where you can wire up adders and counters.

<details>
<summary><b>Good to know</b></summary>

- These are simulations. Nobody measured a chip.
- The switches are one inverter and one NAND gate. A real library has hundreds of cells.
- Wires only store charge here. Real ones also resist the current, which slows things down more.
- The relay races one direction only: the first input goes from off to on.
- The races used ngspice 42 and the bench uses 47. Their solo times agree within about 1%.
- More: [how it’s built](docs/ARCHITECTURE.md), [how to run it](docs/RUNBOOK.md), [where the models come from](docs/PROVENANCE.md), [what the checks cover](docs/CI.md).

</details>

## Checking it

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests
node --test
```

The headline numbers are worked out twice, once by the page and once by a Python test that does its lookups another way. `python -m relay.record` runs all the races again if you have ngspice.

Code: [MIT](LICENSE). SkyWater’s models are [Apache-2.0](docs/PROVENANCE.md). Fonts: Graduate and Instrument Sans, under the SIL Open Font License.

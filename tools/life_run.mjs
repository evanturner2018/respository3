// Runs the residents' simulation (site/app/life.js, the viewer's own copy) on a world file that tools/residents.py
// prepared, to the end of its days, and prints JSON: {trace, checks, report, end}. `end` is what the tests need beyond
// the trace: where each hauled piece was stacked, and how many hauls each resident made.
//
//     node tools/life_run.mjs site/kit/residents/intersection.world.json [seed]
import { readFileSync } from "node:fs";
import { Life } from "../site/app/life.js";

const [path, seed = "0"] = process.argv.slice(2);
const life = new Life(JSON.parse(readFileSync(path, "utf8")), Number(seed));
life.advance(Infinity);
process.stdout.write(JSON.stringify({
  trace: life.trace,
  checks: life.checks(),
  report: life.report(),
  end: {
    stack: life.stack.map((s) => ({ p: s.p, yaw: s.yaw, piece: s.piece })),
    hauled: Object.fromEntries(life.res.map((r) => [r.id, r.hauled])),
    problems: life.problems,
  },
}));

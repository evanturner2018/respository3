# Functional placement

Lays out a place (a room, a shop, a street corner) from one data file, so that every object sits where its function
puts it and says what it serves and why, and every service a fixture needs runs through its own branch and shared
mains to where the service enters or leaves the place. The café corner (`tools/data/cafe_corner.json`) is the first
place built this way; `tests/placement/demo_place.json` is the smallest complete one, and the template to copy.

```
python3 tools/place.py tools/data/<place>.json                      lay out, check, write scene/records/runs
python3 tools/place.py tools/data/<place>.json --trace <row|id>     what feeds it, step by step, to the outside
python3 tools/place.py tools/data/<place>.json --plan plan.png [--trace <row>]   top view, runs coloured by service
python3 tests/test_placement.py                                     the layers' tests
```

`--dry` writes nothing into `site/`. The build exits 1 on any FAIL line.

## Layers

Each layer reads only what the layers before it made.

| Layer | File | Does |
|---|---|---|
| 1 rules | `rows.py` | places rows of parts: fixed, at, line, run, attach, on, scatter |
| 2 routing | `services.py` | mains, and one branch per fixture port |
| 3 needs graph | `graph.py` | what feeds what, back to the outside; audits ports and chains |
| 4 checks | `checks.py` | code rules (clear, apart, within, run_length, separate), clashes, tees |
| 5 output | `output.py` | the layout for the viewer, world records, runs for the runs kit |

`model.py` holds the place and its records, `geom.py` the maths, `plan.py` the top-view drawing.

## The data file

Metres, three.js axes (Y up, the place's own frame). Keys run top to bottom in this order.

**place**: `id`, `kit` (the kit most parts come from), `runs_kit` (the kit `tools/build_runs_kit.py <place>` builds
from the runs; leave it out to lay out and trace before any pipe is modelled), `strict` (audit findings fail the
build; set it on every new place), `plan_note` (which way the plan faces, default "street at the bottom").

**context**, **materials**: free notes copied into the records (materials: density, what burns). Places carry no
age or destruction for now (DESIGN.md §8): what happens to a place over time is left to the game's simulated systems.

**parts**: per part, what the kit can't know: `kit` (if not the place's), `material`, `tags`, `mass_kg`,
`place_by: "origin"`, `structure` (clear zones ignore it). The kit's `kit.json` gives each part `size` and, written by
`tools/kitlib.py`, its function data: `ports` (`{name: [x, y, z]}`, where a service connects), `surfaces`
(`{name: [x0, x1, z0, z1, y]}`, where things stand), `mount` (height above the floor), `pivot_at`, `origin`, `flush`
(covers and grates set into the surface: clear zones ignore them, since they are walked over), `hole` (the plan size,
along its own x and z, of the opening it needs in a walk that `paving` rows lay round it).

**layers**: `[{id, rows: [...]}]`. A row places one kind of thing for one function. Every row has `id`, `why`, and
`serves`: a need (`"customers"`), a record of another row (`{"row": id, "n": 0}`, or `{"row": id, "each": true}` for
one each), or for attach and on rows the record it's attached to. `part` is a name or `[[name, weight], ...]`; an
attach row's may also map the parent's part to its own (`{"front_shop": "facade_a", ...}`: a shopfront for each kind
of bay; parents whose part isn't listed get nothing). Options:
`count` (n or `[lo, hi]`), `chance`, `chance_parent`, `scale`, `locked`, `wall` (comes forward by half its depth),
`open` (ports left unconnected on purpose). One kind key each:

| Kind | Value |
|---|---|
| `fixed` | `[part, ...]` modelled in the place's frame, set at their `pivot_at` |
| `at` | `[[x, y, z, yaw, tilt], ...]` spots (y is the floor; mount is added) |
| `line` | `{from, to, pitch or count, skip, yaw, jitter}` |
| `run` | `{from, to, yaw, parts: [part, ...], up}` laid end to end, each centred on its kit width; the widths must fill the run (walls of masonry bays). A part may be `{part, why, storeys}`: one lot's front in a street wall, with its own reason and how many storeys its building has. `up: {step, count}` lays the whole run `count` times, each `step` higher (a blank wall several storeys tall) |
| `attach` | `{to: row, offsets: [[x, y, z, yaw]], jitter, slide, up}` in each parent's frame. `up: {step, each}` repeats the offsets on a parent that has `storeys`: `each: "floor"` on every floor above its ground storey, each `step` higher; `each: "roof"` once, on the roof over its top floor |
| `on` | `{of: row, surface, yaw, turn, prefer: back/front/left/right, depth, margin, min}` packed on a surface |
| `scatter` | `{region: [x0, z0, x1, z1], y, tilt: [...]}` |
| `paving` | `{from, to, out: [x, z], width, ends, holes, holes_of, curb: {part, from, to}}`: a walk laid flag by flag by `tools/paving_layout.py`'s rules (`tools/data/paving.json`), from `from` to `to` along the building line and `width` out from it toward `out`, up to the curb's back. Each building's frontage (`ends`: metres along the walk) is divided into flags near 5 ft; the flags are cut round `holes` (`[u0, u1, v0, v1]`, metres along the walk and out from it) and round the openings the records of the rows in `holes_of` need (their part's `hole` size, else their box). Each flag is a record of the row's part, scaled to its piece and turned at random where its shape allows; `curb` lays the curb's stones beyond the walk, `from` and `to` metres along it (or `runs: [[from, to], ...]` where driveways break it), each scaled to its length less a joint. Ids `<row>/f<row>-<col>[a-h]` and `<row>/k<n>` (`k<run>-<n>` after the first run) |

Ids are positional (`<place>/<row>/<nn>`, or `<parent id>/<row><nn>` under a parent) and each row draws from its own
seeded stream, so editing one row never moves or renames another.

**mains**: listed upstream first. `id`, `service`, `size_in`, `material`, `axis` (`x`, `z`, or `y` for risers and
stacks), `path`, `why`, and how it connects:

| Key | Means |
|---|---|
| `from` | tees off an earlier main (square route from the tee to the path's first point) |
| `to` | ends on an earlier main (`straight`, or square with `first`): a kitchen drain into the building drain |
| `start`, `end` | begins or ends at a record's port, `{row, n, port}`: a heater's outlet, a meter's inlet |
| `at` | a receptor: a fixture's own inlet that other runs end over (a floor sink's rim) |
| `joins` | runs into another main without a tee (a stack into the building drain's head); topology only |
| `outside` | where the service enters or leaves the place, in words; every chain must end at one |
| `draw: false` | traced but not modelled (a panel's bus) |

**branches**: one run per fixture port, never shared. `id`, `main`, `to` (row or rows: one branch per record), `port`,
`service`, `size_in`, `material`, `level` (the height it runs at), `first` (`x` or `z`), `drain: true` (runs from the
fixture down to its main), `end` (the fitting: stop, valve, trap, airgap, box), `why`.

**checks**: `clear` (`{id, rect: [x0, z0, x1, z1], y, allow, why}`: nothing in the zone), `apart` (`{a, b, min}`:
box to box in plan; with `"centres": true` from each part's origin, else its pivot, for rules measured from a
trunk or a pole), `within` (`{a, b, max}`, from `port_a` to `port_b` if given), `run_length`
(`{branch, max, from_source}`), `separate`
(`{a, b, min, cross, above}`: runs of `a` at least `min` from runs of `b` in plan, outside to outside, or where closer
(crossing or alongside), at least `cross` apart in height with `above` (`a` or `b`) on top; water lines from sewers.
Mains are named by id, branches by their row). Always run: no pipe through another, every branch on its own main, and the needs audit.

## The needs graph

Every placed thing gets a chain of steps toward the outside (`graph.py`):

- a branch leads to its main;
- a supply main (cold, hot, gas, steam, power) leads back through `from`, or `start` to the record it starts at, which
  leads on through that record's own inputs: a hot main leads to the heater, the heater to its cold branch and circuit;
- a drain or vent main (`graph.OUT`) leads on through `to`, the same-service mains that tee off it, and the record
  a receptor (`at`) or an `end` sits at, which leads on through its own outlets;
- a `within` check between two ports connects them: an appliance's cord (`port_a` on the appliance, `port_b` on its
  outlet), a relief over a drain. `port_b` is the end toward the outside;
- a port with nothing else on it that sits on a run's path (within 2 cm) is on that run: valves, meters, backflow
  preventers.

The audit then asks for every port of every placed part to be connected (or listed in its row's `open`), none fed by
two runs, and every main's chain to end at an `outside`. It reports where chains end rather than every main that leads
there. In a strict place these are FAILs, otherwise notes.

## Outputs

Into `site/kit/<kit>/scenes/`: `<place>.json` (a kitbash-scene layout, each object with its record id),
`<place>.records.json` (records with what they serve and why, the kept checks, and `trace`: the graph as `next` steps,
`outside` ends and port-to-port `links`), `<place>.runs.json` (the runs, for the runs kit).

The records are also what the game reads: these layers lay out places, and Unreal's PCG only spawns their records
(DESIGN.md §9, decided 2026-12-17). Treat the record format as the contract with the game: change it on purpose, in
step with the game's side.

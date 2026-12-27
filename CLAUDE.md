# Notes for Claude

Phone-first kitbash pipeline. The owner works mostly from an iPhone, so keep everything usable
in mobile Safari and keep changes small and reliable. Prototype stage: prefer simple over clever.

## Conventions
- Units are metres. Blender is Z-up; glTF/three.js is Y-up (the glTF exporter converts).
- Part pivot = bottom centre. Front faces -Y in Blender, which is +Z in three.js.
- Modular sizes snap to a 0.5 m grid; walls are 2 m wide x 3 m tall.
- No authored age or destruction for now (DESIGN.md §8): build parts and places as left, with no aged, damaged or
  ruined variants and no decay states. They come later, from the game's simulated systems, or by hand only where those
  don't produce them. Exceptions: the masonry kit's Damaged and Ruined bays, and some handcrafted ruins.
- Materials are named `<kit>_<name>` and shared by name across a kit's parts in the viewer.
  Sci-fi: plain PBR (`scifi_hull`, `scifi_dark`, `scifi_accent`, `scifi_glow`, `scifi_glass`).
  Alley: tiling procedural grime textures (concrete, ground, worn paint, rust, metal) + neon/glass/wet materials.
  Masonry: composite parts (ImmSim's recipe + deltas model): `tools/data/masonry.json` holds the brick, material numbers and
  bays; `tools/masonry_layout.py` lays bricks out in integer mm and checks the bay tiles exactly. Solid common bond: front (`s`) and back (`b`)
  wythes plus header (`h`) courses, no backing. Brick ids are `<bay>/c<course><s|b|h><slot>`. Storey bays (4.5 m, 60
  courses) tile end to end into walls; front bays carry openings whose `use` (shop, door, window) says what fills them.
  The floors above are 3 m bays (40 courses) stacked on them (upper storeys with windows for fronts and backs, side
  and blank bays), back walls have their own ground-storey bays with a door, and parapets are capped by their
  `coping` (stones through the wall, proud of both faces).
  Kits build on the base kits instead of modelling their own brick: a place lays walls from bays (a `run` row), and a
  kit's parts dress them (the street kit's shopfronts read their bay's openings from masonry.json).
  Street: ground parts (sidewalks, corner, roads, trench, hose) in the café's frame (`place_frame`, see build_cafe_kit.py);
  real-size tiling textures (`tile=`: sidewalk flag 1.524 m, asphalt 3 m); `street_glow_*` go dark with Power off.
  The plan is in feet (a 12 ft walk on the 28 ft avenue, a 10 ft walk on the 26 ft side street).
  Both roads are crowned: `road_y(x, z)` is the road's height over its gutters, `slab(..., lift=road_y, cuts=...)`
  follows it, `paint()` drapes markings on it, and café rows on the road are placed at it. `BASINS` (catch basins) cut
  their grates' holes in the gutters and roads.
  Its facades are shopfronts for the masonry front bays, in the bay's frame (pivot at the bay's), placed on their bay.
  Paving: walks and corners are composites (recipe + deltas, like masonry). `tools/data/paving.json` holds the flag
  (5 ft, 4 in; 7 in in a corner quadrant), the granite curb stone (12 ft straight, 3 to 8 ft curved) and their rules,
  with sources; `tools/paving_layout.py` lays them out and checks them (run it alone to see the checks): each
  building's frontage (`frontage_ends`, from a place's wall runs) divided into flags as close to 5 ft as possible,
  openings' ends as joints, curbs from one curb return's tangent point to the next, a corner as its own pour with a
  cast ramp each side. The street kit builds them (`lay_walk`, `lay_curb`, `flag`, `curb_stone`, `band`): each flag is
  its own piece whose top's UVs span its own cell, so the flag texture's joint frames it; paved parts use `uv: "own"`
  and call `paving_uvs()` last. kit.json `composites` lists each paved part's children, ids and checks; the flag and
  the curb stone are parts too. A place can also lay its walks flag by flag, each flag its own record: a `paving` row
  (tools/placement/README.md) with the street kit's `curb_stone` and `flag` to `flag_d` (one flag, each with its own
  cell of the flag texture, mixed so neighbours differ).
  Terrain: tiles from ImmSim's own ground generator (`tools/generate_ground.py`, a copy of the game repo's; keep them in step)
  run on `tools/data/terrain.json` (the generator's intent format, centimetres). M_Ground's layers (sediment, mud, soil,
  grass, rock, scree, plus gravel and moss) are baked from its masks into one texture per tile (`terrain_<tile>`); stones,
  boulders, outcrops and driftwood are placed by the same masks, each sitting on the ground under it; rock faces get ledges in the
  mesh. The bands in `layers` approximate M_Ground's; final ground looks are judged in Unreal.
  Tiles are solid and diggable too (ImmSim's chunked ground): `solid` in terrain.json (25 cm cells, 8 m chunks of
  32 cells, cover depths, rock beds and ledges) and its `materials` table (density and swell, with sources) build one
  volume per tile, `<tile>.vol` = zlib(int8 signed distances in 1/128 m, then uint8 materials: 0 air, else 1 + the row
  in kit.json `solid.materials`), x fastest, then y, then z (three.js axes, metres, origin `[-16, 0, -16]`).
  The block's sides and top are air and its bottom layer solid. A site's `records` (the cliff's subway `tube`) are
  cut in after the beds. kitlib's per-part `manifest` option puts `volume` in the part's kit.json entry.
  Nature: composite plants (recipe + deltas, like masonry). `tools/data/nature.json` holds leaf templates (outline,
  lobes and teeth, fold, droop, with sources), species (growth rules with `bends` and `zigzag_deg` for where, how much
  and which way branches turn, `stages` by `until` age, height, spread and trunk width by age, with sources) and parts
  (species, age, seed, rule deltas, `why`, and `replaces` or `fits` for the part it stands in for or sits on).
  `tools/nature_layout.py` (numpy, no Blender) grows each part and checks it: branches in a crown envelope,
  pipe-model radii fitted to the trunk width, ivy by space colonization over a masonry bay's face; run it alone to see
  the checks. `tools/build_nature_kit.py` meshes the layout. Leaves are instances: each species has `VARIANTS` (6)
  leaf meshes, and a part's leaves are copies of them (kitlib: a builder's `instances` list becomes nodes with
  `EXT_mesh_gpu_instancing`, glTF parts only; each copy's tint goes in `_COLOR_0`). The viewer's crop keeps whole
  copies and its Export writes them out as plain geometry (Unreal's glTF importer doesn't read the extension).
  Child ids are `<part>/b<path>s<segment>` (bark),
  `<part>/l<path>-<k>` (leaf), `<part>/f<path>-<k>` (fruit); kit.json `composites` holds each part's counts, mass and
  checks. Nature materials use kitlib's `vcol=True` (base colour times the COLOR_0 attribute, which holds how open each
  spot is to the sky, standing in for shadows), so every mesh made with them must carry that attribute. Ivy parts are
  built in their masonry bay's frame (not recentred). The build writes `scenes/gallery.json`; change `gallery()`,
  never the file.
  Café (`cafe`, `cafe_runs`): a generated place. `tools/place.py tools/data/cafe_corner.json` places every object
  from rows that say what it serves and why, routes each fixture's own supply, drain and circuit off shared mains, traces
  every service to where it enters or leaves, runs the checks (clearances, code distances, no pipe through another) and
  writes the scene and records to `site/kit/cafe/scenes/`. `tools/build_runs_kit.py cafe_corner` then builds one part
  per run (`cafe_runs`, place frame); rerun the layout after it so run records pick up their pivots. Edit the data,
  never the scene files. Its brick walls and the neighbours' fronts are masonry bays laid by the data; the café kit
  only lines them (plaster, tile) and fits their windows. Its plants and street trees are nature parts (a parts
  entry with `"kit": "nature"`, placed by their root with `place_by: "origin"`).
  Intersection (`intersection`, `intersection_runs`, and the building kits `tavern`, `rowhouse`, `loft`, `quonset`,
  `salvage`): a second generated place, one dense four-way crossing on the café corner's streets (its walks, curbs and
  crowned roads turned onto each corner; `tools/build_intersection_kit.py` imports the street kit's builders and
  asserts the widths match). Five building types, each its own structure, plan, entry, roof and services: a corner
  tavern and an Italianate stoop rowhouse share the north-east corner, a cast-iron store and loft is north-west, a
  Quonset repair garage south-east, and a salvage yard with its watchman's hut south-west.
  `tools/intersection_data.py` writes `tools/data/intersection.json` from each building's own frame (change the
  script, never the JSON; it reads masonry.json and the kits' kit.json, so rebuild a kit before rerunning it), then
  `tools/place.py` lays it out as for the café. A building kit is everything about its building that isn't brick,
  piece by piece in the building's frame (`pivot_at`, placed with `place_by: "origin"`): front pieces, floors, stairs,
  partitions, windows, doors, roof and its own fixtures; its brick walls are masonry bays laid by the data (bays made
  for a building are named for it, `tav_front`). `tools/buildlib.py` holds the pieces the building kits share (sash
  windows, doors, stairs, rails, decks, columns, cornices, corrugated sheet, partitions with doorways, brick and
  ashlar laid piece by piece). Furniture and fixtures come from the café, rowhouse, salvage and alley kits. The data's
  parts are keyed by part name, so a new part's name must not repeat another kit's (the salvage kit's radiators are
  `salvage_radiator`). Every flag and curb stone is its own record of the paving layer, which comes last so it is cut
  round everything placed before it.
  Residents (`residents`): anything that lives in a place that already exists (people, a raccoon), each moved only
  by its needs (DESIGN.md §6.5). The simulation is `site/app/life.js`, one copy: the viewer runs it live as its
  clock plays (the drawer's Live tab), and `tools/residents.py tools/data/residents.json` runs it with node
  (`tools/life_run.mjs`) to check it. What it needs from the place's geometry is prepared by that Python tool:
  `site/kit/residents/<place>.world.json` (the data, the records used, each offer's spot, and per kind every walk
  between those spots: its length by `[from][to]`, and for each pair (from before to) its path as cells `[x, layer,
  z]` flattened, walked back reversed) and `kit.json` (the place listed as a live scene, `live: <world file>`); edit
  the data, never those files. Seed 0 runs the data as written; a new run shuffles starting needs by its seed. The
  sim knows no kind by name: a kind in the data's `kinds` is a `body` (size, speed, and the
  head room, knee, step and gap its own walkable ground is built for; `open` parts it passes), `needs` (levels that
  drain over `awake_h` and `asleep_h` hours, null for none; `held` amounts like money, whose level is the amount over
  the resident's `enough`; `with_h` fills near others of its kind; `low` is the word its reasons use), a
  `body_clock`, `near_m` (how far others count as near) and `checks` (rows: hours a day, times a day, hours, hours
  near others, or `apart_from` kinds). Each service names the kinds it's `for`, its parts (`kit/part`), where they
  must serve (`at`: "home" is the place the resident's home record serves, else a record's `serves`, or "any"), the
  needs its `urge` meets (with weights), what it takes or gives once (`start`) and by the hour (`per_h`): a need, a
  holding or a place stock, by name; and opening `hours`. A bed with `sides_m` sleeps two; `own` is only the
  resident's own home (bed or den); a `shift` is a job its resident comes back to until it closes; a `crowd` scales
  an offer by who (`who` kinds) is near its spot, up for company, down for a wary animal; a `haul` service moves
  placed records (wheels each piece to a scale and a load-out stack). Reasons are made from the data's words.
  Walkable ground comes from the scene's own geometry, per kind (`tools/navgrid.py`, `--png` draws it): 20 cm
  cells, the body's head room and step, parts matching `open` left out, `place.keep_out` boxes (where hauled pieces
  are set down) filled. The run writes trace format `kitbash-residents` v2 as it goes (`seed`; the act under way has
  a null end): `kinds` `[{id, label, size: [w, h, l], needs:
  [{id, label, unit?}]}]`, `residents[].kind`, `.enough` (by held need), `.track` keys `[t, x, y, z, pose, yaw]`
  (seconds; pose 0 stand, 1 sit, 2 lie; yaw faces the way it walks; the viewer moves straight between keys, so a
  resident holds a pose by a key at each end), `acts` `[start, end, label, record id, why]`, `needs` samples every
  `sample_s` (in the order of its kind's `needs`; held ones in their unit) and `moves` `[{id, keys: [t, x, y, z,
  turn]}]` (a placed record's pivot, and its turn about Y from how it was placed; before its first key it's where it
  was placed). The viewer draws a kind taller than long standing, else lying along its heading, each resident in a
  bright colour of its own, flying a flag with its name on a pole from its head up to one height above the place's
  highest point (so every name reads on one level and its pole leads down to it). After changing the sim, the data
  or the place, rerun the tool, then `python3 tests/test_residents.py`.
- A kit.json may carry `looks`: style presets the viewer applies to the kit's shared materials
  (`{id, label, materials: {"<name or prefix*>": {roughness, metalness, emissiveIntensity, opacity, envMapIntensity,
  color: "#rrggbb"}}}`). The first look is the default, applied on load (usually the kit as built, `materials: {}`).
  Keep emission modest (about 1-2.5): the viewer has no bloom, so strong values clip to white. Glow colours should be
  saturated in linear terms: the filmic tone mapping washes pale ones out to white.
- A kit.json may carry `vary` (`{"<kit>_<name>": "blend" | "turn"}`, written by kitlib from textures.py's `@tiling`
  makers): materials whose tiling textures the viewer draws with their repeats broken up (`vary.js`). "blend" puts each
  tile at its own random offset and blends the seams (grime, paint, asphalt); "turn" mirrors and tones each tile in place
  (one cell of a pattern, like a sidewalk flag). Regular patterns (brick, tile, tin) carry neither. `@tiling` makers'
  noise also has no features over a third of a tile, so no tile has one big blotch in the same spot as the next.
- A kit.json may list `scenes` (`[{id, label, note, file, looks?}]`, files relative to the kit): ready-made layouts.
  Every kit's scenes are listed under Example scenes at the top of the drawer, whichever kit is selected; `looks`
  (`{kitId: lookId}`) overrides the file's, so one layout can be listed again as another view (the café's services
  traced). Opening one selects its kit, frames that kit's parts and replaces the scene as one undo step.
  `?scene=<id>` in the viewer's address opens one straight away (send these links for reviews).
- Every kit lives in `site/kit/<kit>/` with a `kit.json` manifest (`size` is [x, y, z] in three.js axes, metres).
  To add a kit, also list it in `site/kit/index.json`. It then shows up in the sidebar.
- Scene layout format (`kitbash-scene` v1): `{objects: [{kit, part, p: [x,y,z], q: [x,y,z,w], s}]}`, metres, Y-up.
  `s` is a number when uniform, else `[x, y, z]` along the part's own axes (width, height, depth).
  Cropped parts also carry `c` (clip planes `[nx, ny, nz, constant]` in the part model's own space, inside = positive)
  and `o` (model offset that puts the pivot at the cropped piece's bottom centre). `crop.js` re-cuts them on load.
  Locked parts carry `l: 1` (not pickable in the viewport; still exported). A layout may carry `looks: {kitId: lookId}`.
  Generated parts may carry `id` (their record id, shown in the objects list) and `why` (the reason they're there, shown
  under the selected part's name); both round-trip. Duplicates drop them.
  Dug solid ground carries `v`: `{"x<cx>y<cy>z<cz>": base64(deflate(the chunk's distances, then its materials))}`,
  only chunks that differ from the tile as built. A chunk owns its 32 samples per axis; the last one also the block's last.
  The editor autosaves it in localStorage. Exported `.glb` scenes carry it in the root node's extras as `kitbashScene`,
  so a returned export can be rebuilt or edited exactly.

## Working rules
- `site/` is deployed as-is to GitHub Pages by `.github/workflows/pages.yml` on push to main. No build step.
- Viewer code (`site/app/`), one job per file:
  - `main.js` start-up and wiring; `viewport.js` renderer/scene/camera/framing; `store.js` localStorage (+ debounce);
    `feedback.js` toasts and the global error handler; `dispose.js` freeing GPU memory.
  - `editor.js` placed parts, selection, touch drag, transforms, crop/lock, layout save/load, undo. Async edits run
    one at a time through its internal queue.
  - `kits.js` kit index + manifests + cached models; `localkits.js` device-only kits in IndexedDB;
    `importer.js` picked files (Fab .zip, .glb/.gltf/.fbx/.obj) to normalised parts (metres, bottom-centre pivot,
    PBR, textures capped at 2048 px, LOD0 only). Imported kits never leave the device; their ids start `local_`.
  - `crop.js` geometry clipping + the crop box tool; `exporter.js` scene .glb + share sheet.
  - `life.js` the residents' simulation (no DOM or three.js; node runs it too); `residents.js` runs it live and
    draws it (bright capsules, name flags on poles above the place, the clock); `ui/residents.js` its panel, which
    folds down to its top row and back up while the residents carry on. Never saved with the scene or exported; they
    leave only when their place does. A piece they move is drawn by a stand-in
    that shares the placed part's geometry (taken out of the group before it's freed) while the placed part is
    hidden (layer 0 off: not drawn or picked, still saved and exported where it stands).
  - `vary.js` breaks up tiling textures' repeats for the materials in kit.json `vary` (a shader patch; viewer only).
  - `ground.js` solid ground: meshes a part's volume per chunk (surface nets), digs, saves changed chunks as `v`,
    drops loose rubble into holes, and shades how open each spot is to the sky in vertex colours (no shadows here).
  - `ui/` DOM only: `library.js` (kits, looks, scenes, tray, import), `sidebar.js` (drawer, objects list), `inspector.js`
    (selection tabs; buttons are data-driven via `data-act`), `toolbar.js` (top bar, export sheet).
  Pointer handler order matters: TransformControls (touch handles) and CropTool, then the Editor, then OrbitControls.
  Create them in that order (see main.js).
- Memory: geometry made for one placed part (crops) is marked `geometry.userData.owned` and freed when the part goes,
  with its instanced meshes' per-copy buffers;
  anything loaded only for a moment (imports, thumbnails) goes through `disposeTree`.
- Security: `index.html` has a Content-Security-Policy that only allows this site's own files plus blob:/data:.
  It allows the inline import map by hash; if you edit the import map, update the hash (tests/e2e.py checks it).
  Never use `innerHTML` with text from files or kits; use `textContent`.
- three.js is vendored in `site/vendor/three/` (r170). Import it via the importmap in `index.html`; don't add CDN links.
- Kits are generated by `tools/build_<kit>_kit.py` with the `bpy` pip module (`import bpy` before `bmesh`/`mathutils`),
  on top of `tools/kitlib.py` (materials, geometry helpers, bevel/UV/export/thumbnails/kit.json) and `tools/textures.py`
  (seamless procedural textures). Regenerate kits from the scripts rather than editing model files by hand.
  Sci-fi parts are self-contained `.glb`; the alley kit is `.gltf` + `.bin` per part with one shared `textures/` folder
  (`run(..., fmt="gltf")`), so textures are stored once. `recenter=True` puts each pivot at the bottom centre.
  A wall or slab cut into boxes (round holes) is laid on one grid and joined with kitlib's `weld()`, so no seam lines
  show where boxes meet; `run(..., crease=50)` shades unbevelled boxes flat.
- Lighting (Day/Night in the sidebar) is a viewing aid only and isn't exported.
- Before pushing viewer changes run `python3 tests/e2e.py` (phone-size browser tests; `tests/make_fixtures.py` once
  for the import fixtures). Add a scenario when you add a feature.
- Places (a room, a shop, a street corner) are laid out from `tools/data/<place>.json` by `tools/place.py`, through the
  functional placement layers in `tools/placement/` (data format and rules in its README.md): every row says what it
  serves and why, every fixture port gets its own branch to a main, and every service chain ends at an `outside`.
  `--trace <row>` prints what feeds a part; `--plan plan.png` draws the runs from above. After changing the layers run
  `python3 tests/test_placement.py`.

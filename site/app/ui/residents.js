// The residents panel: play, pause, speed and a time slider for the residents' days (run live as the clock goes),
// a new run, and one row per resident (a dot in its colour, as its body and flag are drawn) with what they're doing,
// why, and their needs. Tapping a row frames that resident. It folds down to its top row and back up; the residents
// and their flags stay either way, and leave only with their place.
const $ = (id) => document.getElementById(id);

function clockText(t) {
  const d = Math.floor(t / 86400), s = Math.floor(t % 86400);
  const hh = String(Math.floor(s / 3600)).padStart(2, "0"), mm = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  return `Day ${d + 1} · ${hh}:${mm}`;
}

const SPEED_LABEL = { 60: "1 min/s", 600: "10 min/s", 3600: "1 h/s" };

export function initResidents(app) {
  const res = app.residents;
  const box = $("residents");
  let rows = [];
  let drawn = 0;
  let folded = false;

  function fold(on) {
    folded = on;
    $("resMore").hidden = on;
    $("resFold").textContent = on ? "▴" : "▾";
    $("resFold").setAttribute("aria-expanded", String(!on));
    $("resFold").setAttribute("aria-label", on ? "Show the residents' details" : "Fold the panel down");
  }

  function build() {
    box.hidden = !res.loaded;
    document.body.classList.toggle("residents-on", res.loaded);
    $("showPanels").textContent = res.loaded ? "▴ Residents" : "▴ Parts & tools";   // what the hidden panels hold
    if (!res.loaded) return;
    $("resPlay").textContent = res.playing ? "❚❚" : "▶";
    $("resPlay").setAttribute("aria-label", res.playing ? "Pause" : "Play");
    const seg = $("resSpeed");
    seg.replaceChildren();
    for (const s of res.speeds) {
      const b = document.createElement("button");
      b.textContent = SPEED_LABEL[s] || `${s}×`;
      b.setAttribute("aria-pressed", String(s === res.speed));
      b.onclick = () => { res.speed = s; build(); };
      seg.appendChild(b);
    }
    $("resRun").textContent = res.life.seed ? `Run ${res.life.seed}: starting needs shuffled`
      : "Starting needs as written in the data";
    const slider = $("resTime");
    slider.min = res.data.start;
    slider.max = res.data.end;
    slider.step = 60;
    const list = $("resList");
    list.replaceChildren();
    rows = res.now().map(({ r, color, body }) => {
      const li = document.createElement("li");
      li.className = "res";
      li.dataset.resident = r.id;
      li.innerHTML = `<div class="res-top"><i class="dot"></i><b></b><span class="act"></span></div><p class="why"></p>`
        + `<div class="bars"></div>`;
      li.querySelector(".dot").style.background = color;
      li.querySelector("b").textContent = r.label;
      const bars = li.querySelector(".bars");
      const fills = res.kind(r).needs.map((n) => {
        const bar = document.createElement("span");
        bar.className = "bar";
        bar.title = n.label;
        bar.innerHTML = `<i></i><em></em>`;
        bar.querySelector("em").textContent = n.label;
        bars.appendChild(bar);
        return bar.querySelector("i");
      });
      li.onclick = () => app.frame(body, 4);
      list.appendChild(li);
      return { li, fills };
    });
    update(true);
  }

  /** Text and bars for the clock's time; at most a few times a second unless forced. */
  function update(force = false) {
    if (!res.loaded) return;
    const now = performance.now();
    if (!force && now - drawn < 200) return;
    drawn = now;
    $("resClock").textContent = clockText(res.t);
    $("resTime").value = res.t;
    res.now().forEach(({ r, act, needs }, i) => {
      const row = rows[i];
      if (!row) return;
      row.li.querySelector(".act").textContent = act ? act[2] : "";
      row.li.querySelector(".why").textContent = act ? act[4] : "";
      res.kind(r).needs.forEach((n, k) => {                 // an amount held (money) as a share of what's enough
        const v = n.unit ? Math.min(1, needs[k] / r.enough[n.id]) : needs[k];
        row.fills[k].style.width = `${Math.round(v * 100)}%`;
        row.fills[k].classList.toggle("low", v < 0.25);
        if (n.unit) row.fills[k].parentElement.title = `${n.label} ${n.unit}${Math.round(needs[k])} of ${n.unit}${r.enough[n.id]}`;
      });
    });
    $("resStock").textContent = res.stocks().map((s) => `${s.label}: ${Math.floor(s.now)} of ${s.most}`).join(" · ");
  }

  $("resPlay").onclick = () => res.play();
  $("resFold").onclick = () => fold(!folded);
  $("resNew").onclick = () => res.run();
  $("resTime").oninput = (e) => { res.setTime(+e.target.value); update(true); };
  res.onChange = build;
  fold(false);
  build();
  return { update };
}

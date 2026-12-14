// Toast messages and the app-wide error handler.
const el = () => document.getElementById("toast");
let timer;

export function toast(msg, { error = false, ms = error ? 7000 : 2500 } = {}) {
  const t = el();
  t.textContent = msg;
  t.classList.toggle("error", error);
  t.classList.add("show");
  clearTimeout(timer);
  timer = setTimeout(() => t.classList.remove("show"), ms);
}

export function fail(e) {
  console.error(e);
  toast(e?.message || String(e), { error: true });
}

window.addEventListener("error", (e) => fail(e.error || e.message));
window.addEventListener("unhandledrejection", (e) => fail(e.reason));

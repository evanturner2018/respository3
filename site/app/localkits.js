// Kits imported on this device, kept in IndexedDB (never uploaded anywhere).
const DB = "kitbash";
const STORE = "kits";

function open() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("This browser can't store imported kits."));
  });
}

async function run(mode, fn) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, mode);
    const req = fn(tx.objectStore(STORE));
    tx.oncomplete = () => { db.close(); resolve(req?.result); };
    tx.onerror = tx.onabort = () => { db.close(); reject(tx.error || new Error("Storage error")); };
  });
}

/** Index entries ({id, label, note, local}) for the sidebar, newest first. Never throws. */
export async function listLocalKits() {
  try {
    const kits = await run("readonly", (s) => s.getAll());
    return (kits || []).sort((a, b) => b.created - a.created).map((k) => ({
      id: k.id, label: k.label, note: `On this device · ${k.parts.length} part${k.parts.length === 1 ? "" : "s"}`, local: true,
    }));
  } catch {
    return [];
  }
}

export function getLocalKit(id) { return run("readonly", (s) => s.get(id)); }

export async function saveLocalKit({ label, parts }) {
  const kit = { id: "local_" + Date.now().toString(36), label, created: Date.now(), parts };
  await run("readwrite", (s) => s.put(kit));
  try { await navigator.storage?.persist?.(); } catch { /* best effort: asks the browser not to evict it */ }
  return kit;
}

export function deleteLocalKit(id) { return run("readwrite", (s) => s.delete(id)); }

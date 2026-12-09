// Guarda el último informe de un archivo analizado para que, al actualizar la página, no se pierda: los datos en localStorage y el audio/video en IndexedDB.
const CLAVE = "fonokids_ultimo_informe";
const BD = "fonokids_informe", TABLA = "archivos";

function abrir() {
  return new Promise((ok, mal) => {
    const r = indexedDB.open(BD, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(TABLA);
    r.onsuccess = () => ok(r.result);
    r.onerror = () => mal(r.error);
  });
}
async function poner(valor) {
  const bd = await abrir();
  await new Promise((ok, mal) => { const t = bd.transaction(TABLA, "readwrite"); valor ? t.objectStore(TABLA).put(valor, "archivos") : t.objectStore(TABLA).delete("archivos"); t.oncomplete = ok; t.onerror = () => mal(t.error); });
  bd.close();
}
async function leer() {
  const bd = await abrir();
  const v = await new Promise((ok, mal) => { const q = bd.transaction(TABLA).objectStore(TABLA).get("archivos"); q.onsuccess = () => ok(q.result); q.onerror = () => mal(q.error); });
  bd.close();
  return v || null;
}

export async function guardarInforme({ hallazgos, infoArchivo, nombre, archivos }) {
  try {
    localStorage.setItem(CLAVE, JSON.stringify({ hallazgos, infoArchivo, nombre, ts: Date.now() }));
    await poner(archivos && archivos.length ? archivos : null);
  } catch { /* si no cabe, el informe simplemente no se conserva */ }
}

export async function cargarInforme() {
  try {
    const t = localStorage.getItem(CLAVE);
    if (!t) return null;
    const d = JSON.parse(t);
    const guardados = await leer();
    const archivos = Array.isArray(guardados) ? guardados : [];
    return { hallazgos: d.hallazgos || [], infoArchivo: d.infoArchivo || null, nombre: d.nombre || "", archivos };
  } catch { return null; }
}

export async function borrarInforme() {
  try { localStorage.removeItem(CLAVE); await poner(null); } catch { /* nada */ }
}

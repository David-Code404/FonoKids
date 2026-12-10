// Resultados de la conversación: qué sonidos salieron bien, cuáles tienen un POSIBLE problema y cómo practicarlos.
// Son posibles dificultades detectadas por la herramienta: no son un diagnóstico y deben revisarse con un profesional.
import { pistaCara } from "./fonemas.js";

// Sonido (como lo usa el análisis, en símbolos fonéticos) -> cómo se llama para la gente y qué clave de pista de boca usar.
export const SONIDOS = {
  r: { nombre: "R fuerte (RR)", clave: "rr", palabras: ["perro", "carro", "rana", "ratón", "rosa", "reloj", "robot", "rey"] },
  "ɾ": { nombre: "R suave", clave: "r", palabras: ["pera", "loro", "mariposa", "toro", "tortuga", "araña", "oro", "cara"] },
  s: { nombre: "S", clave: "s", palabras: ["sol", "sapo", "casa", "oso", "silla", "sopa", "sandía", "serpiente"] },
  l: { nombre: "L", clave: "l", palabras: ["luna", "lápiz", "pelota", "leche", "león", "lobo", "libro", "limón"] },
  p: { nombre: "P", clave: "p", palabras: ["pato", "papa", "pan", "pollo", "pez", "pizza", "pie", "pelo"] },
  k: { nombre: "K / C", clave: "k", palabras: ["casa", "queso", "vaca", "taco"] },
  g: { nombre: "G", clave: "g", palabras: ["gato", "lago", "gorro", "tortuga"] },
  x: { nombre: "J", clave: "j", palabras: ["jirafa", "jugo", "caja", "ojo"] },
  b: { nombre: "B / V", clave: "b", palabras: ["barco", "boca", "vaca", "lobo"] },
  d: { nombre: "D", clave: "d", palabras: ["dado", "dulce", "nido", "helado"] },
  f: { nombre: "F", clave: "f", palabras: ["foca", "fuego", "elefante", "jirafa"] },
  "tʃ": { nombre: "CH", clave: "ch", palabras: ["chocolate", "chancho", "mochila", "leche"] },
  "ɲ": { nombre: "Ñ", clave: "ñ", palabras: ["uña", "niño", "piña", "araña"] },
  "ʝ": { nombre: "LL / Y", clave: "ll", palabras: ["lluvia", "llave", "pollo", "payaso"] },
};

const ESTADOS_PROBLEMA = new Set(["posible_sustitucion", "posible_omision", "posible_distorsion", "posible_adicion", "posible_inversion"]);

// Lo que opina el modelo visual (TCN + Conformer) sobre la boca al decir la palabra. Es una segunda opinión, no decide.
export function textoCamara(prob) {
  const pct = Math.round(prob * 100);
  if (prob >= 0.7) return `la cámara vio la boca como en una pronunciación correcta (${pct} %)`;
  if (prob <= 0.35) return `la cámara vio la boca distinta a la de una pronunciación correcta (${pct} %)`;
  return `la cámara no está segura (${pct} %)`;
}

// Una frase simple por cada cosa que se oyó distinta.
export function describirError(e) {
  const esp = e.esperado ? `/${e.esperado}/` : "";
  const pro = e.producido ? `/${e.producido}/` : "";
  if (e.tipo === "sustitucion") return `se oyó ${pro} en lugar de ${esp}`;
  if (e.tipo === "omision") return `no se oyó el sonido ${esp}`;
  if (e.tipo === "adicion") return `se agregó un sonido ${pro}`;
  if (e.tipo === "inversion") return `se invirtieron los sonidos: dijo ${pro} donde iba ${esp}`;
  if (e.tipo === "distorsion") {
    const suena = { "ʃ": "sh", "ɕ": "sh", "ʂ": "sh", "ʒ": "sh", "ʑ": "sh", "tɕ": "ch", "tʃ": "ch", "tʂ": "ch", "dʒ": "ch", "θ": "th (lengua entre los dientes)", "ð": "th (lengua entre los dientes)" }[e.producido];
    return suena ? `se oyó una «${suena}» ${pro} en lugar de ${esp}: sonó distorsionado` : `el sonido ${esp} sonó distorsionado`;
  }
  return `el sonido ${esp} sonó distinto`;
}

// `hallazgos`: lo que devolvió el servidor en cada respuesta [{palabra, fonema, estado, etiqueta, errores:[...]}].
// `fonemasPreguntados`: sonidos por los que se preguntó (para decir cuáles no se pudieron observar).
export function armarResultados(hallazgos = [], fonemasPreguntados = []) {
  const porSonido = new Map();
  for (const h of hallazgos) {
    const f = h.fonema || "?";
    if (!porSonido.has(f)) porSonido.set(f, []);
    porSonido.get(f).push(h);
  }
  const problemas = [], revisar = [], bien = [];
  for (const [f, hs] of porSonido) {
    const info = SONIDOS[f] || { nombre: `/${f}/`, clave: f, palabras: [] };
    const pista = pistaCara(info.clave);
    const detalles = [];
    for (const h of hs) {
      if (h.via === "sonidos") {
        const alt = (h.alternativas || []).length ? ` (o «${h.alternativas.join("», «")}»)` : "";
        detalles.push({ palabra: h.palabra, texto: `lo dijo distinto: se oyó /${h.producido_ipa || "?"}/ y se esperaba /${h.esperado_ipa || "?"}/; se identificó por los sonidos como un intento de «${h.palabra}»${alt}` });
      }
      for (const e of (h.errores || [])) if (e.objetivo !== false) detalles.push({ palabra: h.palabra, texto: describirError(e) });
    }
    const camaras = hs.filter((h) => h.camara && typeof h.camara.prob_correcto === "number")
      .map((h) => ({ palabra: h.objetivo || h.palabra, prob: h.camara.prob_correcto, texto: textoCamara(h.camara.prob_correcto) }));
    const base = { fonema: f, nombre: info.nombre, palabras: [...new Set(hs.map((h) => h.palabra))], detalles, pista, practicar: info.palabras, camaras };
    if (hs.some((h) => ESTADOS_PROBLEMA.has(h.estado))) problemas.push(base);
    else if (hs.every((h) => h.estado === "correcta")) bien.push(base);
    else revisar.push(base);
  }
  const observados = new Set(porSonido.keys());
  const noObservados = [...new Set(fonemasPreguntados.filter((f) => f && !observados.has(f)))].map((f) => ({ fonema: f, nombre: (SONIDOS[f] || {}).nombre || `/${f}/` }));
  return { problemas, revisar, bien, noObservados };
}

// «me llamo Ana», «soy Ana», «mi nombre es Ana», «Ana»: se queda con el nombre.
export function sacarNombre(texto) {
  const t = String(texto || "").trim().replace(/[.,!¡¿?]/g, "");
  const m = t.match(/(?:me llamo|mi nombre es|yo soy|soy|me dicen)\s+([A-Za-zÁÉÍÓÚÑáéíóúñ]+)/i);
  const n = m ? m[1] : t.split(/\s+/).filter(Boolean).slice(-1)[0] || "";
  return n ? n.charAt(0).toUpperCase() + n.slice(1).toLowerCase() : "";
}


const ETIQUETA_RESULTADO = {
  correcta: "correcta", posible_sustitucion: "posible sustitución", posible_omision: "posible omisión",
  posible_distorsion: "posible distorsión", posible_adicion: "posible adición", posible_inversion: "posible inversión", requiere_revision: "requiere revisión profesional", no_concluyente: "no concluyente",
};

// Los DATOS MEDIDOS de la conversación, ordenados por sonido, para (1) la tabla del profesional y (2) el modelo de IA que redacta el análisis.
export function armarResumenParaIA(hallazgos = [], fonemasPreguntados = [], boca = [], edad = null, extras = {}) {
  const por = new Map();
  for (const h of hallazgos) { const f = h.fonema || "?"; if (!por.has(f)) por.set(f, []); por.get(f).push(h); }
  const sonidos = [...por.entries()].map(([f, hs]) => {
    const info = SONIDOS[f] || { nombre: `/${f}/` };
    const peor = hs.find((h) => ESTADOS_PROBLEMA.has(h.estado)) || hs.find((h) => h.estado !== "correcta") || hs[0];
    return {
      fonema: f, nombre: info.nombre, resultado: ETIQUETA_RESULTADO[peor.estado] || peor.estado,
      datos: hs.map((h) => ({
        palabra: h.palabra, esperado_ipa: h.esperado_ipa || "", producido_ipa: h.producido_ipa || "", via: h.via || "texto", alternativas: h.alternativas || [],
        errores: (h.errores || []).map((e) => ({ tipo: e.tipo, esperado: e.esperado, producido: e.producido, score_gop: e.score_gop })),
        camara: h.camara && typeof h.camara.prob_correcto === "number" ? h.camara.prob_correcto : null,
      })),
    };
  });
  const obs = new Set(por.keys());
  const noObs = [...new Set(fonemasPreguntados.filter((f) => f && !obs.has(f)))].map((f) => (SONIDOS[f] || {}).nombre || `/${f}/`);
  const apertura = boca.length ? boca.reduce((a, b) => a + b.apertura, 0) / boca.length : null;
  return { preguntas: fonemasPreguntados.length, edad, sonidos, no_observados: noObs, boca: apertura, ...extras };
}

// ---------------------------------------------------------------- vista final resumida: errores con su momento, lo que importa y cómo mejorar
const aClave = (f) => (f === "ɡ" ? "g" : f);

// Cada error concreto (una palabra, un sonido) con el segundo del video donde ocurrió. Solo cuenta lo medido con confianza: si el modelo oyó
// algo muy distinto a la palabra, lo más probable es que el reconocedor de texto se equivocó y NO se acusa al niño.
export function armarEventos(hallazgos = []) {
  const vistos = new Set(), ev = [];
  for (const h of hallazgos) {
    if (h.confiable === false || !ESTADOS_PROBLEMA.has(h.estado)) continue;
    for (const e of h.errores || []) {
      if (e.objetivo === false) continue;
      const f = aClave(e.esperado);
      if (!SONIDOS[f]) continue;                       // solo los sonidos que se vigilan (no la «i» de «siete»)
      const clave = `${h.palabra}|${h.t_inicio}|${e.tipo}|${e.esperado}|${e.producido}`;
      if (vistos.has(clave)) continue;
      vistos.add(clave);
      ev.push({ t: typeof h.t_inicio === "number" ? h.t_inicio : null, tFin: typeof h.t_fin === "number" ? h.t_fin : null, palabra: h.palabra, fonema: f,
        nombre: SONIDOS[f].nombre, tipo: e.tipo, esperado: e.esperado || null, texto: describirError(e), esperado_ipa: h.esperado_ipa || "", oido: h.producido_ipa || "",
        frase: h.frase || "", dicha: h.dicha || null, modelo_entrenado: h.modelo_entrenado || null, camara: h.camara || null, indice: typeof e.indice === "number" ? e.indice : null, producido: e.producido || null, posicion: e.posicion || null });
    }
  }
  return ev.sort((a, b) => (a.t ?? 1e9) - (b.t ?? 1e9));
}

// Las frases de un audio o video subido, palabra por palabra: cada palabra en su color (bien, mal, a revisar, sin medir) y, si es una palabra mal dicha, lo que
// dijo («pedo»), lo que quería decir («perro»), el tipo de falla y en qué momento del video cae. Una frase = el texto que oyó el reconocedor en ese tramo.
export function armarFrasesArchivo(hallazgos = []) {
  const sT = (t) => sinTildes(t).replace(/[^a-zñ]/g, "");
  const frases = [...new Set(hallazgos.map((h) => h.frase).filter(Boolean))];
  return frases.map((texto) => {
    const hs = hallazgos.filter((h) => h.frase === texto);
    const palabras = String(texto).split(/\s+/).filter(Boolean).map((w) => {
      const k = sT(w);
      const mios = hs.filter((h) => sT(h.dicha || h.objetivo || h.palabra) === k);
      if (!k || !mios.length) return { w, estado: "sin_medir" };
      const ev = armarEventos(mios)[0];
      if (ev) {
        const dicha = mios.find((h) => h.dicha)?.dicha || null;
        return { w, estado: "mal", quiso: dicha ? (ev.palabra || mios[0].objetivo) : null, dicha, tipo: ev.tipo, texto: ev.texto, sonido: ev.nombre, posicion: ev.posicion, esperado_ipa: ev.esperado_ipa, oido: ev.oido, t: ev.t, tFin: ev.tFin, fonema: ev.fonema };
      }
      if (mios.every((h) => h.confiable === false)) return { w, estado: "sin_medir" };
      if (mios.some((h) => h.estado === "requiere_revision")) return { w, estado: "revisar", t: mios[0].t_inicio ?? null };
      return { w, estado: "bien" };
    });
    return { texto, palabras };
  }).filter((f) => f.palabras.some((p) => p.estado !== "sin_medir"));
}

// Lo que más importa: los sonidos con errores, del que más tiene al que menos; los que salieron bien; y cuántas palabras no se pudieron medir.
export function armarImportante(hallazgos = [], eventos = []) {
  const ocurr = new Map(), errs = new Map();
  let dudosas = 0;
  const palabrasDudosas = new Set();
  for (const h of hallazgos) {
    const f = aClave(h.fonema || "?");
    if (h.confiable === false) { palabrasDudosas.add(h.palabra); continue; }
    if (!ocurr.has(f)) ocurr.set(f, new Set());
    ocurr.get(f).add(h.palabra);
  }
  dudosas = palabrasDudosas.size;
  for (const e of eventos) { if (!errs.has(e.fonema)) errs.set(e.fonema, []); errs.get(e.fonema).push(e); }
  const info = (f) => SONIDOS[f] || { nombre: `/${f}/`, clave: f, palabras: [] };
  const problemas = [...errs.entries()].map(([f, lista]) => {
    const n = (ocurr.get(f) || new Set()).size || lista.length;
    const i = info(f);
    return { fonema: f, nombre: i.nombre, errores: lista.length, palabras: n, tasa: Math.min(1, lista.length / Math.max(n, 1)), porcentaje: Math.round(100 * Math.min(1, lista.length / Math.max(n, 1))),
      ejemplos: [...new Set(lista.map((e) => e.palabra))].slice(0, 4), pista: pistaCara(i.clave), practicar: i.palabras };
  }).sort((a, b) => b.errores - a.errores || b.tasa - a.tasa);
  const bien = [...ocurr.keys()].filter((f) => !errs.has(f)).map((f) => info(f).nombre);
  return { problemas, bien, dudosas };
}

export function formatoTiempo(seg) {
  if (typeof seg !== "number" || !isFinite(seg)) return "";
  const m = Math.floor(seg / 60), s = Math.floor(seg % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

const sinTildes = (t) => String(t || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

// La frase donde pasó el error, con la palabra aparte para resaltarla. Solo unas palabras de cada lado (con «…» si se cortó).
export function fraseConPalabra(frase, palabra, alrededor = 5) {
  const pal = String(frase || "").split(/\s+/).filter(Boolean);
  const k = pal.findIndex((w) => sinTildes(w).replace(/[^a-zñ]/g, "") === sinTildes(palabra).replace(/[^a-zñ]/g, ""));
  if (k < 0) return { antes: "", palabra, despues: "", cortaAntes: false, cortaDespues: false };
  const a = Math.max(0, k - alrededor), b = Math.min(pal.length, k + alrededor + 1);
  return { antes: pal.slice(a, k).join(" "), palabra: pal[k], despues: pal.slice(k + 1, b).join(" "), cortaAntes: a > 0, cortaDespues: b < pal.length };
}

// Los sonidos que debían decirse y los que se oyeron, marcando cuál falló: [{ s, mal }]. Acepta un error (indice/producido) o varios (indices/producidos).
export function sonidosMarcados(evento) {
  const esp = String(evento.esperado_ipa || "").split(" ").filter(Boolean);
  const oid = String(evento.oido || "").split(" ").filter(Boolean);
  const idxs = evento.indices ?? (evento.indice !== null && evento.indice !== undefined ? [evento.indice] : []);
  const pros = (evento.producidos ?? [evento.producido]).filter((x) => x);
  const debia = esp.map((x, i) => ({ s: x, mal: idxs.includes(i) }));
  const usados = new Set();
  const oyo = oid.map((x) => {
    const mal = pros.includes(x) && !usados.has(x);
    if (mal) usados.add(x);
    return { s: x, mal };
  });
  return { debia, oyo };
}

export const TIPO_CLINICO = { sustitucion: "Sustitución", omision: "Omisión", distorsion: "Distorsión", adicion: "Adición", inversion: "Inversión" };
export const POSICION_ES = { inicial: "inicio de palabra", medial: "medio de palabra", final: "final de palabra", unica: "sonido aislado" };

// Una sola tarjeta por palabra y momento, aunque tenga varios errores (un profesional lee «cucaracha: 2 errores», no dos tarjetas iguales).
export function agruparEventos(eventos = []) {
  const por = new Map();
  for (const e of eventos) {
    const k = `${e.palabra}|${e.t}`;
    if (!por.has(k)) por.set(k, { t: e.t, tFin: e.tFin, palabra: e.palabra, frase: e.frase, modelo_entrenado: e.modelo_entrenado, camara: e.camara, esperado_ipa: e.esperado_ipa, oido: e.oido, errores: [] });
    por.get(k).errores.push({ tipo: e.tipo, tipoES: TIPO_CLINICO[e.tipo] || e.tipo, fonema: e.fonema, nombre: e.nombre, texto: e.texto, indice: e.indice, producido: e.producido,
      posicion: e.posicion, posicionES: POSICION_ES[e.posicion] || "" });
  }
  return [...por.values()].map((g) => ({ ...g, indices: g.errores.map((x) => x.indice).filter((x) => x !== null), producidos: g.errores.map((x) => x.producido).filter((x) => x) }));
}

// Cliente del módulo de Evaluación Inteligente de la Pronunciación (ver server/evaluacion_api.py).
import { getServerUrl } from "./api.js";

const base = () => `${getServerUrl().replace(/\/$/, "")}/evaluacion`;

async function json(res) {
  let cuerpo = null;
  try { cuerpo = await res.json(); } catch { /* sin cuerpo */ }
  if (!res.ok) {
    const e = new Error((cuerpo && cuerpo.detail) || `Error ${res.status}`);
    e.status = res.status;
    throw e;
  }
  return cuerpo;
}

const form = (campos) => {
  const f = new FormData();
  for (const [k, v] of Object.entries(campos)) if (v !== undefined && v !== null && v !== "") f.append(k, v);
  return f;
};

export const estadoEval = () => fetch(`${base()}/estado`).then(json);
export const bancoEval = () => fetch(`${base()}/banco`).then(json);
export const verConsentimiento = (nombre) => fetch(`${base()}/consentimiento?nombre=${encodeURIComponent(nombre)}`).then(json);
export const guardarConsentimiento = (nombre, tutor, acepta, edad) =>
  fetch(`${base()}/consentimiento`, { method: "POST", body: form({ nombre, tutor, acepta: acepta ? "true" : "false", edad }) }).then(json);
export const nuevaSesion = (nombre, edad) => fetch(`${base()}/sesion`, { method: "POST", body: form({ nombre, edad }) }).then(json);

export function analizarEval(blob, { nombre, actividad, palabra, fonema, posicion, sesionId }) {
  const f = form({ nombre, actividad, palabra, fonema, posicion, sesion_id: sesionId });
  f.append("audio", blob, "produccion.wav");
  return fetch(`${base()}/analizar`, { method: "POST", body: f }).then(json);
}

// ---- panel profesional (PIN en cabecera; en el audio y el PDF va en la dirección porque <audio> y las pestañas no mandan cabeceras)
export const entrarProfesional = (pin) =>
  fetch(`${base()}/profesional/entrar`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin }) }).then(json);

export function profesional(pin) {
  const h = { "X-Pin-Profesional": pin };
  return {
    ninos: () => fetch(`${base()}/profesional/ninos`, { headers: h }).then(json),
    perfil: (clave) => fetch(`${base()}/profesional/perfil/${encodeURIComponent(clave)}`, { headers: h }).then(json),
    revisar: (id, estado, observacion) =>
      fetch(`${base()}/profesional/revision/${id}`, { method: "PUT", headers: { ...h, "Content-Type": "application/json" }, body: JSON.stringify({ estado, observacion }) }).then(json),
    borrarAudios: (clave) => fetch(`${base()}/profesional/audios/${encodeURIComponent(clave)}`, { method: "DELETE", headers: h }).then(json),
    borrarNino: (clave) => fetch(`${base()}/profesional/nino/${encodeURIComponent(clave)}`, { method: "DELETE", headers: h }).then(json),
    urlAudio: (id) => `${base()}/profesional/audio/${id}?pin=${encodeURIComponent(pin)}`,
    urlPdf: (clave) => `${base()}/profesional/informe/${encodeURIComponent(clave)}.pdf?pin=${encodeURIComponent(pin)}`,
  };
}

// Selección de las palabras de una actividad: una por fonema (variando la posición), de las que corresponden a la edad.
// Solo se evalúan los fonemas más importantes: /ɾ/ (R suave), /r/ (RR fuerte), /s/, /l/ y /p/.
export const FONEMAS_CLAVE = ["ɾ", "r", "s", "l", "p"];

export function elegirPalabras(banco, edad, cuantas = 8) {
  const aptas = banco.filter((p) => FONEMAS_CLAVE.includes(p.fonema) && p.edad_min <= (edad || 7));
  const mezcladas = [...aptas].sort(() => Math.random() - 0.5);
  const vistos = new Set();
  const salida = [];
  for (const p of mezcladas) {
    if (vistos.has(p.fonema)) continue;
    vistos.add(p.fonema);
    salida.push(p);
    if (salida.length >= cuantas) break;
  }
  return salida;
}

export const sorteo = (lista, n) => [...lista].sort(() => Math.random() - 0.5).slice(0, n);

// ---- conversación guiada
export const conversacionSiguiente = (historial, escenario = null, nombre = null, palabras = null) =>
  fetch(`${base()}/conversacion/siguiente`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ historial, escenario, nombre, palabras }) }).then(json);

export function conversacionTurno(blob, { nombre, sesionId, preguntaId, fonema, objetivos, video = null }) {
  const f = form({ nombre, sesion_id: sesionId, pregunta_id: preguntaId, fonema, objetivos: JSON.stringify(objetivos || []) });
  f.append("audio", blob, "respuesta.wav");
  if (video) f.append("video", video, "respuesta.webm");          // con el video se mide la boca en todas las palabras de la frase
  return fetch(`${base()}/conversacion/turno`, { method: "POST", body: f }).then(json);
}

// Análisis para el profesional redactado por un modelo de IA (Qwen) a partir de los datos medidos.
export const conversacionAnalisis = (resumen) =>
  fetch(`${base()}/conversacion/analisis`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ resumen }) }).then(json);

// Analiza una grabación (video o audio) de un niño hablando libremente.
export function analizarArchivo(archivo, { nombre, sesionId, esperado }) {
  const f = form({ nombre, sesion_id: sesionId, esperado });
  f.append("archivo", archivo, archivo.name || "grabacion");
  return fetch(`${base()}/archivo`, { method: "POST", body: f }).then(json);
}

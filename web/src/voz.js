// Voz de la mascota: dice en voz alta las instrucciones y los ánimos (para los niños que todavía no leen).
// Usa la voz del navegador; se puede silenciar con el botón 🔊 y se acuerda de la elección.
import { getServerUrl } from "./api.js";

const CLAVE = "fonokids_voz";
let audioActual = null;
let textoActual = null; // lo que está sonando, para no empezar la misma frase dos veces seguidas
let inicioActual = 0;
const oyentes = new Set();

export function vozActiva() {
  try { return localStorage.getItem(CLAVE) !== "0"; } catch { return true; }
}

export function ponerVoz(activa) {
  try { localStorage.setItem(CLAVE, activa ? "1" : "0"); } catch { /* nada */ }
  if (!activa) callar();
  oyentes.forEach((f) => f(activa));
}

// ¿Foni está hablando (o preparando su voz) ahora mismo? Sirve para no abrir el micrófono ni pasar a lo siguiente hasta que termine la frase completa.
export function vozSonando() {
  return !!audioActual && Date.now() - inicioActual < 40000;
}

export function alCambiarVoz(f) {
  oyentes.add(f);
  return () => oyentes.delete(f);
}

let ultimaFrase = { texto: null, cuando: 0 };
function pararAudio() {
  textoActual = null;
  try { window.speechSynthesis?.cancel(); } catch { /* nada */ }
  try { if (audioActual) { audioActual.pause(); audioActual = null; } } catch { /* nada */ }
}
// Callar a pedido (salir de la pantalla, grabar, tocar «Otra vez»): además olvida la última frase, para que se pueda repetir.
export function callar() { pararAudio(); ultimaFrase = { texto: null, cuando: 0 }; }

// Saca los dibujitos (emojis) para que la voz no los deletree.
const sinEmojis = (t) => t.replace(/[\p{Extended_Pictographic}️‍]/gu, "").replace(/\s+/g, " ").trim();

// Voz del navegador (robótica): YA NO se usa para hablar; se deja por si algún día se necesita.
// eslint-disable-next-line no-unused-vars
function hablarConElNavegador(limpio) {
  try {
    const s = window.speechSynthesis;
    if (!s) return;
    s.cancel();
    const u = new SpeechSynthesisUtterance(limpio);
    u.lang = "es-ES";
    u.rate = 0.88;
    u.pitch = 1.2; // un poco más aguda: voz amable para chicos
    const voz = s.getVoices().find((v) => v.lang?.toLowerCase().startsWith("es"));
    if (voz) u.voice = voz;
    s.speak(u);
  } catch { /* sin voz, no pasa nada */ }
}

// Cómo suena un nombre propio en Bolivia, escrito como lo lee bien la voz en español. La voz sintética no sabe leer grupos como «Jh» o «W»
// y los deletrea («j hojan»). Solo cambia lo que oye la voz: en la pantalla el nombre sigue escrito como lo puso el niño.
export function nombreParaVoz(nombre) {
  const reglas = [
    [/^jh/g, "y"], [/jh/g, "y"], [/^joh/g, "yoh"], [/^x/g, "j"],
    [/w/g, "gu"], [/ph/g, "f"], [/th/g, "t"], [/sh/g, "ch"], [/ck/g, "k"],
  ];
  return String(nombre || "").trim().split(/\s+/).map((palabra) => {
    let p = palabra.toLowerCase();
    for (const [re, por] of reglas) p = p.replace(re, por);
    return p.charAt(0).toUpperCase() + p.slice(1);
  }).join(" ");
}

// Cambia, dentro de lo que va a decir Fofo, el nombre guardado del niño por su forma hablada.
function paraLaVoz(texto) {
  let nombre = "";
  try { nombre = (localStorage.getItem("fk_nombre") || "").trim(); } catch { /* sin almacenamiento */ }
  if (!nombre) return texto;
  const hablado = nombreParaVoz(nombre);
  if (hablado === nombre) return texto;
  const esc = nombre.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return texto.replace(new RegExp(`(^|[^\\p{L}])${esc}(?=$|[^\\p{L}])`, "giu"), (_, antes) => `${antes}${hablado}`);
}

let esperandoToque = null;
function pendienteAlTocar(op) {
  const habia = esperandoToque !== null;
  esperandoToque = op; // solo cuenta la última frase pedida
  if (habia || typeof window === "undefined") return;
  const soltar = () => {
    window.removeEventListener("pointerdown", soltar, true);
    window.removeEventListener("keydown", soltar, true);
    const o = esperandoToque; esperandoToque = null;
    if (o) hablar(o.texto, { fuerte: o.fuerte, alTerminar: o.alTerminar });
  };
  window.addEventListener("pointerdown", soltar, true);
  window.addEventListener("keydown", soltar, true);
}

// Voz natural de Fofo: la genera el servidor (Piper, sin internet). Si no responde, cae a la del navegador.
export function hablar(texto, { forzar = false, fuerte = false, alTerminar = null, alFallar = null, corte = null } = {}) {
  if (!forzar && !vozActiva()) return;
  const limpio = paraLaVoz(sinEmojis(texto || ""));
  if (!limpio) return;
  // Si ya está sonando exactamente esta frase (por ejemplo, una pantalla que pide hablar dos veces seguidas), no se reinicia ni se repite.
  if (audioActual && textoActual === limpio && Date.now() - inicioActual < 1500) return;
  // No repite la misma frase una y otra vez: si ya la dijo hace menos de 12 s, se queda callada (salvo que el niño toque «Escuchar»).
  const ahora = Date.now();
  if (!forzar && ultimaFrase.texto === limpio && ahora - ultimaFrase.cuando < 12000) return;
  ultimaFrase = { texto: limpio, cuando: ahora };
  pararAudio();
  try {
    const a = new Audio(`${getServerUrl()}/voz?texto=${encodeURIComponent(limpio)}${fuerte ? "&fuerte=1" : ""}${corte ? `&palabra=${encodeURIComponent(corte.palabra)}&desde=${corte.desde}&hasta=${corte.hasta}` : ""}`);
    a.volume = 1;
    audioActual = a;
    textoActual = limpio;
    inicioActual = Date.now();
    // Si el servidor no responde, Fofo se queda callada: nunca usa la voz robótica del navegador.
    a.onerror = () => { if (audioActual === a) audioActual = null; };
    a.onended = () => { if (audioActual === a) { audioActual = null; textoActual = null; if (alTerminar) alTerminar(); } };
    a.play().catch((e) => {
      if (audioActual === a) audioActual = null;
      // El navegador bloquea el audio hasta que el niño toca algo: se guarda la última frase y suena en el primer toque.
      if (e && e.name === "NotAllowedError") pendienteAlTocar({ texto, fuerte, alTerminar });
      if (alFallar) alFallar();
    });
  } catch { /* sin voz */ }
}

// Las indicaciones de guía se dicen UNA sola vez mientras la app esté abierta (repetirlas cansa al niño).
// Se recuerdan en el navegador (y la clave fk_ se guarda también con la cuenta del niño): solo suenan la PRIMERA vez que entra.
const CLAVE_GUIAS = "fk_guias_dichas";
// Se lee de la memoria del navegador cada vez: al entrar un niño nuevo esa lista se borra y a él sí le suenan.
const dichasAhora = new Set(); // respaldo si el navegador no deja guardar
function leerDichas() {
  try { return new Set(JSON.parse(localStorage.getItem(CLAVE_GUIAS) || "[]")); } catch { return dichasAhora; }
}
export function hablarUnaVez(clave, texto, opciones) {
  const yaDichas = leerDichas();
  if (yaDichas.has(clave)) return false;
  yaDichas.add(clave);
  try { localStorage.setItem(CLAVE_GUIAS, JSON.stringify([...yaDichas])); } catch { /* sin almacenamiento */ }
  ultimaFrase = { texto: null, cuando: 0 };
  hablar(texto, opciones);
  return true;
}

// Dice el NOMBRE de una palabra de forma clara: va aparte, en su propia frase corta («Di: naranja.»), que el servidor pronuncia
// despacio y sílaba por sílaba (dentro de una frase larga la voz lo dice de corrido y se come sonidos). `antes` y `despues` se dicen
// como frases separadas. Devuelve la lista de lo que se va a decir (útil para probar).
export function hablarPalabraClara(palabra, { antes = null, despues = null, alTerminar = null, corte = null } = {}) {
  const nombre = String(palabra || "").replaceAll("_", " ").trim();
  const partes = [antes, nombre ? `Di: ${nombre}.` : null, despues].filter(Boolean);
  const decir = (k) => {
    if (k >= partes.length) return;
    const ultima = k === partes.length - 1;
    hablar(partes[k], { alTerminar: ultima ? alTerminar : () => decir(k + 1), corte: partes[k] === `Di: ${nombre}.` ? corte : null });
  };
  decir(0);
  return partes;
}

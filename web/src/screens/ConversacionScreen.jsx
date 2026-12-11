import { useEffect, useRef, useState } from "react";
import { createAudioRecorder } from "../audioRecorder.js";
import { callar, hablar, hablarPalabraClara, vozSonando } from "../voz.js";
import { getServerUrl, getHealth, predictVideo } from "../api.js";
import {
  analizarArchivo, conversacionSiguiente, conversacionTurno, estadoEval, guardarConsentimiento, nuevaSesion, verConsentimiento,
} from "../evaluacionApi.js";
import { sacarNombre, SONIDOS } from "../resultados.js";
import { silabas, pistaCara } from "../fonemas.js";
import VistaFinal from "./VistaFinal.jsx";
import { borrarInforme, cargarInforme, guardarInforme } from "../informeGuardado.js";
import { armarEventos, armarImportante } from "../resultados.js";
import "./Conversacion.css";

// Conversación guiada (no es un juego): la herramienta le hace preguntas al niño, él responde con sus palabras, la cámara mira su boca
// y al final hay un informe para el adulto/profesional con los POSIBLES problemas observados. No es un diagnóstico.
const MAX_RESPUESTA_MS = 25000;
const UMBRAL_VOZ = 0.008;          // volumen (0 a 1) desde el que se considera que el niño está hablando
const SILENCIO_MS = 2800;         // el micrófono se cierra solo después de este silencio. Un niño se detiene a pensar en medio de la frase: hay que esperarlo
const HABLA_MIN_MS = 800;         // no se corta antes de haber oído al menos esto de voz
const ESPERA_VOZ_MS = 10000;      // si en este tiempo no habla (no hay voz), Foni dice algo; mientras tanto espera callada
const INTERRUMPE_MS = 700;       // si el niño habla mientras Foni habla, Foni se calla y lo escucha (como en el modo de voz de Gemini)
const AVENTURAS = {
  selva: { nombre: "La selva", emoji: "🌴" },
  oceano: { nombre: "El océano", emoji: "🌊" },
  espacio: { nombre: "El espacio", emoji: "🚀" },
  granja: { nombre: "La granja", emoji: "🐮" },
};
// Micrófono: sube solo el volumen si el niño habla bajito, quita ruido y el eco de la voz de Foni.
const AUDIO_MIC = { echoCancellation: true, noiseSuppression: true, autoGainControl: true };
const TOTAL_PREGUNTAS = 15;
// Sonidos en los que se detectó un error en la respuesta (para que la charla pase a otros sonidos y no insista en el mismo).
const erroresDe = (r) => [...new Set((r?.hallazgos || []).filter((h) => /^posible_(sustitucion|omision|distorsion|adicion|inversion)/.test(h.estado || "") && h.fonema).map((h) => h.fonema))];
     // la charla: saludo, conocerlo (2) y las 12 adivinanzas

export default function ConversacionScreen() {
  const [fase, setFase] = useState("cargando");   // cargando | inicio | conversando | fin | error
  const [error, setError] = useState("");
  const [clave] = useState(() => `nino-${new Date().toISOString().replace(/[^0-9]/g, "").slice(0, 14)}`);   // identificador provisional: el nombre se pregunta por voz
  const [nombreDicho, setNombreDicho] = useState("");
  const [escenario, setEscenario] = useState(null);        // aventura elegida: selva | oceano | espacio | granja
  const [pausa, setPausa] = useState(false);
  const [cambiando, setCambiando] = useState(false);       // eligiendo otra aventura a mitad de la conversación
  const escenarioRef = useRef(null);
  const nombreRef = useRef("");
  const acepta = true;      // sin casilla de autorización en pantalla (el servidor igual registra el consentimiento de la sesión)
  const [sesion, setSesion] = useState(null);
  const [pregunta, setPregunta] = useState(null);
  const [historial, setHistorial] = useState([]);
  // La escucha automática arranca desde una función de un dibujado anterior: estos «ref» guardan siempre lo más reciente para no usar datos viejos.
  const preguntaRef = useRef(null), historialRef = useRef([]), procesandoRef = useRef(false);
  const temaRef = useRef(0);
  const [practica, setPractica] = useState(null);         // palabras que se están practicando (botón del informe): [{palabra, fonema}]
  const practicaRef = useRef(null);
  const [intro, setIntro] = useState(null);                // explicación del juego antes de la primera imagen
  const introHechaRef = useRef(false);
  const reintentoRef = useRef({});                         // imágenes que ya tuvieron su segunda oportunidad
  const [grabando, setGrabando] = useState(false);
  const [frases, setFrases] = useState([]);           // la charla: cada frase que dijo el niño con el resultado de cada palabra
  const [respuestas, setRespuestas] = useState([]);       // por cada imagen: palabra, audio y video de la respuesta (para el informe)
  const charlaPend = useRef([]);                            // respuestas de la charla guardadas para analizarlas al final
  const [analisisTxt, setAnalisisTxt] = useState("");
  const pendientesVideo = useRef([]);                       // análisis de video que siguen corriendo en segundo plano
  const [terminandoVideo, setTerminandoVideo] = useState(false);
  const [verPista, setVerPista] = useState(false);       // el niño pidió una pista para esta imagen
  const [hablando, setHablando] = useState(false);       // Foni está diciendo la pregunta (para animarlo)
  const [procesando, setProcesando] = useState(false);
  const [nivel, setNivel] = useState(0);                 // volumen de la voz en este instante (0 a 1): mueve el círculo del micrófono
  const [chat, setChat] = useState([]);                  // lo que se dijeron Foni y el niño: [{de: 'foni' | 'nino', texto}]
  const vigRef = useRef(null);
  const [mensaje, setMensaje] = useState("");
  const [informe, setInforme] = useState(false);
  const [hallazgos, setHallazgos] = useState([]);
  const [hayVideo, setHayVideo] = useState(false);
  const [progreso, setProgreso] = useState(0);
  const [archivosTodos, setArchivosTodos] = useState([]);   // todos los archivos analizados (para dibujar el sonido de cada palabra)
  const [archivo, setArchivo] = useState(null);          // grabación (video o audio) elegida para analizar
  const [lista, setLista] = useState([]);               // grabaciones elegidas: [{file, esperado}]; «esperado» = lo que el niño debía decir (opcional): se mide contra eso y se marca el error
  // Los audios de la base de Mendeley traen la palabra pedida en el nombre (p. ej. «r_omision_Torta_Tota_medio.wav» → torta): se sugiere sola.
  function palabraDelNombre(f) {
    const m = /^[a-z]{1,3}_(?:logrado|omisi[oó]n|omision|sustituci[oó]n|distorsi[oó]n|adici[oó]n)_([^_.]+)_/i.exec((f && f.name) || "");
    return m ? m[1].trim().toLowerCase() : "";
  }
  function elegirArchivos(files) {
    const arr = Array.from(files || []);
    setLista(arr.map((f) => ({ file: f, esperado: palabraDelNombre(f) })));
    setArchivosTodos(arr);
    setArchivo(arr.length === 1 ? arr[0] : null);        // con un solo archivo se puede ver/oír en el informe
  }
  function cambiarEsperado(i, v) { setLista((l) => l.map((x, k) => (k === i ? { ...x, esperado: v } : x))); }
  const [infoArchivo, setInfoArchivo] = useState(null);  // {transcripcion, palabras, duracion_s, ...} del archivo analizado

  const streamRef = useRef(null);
  const recRef = useRef(createAudioRecorder());
  const videoRef = useRef(null);
  const timerRef = useRef(null);
  preguntaRef.current = pregunta; historialRef.current = historial; procesandoRef.current = procesando;
  const grabandoRef = useRef(false);
  const silenciosRef = useRef(0);         // respuestas seguidas sin voz: no se avanza ni se felicita si el niño no dijo nada
  const huboVozRef = useRef(false);        // en esta respuesta el micrófono sí oyó voz
  const pausadoRef = useRef(false);        // la charla quedó en pausa (silencio largo): no se reanuda sola
  const interrumpeRef = useRef(null);     // vigila la voz del niño mientras Foni habla
  const [micOn, setMicOn] = useState(true);           // como el modo de voz de ChatGPT: el micrófono está siempre activo hasta que el niño (o el adulto) lo apaga
  const micOnRef = useRef(true);
  const reintentoVozRef = useRef({});          // preguntas en las que Foni ya pidió repetir porque no oyó bien
  const [esperaToque, setEsperaToque] = useState(false);   // solo cuando la charla quedó en pausa (silencio largo) se pide tocar el micrófono
  const continuoRef = useRef(false);     // charla en tiempo real: el niño toca el micrófono UNA vez y después Foni pregunta y escucha sola hasta el final
  const videoRecRef = useRef(null);
  const videoChunksRef = useRef([]);
  const clasesVisualRef = useRef(new Set());

  useEffect(() => {
    let vivo = true;
    estadoEval().then((e) => {
      if (!vivo) return;
      if (!e.mysql) { setError("MySQL no está encendido. Enciéndelo y reinicia el servidor."); setFase("error"); return; }
      // Si se actualiza la página con un informe ya hecho, se vuelve a mostrar en vez de empezar de cero.
      cargarInforme().then((g) => {
        if (!vivo) return;
        if (g && g.hallazgos.length && g.infoArchivo && g.archivos.length) { setHallazgos(g.hallazgos); setInfoArchivo(g.infoArchivo); setNombreDicho(g.nombre); nombreRef.current = g.nombre; setArchivosTodos(g.archivos); setArchivo(g.archivos.length === 1 ? g.archivos[0] : null); setFase("fin"); }
        else setFase("inicio");
      });
    }).catch(() => { if (vivo) { setError("No se pudo conectar con el servidor."); setFase("error"); } });
    return () => {
      vivo = false; callar(); clearTimeout(timerRef.current);
      try { streamRef.current?.getTracks().forEach((t) => t.stop()); } catch { /* nada */ }
    };
  }, []);

  // Pantalla «Analizando»: la barra avanza unos segundos mientras se junta lo medido en cada respuesta y después pasa sola al análisis final.
  useEffect(() => {
    if (fase !== "analizando") return undefined;
    let vivo = true;
    const t0 = Date.now();
    const MIN_MS = 5000;
    const timer = setInterval(() => {
      if (!vivo) return;
      const t = Date.now() - t0;
      setProgreso(Math.min(100, Math.round((t / MIN_MS) * 100)));
      if (t >= MIN_MS) {
        clearInterval(timer);
        setTerminandoVideo(true);
        Promise.allSettled(pendientesVideo.current).then(() => setTimeout(() => { if (vivo) { setTerminandoVideo(false); setFase("fin"); } }, 400));
      }
    }, 150);
    return () => { vivo = false; clearInterval(timer); };
  }, [fase]);

  // Analizar una o VARIAS grabaciones (video o audio) de un niño hablando: se suben una por una, el servidor mide cada palabra y al final se arma un solo informe.
  useEffect(() => {
    if (fase !== "subiendo") return undefined;
    let vivo = true;
    const n = lista.length || 1;
    let hecho = 0, tIni = Date.now();
    const timer = setInterval(() => { if (vivo) setProgreso(Math.min(95, Math.round((95 * (hecho + (1 - Math.exp(-(Date.now() - tIni) / 25000)))) / n))); }, 200);
    (async () => {
      try {
        const todos = [], avisos = [], textos = [];
        let dur = 0, pal = 0, segs = 0, noC = 0;
        for (const item of lista) {
          tIni = Date.now();
          try {
            const res = await analizarArchivo(item.file, { nombre: clave, sesionId: sesion, esperado: (item.esperado || "").trim() });
            if (!vivo) return;
            const hs = res.hallazgos || [];
            if (!hs.length) {
              avisos.push(res.transcripcion
                ? `«${item.file.name}»: se oyó «${res.transcripcion}», pero no hay un sonido para medir. Escribe qué palabra debía decir.`
                : `«${item.file.name}»: no se entendió ninguna palabra.`);
            }
            // con varios archivos los tiempos de cada uno no sirven en un solo video: se quitan
            todos.push(...hs.map((h) => ({ ...h, _archivo: item.file.name, _t0: h.t_inicio, _t1: h.t_fin, ...(n > 1 ? { t_inicio: null, t_fin: null } : {}) })));
            dur += res.duracion_s || 0; pal += res.palabras || 0; segs += res.segmentos || 0; noC += res.no_concluyentes || 0;
            if (res.transcripcion) textos.push(res.transcripcion);
          } catch (e) {
            if (!vivo) return;
            avisos.push(`«${item.file.name}»: ${e.message || "no se pudo analizar"}`);
          }
          hecho += 1;
        }
        if (!vivo) return;
        if (!todos.length) {
          setError(avisos.join("  ·  ") || "No se entendió ninguna palabra. Prueba con un audio más claro o escribe qué palabra debía decir.");
          setFase("inicio");
          return;
        }
        const fonemas = ["r", "ɾ", "s", "l", "p", "k", "g", "x", "b", "d", "f", "tʃ", "ɲ", "ʝ"];
        setHallazgos(todos);
        setHistorial(fonemas.map((f) => ({ id: `f-${f}`, fonema: f })));
        setInfoArchivo({ transcripcion: textos.join(" · "), palabras: pal, duracion_s: Math.round(dur * 10) / 10, segmentos: segs, no_concluyentes: noC, avisos, archivos: lista.length });
        setProgreso(100);
        guardarInforme({ hallazgos: todos, infoArchivo: { transcripcion: textos.join(" · "), palabras: pal, duracion_s: Math.round(dur * 10) / 10, segmentos: segs, no_concluyentes: noC, avisos, archivos: lista.length }, nombre: nombreRef.current || "", archivos: lista.map((x) => x.file) });
        setTimeout(() => { if (vivo) setFase("fin"); }, 700);
      } catch (e) {
        if (vivo) { setError(e.message || "No se pudo analizar el archivo."); setFase("inicio"); }
      }
    })();
    return () => { vivo = false; clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fase]);

  useEffect(() => {
    if (hayVideo && videoRef.current && streamRef.current && videoRef.current.srcObject !== streamRef.current) videoRef.current.srcObject = streamRef.current;
  });

  async function empezar(esc) {
    micOnRef.current = true; setMicOn(true);          // cada charla empieza con el micrófono encendido
    setError("");
    setEscenario(esc); escenarioRef.current = esc; setChat([]); reintentoVozRef.current = {};
    setHistorial([]); historialRef.current = []; setHallazgos([]); setFrases([]); setRespuestas([]); setPregunta(null); charlaPend.current = []; pendientesVideo.current = [];          // cada charla empieza de cero (antes arrastraba las estrellas de la anterior)
    try {
      await guardarConsentimiento(clave, "Sin casilla de autorización (registro automático de la sesión)", true, null);
      const s2 = (await nuevaSesion(clave, null)).sesion_id;
      setSesion(s2);
      try {
        streamRef.current = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_MIC, video: { width: 640, height: 480, facingMode: "user" } });
        setHayVideo(true);
      } catch {
        streamRef.current = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_MIC });   // sin cámara: solo voz
      }
      getHealth(getServerUrl()).then((h) => { if (h?.classes) clasesVisualRef.current = new Set(h.classes.map((c) => c.replace(/_(correcto|incorrecto)$/, ""))); });
      temaRef.current = Math.floor(Math.random() * 3);
      setFase("conversando");
      await siguiente([]);
    } catch (e) {
      const sinMic = e?.name === "NotFoundError" || /device not found/i.test(e?.message || "");
      const sinPermiso = e?.name === "NotAllowedError";
      setError(sinMic ? "El navegador no encuentra ningún micrófono. Conecta o activa uno (Windows: Configuración > Sonido > Entrada) y vuelve a intentar."
        : sinPermiso ? "El navegador no tiene permiso para usar el micrófono. Permítelo con el candado de la barra de direcciones y vuelve a intentar."
        : (e.message || "No se pudo empezar."));
      setFase("inicio");
    }
  }

  async function empezarArchivo() {
    setError("");
    try {
      await guardarConsentimiento(clave, "Sin casilla de autorización (registro automático de la sesión)", true, null);
      const s2 = (await nuevaSesion(clave, null)).sesion_id;
      setSesion(s2);
      setProgreso(0);
      setFase("subiendo");
    } catch (e) { setError(e.message || "No se pudo empezar."); }
  }

  function decir(texto, despues = null) {
    setHablando(true);
    let hecho = false;
    const fin = () => { setHablando(false); cortarInterrupcion(); if (despues && !hecho) { hecho = true; despues(); } };
    // Charla en tiempo real: si el niño empieza a hablar mientras Foni habla, Foni se calla y lo escucha enseguida.
    hablar(texto, { forzar: true, alTerminar: fin, alFallar: fin });
    // Foni dice la frase COMPLETA; solo se calla si el niño de verdad habla encima (voz fuerte y sostenida, y no en el primer segundo, para que su propia voz por los parlantes no la corte).
    if (micOnRef.current) setTimeout(() => { if (!hecho && vozSonando()) vigilarInterrupcion(() => { if (!hecho) { callar(); fin(); } }); }, 1200);
    // Solo por si el navegador no avisa que terminó. Nunca corta a Foni: si todavía suena (o se está preparando su voz), espera a que acabe la frase completa.
    const vigila = () => { if (vozSonando()) setTimeout(vigila, 500); else fin(); };
    setTimeout(vigila, Math.min(30000, 4000 + texto.length * 140));
  }

  function escucharLuego(ms = 200) {
    // El micrófono se abre solo cuando Foni terminó de hablar: así la frase siempre sale completa y nada la corta.
    const intentar = () => { if (vozSonando()) { setTimeout(intentar, 300); return; } if (continuoRef.current && !grabandoRef.current && !procesandoRef.current) responder(); };
    return () => setTimeout(intentar, ms);
  }

  // Interruptor del micrófono: encendido, Foni escucha siempre (incluso mientras habla); apagado, no escucha hasta que se vuelva a encender.
  function alternarMic() {
    if (micOnRef.current) {
      micOnRef.current = false; setMicOn(false);
      continuoRef.current = false; cortarInterrupcion();
      if (grabandoRef.current) listo();
    } else {
      micOnRef.current = true; setMicOn(true);
      continuoRef.current = true; pausadoRef.current = false; silenciosRef.current = 0; setEsperaToque(false);
      if (!grabandoRef.current && !procesandoRef.current) { callar(); cortarInterrupcion(); setHablando(false); responder(); }
    }
  }

  function cortarInterrupcion() {
    if (interrumpeRef.current) { clearInterval(interrumpeRef.current.id); try { interrumpeRef.current.ctx.close(); } catch { /* nada */ } interrumpeRef.current = null; }
  }
  function vigilarInterrupcion(alHablar) {
    cortarInterrupcion();
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      const pistas = streamRef.current?.getAudioTracks() || [];
      if (!AC || !pistas.length) return;
      const ctx = new AC(), an = ctx.createAnalyser(); an.fftSize = 1024;
      ctx.createMediaStreamSource(new MediaStream(pistas)).connect(an);
      const buf = new Uint8Array(an.fftSize);
      let seguidos = 0;
      const id = setInterval(() => {
        an.getByteTimeDomainData(buf);
        let suma = 0;
        for (const v of buf) { const x = (v - 128) / 128; suma += x * x; }
        const rms = Math.sqrt(suma / buf.length);
        seguidos = rms > 0.06 ? seguidos + 1 : 0;          // más exigente que para escuchar: la voz de Foni por los parlantes no debe cortarla
        if (seguidos * 90 >= INTERRUMPE_MS) { cortarInterrupcion(); alHablar(); }
      }, 90);
      interrumpeRef.current = { id, ctx };
    } catch { interrumpeRef.current = null; }
  }

  // Solo cuando el niño aprieta «Así se dice»: Foni dice la palabra despacio, sílaba por sílaba. Nunca se dice sola.
  function decirPalabra(w, antes = null, despues = null) {
    setHablando(true);
    hablarPalabraClara(w, { antes, despues, alTerminar: () => setHablando(false) });
    setTimeout(() => setHablando(false), 12000);
  }

  async function siguiente(h) {
    const hh = h.map((t, i) => (i === 0 ? { ...t, tema: temaRef.current } : t));      // el estilo del juego se sortea al empezar y se mantiene
    const p = await conversacionSiguiente(hh, escenarioRef.current, nombreRef.current || null, practicaRef.current);
    if (p.fin) { terminar(); return; }
    setPregunta(p);
    setChat((c) => [...c, { de: "foni", texto: p.pregunta }].slice(-12));
    setVerPista(false);
    setMensaje("");
    if (String(p.id).startsWith("img_") && !introHechaRef.current) {
      // Antes de la primera imagen, Foni le explica al niño qué va a hacer.
      introHechaRef.current = true;
      const t = practicaRef.current
        ? "¡Vamos a jugar otro ratito! Te voy a mostrar las palabras que más te costaron. Dime lo que ves. Yo te escucho solita y cuando termines de hablar sigo con la siguiente. ¡Tú puedes!"
        : "¡Muy bien! Ahora vamos a jugar un jueguito. Te voy a mostrar dibujos. Dime en voz alta qué es. Yo te escucho solita y cuando termines de hablar sigo con la siguiente. ¡Tú puedes!";
      setIntro(t);
      continuoRef.current = micOnRef.current;
      decir(t);
      return;
    }
    // Charla en tiempo real: el permiso del micrófono ya se dio al empezar, así que no hace falta tocar nada: Foni habla y después escucha sola.
    if (!pausadoRef.current) { continuoRef.current = micOnRef.current; setEsperaToque(false); }
    decir(p.pregunta, escucharLuego());
  }

  async function cambiarAventura(id) {
    setCambiando(false);
    setEscenario(id); escenarioRef.current = id;
    callar();
    try { await siguiente(historial); } catch { terminar(); }
  }

  // Práctica: vuelve a abrir el juego solo con las palabras que salieron mal en el informe (sin saludo). Al terminar se muestra un informe nuevo de esas palabras.
  async function iniciarPractica(lista) {
    callar();
    setError("");
    // Primero se pide el micrófono: si no hay, el informe se queda como estaba (antes se borraba y salía vacío).
    let flujo = null, conVideo = false;
    try {
      try {
        flujo = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_MIC, video: { width: 640, height: 480, facingMode: "user" } });
        conVideo = true;
      } catch {
        flujo = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_MIC });
      }
    } catch (e) {
      const sinPermiso = e?.name === "NotAllowedError";
      setError(sinPermiso ? "El navegador no tiene permiso para usar el micrófono. Permítelo con el candado de la barra de direcciones y vuelve a intentar."
        : "No se pudo abrir el micrófono: conecta o activa uno (Windows: Configuración > Sonido > Entrada) y vuelve a intentar.");
      return;
    }
    streamRef.current = flujo; setHayVideo(conVideo);
    reintentoVozRef.current = {};
    practicaRef.current = lista; setPractica(lista); introHechaRef.current = false; reintentoRef.current = {}; setIntro(null);
    borrarInforme();
    setHallazgos([]); setRespuestas([]); setHistorial([]); setInfoArchivo(null); setArchivo(null); setPregunta(null); setChat([]);
    pendientesVideo.current = []; charlaPend.current = [];
    temaRef.current = Math.floor(Math.random() * 3);
    try {
      setFase("conversando");
      await siguiente([]);
    } catch { practicaRef.current = null; setPractica(null); setFase("fin"); }
  }

  // Al final de la charla se analiza todo lo guardado, una respuesta tras otra (voz, palabras, boca), y recién ahí se arma el informe.
  async function procesarCharla() {
    const lista = charlaPend.current; charlaPend.current = [];
    for (let k = 0; k < lista.length; k++) {
      const { p, blob, videoListo } = lista[k];
      setAnalisisTxt(`Analizando lo que dijiste: ${k + 1} de ${lista.length}`);
      try {
        const vid = await videoListo.catch(() => null);
        const r = await conversacionTurno(blob, { nombre: clave, sesionId: sesion, preguntaId: p.id, fonema: p.fonema || "", objetivos: p.objetivos, video: vid });
        if (!r.transcripcion || r.calidad_ok === false) continue;
        if (p.id === "c0") { const n = sacarNombre(r.transcripcion); setNombreDicho(n); nombreRef.current = n; }
        if (p.id !== "c0") setFrases((f) => [...f, { pregunta: p.pregunta, texto: r.transcripcion, palabras: r.frase_palabras || [], perfil: p.id === "c1" || p.id === "c2", medio: vid || blob, senales: r.senales || null, reintento: !!p.reintento }]);
        await registrarHallazgos(p, r, videoListo);
      } catch { /* una respuesta que falla no frena el resto */ }
    }
    setAnalisisTxt("");
  }

  function terminar() {
    pendientesVideo.current.push(procesarCharla());
    continuoRef.current = false;
    callar();
    detenerVigilancia();
    try { streamRef.current?.getTracks().forEach((t) => t.stop()); } catch { /* nada */ }
    setHayVideo(false);
    setProgreso(0);
    setFase("analizando");
  }

  function detenerVigilancia() {
    if (vigRef.current) { clearInterval(vigRef.current.id); try { vigRef.current.ctx.close(); } catch { /* nada */ } vigRef.current = null; }
    setNivel(0);
  }

  // Como el modo de voz de un asistente: mide el volumen del micrófono, mueve el círculo y cierra la grabación solo cuando el niño termina de hablar.
  function vigilarVoz() {
    detenerVigilancia();
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      const pistas = streamRef.current.getAudioTracks();
      if (!AC || !pistas.length) return;
      const ctx = new AC();
      const an = ctx.createAnalyser(); an.fftSize = 1024;
      ctx.createMediaStreamSource(new MediaStream(pistas)).connect(an);
      const buf = new Uint8Array(an.fftSize);
      const t0 = Date.now(); let hablo = false, ultimaVoz = t0, iniVoz = 0, piso = 0, n = 0, vozMs = 0;
      const id = setInterval(() => {
        an.getByteTimeDomainData(buf);
        let suma = 0;
        for (const v of buf) { const x = (v - 128) / 128; suma += x * x; }
        const rms = Math.sqrt(suma / buf.length);
        setNivel(Math.min(1, rms * 7));
        const ahora = Date.now();
        // El ruido de fondo se mide en el primer medio segundo: la voz es lo que lo supera con claridad, y mientras se oiga algo por encima del ruido (voz suave, aire,
        // la «e» alargada de quien piensa) la frase sigue; solo cuenta como silencio lo que está al nivel del ruido.
        if (!hablo && n < 5) { piso = (piso * n + rms) / (n + 1); n += 1; }
        const habla = Math.max(UMBRAL_VOZ, piso * 3), suave = Math.max(UMBRAL_VOZ * 0.5, piso * 1.6);
        // Un ruido suelto (un golpe, una tos, el aire) no cuenta como respuesta: hace falta voz sostenida (unos 0,4 s en total). Si no, se sigue esperando y NO se pasa a la siguiente.
        if (rms > habla) {
          vozMs += 90;
          if (!hablo && vozMs >= 360) { hablo = true; iniVoz = ahora - vozMs; huboVozRef.current = true; }
          if (hablo) ultimaVoz = ahora;
        } else if (hablo && rms > suave) ultimaVoz = ahora;
        if (!grabandoRef.current) return;
        if (hablo && ahora - ultimaVoz > SILENCIO_MS && ahora - iniVoz > HABLA_MIN_MS) listo();
        else if (!hablo && ahora - t0 > ESPERA_VOZ_MS) listo();
      }, 90);
      vigRef.current = { id, ctx };
    } catch { vigRef.current = null; }
  }

  function responder() {
    callar();
    if (!streamRef.current || !recRef.current.start(streamRef.current)) { setMensaje("No pude usar el micrófono."); return; }
    // También se graba el VIDEO de la respuesta: el modelo TCN + Conformer mira la boca cuando dice una palabra que conoce.
    videoRecRef.current = null; videoChunksRef.current = [];
    try {
      const vt = streamRef.current.getVideoTracks?.() || [];
      if (vt.length && window.MediaRecorder) {
        const tipo = ["video/webm;codecs=vp8,opus", "video/webm", "video/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
        const at = streamRef.current.getAudioTracks?.() || [];          // el video lleva también la voz: en el informe se oye lo que dijo
        const mr = new MediaRecorder(new MediaStream([...vt, ...at]), tipo ? { mimeType: tipo } : undefined);
        mr.ondataavailable = (e) => { if (e.data?.size) videoChunksRef.current.push(e.data); };
        mr.start();
        videoRecRef.current = mr;
      }
    } catch { videoRecRef.current = null; }
    huboVozRef.current = false;
    grabandoRef.current = true;
    setGrabando(true);
    timerRef.current = setTimeout(() => { if (grabandoRef.current) listo(); }, MAX_RESPUESTA_MS);
    vigilarVoz();
  }

  // El niño no dijo nada: no se felicita ni se pasa a la siguiente; Foni espera, pregunta otra vez y, si sigue callado, lo dejan para un ratito.
  function manejarSilencio() {
    silenciosRef.current += 1;
    setProcesando(false);
    if (silenciosRef.current >= 2) {
      // Como un asistente de voz: no se corta ni se pone en pausa; sigue escuchando en silencio hasta que el niño hable (o apague el micrófono).
      setMensaje("Te sigo escuchando…");
      escucharLuego(300)();
    } else {
      setMensaje("");
      decir("¿Sigues ahí? No te oí. Dímelo otra vez cuando quieras.", escucharLuego(300));
    }
  }

  // Guarda lo medido en una respuesta y mira el VIDEO de cada palabra (labios y TCN + Conformer) en segundo plano.
  function registrarHallazgos(p, r, videoListo) {
    if (!r.hallazgos?.length) return;
    const etiqueta = `${p.id}-${Date.now()}`;
    setHallazgos((h) => [...h, ...r.hallazgos.map((x) => ({ ...x, camara: null, _etiqueta: etiqueta }))]);
    const quita = (t) => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    const tarea = (async () => {
      const vb = await videoListo;
      if (!vb) return;
      for (const base of [...new Set(r.hallazgos.map((h) => quita(h.objetivo)))].filter(Boolean).slice(0, 4)) {         // la boca se mira en cada palabra dicha (hasta 4 por respuesta)
        const v = await predictVideo(getServerUrl(), vb, base);
        const camara = v && v.valid ? { ...(v.en_modelo ? { prob_correcto: v.prob_correcto, prob_incorrecto: v.prob_incorrecto, clase: v.clase, prob: v.prob } : {}), labios: v.labios || null } : null;
        setHallazgos((hs) => hs.map((h) => (h._etiqueta === etiqueta && quita(h.objetivo) === base ? { ...h, camara } : h)));
      }
    })().catch(() => {});
    pendientesVideo.current.push(tarea);
    return tarea;
  }

  async function listo() {
    clearTimeout(timerRef.current);
    if (!grabandoRef.current) return;
    detenerVigilancia();
    grabandoRef.current = false;
    setGrabando(false);
    const blob = recRef.current.stop();
    const p = preguntaRef.current || pregunta;
    const mr = videoRecRef.current;
    videoRecRef.current = null;
    const videoListo = mr
      ? new Promise((ok) => {
          mr.onstop = () => ok(videoChunksRef.current.length ? new Blob(videoChunksRef.current, { type: mr.mimeType || "video/webm" }) : null);
          try { mr.stop(); } catch { ok(null); }
        })
      : Promise.resolve(null);
    if (!blob) { setMensaje("No se oyó nada. Foni sigue escuchando."); return; }
    // CHARLA EN TIEMPO REAL: si en toda la respuesta no se oyó voz, es silencio (sin esperar al servidor). Si hubo voz, la respuesta se analiza en SEGUNDO PLANO y Foni
    // sigue con la siguiente pregunta enseguida, sin que el niño espere. (Solo con el saludo se espera, porque ahí se obtiene el nombre.)
    if (p.charla) {
      if (!huboVozRef.current) { manejarSilencio(); return; }
      silenciosRef.current = 0;
      // La charla SOLO ESCUCHA: cada respuesta (audio y video) se guarda y Foni sigue enseguida. El análisis completo se hace al final (procesarCharla), para no hacer esperar.
      charlaPend.current.push({ p, blob, videoListo });
      const nuevoC = [...historialRef.current, { id: p.id, fonema: p.fonema, hallo_palabra: true, dijo_no: false, menciono: [], comentario: null, otra_cosa: false, voz_baja: false, con_error: false, error_en: [] }];
      historialRef.current = nuevoC;
      setHistorial(nuevoC);
      setMensaje("");
      try { await siguiente(nuevoC); } catch { terminar(); }
      return;
    }
    setProcesando(true);
    let turno = { id: p.id, fonema: p.fonema, hallo_palabra: false, dijo_no: false };
    try {
      const r = await conversacionTurno(blob, { nombre: clave, sesionId: sesion, preguntaId: p.id, fonema: p.fonema || "", objetivos: p.objetivos });
      // Si el niño no dijo nada, NO se felicita ni se pasa a la siguiente: Foni pregunta otra vez; si sigue en silencio, lo dejan para un ratito.
      if (!r.transcripcion || r.calidad_ok === false) {
        silenciosRef.current += 1;
        setProcesando(false);
        if (silenciosRef.current >= 2) {
          continuoRef.current = false; pausadoRef.current = true; setEsperaToque(true);
          setMensaje("Lo dejamos para un ratito. Toca el micrófono cuando quieras seguir.");
          decir("Está bien, lo dejamos para un ratito. Cuando quieras seguir, toca el micrófono verde.");
        } else {
          setMensaje("");
          decir("¿Me escuchas? No te oí. Dímelo otra vez, ¡más fuertecito!", escucharLuego());
        }
        return;
      }
      silenciosRef.current = 0;
      turno = { ...turno, hallo_palabra: r.hallo_palabra, dijo_no: r.dijo_no };
      setChat((c) => [...c, { de: "nino", texto: r.transcripcion ? `«${r.transcripcion}»` : "🎤 …" }].slice(-12));
      // Si en el primer intento no se entendió la palabra, Foni da una pista y le da otra oportunidad (una sola).
      if (String(p.id).startsWith("img_") && !r.hallo_palabra && !r.dijo_no && !reintentoRef.current[p.id]) {
        reintentoRef.current[p.id] = true;
        setProcesando(false);
        setVerPista(true);
        setMensaje("");
        decir(`¡Casi! Te ayudo. ${p.pista || ""} Dime otra vez, ¿qué ves en la imagen?`, escucharLuego());
        return;
      }
      if (p.id !== "c0" && r.transcripcion) videoListo.then((v) => setFrases((f) => [...f, { pregunta: p.pregunta, texto: r.transcripcion, palabras: r.frase_palabras || [], perfil: p.id === "c1" || p.id === "c2", medio: v || blob, senales: r.senales || null, reintento: !!p.reintento }]));
      if (p.id === "c0" && r.transcripcion) { const n = sacarNombre(r.transcripcion); setNombreDicho(n); nombreRef.current = n; }   // «me llamo Ana» -> Ana
      if (String(p.id).startsWith("img_")) {
        const vbR = await videoListo;
        setRespuestas((x) => [...x, { palabra: p.objetivos?.[0]?.palabra || "", imagen: p.imagen, audio: blob, video: vbR }]);
      }
      if (r.hallazgos?.length) {
        // El resultado del audio se guarda enseguida y el niño sigue con la siguiente imagen; el análisis del VIDEO (labios y TCN + Conformer) tarda más y corre en
        // segundo plano: cuando termina se agrega a esa palabra. El informe espera a que todos terminen.
        const etiqueta = `${p.id}-${Date.now()}`;
        setHallazgos((h) => [...h, ...r.hallazgos.map((x) => ({ ...x, camara: null, _etiqueta: etiqueta }))]);
        const tarea = (async () => {
          const vb = await videoListo;
          if (!vb) return;
          const bases = new Set(r.hallazgos.map((h) => String(h.objetivo || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()));
          for (const base of [...bases].filter(Boolean).slice(0, 4)) {         // la boca se mira en cada palabra dicha (hasta 4 por respuesta)
            const v = await predictVideo(getServerUrl(), vb, base);
            const camara = v && v.valid ? { ...(v.en_modelo ? { prob_correcto: v.prob_correcto, prob_incorrecto: v.prob_incorrecto, clase: v.clase, prob: v.prob } : {}), labios: v.labios || null } : null;
            setHallazgos((hs) => hs.map((h) => (h._etiqueta === etiqueta && String(h.objetivo || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase() === base ? { ...h, camara } : h)));
          }
        })().catch(() => {});
        pendientesVideo.current.push(tarea);
      }
      setMensaje("Gracias.");
    } catch (e) {
      setMensaje(e.message && /autoriz/i.test(e.message) ? e.message : "Gracias.");
    }
    const nuevo = [...historialRef.current, turno];
    setHistorial(nuevo);
    setProcesando(false);
    try { await siguiente(nuevo); } catch { terminar(); }
  }

  function saltar() {
    callar();
    const nuevo = [...historial, { id: pregunta.id, fonema: pregunta.fonema, hallo_palabra: false, dijo_no: true }];
    setHistorial(nuevo);
    siguiente(nuevo).catch(terminar);
  }

  if (fase === "cargando") return <Marco><p className="conv-centro">Cargando…</p></Marco>;
  if (fase === "error") return <Marco><p className="conv-centro conv-error">{error}</p></Marco>;

  if (fase === "aventura") {
    return (
      <Marco paso={1}>
        <div className="aventura">
          <h2>¡Hola! Soy Foni 🦉</h2>
          <p>¿A dónde quieres ir hoy? Elige una aventura y vamos a charlar.</p>
          {error && <p className="conv-error conv-centrado">{error}</p>}
          <div className="aventura-lista">
            {Object.entries(AVENTURAS).map(([id, a]) => (
              <button key={id} className={`aventura-carta ${id}`} onClick={() => empezar(id)}>
                <span>{a.emoji}</span><b>{a.nombre}</b>
              </button>
            ))}
          </div>
          <button className="conv-enlace" onClick={() => setFase("inicio")}>← Volver</button>
        </div>
      </Marco>
    );
  }

  if (fase === "inicio") {
    return (
      <Marco paso={1}>
        <div className="conv-hero">
          <h1>Tamizaje de pronunciación infantil</h1>
          <p>Elige cómo analizar al niño.</p>
        </div>
        {error && <p className="conv-error conv-centrado">{error}</p>}
        <div className="conv-opciones">
          <section className="conv-opcion">
            <div className="conv-icono">🎙️</div>
            <h2>Grabar al niño</h2>
            <p>Foni <b>conversa</b> con el niño: le hace preguntas y él contesta hablando, como en una charla. Usa el <b>micrófono y la cámara</b>. Foni primero lo conoce (nombre, edad, familia) y luego juegan a las adivinanzas: «completa la frase». Son unos 8 minutos de juego.</p>
            <button className="conv-boton conv-grande" disabled={!acepta} onClick={() => empezar(null)}>🎙️ Empezar a grabar</button>
          </section>
          <section className="conv-opcion">
            <div className="conv-icono">🎬</div>
            <h2>Subir un video o audio</h2>
            <p>Si ya tienes una grabación del niño hablando. Formatos: mp4, webm, mov, mp3 o wav (hasta 5 minutos).</p>
            <div className="conv-paso"><b>1</b> Elige uno o varios archivos</div>
            <label className={`conv-archivo ${lista.length ? "listo" : ""}`}>
              <input type="file" multiple accept="video/*,audio/*" onChange={(ev) => elegirArchivos(ev.target.files)} />
              <span className="conv-archivo-ico">{lista.length ? "✅" : "📁"}</span>
              <span className="conv-archivo-txt">{lista.length === 0 ? "Toca aquí y elige videos o audios (puedes elegir varios)" : lista.length === 1 ? lista[0].file.name : `${lista.length} archivos elegidos`}</span>
              {lista.length > 0 && <small>{(lista.reduce((s, x) => s + x.file.size, 0) / 1048576).toFixed(1)} MB · toca para cambiarlos</small>}
            </label>
            <div className="conv-paso"><b>2</b> Empieza el análisis</div>
            <button className="conv-boton conv-grande conv-analizar" disabled={!acepta || !lista.length} onClick={empezarArchivo}>▶ {lista.length > 1 ? `Analizar los ${lista.length} archivos` : "Analizar el archivo"}</button>
          </section>
        </div>
      </Marco>
    );
  }

  if (fase === "subiendo") {
    const segundos = Math.max(5, Math.ceil(((100 - progreso) / 100) * 90));
    return (
      <Marco paso={2}>
        <div className="conv-analizando">
          <h2>Analizando la grabación</h2>
          <p className="conv-archivo-nombre">{lista.length > 1 ? `${lista.length} archivos` : lista[0]?.file.name}</p>
          <div className="conv-barra" role="progressbar" aria-valuenow={progreso} aria-valuemin={0} aria-valuemax={100}><div style={{ width: `${progreso}%` }} /></div>
          <p className="conv-porcentaje">{progreso} % · {progreso >= 100 ? "listo" : `puede tardar hasta ${segundos} s`}</p>
          <ul className="conv-pasos">
            {[[5, "Sacando la voz del archivo"], [25, "Partiendo el audio en frases y escuchando lo que dice"], [55, "Midiendo cada sonido de cada palabra"], [85, "Preparando el análisis para el profesional"]].map(([desde, texto]) => (
              <li key={texto} className={progreso >= desde + 20 ? "hecho" : progreso >= desde ? "activo" : ""}>
                <span>{progreso >= desde + 20 ? "✓" : progreso >= desde ? "…" : "○"}</span> {texto}
              </li>
            ))}
          </ul>
          <p className="conv-nota">Tarda según lo largo que sea el archivo. No cierres esta página.</p>
        </div>
      </Marco>
    );
  }

  if (fase === "analizando") {
    const pasos = [
      [10, "Escuchando y transcribiendo lo que dijo el niño"],
      [35, "Comparando los sonidos de cada palabra con los esperados"],
      [60, "Revisando cómo movió la boca (cámara)"],
      [80, "Preparando el análisis para el profesional"],
    ];
    const segundos = Math.max(0, Math.ceil(((100 - progreso) / 100) * 6));
    return (
      <Marco paso={2}>
        <div className="conv-analizando">
          <h2>Analizando la conversación</h2>
          <p className="conv-premio">{"⭐".repeat(Math.min(historial.length, 6))} ¡Gracias por conversar{nombreDicho ? `, ${nombreDicho}` : ""}! {historial.length >= 5 ? "🏅 Insignia: Gran conversador" : "🏅 Insignia: Buen comienzo"}</p>
          <div className="conv-barra" role="progressbar" aria-valuenow={progreso} aria-valuemin={0} aria-valuemax={100}><div style={{ width: `${progreso}%` }} /></div>
          <p className="conv-porcentaje">{progreso >= 100 ? (analisisTxt || (terminandoVideo ? "terminando de analizar el video de la boca…" : "listo")) : `${progreso} %`}</p>
          {analisisTxt && <p className="conv-nota">Esto tarda un poco: se revisa cada palabra, el sonido y la boca. No cierres esta página.</p>}
          <ul className="conv-pasos">
            {pasos.map(([desde, texto]) => (
              <li key={texto} className={progreso >= desde + 15 ? "hecho" : progreso >= desde ? "activo" : ""}>
                <span>{progreso >= desde + 15 ? "✓" : progreso >= desde ? "…" : "○"}</span> {texto}
              </li>
            ))}
          </ul>
          <p className="conv-nota">Se mide cada sonido de cada palabra que dijo el niño (también las que dijo distinto) y se compara con cómo debería sonar. Después verás qué pasa y qué sonidos conviene practicar.</p>
        </div>
      </Marco>
    );
  }

  if (fase === "fin") {
    return (
      <Marco paso={3}>
        <div className="conv-resultados conv-ancho">
          <h2>{practica ? "Práctica" : "Análisis final"}{nombreDicho ? ` de ${nombreDicho}` : ""}</h2>
          <p className="conv-sub">
            {infoArchivo
              ? `${infoArchivo.archivos > 1 ? `${infoArchivo.archivos} archivos · ` : ""}${infoArchivo.duracion_s} s de grabación · ${infoArchivo.palabras} palabras analizadas${infoArchivo.no_concluyentes ? ` · ${infoArchivo.no_concluyentes} frases con mal audio` : ""}`
              : "Conversación terminada"}
          </p>
          {error && <p className="conv-error">{error}</p>}
          {infoArchivo?.avisos?.length > 0 && <p className="conv-error">{infoArchivo.avisos.join("  ·  ")}</p>}
          <div className="informe-hoja">
            <VistaFinal hallazgos={hallazgos} archivo={archivo} archivos={archivosTodos} duracion={infoArchivo?.duracion_s} respuestas={respuestas} nombre={nombreDicho} frases={frases} onPracticar={iniciarPractica} />
          </div>
          <div className="conv-pie">
            <button className="conv-boton conv-sec" onClick={async () => { await borrarInforme(); window.location.reload(); }}>Nueva evaluación</button>
          </div>
        </div>
      </Marco>
    );
  }

  return (
    <Marco paso={1}>
      <div className={`nino ${escenario || ""}`}>
        
        <div className="nino-avance" aria-label="Avance">
          <span className="nino-mision">🚀 {pregunta?.tema_titulo || "Misión con Foni"}</span>
          <div className="nino-camino">
            {Array.from({ length: practica ? practica.length : (pregunta?.total || TOTAL_PREGUNTAS) }).map((_, i) => {
              const hechas = Math.max(0, historial.length - (practica ? 0 : 1));
              return <i key={i} className={i < hechas ? "hecha" : i === hechas ? "actual" : ""}>{i < hechas ? "⭐" : i === hechas ? "🚀" : ""}</i>;
            })}
          </div>
          <span className="nino-cuenta">{Math.max(0, historial.length - (practica ? 0 : 1))} de {practica ? practica.length : (pregunta?.total || TOTAL_PREGUNTAS)} estrellas</span>
        </div>
        {procesando && (
          <div className="nino-fiesta" aria-hidden="true">
            {["⭐", "🎉", "✨", "🌟", "🎈", "✨", "⭐", "🎉"].map((e, i) => <span key={i} style={{ left: `${6 + i * 12}%`, animationDelay: `${i * 0.12}s` }}>{e}</span>)}
          </div>
        )}
        {chat.length > 1 && (
          <div className="nino-chat" aria-label="Conversación">
            {chat.slice(0, -1).slice(-4).map((m, i) => <p key={i} className={`nino-msg ${m.de}`}>{m.de === "foni" ? "🦉 " : ""}{m.texto}</p>)}
          </div>
        )}
        <div className="nino-escena">
          <div className={`nino-fono ${hablando ? "habla" : ""} ${grabando ? "escucha" : ""}`} aria-hidden="true">🦉</div>
          <div className="nino-burbuja">
            <p className="nino-nombre">Foni</p>
            <p className="nino-pregunta">{pregunta?.pregunta}</p>
          </div>
        </div>
        {pregunta?.imagen && <div className="nino-imagen tocable" aria-label="Imagen" title="Toca el dibujo para escuchar otra vez" onClick={() => !grabando && !procesando && decir(pregunta.pregunta, escucharLuego())}>{/^[A-ZÁÉÍÓÚÜÑ ]+$/.test(pregunta.imagen) ? <span className="nino-letras">{[...pregunta.imagen].map((c, i) => <b key={i} style={{ background: ["#f43f5e", "#f59e0b", "#22c55e", "#3b82f6", "#a855f7"][i % 5] }}>{c}</b>)}</span> : pregunta.imagen}</div>}
        {pregunta?.imagen && !pregunta?.charla && pregunta?.objetivos?.[0]?.palabra && (practica || verPista) && <p className="nino-palabra">{practica ? "Di esta palabra" : "Es"}: <b>{pregunta.objetivos[0].palabra}</b></p>}
        {pregunta?.imagen && !pregunta?.charla && pregunta?.objetivos?.[0]?.palabra && (() => {
          const pal = pregunta.objetivos[0].palabra;
          const sil = silabas(pal);
          const clave = (SONIDOS[pregunta.fonema === "ɡ" ? "g" : pregunta.fonema] || {}).clave;
          const cara = clave ? pistaCara(clave) : null;
          return (
            <div className="nino-guia">
              {(practica || verPista) && <div className="nino-silabas" aria-label={`Se dice ${sil.join(" ")}`}>{sil.map((x, i) => <span key={i}>{x}</span>)}</div>}
              <button className="nino-btn oir" onClick={() => decirPalabra(pal)} disabled={grabando || procesando}>🔊 Así se dice</button>
              {(practica || verPista) && cara && <p className="nino-como">{cara.parte} {cara.texto}</p>}
            </div>
          );
        })()}
        {verPista && pregunta?.pista && <p className="nino-pista">💡 {pregunta.pista}</p>}
        <div className="nino-turno">
          {!grabando ? (
            pregunta?.charla ? (
              <div className={`nino-mic ${micOn ? "" : "apagado"}`} role="status" aria-live="polite">
                <span>{micOn ? "🎤" : "🔇"}</span>
                <b>{procesando ? "Pensando…" : !micOn ? "Micrófono apagado" : "Te escucho…"}</b>
              </div>
            ) : (
              <button className="nino-mic tocable" onClick={() => { silenciosRef.current = 0; pausadoRef.current = false; continuoRef.current = micOnRef.current; setEsperaToque(false); callar(); cortarInterrupcion(); setHablando(false); responder(); }} disabled={procesando || !pregunta} aria-label="Hablar">
                <span>🎤</span>
                <b>{procesando ? "Pensando…" : "Toca y habla"}</b>
              </button>
            )
          ) : (
            pregunta?.charla ? (
              <div className="nino-mic grabando" role="status" aria-live="polite" style={{ "--nivel": nivel }}>
                <span className="nino-ondas"><i /><i /><i /><i /><i /></span>
                <b>Te escucho…</b>
              </div>
            ) : (
              <button className="nino-mic tocable grabando" onClick={listo} aria-label="Terminé" style={{ "--nivel": nivel }}>
                <span className="nino-ondas"><i /><i /><i /><i /><i /></span>
                <b>Te escucho… (toca cuando termines)</b>
              </button>
            )
          )}
          <div className="nino-aux">
            <button className="nino-btn oir" onClick={() => decir(pregunta.pregunta, escucharLuego())} disabled={grabando || procesando || !pregunta}>🔊 Escuchar otra vez</button>
            {pregunta?.pista && <button className="nino-btn pista" onClick={() => { setVerPista(true); decir(pregunta.pista); }} disabled={grabando || procesando}>💡 Una pista</button>}
            <button className="nino-btn nose" onClick={saltar} disabled={grabando || procesando || !pregunta}>🤷 No sé</button>
          </div>
          <p className="nino-msj">{procesando ? "¡Gracias! Foni te está escuchando…" : mensaje}</p>
        </div>
        <div className="nino-ctrl">
          <button className={`nino-btn micsw ${micOn ? "activo" : "apagado"}`} onClick={alternarMic} aria-pressed={micOn}>{micOn ? "🎙️ Micrófono activo" : "🔇 Micrófono apagado"}</button>
          <button className="nino-btn pausa" onClick={() => { callar(); setPausa(true); }} disabled={grabando || procesando}>⏸ Pausa</button>
          <button className="nino-btn fin" onClick={terminar} disabled={grabando || procesando}>🏁 Terminar</button>
        </div>
        {intro && (
          <div className="nino-capa"><div className="nino-modal"><h3>🎮 ¡Vamos a jugar!</h3><p>{intro}</p>
            <button className="conv-boton" onClick={() => { callar(); setIntro(null); continuoRef.current = micOnRef.current; if (pregunta) decir(pregunta.pregunta, escucharLuego()); }}>▶ ¡Empezar!</button></div></div>
        )}
        {pausa && (
          <div className="nino-capa"><div className="nino-modal"><h3>Pausa ⏸</h3><p>Foni espera. Cuando quieras seguimos.</p>
            <button className="conv-boton" onClick={() => setPausa(false)}>▶ Seguir</button></div></div>
        )}
        <div className={`nino-camara ${grabando ? "rec" : ""}`}>
          {hayVideo ? <video ref={videoRef} autoPlay muted playsInline /> : <span>Solo voz</span>}
        </div>
      </div>
    </Marco>
  );
}

const PASOS = ["Entrada", "Análisis", "Informe"];

// Recorrido de FonoKids: 1 entrada (imágenes habladas o grabación de audio/video) -> 2 análisis -> 3 informe.
export function Marco({ children, paso = 0 }) {
  return (
    <div className="conv-pantalla">
      <header className="conv-cabecera">
        <svg className="conv-logo" viewBox="0 0 40 40" aria-hidden="true"><g fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round"><path d="M6 20v0M12 13v14M18 8v24M24 14v12M30 10v20M35 20v0"/></g></svg>
        <div><b>Fono<i>Kids</i></b><span>Tamizaje fonético infantil · audio + video</span></div>
      </header>
      {paso > 0 && (
        <ol className="conv-recorrido" aria-label="Recorrido">
          {PASOS.map((n, i) => <li key={n} className={i + 1 === paso ? "on" : i + 1 < paso ? "hecho" : ""}><i>{i + 1}</i>{n}</li>)}
        </ol>
      )}
      <main>{children}</main>
    </div>
  );
}

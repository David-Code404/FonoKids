import { useEffect, useRef, useState } from "react";
import { createAudioRecorder } from "../audioRecorder.js";
import { callar, hablar } from "../voz.js";
import { getServerUrl, getHealth, predictVideo } from "../api.js";
import {
  analizarArchivo, conversacionSiguiente, conversacionTurno, estadoEval, guardarConsentimiento, nuevaSesion, verConsentimiento,
} from "../evaluacionApi.js";
import { sacarNombre } from "../resultados.js";
import VistaFinal from "./VistaFinal.jsx";
import { armarEventos, armarImportante } from "../resultados.js";
import "./Conversacion.css";

// Conversación guiada (no es un juego): la herramienta le hace preguntas al niño, él responde con sus palabras, la cámara mira su boca
// y al final hay un informe para el adulto/profesional con los POSIBLES problemas observados. No es un diagnóstico.
const MAX_RESPUESTA_MS = 25000;
const AVENTURAS = {
  selva: { nombre: "La selva", emoji: "🌴" },
  oceano: { nombre: "El océano", emoji: "🌊" },
  espacio: { nombre: "El espacio", emoji: "🚀" },
  granja: { nombre: "La granja", emoji: "🐮" },
};
// Micrófono: sube solo el volumen si el niño habla bajito, quita ruido y el eco de la voz de Foni.
const AUDIO_MIC = { echoCancellation: true, noiseSuppression: true, autoGainControl: true };
const TOTAL_PREGUNTAS = 6;      // 6 imágenes: las más importantes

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
  const [grabando, setGrabando] = useState(false);
  const [respuestas, setRespuestas] = useState([]);       // por cada imagen: palabra, audio y video de la respuesta (para el informe)
  const pendientesVideo = useRef([]);                       // análisis de video que siguen corriendo en segundo plano
  const [terminandoVideo, setTerminandoVideo] = useState(false);
  const [verPista, setVerPista] = useState(false);       // el niño pidió una pista para esta imagen
  const [hablando, setHablando] = useState(false);       // Foni está diciendo la pregunta (para animarlo)
  const [procesando, setProcesando] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const [informe, setInforme] = useState(false);
  const [hallazgos, setHallazgos] = useState([]);
  const [hayVideo, setHayVideo] = useState(false);
  const [progreso, setProgreso] = useState(0);
  const [archivo, setArchivo] = useState(null);          // grabación (video o audio) elegida para analizar
  const [infoArchivo, setInfoArchivo] = useState(null);  // {transcripcion, palabras, duracion_s, ...} del archivo analizado

  const streamRef = useRef(null);
  const recRef = useRef(createAudioRecorder());
  const videoRef = useRef(null);
  const timerRef = useRef(null);
  const grabandoRef = useRef(false);
  const videoRecRef = useRef(null);
  const videoChunksRef = useRef([]);
  const clasesVisualRef = useRef(new Set());

  useEffect(() => {
    let vivo = true;
    estadoEval().then((e) => {
      if (!vivo) return;
      if (!e.mysql) { setError("MySQL no está encendido. Enciéndelo y reinicia el servidor."); setFase("error"); } else setFase("inicio");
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

  // Analizar una GRABACIÓN (video o audio) de un niño hablando: se sube, el servidor mide cada palabra y después se arma el análisis final.
  useEffect(() => {
    if (fase !== "subiendo") return undefined;
    let vivo = true;
    const t0 = Date.now();
    const timer = setInterval(() => { if (vivo) setProgreso(Math.min(95, Math.round(95 * (1 - Math.exp(-(Date.now() - t0) / 25000))))); }, 200);
    (async () => {
      try {
        const res = await analizarArchivo(archivo, { nombre: clave, sesionId: sesion });
        if (!vivo) return;
        const fonemas = ["r", "ɾ", "s", "l", "p", "k", "g", "x", "b", "d", "f", "tʃ", "ɲ", "ʝ"];
        setHallazgos(res.hallazgos || []);
        setHistorial(fonemas.map((f) => ({ id: `f-${f}`, fonema: f })));
        setInfoArchivo({ transcripcion: res.transcripcion, palabras: res.palabras, duracion_s: res.duracion_s, segmentos: res.segmentos, no_concluyentes: res.no_concluyentes });
        setProgreso(100);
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
    setError("");
    setEscenario(esc); escenarioRef.current = esc;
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
      setFase("conversando");
      await siguiente([]);
    } catch (e) { setError(e.message || "No se pudo empezar."); setFase("inicio"); }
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

  function decir(texto) {
    setHablando(true);
    const fin = () => setHablando(false);
    hablar(texto, { forzar: true, alTerminar: fin, alFallar: fin });
    setTimeout(fin, Math.min(12000, 1500 + texto.length * 75));      // por si el navegador no avisa que terminó
  }

  async function siguiente(h) {
    const p = await conversacionSiguiente(h, escenarioRef.current, nombreRef.current || null);
    if (p.fin) { terminar(); return; }
    setPregunta(p);
    setVerPista(false);
    setMensaje("");
    decir(p.pregunta);
  }

  async function cambiarAventura(id) {
    setCambiando(false);
    setEscenario(id); escenarioRef.current = id;
    callar();
    try { await siguiente(historial); } catch { terminar(); }
  }

  function terminar() {
    callar();
    try { streamRef.current?.getTracks().forEach((t) => t.stop()); } catch { /* nada */ }
    setHayVideo(false);
    setProgreso(0);
    setFase("analizando");
  }

  function responder() {
    callar();
    if (!streamRef.current || !recRef.current.start(streamRef.current)) { setMensaje("No pude usar el micrófono."); return; }
    // También se graba el VIDEO de la respuesta: el modelo TCN + Conformer mira la boca cuando dice una palabra que conoce.
    videoRecRef.current = null; videoChunksRef.current = [];
    try {
      const vt = streamRef.current.getVideoTracks?.() || [];
      if (vt.length && window.MediaRecorder) {
        const tipo = ["video/webm;codecs=vp8", "video/webm", "video/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
        const mr = new MediaRecorder(new MediaStream(vt), tipo ? { mimeType: tipo } : undefined);
        mr.ondataavailable = (e) => { if (e.data?.size) videoChunksRef.current.push(e.data); };
        mr.start();
        videoRecRef.current = mr;
      }
    } catch { videoRecRef.current = null; }
    grabandoRef.current = true;
    setGrabando(true);
    timerRef.current = setTimeout(() => { if (grabandoRef.current) listo(); }, MAX_RESPUESTA_MS);
  }

  async function listo() {
    clearTimeout(timerRef.current);
    if (!grabandoRef.current) return;
    grabandoRef.current = false;
    setGrabando(false);
    const blob = recRef.current.stop();
    const p = pregunta;
    const mr = videoRecRef.current;
    videoRecRef.current = null;
    const videoListo = mr
      ? new Promise((ok) => {
          mr.onstop = () => ok(videoChunksRef.current.length ? new Blob(videoChunksRef.current, { type: mr.mimeType || "video/webm" }) : null);
          try { mr.stop(); } catch { ok(null); }
        })
      : Promise.resolve(null);
    if (!blob) { setMensaje("No se grabó nada. Toca «Responder» otra vez."); return; }
    setProcesando(true);
    let turno = { id: p.id, fonema: p.fonema, hallo_palabra: false, dijo_no: false };
    try {
      const r = await conversacionTurno(blob, { nombre: clave, sesionId: sesion, preguntaId: p.id, fonema: p.fonema || "", objetivos: p.objetivos });
      turno = { ...turno, hallo_palabra: r.hallo_palabra, dijo_no: r.dijo_no };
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
          const bases = new Set(r.hallazgos.filter((h) => h.via !== "conversacion").map((h) => String(h.objetivo || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()));
          for (const base of bases) {
            const v = await predictVideo(getServerUrl(), vb, base);
            const camara = v && v.valid ? { ...(v.en_modelo ? { prob_correcto: v.prob_correcto, prob_incorrecto: v.prob_incorrecto, clase: v.clase, prob: v.prob } : {}), labios: v.labios || null } : null;
            setHallazgos((hs) => hs.map((h) => (h._etiqueta === etiqueta && h.via !== "conversacion" && String(h.objetivo || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase() === base ? { ...h, camara } : h)));
          }
        })().catch(() => {});
        pendientesVideo.current.push(tarea);
      }
      setMensaje("Gracias.");
    } catch (e) {
      setMensaje(e.message && /autoriz/i.test(e.message) ? e.message : "Gracias.");
    }
    const nuevo = [...historial, turno];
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
            <p>Foni le muestra imágenes y el niño dice qué son. Usa el <b>micrófono y la cámara</b>. Son solo 6 imágenes: unos 2 a 3 minutos.</p>
            <button className="conv-boton conv-grande" disabled={!acepta} onClick={() => empezar(null)}>🎙️ Empezar a grabar</button>
          </section>
          <section className="conv-opcion">
            <div className="conv-icono">🎬</div>
            <h2>Subir un video o audio</h2>
            <p>Si ya tienes una grabación del niño hablando. Formatos: mp4, webm, mov, mp3 o wav (hasta 5 minutos).</p>
            <div className="conv-paso"><b>1</b> Elige el archivo</div>
            <label className={`conv-archivo ${archivo ? "listo" : ""}`}>
              <input type="file" accept="video/*,audio/*" onChange={(ev) => setArchivo(ev.target.files?.[0] || null)} />
              <span className="conv-archivo-ico">{archivo ? "✅" : "📁"}</span>
              <span className="conv-archivo-txt">{archivo ? archivo.name : "Toca aquí y elige un video o un audio"}</span>
              {archivo && <small>{(archivo.size / 1048576).toFixed(1)} MB · toca para cambiarlo</small>}
            </label>
            <div className="conv-paso"><b>2</b> Empieza el análisis</div>
            <button className="conv-boton conv-grande conv-analizar" disabled={!acepta || !archivo} onClick={empezarArchivo}>▶ Analizar el archivo</button>
            {!archivo && <p className="conv-ayuda-paso">Primero elige un archivo para poder analizarlo.</p>}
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
          <p className="conv-archivo-nombre">{archivo?.name}</p>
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
          <p className="conv-porcentaje">{progreso} % · {progreso >= 100 ? (terminandoVideo ? "terminando de analizar el video de la boca…" : "listo") : `quedan unos ${segundos} s`}</p>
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
          <h2>Análisis final{nombreDicho ? ` de ${nombreDicho}` : ""}</h2>
          <p className="conv-sub">
            {infoArchivo
              ? `${infoArchivo.duracion_s} s de grabación · ${infoArchivo.palabras} palabras analizadas${infoArchivo.no_concluyentes ? ` · ${infoArchivo.no_concluyentes} frases con mal audio` : ""}`
              : "Conversación terminada"}
          </p>
          <div className="informe-hoja">
            <VistaFinal hallazgos={hallazgos} archivo={archivo} duracion={infoArchivo?.duracion_s} respuestas={respuestas} nombre={nombreDicho} />
          </div>
          <div className="conv-pie">
            <button className="conv-boton conv-sec" onClick={() => window.location.reload()}>Nueva evaluación</button>
          </div>
        </div>
      </Marco>
    );
  }

  return (
    <Marco paso={1}>
      <div className={`nino ${escenario || ""}`}>
        
        <div className="nino-avance" aria-label="Avance">
          <span className="nino-mision">🚀 Misión con Foni</span>
          <div className="nino-camino">
            {Array.from({ length: TOTAL_PREGUNTAS }).map((_, i) => {
              const hechas = Math.max(0, historial.length - 1);
              return <i key={i} className={i < hechas ? "hecha" : i === hechas ? "actual" : ""}>{i < hechas ? "⭐" : i === hechas ? "🚀" : ""}</i>;
            })}
          </div>
          <span className="nino-cuenta">{Math.max(0, historial.length - 1)} de {TOTAL_PREGUNTAS} estrellas</span>
        </div>
        {procesando && (
          <div className="nino-fiesta" aria-hidden="true">
            {["⭐", "🎉", "✨", "🌟", "🎈", "✨", "⭐", "🎉"].map((e, i) => <span key={i} style={{ left: `${6 + i * 12}%`, animationDelay: `${i * 0.12}s` }}>{e}</span>)}
          </div>
        )}
        <div className="nino-escena">
          <div className={`nino-fono ${hablando ? "habla" : ""} ${grabando ? "escucha" : ""}`} aria-hidden="true">🦉</div>
          <div className="nino-burbuja">
            <p className="nino-nombre">Foni</p>
            <p className="nino-pregunta">{pregunta?.pregunta}</p>
          </div>
        </div>
        {pregunta?.imagen && <div className="nino-imagen" aria-label="Imagen">{pregunta.imagen}</div>}
        {verPista && pregunta?.pista && <p className="nino-pista">💡 {pregunta.pista}</p>}
        <div className="nino-turno">
          {!grabando ? (
            <button className="nino-mic" onClick={responder} disabled={procesando || !pregunta || hablando} aria-label="Hablar">
              <span>🎤</span>
              <b>{procesando ? "¡Bien hecho!" : hablando ? "Escucha a Foni…" : "¡Te toca a ti!"}</b>
            </button>
          ) : (
            <button className="nino-mic grabando" onClick={listo} aria-label="Terminé">
              <span className="nino-ondas"><i /><i /><i /><i /><i /></span>
              <b>Te escucho… toca cuando termines</b>
            </button>
          )}
          <div className="nino-aux">
            <button className="nino-btn oir" onClick={() => decir(pregunta.pregunta)} disabled={grabando || procesando || !pregunta}>🔊 Escuchar otra vez</button>
            {pregunta?.pista && <button className="nino-btn pista" onClick={() => { setVerPista(true); decir(pregunta.pista); }} disabled={grabando || procesando}>💡 Una pista</button>}
            <button className="nino-btn nose" onClick={saltar} disabled={grabando || procesando || !pregunta}>🤷 No sé</button>
          </div>
          <p className="nino-msj">{procesando ? "¡Qué bien lo dijiste! Ya viene la siguiente." : mensaje}</p>
        </div>
        <div className="nino-ctrl">
          <button className="nino-btn pausa" onClick={() => { callar(); setPausa(true); }} disabled={grabando || procesando}>⏸ Pausa</button>
          <button className="nino-btn fin" onClick={terminar} disabled={grabando || procesando}>🏁 Terminar</button>
        </div>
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

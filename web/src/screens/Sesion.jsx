import { useEffect, useRef, useState } from "react";
import { armarEventos } from "../resultados.js";
import { useAudio } from "./Forma.jsx";
import Resumen from "./Resumen.jsx";
import { callar, hablar } from "../voz.js";
import { getServerUrl } from "../api.js";

// Informe de la sesión: UNA FILA POR PALABRA con todo junto. A la izquierda la palabra y su resultado (lo bien y lo mal); en el centro el AUDIO (se puede
// escuchar, con su onda y espectrograma) y su veredicto; a la derecha el VIDEO de la boca (se puede ver) con las medidas de los labios y su veredicto.
const norm = (t) => String(t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const descApertura = (a) => (a < 0.08 ? "labios casi cerrados" : a < 0.22 ? "apertura media" : "boca muy abierta");
const TIPO = { sustitucion: "Sustitución", omision: "Omisión", distorsion: "Distorsión", adicion: "Adición" };

function Onda({ datos }) {
  const lienzo = useRef(null);
  useEffect(() => {
    const cv = lienzo.current;
    if (!cv || !datos) return;
    const W = cv.width, H = cv.height, mitad = Math.floor(H * 0.5), g = cv.getContext("2d");
    g.fillStyle = "#0e2438"; g.fillRect(0, 0, W, H);
    g.strokeStyle = "#7fd1c7"; g.beginPath();
    for (let c = 0; c < datos.COLS; c++) {
      const x = (c / datos.COLS) * W;
      g.moveTo(x, mitad / 2 - datos.onda[2 * c + 1] * (mitad / 2));
      g.lineTo(x, mitad / 2 - datos.onda[2 * c] * (mitad / 2));
    }
    g.stroke();
    const alto = H - mitad, cw = W / datos.COLS + 0.6;
    for (let c = 0; c < datos.COLS; c++) {
      for (let b = 0; b < datos.BINS; b++) {
        const v = datos.esp[c * datos.BINS + b];
        if (v < 0.12) continue;
        const k = Math.round(Math.min(1, v * 1.15) * 235 + 20);
        g.fillStyle = `rgb(${k},${Math.round(k * 0.85)},${Math.round(60 + k * 0.4)})`;
        g.fillRect((c / datos.COLS) * W, H - ((b + 1) / datos.BINS) * alto, cw, alto / datos.BINS + 0.6);
      }
    }
  }, [datos]);
  return <canvas ref={lienzo} width="420" height="120" className="ses-onda" />;
}

// Las direcciones temporales se crean y se liberan EN EL MISMO efecto (si se crean aparte, React las borra al montar y el audio/video no se reproducen).
function useUrls(audio, video) {
  const [u, setU] = useState({ audio: null, video: null });
  useEffect(() => {
    const a = audio ? URL.createObjectURL(audio) : null;
    const v = video ? URL.createObjectURL(video) : null;
    setU({ audio: a, video: v });
    return () => { if (a) URL.revokeObjectURL(a); if (v) URL.revokeObjectURL(v); };
  }, [audio, video]);
  return u;
}


// Cada sonido de la palabra en su momento, debajo de la onda, coloreado por su puntaje (verde bien, ámbar dudoso, rojo flojo). Al tocarlo se escucha ese tramo.
const colorGop = (g) => (g === null || g === undefined ? "#6b7886" : g >= -2 ? "#2e9e63" : g >= -4.25 ? "#d9a21b" : "#d6453f");
function Sonidos({ alineacion, dur, audioRef, alElegir, elegido, malos }) {
  if (!alineacion?.length || !dur) return null;
  function oir(a) {
    alElegir?.(a.f);
    const el = audioRef.current;
    if (!el) return;
    el.currentTime = Math.max(0, a.t0 - 0.05);
    const parar = () => { if (el.currentTime >= a.t1 + 0.05) { el.pause(); el.removeEventListener("timeupdate", parar); } };
    el.addEventListener("timeupdate", parar);
    el.play().catch(() => {});
  }
  return (
    <div className="ses-sonidos" aria-label="Sonidos de la palabra">
      {alineacion.map((a, i) => (
        <button key={i} className={`${a.objetivo ? "obj" : ""} ${elegido === a.f ? "sel" : ""} ${malos?.has(i) ? "err" : ""}`} style={{ left: `${(a.t0 / dur) * 100}%`, width: `${Math.max(3.2, ((a.t1 - a.t0) / dur) * 100)}%`, background: malos?.has(i) ? "#d6453f" : colorGop(a.gop) }}
          onClick={() => oir(a)} title={malos?.has(i) ? `/${a.f}/ · NO se oyó` : `/${a.f}/ · puntaje ${a.gop ?? "—"}`}>{malos?.has(i) ? `✗${a.f}` : a.f}</button>
      ))}
    </div>
  );
}

// Los 20 puntos de los labios (HRNet/FAN) dibujados sobre el video, cuadro a cuadro.
function VideoLabios({ url, puntos }) {
  const v = useRef(null), c = useRef(null);
  useEffect(() => {
    const video = v.current, cv = c.current;
    if (!video || !cv) return undefined;
    let raf;
    const dibujar = () => {
      const W = video.clientWidth, H = video.clientHeight;
      if (cv.width !== W) cv.width = W;
      if (cv.height !== H) cv.height = H;
      const g = cv.getContext("2d");
      g.clearRect(0, 0, W, H);
      if (puntos?.length && video.duration > 0 && video.videoWidth) {
        const n = puntos.length;
        let i = Math.min(n - 1, Math.max(0, Math.round((video.currentTime / video.duration) * (n - 1))));
        let p = puntos[i];
        for (let d = 1; !p && d < 6; d++) p = puntos[i - d] || puntos[i + d];
        if (p) {
          const sc = Math.max(W / video.videoWidth, H / video.videoHeight), ox = (W - video.videoWidth * sc) / 2, oy = (H - video.videoHeight * sc) / 2;
          const xy = (q) => [ox + q[0] * video.videoWidth * sc, oy + q[1] * video.videoHeight * sc];
          const lazo = (ini, fin) => { g.beginPath(); for (let k = ini; k < fin; k++) { const [x, y] = xy(p[k]); if (k === ini) g.moveTo(x, y); else g.lineTo(x, y); } g.closePath(); g.stroke(); };
          g.lineWidth = 1.6; g.strokeStyle = "rgba(80, 230, 200, .9)";
          lazo(0, 12); lazo(12, 20);
          g.fillStyle = "#ffd54f";
          for (const q of p) { const [x, y] = xy(q); g.beginPath(); g.arc(x, y, 2.4, 0, 6.3); g.fill(); }
        }
      }
      raf = requestAnimationFrame(dibujar);
    };
    raf = requestAnimationFrame(dibujar);
    return () => cancelAnimationFrame(raf);
  }, [puntos, url]);
  return (
    <div className="ses-videobox">
      <video ref={v} src={`${url}#t=0.4`} controls loop playsInline preload="auto" />
      <canvas ref={c} />
    </div>
  );
}

// Plantilla de los labios: promedio de las grabaciones CORRECTAS de esa palabra (los datos con los que se entrenó el TCN + Conformer). Se pide una vez por palabra.
const _plantillas = new Map();
function usePlantilla(palabra) {
  const [p, setP] = useState(undefined);
  useEffect(() => {
    let vivo = true;
    const k = norm(palabra);
    const ya = _plantillas.get(k);
    if (ya !== undefined) { setP(ya); return undefined; }
    fetch(`${getServerUrl().replace(/\/$/, "")}/plantilla_labios?palabra=${encodeURIComponent(k)}`).then((r) => r.json()).then((j) => {
      const v = j.existe ? j : null;
      _plantillas.set(k, v);
      if (vivo) setP(v);
    }).catch(() => { if (vivo) setP(null); });
    return () => { vivo = false; };
  }, [palabra]);
  return p;
}

// Dibuja una boca (20 puntos: 12 del labio exterior y 8 del interior) en un lienzo, con el mismo tamaño para todas (así se pueden comparar).
const MEDIO_Y = 0.9;      // altura típica de la boca respecto de los ojos (en distancias entre ojos): se resta para centrarla

// Curva suave cerrada que pasa cerca de los puntos (se ve como un labio, no como una poligonal).
function trazoSuave(g, P) {
  const n = P.length, mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const m0 = mid(P[n - 1], P[0]);
  g.moveTo(m0[0], m0[1]);
  for (let i = 0; i < n; i++) { const m = mid(P[i], P[(i + 1) % n]); g.quadraticCurveTo(P[i][0], P[i][1], m[0], m[1]); }
  g.closePath();
}

// Dibuja una boca con los 20 puntos (12 del labio exterior, 8 del interior): labios rellenos, interior oscuro y dientes. `solo` = solo el contorno (para encimar dos bocas).
function dibujarBoca(g, W, H, pts, color, solo = false, grosor = 3) {
  if (!pts) return;
  const esc = W * 1.15;       // los valores van normalizados por la distancia entre los ojos; la boca mide ~0.5
  const P = pts.map((q) => [W / 2 + q[0] * esc, H / 2 + (q[1] - MEDIO_Y) * esc]);
  const ext = P.slice(0, 12), int_ = P.slice(12, 20);
  if (!solo) {
    g.beginPath(); trazoSuave(g, ext);
    const gr = g.createLinearGradient(0, H * 0.3, 0, H * 0.75);
    gr.addColorStop(0, "#e98b94"); gr.addColorStop(1, "#c9556a");
    g.fillStyle = gr; g.fill();
    g.save();
    g.beginPath(); trazoSuave(g, int_); g.clip();
    const ys = int_.map((p) => p[1]), y0 = Math.min(...ys), y1 = Math.max(...ys);
    g.fillStyle = "#3a1118"; g.fillRect(0, y0 - 2, W, y1 - y0 + 4);
    g.fillStyle = "#f7f3ec"; g.fillRect(0, y0 - 2, W, (y1 - y0) * 0.38 + 2);     // dientes de arriba
    g.restore();
  }
  g.lineJoin = "round"; g.lineWidth = grosor; g.strokeStyle = color;
  g.beginPath(); trazoSuave(g, ext); g.stroke();
  g.lineWidth = Math.max(1.5, grosor - 1);
  g.beginPath(); trazoSuave(g, int_); g.stroke();
  if (solo) { g.fillStyle = color; for (const q of P) { g.beginPath(); g.arc(q[0], q[1], 2.6, 0, 6.3); g.fill(); } }
}

function LienzoBoca({ titulo, color, cuadro, otro, etiqueta }) {
  const c = useRef(null);
  useEffect(() => {
    const cv = c.current;
    if (!cv) return;
    const g = cv.getContext("2d");
    const fondo = g.createLinearGradient(0, 0, 0, cv.height);
    fondo.addColorStop(0, "#17405c"); fondo.addColorStop(1, "#0b1f31");
    g.fillStyle = fondo; g.fillRect(0, 0, cv.width, cv.height);
    if (otro) {
      dibujarBoca(g, cv.width, cv.height, otro, "#5ae696", true, 3);
      dibujarBoca(g, cv.width, cv.height, cuadro, color, true, 3);
    } else {
      dibujarBoca(g, cv.width, cv.height, cuadro, color, false, 3);
    }
  }, [cuadro, color, otro]);
  return (
    <figure className="ses-boca">
      <span className="ses-boca-et" style={{ background: color }}>{etiqueta}</span>
      <canvas ref={c} width="360" height="240" />
      <figcaption>{titulo}</figcaption>
    </figure>
  );
}

// «Cómo debió ser»: la boca promedio de las grabaciones correctas de la palabra, al lado de la boca de quien habló y las dos encimadas, moviéndose juntas.
function ComoDebioSer({ palabra, plantilla, forma }) {
  const [t, setT] = useState(0);
  const [mueve, setMueve] = useState(true);
  useEffect(() => {
    if (!mueve) return undefined;
    let raf, ini;
    const paso = (ts) => { ini = ini ?? ts; setT(Math.floor(((ts - ini) / 60) % 40)); raf = requestAnimationFrame(paso); };
    raf = requestAnimationFrame(paso);
    return () => cancelAnimationFrame(raf);
  }, [mueve]);
  const mod = plantilla?.cuadros?.[t];
  const tuyo = forma?.[t];
  return (
    <div className="ses-debio">
      <div className="ses-debio-cab">
        <h4>Cómo debió moverse la boca al decir «{palabra}»</h4>
        <div className="ses-debio-botones">
          <button onClick={() => setMueve((m) => !m)}>{mueve ? "⏸ Pausa" : "▶ Mover"}</button>
          <button onClick={() => { callar(); hablar(palabra, { forzar: true }); }}>🔊 Escuchar «{palabra}» como debía sonar</button>
        </div>
      </div>
      {plantilla ? (
        <div className="ses-debio-cuerpo">
          <LienzoBoca etiqueta="Cómo debió ser" titulo={`Promedio de ${plantilla.n} grabaciones correctas`} color="#2fbf71" cuadro={mod} />
          {forma ? <LienzoBoca etiqueta="Cómo lo dijo" titulo="La boca del niño en esta grabación" color="#f2b01e" cuadro={tuyo} /> : <figure className="ses-sinforma">No se pudo medir la boca de esta grabación.</figure>}
          {forma && <LienzoBoca etiqueta="Las dos juntas" titulo="Verde: cómo debió ser · amarillo: cómo lo dijo" color="#f2b01e" cuadro={tuyo} otro={mod} />}
        </div>
      ) : <p className="ses-sinforma">Todavía no hay plantilla de «{palabra}»: solo se tienen las de las 23 palabras con las que se entrenó el modelo de la boca.</p>}
      <small>La plantilla es el promedio de los labios de tus grabaciones correctas (puntos de la cara con HRNet/FAN), llevado al mismo tiempo. Es una guía visual de apoyo, no un diagnóstico.</small>
    </div>
  );
}

// Referencia real: una grabación tuya bien dicha de esa palabra (si no hay, la voz de Foni). Se baja una vez por palabra.
const _refs = new Map();
function useReferencia(palabra) {
  const [ref, setRef] = useState(undefined);
  useEffect(() => {
    let vivo = true;
    const k = norm(palabra);
    const ya = _refs.get(k);
    if (ya !== undefined) { setRef(ya); return undefined; }
    const base = getServerUrl().replace(/\/$/, "");
    (async () => {
      let r = null;
      try {
        let res = await fetch(`${base}/referencia_voz?palabra=${encodeURIComponent(k)}`);
        let fuente = "tus grabaciones bien dichas";
        if (!res.ok) { res = await fetch(`${base}/voz?texto=${encodeURIComponent(palabra)}`); fuente = "la voz de Foni"; }
        if (res.ok) r = { blob: await res.blob(), fuente };
      } catch { /* sin referencia */ }
      _refs.set(k, r);
      if (vivo) setRef(r);
    })();
    return () => { vivo = false; };
  }, [palabra]);
  return ref;
}

// Tramo con voz: de la primera a la última columna con fuerza alta (para comparar sin los silencios).
function tramoVoz(d) {
  let a = 0, b = d.COLS - 1;
  while (a < b && d.inten[a] < -30) a++;
  while (b > a && d.inten[b] < -30) b--;
  return [a, Math.max(a + 1, b)];
}

// Curvas de altura de voz (Hz) y de fuerza (dB) del niño y de la referencia, llevadas al mismo largo para compararlas.
function Curvas({ nino, ref0 }) {
  const c = useRef(null);
  useEffect(() => {
    const cv = c.current;
    if (!cv || !nino || !ref0) return;
    const g = cv.getContext("2d"), W = cv.width, H = cv.height, mitad = H / 2;
    g.fillStyle = "#0e2438"; g.fillRect(0, 0, W, H);
    const panel = (y0, h, titulo, clave, lo, hi, fmt) => {
      g.strokeStyle = "rgba(255,255,255,.12)"; g.lineWidth = 1;
      g.beginPath(); g.moveTo(40, y0 + h - 4); g.lineTo(W - 6, y0 + h - 4); g.stroke();
      g.fillStyle = "#9db3c4"; g.font = "11px sans-serif"; g.fillText(titulo, 44, y0 + 12);
      g.fillText(fmt(hi), 4, y0 + 14); g.fillText(fmt(lo), 4, y0 + h - 6);
      [[ref0, "#5ae696"], [nino, "#ffd54f"]].forEach(([d, col]) => {
        const [a, b] = tramoVoz(d);
        g.strokeStyle = col; g.lineWidth = 2.4; g.beginPath();
        let abierto = false;
        for (let i = a; i <= b; i++) {
          const v = d[clave][i];
          if (clave === "f0" && !v) { abierto = false; continue; }
          const x = 40 + ((i - a) / (b - a)) * (W - 50), y = y0 + h - 6 - Math.max(0, Math.min(1, (v - lo) / (hi - lo))) * (h - 22);
          if (!abierto) { g.moveTo(x, y); abierto = true; } else g.lineTo(x, y);
        }
        g.stroke();
      });
    };
    const f0s = [nino, ref0].flatMap((d) => Array.from(d.f0).filter((v) => v > 0));
    const lo = f0s.length ? Math.max(60, Math.floor(Math.min(...f0s) / 20) * 20 - 20) : 80, hi = f0s.length ? Math.ceil(Math.max(...f0s) / 20) * 20 + 20 : 400;
    panel(0, mitad, "Altura de la voz (Hz)", "f0", lo, hi, (v) => `${Math.round(v)}`);
    panel(mitad, mitad, "Fuerza (dB)", "inten", -45, 0, (v) => `${Math.round(v)}`);
  }, [nino, ref0]);
  return <canvas ref={c} width="760" height="250" className="ses-curvas" />;
}

const mediana = (arr) => { const v = arr.filter((x) => x > 0).sort((a, b) => a - b); return v.length ? v[Math.floor(v.length / 2)] : 0; };

// Comparación de la voz (como en Praat): arriba lo que dijo el niño, abajo cómo debía sonar (de tus grabaciones bien dichas), y debajo la entonación y la fuerza encimadas.
function ComparacionVoz({ palabra, datosNino, urlNino, alineacion, malos }) {
  const ref = useReferencia(palabra);
  const datosRef = useAudio(ref?.blob);
  const [u, setU] = useState(null);
  useEffect(() => {
    if (!ref?.blob) return undefined;
    const x = URL.createObjectURL(ref.blob);
    setU(x);
    return () => URL.revokeObjectURL(x);
  }, [ref]);
  const tocar = (src) => { callar(); const a = new Audio(src); a.play().catch(() => {}); };
  const listo = datosNino?.f0 && datosRef?.f0;
  const notas = [];
  if (listo) {
    const [a1, b1] = tramoVoz(datosNino), [a2, b2] = tramoVoz(datosRef);
    const dn = ((b1 - a1) / datosNino.COLS) * datosNino.dur, dr = ((b2 - a2) / datosRef.COLS) * datosRef.dur;
    if (dr > 0.1) notas.push(dn > dr * 1.35 ? `Lo dijo más lento (${dn.toFixed(2)} s frente a ${dr.toFixed(2)} s).` : dn < dr * 0.7 ? `Lo dijo más rápido (${dn.toFixed(2)} s frente a ${dr.toFixed(2)} s).` : `La duración es parecida (${dn.toFixed(2)} s frente a ${dr.toFixed(2)} s).`);
    const fn = mediana(Array.from(datosNino.f0)), fr = mediana(Array.from(datosRef.f0));
    if (fn && fr) notas.push(`Altura de la voz: ${Math.round(fn)} Hz; la referencia, ${Math.round(fr)} Hz. Un niño habla más agudo que un adulto: sirve para ver la forma de la curva, no como error.`);
    notas.push("Mira la forma de la fuerza: cada sonido debe notarse; si una parte se apaga, ahí se pudo perder un sonido.");
  }
  return (
    <div className="ses-comp">
      <div className="ses-comp-cab">
        <h4>Comparación de la voz: lo que dijo contra cómo debía sonar «{palabra}»</h4>
        <div className="ses-debio-botones">
          {urlNino && <button onClick={() => tocar(urlNino)}>▶ Lo que dijo</button>}
          {u && <button onClick={() => tocar(u)}>🔊 Cómo debía sonar</button>}
        </div>
      </div>
      <div className="ses-comp-cuerpo">
        <figure>
          <figcaption><b style={{ color: "#b07d00" }}>● Lo que dijo</b> (sus sonidos; en rojo el que falló)</figcaption>
          <Onda datos={datosNino} />
          <div className="ses-fichas">{alineacion?.map((x, i) => <i key={i} className={malos?.has(i) ? "x" : ""}>{x.f}</i>)}</div>
        </figure>
        <figure>
          <figcaption><b style={{ color: "#1f9d5a" }}>● Cómo debía sonar</b> ({ref ? ref.fuente : "cargando…"})</figcaption>
          {datosRef ? <Onda datos={datosRef} /> : <div className="ses-sinvideo">{ref === null ? "No hay grabación de referencia" : "Cargando…"}</div>}
        </figure>
      </div>
      {listo && <Curvas nino={datosNino} ref0={datosRef} />}
      {listo && <div className="ses-leyenda"><span style={{ color: "#1f9d5a" }}>━ Referencia</span><span style={{ color: "#b07d00" }}>━ Lo que dijo</span></div>}
      {notas.length > 0 && <ul className="ses-comp-notas">{notas.map((t, i) => <li key={i}>{t}</li>)}</ul>}
      <small>La referencia es una de tus grabaciones de esa palabra marcadas «bien». Es una guía visual para el profesional, no un diagnóstico.</small>
    </div>
  );
}

const Sello = ({ tipo, children }) => <span className={`ses-sello ${tipo}`}>{children}</span>;

function Fila({ r, hallazgos }) {
  const datos = useAudio(r.audio);
  const audioRef = useRef(null);
  const [elegido, setElegido] = useState(null);
  const [verBoca, setVerBoca] = useState(false);
  const [verVoz, setVerVoz] = useState(false);
  const plantilla = usePlantilla(r.palabra);
  const { audio: urlAudio, video: urlVideo } = useUrls(r.audio, r.video);
  const hs = hallazgos.filter((h) => norm(h.objetivo || h.palabra) === norm(r.palabra));
  const eventos = armarEventos(hs);
  const h0 = hs[0];
  const labios = hs.map((h) => h.camara?.labios).find(Boolean);
  const camaraConPuntos = hs.map((h) => h.camara).find((c) => c?.labios?.puntos);
  const modelo = hs.map((h) => h.modelo_entrenado).find(Boolean);
  const sosp = hs.map((h) => h.sospecha).find(Boolean);
  const sinMedir = !hs.length || hs.every((h) => h.confiable === false);
  const camBoca = hs.map((h) => h.camara).find((c) => c && typeof c.prob_correcto === "number" && String(c.clase || "").startsWith(norm(r.palabra) + "_"));
  const relBoca = camBoca && camBoca.prob_correcto + camBoca.prob_incorrecto > 0 ? camBoca.prob_correcto / (camBoca.prob_correcto + camBoca.prob_incorrecto) : null;

  const alin = sosp?.alineacion;
  const mal = eventos.length > 0;
  const idxMal = new Set(eventos.map((e) => e.indice).filter((i) => i !== null && i !== undefined));
  const exactitud = alin?.length ? Math.round((100 * alin.filter((x, i) => !idxMal.has(i) && x.gop !== null && x.gop > -4.25).length) / alin.length) : null;
  const forma = hs.map((h) => h.camara?.labios?.forma_norm).find(Boolean);
  const abrirBoca = verBoca || (mal && !!urlVideo);
  const alerta = !mal && sosp && sosp.alerta;
  const estado = mal ? "mal" : alerta || sinMedir ? "dud" : "ok";
  // veredicto del AUDIO: errores medidos / clasificador entrenado / alerta por puntaje
  const audioMal = mal || (modelo && !modelo.es_correcto);
  const audioVeredicto = mal ? ["mal", "✗ Error en el audio"] : audioMal ? ["dud", "⚠ El clasificador dice incorrecta"] : alerta ? ["dud", "⚠ Poca claridad (revisar)"] : sinMedir ? ["dud", "? No se pudo medir"] : ["ok", "✔ Audio bien"];
  // veredicto del VIDEO: opinión del TCN + Conformer si reconoce la palabra; si no, solo las medidas
  const videoVeredicto = relBoca !== null ? (relBoca >= 0.5 ? ["ok", "✔ Boca como palabra bien dicha"] : ["mal", "✗ Boca como palabra mal dicha"]) : labios ? ["info", "ℹ Solo medidas de los labios"] : ["dud", "Sin cara completa para medir"];

  return (
    <div className={`ses-fila ${estado}`}>
      <div className="ses-col ses-res">
        <div className="ses-palabra"><span>{r.imagen}</span><b>{r.palabra}</b></div>
        {mal ? <p className="ses-estado mal">✗ Posible error</p> : alerta ? <p className="ses-estado dud">⚠ A revisar</p> : sinMedir ? <p className="ses-estado dud">? Sin medir</p> : <p className="ses-estado ok">✔ Bien dicha</p>}
        {mal && (
          <>
            <ul>{eventos.map((e, i) => <li key={i}><b>{TIPO[e.tipo] || e.tipo}</b>: {e.texto}</li>)}</ul>
            {h0 && <p className="ses-ipa">Debía <code>{h0.esperado_ipa}</code><br />Se oyó <code>{h0.producido_ipa || "—"}</code></p>}
          </>
        )}
        {alerta && <p className="ses-mini">El sonido {sosp.fonema ? `/${sosp.fonema}/` : "más débil"} salió con poca claridad (puntaje {sosp.gop_min}). No es un error confirmado.</p>}
        {exactitud !== null && <p className="ses-exa"><b>{exactitud} %</b> de los sonidos con buena claridad</p>}
        {modelo && <p className="ses-mini">{modelo.generico ? "Opinión extra (niños de Mendeley, orienta)" : "Clasificador entrenado"}: <b>{modelo.es_correcto ? "correcta" : "incorrecta"}</b> ({Math.round(modelo.prob * 100)} %)</p>}
      </div>
      <div className="ses-col">
        <Sello tipo={audioVeredicto[0]}>{audioVeredicto[1]}</Sello>
        {mal && (
          <div className="ses-errorbox">
            <b>¿Qué falló en el audio?</b>
            {eventos.map((e, i) => <p key={i}><span className="tipo">{TIPO[e.tipo] || e.tipo}</span> {e.texto}</p>)}
            {h0 && (
              <div className="ses-cmp">
                <span>Debía sonar</span><span className="fichas">{Array.from(h0.esperado_ipa || "").filter((c) => c.trim()).map((c, i) => <i key={i} className={idxMal.has(i) ? "x" : ""}>{c}</i>)}</span>
                <span>Se oyó</span><span className="fichas">{Array.from(h0.producido_ipa || "").filter((c) => c.trim()).map((c, i) => <i key={i}>{c}</i>)}</span>
              </div>
            )}
          </div>
        )}
        <Onda datos={datos} />
        <Sonidos alineacion={alin} dur={datos?.dur} audioRef={audioRef} alElegir={(f) => { setElegido(f); setVerBoca(true); }} elegido={elegido} malos={idxMal} />
        <div className="ses-botones">
          {urlAudio && <button onClick={() => { callar(); const el = audioRef.current; if (el) { el.currentTime = 0; el.play().catch(() => {}); } }}>▶ Mi grabación</button>}
          <button onClick={() => { callar(); hablar(r.palabra, { forzar: true }); }}>🔊 Cómo debía sonar</button>
          <button onClick={() => setVerVoz((v) => !v)}>📈 {mal || verVoz ? "Ocultar" : "Comparar"} con cómo debía sonar</button>
        </div>
        {alin?.length > 0 && <small>Toca un sonido para escucharlo · verde bien, ámbar dudoso, rojo flojo</small>}
        {urlAudio ? <audio ref={audioRef} src={urlAudio} controls preload="auto" /> : <small>Sin audio</small>}
      </div>
      <div className="ses-col">
        <Sello tipo={videoVeredicto[0]}>{videoVeredicto[1]}</Sello>
        {urlVideo ? <VideoLabios url={urlVideo} puntos={camaraConPuntos?.labios?.puntos} /> : <div className="ses-sinvideo">Sin video (solo voz)</div>}
        {labios ? (
          <p className="ses-lab">Labios: apertura máxima <b>{labios.apertura_max.toFixed(2)}</b> ({descApertura(labios.apertura_max)}) · ancho {labios.ancho_medio.toFixed(2)}{typeof labios.variacion_ancho === "number" ? ` · varió ${Math.round(labios.variacion_ancho * 100)} %` : ""}</p>
        ) : urlVideo ? <p className="ses-lab">No se vio la cara completa para medir los labios.</p> : null}
        <button className="ses-btnboca" onClick={() => setVerBoca((v) => !v)}>👄 {abrirBoca ? "Ocultar" : "Ver"} cómo debió moverse la boca</button>
      </div>
      {(mal || verVoz) && <ComparacionVoz palabra={r.palabra} datosNino={datos} urlNino={urlAudio} alineacion={alin} malos={idxMal} />}
      {abrirBoca && plantilla !== undefined && <ComoDebioSer palabra={r.palabra} plantilla={plantilla} forma={forma} />}
    </div>
  );
}

export default function Sesion({ respuestas, hallazgos, nombre }) {
  if (!respuestas?.length) return null;
  const filas = respuestas.map((r) => {
    const hs = hallazgos.filter((h) => norm(h.objetivo || h.palabra) === norm(r.palabra));
    return { mal: armarEventos(hs).length > 0, alerta: hs.some((h) => h.sospecha?.alerta) };
  });
  const nMal = filas.filter((f) => f.mal).length;
  const nAlerta = filas.filter((f) => !f.mal && f.alerta).length;
  const nBien = filas.length - nMal - nAlerta;
  return (
    <section className="ses">
      <Resumen respuestas={respuestas} hallazgos={hallazgos} nombre={nombre} />
      <div className="ses-resumen">
        <h3>Resultado de la sesión</h3>
        <div className="ses-cuentas">
          <span className="mal"><b>{nMal}</b> con error</span>
          <span className="dud"><b>{nAlerta}</b> a revisar</span>
          <span className="ok"><b>{nBien}</b> bien</span>
          <span className="tot">de {filas.length} palabras</span>
        </div>
      </div>
      <div className="ses-cab"><span>Palabra y resultado</span><span>Audio</span><span>Video de la boca</span></div>
      {respuestas.map((r, i) => <Fila key={i} r={r} hallazgos={hallazgos} />)}
      <p className="ses-nota">Son posibles errores medidos por la herramienta, no un diagnóstico: un profesional debe confirmarlos. El video frontal muestra labios y mandíbula, no la lengua.</p>
    </section>
  );
}

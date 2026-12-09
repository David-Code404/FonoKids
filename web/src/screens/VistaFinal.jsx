import { useEffect, useMemo, useRef, useState } from "react";
import { agruparEventos, armarEventos, armarImportante, formatoTiempo, fraseConPalabra, sonidosMarcados, TIPO_CLINICO } from "../resultados.js";
import { capturarRostros } from "../rostros.js";
import Forma from "./Forma.jsx";
import Informe from "./Informe.jsx";
import Sesion from "./Sesion.jsx";
import Resumen from "./Resumen.jsx";

// Vista final resumida. A un lado el video (o audio) con una marca roja en cada error; al otro, una tarjeta por error con la CARA del niño en
// ese momento, la frase donde se equivocó (con la palabra resaltada) y en qué sonido falló. Al tocar una tarjeta, el video va ahí y se reproduce.
// Debajo: lo que más importa y cómo mejorar.
export default function VistaFinal({ hallazgos, archivo, archivos = [], duracion, respuestas = [], nombre = "", frases = [], onPracticar }) {
  const eventos = useMemo(() => armarEventos(hallazgos), [hallazgos]);
  const imp = useMemo(() => armarImportante(hallazgos, eventos), [hallazgos, eventos]);
  const grupos = useMemo(() => agruparEventos(eventos), [eventos]);
  // La dirección temporal del archivo se crea y se libera EN EL MISMO efecto (si se crea aparte, React la borra al montar y el video no carga).
  const [url, setUrl] = useState(null);
  const [falloVideo, setFalloVideo] = useState(false);
  useEffect(() => {
    if (!archivo) { setUrl(null); return undefined; }
    const u = URL.createObjectURL(archivo);
    setUrl(u);
    setFalloVideo(false);
    return () => URL.revokeObjectURL(u);
  }, [archivo]);
  const medio = useRef(null);
  const [dur, setDur] = useState(duracion || 0);
  const [activo, setActivo] = useState(null);
  const [caras, setCaras] = useState([]);
  const [listo, setListo] = useState(false);            // el video ya cargó (se pueden sacar las fotos)
  const [grande, setGrande] = useState(false);          // video a todo lo ancho, con las tarjetas debajo
  const [vel, setVel] = useState(1);
  const [marca, setMarca] = useState(null);            // palabra mal dicha que suena AHORA en el video: se muestra cómo debió ser
  const alAvanzar = (ev) => {
    const t = ev.currentTarget.currentTime;
    const m = eventos.find((e) => e.t !== null && t >= e.t - 0.1 && t <= (e.tFin ?? e.t) + 0.5) || null;
    setMarca((a) => (a === m || (a && m && a.t === m.t && a.palabra === m.palabra) ? a : m));
  };
  const esVideo = !!archivo && (archivo.type || "").startsWith("video");
  const conTiempos = grupos.some((e) => e.t !== null);

  // La cara del niño en el momento de cada error (solo con video). Se saca del MISMO video que se ve, cuando ya cargó.
  useEffect(() => {
    if (!listo || !esVideo || !grupos.length || !medio.current) return undefined;
    let cancelado = false;
    const tiempos = grupos.map((e) => (e.t === null ? null : e.t + Math.max(0, ((e.tFin ?? e.t) - e.t) / 2)));
    capturarRostros(medio.current, tiempos, (parcial) => { if (!cancelado) setCaras(parcial); }, () => cancelado)
      .catch(() => { if (!cancelado) setCaras(tiempos.map(() => "error")); });
    return () => { cancelado = true; };
  }, [listo, esVideo, grupos]);

  // Al tocar un error el video va a ese momento y se reproduce desde ahí. Se espera a que el salto termine para dar «play».
  function ir(e, i) {
    setActivo(i);
    const m = medio.current;
    if (!m || e.t === null) return;
    const t = Math.max(0, e.t - 0.5);
    const reproducir = () => { const r = m.play(); if (r && r.catch) r.catch(() => { m.muted = true; m.play().catch(() => {}); }); };
    m.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
    if (Math.abs(m.currentTime - t) < 0.08) { m.pause(); reproducir(); return; }
    const alSaltar = () => { m.removeEventListener("seeked", alSaltar); reproducir(); };
    m.addEventListener("seeked", alSaltar);
    m.currentTime = t;
    setTimeout(() => { m.removeEventListener("seeked", alSaltar); if (m.paused) reproducir(); }, 900);
  }

  function cambiarVel(x) { setVel(x); if (medio.current) medio.current.playbackRate = x; }
  const top = imp.problemas.slice(0, 3);
  const modoSesion = respuestas.length > 0;
  // Palabras del video: una fila por palabra distinta (en orden de aparición)
  const palabrasVideo = useMemo(() => {
    const vistas = new Map();
    for (const h of hallazgos) {
      const w = String(h.objetivo || h.palabra || "").toLowerCase();
      if (!w) continue;
      const t = typeof h.t_inicio === "number" ? h.t_inicio : 1e9;
      if (!vistas.has(w) || t < vistas.get(w)) vistas.set(w, t);
    }
    return [...vistas.entries()].sort((x, y) => x[1] - y[1]).map(([w]) => ({ palabra: w, imagen: "" }));
  }, [hallazgos]);
  const reproductor = url ? (
    <div className="db-media">
      <div className="db-video-caja">
        {esVideo
          ? <video ref={medio} src={url} controls playsInline preload="auto" onTimeUpdate={alAvanzar} onSeeked={alAvanzar} onError={() => setFalloVideo(true)} onLoadedMetadata={(ev) => setDur(ev.currentTarget.duration || duracion || 0)} onLoadedData={() => setListo(true)} />
          : <audio ref={medio} src={url} controls onTimeUpdate={alAvanzar} onSeeked={alAvanzar} onLoadedMetadata={(ev) => setDur(ev.currentTarget.duration || duracion || 0)} />}
        {marca && (
          <div className={`db-letrero ${esVideo ? "" : "est"}`}>
            <b>{marca.dicha ? <><s>{marca.dicha}</s> → debió ser <em>{marca.palabra}</em></> : <>«{marca.palabra}»: <em>{marca.texto}</em></>}</b>
            <small>{TIPO_CLINICO[marca.tipo] || "Falla"}{marca.dicha ? ` · ${marca.texto}` : ""}{marca.esperado_ipa ? ` · debía sonar /${marca.esperado_ipa.replace(/ /g, "")}/` : ""}</small>
          </div>
        )}
      </div>
      {falloVideo && <p className="db-vacio">Este navegador no puede mostrar el video; el análisis sí se hizo con su audio.</p>}
      <div className="vf-ctrl"><span>Velocidad</span>{[0.5, 0.75, 1].map((x) => <button key={x} className={vel === x ? "on" : ""} onClick={() => cambiarVel(x)}>{x === 1 ? "1×" : `${x}×`}</button>)}</div>
    </div>
  ) : <p className="db-vacio">Sin archivo para reproducir.</p>;
  return (
    <div className="vf">
      {modoSesion
        ? <Sesion respuestas={respuestas} hallazgos={hallazgos} nombre={nombre} onPracticar={onPracticar} />
        : <Resumen respuestas={palabrasVideo} hallazgos={hallazgos} nombre={nombre} palabras={reproductor} archivo={archivo} archivos={archivos} onIr={(t) => ir({ t }, 0)} onPracticar={onPracticar} frases={frases} />}
    </div>
  );
}

// Una tarjeta por palabra con error: cara del niño, frase con la palabra resaltada, cada error con su tipo y posición, y los sonidos marcados.
// Descripción de la apertura de los labios (relativa a la distancia entre los ojos; valores orientativos).
const descApertura = (a) => `${a.toFixed(2)} (${a < 0.08 ? "labios casi cerrados" : a < 0.22 ? "apertura media" : "boca muy abierta"})`;

function Tarjeta({ g, cara, activo, esVideo, alTocar }) {
  const f = fraseConPalabra(g.frase, g.palabra);
  const m = sonidosMarcados(g);
  return (
    <li className={`vf-card ${activo ? "on" : ""}`} onClick={alTocar}>
      <div className="vf-cara">
        {cara && cara !== "error" ? <img src={cara} alt={`Cara del niño al decir ${g.palabra}`} /> : <div className="vf-cara-vacia">{!esVideo ? "🎤" : cara === "error" ? "🎬" : "…"}</div>}
        {g.t !== null && <span className="vf-chip">{formatoTiempo(g.t)}</span>}
      </div>
      <div className="vf-info">
        <div className="vf-cab"><b>«{g.palabra}»</b>{g.errores.map((e, i) => <span key={i} className="vf-son">{e.nombre}</span>)}</div>
        {g.frase && (
          <p className="vf-frase">
            {f.cortaAntes && "… "}{f.antes} <mark>{f.palabra}</mark> {f.despues}{f.cortaDespues && " …"}
          </p>
        )}
        <ul className="vf-lista-err">
          {g.errores.map((e, i) => (
            <li key={i}><b>{e.tipoES}</b>{e.posicionES ? ` · ${e.posicionES}` : ""}: {e.texto}</li>
          ))}
        </ul>
        <div className="vf-ipa"><span>Debía sonar</span><code>{m.debia.map((x, i) => <i key={i} className={x.mal ? "mal" : ""}>{x.s}</i>)}</code></div>
        <div className="vf-ipa"><span>Se oyó</span><code>{m.oyo.length ? m.oyo.map((x, i) => <i key={i} className={x.mal ? "mal" : ""}>{x.s}</i>) : <i>—</i>}</code></div>
        {g.camara && g.camara.concluyente && typeof g.camara.rel_correcto === "number" && (
          <p className={`vf-ent ${g.camara.rel_correcto >= 0.5 ? "ok" : "mal"}`}>
            La boca (TCN + Conformer) se parece a la de la palabra <b>{g.camara.rel_correcto >= 0.5 ? "bien dicha" : "mal dicha"}</b> ({Math.round((g.camara.rel_correcto >= 0.5 ? g.camara.rel_correcto : 1 - g.camara.rel_correcto) * 100)} %). Es una segunda opinión, no decide.
          </p>
        )}
        {g.modelo_entrenado && (
          <p className={`vf-ent ${g.modelo_entrenado.es_correcto ? "ok" : "mal"}`}>
            Modelo entrenado con sus audios: dice <b>{g.modelo_entrenado.es_correcto ? "correcta" : "incorrecta"}</b> ({Math.round(g.modelo_entrenado.prob * 100)} %)
            {g.modelo_entrenado.es_correcto ? " — no coincide con la medición por sonidos; revisar." : " — coincide con la medición por sonidos."}
          </p>
        )}
        {g.camara?.labios && (
          <div className="vf-labios">
            <b>Labios en el video</b>
            <span>Apertura máxima: {descApertura(g.camara.labios.apertura_max)} · apertura media {g.camara.labios.apertura_media.toFixed(2)} · ancho de la boca {g.camara.labios.ancho_medio.toFixed(2)}{typeof g.camara.labios.variacion_ancho === "number" ? ` (varió ${Math.round(g.camara.labios.variacion_ancho * 100)} %)` : ""}</span>
          </div>
        )}
        {g.t !== null && <button className="vf-ver" onClick={(ev) => { ev.stopPropagation(); alTocar(); }}>▶ Ver en el video</button>}
      </div>
    </li>
  );
}

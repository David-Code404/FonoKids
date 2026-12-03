import { useEffect, useMemo, useRef, useState } from "react";
import { agruparEventos, armarEventos, armarImportante, formatoTiempo, fraseConPalabra, sonidosMarcados } from "../resultados.js";
import { capturarRostros } from "../rostros.js";
import Forma from "./Forma.jsx";
import Informe from "./Informe.jsx";
import Sesion from "./Sesion.jsx";

// Vista final resumida. A un lado el video (o audio) con una marca roja en cada error; al otro, una tarjeta por error con la CARA del niño en
// ese momento, la frase donde se equivocó (con la palabra resaltada) y en qué sonido falló. Al tocar una tarjeta, el video va ahí y se reproduce.
// Debajo: lo que más importa y cómo mejorar.
export default function VistaFinal({ hallazgos, archivo, duracion, respuestas = [], nombre = "" }) {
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
  return (
    <div className="vf">
      {modoSesion && <Sesion respuestas={respuestas} hallazgos={hallazgos} nombre={nombre} />}
      {!modoSesion && <div className={`vf-cuerpo ${url ? "con-medio" : ""} ${grande ? "grande" : ""}`}>
        {url && (
          <div className="vf-medio">
            {esVideo
              ? <video ref={medio} src={url} controls playsInline preload="auto" onError={() => setFalloVideo(true)} onLoadedMetadata={(ev) => setDur(ev.currentTarget.duration || duracion || 0)} onLoadedData={() => setListo(true)} />
              : <audio ref={medio} src={url} controls onLoadedMetadata={(ev) => setDur(ev.currentTarget.duration || duracion || 0)} />}
            {falloVideo && <p className="vf-aviso">Este navegador no puede mostrar el video (formato o códec no compatible). El análisis sí se hizo con su audio; para verlo, conviértelo a mp4 (H.264) o webm.</p>}
            <div className="vf-ctrl">
              <button onClick={() => setGrande((g) => !g)}>{grande ? "⤡ Video normal" : "⤢ Ver video grande"}</button>
              <span>Velocidad</span>
              {[0.5, 0.75, 1].map((x) => <button key={x} className={vel === x ? "on" : ""} onClick={() => cambiarVel(x)}>{x === 1 ? "1×" : `${x}×`}</button>)}
            </div>
            {dur > 0 && conTiempos && (
              <div className="vf-linea" title="Cada marca roja es un error">
                {grupos.filter((e) => e.t !== null).map((e, i) => (
                  <button key={i} className={activo === i ? "on" : ""} style={{ left: `${Math.min(99, (e.t / dur) * 100)}%` }} onClick={() => ir(e, i)} aria-label={`Error en ${formatoTiempo(e.t)}`} />
                ))}
              </div>
            )}
          </div>
        )}
        <div className="vf-errores">
          <h3>{grupos.length ? `Errores detectados (${grupos.length} ${grupos.length === 1 ? "palabra" : "palabras"})` : "Errores detectados"}</h3>
          {!grupos.length && <p className="vf-vacio">No se encontró ningún error medido con confianza en esta {archivo ? "grabación" : "conversación"}.</p>}
          <ul>
            {grupos.map((g, i) => <Tarjeta key={i} g={g} cara={caras[i]} activo={activo === i} esVideo={esVideo} alTocar={() => ir(g, i)} />)}
          </ul>
          {grupos.length > 0 && <p className="vf-leyenda">Los símbolos entre / / son sonidos (alfabeto fonético). <b className="vf-rojo">Rojo</b> = sonido con error. «Se oyó» es lo que el modelo reconoció en esa palabra.</p>}
        </div>
      </div>}

      {!modoSesion && <Informe hallazgos={hallazgos} resumido={false} />}
      {!modoSesion && <Forma hallazgos={hallazgos} archivo={archivo} medio={medio} alIr={ir} />}

      {!modoSesion && <section className="vf-importa">
        <h3>Sonidos más afectados</h3>
        {!top.length ? <p>Sin sonidos con problemas.</p> : (
          <div className="vf-tarjetas">
            {top.map((s, i) => (
              <div className="vf-tarjeta" key={s.fonema}>
                <span className="vf-num">{i + 1}</span>
                <b>{s.nombre}</b>
                <span>{s.errores} {s.errores === 1 ? "error" : "errores"} en {s.palabras} {s.palabras === 1 ? "palabra" : "palabras"} <b className="vf-pct">({s.porcentaje} %)</b></span>
                <small>{s.ejemplos.map((p) => `«${p}»`).join(" ")}</small>
              </div>
            ))}
          </div>
        )}
        {(imp.bien.length > 0 || imp.dudosas > 0) && (
          <p className="vf-resto">
            {imp.bien.length > 0 && <>Sin problema: <b>{imp.bien.join(", ")}</b>. </>}
            {imp.dudosas > 0 && <>No se pudieron medir bien {imp.dudosas} {imp.dudosas === 1 ? "palabra" : "palabras"} (el reconocedor no las entendió; no se cuentan como error).</>}
          </p>
        )}
      </section>}

      {!modoSesion && top.length > 0 && (
        <section className="vf-mejorar">
          <h3>Cómo trabajarlos</h3>
          {top.map((s) => (
            <div className="vf-mej" key={s.fonema}>
              <b>{s.nombre}</b>
              <span>{s.pista ? `${s.pista.parte} ${s.pista.texto}.` : ""} Decirlo solo, despacio y frente a un espejo; luego repetir: <i>{s.practicar.join(", ")}</i>.</span>
            </div>
          ))}
          <p className="vf-nota">Volver a evaluar en unos días para ver si cambió. Son posibles dificultades, no un diagnóstico: un profesional debe confirmarlas.</p>
        </section>
      )}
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

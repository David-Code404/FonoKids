import { useEffect, useMemo, useRef, useState } from "react";
import { getServerUrl } from "../api.js";
import { alinear, decodificarBytes, espectrograma, picos, tramo } from "../audioGrafica.js";

const W = 760;

// Dibuja onda + espectrograma de un tramo, con líneas rojas donde la IA (wav2vec 2.0) separó cada sonido y la letra de cada sonido encima.
function Pista({ onda, t0, t1, cortes = [], letras = [], altOnda = 100, altEsp = 160, color = "#38bdf8" }) {
  const a = useRef(null), b = useRef(null);
  useEffect(() => {
    if (!onda || !a.current || !b.current) return;
    const x = tramo(onda, t0, t1);
    const g1 = a.current.getContext("2d"); g1.clearRect(0, 0, W, altOnda);
    g1.fillStyle = color;
    picos(x, W).forEach(([mn, mx], i) => { const y0 = altOnda / 2 - mx * (altOnda / 2) * 0.95, y1 = altOnda / 2 - mn * (altOnda / 2) * 0.95; g1.fillRect(i, y0, 1, Math.max(1, y1 - y0)); });
    const g2 = b.current.getContext("2d"); g2.clearRect(0, 0, W, altEsp);
    const cw = 4, n = Math.floor(W / cw), m = espectrograma(x, onda.sr, n, 56), bh = altEsp / 56;
    m.forEach((col, i) => col.forEach((v, k) => { g2.fillStyle = `hsl(${240 - v * 200}, 90%, ${12 + v * 52}%)`; g2.fillRect(i * cw, altEsp - (k + 1) * bh, cw, Math.ceil(bh)); }));
  }, [onda, t0, t1, altOnda, altEsp, color]);
  const px = (t) => ((t - t0) / (t1 - t0)) * 100;
  const lineas = cortes.filter((t) => t >= t0 && t <= t1);
  return (
    <div className="gs-pista">
      <div className="gs-cv"><canvas ref={a} width={W} height={altOnda} />{lineas.map((t, i) => <u key={i} style={{ left: `${px(t)}%` }} />)}</div>
      <div className="gs-cv"><canvas ref={b} width={W} height={altEsp} />{lineas.map((t, i) => <u key={i} style={{ left: `${px(t)}%` }} />)}{letras.map((l, i) => <em key={i} className={l.c} style={{ left: `${px((l.t0 + l.t1) / 2)}%` }}>{l.s}</em>)}</div>
    </div>
  );
}

// Gráfica del sonido de UNA palabra, como en un programa de fonética: onda, espectrograma y filas (sonidos esperados, lo que oyó la IA, puntaje).
// La IA (wav2vec 2.0) alinea cada sonido con el audio y da un puntaje por sonido; en rojo, lo que falló. Abajo, la voz de referencia de Foni diciendo la palabra bien.
export default function GraficaSonido({ onda, h, palabra }) {
  const esperado = useMemo(() => (h.diag?.fonemas?.length ? h.diag.fonemas : String(h.esperado_ipa || "").split(" ").filter(Boolean)), [h]);
  const oido = useMemo(() => String(h.producido_ipa || "").split(" ").filter(Boolean), [h]);
  const cols = useMemo(() => alinear(esperado, oido), [esperado, oido]);
  const scores = h.diag?.scores || [];
  const tiempos = h.diag?.tiempos || [];
  const conTiempos = tiempos.length === esperado.length && tiempos.some(Boolean);
  const validos = tiempos.filter(Boolean);
  const ini = conTiempos ? Math.min(...validos.map((t) => t[0])) : (typeof (h.t_inicio ?? h._t0) === "number" ? (h.t_inicio ?? h._t0) : 0);
  const fin = conTiempos ? Math.max(...validos.map((t) => t[1])) : (typeof (h.t_fin ?? h._t1) === "number" ? (h.t_fin ?? h._t1) : ini + 1);
  const t0 = Math.max(0, ini - 0.1), t1 = fin + 0.1;
  // Si la IA no dio tiempos (palabra medida sola), los sonidos se reparten parejo en la palabra.
  const tt = useMemo(() => esperado.map((_, i) => (conTiempos && tiempos[i] ? tiempos[i] : [ini + ((fin - ini) * i) / esperado.length, ini + ((fin - ini) * (i + 1)) / esperado.length])), [esperado, conTiempos, tiempos, ini, fin]);
  const baja = (i) => typeof scores[i] === "number" && scores[i] < -4;
  const clase = (c) => (c.estado === "ok" ? (baja(c.ie) ? "flojo" : "ok") : "mal");
  const cortes = useMemo(() => [...new Set(tt.flatMap((t) => [t[0], t[1]]))], [tt]);
  const letras = cols.filter((c) => c.ie !== null).map((c) => ({ s: c.esp, c: clase(c), t0: tt[c.ie][0], t1: tt[c.ie][1] }));
  const px = (t) => ((t - t0) / (t1 - t0)) * 100;

  // Voz de referencia: Foni diciendo la palabra bien (es la forma de comparar cómo debió sonar).
  const [ref, setRef] = useState(null), [refFalla, setRefFalla] = useState(false);
  useEffect(() => {
    let vivo = true; setRef(null); setRefFalla(false);
    (async () => {
      try {
        const r = await fetch(`${getServerUrl().replace(/\/$/, "")}/voz?texto=${encodeURIComponent(palabra)}`);
        if (!r.ok) throw new Error("sin voz");
        const o = await decodificarBytes(await r.arrayBuffer());
        if (!o) throw new Error("sin audio");
        // recorta el silencio de los extremos
        const d = o.datos; let a = 0, b = d.length - 1; const u = 0.03 * Math.max(...d.map(Math.abs).slice(0, 200000));
        while (a < b && Math.abs(d[a]) < u) a++; while (b > a && Math.abs(d[b]) < u) b--;
        if (vivo) setRef({ onda: o, t0: Math.max(0, a / o.sr - 0.05), t1: Math.min(d.length / o.sr, b / o.sr + 0.05) });
      } catch { if (vivo) setRefFalla(true); }
    })();
    return () => { vivo = false; };
  }, [palabra]);

  if (!onda) return <p className="db-vacio">No se pudo leer el audio de este archivo para dibujarlo.</p>;
  return (
    <div className="gs">
      <div className="gs-cab"><b>Cómo sonó «{palabra}»</b><span className="gs-ia">🧠 IA: escucha el audio y mide qué tan claro salió cada sonido</span></div>
      <Pista onda={onda} t0={t0} t1={t1} cortes={cortes} letras={letras} />
      <div className="gs-filas">
        <div className="gs-f"><span>Sonidos esperados</span><div className="gs-tr">{cols.filter((c) => c.ie !== null).map((c, i) => <i key={i} className={clase(c)} style={{ left: `${px(tt[c.ie][0])}%`, width: `${px(tt[c.ie][1]) - px(tt[c.ie][0])}%` }}>{c.esp}</i>)}</div></div>
        <div className="gs-f"><span>Lo que oyó la IA</span><div className="gs-tr">{cols.map((c, i) => c.ie !== null
          ? <i key={i} className={c.estado === "ok" ? "ok" : c.estado === "falta" ? "vacio mal" : "mal"} style={{ left: `${px(tt[c.ie][0])}%`, width: `${px(tt[c.ie][1]) - px(tt[c.ie][0])}%` }}>{c.oyo ?? "—"}</i>
          : null)}</div></div>
        <div className="gs-f"><span>Puntaje del sonido</span><div className="gs-tr">{cols.filter((c) => c.ie !== null).map((c, i) => <i key={i} className={`num ${clase(c)}`} style={{ left: `${px(tt[c.ie][0])}%`, width: `${px(tt[c.ie][1]) - px(tt[c.ie][0])}%` }}>{typeof scores[c.ie] === "number" ? Math.round(scores[c.ie]) : "—"}</i>)}</div></div>
        <div className="gs-f"><span>Palabra</span><div className="gs-tr"><i className="pal" style={{ left: `${px(ini)}%`, width: `${px(fin) - px(ini)}%` }}>{palabra}</i></div></div>
      </div>
      {cols.some((c) => c.estado === "sobra") && <p className="gs-nota">Sonido de más que oyó la IA: {cols.filter((c) => c.estado === "sobra").map((c) => c.oyo).join(" ")}</p>}
      <div className="gs-ref">
        <div className="gs-cab"><b>Cómo debía sonar</b><span className="gs-ia">voz de referencia de Foni diciendo «{palabra}» bien</span></div>
        {ref ? <Pista onda={ref.onda} t0={ref.t0} t1={ref.t1} altOnda={80} altEsp={130} color="#4ade80" /> : <p className="db-vacio">{refFalla ? "No se pudo cargar la voz de referencia (¿el servidor tiene voz?)." : "Cargando la voz de referencia…"}</p>}
      </div>
      <p className="gs-leyenda"><b className="ok">verde</b> bien · <b className="flojo">naranja</b> dicho con poca claridad · <b className="mal">rojo</b> cambió o faltó. Las líneas rojas verticales marcan dónde empieza y termina cada sonido según la IA. Espectrograma: más claro = más fuerte.</p>
    </div>
  );
}

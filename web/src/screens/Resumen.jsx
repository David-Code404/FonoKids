import { useEffect, useMemo, useState } from "react";
import { pistaCara } from "../fonemas.js";
import { armarEventos, armarImportante, SONIDOS, TIPO_CLINICO } from "../resultados.js";

// Resumen del informe: datos de la evaluación, cuántas palabras salieron bien o con posible dificultad, qué sonidos se evaluaron (con gráfico), el
// resultado palabra por palabra (sonido evaluado, tipo de error, ubicación y confianza), el análisis de AUDIO y de VIDEO por separado,
// observaciones y recomendaciones, y la comparación con evaluaciones anteriores (se guardan en este navegador, por niño).
const norm = (t) => String(t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const aClave = (f) => (f === "ɡ" ? "g" : f);
const nombreSonido = (f) => (SONIDOS[aClave(f)] || {}).nombre || (f ? `/${f}/` : "—");
const ubicacion = (ev, ipa) => {
  if (!ev || ev.indice === null || ev.indice === undefined) return "—";
  const n = Array.from(ipa || "").filter((c) => c.trim()).length || 1;
  return ev.indice === 0 ? "inicio de la palabra" : ev.indice >= n - 1 ? "final de la palabra" : "medio de la palabra";
};
const prom = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);

// Una palabra: todo lo que se midió, resumido.
function analizarPalabra(r, hallazgos) {
  const hs = hallazgos.filter((h) => norm(h.objetivo || h.palabra) === norm(r.palabra));
  const eventos = armarEventos(hs);
  const ev = eventos[0];
  const h0 = hs[0];
  const sosp = hs.map((h) => h.sospecha).find(Boolean);
  const modelo = hs.map((h) => h.modelo_entrenado).find(Boolean);
  const labios = hs.map((h) => h.camara?.labios).find(Boolean);
  const camBoca = hs.map((h) => h.camara).find((c) => c && typeof c.prob_correcto === "number" && String(c.clase || "").startsWith(norm(r.palabra) + "_"));
  const boca = camBoca && camBoca.prob_correcto + camBoca.prob_incorrecto > 0 ? camBoca.prob_correcto / (camBoca.prob_correcto + camBoca.prob_incorrecto) : null;
  const sinMedir = !hs.length || hs.every((h) => h.confiable === false);
  const mal = eventos.length > 0;
  const alerta = !mal && !!(sosp && sosp.alerta);
  const fonema = aClave((h0 && h0.fonema) || (ev && ev.fonema) || "");
  const sonido = nombreSonido(fonema);
  let resultado, clase;
  if (sinMedir) { resultado = "No se pudo medir"; clase = "dud"; }
  else if (mal) { resultado = `Posible ${(TIPO_CLINICO[ev.tipo] || "dificultad").toLowerCase()} de ${sonido}`; clase = "mal"; }
  else if (alerta) { resultado = `Posible dificultad en ${sonido} (a revisar)`; clase = "dud"; }
  else { resultado = "Pronunciación correcta"; clase = "ok"; }
  // confianza: cuántas fuentes opinan y cuántas coinciden (puntajes por sonido, clasificador entrenado, boca)
  const votos = [];
  if (!sinMedir) votos.push(mal || alerta ? 0 : 1);
  if (modelo && !modelo.generico) votos.push(modelo.es_correcto ? 1 : 0);      // la opinión genérica (niños de Mendeley) solo orienta: no vota
  if (boca !== null) votos.push(boca >= 0.5 ? 1 : 0);
  const aFavor = votos.filter((v) => v === votos[0]).length;
  const confianza = sinMedir ? "Baja" : votos.length >= 2 && aFavor === votos.length ? "Alta" : votos.length >= 2 && aFavor > votos.length / 2 ? "Media" : votos.length === 1 ? "Media" : "Baja";
  const claridad = sosp?.alineacion?.length ? sosp.alineacion.filter((x) => x.gop !== null && x.gop > -4.25).length / sosp.alineacion.length : null;
  return { palabra: r.palabra, imagen: r.imagen, fonema, sonido, resultado, clase, mal, alerta, sinMedir, tipo: ev ? TIPO_CLINICO[ev.tipo] : null,
    donde: ev ? ubicacion(ev, h0?.esperado_ipa) : "—", detalle: ev ? ev.texto : null, confianza, modelo, labios, boca, claridad, hs };
}


export default function Resumen({ respuestas, hallazgos, nombre, palabras }) {
  const filas = useMemo(() => respuestas.map((r) => analizarPalabra(r, hallazgos)), [respuestas, hallazgos]);
  const eventos = useMemo(() => armarEventos(hallazgos), [hallazgos]);
  const imp = useMemo(() => armarImportante(hallazgos, eventos), [hallazgos, eventos]);
  const ahora = useMemo(() => new Date(), []);
  const fecha = ahora.toLocaleDateString("es-PE", { day: "2-digit", month: "long", year: "numeric" }) + " · " + ahora.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
  const nMal = filas.filter((f) => f.clase === "mal").length;
  const nDud = filas.filter((f) => f.clase === "dud").length;
  const nOk = filas.filter((f) => f.clase === "ok").length;

  // resultados por sonido evaluado
  const porSonido = useMemo(() => {
    const m = new Map();
    for (const f of filas) {
      if (!f.fonema) continue;
      const x = m.get(f.fonema) || { fonema: f.fonema, nombre: f.sonido, ok: 0, dud: 0, mal: 0, palabras: [] };
      x[f.clase] += 1; x.palabras.push(f.palabra);
      m.set(f.fonema, x);
    }
    return [...m.values()].sort((a, b) => b.mal + b.dud - (a.mal + a.dud));
  }, [filas]);
  const tipos = ["sustitucion", "omision", "distorsion", "adicion"].map((t) => ({ t, n: eventos.filter((e) => e.tipo === t).length }));

  // audio
  const claridades = filas.map((f) => f.claridad).filter((x) => x !== null);
  const conModelo = filas.filter((f) => f.modelo && !f.modelo.generico);
  const conGenerico = filas.filter((f) => f.modelo && f.modelo.generico);
  const audio = { generN: conGenerico.length, generOk: conGenerico.filter((f) => f.modelo.es_correcto).length, analizadas: filas.filter((f) => !f.sinMedir).length, claridad: prom(claridades), clasifOk: conModelo.filter((f) => f.modelo.es_correcto).length, clasifN: conModelo.length };
  // video
  const conLabios = filas.filter((f) => f.labios);
  const conBoca = filas.filter((f) => f.boca !== null);
  const video = { conCara: conLabios.length, apertura: prom(conLabios.map((f) => f.labios.apertura_media ?? f.labios.apertura_max)), ancho: prom(conLabios.map((f) => f.labios.ancho_medio)),
    bocaOk: conBoca.filter((f) => f.boca >= 0.5).length, bocaN: conBoca.length };

  const pct = (ok, n) => (n ? Math.round((100 * ok) / n) : 0);

  const QUE = { Sustitución: "se cambió por otro sonido", Omisión: "no se dijo el sonido", Distorsión: "el sonido salió deformado", Adición: "se agregó un sonido de más" };
  const total = filas.length;
  const frases = {
    resumen: nOk === total ? `De ${total} palabras, las ${total} se dijeron bien.` : `De ${total} palabras, ${nOk} se dijeron bien${nMal ? `, ${nMal} tuvieron una posible dificultad` : ""}${nDud ? ` y ${nDud} conviene revisarlas` : ""}.`,
    atencion: filas.filter((f) => f.clase === "mal" || (f.clase === "dud" && !f.sinMedir)).map((f) => (f.clase === "mal"
      ? `«${f.palabra}»: ${QUE[f.tipo] || "sonó distinto"} (${f.sonido}${f.donde && f.donde !== "—" ? `, ${f.donde}` : ""})`
      : `«${f.palabra}»: el sonido ${f.sonido} salió algo flojo (revisar la grabación)`)),
    bien: filas.filter((f) => f.clase === "ok").map((f) => f.palabra),
  };
  const [tab, setTab] = useState("resumen");
  const nSon = porSonido.reduce((a, x) => a + x.ok + x.dud + x.mal, 0);
  const kPal = pct(nOk, filas.length);
  const kFon = audio.claridad !== null ? Math.round(audio.claridad * 100) : pct(porSonido.reduce((a, x) => a + x.ok, 0), nSon);
  const kErr = pct(nMal, filas.length);
  const tabs = [["resumen", "📊", "Resumen"], ["palabras", "🗣️", "Palabras"], ["fonemas", "🔤", "Fonemas"], ["errores", "⚠️", "Errores"], ["reco", "💡", "Recomendaciones"]];
  const tono = (v, alto = true) => (alto ? (v >= 80 ? "ok" : v >= 50 ? "dud" : "mal") : (v <= 10 ? "ok" : v <= 30 ? "dud" : "mal"));
  const Kpi = ({ t, v, sub, c }) => (
    <div className={`db-kpi ${c}`}><span>{t}</span><b>{v}<small>%</small></b><i><u style={{ width: `${Math.min(100, v)}%` }} /></i><em>{sub}</em></div>
  );
  const Barra = ({ nombre: n, v, extra, c }) => (
    <div className="db-fila"><span className="db-n">{n}</span><i className="db-b"><u className={c} style={{ width: `${Math.max(2, Math.min(100, v))}%` }} /></i><b className="db-v">{extra ?? `${v}%`}</b></div>
  );
  const mejorar = filas.filter((f) => (f.clase === "mal" || f.clase === "dud") && !f.sinMedir).map((f) => {
    const info = SONIDOS[aClave(f.fonema)];
    const pista = info ? pistaCara(info.clave) : null;
    return { ...f, pista, practicar: (info?.palabras || []).filter((w) => norm(w) !== norm(f.palabra)) };
  });
  const errores = filas.filter((f) => f.clase !== "ok" && !f.sinMedir);

  return (
    <div className="db">
      <div className="db-cab">
        <div><h2>Informe de evaluación</h2><p>{nombre ? <>{nombre} · </> : null}{fecha}</p></div>
        <p className="db-guia">ℹ Es una guía, no un diagnóstico</p>
      </div>
      <div className="db-cuerpo">
        <nav className="db-nav">
          {tabs.map(([id, ico, t]) => <button key={id} className={tab === id ? "on" : ""} onClick={() => setTab(id)}><span>{ico}</span>{t}</button>)}
        </nav>
        <div className="db-panel">
          {tab === "resumen" && (
            <>
              <div className="db-kpis">
                <Kpi t="PALABRAS" v={kPal} sub={`${nOk} de ${filas.length} bien`} c={tono(kPal)} />
                <Kpi t="FONEMAS" v={kFon} sub="sonidos con buena claridad" c={tono(kFon)} />
                <Kpi t="ERRORES" v={kErr} sub={`${nMal} con error${nDud ? ` · ${nDud} a revisar` : ""}`} c={tono(kErr, false)} />
              </div>
              <div className="db-dos">
                <div className="db-caja">
                  <h4>Desempeño por fonema</h4>
                  {porSonido.map((x) => { const n = x.ok + x.dud + x.mal, v = pct(x.ok, n); return <Barra key={x.fonema} nombre={x.nombre} v={v} c={tono(v)} />; })}
                </div>
                <div className="db-caja">
                  <h4>Tipos de error</h4>
                  {tipos.every((x) => !x.n) ? <p className="db-vacio">Sin errores medidos ✔</p> : tipos.map((x) => <Barra key={x.t} nombre={TIPO_CLINICO[x.t]} v={pct(x.n, Math.max(1, nMal + nDud))} extra={String(x.n)} c="mal" />)}
                </div>
              </div>
            </>
          )}
          {tab === "palabras" && (
            <>
              <div className="db-tabla">
                {filas.map((f, i) => (
                  <div key={i} className={`db-pal ${f.clase}`}>
                    <b>{f.imagen} {f.palabra}</b>
                    <span>{f.clase === "ok" ? "Bien dicha" : f.resultado}{f.donde && f.donde !== "—" ? ` · ${f.donde}` : ""}</span>
                    <em className={`rs-conf ${f.confianza}`}>{f.confianza}</em>
                  </div>
                ))}
              </div>
              <div className="db-filas">{palabras}</div>
            </>
          )}
          {tab === "fonemas" && (
            <div className="db-caja">
              <h4>Desempeño por fonema</h4>
              {porSonido.map((x) => {
                const n = x.ok + x.dud + x.mal, v = pct(x.ok, n);
                const lista = filas.filter((f) => f.fonema === x.fonema);
                return (
                  <div key={x.fonema} className="db-fon">
                    <Barra nombre={x.nombre} v={v} c={tono(v)} />
                    <div className="db-chips">{lista.map((f, i) => <span key={i} className={f.clase}>{f.palabra}</span>)}</div>
                  </div>
                );
              })}
            </div>
          )}
          {tab === "errores" && (
            <div className="db-errs">
              {errores.length === 0 ? <div className="db-caja"><p className="db-vacio">Sin errores medidos ✔</p></div> : errores.map((f, i) => (
                <div key={i} className={`db-err ${f.clase}`}>
                  <b>{f.imagen} {f.palabra}</b>
                  <span className="db-tipo">{f.tipo || "A revisar"}</span>
                  <p>{f.detalle || `El sonido ${f.sonido} salió flojo`}{f.donde && f.donde !== "—" ? ` · ${f.donde}` : ""}</p>
                </div>
              ))}
            </div>
          )}
          {tab === "reco" && (
            <div className="db-caja">
              <h4>Cómo mejorar</h4>
              {mejorar.length === 0 ? <p className="db-vacio">Todo salió bien ✔ Sin palabras para mejorar.</p> : (
                <div className="db-mej">
                  {mejorar.map((f, i) => (
                    <div key={i} className={`db-mej-c ${f.clase}`}>
                      <div className="db-mej-t"><b>{f.imagen} {f.palabra}</b><span className="db-tipo">{f.sonido}</span></div>
                      {f.pista && <p>{f.pista.parte} {f.pista.texto}</p>}
                      <small>Repítela despacio{f.practicar.length ? ` · prueba también: ${f.practicar.slice(0, 3).join(", ")}` : ""}</small>
                    </div>
                  ))}
                </div>
              )}
              <p className="db-nota">Vuelve a evaluar en unos días.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

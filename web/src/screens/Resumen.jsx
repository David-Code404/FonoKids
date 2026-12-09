import { useEffect, useMemo, useState } from "react";
import { pistaCara } from "../fonemas.js";
import { armarEventos, armarFrasesArchivo, armarImportante, formatoTiempo, SONIDOS, TIPO_CLINICO } from "../resultados.js";
import { callar, hablar } from "../voz.js";
import { decodificar } from "../audioGrafica.js";
import GraficaSonido from "./GraficaSonido.jsx";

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
  // Dijo la palabra (el audio la oyó) pero la cámara no vio mover los labios: boca cerrada. Cuenta como error aunque el sonido del audio parezca bien.
  const bocaCerrada = !sinMedir && !!(labios && labios.boca_cerrada);
  // Si la medición por sonidos no pudo decidir («requiere revisión») pero el modelo de audio entrenado dice «incorrecta» con seguridad, no se
  // puede dar la palabra por correcta: se marca como «a revisar».
  const sinDecidir = hs.length > 0 && hs.every((h) => h.estado === "requiere_revision");
  const modeloMal = !!(modelo && !modelo.es_correcto && modelo.prob >= 0.8);
  const juezMal = hs.some((h) => h.juez && h.juez.hay_error);
  const alerta = !mal && (!!(sosp && sosp.alerta) || (sinDecidir && (modeloMal || juezMal)));
  const fonema = aClave((ev && ev.fonema) || (h0 && h0.fonema) || "");
  const sonido = nombreSonido(fonema);
  let resultado, clase;
  if (sinMedir) { resultado = "No se pudo medir"; clase = "dud"; }
  else if (mal) { resultado = `Posible ${(TIPO_CLINICO[ev.tipo] || "dificultad").toLowerCase()} de ${sonido}${bocaCerrada ? " · y no movió los labios" : ""}`; clase = "mal"; }
  else if (bocaCerrada) { resultado = "No movió los labios al decir la palabra (boca cerrada)"; clase = "mal"; }
  else if (alerta) { resultado = `Posible dificultad en ${sonido} (a revisar)`; clase = "dud"; }
  else { resultado = "Pronunciación correcta"; clase = "ok"; }
  // confianza: cuántas fuentes opinan y cuántas coinciden (puntajes por sonido, clasificador entrenado, boca)
  const votos = [];
  if (!sinMedir) votos.push(mal || alerta || bocaCerrada ? 0 : 1);
  if (modelo && !modelo.generico) votos.push(modelo.es_correcto ? 1 : 0);      // la opinión genérica (niños de Mendeley) solo orienta: no vota
  if (boca !== null) votos.push(boca >= 0.5 ? 1 : 0);
  const aFavor = votos.filter((v) => v === votos[0]).length;
  const confianza = sinMedir ? "Baja" : votos.length >= 2 && aFavor === votos.length ? "Alta" : votos.length >= 2 && aFavor > votos.length / 2 ? "Media" : votos.length === 1 ? "Media" : "Baja";
  const claridad = sosp?.alineacion?.length ? sosp.alineacion.filter((x) => x.gop !== null && x.gop > -4.25).length / sosp.alineacion.length : null;
  const tt = hs.filter((h) => typeof h.t_inicio === "number").sort((x, y) => x.t_inicio - y.t_inicio)[0];
  return { t0: tt ? tt.t_inicio : null, t1: tt ? tt.t_fin : null, palabra: r.palabra, imagen: r.imagen, fonema, sonido, resultado, clase, mal, alerta, sinMedir, bocaCerrada, tipo: ev ? TIPO_CLINICO[ev.tipo] : bocaCerrada ? "Sin mover los labios" : null,
    donde: ev ? ubicacion(ev, h0?.esperado_ipa) : "—", detalle: ev ? ev.texto : bocaCerrada ? "La cámara no vio mover los labios: dijo la palabra con la boca cerrada." : null, confianza, modelo, labios, boca, claridad, hs };
}


// Lista de práctica: primero las palabras mal dichas y después otras palabras con el mismo sonido (para practicar el tipo de palabra, no solo esa).
function armarPractica(items, porSonido = 3, tope = 12) {
  const vistos = new Set(), out = [];
  const quita = (t) => String(t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
  items.forEach((f) => { if (f.palabra && !vistos.has(quita(f.palabra))) { vistos.add(quita(f.palabra)); out.push({ palabra: f.palabra, fonema: f.fonema }); } });
  items.forEach((f) => {
    let n = 0;
    for (const w of (SONIDOS[aClave(f.fonema)] || {}).palabras || []) {
      if (n >= porSonido || out.length >= tope) break;
      if (vistos.has(quita(w))) continue;
      vistos.add(quita(w)); out.push({ palabra: w, fonema: f.fonema }); n += 1;
    }
  });
  return out.slice(0, tope);
}

export default function Resumen({ respuestas, hallazgos, nombre, palabras, archivo, archivos = [], onIr, onPracticar, frases: charla = [] }) {
  const grabaciones = archivos.length ? archivos : archivo ? [archivo] : [];
  const [ondas, setOndas] = useState({});                 // audio de cada archivo, ya decodificado, para dibujar el sonido de cada palabra
  useEffect(() => {
    let vivo = true; setOndas({});
    grabaciones.forEach((a) => decodificar(a).then((o) => { if (vivo) setOndas((m) => ({ ...m, [a.name]: o })); }));
    return () => { vivo = false; };
  }, [archivos, archivo]);
  const ondaDe = (f) => ondas[f.hs[0]?._archivo] || (grabaciones.length === 1 ? ondas[grabaciones[0].name] : null);
  const filas = useMemo(() => respuestas.map((r) => analizarPalabra(r, hallazgos)), [respuestas, hallazgos]);
  const eventos = useMemo(() => armarEventos(hallazgos), [hallazgos]);
  const frasesArch = useMemo(() => (charla.length ? [] : armarFrasesArchivo(hallazgos)), [hallazgos, charla]);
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
  const [abiertas, setAbiertas] = useState({});          // gráficas del sonido que se mostraron con el botón
  const alternar = (k) => setAbiertas((m) => ({ ...m, [k]: !m[k] }));
  const BotonGrafica = ({ k }) => <button className="gs-boton" onClick={() => alternar(k)}>{abiertas[k] ? "▲ Ocultar la gráfica del sonido" : "📈 Ver la gráfica del sonido"}</button>;
  const verEnVideo = (t) => { setTab("palabras"); setTimeout(() => onIr && onIr(t), 250); };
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
  // Una sola tarjeta por palabra (el segundo intento de la misma imagen no cuenta como otra palabra); si hay dos, se queda la que salió peor.
  const unicas = [];
  filas.filter((f) => (f.clase === "mal" || f.clase === "dud") && !f.sinMedir).forEach((f) => {
    const k = unicas.findIndex((u) => norm(u.palabra) === norm(f.palabra));
    if (k < 0) unicas.push(f);
    else if (f.clase === "mal" && unicas[k].clase !== "mal") unicas[k] = f;
  });
  const mejorar = unicas.map((f) => {
    const info = SONIDOS[aClave(f.fonema)];
    const pista = info ? pistaCara(info.clave) : null;
    return { ...f, pista, practicar: (info?.palabras || []).filter((w) => norm(w) !== norm(f.palabra)) };
  });
  const errores = filas.filter((f) => f.clase !== "ok" && !f.sinMedir);

  return (
    <div className="db">
      <div className="db-cab">
        <div><h2>Informe de evaluación</h2><p>{nombre ? <>{nombre} · </> : null}{fecha}</p></div>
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
              <div className="db-caja db-resumen-pal">
                <h4>Cada palabra que dijo</h4>
                <div className="db-resumen-lista">
                  {filas.map((f, i) => (
                    <div key={i} className={`db-resumen-fila ${f.clase}`}>
                      <b>{f.imagen} {f.palabra}</b>
                      <span className="db-etiqueta">{f.clase === "ok" ? "✔ Bien" : f.sinMedir ? "No se pudo medir" : f.alerta && !f.mal ? "A revisar" : (f.tipo || "Error")}</span>
                      {f.sonido && f.clase !== "ok" && <small>sonido {f.sonido}</small>}
                    </div>
                  ))}
                </div>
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
              {charla.some((x) => x.perfil) && (
                <div className="db-charla db-perfil">
                  <h4>👧 Lo que contó de sí{nombre ? ` (${nombre})` : ""}</h4>
                  {charla.filter((x) => x.perfil).map((fr, i) => <p key={i}><small>{String(fr.pregunta || "").replace(/^¡[^!]*!\s*/, "")}</small><br />«{fr.texto}»</p>)}
                </div>
              )}
              {charla.length > 0 && (
                <div className="db-charla">
                  <h4>🗨️ La charla, frase por frase</h4>
                  <p className="db-charla-ley"><span className="bien">bien dicha</span> <span className="mal">mal dicha</span> <span className="revisar">a revisar</span> <span className="nombre">nombre</span> <span className="sin_medir">no evaluada</span></p>
                  {charla.map((fr, i) => (
                    <div key={i} className="db-frase">
                      <small>❓ {String(fr.pregunta || "").replace(/^(¡[^!]*!|No te preocupes, sigamos charlando\.)\s*/, "")}</small>
                      <p>👧 {fr.palabras?.length ? fr.palabras.map((x, k) => <span key={k} className={`pal ${x.estado}`} title={x.quiso ? `Dijo «${x.dicha}» y quería decir «${x.quiso}»` : x.estado === "nombre" ? "Nombre de una persona: no se evalúa" : ""}>{x.w}</span>) : fr.texto}</p>
                      {(fr.palabras || []).filter((x) => x.quiso).map((x, k) => <em key={k}>«{x.dicha}» → quería decir «{x.quiso}»</em>)}
                    </div>
                  ))}
                </div>
              )}
              {frasesArch.length > 0 && (
                <div className="db-charla">
                  <h4>🗣️ Lo que dijo, frase por frase</h4>
                  <p className="db-charla-ley"><span className="bien">bien dicha</span> <span className="mal">mal dicha</span> <span className="revisar">a revisar</span> <span className="sin_medir">no evaluada</span></p>
                  {frasesArch.map((fr, i) => (
                    <div key={i} className="db-frase">
                      <p>{fr.palabras.map((x, k) => <span key={k} className={`pal ${x.estado}`}>{x.w}</span>)}</p>
                      {fr.palabras.filter((x) => x.estado === "mal").map((x, k) => (
                        <div key={k} className="db-falla">
                          <b>{x.quiso ? <>«{x.dicha}» <i>→</i> debió ser «{x.quiso}»</> : <>«{x.w}» salió mal</>}</b>
                          <span className="db-tipo">{TIPO_CLINICO[x.tipo] || "Falla"}{x.posicion ? ` · ${x.posicion === "inicial" ? "al inicio" : x.posicion === "final" ? "al final" : "en medio"} de la palabra` : ""}</span>
                          <p>{x.texto ? x.texto.charAt(0).toUpperCase() + x.texto.slice(1) : ""}{x.esperado_ipa ? ` · debía sonar /${x.esperado_ipa.replace(/ /g, "")}/` : ""}</p>
                          <div className="db-falla-bt">
                            <button onClick={() => { callar(); hablar(x.quiso || x.w, { forzar: true }); }}>🔊 Así se dice «{x.quiso || x.w}»</button>
                            {onIr && x.t != null && <button className="db-ver" onClick={() => onIr(x.t)}>▶ Ver en el video · {formatoTiempo(x.t)}</button>}
                          </div>
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              )}
              <div className="db-tabla">
                {filas.map((f, i) => (
                  <div key={i} className="db-pal-bloque">
                    <div className={`db-pal ${f.clase}`}>
                      <b>{f.imagen} {f.palabra}</b>
                      <span>{f.clase === "ok" ? "Bien dicha" : f.resultado}{f.donde && f.donde !== "—" ? ` · ${f.donde}` : ""}</span>
                      <em className={`rs-conf ${f.confianza}`}>{f.confianza}</em>
                      {onIr && f.t0 !== null && <button className="db-ver" onClick={() => onIr(f.t0)}>▶ {Math.floor(f.t0 / 60)}:{String(Math.floor(f.t0 % 60)).padStart(2, "0")}</button>}
                    </div>
                    {grabaciones.length > 0 && !f.sinMedir && f.hs[0] && (
                      <>
                        <BotonGrafica k={`p${i}`} />
                        {abiertas[`p${i}`] && <GraficaSonido onda={ondaDe(f)} h={f.hs.find((x) => x.diag) || f.hs[0]} palabra={f.palabra} />}
                      </>
                    )}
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
              {onPracticar && mejorar.length > 1 && (
                <button className="db-practicar" onClick={() => onPracticar(armarPractica(mejorar.slice(0, 4), 2))}>
                  🎮 Practicar todas
                </button>
              )}
              {errores.length === 0 ? <div className="db-caja"><p className="db-vacio">Sin errores medidos ✔</p></div> : errores.map((f, i) => (
                <div key={i} className={`db-err ${f.clase}`}>
                  <b>{f.imagen} {f.palabra}</b>
                  <span className="db-tipo">{f.tipo || "A revisar"}</span>
                  <p>{f.detalle || `El sonido ${f.sonido} salió flojo`}{f.donde && f.donde !== "—" ? ` · ${f.donde}` : ""}</p>
                  {grabaciones.length > 0 && f.hs[0] && (
                    <>
                      <BotonGrafica k={`e${i}`} />
                      {abiertas[`e${i}`] && <GraficaSonido onda={ondaDe(f)} h={f.hs.find((x) => x.diag) || f.hs[0]} palabra={f.palabra} />}
                    </>
                  )}
                  {onIr && f.t0 !== null && <button className="db-ver" onClick={() => verEnVideo(f.t0)}>▶ Ver en el video</button>}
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
              {onPracticar && mejorar.length > 0 && (
                <button className="db-practicar" onClick={() => onPracticar(armarPractica(mejorar.slice(0, 4), 2))}>
                  🎮 Practicar
                </button>
              )}
              <p className="db-nota">Vuelve a evaluar en unos días.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

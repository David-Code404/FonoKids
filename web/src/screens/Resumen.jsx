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
const UMBRAL_POCA_APERTURA = 0.11;        // por encima de esto la boca se abrió lo normal (en los videos de referencia la apertura máxima va de 0,09 a 0,25)
const mediana = (a) => { const v = [...a].sort((x, y) => x - y); return v.length ? (v.length % 2 ? v[(v.length - 1) / 2] : (v[v.length / 2 - 1] + v[v.length / 2]) / 2) : null; };
const prom = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);

// Una palabra: todo lo que se midió, resumido.
function analizarPalabra(r, hallazgos, medAper = null) {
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
  // Murmullo: abrió muy poco la boca comparado con las otras palabras del mismo niño (o con su movimiento esperado, si esa palabra tiene tomas de referencia).
  const parecido = typeof labios?.parecido === "number" ? labios.parecido : null;
  const ap = labios ? labios.apertura_max : null;
  const murmullo = !sinMedir && !bocaCerrada && ap !== null && ap < UMBRAL_POCA_APERTURA && ((medAper !== null && ap < 0.6 * medAper) || (parecido !== null && parecido <= 2));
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
  else if (murmullo) { resultado = "Casi no abrió la boca (murmuró)"; clase = "mal"; }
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
  return { t0: tt ? tt.t_inicio : null, t1: tt ? tt.t_fin : null, palabra: r.palabra, imagen: r.imagen, fonema, sonido, resultado, clase, mal, alerta, sinMedir, bocaCerrada, tipo: ev ? TIPO_CLINICO[ev.tipo] : bocaCerrada ? "Boca cerrada" : murmullo ? "Murmullo" : null, murmullo, parecido,
    donde: ev ? ubicacion(ev, h0?.esperado_ipa) : "—", detalle: ev ? ev.texto : bocaCerrada ? "La cámara no vio mover los labios: dijo la palabra con la boca cerrada." : murmullo ? "Abrió muy poco la boca: casi no se le entendió." : null, confianza, modelo, labios, boca, claridad, hs };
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

// Cómo habló en esa respuesta: voz bajita, repeticiones o tartamudeo, y si contestó la adivinanza. Etiquetas cortas.
const etiquetasDe = (s, reintento) => [
  reintento && ["otro", "↻ 2.º intento"],
  s?.voz_baja && ["aviso", "🔉 Habló muy bajito"],
  ...(s?.repeticiones || []).map((r) => ["aviso", r.tipo === "tartamudea" ? `🔁 Se trabó en «${r.palabra}»` : `🔁 Repitió «${r.palabra}» ${r.veces} veces`]),
  s?.otra_cosa && ["aviso", "💬 No contestó la adivinanza"],
].filter(Boolean);
function Senales({ s, reintento }) {
  const e = etiquetasDe(s, reintento);
  return e.length ? <div className="db-senales">{e.map(([c, t], i) => <span key={i} className={c}>{t}</span>)}</div> : null;
}

// Su respuesta de la charla (audio o video) para volver a oírla o verla desde el informe.
function Respuesta({ medio }) {
  const [url, setUrl] = useState(null);
  useEffect(() => { const u = URL.createObjectURL(medio); setUrl(u); return () => URL.revokeObjectURL(u); }, [medio]);
  if (!url) return null;
  const video = String(medio.type || "").startsWith("video");
  return video ? <video className="db-resp" src={url} controls playsInline preload="metadata" /> : <audio className="db-resp" src={url} controls preload="metadata" />;
}

export default function Resumen({ respuestas, hallazgos, nombre, palabras, archivo, archivos = [], onIr, onPracticar, frases: charla = [] }) {
  const grabaciones = archivos.length ? archivos : archivo ? [archivo] : [];
  const esVideoArchivos = grabaciones.some((g) => String(g.type || "").startsWith("video"));
  const verTxt = grabaciones.length && !grabaciones.some((g) => String(g.type || "").startsWith("video")) ? "Oír en la grabación" : "Ver en el video";       // un audio no tiene video
  const [ondas, setOndas] = useState({});                 // audio de cada archivo, ya decodificado, para dibujar el sonido de cada palabra
  useEffect(() => {
    let vivo = true; setOndas({});
    grabaciones.forEach((a) => decodificar(a).then((o) => { if (vivo) setOndas((m) => ({ ...m, [a.name]: o })); }));
    return () => { vivo = false; };
  }, [archivo, archivos.map((x) => x.name).join("|")]);          // (el arreglo vacío por defecto es uno nuevo en cada vuelta: no puede ir solo en las dependencias)
  const ondaDe = (f) => ondas[f.hs[0]?._archivo] || (grabaciones.length === 1 ? ondas[grabaciones[0].name] : null);
  const filas = useMemo(() => {
    const ap = hallazgos.map((h) => h.camara?.labios?.apertura_max).filter((x) => typeof x === "number");
    return respuestas.map((r) => analizarPalabra(r, hallazgos, ap.length >= 4 ? mediana(ap) : null));
  }, [respuestas, hallazgos]);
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
  const tipos = ["sustitucion", "omision", "distorsion", "adicion", "inversion"].map((t) => ({ t, n: eventos.filter((e) => e.tipo === t).length }));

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

  const QUE = { Sustitución: "se cambió por otro sonido", Omisión: "no se dijo el sonido", Distorsión: "el sonido salió deformado", Adición: "se agregó un sonido de más", Inversión: "se cambió el orden de los sonidos" };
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
              <div className="db-fuentes">
                <div className="db-fuente">
                  <h5>🔊 Audio · lo que se oyó</h5>
                  <p>{audio.analizadas} palabras escuchadas: <b>{nOk} bien</b>{nMal ? <>, <b className="mal">{nMal} con error de sonido</b></> : ""}{nDud ? <>, {nDud} a revisar</> : ""}.</p>
                  <small>{nMal ? "Mira la pestaña «Palabras»: dice qué sonido se cambió, se omitió o salió deformado." : "No se oyó ningún sonido cambiado."}</small>
                </div>
                <div className="db-fuente">
                  <h5>🎥 Video · lo que se vio</h5>
                  {video.conCara > 0 ? (
                    <>
                      <p>Se vio la boca en {video.conCara} de {filas.length} palabras{(() => { const c = filas.filter((f) => f.bocaCerrada).length, m = filas.filter((f) => f.murmullo).length; return c + m ? <>: <b className="mal">{c ? `${c} con la boca cerrada` : ""}{c && m ? " y " : ""}{m ? `${m} murmuradas` : ""}</b></> : <>: <b>todas con buen movimiento</b></>; })()}.</p>
                      <small>En «Palabras» ves el segundo exacto de cada palabra en el video.</small>
                    </>
                  ) : (
                    <>
                      <p>{esVideoArchivos ? "No se pudo ver la cara en este video." : "Esta evaluación fue solo con audio, no hay video."}</p>
                      <small>{esVideoArchivos ? "Prueba con más luz y la cara de frente a la cámara." : "Con una grabación en video también se revisa si abrió la boca o murmuró."}</small>
                    </>
                  )}
                </div>
              </div>
              <div className="db-veredicto">
                <b>{nMal === 0 && nDud === 0 ? "👏 ¡Muy bien!" : nMal > 0 ? "🔎 Hay palabras para practicar" : "🔎 Algunas palabras para revisar"}</b>
                <span>{frases.resumen}</span>
              </div>
              {mejorar.length > 0 && (
                <div className="db-caja db-resumen-pal">
                  <h4>Para practicar</h4>
                  <div className="db-resumen-lista">
                    {mejorar.slice(0, 6).map((f, i) => (
                      <div key={i} className={`db-resumen-fila ${f.clase}`}>
                        <b>{f.palabra}</b>
                        <span className="db-etiqueta">{f.tipo || "A revisar"}</span>
                        {f.sonido && !f.murmullo && !f.bocaCerrada && <small>{f.sonido}</small>}
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {charla.length > 0 && (() => {
                const vb = charla.filter((x) => x.senales?.voz_baja).length, rp = charla.filter((x) => x.senales?.repeticiones?.length).length, oc = charla.filter((x) => x.senales?.otra_cosa).length;
                return (vb || rp || oc) ? (
                  <div className="db-senales db-senales-res">
                    {vb > 0 && <span className="aviso">🔉 Habló bajito en {vb} respuesta{vb > 1 ? "s" : ""}</span>}
                    {rp > 0 && <span className="aviso">🔁 Repitió o se trabó en {rp}</span>}
                    {oc > 0 && <span className="aviso">💬 No contestó {oc} adivinanza{oc > 1 ? "s" : ""}</span>}
                  </div>
                ) : null;
              })()}
              {nOk > 0 && <p className="db-bien">✔ Bien dichas: {filas.filter((f) => f.clase === "ok").map((f) => f.palabra).join(", ")}</p>}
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
              {charla.some((x) => !x.perfil) && (
                <div className="db-charla">
                  <h4>🗨️ La charla, frase por frase</h4>
                  <p className="db-charla-ley"><span className="bien">bien dicha</span> <span className="mal">mal dicha</span> <span className="revisar">a revisar</span> <span className="nombre">nombre</span> <span className="sin_medir">no evaluada</span></p>
                  {charla.filter((x) => !x.perfil).map((fr, i) => (
                    <div key={i} className="db-frase">
                      <small>❓ {String(fr.pregunta || "").replace(/^(¡[^!]*!|No te preocupes, sigamos charlando\.)\s*/, "")}</small>
                      <p>👧 {fr.palabras?.length ? fr.palabras.map((x, k) => <span key={k} className={`pal ${x.estado}`} title={x.quiso ? `Dijo «${x.dicha}» y quería decir «${x.quiso}»` : x.estado === "nombre" ? "Nombre de una persona: no se evalúa" : ""}>{x.w}</span>) : fr.texto}</p>
                      {(fr.palabras || []).filter((x) => x.quiso).map((x, k) => <em key={k}>«{x.dicha}» → quería decir «{x.quiso}»</em>)}
                      <Senales s={fr.senales} reintento={fr.reintento} />
                      {fr.medio && <Respuesta medio={fr.medio} />}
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
                          {x.t != null && <p className="db-momento">⏱ <b>Momento exacto:</b> {formatoTiempo(x.t)}{x.tFin != null && formatoTiempo(x.tFin) !== formatoTiempo(x.t) ? ` a ${formatoTiempo(x.tFin)}` : ""} {esVideoArchivos ? "del video: ahí fue donde se dijo mal." : "de la grabación."}</p>}
                          {(() => { const pc = pistaCara(x.fonema); const que = { Omisión: "El sonido no salió: dilo completo, sin comerte nada.", Sustitución: "Salió otro sonido en su lugar: practica solo este sonido, despacio.", Distorsión: "El sonido salió deformado: mira cómo se coloca la boca y repítelo.", Adición: "Se agregó un sonido de más: dilo más despacio, sílaba por sílaba.", Inversión: "Se cambió el orden de los sonidos: dilo por partes y luego junto." }[TIPO_CLINICO[x.tipo]] || "Escucha cómo se dice y repítelo despacio."; return (
                            <div className="db-solucion"><b>💡 Cómo solucionarlo</b>
                              <span>{que}</span>
                              {pc && <span>{pc.parte}: {pc.texto}</span>}
                              <span>Practica: escucha «{x.quiso || x.w}», {esVideoArchivos ? "míralo en el video y " : ""}repítelo 3 veces.</span>
                            </div>); })()}
                          <div className="db-falla-bt">
                            <button onClick={() => { callar(); hablar(x.quiso || x.w, { forzar: true }); }}>🔊 Así se dice «{x.quiso || x.w}»</button>
                            {onIr && x.t != null && <button className="db-ver" onClick={() => onIr(x.t)}>▶ {verTxt} · {formatoTiempo(x.t)}</button>}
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
                      {f.parecido !== null && <em className="db-boca" title="Parecido de la boca a la de una toma bien dicha">👄 {f.parecido}%</em>}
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
              {errores.length === 0 ? <div className="db-caja"><p className="db-vacio">Sin errores medidos ✔ Todas las palabras salieron bien.</p></div> : (
                <>
                  <div className="db-caja db-err-res">
                    <h4>⚠️ Resumen de errores</h4>
                    <p><b>{nMal}</b> palabra{nMal === 1 ? "" : "s"} con error{nDud ? <> y <b>{nDud}</b> a revisar</> : ""}, de {filas.length} evaluadas.{imp.problemas[0] ? <> El sonido que más falló: <b>{imp.problemas[0].nombre}</b> ({imp.problemas[0].errores} {imp.problemas[0].errores === 1 ? "vez" : "veces"}).</> : null}</p>
                    <div className="db-err-tipos">
                      {tipos.filter((t) => t.n > 0).map((t) => <span key={t.t} className="db-chip" title={QUE[TIPO_CLINICO[t.t]] || ""}>{TIPO_CLINICO[t.t]} · {t.n}</span>)}
                      {esVideoArchivos && video.conCara > 0 && filas.filter((f) => f.bocaCerrada || f.murmullo).length > 0 && <span className="db-chip boca">👄 Boca: {filas.filter((f) => f.bocaCerrada).length} cerrada · {filas.filter((f) => f.murmullo).length} murmullo</span>}
                    </div>
                    <small>Los errores son «posibles»: es una guía para el profesional, no un diagnóstico.</small>
                  </div>
                  {onPracticar && mejorar.length > 1 && (
                    <button className="db-practicar" onClick={() => onPracticar(armarPractica(mejorar.slice(0, 4), 2))}>🎮 Practicar todas</button>
                  )}
                  {errores.map((f, i) => (
                    <div key={i} className={`db-err ${f.clase}`}>
                      <div className="db-err-cab"><b>{f.imagen} {f.palabra}</b><span className="db-tipo">{f.tipo || "A revisar"}</span>{f.sonido && <span className="db-chip">Sonido {f.sonido}</span>}</div>
                      <p><b>Qué pasó:</b> {f.detalle || `El sonido ${f.sonido} salió flojo`}{f.donde && f.donde !== "—" ? ` · ${f.donde}` : ""}.</p>
                      {f.t0 !== null && <p className="db-momento">⏱ <b>Momento exacto:</b> {formatoTiempo(f.t0)}{f.t1 != null && formatoTiempo(f.t1) !== formatoTiempo(f.t0) ? ` a ${formatoTiempo(f.t1)}` : ""} {esVideoArchivos ? "del video" : "de la grabación"}</p>}
                      {(f.bocaCerrada || f.murmullo) && <p className="db-boca-av">👄 {f.bocaCerrada ? "La cámara no vio mover los labios: dijo la palabra con la boca cerrada." : "Abrió muy poco la boca (murmuró)."}</p>}
                      {f.pista && <div className="db-solucion"><b>💡 Cómo solucionarlo</b><span>{f.pista.parte}: {f.pista.texto}</span><span>Escucha «{f.palabra}» bien dicha y repítela 3 veces, despacio.</span></div>}
                      <div className="db-falla-bt">
                        <button onClick={() => { callar(); hablar(f.palabra, { forzar: true }); }}>🔊 Así se dice «{f.palabra}»</button>
                        {onIr && f.t0 !== null && <button className="db-ver" onClick={() => verEnVideo(f.t0)}>▶ {verTxt}</button>}
                      </div>
                      {grabaciones.length > 0 && f.hs[0] && (
                        <>
                          <BotonGrafica k={`e${i}`} />
                          {abiertas[`e${i}`] && <GraficaSonido onda={ondaDe(f)} h={f.hs.find((x) => x.diag) || f.hs[0]} palabra={f.palabra} />}
                        </>
                      )}
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
          {tab === "reco" && (
            <div className="db-reco">
              {mejorar.length === 0 ? <div className="db-caja"><h4>💡 Recomendaciones</h4><p className="db-vacio">Todo salió bien ✔ No hay sonidos que reforzar. Vuelve a evaluar en un mes.</p></div> : (
                <>
                  <div className="db-caja">
                    <h4>🎯 Qué practicar primero</h4>
                    <p className="db-reco-intro">Ordenado del sonido que más falló al que menos. Empieza por el 1.</p>
                    <div className="db-plan">
                      {imp.problemas.map((pr, i) => (
                        <div key={pr.fonema} className="db-plan-c">
                          <div className="db-plan-t"><span className="db-plan-n">{i + 1}</span><b>{pr.nombre}</b><span className="db-chip">{pr.errores} {pr.errores === 1 ? "error" : "errores"} · {pr.ejemplos.slice(0, 3).join(", ")}</span></div>
                          {pr.pista && <p>{pr.pista.parte}: {pr.pista.texto}</p>}
                          <ol>
                            <li>Dilo <b>solo</b>, despacio, mirándote al espejo: el sonido {pr.nombre}.</li>
                            <li>Dilo dentro de palabras: <b>{(pr.practicar || []).slice(0, 4).join(", ") || pr.ejemplos.join(", ")}</b>.</li>
                            <li>Dilo en una frase corta y luego en una charla.</li>
                          </ol>
                        </div>
                      ))}
                    </div>
                    {onPracticar && <button className="db-practicar" onClick={() => onPracticar(armarPractica(mejorar.slice(0, 4), 2))}>🎮 Practicar ahora</button>}
                  </div>
                  <div className="db-caja">
                    <h4>📅 Cuánto y cómo</h4>
                    <ul className="db-lista">
                      <li><b>5 minutos al día</b>, mejor 3 o 4 veces por semana, que una hora un solo día.</li>
                      <li>Practicar <b>jugando</b>: sin presión, felicitando cada intento y sin decir «mal».</li>
                      <li>Un sonido a la vez: no pasar al siguiente hasta que el primero salga fácil.</li>
                      <li>Oír la palabra bien dicha (botón «Así se dice») antes de repetirla.</li>
                      {esVideoArchivos && filas.filter((f) => f.bocaCerrada || f.murmullo).length > 0 && <li><b>Abrir más la boca</b> al hablar: en el video se vio la boca casi cerrada en algunas palabras.</li>}
                    </ul>
                  </div>
                  <div className="db-caja">
                    <h4>👨‍👩‍👧 Para la familia y el docente</h4>
                    <ul className="db-lista">
                      <li>No corregir de golpe: repetir la palabra bien dicha con naturalidad («¡Sí, el perro!»).</li>
                      <li>Hablarle despacio y de frente para que vea la boca.</li>
                      <li>Leer cuentos y cantar juntos: ayuda a oír y repetir los sonidos.</li>
                    </ul>
                  </div>
                  <div className="db-caja db-alerta">
                    <h4>🩺 ¿Cuándo consultar a un especialista?</h4>
                    <p>{nMal >= 3 || imp.problemas.some((x) => x.errores >= 2) ? "Hay varios errores o un sonido que se repite: conviene que lo revise un fonoaudiólogo o terapeuta del lenguaje." : "Si en 3 o 4 semanas de práctica los errores siguen igual, consulta a un fonoaudiólogo."} Este informe es una guía de tamizaje, <b>no un diagnóstico</b>.</p>
                  </div>
                  <p className="db-nota">🔁 Vuelve a evaluar en unas 2 semanas para ver el progreso.</p>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

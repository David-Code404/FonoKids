import { useEffect, useMemo, useState } from "react";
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

const CLAVE = (nombre) => `fk_historial_${norm(nombre || "general") || "general"}`;
const vistos = new Map();   // id de sesión -> lista de evaluaciones anteriores (para no contar dos veces la actual al renderizar de nuevo)

export default function Resumen({ respuestas, hallazgos, nombre }) {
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

  // historial (en este navegador, por niño)
  const [antes, setAntes] = useState([]);
  useEffect(() => {
    const k = CLAVE(nombre);
    const id = `${k}|${respuestas.length}|${hallazgos.length}|${respuestas[0]?.palabra}`;
    if (vistos.has(id)) { setAntes(vistos.get(id)); return; }
    let lista = [];
    try { lista = JSON.parse(localStorage.getItem(k) || "[]"); } catch { lista = []; }
    setAntes(lista);
    if (!nombre) return;                                     // sin nombre (demo): no se guarda
    vistos.set(id, lista);
    const registro = { id: ahora.toISOString(), fecha, palabras: filas.length, ok: nOk, dud: nDud, mal: nMal, sonidos: porSonido.map((s) => ({ f: s.fonema, n: s.nombre, ok: s.ok, dud: s.dud, mal: s.mal })) };
    try { localStorage.setItem(k, JSON.stringify([...lista, registro].slice(-12))); } catch { /* sin almacenamiento */ }
  }, [nombre]);   // eslint-disable-line react-hooks/exhaustive-deps
  const previa = antes.length ? antes[antes.length - 1] : null;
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
  const recomendaciones = [];
  for (const s of imp.problemas.slice(0, 3)) recomendaciones.push(`${s.nombre}: ${s.pista ? `${s.pista.parte} ${s.pista.texto}. ` : ""}Practicar despacio y frente a un espejo con: ${s.practicar.join(", ")}.`);
  const dudosos = filas.filter((f) => f.clase === "dud" && !f.sinMedir);
  if (dudosos.length) recomendaciones.push(`Revisar la grabación de ${dudosos.map((f) => `«${f.palabra}»`).join(", ")}: el puntaje salió bajo pero no es un error confirmado.`);
  if (!imp.problemas.length && !dudosos.length) recomendaciones.push("No se encontraron dificultades en las palabras evaluadas. Repetir la evaluación en unos días para confirmar.");
  recomendaciones.push("Volver a evaluar en unos días y comparar con esta sesión. Son posibles dificultades, no un diagnóstico: un profesional debe confirmarlas.");

  return (
    <div className="rs">
      <div className="rs-cab">
        <div><h2>Informe de evaluación de pronunciación</h2><p>{nombre ? <>Niño/a: <b>{nombre}</b> · </> : null}Fecha: <b>{fecha}</b></p></div>
        <div className="rs-sellos">
          <span className="ok"><b>{nOk}</b> correctas</span>
          <span className="mal"><b>{nMal}</b> con posible dificultad</span>
          <span className="dud"><b>{nDud}</b> a revisar</span>
        </div>
      </div>

      <div className="rs-aviso">
        <div className="rs-aviso-t">ℹ Importante: esta es una guía, no un diagnóstico</div>
        <div className="rs-aviso-cols">
          <div><b>Qué es</b><p>Una ayuda que escucha al niño y marca los sonidos que <i>parecen</i> faltar o cambiar, para saber dónde mirar.</p></div>
          <div><b>Qué no es</b><p>No dice que el niño tenga un trastorno ni de qué tipo. Puede equivocarse (por ejemplo, con ruido o con voces muy bajitas).</p></div>
          <div><b>Qué hacer</b><p>Escuchar las grabaciones y ver el video. Si algo se repite o preocupa, consultar con un profesional (fonoaudiólogo o logopeda).</p></div>
        </div>
      </div>

      <div className="rs-simple">
        <h4>En palabras simples</h4>
        <p>{frases.resumen}</p>
        {frases.atencion.length > 0 && <p><b>A qué prestar atención:</b> {frases.atencion.join("; ")}.</p>}
        {frases.bien.length > 0 && <p><b>Se dijeron bien:</b> {frases.bien.join(", ")}.</p>}
        <p className="rs-peq">Es una ayuda para orientar, no un diagnóstico: lo confirma un profesional.</p>
        <details className="rs-leer">
          <summary>¿Cómo leer este informe?</summary>
          <ul>
            <li><span className="ok">Verde</span>: la palabra se entendió y sonó bien.</li>
            <li><span className="dud">Amarillo («a revisar»)</span>: algún sonido salió algo flojo, pero no es un error seguro. Conviene escuchar la grabación.</li>
            <li><span className="mal">Rojo («posible dificultad»)</span>: se notó que falta o cambió un sonido de la palabra.</li>
            <li><b>Sonido evaluado</b>: la letra o sonido que se quería observar en esa palabra.</li>
            <li><b>Confianza</b>: qué tan seguros estamos. Es <i>alta</i> cuando varias formas de medir coinciden.</li>
            <li>Puedes escuchar cada grabación y ver el video de la boca en la fila de cada palabra.</li>
          </ul>
        </details>
      </div>

      <div className="rs-grid">
        <div className="rs-caja">
          <h4>Resumen</h4>
          <dl>
            <dt>Palabras evaluadas</dt><dd>{filas.length}</dd>
            <dt>Sonidos evaluados</dt><dd>{porSonido.map((s) => s.nombre).join(" · ") || "—"}</dd>
            <dt>Tipos de error</dt><dd>{tipos.filter((x) => x.n).map((x) => `${TIPO_CLINICO[x.t]} (${x.n})`).join(" · ") || "ninguno medido"}</dd>
          </dl>
        </div>
        <div className="rs-caja">
          <h4>Resultado por sonido</h4>
          {porSonido.map((s) => {
            const n = s.ok + s.dud + s.mal;
            return (
              <div className="rs-barra" key={s.fonema} title={`${s.palabras.join(", ")}`}>
                <span className="rs-bn">{s.nombre}</span>
                <span className="rs-b"><i className="ok" style={{ width: `${(100 * s.ok) / n}%` }} /><i className="dud" style={{ width: `${(100 * s.dud) / n}%` }} /><i className="mal" style={{ width: `${(100 * s.mal) / n}%` }} /></span>
                <span className="rs-bt">{s.ok}/{n} bien</span>
              </div>
            );
          })}
          <div className="rs-ley"><span className="ok">correcta</span><span className="dud">a revisar</span><span className="mal">posible dificultad</span></div>
        </div>
      </div>

      <h4 className="rs-h">Resultado palabra por palabra</h4>
      <div className="rs-tabla-caja">
        <table className="rs-tabla">
          <thead><tr><th>Palabra</th><th>Sonido evaluado</th><th>Resultado</th><th>Tipo de error</th><th>Dónde</th><th>Confianza</th></tr></thead>
          <tbody>
            {filas.map((f, i) => (
              <tr key={i} className={f.clase}>
                <td><b>{f.imagen} {f.palabra}</b></td>
                <td>{f.sonido}</td>
                <td><b>{f.resultado}</b>{f.detalle && <small>{f.detalle}</small>}</td>
                <td>{f.tipo ? <>{f.tipo}<small>{QUE[f.tipo]}</small></> : "—"}</td>
                <td>{f.donde}</td>
                <td><span className={`rs-conf ${f.confianza}`}>{f.confianza}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="rs-nota">Confianza: <b>Alta</b> cuando coinciden el puntaje por sonido, el clasificador entrenado y la boca; <b>Media</b> si la mayoría coincide o solo opina una fuente; <b>Baja</b> si no coinciden o no se pudo medir bien.</p>

      <div className="rs-grid">
        <div className="rs-caja rs-audio">
          <h4>🎧 Análisis de audio</h4>
          <ul>
            <li>Palabras que se entendieron y se pudieron medir: <b>{audio.analizadas}</b> de {filas.length}</li>
            <li>Sonidos que salieron con buena claridad: <b>{audio.claridad === null ? "—" : `${Math.round(audio.claridad * 100)} %`}</b></li>
            <li>Segunda opinión (modelo entrenado con grabaciones del proyecto): <b>{audio.clasifN ? `${audio.clasifOk} de ${audio.clasifN} correctas` : "sin opinión"}</b></li>
            {audio.generN > 0 && <li>Opinión extra para palabras sin modelo propio (modelo entrenado con niños de Mendeley): <b>{audio.generOk} de {audio.generN} correctas</b> <small>(acierta cerca del 70 %: solo orienta)</small></li>}
            <li>Palabras con posible dificultad: <b>{nMal}</b>{nDud ? ` (y ${nDud} a revisar)` : ""}</li>
            <li>Cada sonido de la palabra se ve en casillas de colores en su fila (verde bien, amarillo dudoso, rojo flojo).</li>
          </ul>
        </div>
        <div className="rs-caja rs-video">
          <h4>🎥 Análisis de video</h4>
          <ul>
            <li>Se vio y siguió la boca en <b>{video.conCara}</b> de {filas.length} palabras</li>
            <li>Apertura de la boca al hablar: <b>{video.apertura === null ? "—" : video.apertura < 0.08 ? "casi cerrada" : video.apertura < 0.22 ? "media" : "muy abierta"}</b> <small>({video.apertura === null ? "—" : video.apertura.toFixed(2)}; 0 = cerrada)</small></li>
            <li>Forma de mover la boca (segunda opinión del modelo de video): <b>{video.bocaN ? `${video.bocaOk} de ${video.bocaN} se parece a una palabra bien dicha` : "sin opinión"}</b></li>
            <li>El video de frente muestra labios y mandíbula, no la lengua.</li>
          </ul>
        </div>
      </div>

      <div className="rs-caja rs-ia">
        <h4>¿Qué se usó para obtener este informe? (IA y reglas)</h4>
        <div className="rs-ia-cols">
          <div>
            <b className="rs-ia-t ia">Inteligencia artificial (modelos)</b>
            <ul>
              <li><b>Whisper</b> — «escucha» y escribe lo que dijo el niño, para saber qué palabra fue. <i>Preentrenado.</i></li>
              <li><b>wav2vec2</b> — mide qué tan bien sonó cada letra de la palabra (los colores de las casillas). <i>Preentrenado.</i></li>
              <li><b>Silero VAD</b> — encuentra dónde se habla y si la grabación se escucha bien. <i>Preentrenado.</i></li>
              <li><b>HRNet / FAN</b> — marca los puntos de los labios en el video para medir la boca. <i>Preentrenado.</i></li>
              <li><b>Clasificador de audio</b> — da una segunda opinión: ¿suena como una palabra bien dicha? <i>Entrenado con tus audios (23 palabras, 97,4 %).</i></li>
              <li><b>TCN + Conformer</b> — da una segunda opinión sobre cómo se movió la boca. <i>Entrenado con tus videos (23 palabras, 89,7 %).</i></li>
            </ul>
          </div>
          <div>
            <b className="rs-ia-t reg">Reglas y código propio (no es IA)</b>
            <ul>
              <li>Decidir qué tipo de error es, comparando los sonidos que debía decir con los que se oyeron.</li>
              <li>Marcar «a revisar» cuando un sonido salió flojo (el límite se ajustó con grabaciones reales de niños).</li>
              <li>Calcular la confianza (cuántas fuentes coinciden), la tabla, los gráficos y las recomendaciones.</li>
              <li>Elegir qué imagen mostrar a continuación en la conversación.</li>
              <li>La comparación «cómo debía sonar / cómo debió ser» usa el promedio de tus grabaciones, sin IA nueva.</li>
            </ul>
          </div>
        </div>
        <p className="rs-peq">La IA escucha y mide; las reglas deciden y arman el informe. Todo son <b>posibles</b> dificultades: un profesional debe confirmarlas.</p>
      </div>

      <div className="rs-grid">
        <div className="rs-caja rs-reco">
          <h4>Observaciones y recomendaciones</h4>
          <ul>{recomendaciones.map((t, i) => <li key={i}>{t}</li>)}</ul>
        </div>
        <div className="rs-caja">
          <h4>Comparación con evaluaciones anteriores</h4>
          {!nombre ? <p className="rs-peq">En una evaluación real se guarda el resultado de cada sesión de este niño y aquí se compara con las anteriores.</p>
            : !previa ? <p className="rs-peq">Es la primera evaluación guardada de <b>{nombre}</b>. En la próxima sesión aquí verás si mejoró.</p> : (
              <>
                <p className="rs-peq">Anterior: {previa.fecha}</p>
                <div className="rs-comp">
                  <div><span>Antes</span><b>{pct(previa.ok, previa.palabras)} %</b><small>{previa.ok} de {previa.palabras} correctas</small></div>
                  <div className="flecha">{pct(nOk, filas.length) >= pct(previa.ok, previa.palabras) ? "▲" : "▼"}</div>
                  <div><span>Ahora</span><b>{pct(nOk, filas.length)} %</b><small>{nOk} de {filas.length} correctas</small></div>
                </div>
                {porSonido.map((s) => {
                  const p = previa.sonidos?.find((x) => x.f === s.fonema);
                  if (!p) return null;
                  const a = pct(p.ok, p.ok + p.dud + p.mal), b = pct(s.ok, s.ok + s.dud + s.mal);
                  return <div className="rs-delta" key={s.fonema}><span>{s.nombre}</span><b className={b > a ? "ok" : b < a ? "mal" : ""}>{a} % → {b} %</b></div>;
                })}
              </>
            )}
          {antes.length > 1 && <p className="rs-peq">Evaluaciones guardadas: {antes.length}</p>}
        </div>
      </div>
    </div>
  );
}

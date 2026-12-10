import { useMemo } from "react";
import { armarEventos, armarImportante, TIPO_CLINICO } from "../resultados.js";

// Resumen para el profesional: qué tipos de error aparecieron (sustitución, omisión, distorsión, adición) con ejemplos, y una tabla por sonido con su
// estado, las palabras, el tipo de error, lo que se oyó y qué tan firme es la medida. Todo sale de lo medido; nada se inventa.
const DEFINICION = {
  sustitucion: "Cambia un sonido por otro",
  omision: "No dice un sonido",
  distorsion: "Dice el sonido de forma incorrecta (sin llegar a ser otro sonido)",
  adicion: "Agrega un sonido que no corresponde",
  inversion: "Cambia el orden de los sonidos",
};
const ORDEN = ["sustitucion", "omision", "distorsion", "adicion", "inversion"];

// Confianza = cuántas palabras con ese sonido se pudieron medir (con 1 sola palabra el dato es débil).
const confianza = (n) => (n >= 3 ? "Alta" : n === 2 ? "Media" : "Baja");

function ejemplo(e) {
  const quedo = e.tipo === "omision" ? "no se oyó" : `se oyó ${e.producido ? `/${e.producido}/` : "otro sonido"}`;
  return `«${e.palabra}»: debía /${e.esperado ?? "?"}/ → ${quedo}`;
}

// Calificación de las palabras que conocen los modelos entrenados con los datos del proyecto: audio (clasificador), boca (TCN + Conformer) y sonidos (wav2vec2).
function palabrasConModelos(hallazgos) {
  const por = new Map();
  for (const h of hallazgos) {
    const w = String(h.palabra || "").toLowerCase();
    if (!h.modelo_entrenado && !(h.camara && (h.camara.prob_correcto !== undefined || h.camara.labios))) continue;

    const f = por.get(w) || { palabra: w, audio: null, boca: null, labios: null, gop: "bien" };
    if (h.modelo_entrenado) f.audio = h.modelo_entrenado;
    if (h.camara && h.camara.labios) f.labios = h.camara.labios;
    if (h.camara && typeof h.camara.prob_correcto === "number") {
      const base = w.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
      const pc = h.camara.prob_correcto, pi = h.camara.prob_incorrecto;
      const propia = String(h.camara.clase || "").startsWith(base + "_");
      if (propia && typeof pi === "number" && pc + pi > 0) f.boca = pc / (pc + pi);
      else if (h.camara.concluyente && typeof h.camara.rel_correcto === "number") f.boca = h.camara.rel_correcto;
    }
    if (h.confiable !== false && (h.errores || []).some((e) => e.objetivo !== false) && String(h.estado).startsWith("posible")) f.gop = "mal";
    por.set(w, f);
  }
  return [...por.values()];
}

const veredicto = (f) => {
  const votos = [f.audio ? (f.audio.es_correcto ? 1 : 0) : null, f.boca !== null ? (f.boca >= 0.5 ? 1 : 0) : null, f.gop === "mal" ? 0 : 1].filter((v) => v !== null);
  const malos = votos.filter((v) => v === 0).length;
  if (malos === 0) return ["Bien dicha", "ok"];
  if (malos === votos.length) return ["Posible error", "mal"];
  return ["Revisar (los modelos no coinciden)", "dud"];
};

export default function Informe({ hallazgos, resumido = false }) {
  const eventos = useMemo(() => armarEventos(hallazgos), [hallazgos]);
  const imp = useMemo(() => armarImportante(hallazgos, eventos), [hallazgos, eventos]);
  const porTipo = useMemo(() => ORDEN.map((t) => ({ t, lista: eventos.filter((e) => e.tipo === t) })), [eventos]);
  if (!hallazgos.length) return null;
  return (
    <section className="inf">
      <h3>Resumen para el profesional</h3>
      <p className="inf-aviso">Tamizaje orientativo: son <b>posibles</b> dificultades medidas por la herramienta, no un diagnóstico. Requieren revisión de un profesional.</p>

      <h4>Tipos de error encontrados</h4>
      <div className="inf-tipos">
        {porTipo.map(({ t, lista }) => (
          <div key={t} className={`inf-tipo ${lista.length ? "hay" : ""}`}>
            <div className="inf-num">{lista.length}</div>
            <div>
              <b>{TIPO_CLINICO[t]}</b>
              <small>{DEFINICION[t]}</small>
              {lista.length > 0 && <ul>{lista.slice(0, 3).map((e, i) => <li key={i}>{ejemplo(e)}</li>)}</ul>}
            </div>
          </div>
        ))}
      </div>

      {!resumido && (() => {
        const ws = palabrasConModelos(hallazgos);
        if (!ws.length) return null;
        return (
          <>
            <h4>Calificación con los modelos entrenados con sus datos</h4>
            <div className="inf-tabla-caja">
              <table className="inf-tabla">
                <thead><tr><th>Palabra</th><th>Audio (clasificador)</th><th>Boca (TCN + Conformer)</th><th>Labios (video)</th><th>Sonidos (wav2vec2)</th><th>Conclusión</th></tr></thead>
                <tbody>
                  {ws.map((f) => {
                    const [txt, cls] = veredicto(f);
                    return (
                      <tr key={f.palabra} className={cls}>
                        <td><b>{f.palabra}</b></td>
                        <td>{f.audio ? `${f.audio.es_correcto ? "correcta" : "incorrecta"} (${Math.round(f.audio.prob * 100)} %)${f.audio.generico ? " · genérico" : ""}` : "—"}</td>
                        <td>{f.boca !== null ? `${f.boca >= 0.5 ? "bien dicha" : "mal dicha"} (${Math.round((f.boca >= 0.5 ? f.boca : 1 - f.boca) * 100)} %)` : "—"}</td>
                        <td>{f.labios ? `apertura ${f.labios.apertura_max.toFixed(2)}, ancho ${f.labios.ancho_medio.toFixed(2)}` : "—"}</td>
                        <td>{f.gop === "mal" ? "posible error" : "sin error"}</td>
                        <td><b>{txt}</b></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="inf-nota">Cada modelo da su opinión; la conclusión es «posible error» solo si coinciden todos los que opinaron. Si no coinciden, un profesional debe revisar la palabra.</p>
          </>
        );
      })()}

      <h4>Sonidos evaluados</h4>
      <div className="inf-tabla-caja">
        <table className="inf-tabla">
          <thead><tr><th>Sonido</th><th>Resultado</th><th>Tipo de error</th><th>Palabras</th><th>Confianza</th></tr></thead>
          <tbody>
            {imp.problemas.map((s) => {
              const ev = eventos.filter((e) => e.fonema === s.fonema);
              const tipos = [...new Set(ev.map((e) => TIPO_CLINICO[e.tipo]))].join(", ");
              return (
                <tr key={s.fonema} className="mal">
                  <td><b>{s.nombre}</b></td>
                  <td>Posible dificultad ({s.errores} de {s.palabras})</td>
                  <td>{tipos}</td>
                  <td>{[...new Set(ev.map((e) => `«${e.palabra}»`))].join(" ")}</td>
                  <td>{confianza(s.palabras)} <small>({s.palabras} {s.palabras === 1 ? "palabra" : "palabras"})</small></td>
                </tr>
              );
            })}
            {imp.bien.map((n) => <tr key={n} className="bien"><td><b>{n}</b></td><td>Sin problema aparente</td><td>—</td><td>—</td><td>—</td></tr>)}
          </tbody>
        </table>
      </div>
      {imp.dudosas > 0 && <p className="inf-nota">{imp.dudosas} {imp.dudosas === 1 ? "palabra no se pudo" : "palabras no se pudieron"} medir bien (el reconocedor no las entendió) y no se cuentan.</p>}
    </section>
  );
}

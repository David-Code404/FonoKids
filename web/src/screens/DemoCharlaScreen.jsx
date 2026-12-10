import { useEffect, useState } from "react";
import { conversacionSiguiente, conversacionTurno, guardarConsentimiento, nuevaSesion } from "../evaluacionApi.js";
import { getServerUrl, predictVideo } from "../api.js";
import VistaFinal from "./VistaFinal.jsx";
import { Marco } from "./ConversacionScreen.jsx";

// Demostración de la CHARLA con respuestas simuladas: Foni hace las preguntas de verdad (el mismo planificador adaptativo de la app) y las respuestas del niño son
// frases con voz sintética (con errores plantados: «pedo» por perro, «ten» por tren, «pato» por plato, «gobo» por globo, «cocholate» por chocolate).
// Cada respuesta pasa por el servidor real y el informe sale con TODA la frase que dijo, palabra por palabra.
const RESPUESTAS = {
  c1: "tengo siete años y estoy en segundo grado", c2: "vivo con mi mamá y tengo un perro", q4: "el pedo", q5: "una cuchara", q6: "el sol", q7: "el ten", q8: "el pato",
  q9: "la rana", q10: "el gobo", q11: "la mariposa", q12: "el plátano", q13: "el cocholate", q14: "los ladrillos", q15: "la profesora",
};

// Para ver también el VIDEO: las últimas preguntas se contestan con grabaciones reales (audio y video de la misma toma) de las personas del proyecto.
const CLIPS = [
  { id: "gato", pregunta: "¡Última parte, con cámara! Es un animalito que dice miau y le gusta la leche. ¿Cuál es?", imagen: "🐱", fonema: "g" },
  { id: "blanco", pregunta: "¿De qué color es la leche? Dímelo mirando a la cámara.", imagen: "⬜", fonema: "l" },
  { id: "carro", pregunta: "Tiene cuatro ruedas, un volante y toca la bocina. ¿Qué es?", imagen: "🚗", fonema: "r" },
];

export default function DemoCharlaScreen() {
  const [estado, setEstado] = useState("Preparando la charla…");
  const [turnos, setTurnos] = useState([]);          // lo que se va viendo: pregunta de Foni + respuesta de la niña
  const [frases, setFrases] = useState([]);
  const [hallazgos, setHallazgos] = useState([]);
  const [listo, setListo] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let vivo = true;
    (async () => {
      try {
        const clave = `demo-charla-${Date.now()}`;
        await guardarConsentimiento(clave, "Demostración con datos sintéticos", true, null);
        const sesion = (await nuevaSesion(clave, null)).sesion_id;
        let hist = [{ id: "c0", fonema: null, hallo_palabra: true }];
        const fr = [], hs = [], vistos = [];
        for (let n = 0; n < 16 && vivo; n++) {
          const p = await conversacionSiguiente(hist, null, "Ana", null);
          if (p.fin || !RESPUESTAS[p.id]) break;
          setEstado(`Pregunta ${n + 1}: analizando lo que dijo la niña…`);
          const blob = await (await fetch(`/demo/charla/${p.id}.wav`)).blob();
          const r = await conversacionTurno(blob, { nombre: clave, sesionId: sesion, preguntaId: p.id, fonema: p.fonema || "", objetivos: p.objetivos });
          const errs = [...new Set((r.hallazgos || []).filter((h) => /^posible_(sustitucion|omision|distorsion|adicion|inversion)/.test(h.estado || "") && h.fonema).map((h) => h.fonema))];
          hist = [...hist, { id: p.id, fonema: p.fonema, hallo_palabra: r.hallo_palabra || false, dijo_no: false, menciono: r.menciono || [], con_error: errs.length > 0, error_en: errs }];
          hs.push(...(r.hallazgos || []));
          if (p.id !== "c0") fr.push({ pregunta: p.pregunta, texto: r.transcripcion, palabras: r.frase_palabras || [], perfil: p.id === "c1" || p.id === "c2", medio: blob, senales: r.senales || null, reintento: !!p.reintento });
          vistos.push({ imagen: p.imagen, pregunta: p.pregunta, texto: r.transcripcion, palabras: r.frase_palabras || [], total: p.total, n: n + 1, blob });
          if (vivo) setTurnos([...vistos]);
        }
        for (let k = 0; k < CLIPS.length && vivo; k++) {
          const c = CLIPS[k];
          setEstado(`Con video ${k + 1} de ${CLIPS.length}: analizando audio y boca de «${c.id}»…`);
          const audio = await (await fetch(`/demo/${c.id}.wav`)).blob();
          const video = await (await fetch(`/demo/${c.id}.webm`)).blob();
          const r = await conversacionTurno(audio, { nombre: clave, sesionId: sesion, preguntaId: `img_${c.id}`, fonema: c.fonema, objetivos: [{ palabra: c.id, fonema: c.fonema, posicion: "medial" }], video });
          const v = await predictVideo(getServerUrl(), video, c.id);
          const camara = v && v.valid ? { ...(v.en_modelo ? { prob_correcto: v.prob_correcto, prob_incorrecto: v.prob_incorrecto, clase: v.clase, prob: v.prob } : {}), labios: v.labios || null } : null;
          hs.push(...(r.hallazgos || []).map((h) => ({ ...h, camara, frase: h.frase || r.transcripcion })));
          const pal = (r.frase_palabras && r.frase_palabras.length) ? r.frase_palabras : [{ w: r.transcripcion || c.id, estado: "bien" }];
          fr.push({ pregunta: c.pregunta, texto: r.transcripcion, palabras: pal, perfil: false, medio: video, senales: r.senales || null, reintento: false });
          vistos.push({ imagen: c.imagen, pregunta: c.pregunta, texto: r.transcripcion, palabras: pal, n: vistos.length + 1, blob: video, esVideo: true });
          if (vivo) setTurnos([...vistos]);
        }
        if (!vivo) return;
        setFrases(fr); setHallazgos(hs); setListo(true);
      } catch (e) { if (vivo) setError(e.message || "No se pudo preparar la demostración."); }
    })();
    return () => { vivo = false; };
  }, []);

  return (
    <Marco paso={3}>
      <div className="conv-resultados conv-ancho">
        <h2>Demostración de la charla</h2>
        <p className="conv-aviso-demo">ℹ Respuestas simuladas con voz sintética: Foni pregunta de verdad (el test se adapta a los errores) y cada respuesta se analiza con el servidor. Las últimas preguntas se contestan con <b>grabaciones reales con video</b> (adultos del proyecto) para ver también la boca.</p>
        {error && <p className="conv-error">{error}</p>}
        <div className="dc-charla">
          {turnos.map((t, i) => (
            <div key={i} className="dc-turno">
              <div className="dc-foni"><span className="dc-av">🦉</span><div><b>Foni</b> <small>pregunta {t.n}{t.total ? ` de ${t.total}` : ""}</small><p>{t.pregunta}</p>{t.imagen && <span className="dc-img">{t.imagen}</span>}</div></div>
              <div className="dc-nina"><div><b>{t.esVideo ? "Persona del proyecto (con video)" : "Niña (simulada)"}</b><p>{t.palabras?.length ? t.palabras.map((x, k) => <span key={k} className={`pal ${x.estado}`}>{x.w} </span>) : `«${t.texto}»`}</p>{t.esVideo ? <video controls preload="metadata" playsInline src={URL.createObjectURL(t.blob)} style={{ width: 260, borderRadius: 10 }} /> : <audio controls preload="none" src={URL.createObjectURL(t.blob)} />}</div><span className="dc-av">👧</span></div>
            </div>
          ))}
        </div>
        {!listo && !error && <p className="conv-centro">{estado}</p>}
        {listo && <><h3 className="dc-tit">Informe de toda la charla</h3><div className="informe-hoja"><VistaFinal hallazgos={hallazgos} archivo={null} duracion={null} respuestas={[]} nombre="Ana" frases={frases} /></div></>}
      </div>
    </Marco>
  );
}

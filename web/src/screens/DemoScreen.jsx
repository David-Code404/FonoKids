import { useEffect, useState } from "react";
import { conversacionTurno, guardarConsentimiento, nuevaSesion } from "../evaluacionApi.js";
import { getServerUrl, predictVideo } from "../api.js";
import VistaFinal from "./VistaFinal.jsx";
import { Marco } from "./ConversacionScreen.jsx";

// Demostración con GRABACIONES REALES del proyecto (la persona dice cada palabra frente a la cámara: el audio y el video de cada fila son de la misma grabación).
// Cada respuesta pasa por el servidor real: análisis de audio (wav2vec2, clasificador entrenado) y de video (labios con HRNet/FAN y TCN + Conformer).
// Ojo: son personas adultas del proyecto, no niños; sirve para probar el sistema, no para evaluar a un niño.
const ITEMS = [
  { palabra: "gato", imagen: "🐱", fonema: "g", audio: "gato.wav", video: "gato.webm", nota: "dicho por la persona de la grabación" },
  { palabra: "perro", imagen: "🐶", fonema: "r", audio: "perro.wav", video: "perro.webm", nota: "dicho por la persona de la grabación" },
  { palabra: "blanco", imagen: "⬜", fonema: "l", audio: "blanco.wav", video: "blanco.webm", nota: "dicho por la persona de la grabación" },
  { palabra: "carro", imagen: "🚗", fonema: "r", audio: "carro.wav", video: "carro.webm", nota: "dicho por la persona de la grabación" },
  { palabra: "sopa", imagen: "🍲", fonema: "s", audio: "sopa.wav", video: null, nota: "dicho «opa» (solo audio guardado)" },
  { palabra: "globo", imagen: "🎈", fonema: "l", audio: "globo.wav", video: null, nota: "dicho «gobo» (solo audio guardado)" },
];

export default function DemoScreen() {
  const [estado, setEstado] = useState("Preparando…");
  const [listo, setListo] = useState(false);
  const [hallazgos, setHallazgos] = useState([]);
  const [respuestas, setRespuestas] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    let vivo = true;
    (async () => {
      try {
        // Si ya está calculado (scripts/generar_demo.py), se abre al instante; si no, se calcula en vivo con el servidor.
        try {
          const pre = await fetch("/demo/resultado.json", { cache: "no-store" });
          if (pre.ok) {
            const j = await pre.json();
            const hs0 = j.items.flatMap((x) => x.hallazgos), rs0 = [];
            for (const it of ITEMS) {
              rs0.push({ palabra: it.palabra, imagen: it.imagen, audio: await (await fetch(`/demo/${it.audio}`)).blob(), video: it.video ? await (await fetch(`/demo/${it.video}`)).blob() : null });
            }
            if (vivo) { setHallazgos(hs0); setRespuestas(rs0); setListo(true); }
            return;
          }
        } catch { /* sin resultado guardado: se calcula en vivo */ }
        const clave = `demo-${Date.now()}`;
        await guardarConsentimiento(clave, "Demostración con datos sintéticos", true, null);
        const sesion = (await nuevaSesion(clave, null)).sesion_id;
        const hs = [], rs = [];
        for (let i = 0; i < ITEMS.length; i++) {
          const it = ITEMS[i];
          if (!vivo) return;
          setEstado(`Analizando «${it.palabra}» (${i + 1} de ${ITEMS.length}) — audio y video…`);
          const audio = await (await fetch(`/demo/${it.audio}`)).blob();
          const video = it.video ? await (await fetch(`/demo/${it.video}`)).blob() : null;
          const r = await conversacionTurno(audio, { nombre: clave, sesionId: sesion, preguntaId: `img_${it.palabra}`, fonema: it.fonema, objetivos: [{ palabra: it.palabra, fonema: it.fonema, posicion: "medial" }] });
          const base = it.palabra.normalize("NFD").replace(/[̀-ͯ]/g, "");
          const v = video ? await predictVideo(getServerUrl(), video, base) : null;
          const camara = v && v.valid ? { ...(v.en_modelo ? { prob_correcto: v.prob_correcto, prob_incorrecto: v.prob_incorrecto, clase: v.clase, prob: v.prob } : {}), labios: v.labios || null } : null;
          for (const h of r.hallazgos || []) hs.push({ ...h, camara: h.via === "conversacion" ? null : camara });
          rs.push({ palabra: it.palabra, imagen: it.imagen, audio, video });
        }
        if (!vivo) return;
        setHallazgos(hs); setRespuestas(rs); setListo(true);
      } catch (e) { if (vivo) setError(e.message || "No se pudo preparar la demostración."); }
    })();
    return () => { vivo = false; };
  }, []);

  return (
    <Marco paso={3}>
      <div className="conv-resultados conv-ancho">
        <h2>Demostración con datos sintéticos</h2>
        <p className="conv-sub">Grabaciones reales del proyecto: en las 4 primeras filas el audio y el video son de la misma toma; en las 2 últimas solo se guardó el audio (la persona dijo «opa» y «gobo» a propósito).</p>
        <p className="conv-aviso-demo">ℹ Son grabaciones de adultos del proyecto (no de niños): sirven para ver cómo funciona el informe.</p>
        {error && <p className="conv-error">{error}</p>}
        {!listo && !error && <p className="conv-centro">{estado}</p>}
        {listo && <div className="informe-hoja"><VistaFinal hallazgos={hallazgos} archivo={null} duracion={null} respuestas={respuestas} /></div>}
      </div>
    </Marco>
  );
}

import { useEffect, useMemo, useRef, useState } from "react";
import { armarEventos } from "../resultados.js";

// Informe tipo «análisis de pronunciación»: tres medidas en círculos, la frase con cada palabra coloreada (verde = bien, rojo = error,
// gris = no se pudo medir) y, si hay archivo, la onda y el espectrograma con cada palabra marcada en su momento. Todo sale de lo medido.

export function armarPalabras(hallazgos = []) {
  const mal = new Set(armarEventos(hallazgos).map((e) => `${e.palabra}|${e.t}`));
  const mapa = new Map();
  for (const h of hallazgos) {
    const t = typeof h.t_inicio === "number" ? h.t_inicio : null;
    const k = `${h.palabra}|${t}`;
    const p = mapa.get(k) || { palabra: h.palabra, t, tFin: typeof h.t_fin === "number" ? h.t_fin : null, confiable: h.confiable !== false, sonidos: 0, ok: 0 };
    p.sonidos += 1;
    if (h.estado === "correcta") p.ok += 1;
    mapa.set(k, p);
  }
  const lista = [...mapa.values()].map((p) => ({ ...p, estado: !p.confiable ? "dudosa" : mal.has(`${p.palabra}|${p.t}`) ? "mal" : "bien" }));
  return lista.sort((a, b) => (a.t ?? 1e9) - (b.t ?? 1e9));
}

export function armarMedidas(palabras) {
  const medidas = palabras.filter((p) => p.estado !== "dudosa");
  const bien = medidas.filter((p) => p.estado === "bien").length;
  const sonidos = medidas.reduce((a, p) => a + p.sonidos, 0), sonidosOk = medidas.reduce((a, p) => a + p.ok, 0);
  const pct = (a, b) => (b ? Math.round((100 * a) / b) : null);
  return [
    { nombre: "Palabras bien dichas", valor: pct(bien, medidas.length), ayuda: "De las palabras que se pudieron medir" },
    { nombre: "Palabras medidas", valor: pct(medidas.length, palabras.length), ayuda: "Las demás no se entendieron y no cuentan como error" },
    { nombre: "Sonidos correctos", valor: pct(sonidosOk, sonidos), ayuda: "De los sonidos vigilados (r, s, l, p…)" },
  ];
}

function Anillo({ nombre, valor, ayuda }) {
  const r = 34, c = 2 * Math.PI * r, v = valor ?? 0;
  const color = valor === null ? "#6b7886" : valor >= 80 ? "#43c47a" : valor >= 60 ? "#e0b341" : "#ef5350";
  return (
    <div className="fm-anillo" title={ayuda}>
      <svg viewBox="0 0 80 80" width="84" height="84">
        <circle cx="40" cy="40" r={r} fill="none" stroke="#2a3644" strokeWidth="7" />
        <circle cx="40" cy="40" r={r} fill="none" stroke={color} strokeWidth="7" strokeLinecap="round" strokeDasharray={`${(c * v) / 100} ${c}`} transform="rotate(-90 40 40)" />
        <text x="40" y="46" textAnchor="middle" fontSize="20" fontWeight="700" fill="currentColor">{valor === null ? "—" : valor}</text>
      </svg>
      <span>{nombre}</span>
    </div>
  );
}

// Onda y espectrograma del audio del archivo, calculados en el navegador (si no puede abrir el audio, simplemente no se muestran).
export function useAudio(archivo) {
  const [datos, setDatos] = useState(null);
  useEffect(() => {
    let vivo = true;
    setDatos(null);
    if (!archivo) return undefined;
    (async () => {
      try {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        const ctx = new Ctx();
        const buf = await ctx.decodeAudioData(await archivo.arrayBuffer());
        ctx.close?.();
        const x = buf.getChannelData(0), sr = buf.sampleRate;
        // onda: mínimo y máximo por columna
        const COLS = 900, paso = Math.max(1, Math.floor(x.length / COLS));
        const onda = new Float32Array(COLS * 2);
        for (let c = 0; c < COLS; c++) {
          let mn = 1, mx = -1;
          for (let i = c * paso; i < Math.min(x.length, (c + 1) * paso); i += 4) { if (x[i] < mn) mn = x[i]; if (x[i] > mx) mx = x[i]; }
          onda[2 * c] = mn; onda[2 * c + 1] = mx;
        }
        // espectrograma: FFT de 512 por columna, hasta 5 kHz
        const N = 512, BINS = Math.min(N / 2, Math.floor((5000 / sr) * N)), esp = new Float32Array(COLS * BINS);
        const re = new Float32Array(N), im = new Float32Array(N), ven = Float32Array.from({ length: N }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (N - 1)));
        let maximo = 1e-9;
        for (let c = 0; c < COLS; c++) {
          const ini = Math.floor(((c + 0.5) / COLS) * x.length) - N / 2;
          for (let i = 0; i < N; i++) { re[i] = (x[ini + i] || 0) * ven[i]; im[i] = 0; }
          fft(re, im);
          for (let b = 0; b < BINS; b++) { const m = Math.log1p(40 * Math.hypot(re[b], im[b])); esp[c * BINS + b] = m; if (m > maximo) maximo = m; }
        }
        for (let i = 0; i < esp.length; i++) esp[i] /= maximo;
        // fuerza (dB) y altura de la voz (Hz) en cada columna: para comparar la entonación con la grabación de referencia
        const dec = Math.max(1, Math.floor(sr / 8000)), sre = sr / dec, win = Math.round(0.04 * sre);
        const lmin = Math.floor(sre / 500), lmax = Math.min(win - 1, Math.floor(sre / 70));
        const inten = new Float32Array(COLS), f0 = new Float32Array(COLS);
        let rmax = 1e-9;
        const rmsC = new Float32Array(COLS);
        for (let c = 0; c < COLS; c++) {
          const ini = Math.floor(((c + 0.5) / COLS) * x.length) - Math.round((win * dec) / 2);
          let e = 0, n = 0;
          for (let i = 0; i < win * dec; i += dec) { const v = x[ini + i] || 0; e += v * v; n++; }
          rmsC[c] = Math.sqrt(e / Math.max(1, n));
          if (rmsC[c] > rmax) rmax = rmsC[c];
        }
        for (let c = 0; c < COLS; c++) {
          inten[c] = Math.max(-60, 20 * Math.log10((rmsC[c] + 1e-9) / rmax));
          if (rmsC[c] < rmax * 0.08) continue;
          const ini = Math.floor(((c + 0.5) / COLS) * x.length) - Math.round((win * dec) / 2);
          const seg = new Float32Array(win);
          for (let i = 0; i < win; i++) seg[i] = x[ini + i * dec] || 0;
          let e0 = 0;
          for (let i = 0; i < win; i++) e0 += seg[i] * seg[i];
          let mejor = 0, lag = 0;
          for (let l = lmin; l <= lmax; l++) {
            let r = 0;
            for (let i = 0; i + l < win; i++) r += seg[i] * seg[i + l];
            if (r / (e0 + 1e-12) > mejor) { mejor = r / (e0 + 1e-12); lag = l; }
          }
          if (mejor > 0.45 && lag > 0) f0[c] = sre / lag;
        }
        if (vivo) setDatos({ onda, esp, COLS, BINS, dur: buf.duration, inten, f0 });
      } catch { if (vivo) setDatos(null); }
    })();
    return () => { vivo = false; };
  }, [archivo]);
  return datos;
}

function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = (-2 * Math.PI) / len, wr = Math.cos(ang), wi = Math.sin(ang);
    for (let i = 0; i < n; i += len) {
      let cr = 1, ci = 0;
      for (let k = 0; k < len / 2; k++) {
        const a = i + k, b = i + k + len / 2, tr = re[b] * cr - im[b] * ci, ti = re[b] * ci + im[b] * cr;
        re[b] = re[a] - tr; im[b] = im[a] - ti; re[a] += tr; im[a] += ti;
        const nr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = nr;
      }
    }
  }
}

const COLOR = { bien: "#2e9e63", mal: "#d6453f", dudosa: "#6b7886" };

function OndaEspectro({ datos, palabras, medio, alTocar }) {
  const lienzo = useRef(null);
  const [t, setT] = useState(0);
  useEffect(() => {
    const m = medio?.current;
    if (!m) return undefined;
    const f = () => setT(m.currentTime || 0);
    m.addEventListener("timeupdate", f);
    return () => m.removeEventListener("timeupdate", f);
  }, [medio, datos]);
  useEffect(() => {
    const cv = lienzo.current;
    if (!cv || !datos) return;
    const W = cv.width, H = cv.height, mitad = Math.floor(H * 0.45), g = cv.getContext("2d");
    g.fillStyle = "#16202b"; g.fillRect(0, 0, W, H);
    g.fillStyle = "#2c3e50"; g.fillRect(0, 0, W, mitad);
    g.strokeStyle = "#7fd1c7"; g.beginPath();
    for (let c = 0; c < datos.COLS; c++) {
      const x = (c / datos.COLS) * W;
      g.moveTo(x, mitad / 2 - datos.onda[2 * c + 1] * (mitad / 2));
      g.lineTo(x, mitad / 2 - datos.onda[2 * c] * (mitad / 2));
    }
    g.stroke();
    const alto = H - mitad - 2, cw = W / datos.COLS + 0.6;
    for (let c = 0; c < datos.COLS; c++) {
      for (let b = 0; b < datos.BINS; b++) {
        const v = datos.esp[c * datos.BINS + b];
        if (v < 0.12) continue;
        const k = Math.round(255 - Math.min(1, v * 1.15) * 235);
        g.fillStyle = `rgb(${k},${k},${k})`;
        g.fillRect((c / datos.COLS) * W, H - ((b + 1) / datos.BINS) * alto, cw, alto / datos.BINS + 0.6);
      }
    }
    g.fillStyle = "#f4f6f8"; g.fillRect(0, mitad, W, 0); // (el espectro se dibuja sobre blanco abajo)
  }, [datos]);
  if (!datos) return null;
  const dur = datos.dur || 1;
  return (
    <div className="fm-onda">
      <div className="fm-lienzo">
        <canvas ref={lienzo} width="900" height="260" />
        {palabras.filter((p) => p.t !== null).map((p, i) => (
          <button key={i} className={`fm-marca ${p.estado}`} style={{ left: `${(p.t / dur) * 100}%`, width: `${Math.max(1.2, (((p.tFin ?? p.t + 0.3) - p.t) / dur) * 100)}%`, background: COLOR[p.estado] }}
            onClick={() => alTocar(p)} title={`${p.palabra} · ${p.t.toFixed(1)} s`}>{p.palabra}</button>
        ))}
        <i className="fm-cabeza" style={{ left: `${Math.min(100, (t / dur) * 100)}%` }} />
      </div>
      <small>Arriba la onda de la voz; abajo el espectrograma (zonas oscuras = más energía). Cada recuadro de color es una palabra analizada; tócalo para escucharla.</small>
    </div>
  );
}

export default function Forma({ hallazgos, archivo, medio, alIr }) {
  const palabras = useMemo(() => armarPalabras(hallazgos), [hallazgos]);
  const medidas = useMemo(() => armarMedidas(palabras), [palabras]);
  const datos = useAudio(archivo);
  if (!palabras.length) return null;
  return (
    <section className="fm">
      <h3>Informe de pronunciación</h3>
      <div className="fm-anillos">{medidas.map((m) => <Anillo key={m.nombre} {...m} />)}</div>
      <h4>Palabras analizadas</h4>
      <p className="fm-palabras">
        {palabras.map((p, i) => (
          <span key={i} className={`fm-pal ${p.estado}`} title={p.estado === "mal" ? "Posible error" : p.estado === "dudosa" ? "No se pudo medir" : "Bien"}>{p.palabra}</span>
        ))}
      </p>
      <p className="fm-leyenda"><b className="v">Verde</b> bien · <b className="r">Rojo</b> posible error · <b className="g">Gris</b> no se pudo medir</p>
      <OndaEspectro datos={datos} palabras={palabras} medio={medio} alTocar={(p) => alIr({ t: p.t }, null)} />
    </section>
  );
}

// Gráficas del sonido: onda y espectrograma del tramo de una palabra, y alineación «debía sonar» / «sonó» sonido por sonido.
let _ctx = null;

// Decodifica bytes de audio (de un audio o video) a una señal mono. Devuelve {datos: Float32Array, sr} o null si el navegador no puede.
export async function decodificarBytes(bytes) {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC || !bytes) return null;
    _ctx = _ctx || new AC();
    const buf = await _ctx.decodeAudioData(bytes);
    const n = buf.length, canales = buf.numberOfChannels, mono = new Float32Array(n);
    for (let c = 0; c < canales; c++) { const d = buf.getChannelData(c); for (let i = 0; i < n; i++) mono[i] += d[i] / canales; }
    return { datos: mono, sr: buf.sampleRate };
  } catch { return null; }
}

export async function decodificar(archivo) { return archivo ? decodificarBytes(await archivo.arrayBuffer()) : null; }

// Tramo [t0, t1] (segundos) de la señal.
export function tramo(onda, t0, t1) {
  const a = Math.max(0, Math.floor(t0 * onda.sr)), b = Math.min(onda.datos.length, Math.ceil(t1 * onda.sr));
  return onda.datos.subarray(a, Math.max(a + 1, b));
}

// Máximo y mínimo por columna, para dibujar la onda.
export function picos(x, cols) {
  const out = [], paso = Math.max(1, Math.floor(x.length / cols));
  for (let c = 0; c < cols; c++) {
    let mx = -1, mn = 1;
    for (let i = c * paso, f = Math.min(x.length, i + paso); i < f; i++) { if (x[i] > mx) mx = x[i]; if (x[i] < mn) mn = x[i]; }
    out.push(mx < mn ? [0, 0] : [mn, mx]);
  }
  return out;
}

// FFT (potencia de 2) en el lugar.
function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = -2 * Math.PI / len, wr = Math.cos(ang), wi = Math.sin(ang);
    for (let i = 0; i < n; i += len) {
      let cr = 1, ci = 0;
      for (let k = 0; k < len / 2; k++) {
        const a = i + k, b = a + len / 2, tr = re[b] * cr - im[b] * ci, ti = re[b] * ci + im[b] * cr;
        re[b] = re[a] - tr; im[b] = im[a] - ti; re[a] += tr; im[a] += ti;
        const nr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = nr;
      }
    }
  }
}

// Espectrograma: matriz [columna][frecuencia] normalizada 0-1 (hasta 5 kHz, donde están las consonantes y vocales importantes).
export function espectrograma(x, sr, cols, bins = 48) {
  const N = 512, re = new Float32Array(N), im = new Float32Array(N), ventana = new Float32Array(N);
  for (let i = 0; i < N; i++) ventana[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (N - 1));
  const kMax = Math.min(N / 2, Math.floor((5000 / sr) * N)), salto = Math.max(1, Math.floor((x.length - N) / Math.max(1, cols - 1)));
  const m = []; let mx = -1e9;
  for (let c = 0; c < cols; c++) {
    const ini = Math.min(Math.max(0, x.length - N), c * salto);
    for (let i = 0; i < N; i++) { re[i] = (x[ini + i] || 0) * ventana[i]; im[i] = 0; }
    fft(re, im);
    const col = new Float32Array(bins);
    for (let b = 0; b < bins; b++) {
      const k0 = Math.floor((b * kMax) / bins), k1 = Math.max(k0 + 1, Math.floor(((b + 1) * kMax) / bins));
      let s = 0; for (let k = k0; k < k1; k++) s += re[k] * re[k] + im[k] * im[k];
      col[b] = 10 * Math.log10(s / (k1 - k0) + 1e-10); if (col[b] > mx) mx = col[b];
    }
    m.push(col);
  }
  return m.map((col) => col.map((v) => Math.max(0, Math.min(1, (v - (mx - 60)) / 60))));
}

const limpio = (s) => String(s || "").replace(/[ːˑ̩̯̪̥̃]/g, "").replace(/[0-9]/g, "");

// Alinea los sonidos que debían decirse con los que se oyeron. Devuelve columnas {esp, oyo, estado: ok|cambio|falta|sobra}.
export function alinear(esperado, oido) {
  const a = esperado.map(limpio), b = oido.map(limpio), n = a.length, m = b.length;
  const D = Array.from({ length: n + 1 }, (_, i) => Array.from({ length: m + 1 }, (_, j) => (i === 0 ? j : j === 0 ? i : 0)));
  for (let i = 1; i <= n; i++) for (let j = 1; j <= m; j++) D[i][j] = Math.min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
  const cols = []; let i = n, j = m;
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && D[i][j] === D[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)) { cols.push({ esp: esperado[i - 1], oyo: oido[j - 1], estado: a[i - 1] === b[j - 1] ? "ok" : "cambio", ie: i - 1 }); i--; j--; }
    else if (i > 0 && D[i][j] === D[i - 1][j] + 1) { cols.push({ esp: esperado[i - 1], oyo: null, estado: "falta", ie: i - 1 }); i--; }
    else { cols.push({ esp: null, oyo: oido[j - 1], estado: "sobra", ie: null }); j--; }
  }
  return cols.reverse();
}

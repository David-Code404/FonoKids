// Saca del video el ROSTRO del niño en los momentos que se piden (un recorte cuadrado alrededor de la cara).
// Se usa el MISMO <video> que ve la persona (abrir un segundo video del mismo archivo hace que algunos navegadores dejen el principal en negro).
// Se muestra el cuadro completo del video en ese momento (no se usa ningún detector de cara en el navegador).
const LADO = 360;

function irA(video, t) {
  return new Promise((ok) => {
    const fin = () => { video.removeEventListener("seeked", fin); ok(); };
    video.addEventListener("seeked", fin);
    const tope = Number.isFinite(video.duration) ? video.duration - 0.05 : t;
    video.currentTime = Math.min(Math.max(0, t), tope);
    setTimeout(fin, 1500);                 // por si el navegador no avisa «seeked»
  });
}

function recortar(canvas, r) {
  const o = document.createElement("canvas");
  o.width = LADO; o.height = Math.round(LADO * (r.h / r.w));
  o.getContext("2d").drawImage(canvas, r.x, r.y, r.w, r.h, 0, 0, o.width, o.height);
  return o.toDataURL("image/jpeg", 0.82);
}

/// `video`: el elemento <video> que ya está en pantalla (cargado); `tiempos`: segundos (o null). Devuelve una lista de imágenes (dataURL o null)
/// y avisa en cada avance. Al terminar el video vuelve al segundo donde estaba.
export async function capturarRostros(video, tiempos, alAvanzar = null, cancelado = () => false) {
  const v = video;
  const antes = v.currentTime || 0;
  const estabaPausado = v.paused;
  const cuadros = [];
  const imagenes = [];
  try {
    // Los cuadros completos.
    for (const t of tiempos) {
      if (cancelado()) return imagenes;
      if (t === null || t === undefined) { cuadros.push(null); imagenes.push(null); continue; }
      try {
        await irA(v, t);
        const c = document.createElement("canvas");
        c.width = v.videoWidth; c.height = v.videoHeight;
        c.getContext("2d").drawImage(v, 0, 0);
        cuadros.push(c);
        imagenes.push(recortar(c, { x: 0, y: 0, w: c.width, h: c.height }));
      } catch { cuadros.push(null); imagenes.push(null); }
      if (alAvanzar) alAvanzar([...imagenes]);
    }
  } finally {
    try { v.currentTime = antes; if (!estabaPausado) v.play().catch(() => {}); } catch { /* nada */ }
  }
  return imagenes;
}

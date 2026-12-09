"""Figuras actuales para Lectura_Labial.docx: pipeline (2 planas) y metricas.
Salida: PNG en la carpeta indicada (por defecto scripts/_tmp/doc/ll_nuevas)."""
import sys, textwrap
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon

OUT = sys.argv[1] if len(sys.argv) > 1 else "scripts/_tmp/doc/ll_nuevas"
import os
os.makedirs(OUT, exist_ok=True)

W, H = 1000, 1287  # misma proporcion que las figuras originales (1725 x 2220)


def lienzo():
    fig = plt.figure(figsize=(8.625, 11.1), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W); ax.set_ylim(H, 0); ax.axis("off")
    return fig, ax


def titulo(ax, t, s):
    ax.text(W / 2, 32, t, ha="center", va="center", fontsize=15, fontweight="bold", color="#1b1b3a")
    ax.text(W / 2, 62, s, ha="center", va="center", fontsize=10.5, color="#555555")


def zona(ax, x, y, w, h, etiqueta, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=10", fill=False, ec=color, lw=1.6, ls="--"))
    ax.text(x + w / 2, y - 22, etiqueta, ha="center", va="center", fontsize=11, fontweight="bold", color="white",
            bbox=dict(boxstyle="round,pad=0.4", fc=color, ec=color))


def caja(ax, x, y, w, h, tit, cuerpo, fc, ec, modelo=None, ancho=34, num=None):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=9", fc=fc, ec=ec, lw=2))
    ty = y + 24
    if num is not None:
        ax.text(x + 22, ty, str(num), ha="center", va="center", fontsize=9, color="white", fontweight="bold",
                bbox=dict(boxstyle="circle,pad=0.3", fc=ec, ec=ec))
        ax.text(x + 44, ty, tit, ha="left", va="center", fontsize=11, fontweight="bold", color="#1b1b1b")
    else:
        ax.text(x + 14, ty, tit, ha="left", va="center", fontsize=11, fontweight="bold", color="#1b1b1b")
    ty += 24
    if modelo:
        ax.text(x + 14, ty, modelo, ha="left", va="center", fontsize=9.2, fontweight="bold", color=ec,
                bbox=dict(boxstyle="square,pad=0.25", fc="white", ec=ec, lw=1))
        ty += 26
    ax.text(x + 14, ty, textwrap.fill(cuerpo, int(ancho*0.86)), ha="left", va="top", fontsize=10.2, color="#222222", linespacing=1.35)


def flecha(ax, x0, y0, x1, y1, color="#333333"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="-|>", color=color, lw=1.8, shrinkA=0, shrinkB=0))


def pie(ax, texto, color="#1d1d3b"):
    ax.add_patch(FancyBboxPatch((8, H - 80), W - 16, 62, boxstyle="round,pad=0,rounding_size=10", fc=color, ec=color))
    ax.text(W / 2, H - 49, textwrap.fill(texto, 105), ha="center", va="center", fontsize=9.6, color="white", fontweight="bold")


def rombo(ax, cx, cy, w, h, texto, fc="#fdebd3", ec="#d9822b"):
    ax.add_patch(Polygon([(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)], closed=True, fc=fc, ec=ec, lw=2))
    ax.text(cx, cy, texto, ha="center", va="center", fontsize=9.3, fontweight="bold", color="#1b1b1b", linespacing=1.3)


# ---------------------------------------------------------------- plana 1
fig, ax = lienzo()
titulo(ax, "Pipeline de evaluación de la pronunciación — FonoKids (1/2)", "De la grabación a las opiniones de los modelos")
zona(ax, 6, 150, 235, 930, "A — Entrada", "#c0392b")
zona(ax, 272, 150, 350, 930, "B — Preprocesamiento", "#2c6fbb")
zona(ax, 652, 150, 342, 930, "C — Modelos", "#6f4fb0")
caja(ax, 20, 185, 206, 180, "Palabra", "El niño elige una de las 6 imágenes (conversación con Foni) o se sube un audio o video.", "#fbe0dc", "#c0392b", num=1, ancho=24)
caja(ax, 20, 410, 206, 195, "Grabación", "Video (WebM) y audio a 16 kHz. En un archivo subido, la voz se parte en palabras con un detector de voz.", "#fbe0dc", "#c0392b", num=2, ancho=24)
ax.text(447, 200, "RAMA DE VIDEO", ha="center", fontsize=9.5, fontweight="bold", color="#2c6fbb")
caja(ax, 290, 220, 314, 150, "Puntos de la cara", "Detecta 68 puntos (boca, mandíbula, mejillas, ojos) en cada fotograma.", "#e1eefb", "#2c6fbb", "Modelo: HRNet / FAN", num=3, ancho=36)
caja(ax, 290, 410, 314, 120, "Limpieza", "Se interpolan los puntos perdidos, se suaviza y se normaliza con los ojos.", "#e1eefb", "#2c6fbb", num=4, ancho=36)
caja(ax, 290, 570, 314, 120, "Secuencia", "408 valores por fotograma, en secuencias de 60 fotogramas.", "#e1eefb", "#2c6fbb", num=5, ancho=36)
ax.text(447, 735, "RAMA DE AUDIO", ha="center", fontsize=9.5, fontweight="bold", color="#2d8a5a")
caja(ax, 290, 760, 314, 215, "Audio y palabra pedida", "Audio mono a 16 kHz. Whisper transcribe (texto y confianza) y Silero VAD marca la voz. La palabra pedida pasa a sus fonemas esperados (reglas del español).", "#e0f2e8", "#2d8a5a", "Modelos: Whisper + Silero VAD", num=6, ancho=36)
caja(ax, 666, 185, 314, 215, "Opinión de la boca", "Reconoce la palabra por el movimiento de toda la cara. 54 clases; Top-1 de validación 89,7 %.", "#e9e4f6", "#6f4fb0", "Modelo: TCN + Conformer", num=7, ancho=36)
caja(ax, 666, 450, 314, 255, "Sonidos y puntaje GOP", "Convierte la voz en fonemas sin saber la palabra, los alinea con los esperados y puntúa cada sonido (GOP). Funciona con cualquier palabra.", "#e9e4f6", "#6f4fb0", "Modelo: wav2vec 2.0 (xlsr-53)", num=8, ancho=36)
caja(ax, 666, 755, 314, 220, "Clasificador de audio", "Opinión entrenada sobre el audio: 58 clases; acierto de validación 97,4 %.", "#e9e4f6", "#6f4fb0", "Modelo: clasificador entrenado", num=9, ancho=36)
flecha(ax, 123, 365, 123, 410, "#c0392b")
flecha(ax, 226, 507, 262, 507, "#c0392b"); ax.plot([262, 262], [295, 870], color="#c0392b", lw=1.8)
flecha(ax, 262, 295, 290, 295, "#c0392b"); flecha(ax, 262, 870, 290, 870, "#c0392b")
flecha(ax, 447, 370, 447, 410, "#2c6fbb"); flecha(ax, 447, 530, 447, 570, "#2c6fbb")
flecha(ax, 604, 630, 666, 300, "#2c6fbb")
flecha(ax, 604, 870, 666, 560, "#2d8a5a")
flecha(ax, 823, 705, 823, 755, "#6f4fb0")
pie(ax, "Resultado: una opinión de la boca (probabilidad por clase), los sonidos con su puntaje GOP y una opinión del audio. Sigue en la plana siguiente.")
fig.savefig(os.path.join(OUT, "pipeline1.png")); plt.close(fig)

# ---------------------------------------------------------------- plana 2
fig, ax = lienzo()
titulo(ax, "Pipeline de evaluación de la pronunciación — FonoKids (2/2)", "De las opiniones al informe")
zona(ax, 6, 150, 640, 930, "D — Decisión por reglas", "#d9822b")
zona(ax, 676, 150, 318, 930, "E — Salidas", "#2d8a5a")
caja(ax, 20, 185, 612, 120, "Entradas", "Texto reconocido (Whisper), puntaje GOP por sonido, opinión del clasificador de audio y opinión de la boca.", "#e9e4f6", "#6f4fb0", ancho=80)
caja(ax, 20, 340, 612, 170, "Tipo de error", "Por cada sonido vigilado se decide: sustitución, omisión, distorsión o adición. Se marca «a revisar» si el GOP cae bajo −4,25 (umbral calibrado con niños del dataset de Mendeley).", "#fdebd3", "#d9822b", ancho=78)
caja(ax, 20, 550, 612, 190, "Fusión de opiniones y juez final", "Si Whisper entendió exactamente la palabra y el GOP es al menos −2,5, o si el clasificador de audio tiene al menos 0,8, se acepta la palabra y se bajan las falsas alarmas. Si hay duda, un juez final (regresión logística sobre GOP, distancia y clasificador) decide. Nunca anula una sustitución ni una adición.", "#fdebd3", "#d9822b", ancho=78)
caja(ax, 20, 780, 612, 140, "Confianza y palabras sin modelo propio", "Alta, Media o Baja según cuántas fuentes coinciden. Si la palabra no tiene modelo propio, se añade una opinión informativa de un clasificador entrenado con niños (Mendeley).", "#fdebd3", "#d9822b", ancho=78)
caja(ax, 690, 185, 290, 330, "Tablero del informe", "Cinco pestañas: Resumen, Palabras, Fonemas, Errores y Cómo mejorar. Cada palabra tiene un botón con la gráfica del sonido (onda, espectrograma y sonidos separados por la IA) frente a la voz de referencia.", "#e0f2e8", "#2d8a5a", ancho=30)
caja(ax, 690, 565, 290, 250, "Se guarda el avance", "Cada intento queda en MySQL, con un test previo, una prueba intermedia y una final por sonido. Si no mejora, se recomienda ir a un profesional.", "#e9e4f6", "#6f4fb0", ancho=30)
for y in (305, 510, 740):
    flecha(ax, 326, y, 326, y + 40)
flecha(ax, 632, 425, 690, 300, "#d9822b")
flecha(ax, 835, 515, 835, 565, "#2d8a5a")
pie(ax, "Los resultados son orientativos: la herramienta apoya la práctica y no reemplaza al fonoaudiólogo ni da un diagnóstico.")
fig.savefig(os.path.join(OUT, "pipeline2.png")); plt.close(fig)

# ---------------------------------------------------------------- metricas
import math
def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - m, c + m

fig, (a1, a2, a3) = plt.subplots(1, 3, figsize=(7.2, 4.0), dpi=200, gridspec_kw={"width_ratios": [3, 1, 2.2]})
n = 2178
datos = [("Top-1\n(clase exacta)", 89.67), ("Top-3", 99.17), ("Correcto vs.\nincorrecto", 90.36)]
for i, (et, v) in enumerate(datos):
    lo, hi = wilson(round(v / 100 * n), n)
    a1.bar(i, v, 0.5, color="#0f7b6c", yerr=[[v - lo * 100], [hi * 100 - v]], capsize=4, ecolor="#222")
    a1.text(i, hi * 100 + 0.8, f"{v:.1f}".replace(".", ",") + " %", ha="center", fontsize=9, fontweight="bold")
a1.set_xticks(range(3)); a1.set_xticklabels([d[0] for d in datos], fontsize=9)
a1.set_ylim(60, 106); a1.set_ylabel("Acierto (%)")
a1.set_title("Video: TCN + Conformer\n(n = 2.178 clips)", fontsize=8, loc="left")
lo, hi = wilson(2926, 3004)
a2.bar(0, 97.4, 0.5, color="#5b4bd0", yerr=[[97.4 - lo * 100], [hi * 100 - 97.4]], capsize=4, ecolor="#222")
a2.text(0, hi * 100 + 0.8, "97,4 %", ha="center", fontsize=9, fontweight="bold")
a2.set_xticks([0]); a2.set_xticklabels(["Audio\n(58 clases)"], fontsize=9)
a2.set_ylim(60, 106); a2.set_title("Audio\n(n = 3.004)", fontsize=8, loc="left")
import numpy as np
et3 = ["Errores\ndetectados", "Falsas\nalarmas"]
antes, desp = [74, 31], [87, 31]
xs = np.arange(2)
a3.bar(xs - 0.2, antes, 0.38, color="#b9b9c9", label="Solo reglas")
a3.bar(xs + 0.2, desp, 0.38, color="#d9822b", label="Con juez final")
for x, v in zip(xs - 0.2, antes): a3.text(x, v + 1.5, f"{v} %", ha="center", fontsize=7.5)
for x, v in zip(xs + 0.2, desp): a3.text(x, v + 1.5, f"{v} %", ha="center", fontsize=7.5, fontweight="bold")
a3.set_xticks(xs); a3.set_xticklabels(et3, fontsize=8); a3.set_ylim(0, 110)
a3.set_title("Niños de Lima (Mendeley)\n85 audios", fontsize=8, loc="left"); a3.legend(fontsize=6.5, loc="upper right", frameon=False)
for a in (a1, a2, a3):
    a.spines["top"].set_visible(False); a.spines["right"].set_visible(False)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "metricas.png")); plt.close(fig)
print("ok", OUT)

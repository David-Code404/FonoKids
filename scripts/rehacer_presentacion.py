"""Rehace documentacion/presentacion/FonoKids.pptx con un orden limpio y la versión actual de FonoKids.
Usa las imágenes del archivo original (D:/backups/FonoKids_presentacion_original.pptx) y escribe la presentación en su lugar (un solo archivo).
Uso:  .venv-fonokids\\Scripts\\python.exe -X utf8 scripts\\rehacer_presentacion.py
"""
import io
import os
import zipfile

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGINAL = "D:/backups/FonoKids_presentacion_original.pptx"
DESTINO = os.path.join(RAIZ, "documentacion", "presentacion", "FonoKids.pptx")
MEDIA = os.path.join(RAIZ, "scripts", "_tmp", "doc", "pres", "media")
PIPELINE = os.path.join(RAIZ, "documentacion", "presentacion", "pipeline_fonokids.jpg")

BLANCO, AZUL, CIAN, GRIS, TARJ, TARJ_L = "FFFFFF", "4F94EF", "2BBEEB", "AABECC", "0B2238", "245369"
FUENTE = "Segoe UI"


def rgb(h):
    return RGBColor.from_string(h)


def img(n):
    return os.path.join(MEDIA, f"image{n}.png")


def fondo(sl, n):
    sl.shapes.add_picture(img(n), 0, 0, Inches(13.333), Inches(7.5))


def caja(sl, x, y, w, h, relleno=TARJ, linea=TARJ_L, redondeo=0.08, forma=MSO_SHAPE.ROUNDED_RECTANGLE):
    f = sl.shapes.add_shape(forma, Inches(x), Inches(y), Inches(w), Inches(h))
    f.fill.solid(); f.fill.fore_color.rgb = rgb(relleno)
    if linea:
        f.line.color.rgb = rgb(linea); f.line.width = Pt(1.25)
    else:
        f.line.fill.background()
    f.shadow.inherit = False
    if forma == MSO_SHAPE.ROUNDED_RECTANGLE:
        f.adjustments[0] = redondeo
    return f


def texto(sl, x, y, w, h, parrafos, size=18, color=BLANCO, bold=False, align=PP_ALIGN.LEFT, anclaje=MSO_ANCHOR.TOP, espacio=0):
    """`parrafos`: str o lista; cada párrafo es un str o una lista de tramos (texto, color, negrita, tamaño)."""
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anclaje
    if isinstance(parrafos, str):
        parrafos = [parrafos]
    for i, p in enumerate(parrafos):
        par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        par.alignment = align
        if espacio and i:
            par.space_before = Pt(espacio)
        tramos = [(p, color, bold, size)] if isinstance(p, str) else [(t[0], t[1] if len(t) > 1 else color, t[2] if len(t) > 2 else bold, t[3] if len(t) > 3 else size) for t in p]
        for t, c, b, s in tramos:
            r = par.add_run(); r.text = t
            r.font.name = FUENTE; r.font.size = Pt(s); r.font.bold = b; r.font.color.rgb = rgb(c)
    return tb


def titulo(sl, l1, l2, x=0.8, y=0.55, w=8.5, size=40):
    return texto(sl, x, y, w, 1.6, [[(l1, BLANCO, True, size)], [(l2, AZUL, True, size)]])


def circulo_num(sl, x, y, d, n, color=AZUL, size=20):
    c = caja(sl, x, y, d, d, relleno=color, linea=None, forma=MSO_SHAPE.OVAL)
    tf = c.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = str(n); r.font.name = FUENTE; r.font.size = Pt(size); r.font.bold = True; r.font.color.rgb = rgb(BLANCO)
    return c


def foto(sl, n, x, y, w=None, h=None):
    return sl.shapes.add_picture(img(n), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)


def nueva(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def construir():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    # 1 ---------------------------------------------------------------- portada
    s = nueva(prs); fondo(s, 1)
    foto(s, 2, 6.67, 0, h=7.5)
    texto(s, 0.8, 1.2, 6.0, 1.5, [[("Fono", BLANCO, True, 80), ("Kids", AZUL, True, 80)]])
    texto(s, 0.85, 2.85, 6.0, 0.6, [[("una voz que ", BLANCO, True, 26), ("aprende", AZUL, True, 26)]])
    texto(s, 0.85, 3.75, 5.6, 1.0, "Evaluar, comprender y practicar la pronunciación con inteligencia artificial.", size=20, color="DCE8F2")
    foto(s, 3, 0.85, 4.55, w=3.2)
    texto(s, 0.85, 6.45, 5.6, 0.9, [[("Niños de 6 a 9 años", AZUL, True, 18)], [("Análisis de audio y video · Informe orientativo", GRIS, False, 15)]])

    # 2 ---------------------------------------------------------------- problema
    s = nueva(prs); fondo(s, 4)
    foto(s, 6, 7.46, 0, h=7.5)
    titulo(s, "¿Qué dificultad", "queremos atender?", y=0.8)
    items = ["Dificultad para pronunciar ciertos sonidos", "Sonidos: R fuerte, R suave, S, L y P",
             "Cuatro tipos de error: sustitución, omisión, distorsión y adición", "Cada niño necesita un apoyo distinto"]
    for i, t in enumerate(items):
        y = 2.75 + i * 1.12
        caja(s, 0.8, y, 6.2, 0.95)
        circulo_num(s, 1.0, y + 0.2, 0.55, i + 1, size=16)
        texto(s, 1.8, y, 5.0, 0.95, t, size=17, anclaje=MSO_ANCHOR.MIDDLE)

    # 4 ---------------------------------------------------------------- cómo funciona (el pipeline completo)
    s = nueva(prs); fondo(s, 4)
    texto(s, 0.7, 0.3, 12.0, 0.7, [[("¿Cómo funciona ", BLANCO, True, 32), ("FonoKids?", AZUL, True, 32)]])
    caja(s, 0.55, 1.3, 12.23, 5.7, relleno="FFFFFF", linea=None, redondeo=0.03)
    s.shapes.add_picture(PIPELINE, Inches(0.55 + (12.23 - 11.6) / 2), Inches(1.3 + (5.7 - 4.8) / 2), Inches(11.6), Inches(4.8))

    # 4b --------------------------------------------------------------- el juego con Foni
    s = nueva(prs); fondo(s, 4)
    titulo(s, "Un juego con Foni,", "no un examen", w=11.5)
    texto(s, 0.8, 2.2, 11.5, 0.5, "Una charla de 15 preguntas, solo con la voz: saludo, dos para conocerlo y 12 adivinanzas.", size=17, color=GRIS)
    tarjetas = [("Foni explica", "«Vamos a jugar a las adivinanzas»: toca el micrófono una vez y habla."),
                ("Una pista clara", "«El animal que ladra y mueve la cola es el…» y el niño completa."),
                ("Segunda oportunidad", "Si habla de otra cosa, Foni repite la adivinanza una vez con una pista.")]
    for i, (t, d) in enumerate(tarjetas):
        x = 0.8 + i * 4.1
        caja(s, x, 2.95, 3.8, 2.0)
        circulo_num(s, x + 0.25, 3.2, 0.55, i + 1, size=17)
        texto(s, x + 1.0, 3.2, 2.6, 0.55, t, size=18, bold=True, anclaje=MSO_ANCHOR.MIDDLE)
        texto(s, x + 0.3, 3.95, 3.25, 0.95, d, size=14, color="C9D8E4")
    palabras = [("perro", "R fuerte"), ("cuchara", "R suave"), ("sol", "S"), ("tren", "R suave"), ("plato", "P"), ("rana", "R fuerte"),
                ("globo", "L"), ("mariposa", "P"), ("plátano", "P"), ("chocolate", "L"), ("ladrillos", "L"), ("profesora", "R suave")]
    texto(s, 0.8, 5.05, 6.0, 0.4, "Las 12 palabras de las adivinanzas y el sonido que miden", size=15, color=GRIS)
    for i, (p, snd) in enumerate(palabras):
        x, y = 0.8 + (i % 6) * 1.98, 5.5 + (i // 6) * 0.9
        caja(s, x, y, 1.85, 0.8, relleno="0E2B47", linea=AZUL, redondeo=0.2)
        texto(s, x, y + 0.04, 1.85, 0.42, p, size=16, bold=True, align=PP_ALIGN.CENTER, anclaje=MSO_ANCHOR.MIDDLE)
        texto(s, x, y + 0.45, 1.85, 0.3, snd, size=12, color=AZUL, align=PP_ALIGN.CENTER, anclaje=MSO_ANCHOR.MIDDLE)

    # 5 ---------------------------------------------------------------- tecnologías usadas
    s = nueva(prs); fondo(s, 28)
    titulo(s, "Tecnologías", "que usamos")
    tapa = caja(s, 0.5, 2.5, 0.28, 4.6, relleno="02142C", linea=None, forma=MSO_SHAPE.RECTANGLE)    # tapa la rayita que trae el fondo
    bloques = [("Audio", ["Whisper: pasa la voz a texto", "wav2vec 2.0: analiza los sonidos", "Clasificador de audio propio · 97,4 %", "LLM: entiende el contexto"]),
               ("Video", ["HRNet / FAN: 68 puntos de la cara", "TCN + Conformer: lee la boca", "Precisión del modelo · 89,7 %"]),
               ("Decisión", ["Reglas de decisión por tipo de error", "Alerta por puntaje de pronunciación", "Fusión de las opiniones de audio y video"]),
               ("Plataforma", ["FastAPI: servidor", "React: la app y el informe", "MySQL: guarda las sesiones"])]
    for i, (nombre, lineas) in enumerate(bloques):
        x = 0.8 + (i % 2) * 4.15
        y = 2.45 + (i // 2) * 2.35
        caja(s, x, y, 3.95, 2.15)
        texto(s, x + 0.25, y + 0.15, 3.5, 0.45, nombre, size=20, color=AZUL, bold=True)
        texto(s, x + 0.25, y + 0.7, 3.5, 1.4, lineas, size=14, color="DCE8F2", espacio=6)

    # 6 ---------------------------------------------------------------- practicando
    s = nueva(prs); fondo(s, 38)
    titulo(s, "Aprender", "practicando", y=0.7)
    texto(s, 0.8, 2.35, 6.2, 0.5, "Después del informe, el niño practica solo lo que le costó.", size=17, color=GRIS)
    pasos = [("Se detectan las palabras difíciles", "El informe marca los sonidos que salieron mal."),
             ("Botón «Practicar»", "Juega solo con esas palabras, con un estilo de misión distinto cada vez."),
             ("Nuevo informe", "Muestra si esas palabras mejoraron; si no, se sugiere ver a un profesional.")]
    for i, (t, d) in enumerate(pasos):
        y = 3.2 + i * 1.3
        circulo_num(s, 0.85, y + 0.12, 0.7, i + 1, size=22)
        texto(s, 1.85, y, 5.4, 0.45, t, size=19, color=AZUL, bold=True)
        texto(s, 1.85, y + 0.48, 5.4, 0.75, d, size=16, color="DCE8F2")
    foto(s, 44, 7.5, 0, w=5.6)
    foto(s, 45, 8.0, 4.95, w=4.9)

    # 8 ---------------------------------------------------------------- cierre
    s = nueva(prs); fondo(s, 46)
    titulo(s, "Un proceso que", "acompaña el progreso", y=0.7, w=7.0, size=38)
    lista = ["Informe en un tablero: resumen, palabras, fonemas, errores y cómo mejorar",
             "Cada error con su tipo y el momento exacto en el video",
             "Práctica guiada de las palabras difíciles",
             "Apoyo al trabajo del especialista; no reemplaza un diagnóstico profesional"]
    for i, t in enumerate(lista):
        y = 2.85 + i * 1.05
        circulo_num(s, 0.85, y + 0.05, 0.5, "✓", size=15)
        texto(s, 1.6, y, 5.4, 0.9, t, size=16)
    for i, t in enumerate(["Resumen", "Palabras", "Fonemas", "Errores", "Cómo mejorar"]):
        y = 2.05 + i * 0.95
        caja(s, 8.3, y, 4.2, 0.75, relleno=TARJ, linea=AZUL, redondeo=0.5)
        texto(s, 8.3, y, 4.2, 0.75, t, size=20, bold=True, align=PP_ALIGN.CENTER, anclaje=MSO_ANCHOR.MIDDLE)
    texto(s, 8.3, 6.85, 4.2, 0.4, "Las cinco pestañas del informe", size=13, color=GRIS, align=PP_ALIGN.CENTER)

    return prs


def main():
    if not os.path.exists(ORIGINAL):
        raise SystemExit("Falta la copia del original en " + ORIGINAL)
    prs = construir()
    buf = io.BytesIO()
    prs.save(buf)
    with open(DESTINO, "wb") as f:
        f.write(buf.getvalue())
    print("guardado:", DESTINO)


if __name__ == "__main__":
    main()

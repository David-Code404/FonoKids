"""Actualiza la presentación de FonoKids a la lógica actual (conversación + análisis de grabación + errores con su momento).

Parte de documentacion/presentacion/FonoKids.pptx (conserva el diseño: fondo azul noche, títulos dorados, acento celeste, letra Aptos),
mantiene las láminas del problema y del desafío, reemplaza las del diseño anterior y agrega las nuevas. Guarda el resultado en
documentacion/presentacion/FonoKids_v3.pptx (el original no se toca).

Uso:  python scripts/generar_presentacion.py
"""
import copy
import os
import re
import sys

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGEN = os.path.join(RAIZ, "documentacion", "presentacion", "FonoKids.pptx")
DESTINO = os.path.join(RAIZ, "documentacion", "presentacion", "FonoKids_v3.pptx")

FONDO, ORO, CIAN, CLARO, GRIS = "05111F", "EEC36F", "2BBEEB", "EFF5F9", "AABECC"
TARJETA, TARJETA2, LINEA_F, LINEA_F2 = "082237", "0B1B2B", "245369", "11394E"
ROJO, ROJO_CLARO, ROJO_FONDO = "E8604C", "F7B3A8", "3A1A22"
FUENTE = "Aptos"


def rgb(h):
    return RGBColor.from_string(h)


# ------------------------------------------------------------------ utilidades de dibujo
def figura(sl, tipo, x, y, w, h, fondo=None, linea=None, grosor=1.0, radio=None):
    f = sl.shapes.add_shape(tipo, Inches(x), Inches(y), Inches(w), Inches(h))
    if fondo:
        f.fill.solid()
        f.fill.fore_color.rgb = rgb(fondo)
    else:
        f.fill.background()
    if linea:
        f.line.color.rgb = rgb(linea)
        f.line.width = Pt(grosor)
    else:
        f.line.fill.background()
    f.shadow.inherit = False
    if radio is not None and tipo == MSO_SHAPE.ROUNDED_RECTANGLE:
        f.adjustments[0] = radio
    return f


def tarjeta(sl, x, y, w, h, linea=CIAN, fondo=TARJETA, grosor=1.5, radio=0.07):
    return figura(sl, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fondo, linea, grosor, radio)


def texto(sl, x, y, w, h, lineas, size=16, color=CLARO, bold=False, align="ctr", fuente=FUENTE, anclaje=None, interlineado=None):
    """Cuadro de texto como los del original (borde 0,06", ajuste automático). `lineas`: str, o lista de párrafos; cada párrafo es un str
    o una lista de tramos (texto, color, negrita)."""
    t = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = t.text_frame
    tf.word_wrap = True
    for lado in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, lado, Emu(54864))
    if anclaje:
        tf.vertical_anchor = anclaje
    if isinstance(lineas, str):
        lineas = [lineas]
    for i, par in enumerate(lineas):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"ctr": PP_ALIGN.CENTER, "l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT}[align]
        if interlineado:
            p.line_spacing = interlineado
        tramos = [(par, color, bold)] if isinstance(par, str) else par
        for tx, co, bo in tramos:
            r = p.add_run()
            r.text = tx
            r.font.size = Pt(size)
            r.font.bold = bool(bo)
            r.font.name = fuente
            r.font.color.rgb = rgb(co or color)
    return t


def marco(sl, titulo, subtitulo=None, numero=None):
    sl.background.fill.solid()
    sl.background.fill.fore_color.rgb = rgb(FONDO)
    for x, y, w, h, c in ((0.2, 0.0, 0.012, 7.5, LINEA_F2), (13.0, 0.0, 0.012, 7.5, LINEA_F2), (0.3, 0.28, 12.63, 0.012, LINEA_F), (0.3, 7.2, 12.63, 0.012, LINEA_F)):
        figura(sl, MSO_SHAPE.RECTANGLE, x, y, w, h, c)
    if titulo:
        texto(sl, 0.6, 0.4, 12.2, 0.5, titulo, 25, ORO, True)
    if subtitulo:
        texto(sl, 0.8, 1.1, 11.8, 0.5, subtitulo, 17, CLARO)
    texto(sl, 12.4, 7.2, 0.4, 0.2, f"{numero:02d}" if numero else "", 8, GRIS, align="r")


def notas(sl, txt):
    sl.notes_slide.notes_text_frame.text = txt


def fichas(sl, x, y, simbolos, malos=(), tam=0.36, sep=0.05, tamfuente=13, vacio=False):
    """Fila de sonidos (alfabeto fonético): los marcados en `malos` van en rojo."""
    for i, s in enumerate(simbolos):
        mal = i in malos
        f = figura(sl, MSO_SHAPE.ROUNDED_RECTANGLE, x + i * (tam + sep), y, tam, tam, ROJO_FONDO if mal else "0F2C44", ROJO if mal else LINEA_F, 1.25 if mal else 0.75, 0.22)
        tf = f.text_frame
        for lado in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
            setattr(tf, lado, 0)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = s
        r.font.size = Pt(tamfuente)
        r.font.bold = mal
        r.font.name = "Segoe UI"
        r.font.color.rgb = rgb(ROJO_CLARO if mal else CLARO)


def flecha(sl, x, y, w=0.28, h=0.3):
    return figura(sl, MSO_SHAPE.RIGHT_ARROW, x, y, w, h, CIAN)


# ------------------------------------------------------------------ edición de las láminas que se conservan
def fijar_lineas(forma, lineas):
    """Cambia el texto de un cuadro conservando el formato del primer párrafo."""
    tf = forma.text_frame
    base = copy.deepcopy(tf.paragraphs[0]._p)
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    primero = tf.paragraphs[0]
    runs = primero.runs
    runs[0].text = lineas[0]
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    prev = primero._p
    for extra in lineas[1:]:
        nuevo = copy.deepcopy(base)
        prev.addnext(nuevo)
        for r in nuevo.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}r")[1:]:
            nuevo.remove(r)
        nuevo.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}r")[0].find("{http://schemas.openxmlformats.org/drawingml/2006/main}t").text = extra
        prev = nuevo


def forma(sl, nombre):
    return next(s for s in sl.shapes if s.name == nombre)


def borrar_lamina(prs, i):
    lst = prs.slides._sldIdLst
    el = lst[i]
    prs.part.drop_rel(el.rId)
    lst.remove(el)


def mover_al_final(prs, i):
    lst = prs.slides._sldIdLst
    el = lst[i]
    lst.remove(el)
    lst.append(el)


# ------------------------------------------------------------------ construcción
def main():
    prs = Presentation(ORIGEN)
    blanco = next(l for l in prs.slide_layouts if l.name == "Blank")
    L = list(prs.slides)
    portada, problema, desafio, _como, _vs, cierre = L

    # --- 1. portada
    fijar_lineas(forma(portada, "TextBox 26"), ["Evaluación del habla infantil", "con imágenes, voz y video"])
    fijar_lineas(forma(portada, "TextBox 27"), ["23 palabras  •  voz + boca  •  modelos propios"])
    fijar_lineas(forma(portada, "TextBox 29"), ["Detecta qué sonidos le cuestan al niño", "y muestra el error en audio y en video."])
    fijar_lineas(forma(portada, "TextBox 24"), ["CONVERSACIÓN"])
    notas(portada, "Presento FonoKids: una herramienta que evalúa cómo pronuncia un niño. Foni, la lechuza, le muestra imágenes y el niño dice la palabra, o se sube un audio o video suyo. "
                   "La herramienta marca qué sonidos falla y lo muestra en audio y en video, para que el profesional lo confirme.")

    # --- 2 y 3: se conservan (problema y desafío); el cierre de la 3 cambia

    nuevas = []

    def nueva(titulo, subtitulo=None):
        sl = prs.slides.add_slide(blanco)
        marco(sl, titulo, subtitulo)
        nuevas.append(sl)
        return sl

    # --- 2. el problema (lámina propia, mismo estilo que las demás)
    sl = nueva("EL PROBLEMA", "Muchos niños tienen dificultad con algún sonido del habla.")
    datos = [
        ("8–9 %", "EN EDAD PREESCOLAR", "de los niños presenta dificultad con algún sonido."),
        ("5 %", "EN PRIMER GRADO", "todavía mantiene esa dificultad al llegar a la escuela."),
        ("CONFIANZA", "MÁS QUE HABLAR", "También afecta la autoestima y la participación en clase."),
    ]
    for i, (g, t, d) in enumerate(datos):
        x = 0.8 + i * 4.0
        tarjeta(sl, x, 2.0, 3.8, 3.9)
        texto(sl, x + 0.2, 2.3, 3.4, 0.9, g, 38 if i < 2 else 28, CIAN, True)
        texto(sl, x + 0.2, 3.6, 3.4, 0.5, t, 16, ORO, True)
        texto(sl, x + 0.25, 4.2, 3.3, 1.5, d, 17, CLARO)
    texto(sl, 1.0, 6.3, 11.3, 0.4, "Detectarlo a tiempo permite ayudar antes.", 16, ORO)
    notas(sl, "Entre el 8 y el 9 % de los niños en edad preescolar tiene dificultad con algún sonido; al llegar a primer grado todavía la mantiene el 5 %. "
              "No es solo hablar: también afecta la confianza y la participación.")

    # --- 3. el desafío
    sl = nueva("EL DESAFÍO", "Cuando un niño no se expresa con claridad, puede quedar al margen.")
    retos = [
        ("01", "IMPACTO SOCIAL", "Puede ser ignorado o dejado a un lado en clase y con otros niños."),
        ("02", "ACCESO LIMITADO", "La práctica depende de sesiones con el profesional, no siempre frecuentes ni accesibles."),
        ("03", "DETECCIÓN", "Hace falta una forma clara y rápida de ver qué sonidos le cuestan."),
    ]
    for i, (n, t, d) in enumerate(retos):
        x = 0.8 + i * 4.0
        tarjeta(sl, x, 2.0, 3.8, 3.9)
        texto(sl, x + 0.2, 2.25, 3.4, 0.9, n, 43, CIAN, True)
        texto(sl, x + 0.2, 3.4, 3.4, 0.5, t, 17, ORO, True)
        texto(sl, x + 0.25, 4.05, 3.3, 1.7, d, 17, CLARO)
    texto(sl, 1.0, 6.3, 11.3, 0.4, "FonoKids ayuda a detectar y orientar; no reemplaza al profesional.", 16, ORO)
    notas(sl, "Cuando el niño no se expresa con claridad puede quedar al margen, y la práctica depende de sesiones con el profesional, que no siempre son accesibles. "
              "La herramienta apoya al profesional: no lo reemplaza.")

    # --- 4. propuesta
    sl = nueva("LA PROPUESTA", "Una conversación con imágenes y un informe claro para el profesional.")
    cols = [
        ("01", "MOSTRAR", "Foni le muestra imágenes de palabras (6, una por sonido clave) y el niño las dice. Si no sabe, recibe una pista."),
        ("02", "ESCUCHAR Y MIRAR", "Mide cada sonido de la palabra con la voz y observa los labios con la cámara."),
        ("03", "INFORMAR", "Una fila por palabra: audio y video juntos, con el error y cómo debió moverse la boca."),
    ]
    for i, (n, t, d) in enumerate(cols):
        x = 0.8 + i * 4.0
        tarjeta(sl, x, 2.0, 3.8, 3.9)
        texto(sl, x + 0.2, 2.25, 3.4, 0.9, n, 43, CIAN, True)
        texto(sl, x + 0.2, 3.4, 3.4, 0.5, t, 17, ORO, True)
        texto(sl, x + 0.25, 4.05, 3.3, 1.7, d, 17, CLARO)
    texto(sl, 1.0, 6.3, 11.3, 0.4, "Es una evaluación guiada, pensada para el profesional: el niño solo conversa.", 16, ORO)
    notas(sl, "Tres ideas. Uno: mostrar imágenes de palabras con Foni, seis en total, con una pista si el niño no sabe. Dos: escuchar y mirar, midiendo cada sonido y los labios. "
              "Tres: informar, con una fila por palabra que junta el audio y el video y muestra cómo debió moverse la boca.")

    # --- 5. cómo funciona
    sl = nueva("CÓMO FUNCIONA", "De la voz del niño a un análisis claro.")
    pasos = [
        ("VOZ Y VIDEO", "El niño responde, o se sube una grabación"),
        ("TRANSCRIBIR", "Whisper: voz a texto (entiende la palabra que quiso decir)"),
        ("MEDIR", "wav2vec2 fonémico: puntaje de cada sonido"),
        ("DECIDIR", "Reglas: sustitución, omisión, distorsión, adición"),
        ("INFORMAR", "Una fila por palabra: audio, video y boca"),
    ]
    ancho, hueco = 2.0, 0.4
    for i, (t, d) in enumerate(pasos):
        x = 0.87 + i * (ancho + hueco)
        tarjeta(sl, x, 2.0, ancho, 2.5)
        texto(sl, x + 0.05, 2.15, ancho - 0.1, 0.4, f"{i + 1}", 22, CIAN, True)
        texto(sl, x + 0.05, 2.75, ancho - 0.1, 0.4, t, 14, ORO, True)
        texto(sl, x + 0.1, 3.3, ancho - 0.2, 1.1, d, 13, CLARO)
        if i < len(pasos) - 1:
            flecha(sl, x + ancho + 0.06, 3.0)
    tarjeta(sl, 0.87, 4.85, 11.6, 1.15, CIAN, TARJETA2)
    texto(sl, 1.0, 4.95, 11.35, 0.4, "LA BOCA  (en paralelo)", 14, ORO, True)
    texto(sl, 1.0, 5.35, 11.35, 0.6, "HRNet/FAN marca los puntos de los labios; el TCN + Conformer y el clasificador de audio (entrenados con mis datos) dan segunda opinión.", 14, CLARO)
    texto(sl, 1.0, 6.4, 11.3, 0.4, "El audio decide; la cámara aporta una segunda opinión.", 16, ORO)
    notas(sl, "El niño habla. Un primer modelo pasa la voz a texto. Un segundo modelo mide cada sonido de cada palabra y dice qué sonidos oyó. "
              "Con reglas decido si hubo sustitución, omisión, distorsión o adición. En paralelo la cámara mira la boca. El audio decide y la cámara es una segunda opinión.")

    # --- 6. la conversación
    sl = nueva("LA CONVERSACIÓN", "Seis imágenes, una por sonido clave: Foni pregunta «¿qué es esto?».")
    burbujas = [
        (False, "¡Hola! Soy Foni. ¿Cómo te llamas?"),
        (True, "Me llamo Luis."),
        (False, "Hola, Luis. ¿Qué es esto? (imagen de un carro)"),
        (True, "Un carro."),
    ]
    for i, (nino, t) in enumerate(burbujas):
        y = 1.95 + i * 1.05
        x = 3.2 if nino else 0.8
        tarjeta(sl, x, y, 3.3, 0.85, ORO if nino else CIAN, "071D2F" if nino else TARJETA, 1.25, 0.2)
        texto(sl, x + 0.1, y + 0.05, 3.1, 0.25, "NIÑO" if nino else "FONI", 9, ORO if nino else CIAN, True)
        texto(sl, x + 0.1, y + 0.3, 3.1, 0.5, t, 12, CLARO)
    tarjeta(sl, 7.2, 1.95, 5.4, 4.05, CIAN, TARJETA)
    texto(sl, 7.4, 2.05, 5.0, 0.4, "CÓMO SE ADAPTA", 15, ORO, True)
    texto(sl, 7.45, 2.55, 4.9, 3.4, [
        "• Saluda por el nombre y muestra 6 imágenes: carro, flor, sopa, globo, serpiente y torre.",
        "• Sonidos clave: R fuerte, R suave, S, L y P.",
        "• Si no sabe, da una pista y lo intenta otra vez.",
        "• Si dice otra palabra (pelo por perro), lo detecta.",
        "• También analiza todo lo demás que dijo.",
        "• El niño nunca ve “mal”: solo comentarios amables.",
    ], 15, CLARO, align="l", interlineado=1.2)
    texto(sl, 1.0, 6.3, 11.3, 0.4, "Son palabras de las 23 con que se entrenaron los modelos; el planificador es de reglas.", 15, CIAN)
    notas(sl, "La conversación es corta: Foni saluda por el nombre y muestra seis imágenes, una por cada sonido clave. Si el niño no sabe, recibe una pista. "
              "Si dice otra palabra, por ejemplo pelo en lugar de perro, se detecta. Las imágenes son de las 23 palabras con las que entrené los modelos. El niño nunca ve la palabra mal.")

    # --- 7. dos formas de usarla
    sl = nueva("DOS FORMAS DE USARLA", "El mismo análisis final para las dos.")
    formas = [
        ("CONVERSACIÓN GUIADA", ["6 imágenes con Foni: 2 a 3 minutos.", "La cámara graba la boca; HRNet y el TCN + Conformer la analizan.", "Sabe qué palabra esperaba y detecta si dijo otra."]),
        ("SUBIR UN VIDEO O AUDIO", ["Habla libre, hasta 5 minutos.", "Extrae la voz, la parte en palabras y mide cada una.", "Marca el segundo exacto de cada error."]),
    ]
    for i, (t, ls) in enumerate(formas):
        x = 0.8 + i * 6.0
        tarjeta(sl, x, 2.0, 5.8, 3.9)
        texto(sl, x + 0.2, 2.2, 5.4, 0.5, t, 17, ORO, True)
        texto(sl, x + 0.3, 2.95, 5.2, 2.8, ["• " + a for a in ls], 18, CLARO, align="l", interlineado=1.4)
    texto(sl, 1.0, 6.3, 11.3, 0.4, "Con la conversación sabemos qué palabra se esperaba; con el archivo, se analiza lo que se entiende.", 15, CIAN)
    notas(sl, "Hay dos entradas. La conversación guiada, donde la herramienta sabe qué palabra espera, y la subida de un video o audio de habla libre. "
              "En el video se marca el segundo de cada error. En los dos casos el análisis final es el mismo.")

    # --- 8. qué detecta
    sl = nueva("QUÉ DETECTA", "Cada sonido de cada palabra, comparado con cómo debería sonar.")
    tarjeta(sl, 0.8, 1.95, 5.6, 4.05)
    texto(sl, 1.0, 2.05, 5.2, 0.4, "TIPOS DE ERROR", 15, ORO, True)
    texto(sl, 1.05, 2.55, 5.1, 3.4, [
        [("Sustitución", CIAN, True), (": dice otro sonido (/ɾ/ por /d/).", CLARO, False)],
        [("Omisión", CIAN, True), (": no dice el sonido (pera → “pea”).", CLARO, False)],
        [("Distorsión", CIAN, True), (": el sonido sale deformado.", CLARO, False)],
        [("Adición", CIAN, True), (": agrega un sonido de más.", CLARO, False)],
    ], 17, CLARO, align="l", interlineado=1.6)
    tarjeta(sl, 6.7, 1.95, 5.9, 4.05, CIAN, TARJETA2)
    texto(sl, 6.9, 2.05, 5.5, 0.4, "EJEMPLO: «PERA»", 15, ORO, True)
    texto(sl, 6.95, 2.7, 1.4, 0.3, "Debía sonar", 12, GRIS, align="l")
    fichas(sl, 8.4, 2.62, ["p", "e", "ɾ", "a"], malos=(2,))
    texto(sl, 6.95, 3.35, 1.4, 0.3, "Se oyó", 12, GRIS, align="l")
    fichas(sl, 8.4, 3.27, ["p", "e", "a"])
    texto(sl, 6.95, 4.1, 5.5, 0.4, [[("Omisión · medio de palabra: ", ROJO_CLARO, True), ("no se oyó el sonido /ɾ/", ROJO_CLARO, False)]], 14, ROJO_CLARO, align="l")
    texto(sl, 6.95, 4.75, 5.5, 1.1, "Si lo que se oyó no se parece a la palabra, es más probable que el reconocedor se haya equivocado: no se acusa al niño.", 13, CLARO, align="l")
    texto(sl, 1.0, 6.3, 11.3, 0.4, "Lo dudoso sale como “posible dificultad, a revisar”: el profesional lo confirma.", 16, ORO)
    notas(sl, "Comparo los sonidos que debía decir con los que el modelo oyó. En el ejemplo, pera se oyó pea: omisión del sonido r suave. "
              "Una regla importante: si el modelo oyó algo muy distinto a la palabra, probablemente el reconocedor de texto se equivocó, y entonces no se acusa al niño.")

    # --- 9. resultado para el profesional
    sl = nueva("RESULTADO PARA EL PROFESIONAL", "Una fila por palabra: audio, video y cómo debió moverse la boca.")
    tarjeta(sl, 0.8, 1.75, 11.8, 4.45, CIAN, TARJETA2, 1.25, 0.03)
    for x, w, t in ((1.0, 2.2, "PALABRA"), (3.3, 3.9, "AUDIO"), (7.4, 2.2, "VIDEO"), (9.8, 2.7, "CÓMO DEBIÓ SER")):
        texto(sl, x, 1.82, w, 0.3, t, 11, GRIS, True, align="l")

    def boca(x, y, w, h, color, abre=0.5):
        figura(sl, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, "0E2438", LINEA_F, 0.75, 0.08)
        cx, cy = x + w / 2, y + h / 2
        figura(sl, MSO_SHAPE.OVAL, cx - w * 0.3, cy - h * 0.22 * abre - 0.04, w * 0.6, h * 0.44 * abre + 0.08, None, color, 1.75)
        for k in range(8):
            px = cx - w * 0.3 + k * (w * 0.6 / 7)
            figura(sl, MSO_SHAPE.OVAL, px - 0.025, cy - 0.025, 0.05, 0.05, color)

    def onda(x, y, w, alturas, color=CIAN):
        n = len(alturas)
        for k, a in enumerate(alturas):
            figura(sl, MSO_SHAPE.RECTANGLE, x + k * (w / n), y - a / 2, w / n * 0.6, a, color)

    filas9 = [
        (2.15, "«carro»", "Sustitución", ROJO_CLARO, "se oyó /d/ en lugar de /r/", ["k", "a", "r", "o"], (2,), True),
        (4.2, "«sopa»", "Bien dicho", "7BE0A8", "se oyeron todos los sonidos", ["s", "o", "p", "a"], (), False),
    ]
    alt = [0.1, 0.25, 0.4, 0.3, 0.45, 0.5, 0.35, 0.2, 0.32, 0.46, 0.4, 0.22, 0.12, 0.28, 0.38, 0.2, 0.1]
    for (y, pal, sello, csello, det, tiles, malos, error) in filas9:
        if y > 3:
            figura(sl, MSO_SHAPE.RECTANGLE, 1.0, y - 0.1, 11.4, 0.012, LINEA_F)
        texto(sl, 1.0, y, 2.2, 0.4, pal, 20, ORO, True, align="l")
        texto(sl, 1.0, y + 0.5, 2.2, 0.35, [[(sello, csello, True)]], 13, CLARO, align="l")
        texto(sl, 1.0, y + 0.85, 2.2, 0.8, det, 11, GRIS, align="l")
        onda(3.3, y + 0.4, 3.9, alt)
        fichas(sl, 3.3, y + 1.0, tiles, malos=malos, tam=0.4, sep=0.07, tamfuente=14)
        boca(7.4, y + 0.05, 2.2, 1.55, "FFD54F", 0.8 if error else 0.5)
        boca(9.8, y + 0.05, 1.3, 1.55, "5AE696", 0.5)
        boca(11.15, y + 0.05, 1.2, 1.55, "FFD54F", 0.8 if error else 0.5)
    texto(sl, 1.0, 6.4, 11.3, 0.4, "Verde: cómo debió moverse (promedio de mis grabaciones correctas) · amarillo: cómo lo dijo.", 14, CIAN)
    notas(sl, "Esta es la pantalla final, una fila por palabra. A la izquierda el resultado y el tipo de error. Luego el audio, con los sonidos de la palabra en casillas: la que falló en rojo. "
              "Después el video con los puntos de los labios, y a la derecha cómo debió moverse la boca: el promedio de mis grabaciones correctas en verde, contra lo que hizo el niño en amarillo. "
              "Es una guía visual de apoyo, no un diagnóstico.")

    # --- 10. IA y reglas
    sl = nueva("QUÉ ES IA Y QUÉ ES REGLA", "Cada parte, para qué sirve y de dónde viene.")
    filas = [
        ("Whisper (small)", "Transcribir la voz y entender la palabra", "Preentrenado"),
        ("wav2vec2 fonémico", "Medir cada sonido (puntaje)", "Preentrenado"),
        ("Silero VAD", "Detectar voz y calidad del audio", "Preentrenado"),
        ("HRNet / FAN", "Puntos de la cara y de la boca", "Preentrenado"),
        ("Clasificador de audio", "Opinión: ¿bien dicha? (23 palabras)", "Entrenado por mí · 97,4 %"),
        ("TCN + Conformer", "Opinión de la boca (23 palabras)", "Entrenado por mí · 89,7 %"),
        ("Reglas y planificador", "Tipo de error y siguiente pregunta", "Código propio"),
    ]
    tarjeta(sl, 0.8, 1.85, 11.8, 4.4, CIAN, TARJETA)
    texto(sl, 1.0, 1.95, 3.6, 0.3, "MODELO", 11, GRIS, True, align="l")
    texto(sl, 4.7, 1.95, 4.2, 0.3, "PARA QUÉ", 11, GRIS, True, align="l")
    texto(sl, 9.0, 1.95, 3.5, 0.3, "ORIGEN", 11, GRIS, True, align="l")
    for i, (m, q, o) in enumerate(filas):
        y = 2.33 + i * 0.55
        propio = i >= 4
        if propio:
            figura(sl, MSO_SHAPE.ROUNDED_RECTANGLE, 0.95, y - 0.03, 11.5, 0.5, "0F3A4D", None, 1.0, 0.2)
        texto(sl, 1.0, y, 3.6, 0.45, m, 15, ORO, True, align="l")
        texto(sl, 4.7, y, 4.2, 0.45, q, 14, CLARO, align="l")
        texto(sl, 9.0, y, 3.5, 0.45, o, 14, CIAN if propio else CLARO, True if propio else False, align="l")
    texto(sl, 1.0, 6.4, 11.3, 0.4, "La IA escucha y mide; las reglas deciden y arman el informe.", 16, ORO)
    notas(sl, "Qué es IA y qué es regla. Whisper transcribe y wav2vec2 mide cada sonido; son preentrenados. Silero detecta la voz. HRNet y FAN dan los puntos de la cara. "
              "El clasificador de audio (97,4 %) y el TCN más Conformer (89,7 %) los entrené yo con mis datos; dan una segunda opinión. Las reglas deciden el tipo de error y el planificador elige la pregunta.")

    # --- 11. validación y límites
    sl = nueva("VALIDACIÓN Y LÍMITES", "Lo que se comprobó y lo que falta.")
    tarjeta(sl, 0.8, 1.95, 5.8, 4.05, CIAN, TARJETA)
    texto(sl, 1.0, 2.05, 5.4, 0.4, "LO COMPROBADO", 15, ORO, True)
    texto(sl, 1.05, 2.55, 5.4, 3.4, [
        "• 49 pruebas del servidor y 15 de la web, todas aprobadas.",
        "• 85 grabaciones reales de niños (Mendeley, Lima): detecta 37 de 53 errores.",
        "• En 30 palabras bien dichas hubo 11 falsas alarmas; cuando da resultado, acierta 74 %.",
        "• Mis audios: 16 de 20 mal dichos detectados; 4 de 20 bien dichos marcados.",
    ], 16, CLARO, align="l", interlineado=1.2)
    tarjeta(sl, 6.8, 1.95, 5.8, 4.05, ROJO, "1B1F2E")
    texto(sl, 7.0, 2.05, 5.4, 0.4, "LÍMITES", 15, ORO, True)
    texto(sl, 7.05, 2.55, 5.4, 3.4, [
        "• Pocas grabaciones infantiles; el resto es voz adulta.",
        "• Las alertas son posibles dificultades, no errores confirmados.",
        "• El clasificador y el TCN solo conocen 23 palabras.",
        "• De frente se ven labios y mandíbula, no la lengua.",
        "• No es un diagnóstico: el profesional confirma.",
    ], 16, CLARO, align="l", interlineado=1.2)
    texto(sl, 1.0, 6.3, 11.3, 0.4, "Los resultados son “posibles dificultades”, siempre para revisión profesional.", 16, ORO)
    notas(sl, "Lo comprobado: pruebas automáticas aprobadas y 85 grabaciones reales de niños de Lima (Mendeley, licencia abierta): se detectaron 37 de 53 errores, con 11 falsas alarmas en 30 palabras bien dichas. "
              "Con mis propios audios, 16 de 20 mal dichos se detectaron. Los límites: pocas grabaciones infantiles, las alertas no son errores confirmados, los modelos propios solo conocen 23 palabras y de frente no se ve la lengua.")

    # --- 12. siguientes pasos
    sl = nueva("SIGUIENTES PASOS", "Cómo hacerlo más preciso.")
    pasos = [
        ("1", "CONFIRMAR CADA ERROR", "El profesional marca cada error como “es error” o “no es error”: así se mide el acierto real y se entrena un clasificador."),
        ("2", "MÁS VOZ DE NIÑOS", "Más grabaciones infantiles (con autorización) para ajustar umbrales y modelos."),
        ("3", "MEJOR RECONOCEDOR", "Probar Whisper large-v3-turbo, más preciso con voz infantil, si el equipo lo permite."),
        ("4", "MÁS PALABRAS PARA LA CÁMARA", "Ampliar las 23 palabras del TCN + Conformer."),
    ]
    for i, (n, t, d) in enumerate(pasos):
        x = 0.8 + (i % 2) * 6.0
        y = 1.95 + (i // 2) * 2.15
        tarjeta(sl, x, y, 5.8, 1.95)
        texto(sl, x + 0.15, y + 0.2, 0.8, 0.8, n, 34, CIAN, True)
        texto(sl, x + 1.0, y + 0.2, 4.6, 0.4, t, 15, ORO, True, align="l")
        texto(sl, x + 1.0, y + 0.7, 4.6, 1.15, d, 14, CLARO, align="l")
    texto(sl, 1.0, 6.4, 11.3, 0.4, "Con datos etiquetados por el profesional, el detector mejora con cada uso.", 16, ORO)
    notas(sl, "Para ser más preciso: lo primero es que el profesional confirme cada error, porque así junto datos etiquetados reales y puedo medir el acierto. "
              "Luego más voz de niños con autorización, un reconocedor más preciso, y más palabras para la cámara.")

    # --- cierre (demostración): se actualiza el texto y queda al final
    fijar_lineas(forma(cierre, "TextBox 24"), ["Tecnología abierta y a su alcance.", "Resultados claros para el profesional."])
    notas(cierre, "Demostración en vivo: abro la herramienta, hago una conversación corta y subo un video. Antes de presentar reviso que el video tenga audio y que se escuche bien.")

    # fuera las láminas del diseño anterior (el juego) y la de comparación. Se borran DESPUÉS de crear las nuevas para que los nombres de archivo no se repitan.
    for k in (4, 3, 2, 1):
        borrar_lamina(prs, k)
    # orden final: portada, problema, desafío, nuevas..., cierre
    lst = prs.slides._sldIdLst
    el_cierre = lst[1]
    lst.remove(el_cierre)
    lst.append(el_cierre)

    # números de página
    for n, sl in enumerate(prs.slides, 1):
        for s in sl.shapes:
            if s.has_text_frame and re.fullmatch(r"\d\d", s.text_frame.text.strip() or "x") and Emu(s.left).inches > 12 and Emu(s.top).inches > 7:
                fijar_lineas(s, [f"{n:02d}"])
            elif s.has_text_frame and s.text_frame.text == "" and Emu(s.left).inches > 12 and Emu(s.top).inches > 7:
                texto_num = s.text_frame
                p = texto_num.paragraphs[0]
                r = p.add_run()
                r.text = f"{n:02d}"
                r.font.size = Pt(8)
                r.font.name = FUENTE
                r.font.color.rgb = rgb(GRIS)

    prs.save(DESTINO)
    print("guardado:", DESTINO, "—", len(prs.slides), "láminas")


if __name__ == "__main__":
    main()

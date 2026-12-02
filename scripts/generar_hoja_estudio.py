"""Genera «FonoKids_Hoja_de_estudio.pdf»: UNA hoja con lo más importante para estudiar y explicar el proyecto.
Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\generar_hoja_estudio.py
"""
import os

import matplotlib
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(BASE, "documentacion", "FonoKids_Hoja_de_estudio.pdf")
ruta = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
pdfmetrics.registerFont(TTFont("DV", os.path.join(ruta, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DV-B", os.path.join(ruta, "DejaVuSans-Bold.ttf")))

est = getSampleStyleSheet()
MORADO = colors.HexColor("#3b2a7a")
cuerpo = ParagraphStyle("c", parent=est["Normal"], fontName="DV", fontSize=8.6, leading=11.6, spaceAfter=2)
titulo = ParagraphStyle("t", parent=est["Title"], fontName="DV-B", fontSize=17, leading=21, textColor=MORADO, spaceAfter=1)
sub = ParagraphStyle("st", parent=cuerpo, fontSize=9.5, textColor=colors.HexColor("#52606d"), spaceAfter=5)
h1 = ParagraphStyle("h1", parent=est["Heading1"], fontName="DV-B", fontSize=10.8, leading=13, textColor=MORADO, spaceBefore=6, spaceAfter=2)
caja = ParagraphStyle("cj", parent=cuerpo, backColor=colors.HexColor("#fff7d6"), borderColor=colors.HexColor("#ffd84d"), borderWidth=1, borderPadding=5, spaceBefore=3, spaceAfter=5)
vi = ParagraphStyle("v", parent=cuerpo, leftIndent=12, bulletIndent=2, spaceAfter=1)


def lista(items):
    return [Paragraph(i, vi, bulletText="•") for i in items]


def tabla(filas, anchos):
    celdas = [[Paragraph(str(x), ParagraphStyle("tc", parent=cuerpo, fontSize=8, leading=10, fontName="DV-B" if i == 0 else "DV")) for x in f] for i, f in enumerate(filas)]
    t = Table(celdas, colWidths=anchos, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9e2ff")), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9b2d6")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


c = [Paragraph("FonoKids — hoja de estudio", titulo), Paragraph("Lo más importante en una página", sub)]
c.append(Paragraph("<b>Qué es:</b> una aplicación web en forma de juego donde un niño de 6 a 9 años dice palabras frente al micrófono (y, si quiere, la cámara). "
                   "La IA escucha <b>cada sonido</b> de la palabra, anima al niño al instante y le muestra cómo mover la boca. "
                   "Es una herramienta de <b>apoyo y tamizaje</b>: <b>no diagnostica ni reemplaza al fonoaudiólogo</b>.", caja))

c.append(Paragraph("1. A quién ayuda y cómo", h1))
c += lista([
    "<b>Niños de 6 a 9 años</b> con dificultades de pronunciación (R, S, L, P…), por práctica en casa o en el aula, <b>entre sesiones</b> con el especialista.",
    "<b>Para el niño:</b> juego con la zorrita Fofo, voz amable, estrellas y pegatinas. <b>No ve porcentajes ni «incorrecto»</b>: a esa edad un número desmotiva; ve ánimo y cómo mover la boca.",
    "<b>Para el docente / profesional:</b> informe por sonido, posición, tipo de error y evolución (en la base de datos y en PDF).",
])

c.append(Paragraph("2. Cómo evalúa: el juego de entrada (tamizaje)", h1))
c.append(Paragraph("El niño nombra <b>5 dibujos</b> (denominación de dibujos) y el sistema <b>evalúa el fonema objetivo de cada palabra</b>, no la palabra entera. "
                   "En el test <b>no se corrige</b> al niño: solo se anota.", cuerpo))
c.append(tabla([
    ["Fonema", "Dibujo", "Fonema", "Dibujo"],
    ["/ɾ/ R suave", "pera 🍐", "/l/ L", "luna 🌙"],
    ["/r/ RR fuerte", "perro 🐶", "/p/ P", "pato 🦆"],
    ["/s/ S", "sapo 🐸", "", ""],
], [3.6 * cm, 3.6 * cm, 3.6 * cm, 3.6 * cm]))
c.append(Spacer(1, 2))
c += lista([
    "<b>Tipo de evaluación:</b> <b>tamizaje (screening) de pronunciación</b>; mira lo fonético (cómo se produce cada sonido) y clasifica errores como en lo fonológico. <b>No es un diagnóstico.</b>",
    "<b>Después:</b> solo se practican los sonidos que fallaron, con palabras de ese sonido (la R y la ɾ comparten el grupo R). Si no falló ninguno, sigue con sonidos aún no probados.",
])

c.append(Paragraph("3. Cómo funciona por dentro (la IA)", h1))
c.append(tabla([
    ["Pieza", "Qué hace"],
    ["wav2vec2 (modelo de voz)", "Alinea los sonidos esperados con el audio y da un <b>puntaje por sonido</b> (GOP: qué tan claro salió). Bajo −3 = a practicar. También reconoce los fonemas que oye."],
    ["Segunda opinión (transcriptor de español)", "Escribe lo que dijo el niño («folor» por «flor») para confirmar omisiones y adiciones, que el modelo de fonemas solo no distingue."],
    ["Control de calidad del audio", "Mide volumen, ruido y duración. Si el audio es malo <b>no acusa error</b>: dice «no concluyente» y pide repetir."],
    ["Cámara (opcional)", "Puntos de la cara (MediaPipe) y una red liviana que opina sobre los labios en segundo plano; <b>no decide</b>."],
    ["Voz de Fofo", "Piper (síntesis de voz en español)."],
], [4.8 * cm, 12.0 * cm]))
c.append(Spacer(1, 2))
c.append(Paragraph("<b>Cuatro tipos de error:</b> sustitución («lana» por «rana»), omisión («pato» por «plato»), adición («folor» por «flor») y distorsión (sonido alterado sin ser otro claro). "
                   "Siempre se dice <b>«posible»</b>: es una señal para el profesional, no un veredicto.", cuerpo))

c.append(Paragraph("4. Datos y privacidad", h1))
c += lista([
    "Base de datos <b>MySQL (XAMPP)</b>. Pide <b>consentimiento</b> del tutor; sin él no guarda nada. El audio solo se guarda con consentimiento y puede cifrarse.",
    "El niño se identifica por un nombre o apodo; los informes y borrados están protegidos con PIN del profesional. Se pueden <b>borrar los datos</b> del niño.",
])

c.append(Paragraph("5. Límites (decirlos con honestidad)", h1))
c += lista([
    "<b>Sin validación clínica:</b> no se ha medido con niños reales ni con especialistas, ni con distintos acentos y edades. Las pruebas internas usan voces sintéticas de adulto.",
    "Detecta mejor sustituciones; <b>omisiones, adiciones y distorsiones son más débiles</b>. M y N se confunden. Con ruido el resultado se vuelve «no concluyente».",
    "El micrófono y la cámara solo funcionan en <b>localhost o con HTTPS</b>: para tablets falta configurar HTTPS.",
])

c.append(Paragraph("6. Respuesta de 30 segundos", h1))
c.append(Paragraph("«FonoKids es un juego donde el niño dice palabras y la IA escucha cada sonido. Un tamizaje corto con 5 dibujos (ɾ, r, s, l, p) detecta qué sonidos le cuestan, "
                   "y la práctica trabaja solo esos. Anima sin mostrar números al niño, y le da al docente un informe por sonido. Es apoyo, no diagnóstico: "
                   "aún falta validarlo con niños y especialistas.»", caja))

SimpleDocTemplate(SALIDA, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.2 * cm, bottomMargin=1.1 * cm,
                  title="FonoKids — hoja de estudio", author="FonoKids").build(c)
print("PDF:", SALIDA)

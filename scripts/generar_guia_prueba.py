"""Genera «FonoKids_Guia_prueba_con_ninos.pdf»: una hoja ordenada para hacer la primera prueba con niños de verdad.
Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\generar_guia_prueba.py
"""
import os
import time

import matplotlib
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(BASE, "documentacion", "FonoKids_Guia_prueba_con_ninos.pdf")
ruta = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
pdfmetrics.registerFont(TTFont("DV", os.path.join(ruta, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DV-B", os.path.join(ruta, "DejaVuSans-Bold.ttf")))

est = getSampleStyleSheet()
MORADO = colors.HexColor("#3b2a7a")
cuerpo = ParagraphStyle("c", parent=est["Normal"], fontName="DV", fontSize=9.4, leading=13.2, spaceAfter=3)
chico = ParagraphStyle("s", parent=cuerpo, fontSize=7.8, leading=10.5, textColor=colors.HexColor("#52606d"))
titulo = ParagraphStyle("t", parent=est["Title"], fontName="DV-B", fontSize=19, leading=24, textColor=MORADO, spaceAfter=2)
sub = ParagraphStyle("st", parent=cuerpo, fontSize=10.5, textColor=colors.HexColor("#52606d"), spaceAfter=8)
h1 = ParagraphStyle("h1", parent=est["Heading1"], fontName="DV-B", fontSize=12.6, leading=16, textColor=MORADO, spaceBefore=9, spaceAfter=3)
caja = ParagraphStyle("cj", parent=cuerpo, backColor=colors.HexColor("#fff7d6"), borderColor=colors.HexColor("#ffd84d"), borderWidth=1, borderPadding=6, spaceBefore=4, spaceAfter=7)
vi = ParagraphStyle("v", parent=cuerpo, leftIndent=14, bulletIndent=3, spaceAfter=1.5)


def lista(items, marca="•"):
    return [Paragraph(i, vi, bulletText=marca) for i in items]


def tabla(filas, anchos):
    celdas = [[Paragraph(str(c), ParagraphStyle("tc", parent=cuerpo, fontSize=8.5, leading=11, fontName="DV-B" if i == 0 else "DV")) for c in f] for i, f in enumerate(filas)]
    t = Table(celdas, colWidths=anchos, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9e2ff")), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9b2d6")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def pie(canvas, doc):
    canvas.saveState()
    canvas.setFont("DV", 7.5)
    canvas.setFillColor(colors.HexColor("#7b8794"))
    canvas.drawString(1.8 * cm, 1.0 * cm, "FonoKids — guía de la primera prueba con niños.")
    canvas.drawRightString(A4[0] - 1.8 * cm, 1.0 * cm, f"Página {doc.page}")
    canvas.restoreState()


c = [Paragraph("Primera prueba con niños", titulo), Paragraph("Guía corta y ordenada para el docente o evaluador", sub)]
c.append(Paragraph("<b>Objetivo de esta prueba:</b> no medir al niño, sino <b>ver cómo usa la aplicación</b>: si la entiende sin ayuda, si le gusta, "
                   "dónde se confunde y si la voz y la cámara funcionan en su entorno. Es una prueba de <b>usabilidad</b>, no una evaluación clínica.", caja))

c.append(Paragraph("1. Antes (15 minutos)", h1))
c += lista([
    "<b>Autorización.</b> Pedir por escrito al padre, madre o tutor su permiso (la aplicación también lo pide antes de la evaluación). Explicar que <b>no es un diagnóstico</b> y que pueden pedir que se borren los datos.",
    "<b>Un solo computador.</b> Usar el mismo computador donde corre FonoKids. Los navegadores <b>solo dejan usar el micrófono y la cámara en «localhost» o en HTTPS</b>: si el niño entra desde una tablet o un celular por la red, el micrófono no funcionará. (Para eso hace falta configurar HTTPS: queda pendiente.)",
    "<b>Encender todo:</b> doble clic en <b>iniciar_fonokids.bat</b> (enciende MySQL, el servidor y la web). Esperar a que abra <b>http://localhost:5173</b>; los modelos tardan cerca de 1 minuto. Para terminar: <b>cerrar_fonokids.bat</b>.",
    "<b>Ambiente.</b> Un lugar <b>tranquilo</b> (el ruido es el principal enemigo del análisis), con el volumen del computador al medio y el micrófono a unos 20–30 cm de la boca. Si es posible, una cámara con buena luz.",
    "<b>Probar solo.</b> Hacer usted el recorrido completo una vez (nombre, juego de entrada, una ronda de práctica) para verificar que se oye a Fofo y que el micrófono responde.",
], "☐")

c.append(Paragraph("2. Durante (10 a 15 minutos por niño)", h1))
c.append(tabla([
    ["Momento", "Qué hacer", "Qué decirle al niño"],
    ["Bienvenida (1 min)", "Sentarse a su lado, sin tocar el computador.", "«Vamos a jugar con una zorrita que se llama Fofo.»"],
    ["Nombre y juego de entrada (3 min)", "Dejar que escriba su nombre y que juegue los 5 dibujos. <b>No ayudar</b> salvo que se bloquee más de 20 segundos.", "«Haz lo que Fofo te diga.»"],
    ["Mapa y práctica (5 min)", "Que toque el círculo que brilla y juegue una ronda de 5 palabras.", "«¿Qué quieres tocar?»"],
    ["Cómo se dice (2 min, opcional)", "Que pruebe una letra con su adivinanza.", "—"],
    ["Cierre (1 min)", "Fijarse si pide jugar otra vez.", "«¿Te gustó? ¿Quieres seguir?»"],
], [3.7 * cm, 8.3 * cm, 5.0 * cm]))
c.append(Spacer(1, 3))
c.append(Paragraph("Si el niño se cansa, se frustra o pide parar, <b>se para</b>. La aplicación sugiere un descansito tras unos 8 minutos seguidos.", cuerpo))

c.append(Paragraph("3. Qué observar (anotar sí / no y una nota corta)", h1))
c.append(tabla([
    ["Señal", "Qué indica"],
    ["¿Entendió qué hacer solo, con la voz de Fofo?", "Si las instrucciones habladas funcionan sin que un adulto explique."],
    ["¿Tocó el botón verde sin que se lo digan?", "Si el botón de hablar es evidente."],
    ["¿Sonrió, se rió o quiso repetir?", "Si el juego engancha."],
    ["¿Se quedó quieto más de 15 segundos? ¿En qué pantalla?", "Dónde se pierde o se aburre."],
    ["¿Habló cuando Fofo todavía hablaba?", "Si la voz se solapa con el niño."],
    ["¿Pidió «¡Ayúdame!» o «No me la sé»? ¿Con qué dibujos?", "Qué dibujos no reconoce (vocabulario) y habría que cambiar."],
    ["¿Se frustró cuando salió «¡Casi!»?", "Si la devolución es amable de verdad."],
    ["¿Falló el micrófono, la cámara o la voz?", "Problemas técnicos del entorno."],
    ["¿Algo que dijo el niño y no esperábamos?", "Lo más valioso: sorpresas de uso."],
], [8.2 * cm, 8.8 * cm]))

c.append(Paragraph("4. Preguntas para el niño al final (en voz sencilla)", h1))
c += lista([
    "«¿Qué fue lo que más te gustó?» · «¿Qué fue lo que menos te gustó?»",
    "«¿Hubo algo que no entendiste?» · «¿Quieres jugar otra vez mañana?»",
    "Si no responde con palabras, observar: ¿pide el computador? ¿se despide de Fofo?",
])

c.append(Paragraph("5. Después (10 minutos)", h1))
c += lista([
    "Anotar enseguida lo observado, <b>sin nombre completo del niño</b> (usar un código o su apodo).",
    "Si hizo la evaluación: los resultados quedan guardados en MySQL (tablas <i>eval_</i>). Son <b>sugerencias</b> de la IA para que un profesional las revise; <b>no se comunican a la familia como diagnóstico</b>.",
    "Cerrar con <b>cerrar_fonokids.bat</b> y, si el tutor lo pide, eliminar los datos del niño.",
    "Contar cuántos niños probaron, cuántos terminaron sin ayuda y las 3 cosas que más se repitieron en las observaciones: eso decide qué mejorar primero.",
], "☐")

c.append(Paragraph("6. Problemas frecuentes", h1))
c.append(tabla([
    ["Si pasa esto…", "Probar esto"],
    ["No se oye a Fofo", "Revisar el botón 🔊 de arriba a la derecha (puede estar apagado) y el volumen del computador. El servidor tiene que estar encendido."],
    ["«Necesito tu micrófono»", "Dar permiso al micrófono en el candado de la barra del navegador y recargar con F5. Tiene que ser http://localhost:5173."],
    ["Dice «No te oí bien» muchas veces", "Hay ruido o el niño está lejos o habla muy bajo. Acercar el micrófono y bajar el ruido."],
    ["Una página en blanco o error", "Ejecutar cerrar_fonokids.bat y luego iniciar_fonokids.bat; esperar 1 minuto."],
    ["Dice «MySQL no está encendido» en Evaluación", "Iniciar con iniciar_fonokids.bat (enciende MySQL de XAMPP)."],
], [5.2 * cm, 11.8 * cm]))

c.append(Spacer(1, 6))
c.append(Paragraph("<b>Recuerde:</b> los resultados de la IA son <b>posibles</b> y no tienen validación clínica. En esta primera prueba lo importante es aprender "
                   "cómo juegan los niños, no medir cuánto saben.", caja))
c.append(Paragraph(f"Documento generado el {time.strftime('%d/%m/%Y')}.", chico))

SimpleDocTemplate(SALIDA, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.5 * cm, bottomMargin=1.6 * cm,
                  title="FonoKids — primera prueba con niños", author="FonoKids").build(c, onFirstPage=pie, onLaterPages=pie)
print("PDF:", SALIDA)

"""Genera el PDF «FonoKids: guía y preguntas frecuentes para el docente» (documentacion/FonoKids_Guia_para_el_docente.pdf).

Todo lo que dice el PDF sale de lo que la aplicación hace de verdad hoy y de las pruebas que se hicieron; lo que NO está validado se dice tal cual.
Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\generar_guia_docente.py [aciertos_audios total_audios]
"""
import os
import sys
import time

import matplotlib
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(BASE, "documentacion", "FonoKids_Guia_para_el_docente.pdf")
ACIERTOS = int(sys.argv[1]) if len(sys.argv) > 2 else 16
TOTAL = int(sys.argv[2]) if len(sys.argv) > 2 else 20

ruta_fuentes = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
pdfmetrics.registerFont(TTFont("DV", os.path.join(ruta_fuentes, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DV-B", os.path.join(ruta_fuentes, "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DV-I", os.path.join(ruta_fuentes, "DejaVuSans-Oblique.ttf")))

est = getSampleStyleSheet()
MORADO = colors.HexColor("#3b2a7a")
cuerpo = ParagraphStyle("c", parent=est["Normal"], fontName="DV", fontSize=9.6, leading=13.6, spaceAfter=4)
chico = ParagraphStyle("s", parent=cuerpo, fontSize=8, leading=11, textColor=colors.HexColor("#52606d"))
titulo = ParagraphStyle("t", parent=est["Title"], fontName="DV-B", fontSize=21, leading=26, textColor=MORADO, spaceAfter=2)
sub = ParagraphStyle("st", parent=cuerpo, fontSize=11, textColor=colors.HexColor("#52606d"), spaceAfter=10)
h1 = ParagraphStyle("h1", parent=est["Heading1"], fontName="DV-B", fontSize=14, leading=18, textColor=MORADO, spaceBefore=12, spaceAfter=5)
h2 = ParagraphStyle("h2", parent=est["Heading2"], fontName="DV-B", fontSize=10.6, leading=14, textColor=colors.HexColor("#1f2933"), spaceBefore=7, spaceAfter=2)
pregunta = ParagraphStyle("q", parent=cuerpo, fontName="DV-B", textColor=MORADO, spaceBefore=6, spaceAfter=1)
caja = ParagraphStyle("cj", parent=cuerpo, backColor=colors.HexColor("#fff7d6"), borderColor=colors.HexColor("#ffd84d"), borderWidth=1, borderPadding=6, spaceBefore=6, spaceAfter=8)
viñeta = ParagraphStyle("v", parent=cuerpo, leftIndent=14, bulletIndent=4, spaceAfter=2)


def P(t, e=cuerpo):
    return Paragraph(t, e)


def lista(items):
    return [Paragraph(i, viñeta, bulletText="•") for i in items]


def tabla(filas, anchos, cab=True):
    celdas = [[Paragraph(str(c), ParagraphStyle("tc", parent=cuerpo, fontSize=8.6, leading=11.4, fontName="DV-B" if (cab and i == 0) else "DV")) for c in f] for i, f in enumerate(filas)]
    t = Table(celdas, colWidths=anchos, repeatRows=1 if cab else 0)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9e2ff") if cab else colors.white), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9b2d6")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]))
    return t


def pie(canvas, doc):
    canvas.saveState()
    canvas.setFont("DV", 7.5)
    canvas.setFillColor(colors.HexColor("#7b8794"))
    canvas.drawString(1.8 * cm, 1.0 * cm, "FonoKids — guía para el docente. Herramienta de apoyo a la práctica; no es un diagnóstico clínico.")
    canvas.drawRightString(A4[0] - 1.8 * cm, 1.0 * cm, f"Página {doc.page}")
    canvas.restoreState()


c = []
c += [P("FonoKids", titulo), P("Documento de estudio completo: objetivo, para qué sirve, dónde ayuda la IA y preguntas frecuentes", sub)]
c.append(P("<b>En una frase:</b> FonoKids es una aplicación web, en forma de juego, donde un niño dice palabras frente al micrófono (y, si quiere, la cámara) y la "
           "inteligencia artificial escucha cómo pronuncia cada sonido, le da una devolución amable al instante y deja información para que un profesional pueda "
           "ver qué sonidos le cuestan. Sirve para <b>practicar entre sesiones</b> y para <b>orientar la evaluación</b>; no la reemplaza.", caja))

# ------------------------------------------------------------------ 0
c.append(P("0. El problema, el objetivo y para qué sirve", h1))
c.append(P("<b>El problema.</b> Muchos niños de 6 a 9 años dicen mal algunos sonidos (R, S, L, P…). El fonoaudiólogo los atiende pocas veces al mes y entre sesiones <b>falta práctica guiada</b>: "
           "repetir sin ganas aburre, y un adulto sin formación no sabe decir <b>qué sonido</b> falló ni <b>cómo corregirlo</b>. Además, evaluar sonido por sonido a mano consume mucho tiempo del profesional."))
c.append(P("<b>Objetivo general.</b> Apoyar la práctica y la evaluación inicial de la pronunciación infantil en español con un juego guiado que analiza cada sonido con inteligencia artificial.", caja))
c.append(P("<b>Objetivos específicos:</b>"))
c += lista([
    "Aplicar un <b>tamizaje corto</b> (5 dibujos: /ɾ/, /r/, /s/, /l/ y /p/) que evalúe <b>el fonema objetivo de cada palabra</b> y detecte qué sonidos le cuestan al niño.",
    "<b>Practicar solo los sonidos que fallaron</b>, con palabras con dibujo, devolución amable inmediata y cómo mover la boca.",
    "<b>Mantener la motivación</b> del niño (juego, mascota, estrellas, pegatinas) sin mostrarle métricas.",
    "Dejar <b>evidencia ordenada para el profesional</b>: sonido, posición, tipo de error (sustitución, omisión, distorsión, adición) y evolución en el tiempo.",
    "Cuidar la <b>privacidad</b> (consentimiento del tutor, datos en MySQL local, audio opcional y cifrable) y ser <b>honesto con los límites</b> (sin validación clínica).",
])
c.append(P("¿Dónde interviene la inteligencia artificial?", h2))
c.append(tabla([
    ["Momento", "Qué hace la IA", "Qué NO es IA (reglas que programamos)"],
    ["El niño dice la palabra", "<b>wav2vec2</b> alinea cada sonido esperado con el audio y da un puntaje por sonido; reconoce qué fonemas oyó. Un <b>transcriptor de español</b> escribe lo dicho como segunda opinión. Un <b>detector de voz</b> (Silero) separa voz de silencio y ruido.", "El corte «bajo −3 = a practicar», el control de calidad del audio y la decisión de no acusar si el audio es malo."],
    ["Clasificar el error", "Se compara lo esperado con lo oído (fonemas y letras).", "Las reglas de prudencia: tipo de error, posición, nivel de evidencia y estados «posible…», «no concluyente», «requiere revisión»."],
    ["La cámara (opcional)", "Puntos de la cara (<b>MediaPipe / HRNet</b>) y una red liviana (CNN) que opina sobre los labios <b>en segundo plano</b>.", "No decide nada: solo guarda una segunda opinión."],
    ["Hablarle al niño", "<b>Piper</b>: voz sintética en español para Fofo.", "Qué dice Fofo, el orden de la práctica, el repaso espaciado y los premios."],
    ["El informe", "—", "Todo: perfil por sonido, evolución y PDF; lo arma el programa a partir de los datos guardados."],
], [3.2 * cm, 7.6 * cm, 6.2 * cm]))
c.append(Spacer(1, 3))
c.append(P("<b>En una línea:</b> la IA <b>escucha y puntúa cada sonido</b>; las reglas que programamos <b>deciden con prudencia</b> qué hacer con eso; el profesional <b>revisa y confirma</b>.", cuerpo))

# ------------------------------------------------------------------ 1
c.append(P("1. ¿Para qué niños es?", h1))
c += [P("<b>Está pensada para:</b>")] + lista([
    "Niños de <b>6 a 9 años</b> (el diseño y las pruebas se hicieron pensando sobre todo en 6 y 7) que hablan <b>español</b> y todavía tienen dificultades para pronunciar algunos sonidos: por ejemplo la R, la RR, la S, la L, la D, la G o grupos como «pl», «br», «fl».",
    "Niños que ya tienen o podrían tener una dislalia funcional (cambian, omiten o deforman algunos sonidos) y necesitan <b>practicar más</b> de lo que permiten las sesiones con el especialista.",
    "Niños que aún no leen bien: todo está guiado con dibujos, la voz de la mascota Fofo y botones grandes; casi no hay que leer.",
])
c += [P("<b>No está pensada para:</b>")] + lista([
    "Problemas <b>físicos u orgánicos</b> (frenillo, paladar hendido, problemas de audición, parálisis, etc.): la aplicación no los resuelve ni los diagnostica.",
    "<b>Reemplazar</b> la evaluación ni el tratamiento de un fonoaudiólogo. Avisa que no reemplaza al profesional.",
    "Niños menores de 5 años ni mayores de 9: no se probó con esas edades.",
    "Otros idiomas, ni trastornos del lenguaje (vocabulario, gramática) o de la fluidez (tartamudez).",
])

# ------------------------------------------------------------------ 2
c.append(P("2. ¿Cómo ayuda?", h1))
c += lista([
    "<b>Más práctica, con ganas.</b> El niño juega: ve un dibujo, dice la palabra, gana estrellas y pegatinas, y Fofo lo felicita. Los niños suelen cansarse de repetir; aquí cada palabra es un pequeño reto.",
    "<b>Devolución inmediata.</b> En unos segundos le dice si la palabra salió bien y, si no, qué sonido conviene mejorar y cómo mover la boca (con un video de referencia). Un padre sin formación no puede dar esa devolución.",
    "<b>Ordena la práctica.</b> Un juego de entrada de 5 dibujos (los fonemas /ɾ/, /r/, /s/, /l/ y /p/) marca en un mapa qué sonidos practicar; después se practican <b>solo los que fallaron</b>. Las palabras ya logradas se vuelven a proponer a los 2, 4, 7 y 14 días (repaso espaciado).",
    "<b>Deja evidencia para el profesional.</b> En el módulo de evaluación guarda cada producción con su análisis, para que el especialista vea <b>qué sonido</b> falló, <b>cómo</b> (sustitución, omisión, distorsión o adición) y en qué posición de la palabra.",
    "<b>Es amable.</b> El niño nunca ve «mal» ni «incorrecto»: ve ánimo. Lo clínico queda fuera de su vista.",
])

c.append(P("¿Por qué el niño no ve métricas ni porcentajes?", h2))
c += lista([
    "<b>No significan nada para él.</b> A los 6 a 9 años un «60 %» o un «puntaje» no se entiende, y puede asustar o hacer que se compare con otros niños.",
    "<b>Lo que sí lo motiva</b> es verlo, tocarlo y oírlo: estrellas, pegatinas con los dibujos de las palabras que dijo bien, la voz de Fofo y una barra que crece («ya sabes 12 de 98 palabras»). Es progreso, no un número técnico.",
    "<b>Etiquetas como «mal», «incorrecto» o «tienes un problema» bajan la autoestima.</b> Por eso solo ve ánimo y qué hacer: «¡Casi! Mira cómo se hace».",
    "<b>Las métricas son para el profesional.</b> Los puntajes, los tipos de error, la evidencia y el nivel de confianza quedan guardados para el especialista. Además, la «confianza» no es una probabilidad clínica; mostrarla sin contexto confundiría a los padres.",
    "En resumen: <b>el niño ve juego; el profesional ve datos.</b>",
])

# ------------------------------------------------------------------ 3
c.append(P("3. ¿Qué detecta y cómo?", h1))
c.append(P("La aplicación <b>no se limita a reconocer la palabra</b>. Analiza <b>cada sonido</b> de la palabra. Esto es lo que mide:"))
c.append(tabla([
    ["Qué", "Cómo"],
    ["Calidad de la grabación", "Mide volumen, saturación, ruido de fondo, duración y si hay voz. Si el audio es malo <b>no marca error</b>: lo declara «no concluyente» y pide repetir."],
    ["Puntaje de cada sonido", "Con un modelo de voz (wav2vec2) alinea los sonidos esperados con el audio y da un puntaje por sonido (GOP: qué tan claro salió)."],
    ["Qué sonido parece haber dicho", "El mismo modelo reconoce los fonemas que oye y se compara con los esperados."],
    ["Segunda opinión", "Un transcriptor de español que escribe letras: si el niño dice «folor» por «flor» o «libo» por «libro», lo escribe así. Sirve para confirmar omisiones y adiciones, que el modelo de fonemas solo no distingue."],
    ["Cuatro tipos de error", "<b>Sustitución</b> (dice «lana» por «rana»), <b>omisión</b> («pato» por «plato»), <b>adición</b> («folor» por «flor») y <b>distorsión</b> (sonido alterado sin ser otro claro)."],
    ["Posición y evidencia", "Indica en qué posición (inicial, medial, final) ocurrió y deja escrita la evidencia y un nivel de confianza."],
], [4.2 * cm, 12.8 * cm]))
c.append(Spacer(1, 4))
c.append(P("<b>Estados de cada producción:</b> correcta · posible sustitución · posible omisión · posible distorsión · posible adición · no concluyente · requiere revisión profesional. "
           "Siempre dice «posible»: es una señal para el profesional, no un veredicto.", cuerpo))
c.append(P("<b>Fonemas:</b> p, b, m, f, t, d, s, n, l, vibrante simple /ɾ/ («pero») y múltiple /r/ («perro»), ñ, ch, y/ll, k, g, j, y grupos consonánticos (pl, bl, fl, cl, gl, pr, br, fr, cr, gr, tr, dr). "
           "Un banco de unas 110 palabras con dibujo, ordenadas por fonema y por posición en la palabra (inicial, medial, final), sin forzar posiciones que no existen en español.", cuerpo))

c.append(P("¿Qué tipo de evaluación es?", h2))
c.append(P("El juego de entrada es un <b>tamizaje (screening) de pronunciación</b>: una prueba corta, con pocos dibujos, para detectar <b>qué sonidos le cuestan al niño</b>. "
           "<b>No es un diagnóstico.</b> Según lo que se mire, se habla de:", cuerpo))
c += lista([
    "<b>Tamizaje o screening de pronunciación:</b> prueba rápida para ver si hay algo que revisar. Es lo que hace el juego de entrada.",
    "<b>Evaluación fonética (articulatoria):</b> mira cómo el niño produce cada sonido, uno por uno, con <b>denominación de dibujos</b> (el niño nombra lo que ve).",
    "<b>Evaluación fonológica:</b> mira los patrones de error: sustituir un sonido por otro, omitirlo, distorsionarlo o agregar uno. Es lo que clasifica el módulo de Evaluación Inteligente.",
])
c.append(P("<b>Pruebas parecidas</b> que existen (mencionadas de memoria; confirmar con el docente cuál usan y cómo citarla): PLON-R, Registro Fonológico Inducido (Monfort) y TEPROSIF-R. "
           "FonoKids se parece a ellas, pero <b>no es ninguna de ellas</b>: tiene menos dibujos y no está validada.", cuerpo))

c.append(P("¿Por qué tantos sonidos (letras) distintos?", h2))
c += lista([
    "<b>Cada niño falla unos sonidos y otros no.</b> El español tiene 5 vocales y 17 consonantes. Un niño puede decir bien la P y la M y cambiar la R por la L; para saber cuál es su caso hay que mirar <b>sonido por sonido</b>, no solo «si dijo la palabra».",
    "<b>La posición cuenta.</b> El mismo niño puede decir bien la S al inicio («sol») y omitirla al final («dos»). Por eso, cuando es posible, cada sonido se prueba en posición inicial, media y final; sin forzar posiciones que en español no existen (no hay /ñ/ ni /ch/ al final de una palabra).",
    "<b>Sonido no es letra.</b> La C suena /k/ en «casa» y /s/ en «cebra»; la G suena /g/ en «gato» y /x/ en «gelatina»; la V suena /b/; la LL y la Y suenan igual. Por eso la aplicación trabaja con <b>sonidos</b> (fonemas), y distingue la R simple de «pero» de la múltiple de «perro».",
    "<b>Los grupos de consonantes</b> (pl, br, fl, tr, gr…) son lo último que se aprende y donde más se omiten o se agregan sonidos («pato» por «plato», «folor» por «flor»).",
    "<b>Pero al niño no se le pide todo a la vez.</b> El juego de entrada tiene solo <b>5 palabras</b> (un dibujo por cada fonema evaluado: /ɾ/ «pera», /r/ «perro», /s/ «sapo», /l/ «luna» y /p/ «pato») para que no se canse. El resto de los sonidos están en el mapa y en «Cómo se dice», y se evalúan poco a poco. El banco completo existe para el módulo de evaluación.",
])

# ------------------------------------------------------------------ 4
c.append(P("4. Cómo es una sesión", h1))
c += lista([
    "<b>Juego de entrada (5 dibujos).</b> El niño elige con qué dibujo empezar, Fofo le pregunta «¿qué animalito es?», y él lo dice. Si no sabe, Fofo se lo explica. Al final Fofo le cuenta en simple qué vio (por ejemplo «la R sonó como L»).",
    "<b>Mapa de sonidos.</b> Marca ⭐ lo que dijo bien y 💪 lo que debe practicar; luego se practica cada sonido (palabras con dibujo, rayos de luz, pegatinas).",
    "<b>Cómo se dice.</b> Cada letra con su dibujo y un video de cómo mover la boca; las consonantes tienen una adivinanza con el micrófono.",
    "<b>Gimnasia de la boca.</b> Ejercicios de labios, lengua y soplo, que dicen qué trabajan y con qué sonidos ayudan.",
    "<b>Evaluación.</b> Cuatro actividades: repetir palabras, nombrar dibujos, repetir frases y hablar libremente. Requiere la <b>autorización del padre, madre o tutor</b>.",
])

# ------------------------------------------------------------------ 5
c.append(P("5. Qué tan bien funciona (cifras honestas)", h1))
c.append(tabla([
    ["Prueba", "Resultado", "Cómo leerlo"],
    ["Modelo de cámara (puntos de la cara) en validación", "94,5 % de acierto de la palabra exacta", "Es optimista: las voces de validación también están en el entrenamiento."],
    ["El mismo modelo con grabaciones reales hechas en la app", "Acertó muy poco (1 de 10 y 3 de 12 clips)", "Por eso la cámara <b>no decide</b> el resultado; solo guarda una segunda opinión."],
    ["Clasificador de audio en validación", "97,4 % (58 clases)", "También con voces compartidas; no validado con voces nuevas."],
    [f"Módulo de evaluación con {TOTAL} audios de referencia", f"{ACIERTOS} de {TOTAL} bien clasificados, repetible", "Son <b>voces sintéticas de adulto</b> y el sistema se ajustó mirando estos mismos audios: la cifra es <b>optimista</b>. Prueba que el motor funciona, no el rendimiento con niños."],
], [5.6 * cm, 5.2 * cm, 6.2 * cm]))
c.append(Spacer(1, 4))
c.append(P("<b>Importante:</b> el sistema <b>no tiene validación clínica</b>. No se ha medido con niños reales, con especialistas ni con distintos acentos o edades. "
           "La «confianza» que muestra es el <b>nivel de evidencia de la herramienta</b>, no la probabilidad de que el niño tenga un trastorno.", caja))

# ------------------------------------------------------------------ 6
c.append(P("6. Preguntas que puede hacer el docente", h1))
QA = [
    ("¿Por qué evalúa tantos sonidos y letras distintos?",
     "Porque cada niño falla unos sonidos y otros no, y hay que verlos uno por uno y en distintas posiciones de la palabra (el mismo niño puede decir bien la S de «sol» y omitirla en «dos»). Además, sonido no es letra: la C, la G y la V cambian de sonido según la palabra. Pero al niño no se le pide todo junto: el juego de entrada tiene solo 5 palabras y el resto se trabaja poco a poco."),
    ("¿Por qué el niño no ve porcentajes ni métricas?",
     "Porque a esa edad no los entiende y pueden asustarlo o llevarlo a compararse. Lo que lo motiva son las estrellas, las pegatinas, la voz de Fofo y una barra de progreso. Las métricas (puntajes, tipos de error, evidencia) son para el profesional y quedan guardadas para él."),
    ("¿Esto diagnostica un trastorno del habla?",
     "No. Detecta <b>posibles</b> dificultades de pronunciación y las organiza; el diagnóstico es del fonoaudiólogo. Todos los resultados son «posibles» y se pueden revisar y corregir."),
    ("¿Reemplaza al fonoaudiólogo o a las sesiones?",
     "No. Es un apoyo para practicar entre sesiones y para ahorrar tiempo de evaluación al profesional, que revisa lo que la IA sugiere."),
    ("¿Qué edad tiene que tener el niño?",
     "De 6 a 9 años. Se diseñó y probó pensando en 6 y 7. No se probó con menores ni con mayores."),
    ("¿Sirve para niños que todavía no saben leer?",
     "Sí: todo va con dibujos, la voz de Fofo y botones grandes. Fofo dice las instrucciones en voz alta."),
    ("¿Qué problemas detecta exactamente?",
     "Errores de articulación por sonido: sustituciones, omisiones, adiciones y posibles distorsiones, indicando el sonido, la posición en la palabra y la evidencia."),
    ("¿Qué NO detecta?",
     "Problemas físicos (frenillo, paladar), de audición, de vocabulario, de gramática o de fluidez. Tampoco mide con precisión las distorsiones finas (como el escape lateral de aire) ni distingue de forma fiable la R simple de la múltiple: esos casos quedan «para revisión profesional»."),
    ("¿Por qué a veces dice «requiere revisión» o «no concluyente»?",
     "Por prudencia. Si el audio tiene ruido o es muy bajo, dice «no concluyente» y pide repetir; no acusa de error. Si los dos modelos no coinciden, o el caso es de los que la IA no puede confirmar sola, pide que lo escuche un profesional."),
    ("¿Qué significa el nivel de confianza?",
     "Es qué tanta evidencia acústica reunió la herramienta para esa decisión. No es una probabilidad clínica. Un valor alto no significa que el niño «tenga un problema»."),
    ("¿Se equivoca?",
     f"Sí. En la prueba con audios de referencia acertó {ACIERTOS} de {TOTAL} (cifra optimista, ver sección 5). Falla sobre todo con grupos de consonantes y con omisiones. Por eso el profesional puede confirmar o corregir cada resultado y por eso no se declara precisión clínica."),
    ("¿Cómo sé que está bien hecho?",
     "Tiene pruebas automáticas (más de 85 entre interfaz y servidor), una prueba con audios de referencia contra los modelos reales y una guía de limitaciones. Lo que falta es la <b>validación con especialistas y con niños reales</b>, que es el siguiente paso."),
    ("¿Qué datos guarda del niño?",
     "Nombre (o apodo), edad, resultados de cada palabra y, solo con autorización del tutor, los audios. No guarda fotos de la cara."),
    ("¿Quién puede escuchar los audios?",
     "Solo el profesional con un PIN. Los audios se pueden guardar cifrados, y el profesional puede eliminar los audios o todos los datos de un niño."),
    ("¿Se usan las grabaciones para entrenar la IA?",
     "No. No se usa ninguna grabación para entrenar modelos sin autorización específica."),
    ("¿Qué inteligencia artificial usa?",
     "Modelos de voz de Meta (wav2vec2) para analizar cada sonido, un transcriptor de español (Apache-2.0), un detector de voz, un modelo propio que mira los movimientos de la cara, y una voz sintética (Piper) para Fofo. El análisis y las reglas de decisión las programamos nosotros."),
    ("¿Cuánto dura una sesión?",
     "El juego de entrada son 5 palabras (2 a 3 minutos). Las rondas de práctica son de 5 palabras. Está pensado para ratos cortos."),
    ("¿Cómo se ve que el niño mejora?",
     "Cada evaluación queda guardada con su fecha y el sistema muestra el porcentaje de producciones correctas por sesión y por fonema, para comparar entre evaluaciones. Hace falta evaluar varias veces para ver una tendencia."),
    ("¿Se puede usar en casa?",
     "Sí, con la autorización y la supervisión de un adulto. Conviene un lugar tranquilo y un micrófono decente: el ruido es el enemigo principal."),
    ("¿Qué falta por hacer?",
     "Validar con fonoaudiólogos y con niños reales de las edades objetivo; medir por acento, edad y calidad de audio; mejorar la detección de omisiones, adiciones y distorsiones finas; y una pantalla de revisión para el profesional más completa."),
]
for q, r in QA:
    c.append(KeepTogether([P("¿" + q.lstrip("¿") if not q.startswith("¿") else q, pregunta), P(r)]))

# ------------------------------------------------------------------ 7
c.append(P("7. Cómo explicarlo en 30 segundos", h1))
c.append(P("«FonoKids es un juego donde el niño dice palabras frente al micrófono y la inteligencia artificial escucha cada sonido. Le da ánimo al instante y le muestra cómo mover la boca; "
           "y le guarda al profesional una ficha de qué sonidos le cuestan, con evidencia y en qué parte de la palabra. No diagnostica ni reemplaza al fonoaudiólogo: "
           "lo ayuda a practicar más y a evaluar mejor. Todavía falta validarlo con especialistas y con niños reales.»", caja))
c.append(P(f"Documento generado el {time.strftime('%d/%m/%Y')} a partir del estado actual del proyecto.", chico))

SimpleDocTemplate(SALIDA, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm, bottomMargin=1.7 * cm,
                  title="FonoKids — guía para el docente", author="FonoKids").build(c, onFirstPage=pie, onLaterPages=pie)
print("PDF:", SALIDA)

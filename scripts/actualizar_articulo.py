"""Actualiza documentacion/articulo/Articulo_FonoKids_borrador.docx a la versión actual de FonoKids (evaluación orientativa con informe de audio y video).
Parte SIEMPRE de la copia del original en D:/backups/Articulo_FonoKids_borrador_original.docx y guarda el resultado en su lugar (un solo documento).
Cambia solo texto, tablas, referencias y la Figura 1 (esquema); quita iconos y emojis. Las cifras salen de las pruebas hechas con los datos del proyecto.
Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\actualizar_articulo.py"""
import copy
import io
import os
import re
import shutil
import sys
import zipfile

from lxml import etree

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts", "_tmp"))
from doc_util import W, fmt, wilson  # noqa: E402

ORIGEN = "D:/backups/Articulo_FonoKids_borrador_original.docx"
DESTINO = os.path.join(RAIZ, "documentacion", "articulo", "Articulo_FonoKids_borrador.docx")
TMP = os.path.join(RAIZ, "scripts", "_tmp", "doc", "art_v2")
XML = "{http://www.w3.org/XML/1998/namespace}space"
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\uFE0F\u200D\u20E3]")

root = None


def norm(t):
    return re.sub(r"\s+", " ", t).strip()


def texto(p):
    return "".join(t.text or "" for t in p.iter(W + "t"))


def runs_con_texto(p):
    return [r for r in p.iter(W + "r") if r.find(W + "t") is not None]


def poner(p, nuevo):
    rs = runs_con_texto(p)
    base = rs[0]
    for r in rs[1:]:
        r.getparent().remove(r)
    for t in base.findall(W + "t")[1:]:
        base.remove(t)
    t = base.find(W + "t")
    t.text = nuevo
    t.set(XML, "preserve")


def poner_con_titulo(p, titulo, resto):
    rs = runs_con_texto(p)
    if len(rs) < 2:
        poner(p, f"{titulo} {resto}")
        return
    for r in rs[2:]:
        r.getparent().remove(r)
    for r, tx in zip(rs[:2], (titulo + " ", resto)):
        for t in r.findall(W + "t")[1:]:
            r.remove(t)
        t = r.find(W + "t")
        t.text = tx
        t.set(XML, "preserve")


def todos():
    return list(root.iter(W + "p"))


def buscar(prefijo, nth=0):
    hallados = [p for p in todos() if norm(texto(p)).startswith(norm(prefijo))]
    if len(hallados) <= nth:
        raise KeyError(f"No se encontró el párrafo: {prefijo[:60]}")
    return hallados[nth]


def cambiar(prefijo, nuevo, nth=0):
    poner(buscar(prefijo, nth), nuevo)


def cambiar_desde(prefijo, marca, nuevo_final):
    """Conserva el párrafo hasta `marca` y reemplaza lo que sigue."""
    p = buscar(prefijo)
    t = texto(p)
    assert marca in t, marca
    poner(p, t[:t.index(marca)] + nuevo_final)


def reemplazar(prefijo, viejo, nuevo):
    p = buscar(prefijo)
    t = texto(p)
    assert viejo in t, f"'{viejo}' no está en: {t[:60]}"
    poner(p, t.replace(viejo, nuevo))


def clonar_despues(p, nuevo):
    c = copy.deepcopy(p)
    poner(c, nuevo)
    p.addnext(c)
    return c


def quitar(p):
    p.getparent().remove(p)


def celda(inicio, nuevo):
    for tc in root.iter(W + "tc"):
        if norm("".join(x.text or "" for x in tc.iter(W + "t"))).startswith(norm(inicio)):
            poner(tc.find(W + "p"), nuevo)
            return
    raise KeyError(inicio)


# ------------------------------------------------------------------ figura 1 (esquema sin iconos ni emojis)
def figura():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    fig = plt.figure(figsize=(18.76, 6.13), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1876)
    ax.set_ylim(613, 0)
    ax.axis("off")

    def caja(x, y, w, h, txt, fondo, borde, tam=21):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=22", facecolor=fondo, edgecolor=borde, linewidth=3))
        ax.text(x + w / 2, y + h / 2, txt, ha="center", va="center", fontsize=tam, family="DejaVu Sans")

    def flecha(x0, y0, x1, y1):
        ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=28, linewidth=3, color="black"))

    xs, w = [160, 590, 1020], 380
    video = ["Cámara\n(video)", "HRNet/FAN\n68 puntos, 408 valores\npor fotograma", "TCN + Conformer\n(opinión de la boca)"]
    audio = ["Micrófono o archivo\n16 kHz", "Whisper + Silero VAD\nwav2vec 2.0\n(texto, fonemas y GOP)", "Clasificador de audio\n(opinión)"]
    for i in range(3):
        caja(xs[i], 15, w, 150, video[i], "#d8f0ec", "#0f7b6c", 19)
        caja(xs[i], 190, w, 150, audio[i], "#e4e0f8", "#5b4bd0", 19)
        if i < 2:
            flecha(xs[i] + w + 8, 90, xs[i + 1] - 8, 90)
            flecha(xs[i] + w + 8, 265, xs[i + 1] - 8, 265)
    ax.text(48, 90, "Video", rotation=90, ha="center", va="center", fontsize=24, fontweight="bold")
    ax.text(48, 265, "Audio", rotation=90, ha="center", va="center", fontsize=24, fontweight="bold")
    caja(1470, 15, 390, 325, "Reglas y juez final\n\ntipo de error,\nalerta por puntaje\ny fusión de opiniones", "#e1f0d6", "#2f7d1f", 19)
    flecha(1408, 90, 1462, 90)
    flecha(1408, 265, 1462, 265)
    flecha(1665, 348, 1665, 425)
    caja(1470, 432, 390, 165, "Informe por palabra\nresultado, tipo de error,\nconfianza y gráfica del sonido", "#eeeeee", "#555555", 18)
    ax.text(160, 520, "Los resultados son orientativos: no constituyen un diagnóstico.", ha="left", va="center", fontsize=19, style="italic", color="#444444")
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=100, facecolor="white")
    plt.close(fig)
    return b.getvalue()


# ------------------------------------------------------------------ cifras
p_top1, lo1, hi1 = wilson(1953, 2178)
p_top3, lo3, hi3 = wilson(2160, 2178)
p_bin, lob, hib = wilson(1968, 2178)


def editar():
    global root
    # --- palabras clave y resumen
    cambiar("Palabras clave: inteligencia artificial", "Palabras clave: inteligencia artificial; trastornos del sonido del habla; tamizaje; wav2vec 2.0; Whisper; aplicación web.")
    cambiar("Los trastornos del sonido del habla afectan a entre el 8 % y el 9 % de los niños en edad preescolar, y la práctica entre sesiones",
            "Los trastornos del sonido del habla afectan a entre el 8 % y el 9 % de los niños en edad preescolar, y su evaluación depende de la escucha del profesional en cada sesión. "
            "Se desarrolló y evaluó FonoKids, una aplicación web de apoyo que marca, de forma orientativa, los sonidos que parecen faltar o cambiar al decir palabras en español, a partir de "
            "una conversación guiada con imágenes o de un audio o video subido. El audio se analizó con Whisper para transcribir, wav2vec 2.0 para obtener fonemas con puntuación por sonido (GOP) "
            "y un clasificador entrenado sobre sus embeddings; el video, con HRNet/FAN (68 puntos faciales) y una red TCN con codificador Conformer. Reglas explícitas clasificaron cada hallazgo "
            "(sustitución, omisión, distorsión o adición) y un juez final (regresión logística sobre el puntaje GOP, la distancia a lo esperado y la opinión del clasificador) decidió los casos dudosos; el informe incluye una gráfica de onda y espectrograma con los sonidos separados por la IA. En validación, el clasificador de audio alcanzó "
            f"97,4 % y el modelo visual {fmt(p_top1)} % (clase exacta, 54 clases). Con 85 grabaciones de niños de Lima (conjunto público de Mendeley), la herramienta detectó 46 de 53 errores y dio 10 falsas "
            "alarmas en 32 palabras logradas (cifra optimista, pues el juez se ajustó con esos mismos audios; con validación cruzada el acierto fue de 76 % a 77 %). Con audios propios, la fusión elevó las palabras bien dichas aceptadas de 75 % a 87 % sin perder errores. Los resultados son orientativos: no constituyen "
            "un diagnóstico y requieren la confirmación de un profesional.")
    cambiar("Keywords: artificial intelligence", "Keywords: artificial intelligence; speech sound disorders; screening; wav2vec 2.0; Whisper; web application.")
    cambiar("Speech sound disorders affect 8 to 9 % of preschool children",
            "Speech sound disorders affect 8 to 9 % of preschool children, and their assessment relies on the clinician's listening in each session. FonoKids, a supporting web application that flags, "
            "as guidance, the sounds that seem to be missing or changed when children say Spanish words, was developed and evaluated. Input was either a guided conversation with pictures or an "
            "uploaded audio or video. Audio was processed with Whisper for transcription, wav2vec 2.0 for phonemes with a per-sound goodness-of-pronunciation (GOP) score, and a classifier trained on its "
            "embeddings; video was processed with HRNet/FAN (68 facial landmarks) and a TCN network with a Conformer encoder. Explicit rules labeled each finding (substitution, omission, distortion "
            "or addition), and a final judge (logistic regression over the GOP score, the distance to the expected sounds and the classifier opinion) decided the doubtful cases; the report includes a waveform and spectrogram plot with the sounds separated by the AI. In validation, the audio classifier reached 97.4 % and the visual model "
            f"{fmt(p_top1).replace(',', '.')} % (exact class, 54 classes). With 85 recordings of children from Lima (public Mendeley dataset), the tool detected 46 of 53 errors and raised 10 false alarms in "
            "32 correct words (optimistic figure, since the judge was fitted on those same audios; with cross-validation accuracy was 76 % to 77 %). With our own audios, fusion raised the accepted correct words from 75 % to 87 % without losing errors. The results are orientative: they are not a diagnosis and require "
            "confirmation by a professional.")

    # --- introducción: objetivo
    cambiar_desde("La intervención depende de sesiones con un profesional", "El objetivo fue",
                  "El objetivo fue desarrollar y evaluar una aplicación web de apoyo que, combinando la voz y los puntos de todo el rostro, marque de forma orientativa los sonidos que parecen "
                  "faltar o cambiar al decir palabras en español, y presente el resultado en un informe claro para el profesional y la familia.")

    # --- materiales y métodos
    cambiar("Estudio tecnológico experimental",
            "Estudio tecnológico experimental, cuantitativo, con desarrollo iterativo, realizado en la Universidad Mayor Real y Pontificia de San Francisco Xavier de Chuquisaca (Sucre, Bolivia) en 2026. "
            "Los modelos entrenados se evaluaron sin conexión sobre conjuntos de validación; el sistema completo se probó con grabaciones propias y con las de niños de un conjunto público.")
    cambiar("Se grabaron clips de video y audio simultáneos",
            "Se grabaron clips de video y audio simultáneos con una cámara web y un micrófono. Cada palabra tuvo una clase «correcto» y una «incorrecto», grabada con los errores típicos, agrupadas "
            "por sonido objetivo (R y RR, S, sinfones, G suave y C/K). Los modelos entrenados cubren 23 palabras (blanco, burro, cama, carro, casa, clavo, cohete, copa, cubo, flor, gato, globo, goma, "
            "gorra, gota, gusano, plátano, sandía, sapo, serpiente, silla, sopa y torre; el audio incluye además «perro»). Para el modelo de video se usaron secuencias de landmarks de cara completa "
            "(54 clases, 10 917 secuencias), con 80 % para entrenamiento y 20 % para validación. Para validar con niños se usó el conjunto público «Spanish audios classified according to "
            "phonetic-phonological speech disorders» (Mendeley Data; CC BY 4.0): audios de preescolares de Lima con la etiqueta de un terapeuta (logrado, omisión, sustitución o distorsión), "
            "del cual se emplearon sus 85 grabaciones originales.")
    cambiar("La red final fue una CNN liviana",
            "La red final combinó tres bloques residuales de convoluciones temporales (TCN; núcleo de 3 y dilatación de 1, 2 y 4) con un codificador Conformer de dos capas (ocho cabezas de atención, "
            "red de avance de 256 unidades y convolución de núcleo 15; Gulati et al., 2020), una proyección de entrada a 128 dimensiones, un promedio enmascarado de los fotogramas reales y un clasificador "
            "de dos capas, con 863 350 parámetros. Se entrenó durante 50 épocas (lote de 32, tasa de aprendizaje máxima de 0,001 con 5 épocas de calentamiento y decaimiento coseno, suavizado de "
            "etiquetas de 0,1 y decaimiento de pesos de 0,001), con aumento de datos leve; se conservó el mejor modelo según la validación (semilla 42).")
    cambiar("Se usó wav2vec 2.0 multilingüe para fonemas",
            "El audio se transcribió con Whisper (versión small; Radford et al., 2023), que entregó el texto y la confianza de cada palabra, y se segmentó con Silero VAD. Se usó wav2vec 2.0 multilingüe "
            "para fonemas (xlsr-53-espeak; Baevski et al., 2020): la palabra pedida (o la reconocida) se convirtió en fonemas esperados con reglas del español y se puntuó cada fonema con alineación "
            "forzada (GOP; Witt & Young, 2000); además, un reconocimiento libre se comparó con lo esperado mediante la distancia de Levenshtein normalizada para detectar si se dijo otra palabra. "
            "Un clasificador entrenado sobre el embedding de 1024 valores de la última capa oculta dio una segunda opinión para las palabras entrenadas; para las demás, una regresión logística entrenada "
            "con los audios de Mendeley dio una opinión orientativa que no decidió el resultado.")
    cambiar("Veredicto combinado y aplicación", "Decisión del resultado y aplicación")
    cambiar("Una predicción visual se consideró confiable",
            "Las reglas compararon los fonemas esperados con los oídos y clasificaron cada hallazgo como sustitución, omisión, distorsión o adición, con su posición en la palabra. Cuando se conocía la "
            "palabra pedida se tomó el peor puntaje GOP del sonido evaluado y, por debajo de −4,25 (umbral calibrado con Mendeley), se marcó «posible dificultad, a revisar». Una fusión de opiniones "
            "aceptó como bien dicha la palabra cuando Whisper la entendió exactamente y el puntaje del sonido evaluado fue de −2,5 o más, o cuando el clasificador entrenado la calificó correcta con "
            "80 % o más; nunca se modificó una sustitución ni una adición. Cuando se conocía la palabra pedida y las reglas no habían marcado un error, un juez final (regresión logística con estandarización y pesos balanceados) combinó el peor GOP, el GOP medio, la fracción de sonidos con GOP bajo −4, la distancia a lo esperado y la probabilidad de error del clasificador sobre los embeddings (obtenida con validación cruzada por grupos); si estimaba error, la palabra quedaba «a revisar», y si no, se daba por correcta. El modelo visual dio solo una segunda opinión sobre la boca. Los modelos se expusieron con FastAPI, los datos se guardaron "
            "en MySQL y la interfaz se hizo en React. La aplicación es una herramienta de apoyo: no es un tratamiento ni un diagnóstico y no reemplaza al profesional; exige la autorización del padre, "
            "madre o tutor antes de analizar o guardar datos (Figura 1).")
    cambiar("Se agregaron once ejercicios de calentamiento",
            "La entrada fue una charla en tiempo real con una mascota (Foni), contada como juego y nunca como examen: un saludo, dos preguntas para conocer al niño (edad y con quién vive) y doce adivinanzas de «completa la frase» con palabras de mucha carga fonética («El animal que ladra y mueve la cola es el…»: perro, cuchara, sol, tren, plato, rana, globo, mariposa, plátano, chocolate, ladrillos y profesora). Cada pregunta muestra un dibujo grande de lo que se pregunta para que el niño sepa de qué se habla. El micrófono está siempre activo, como en un asistente de voz: el niño puede contestar en cualquier momento, incluso interrumpir a Foni mientras habla, y solo se apaga si un botón lo apaga; la grabación se cierra sola cuando termina de hablar y el audio se refuerza por software para que baste una voz normal o baja. Durante la charla Foni solo escucha: guarda el audio y el video de cada respuesta y sigue con la siguiente pregunta sin hacer esperar, sin decir nunca si está bien o mal; el análisis completo (reconocimiento de la voz, sonido de cada palabra pedida y movimiento de la boca) se hace al final y recién entonces se arma el informe. Solo se califican las palabras de cada adivinanza; el resto de la frase sirve únicamente para entender el contexto. Un modelo de lenguaje local (Qwen2.5-1.5B-Instruct, sin enviar nada a internet) leyó cada frase y propuso qué palabra quiso decir el niño cuando el reconocedor escribió otra («el pedo corre por el parque» por «perro»); la propuesta solo contó si los sonidos oídos por wav2vec 2.0 la confirmaban, y el error se clasificó como sustitución, omisión, distorsión, adición o inversión («cocholate» por «chocolate»). Un nombre propio («mi tía Tota») no se evaluó. Cada respuesta indicó además si el niño habló muy bajito, repitió o se trabó, o no contestó la adivinanza (en ese caso Foni la repitió una vez con una pista). La cámara marcó error cuando se dijo la palabra sin mover los labios (boca cerrada) o con la boca casi quieta comparada con sus otras palabras (murmullo), y comparó el movimiento de la boca con el de los clips bien dichos de esa palabra. También se aceptó un audio o "
            "video subido (hasta 5 minutos), que se partió en frases y palabras. El informe, pensado para el profesional y la familia, se organizó en un tablero con cinco secciones: resumen (palabras "
            "correctas, sonidos con buena claridad y errores, con el desempeño por fonema y los tipos de error), palabras (resultado y confianza, con el audio y el video de cada una; en el resumen, un bloque aparte dice qué se oyó en el audio y qué se vio en el video, y un mismo error no se repite en el informe), fonemas, errores "
            "y cómo mejorar. Para cada palabra de un audio subido, un botón despliega una gráfica de onda y espectrograma de lo que dijo el niño frente a la voz de referencia, con los límites de cada sonido que wav2vec 2.0 alineó (alineación forzada con cuadros de 20 ms), el puntaje de cada uno y la marca de los que cambian, faltan o sobran. El último informe se conserva al actualizar la página. Cada error ofrece un botón «Practicar» que abre un juego con la palabra mal dicha y otras de su mismo sonido (con dibujo o en letras grandes), con un botón «Así se dice» que reproduce la palabra despacio y por sílabas solo cuando el niño lo pide; la grabación se detiene sola al terminar de hablar. Incluyó un aviso de que es una guía y no un diagnóstico.")
    cambiar("Se calcularon el acierto de la clase exacta",
            "Se calcularon el acierto de la clase exacta (Top-1), entre las tres más probables (Top-3) y de correcto frente a incorrecto, con intervalos de confianza de Wilson al 95 %. El sistema completo se "
            "evaluó con las 85 grabaciones originales de Mendeley, pasando cada una por el mismo camino de la conversación con la palabra pedida conocida, y se compararon el resultado de la herramienta y la "
            "etiqueta del terapeuta (errores detectados, falsas alarmas y acierto cuando decidió). Como el juez final se ajustó con esos mismos audios, el acierto honesto se estimó con validación cruzada por grupos. También se evaluó con 255 audios propios (hasta 14 «bien» y 14 «mal» por palabra, en 17 palabras), cuya "
            "etiqueta la puso el sistema anterior y no un profesional, antes y después de la fusión de opiniones. La robustez se comprobó con un video de una sesión de terapia (36,6 s) y con 19 audios de niños que "
            "hablan inglés (UltraSuite), que no se usaron para medir acierto. La lógica se comprobó con 80 pruebas automáticas del servidor y 18 de la interfaz. Con frases dichas con voz sintética (pedo por perro, tota por torta, fesa por fresa, cato por gato) y las doce adivinanzas con cuatro cambios de sonido y una inversión plantados, el sistema detectó todos, no marcó un nombre propio y no marcó error en las palabras bien dichas; con las 85 grabaciones de niños el modelo de lenguaje no cambió las cifras. La charla en vivo con micrófono y cámara aún no se probó con niños.")
    p_fig = buscar("Figura 1. Esquema de FonoKids")
    poner_con_titulo(p_fig, "Figura 1.", "Esquema de FonoKids. La rama de video (HRNet/FAN, normalización y TCN con Conformer) y la de audio (Whisper, wav2vec 2.0 con GOP y clasificador) entregan opiniones que "
                              "las reglas de decisión y el juez final combinan en un informe por palabra con la gráfica del sonido. HRNet/FAN = detector de 68 puntos faciales; GOP = puntuación de la pronunciación (goodness of pronunciation).")

    # --- resultados
    cambiar("Con la cara completa, el modelo acertó la clase exacta",
            f"Con la cara completa, el modelo acertó la clase exacta en {fmt(p_top1)} % de los 2 178 clips de validación (IC 95 %: {fmt(lo1)}–{fmt(hi1)}), en {fmt(p_top3)} % entre sus tres primeras "
            f"opciones y en {fmt(p_bin)} % al distinguir correcto de incorrecto (Tabla 1); el error fue de {fmt(100 - p_top1)} % y de {fmt(100 - p_bin)} %, respectivamente.")
    celda("94,5 (93,5", f"{fmt(p_top1)} ({fmt(lo1)}–{fmt(hi1)})")
    celda("99,5 (99,1", f"{fmt(p_top3)} ({fmt(lo3)}–{fmt(hi3)})")
    celda("95,1 (94,1", f"{fmt(p_bin)} ({fmt(lob)}–{fmt(hib)})")
    cambiar("Pruebas de integración y de ejercicios", "Validación con niños y pruebas de integración")
    cambiar("En grabaciones reales se detectaron dos desacuerdos",
            "Con las 85 grabaciones originales de niños de Lima (Mendeley), la herramienta marcó una dificultad en 46 de los 53 audios con error (87 %) y dio una falsa alarma en 10 de los 32 audios logrados "
            "(31 %); cuando entregó un resultado (sin contar 7 audios dudosos) acertó 62 de 78 (79 %), y el tipo de error coincidió con el del terapeuta en 10 de 12 de los errores marcados por las reglas. Por tipo, se "
            "detectaron 18 de 20 omisiones (90 %), 20 de 24 sustituciones (83 %) y 8 de 9 distorsiones (89 %). Antes del juez final la herramienta detectaba 39 de 53 errores (74 %) con 10 falsas alarmas y dejaba 19 audios dudosos; "
            "estas cifras son optimistas porque el juez se ajustó con los mismos audios, y con validación cruzada por grupos el acierto de la combinación fue de 76 % a 77 %. Con los 255 audios propios, la fusión de opiniones elevó las palabras bien dichas aceptadas de "
            "105 de 140 (75 %) a 122 de 140 (87 %) y mantuvo 104 de 115 palabras mal dichas detectadas (90 %); esa etiqueta la generó un sistema que también usa GOP, por lo que el acuerdo no equivale a "
            "exactitud. Un modelo genérico entrenado con los audios de Mendeley alcanzó 69,4 % de acierto en validación por grupos (61,2 % el de la clase más común) y se usó solo como opinión orientativa. En un "
            "video de una sesión de terapia (36,6 s) se analizaron 68 hallazgos y se midieron los labios en 42; el análisis tardó cerca de 7 minutos. Con 19 audios de niños que hablan inglés (UltraSuite) no "
            "hubo fallas, pero el resultado no es interpretable porque la herramienta es para español. Pasaron las 80 pruebas automáticas del servidor y las 18 de la interfaz.")

    # --- discusión
    cambiar("Los resultados mostraron que es posible combinar",
            "Los resultados mostraron que es posible combinar la voz y el video para orientar al profesional sobre la pronunciación infantil en español, y que las señales no pesaron igual: el clasificador "
            f"de audio acertó 97,4 % de la clase exacta y el modelo visual {fmt(p_top1)} %, por lo que el audio decidió y el video dio una segunda opinión. Con niños reales, la herramienta detectó una parte de "
            "los errores del terapeuta y dio falsas alarmas en palabras bien dichas, por lo que sus resultados se presentaron como posibles dificultades y no como diagnósticos. Las cifras no son comparables de "
            "forma directa con las de los trabajos revisados, evaluados con habla adulta y tareas distintas (Xue et al., 2023); el aporte es una evaluación sonido por sonido de palabras infantiles en español, "
            "apoyada en la puntuación GOP (Witt & Young, 2000; Ahn et al., 2024).")
    cambiar("Las limitaciones fueron:",
            "Las limitaciones fueron: (a) los modelos entrenados solo conocen 23 palabras y, en palabras nuevas, solo trabajan wav2vec 2.0 y la medición de los labios; (b) hubo pocas grabaciones de niños y la "
            "mayoría de las pruebas usó voces adultas; (c) en dos pruebas preliminares con clips grabados desde la aplicación (10 y 12 clips) el modelo visual acertó la clase exacta en 1 de 10 y en 3 de 12, "
            "muy por debajo de su validación, y de frente se ven labios y mandíbula, no la lengua; (d) los conjuntos de validación comparten voces con los de entrenamiento y el juez final se ajustó con los mismos 85 audios que se usaron para medirlo, por lo que las cifras son optimistas y el acierto honesto ronda 76 % a 77 %; "
            "(e) las etiquetas de los audios propios las puso el sistema anterior y no un profesional; (f) en Mendeley hubo falsas alarmas y errores no detectados, sobre todo en las distorsiones; y (g) el "
            "análisis de un video con audio tardó cerca de 7 minutos para 36 s.")
    cambiar("Como trabajo futuro se propone",
            "Como trabajo futuro se propone incorporar más palabras y más grabaciones de niños con la etiqueta de un profesional, permitir que el profesional confirme cada error para medir el acierto real y "
            "reentrenar, acelerar el análisis de video y repetir los entrenamientos con varias semillas. En conclusión, combinar la voz y el video en un informe por palabra fue viable y el audio fue la señal más "
            "confiable; el desempeño con niños reales debe confirmarse con más grabaciones etiquetadas por un profesional antes de generalizarse.")
    reemplazar("Al docente de la asignatura SIS-330", "por la retroalimentación que dio origen al módulo de ejercicios", "por la retroalimentación durante el desarrollo del proyecto")
    reemplazar("Al docente de la asignatura SIS-330", "sobre los ejercicios de estimulación y la evaluación de la pronunciación infantil", "sobre la evaluación de la pronunciación infantil")

    # --- referencias: salen las del módulo de ejercicios (MediaPipe) y entran Whisper, Conformer y el conjunto de Mendeley
    for ini in ("Kartynnik, Y.", "Lugaresi, C."):
        quitar(buscar(ini))
    chung = buscar("Chung, J. S., & Zisserman, A. (2016)")
    gul = clonar_despues(chung, "Gulati, A., Qin, J., Chiu, C.-C., Parmar, N., Zhang, Y., Yu, J., Han, W., Wang, S., Zhang, Z., Wu, Y., & Pang, R. (2020). Conformer: Convolution-augmented transformer for "
                                 "speech recognition. Proceedings of Interspeech 2020. https://arxiv.org/abs/2005.08100")
    rad = clonar_despues(buscar("National Institute on Deafness and Other Communication Disorders. (s. f.)"),
                         "Radford, A., Kim, J. W., Xu, T., Brockman, G., McLeod, C., & Sutskever, I. (2023). Robust speech recognition via large-scale weak supervision. Proceedings of the 40th International "
                         "Conference on Machine Learning (ICML). https://arxiv.org/abs/2212.04356")
    clonar_despues(rad, "Spanish audios classified according to phonetic-phonological speech disorders. (s. f.). Mendeley Data. https://doi.org/10.17632/z7dznk98t8.1")
    assert gul is not None

    # --- ningún icono ni emoji en el texto
    for t in root.iter(W + "t"):
        if t.text and EMOJI.search(t.text):
            t.text = EMOJI.sub("", t.text)


def main():
    global root
    if os.path.isdir(TMP):
        shutil.rmtree(TMP)
    with zipfile.ZipFile(ORIGEN) as z:
        z.extractall(TMP)
    ruta = os.path.join(TMP, "word", "document.xml")
    arbol = etree.parse(ruta)
    root = arbol.getroot()
    editar()
    arbol.write(ruta, xml_declaration=True, encoding="UTF-8", standalone=True)
    open(os.path.join(TMP, "word", "media", "image1.png"), "wb").write(figura())
    if os.path.exists(DESTINO):
        os.remove(DESTINO)
    with zipfile.ZipFile(DESTINO, "w", zipfile.ZIP_DEFLATED) as z:
        for carpeta, _, archivos in os.walk(TMP):
            for a in archivos:
                full = os.path.join(carpeta, a)
                z.write(full, os.path.relpath(full, TMP).replace(os.sep, "/"))
    print("guardado:", DESTINO)


if __name__ == "__main__":
    main()

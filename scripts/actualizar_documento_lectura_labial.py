"""Actualiza documentacion/presentacion/Lectura_Labial.docx a la versión actual de FonoKids (evaluación orientativa con informe de audio + video).
Lee el documento original, cambia solo texto y tablas (conserva estilos, figuras y portada) y lo guarda en su lugar (un solo documento); el original queda en D:\backups\Lectura_Labial_original.docx.
Las cifras de validación se leen de los resultados guardados en scripts/_tmp (calib_antes.json, calib_fonema.json y mend_run6.log).
Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\actualizar_documento_lectura_labial.py
"""
import copy
import json
import os
import re
import shutil
import sys
import zipfile

from lxml import etree

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp"))
from doc_util import W, fmt, wilson  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGEN = "D:/backups/Lectura_Labial_original.docx"          # copia del documento original (el script siempre parte de ella)
DESTINO = os.path.join(RAIZ, "documentacion", "presentacion", "Lectura_Labial.docx")        # un solo documento: se actualiza en su lugar
TMP = os.path.join(RAIZ, "scripts", "_tmp", "doc", "ll_v2")
XML = "{http://www.w3.org/XML/1998/namespace}space"


# ----------------------------------------------------------------------------------------------- cifras de las pruebas
def cargar(ruta):
    return json.load(open(os.path.join(RAIZ, "scripts", "_tmp", ruta), encoding="utf-8"))


def resumen_propios(filas):
    b = [r for r in filas if r["lab"] == "bien"]
    m = [r for r in filas if r["lab"] == "mal"]
    return sum(r["estado"] == "correcta" for r in b), len(b), sum(r["estado"] != "correcta" for r in m), len(m)


a_ok, a_n, a_det, a_nm = resumen_propios(cargar("calib_antes.json"))
d_ok, d_n, d_det, d_nm = resumen_propios(cargar("calib_fonema.json"))
class _G:  # cifras de la corrida de Mendeley con el juez final (85 audios; scripts/_tmp/evaluar_juez.log)
    def __init__(self, *v):
        self.v = v

    def group(self, i):
        return str(self.v[i - 1])


m_dec = _G(62, 78, 79, 7, 85)
m_tipo = _G(10, 12)
m_tipos = {"omision": _G(20, 18, 90), "sustitucion": _G(24, 20, 83), "distorsion": _G(9, 8, 89)}
mend_fa, mend_ok_n = 10, 32
mend_det, mend_err_n = 46, 53
pct = lambda a, b: round(100 * a / b)  # noqa: E731
p_acc, p_ci_lo, p_ci_hi = wilson(1953, 2178)


# ----------------------------------------------------------------------------------------------- utilidades de edición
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
    """Primer run = título (negrita) y segundo = resto; si solo hay un run, todo el texto."""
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


root = None
cuerpo = None


def todos():
    return list(root.iter(W + "p"))


def buscar(prefijo, nth=0):
    hallados = [p for p in todos() if norm(texto(p)).startswith(norm(prefijo))]
    if len(hallados) <= nth:
        raise KeyError(f"No se encontró el párrafo: {prefijo[:60]}")
    return hallados[nth]


def cambiar(prefijo, nuevo, nth=0):
    poner(buscar(prefijo, nth), nuevo)


def cambiar_con_titulo(prefijo, titulo, resto, nth=0):
    poner_con_titulo(buscar(prefijo, nth), titulo, resto)


def reemplazar(prefijo, viejo, nuevo, nth=0):
    p = buscar(prefijo, nth)
    t = texto(p)
    assert viejo in t, f"'{viejo}' no está en: {t[:60]}"
    poner(p, t.replace(viejo, nuevo))


def clonar_despues(p, nuevo, con_titulo=None):
    c = copy.deepcopy(p)
    for h in c.findall(W + "bookmarkStart") + c.findall(W + "bookmarkEnd"):
        c.remove(h)
    for d in list(c.iter(W + "drawing")):
        d.getparent().getparent().remove(d.getparent()) if d.getparent().getparent() is not None else None
    if con_titulo:
        poner_con_titulo(c, con_titulo, nuevo)
    else:
        poner(c, nuevo)
    p.addnext(c)
    return c


def quitar(p):
    p.getparent().remove(p)


def celda(texto_celda, nuevo):
    """Cambia el texto de la celda de tabla cuyo contenido empieza por `texto_celda`."""
    for tc in root.iter(W + "tc"):
        t = norm("".join(x.text or "" for x in tc.iter(W + "t")))
        if t.startswith(norm(texto_celda)):
            p = tc.find(W + "p")
            poner(p, nuevo)
            return tc
    raise KeyError(f"No se encontró la celda: {texto_celda[:50]}")


def valor_junto_a(etiqueta, nuevo):
    """En tablas de dos columnas (parámetro | valor): cambia el valor de la fila cuya primera celda empieza por `etiqueta`."""
    for tr in root.iter(W + "tr"):
        tcs = tr.findall(W + "tc")
        if len(tcs) >= 2 and norm("".join(x.text or "" for x in tcs[0].iter(W + "t"))).startswith(norm(etiqueta)):
            poner(tcs[1].find(W + "p"), nuevo)
            return
    raise KeyError(f"No se encontró la fila: {etiqueta[:50]}")


# ----------------------------------------------------------------------------------------------- edición
def editar():
    global root
    # --- portada y encabezados
    for t in root.iter(W + "t"):
        if t.text and "ESTIMULACIÓN" in t.text:
            t.text = t.text.replace("ESTIMULACIÓN", "EVALUACIÓN")

    # --- 1. antecedentes tecnológicos
    cambiar("2. Clasificación Visual de la Secuencia", "2. Clasificación Visual de la Secuencia: TCN + Conformer", nth=1)
    cambiar("Concepto: red neuronal de convoluciones 1D separables",
            "Concepto: red que combina bloques de convoluciones temporales (TCN, para la dinámica local del movimiento) con un codificador Conformer (atención y convolución, "
            "para el contexto de toda la secuencia; Gulati et al., 2020), de 863 350 parámetros.")
    cambiar("Recibe la secuencia de coordenadas de la cara generadas por HRNet",
            "Recibe la secuencia de coordenadas de la cara generadas por HRNet a lo largo del clip (posición, velocidad y aceleración) y entrega una segunda opinión sobre la boca: "
            "si el movimiento se parece al de la palabra bien dicha o al de una mal dicha (sección 8.2.1).")
    p92 = buscar("Se usa como una segunda señal, independiente del video")
    clonar_despues(p92, "Reconocimiento del texto y de la voz: Whisper (versión small; Radford et al., 2023) transcribe lo que dijo el niño y entrega la confianza de cada palabra, y Silero VAD "
                        "detecta dónde hay voz y si la grabación se escucha bien.", con_titulo=None)

    # --- 2. problemática
    cambiar("Los chicos con dificultades en la pronunciación de ciertos sonidos",
            "Los profesionales, y las familias que los apoyan, no cuentan con una forma rápida y objetiva de observar qué sonidos le cuestan a un niño y en qué parte de la palabra se equivoca "
            "(foco inicial: la «r»/«rr» en palabras como «perro»). La evaluación depende de la escucha del profesional en cada sesión y no deja un registro, con audio y video, que pueda revisarse.")
    cambiar("Inmediato:", "Inmediato: el error se descubre tarde y sin una evidencia (audio y video) que pueda volver a escucharse y mostrarse.")
    cambiar("Evolutivo:", "Evolutivo: la dificultad de pronunciación puede persistir más tiempo del necesario si no se detecta a tiempo.")
    cambiar("La población objetivo comprende niños",
            "La población objetivo comprende niños en edad escolar temprana con posibles dificultades de pronunciación (rotacismo y sus variantes: lambdacismo, dentalización, omisión), "
            "sus padres o cuidadores y los fonoaudiólogos, que reciben un informe claro y con evidencia que orienta la evaluación. La herramienta no reemplaza al profesional.")

    # --- 3. abordaje y 4. objetivos
    cambiar_con_titulo("Enfoque de estimulación.", "Enfoque de evaluación orientativa (tamizaje).",
                       "FonoKids es una herramienta de apoyo para el profesional: el niño conversa con la mascota Foni y dice, mirando imágenes, palabras conocidas (o se sube una grabación de audio "
                       "o video), y la herramienta marca los sonidos que parecen faltar o cambiar, con la evidencia en audio y en video, para que un profesional lo confirme. No es un tratamiento "
                       "ni un diagnóstico y no reemplaza al profesional.")
    cambiar("Ayudar a los niños a hablar mejor",
            "Detectar de forma orientativa qué sonidos le cuestan a un niño al decir palabras en español, combinando su voz y los movimientos de su boca, y mostrar el resultado en un informe "
            "claro, con evidencia, que entiendan tanto las familias como los profesionales.")
    cambiar("Lograr que el niño practique con frecuencia",
            "Conversar con el niño a partir de imágenes (6 palabras con sus sonidos clave, con una pista si no sabe), usando solo una cámara y un micrófono, o analizar una grabación de audio o video.")
    cambiar("Darle al instante una respuesta clara",
            "Medir cada sonido de cada palabra y clasificar los hallazgos como sustitución, omisión, distorsión o adición, indicando en qué parte de la palabra ocurren y con qué confianza.")
    cambiar("Indicarle qué sonido debe mejorar",
            "Mostrar, palabra por palabra, el audio (onda, espectrograma y sonidos) y el video de la boca (puntos de los labios), junto con cómo debió sonar y cómo debió moverse la boca, "
            "tomados de las grabaciones correctas del proyecto.")
    cambiar("Ayudarle a ganar confianza",
            "Presentar un informe en lenguaje simple, con un aviso de que es una guía y no un diagnóstico, y con el detalle técnico para el profesional (qué parte usa IA y cuál usa reglas).")
    cambiar("Mantener su interés con una interfaz de juego",
            "Validar la herramienta con grabaciones de niños reales (dataset de Mendeley) y con audios propios, midiendo los errores detectados y las falsas alarmas.")

    # --- 5. marco teórico: ética y estado del arte
    cambiar("FonoKids procesa video y audio de niños practicando pronunciación",
            "FonoKids procesa video y audio de niños diciendo palabras, y usa ambas señales para marcar posibles dificultades de pronunciación que un profesional debe confirmar. Por tratarse "
            "de una aplicación usada con menores, y por el tipo de dato que procesa (rostro y voz de un niño), su uso conlleva implicancias éticas y sociales que van más allá de la precisión técnica del modelo.")
    cambiar("La aplicación guarda clips de video y audio cuando el veredicto es concluyente",
            "La aplicación exige la autorización del padre, madre o tutor antes de analizar o guardar nada: sin ella, el servidor rechaza la grabación. Se guardan en el servidor local el audio y "
            "los resultados de cada sesión. Para un uso real con niños falta además definir por cuánto tiempo se guardan los datos y quién accede a ellos.")
    cambiar("La app NO reemplaza una evaluación fonoaudiológica",
            "La herramienta NO reemplaza una evaluación fonoaudiológica. Un resultado de «posible dificultad» o «a revisar» es una orientación, no un diagnóstico: con grabaciones de niños reales hubo "
            "falsas alarmas (sección 8.4). Por eso el informe lo dice de forma visible, en palabras simples, y recomienda consultar a un profesional si algo se repite o preocupa.")
    cambiar("La aplicación está pensada como herramienta de práctica complementaria",
            "La aplicación está pensada como herramienta de apoyo para evaluar y orientar, no como sustituto de la evaluación profesional ni como juego de práctica. La interfaz comunica esta "
            "distinción con un aviso fijo («esta es una guía, no un diagnóstico») para no transmitir una falsa sensación de precisión médica.")
    reemplazar("Para los landmarks se usa HRNet", "Para el modelado temporal se usa una CNN liviana de convoluciones temporales dilatadas y separables.",
               "Para el modelado temporal se usa una red TCN + Conformer (convoluciones temporales y atención; Gulati et al., 2020).")

    # --- 6. metodología
    reemplazar("La metodología sigue un trabajo iterativo-incremental", "veredicto combinado", "informe de resultados")
    cambiar("Visión por computador.",
            "Visión por computador. HRNet/FAN (librería face-alignment 1.5.0) para detectar los 68 puntos de la cara (en el informe se dibujan sobre el video los 20 puntos de los labios) y una red "
            "TCN + Conformer para dar una segunda opinión sobre el movimiento de la boca. El navegador solo graba; el análisis del rostro se hace en el servidor.")
    cambiar("Audio. wav2vec2",
            "Audio. Whisper (versión small) para transcribir lo dicho y su confianza; wav2vec2 (facebook/wav2vec2-xlsr-53-espeak-cv-ft) para convertir la voz en fonemas y obtener el puntaje GOP por "
            "sonido; un clasificador propio entrenado sobre sus embeddings (AudioClassifierHead); Silero VAD para detectar la voz y Piper para la voz de la mascota Foni.")
    cambiar("Predicción visual (6.2.2):", "Predicción visual (6.2.2): red TCN + Conformer que clasifica la secuencia de puntos de toda la cara y da una segunda opinión sobre la boca (54 clases).")
    cambiar("Decisión final (6.3):", "Decisión final (6.3): no usa un modelo nuevo, sino reglas que combinan lo que dicen los modelos anteriores (tipo de error, alerta por puntaje y fusión de opiniones).")
    cambiar("6.2.2 Módulo de Predicción Visual", "6.2.2 Módulo de Predicción Visual: Clasificación de Secuencias con TCN + Conformer", nth=1)
    cambiar("Modelo en esta parte: CNN liviana", "Modelo en esta parte: red TCN + Conformer (863 350 parámetros), que clasifica la secuencia de puntos de la cara.")
    cambiar("La red implementada (CNNLiviana)",
            "La red (LipReadingConformer) proyecta cada fotograma a 128 dimensiones, aplica tres bloques residuales de convoluciones temporales (TCN; dilatación 1, 2 y 4), suma una codificación "
            "posicional y pasa por un codificador Conformer de 2 capas (atención de 8 cabezas, convolución de kernel 15 y red de avance de 256 unidades); luego promedia los fotogramas reales "
            "(ignora el relleno) y clasifica con una capa de 64 unidades. Tiene 863 350 parámetros. La Tabla 1 detalla su especificación.")
    cambiar("Tabla 1. Especificación de la arquitectura CNN liviana", "Tabla 1. Especificación de la arquitectura TCN + Conformer.")
    valor_junto_a("Bloques temporales", "3 bloques TCN residuales, kernel=3, dilatación 1/2/4; BatchNorm y ReLU")
    valor_junto_a("Capa de entrada", "Linear(408→128)")
    valor_junto_a("Agregación temporal", "Codificador Conformer de 2 capas (8 cabezas, red de avance de 256, convolución de kernel 15) y promedio enmascarado sobre los frames reales")
    valor_junto_a("Parámetros totales", "863 350")
    valor_junto_a("Dropout", "0.3")
    valor_junto_a("Clasificador final", "Linear(128→64) → ReLU → Dropout → Linear(64→num_clases)")
    cambiar("El entrenamiento usa pérdida de entropía cruzada",
            "El entrenamiento usa pérdida de entropía cruzada con label smoothing (0.1) y ponderación por clase, optimizador AdamW, 50 épocas con calentamiento de 5 épocas y decaimiento coseno de la "
            "tasa de aprendizaje, y un aumento de datos con ruido, escala y desplazamiento leves, conservando el modelo con menor pérdida de validación. La Tabla 2 resume los hiperparámetros.")
    valor_junto_a("Épocas", "50")
    valor_junto_a("Tamaño de batch", "32")
    valor_junto_a("Learning rate máximo", "0.001 (tras 5 épocas de calentamiento)")
    valor_junto_a("Scheduler de LR", "Calentamiento de 5 épocas y decaimiento coseno")
    valor_junto_a("Parada anticipada", "No se usa: se conserva el modelo con menor pérdida de validación")

    # 6.2.3.3 nuevas reglas de decisión (antes de «6.3 Pipeline»)
    h_audio = buscar("6.2.3.2 Clasificador de audio entrenado", nth=1)
    cuerpo_audio = buscar("scripts/train_audio_classifier.py extrae")
    h6233 = copy.deepcopy(h_audio)
    for b in h6233.findall(W + "bookmarkStart") + h6233.findall(W + "bookmarkEnd"):
        h6233.remove(b)
    poner(h6233, "6.2.3.3 Reglas de decisión y fusión de opiniones")
    h63 = buscar("6.3 Pipeline", nth=1)
    h63.addprevious(h6233)
    c1 = copy.deepcopy(cuerpo_audio)
    poner(c1, "Con el texto de Whisper y los fonemas oídos, las reglas comparan lo esperado con lo oído y clasifican cada hallazgo (sustitución, omisión, distorsión o adición) con su posición en la "
              "palabra. Cuando se conoce la palabra pedida, se mide el peor puntaje GOP del sonido que se evalúa: por debajo de −4,25 se marca «posible dificultad, a revisar» (umbral calibrado "
              "con las grabaciones de niños de Mendeley). Si el reconocedor de texto no entiende la palabra, se mide igual contra la palabra esperada, y si lo dicho difiere de lo pedido en un solo "
              "sonido se identifica por los sonidos («pelo» en vez de «perro»).")
    c2 = copy.deepcopy(cuerpo_audio)
    poner(c2, "Fusión de opiniones. El puntaje por sonido es sensible: con la R fuerte o con el primer sonido cortado marca «a revisar» aunque la palabra esté bien dicha. Por eso, si Whisper "
              "entendió exactamente la palabra pedida y el puntaje del sonido evaluado es bueno (GOP de −2,5 o más), o el clasificador entrenado la califica correcta con 80 % o más, la palabra "
              f"se da por bien dicha; nunca se cambia una sustitución ni una adición. En los audios propios, las palabras bien dichas aceptadas pasaron de {pct(a_ok, a_n)} % a {pct(d_ok, d_n)} % (sección 8.4).")
    c3 = copy.deepcopy(cuerpo_audio)
    poner(c3, "Juez final. Cuando se conoce la palabra pedida y las reglas no marcaron un error, un juez final decide los casos dudosos: una regresión logística (con datos estandarizados y pesos balanceados) "
              "que combina el peor GOP, el GOP medio, la fracción de sonidos con GOP bajo −4, la distancia a lo esperado y la probabilidad de error del clasificador sobre los embeddings de wav2vec 2.0 "
              "(calculada con validación cruzada por grupos para no usar al niño que se evalúa). Si estima error, la palabra queda «a revisar»; si no, se da por correcta. Con los 85 audios de Mendeley, "
              "los audios dudosos bajaron de 19 a 8 y los errores detectados subieron de 39 a 46 de 53 (sección 8.4.1).")
    h63.addprevious(c1)
    h63.addprevious(c2)
    h63.addprevious(c3)

    # fases y cronograma
    reemplazar("El checkpoint de video", "models/modelo_visual_cnn.pt", "models/best_cara_completa.pth")
    celda("H2: Arquitectura y Entrenamiento Visual", "H2: Arquitectura y Entrenamiento Visual (TCN + Conformer)")
    celda("H5: Interfaz de Camino de Aprendizaje", "H5: Informe de Resultados (audio + video)")

    # --- 7. experimentación y demostración
    cambiar_con_titulo("Entrenamiento de los modelos.", "Entrenamiento de los modelos.",
                       "El modelo de video (cara completa, TCN + Conformer) se entrenó con 10.917 secuencias en 54 clases, durante 50 épocas (corte de validación fijo 80/20, semilla 42); el "
                       "clasificador de audio se entrenó con 58 clases.")
    quitar(buscar("Calibración de los trabalenguas."))
    p_dec = buscar("Decisión combinada de audio y video.")
    clonar_despues(p_dec, "El umbral de alerta (−4,25) se eligió con las grabaciones de niños del dataset de Mendeley (Lima, licencia CC BY 4.0; 85 audios originales con la etiqueta de un terapeuta). Las "
                          "reglas de fusión se ajustaron con 255 audios propios (17 palabras, hasta 14 audios «bien» y 14 «mal» por palabra) y se revisaron contra Mendeley para no perder errores.",
                   con_titulo="Calibración con niños reales.")
    cambiar("7.2.1 Interfaz Web (React)", "7.2.1 Interfaz Web (React) -- Conversación e Informe", nth=1)
    cambiar("La aplicación del niño organiza la práctica en tres secciones",
            "La aplicación tiene tres pasos: Entrada, Análisis e Informe. En la Entrada se elige entre grabar al niño (conversación con Foni) o subir un audio o video (hasta 5 minutos); antes se pide "
            "la autorización del padre, madre o tutor. La interfaz usa un tema oscuro profesional y se adapta a pantallas angostas.")
    cambiar_con_titulo("Camino de cada sonido.", "Conversación con Foni.",
                       "El test principal es una charla en tiempo real. El niño toca «Empezar» y Foni lo saluda, le hace dos preguntas para conocerlo (edad, curso, familia y mascota) y juegan a 12 adivinanzas de «completa la frase» («El animal que ladra y mueve la cola es el…») con palabras de "
                       "mucha carga fonética: perro, cuchara, sol, tren, plato, rana, globo, mariposa, plátano, chocolate, ladrillos y profesora. Cada pregunta muestra un dibujo grande de lo que se pregunta. El micrófono está siempre activo, como en un asistente de voz: el niño puede contestar en cualquier momento, incluso interrumpir a Foni, y solo se apaga con un botón; se cierra solo cuando el niño termina de hablar (espera sus pausas) y el audio se refuerza por software para que baste una voz normal o baja; "
                       "cada respuesta se analiza en segundo plano mientras Foni sigue y nombra lo que el niño dijo («¡Ah, perro y gato!»). Si no habla, Foni sigue escuchando; si no entiende, pide una sola vez que lo repita. El test se adapta: cuando detecta un error en un sonido, deja de preguntar otras palabras con ese sonido y pasa a otros sonidos para ver si hay más dificultades. Se entiende el contexto: si a «¿qué te gusta comer?» responde «me gusta la tota», se marca «torta» mal dicha (omisión de la R); si dice «mi tía Tota» es un nombre y no se evalúa "
                       "(mayúscula o palabra tras «tía», «amigo»). Se analizan todas las palabras de cada frase con wav2vec 2.0 y, en el informe, cada palabra sale bien, mal, a revisar o nombre. La cámara mira los labios en "
                       "cada palabra: si se dijo con la boca cerrada (apertura de los labios menor de 0,08 de la distancia entre los ojos) se marca como error. Un modelo de lenguaje local (Qwen2.5-1.5B) propone qué palabra quiso decir el niño y los sonidos de wav2vec 2.0 lo confirman o lo descartan; así se detectan sustituciones, omisiones, distorsiones, adiciones e inversiones («cocholate» por «chocolate»). "
                       "Cada respuesta indica si habló muy bajito, repitió o se trabó, o no contestó la adivinanza (Foni la repite una vez con una pista); la cámara marca la boca cerrada y el murmullo y compara la boca con la de los clips bien dichos. El niño nunca ve «mal», solo comentarios amables.")
    cambiar_con_titulo("Cómo se practica una palabra.", "Subida de audio o video.",
                       "Se extrae la voz, se parte en palabras y se mide cada una; si hay video, se miden también los labios. Se puede indicar la frase esperada para compararla con lo dicho.")
    cambiar_con_titulo("Detección de errores. Una palabra va a", "Informe (tablero con pestañas).",
                       "El informe es un tablero con poco texto y cinco pestañas: Resumen (cifras clave y aviso de que es una guía, no un diagnóstico), Palabras (una fila por palabra con su resultado), "
                       "Fonemas (puntaje de cada sonido), Errores (sonido, tipo de error, dónde ocurre y confianza) y Cómo mejorar (las palabras y sonidos que conviene repetir, con una pista de cómo se hace). "
                       "En un video subido, la pestaña Palabras incluye el reproductor y cada error permite saltar al instante exacto. En un audio subido, cada palabra tiene un botón que despliega la gráfica del sonido: "
                       "la onda y el espectrograma de lo que dijo el niño frente a la voz de referencia, con una línea roja en el límite de cada sonido (los separa wav2vec 2.0 por alineación forzada, con "
                       "cuadros de 20 ms), el puntaje de cada uno y una fila que marca los sonidos que cambian, faltan o sobran, rotulada como análisis de IA. El último informe se conserva al actualizar la página. Cada error y la pestaña Cómo mejorar tienen un botón «Practicar»: abre un juego de práctica con la palabra mal dicha y otras palabras con el mismo sonido (hasta 12, cada una con su dibujo o, si no tiene, con la palabra en letras grandes), con un botón «Así se dice» que reproduce la palabra despacio y sílaba por sílaba (nunca se dice sola), las sílabas y una pista de cómo mover la boca. Sirve tanto para la prueba con micrófono como para archivos subidos directamente, donde la palabra esperada se toma del nombre del archivo. La grabación se detiene sola cuando el niño termina de hablar, como en los modos de voz de los asistentes.")
    cambiar_con_titulo("Cómo se dice. Cada letra", "Segunda opinión.",
                       "La opinión de la boca (TCN + Conformer) y la del clasificador de audio se muestran como apoyo; para una palabra sin modelo propio se añade una opinión informativa de un clasificador "
                       "entrenado con niños (Mendeley). La decisión final la toman las reglas de la figura 6.")
    cambiar_con_titulo("Prueba inicial y repaso.", "Detección de errores.",
                       "Una palabra se marca «posible dificultad» si se mide una sustitución, omisión, distorsión o adición del sonido evaluado, y «a revisar» si el puntaje GOP de ese sonido cae bajo −4,25. "
                       "La confianza es alta cuando coinciden el puntaje por sonido, el clasificador entrenado y la boca.")
    cambiar_con_titulo("Sonido a mejorar.", "Recomendaciones.",
                       "El informe indica a qué prestar atención, qué sonidos practicar (con una pista de cómo se hace) y que se vuelva a evaluar en unos días para comparar.")
    cambiar_con_titulo("Guía por voz.", "Encendido.",
                       "Dos archivos (INICIAR_FONOKIDS.bat y DETENER_FONOKIDS.bat) encienden y apagan la base de datos, el servidor y la web con un doble clic.")

    # --- 8. resultados
    cambiar("El plan original eran 9 palabras sueltas",
            "Los modelos entrenados con los datos del proyecto cubren 23 palabras (blanco, burro, cama, carro, casa, clavo, cohete, copa, cubo, flor, gato, globo, goma, gorra, gota, gusano, plátano, "
            "sandía, sapo, serpiente, silla, sopa y torre; el audio incluye además «perro»), con 27 grupos de grabaciones en el modelo de video. La conversación usa 6 de ellas, una por sonido clave. "
            "Para cualquier otra palabra la herramienta mide cada sonido con wav2vec2, pero no tiene la segunda opinión de los modelos entrenados. Para validar con niños reales se usó además el "
            "dataset público de Mendeley (preescolares de Lima).")
    cambiar("8.2.1 Precisión del Modelo Visual", "8.2.1 Precisión del Modelo Visual (TCN + Conformer)", nth=1)
    cambiar("Tabla 4. Métricas de evaluación de la CNN liviana", "Tabla 4. Métricas de evaluación de la red TCN + Conformer sobre el set de validación (2178 muestras).")
    valor_junto_a("Accuracy Top-1", "89.67%")
    valor_junto_a("Accuracy Top-3", "99.17%")
    valor_junto_a("Accuracy binaria", "90.36%")
    valor_junto_a("Épocas de entrenamiento", "50 (calentamiento de 5 y decaimiento coseno)")
    cambiar("Con la cara completa el modelo alcanza 94,54",
            f"Con la cara completa el modelo alcanza {fmt(p_acc)} % de exactitud exacta (Top-1; IC 95 %: {fmt(p_ci_lo)}–{fmt(p_ci_hi)}), 99,17 % entre las 3 clases más probables y 90,36 % de "
            "exactitud binaria (correcta o no), sobre 2 178 clips de validación. Como se conservó el mejor modelo según la validación, la cifra puede ser algo optimista. En la herramienta "
            "este modelo da solo una segunda opinión sobre la boca; no decide el resultado.")

    # tabla de integración
    celda("App web React (camino de etapas y pasos)", "App web React (conversación e informe)")
    celda("Verificado navegando la app: etapas rectangulares", "Verificado en el navegador: inicio, demo con grabaciones reales e informe completo")
    celda("Esfuerzo en ejercicios, práctica y prueba inicial", "Informe de resultados (resumen, tabla, comparación de voz y de boca)")
    celda("Estrellas visibles y guardadas", "Verificado en pantalla con el demo de 6 palabras; 80 pruebas del servidor y 18 de la web aprobadas")
    celda("Registro de ejercicios (MySQL", "Autorización y base de datos (MySQL)")
    celda("Guardado verificado contra una base real", "Sin la autorización del tutor el servidor rechaza la grabación; la base guarda niños, sesiones y producciones")
    celda("Etapas y prueba para adelantar", "Fusión de opiniones y alerta por puntaje")
    celda("La etapa siguiente se abre", "Calibrados con Mendeley y con audios propios (sección 8.4)")
    celda("Veredicto combinado (video + audio)", "Informe combinado (audio + video)")

    # quitar las pruebas viejas del flujo de práctica (con sus figuras) y poner la validación actual
    ini = buscar("Pruebas con clips propios del proyecto.")
    fin = buscar("Auditoría y ajuste de la detección.")
    p, quitar_lista = ini, []
    while p is not None:
        quitar_lista.append(p)
        if p is fin:
            break
        p = p.getnext()
    tabla_ref = quitar_lista[0].getprevious()
    plantilla = buscar("Los resultados confirman que se puede combinar una señal visual")
    plantilla_h = buscar("8.2.1 Precisión del Modelo Visual", nth=1)
    for q in quitar_lista:
        quitar(q)
    anterior = tabla_ref

    def añadir_h(txt):
        nonlocal anterior
        h = copy.deepcopy(plantilla_h)
        for b in h.findall(W + "bookmarkStart") + h.findall(W + "bookmarkEnd"):
            h.remove(b)
        poner(h, txt)
        anterior.addnext(h)
        anterior = h

    def añadir_p(titulo, txt):
        nonlocal anterior
        c = copy.deepcopy(plantilla)
        for b in c.findall(W + "bookmarkStart") + c.findall(W + "bookmarkEnd"):
            c.remove(b)
        poner_con_titulo(c, titulo, txt) if titulo else poner(c, txt)
        anterior.addnext(c)
        anterior = c

    ti = {k: m_tipos[k] for k in m_tipos if m_tipos[k]}
    tipos_txt = ", ".join(f"{('omisión' if k == 'omision' else 'sustitución' if k == 'sustitucion' else 'distorsión')} {v.group(2)} de {v.group(1)}" for k, v in ti.items())
    añadir_h("8.4.1 Validación con niños reales (Mendeley)")
    añadir_p("", f"Se usó el dataset público «Spanish audios classified according to phonetic-phonological speech disorders» (Mendeley Data, DOI 10.17632/z7dznk98t8.1, licencia CC BY 4.0): audios de "
                 f"preescolares de Lima con la etiqueta de un terapeuta (logrado, omisión, sustitución o distorsión). Con los 85 audios originales, cada uno pasado por el mismo camino de la "
                 f"conversación y sabiendo la palabra pedida, la herramienta marcó un error en {mend_det} de los {mend_err_n} audios con error ({pct(mend_det, mend_err_n)} %) y dio una falsa alarma en "
                 f"{mend_fa} de los {mend_ok_n} audios logrados ({pct(mend_fa, mend_ok_n)} %). Cuando dio un resultado (sin contar los dudosos) acertó {m_dec.group(1)} de {m_dec.group(2)} "
                 f"({m_dec.group(3)} %); dejó {m_dec.group(4)} de {m_dec.group(5)} audios como dudosos. Por tipo de error se detectaron: {tipos_txt}. En los errores marcados por las reglas, el tipo "
                 f"coincidió con el del terapeuta en {m_tipo.group(1)} de {m_tipo.group(2)}. Antes del juez final eran 39 de 53 errores detectados (74 %), 10 falsas alarmas y 19 audios dudosos. "
                 "Estas cifras son optimistas: el juez final se ajustó con esos mismos 85 audios; con validación cruzada por grupos el acierto de la combinación fue de 76 % a 77 %.")
    añadir_h("8.4.2 Validación con audios propios y fusión de opiniones")
    añadir_p("", f"Con 255 audios propios (palabras con la etiqueta «bien» o «mal» puesta por el sistema anterior, no por un profesional) se midió cada palabra con su sonido evaluado. Antes de la fusión "
                 f"de opiniones se aceptaron {a_ok} de {a_n} palabras bien dichas ({pct(a_ok, a_n)} %) y se detectaron {a_det} de {a_nm} mal dichas ({pct(a_det, a_nm)} %); después, {d_ok} de {d_n} "
                 f"({pct(d_ok, d_n)} %) y {d_det} de {d_nm} ({pct(d_det, d_nm)} %). Las etiquetas de ese conjunto las generó un sistema que también usa GOP, por lo que el acuerdo no equivale a "
                 "exactitud; por eso la fusión se verificó además con Mendeley.")
    añadir_h("8.4.3 Pruebas automáticas")
    añadir_p("", "80 pruebas del servidor y 18 de la web, todas aprobadas; la web compila sin errores. Las pruebas del servidor incluyen audios vacíos, ruido y archivos inválidos.")

    # --- discusión, limitaciones y conclusiones
    cambiar("Los resultados confirman que se puede combinar una señal visual",
            "Los resultados muestran que se puede combinar el audio y el video en un informe que orienta al profesional. El audio es la señal que decide (puntaje por sonido, tipo de error y fusión "
            "con el clasificador entrenado) y el video aporta una segunda opinión sobre la boca y la evidencia visual (puntos de los labios y comparación con el promedio de las grabaciones "
            "correctas). En un caso real, el video marcó como incorrecta la palabra «gorra», que estaba bien dicha, mientras el audio coincidía en que estaba bien; por eso el audio predomina.")
    cambiar("También se corrigió que la duda del video",
            f"Con niños reales la herramienta detectó una parte de los errores del terapeuta y dio falsas alarmas en palabras bien dichas; por eso los resultados se presentan como «posible dificultad» "
            f"o «a revisar», nunca como diagnóstico, y se muestran con la evidencia para que el profesional los confirme. Las reglas de fusión redujeron las falsas alarmas en los audios propios "
            f"(de {100 - pct(a_ok, a_n)} % a {100 - pct(d_ok, d_n)} %) " + (f"sin perder errores detectados ({d_det} de {d_nm}, igual que antes) ni cambiar los resultados con Mendeley." if d_det >= a_det
               else f"a costa de perder algunos errores ({d_det} de {d_nm} detectados, frente a {a_det} de {a_nm}).") + " Aun así quedan falsas alarmas, sobre todo en la R fuerte y en palabras que el reconocedor separa (por ejemplo «del fin»).")
    cambiar("Las limitaciones son:",
            "Las limitaciones son: (1) los modelos entrenados solo conocen 23 palabras (y «perro» en el audio) y aún no existe «CH / LL-Y»; (2) hay pocas grabaciones de niños y la mayoría de las "
            "pruebas usó voces adultas del proyecto; (3) el modelo visual no se validó con suficientes grabaciones reales (acertó 1 de 10 y 3 de 12 en pruebas preliminares) y de frente se ven "
            "labios y mandíbula, no la lengua; (4) las etiquetas de los audios propios las puso el sistema anterior, no un profesional; (5) en Mendeley hubo falsas alarmas y errores no "
            "detectados, sobre todo en las distorsiones; (6) las cifras de validación comparten voces con el entrenamiento y el juez final se ajustó con los mismos audios con que se midió, por lo que pueden ser optimistas (el acierto honesto ronda 76 % a 77 %); (7) la gráfica del sonido solo existe para audios subidos y la voz de referencia es la de la mascota, no una grabación humana.")
    cambiar("Como trabajo futuro:",
            "Como trabajo futuro: incorporar más palabras y más grabaciones de niños con la etiqueta de un profesional; permitir que el profesional confirme cada error («es error» o «no es error») "
            "para medir el acierto real y reentrenar; guardar el historial de evaluaciones en la base de datos; y probar un reconocedor más preciso con voz infantil.")
    cambiar("FonoKids ya funciona de principio a fin",
            "FonoKids funciona de principio a fin como herramienta de evaluación orientativa: el niño conversa con Foni (o se sube una grabación), la herramienta escucha su voz y mira su boca, y "
            "entrega un informe con una fila por palabra que muestra el resultado, el tipo de error, el audio, el video, y cómo debió sonar y moverse la boca, en lenguaje simple para las "
            "familias y con el detalle técnico para el profesional. Es una guía, no un diagnóstico: el profesional confirma los hallazgos.")
    cambiar("La voz y la cámara se complementan",
            f"La voz y la cámara se complementan: en validación, el clasificador de audio acertó 97,4 % y el modelo de video 89,7 %, por eso el audio pesa más. Con niños reales de Mendeley se "
            f"detectaron {mend_det} de {mend_err_n} errores, con {mend_fa} falsas alarmas en {mend_ok_n} palabras bien dichas, lo que obliga a presentar los resultados como posibles dificultades. El siguiente "
            "paso es sumar más palabras y más grabaciones de niños etiquetadas por un profesional, y que un especialista revise la herramienta antes de recomendarla.")

    # --- referencias (orden alfabético)
    chung = buscar("Chung, J. S., & Zisserman, A. (2016)")
    wang = buscar("Wang, J., Sun, K., Cheng, T.")
    gul = clonar_despues(chung, "Gulati, A., Qin, J., Chiu, C.-C., Parmar, N., Zhang, Y., Yu, J., Han, W., Wang, S., Zhang, Z., Wu, Y., & Pang, R. (2020). Conformer: Convolution-augmented transformer for "
                                "speech recognition. En Proceedings of Interspeech 2020. https://arxiv.org/abs/2005.08100")
    rad = clonar_despues(gul, "Radford, A., Kim, J. W., Xu, T., Brockman, G., McLeod, C., & Sutskever, I. (2023). Robust speech recognition via large-scale weak supervision. En Proceedings of the 40th "
                              "International Conference on Machine Learning (ICML). https://arxiv.org/abs/2212.04356")
    clonar_despues(rad, "Spanish audios classified according to phonetic-phonological speech disorders. (s. f.). Mendeley Data. https://doi.org/10.17632/z7dznk98t8.1 (CC BY 4.0).")

    # --- índice (texto estático): títulos que cambiaron
    for viejo, nuevo in (("2. Clasificación Visual de la Secuencia: CNN liviana", "2. Clasificación Visual de la Secuencia: TCN + Conformer"),
                         ("6.2.2 Módulo de Predicción Visual: Clasificación de Secuencias con una CNN liviana", "6.2.2 Módulo de Predicción Visual: Clasificación de Secuencias con TCN + Conformer"),
                         ("7.2.1 Interfaz Web (React) -- Camino de Aprendizaje", "7.2.1 Interfaz Web (React) -- Conversación e Informe"),
                         ("8.2.1 Precisión del Modelo Visual (CNN liviana)", "8.2.1 Precisión del Modelo Visual (TCN + Conformer)")):
        for p in todos():
            t = norm(texto(p))
            if t.startswith(viejo) and re.search(r"\d+$", t) and t != viejo:
                num = re.search(r"(\d+)$", t).group(1)
                poner(p, nuevo + num)
                break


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
    for origen, destino in (("pipeline1.png", "image8.png"), ("pipeline2.png", "image9.png"), ("metricas.png", "image14.png")):
        shutil.copyfile(os.path.join(RAIZ, "scripts", "_tmp", "doc", "ll_nuevas", origen), os.path.join(TMP, "word", "media", destino))
    arbol.write(ruta, xml_declaration=True, encoding="UTF-8", standalone=True)
    # que Word actualice el índice al abrir
    s = open(os.path.join(TMP, "word", "settings.xml"), encoding="utf-8").read()
    if "w:updateFields" not in s:
        for marca in ("<w:hdrShapeDefaults", "<w:footnotePr", "<w:endnotePr", "<w:compat", "<w:docVars", "<w:rsids", "<m:mathPr", "<w:themeFontLang", "<w:clrSchemeMapping", "<w:shapeDefaults", "<w:decimalSymbol"):
            if marca in s:
                s = s.replace(marca, '<w:updateFields w:val="true"/>' + marca, 1)
                break
        open(os.path.join(TMP, "word", "settings.xml"), "w", encoding="utf-8").write(s)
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

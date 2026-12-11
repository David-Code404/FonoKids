# FonoKids

Tamizaje de pronunciación infantil (audio + video) para niños hispanohablantes de 6 a 9 años. Un compañero virtual, **Foni**, conversa con el niño como en un juego; la app analiza su voz y el movimiento de su boca, y entrega un informe que dice qué sonido practicar y cómo. Es una guía de tamizaje, **no un diagnóstico**.

## Cómo funciona

**La charla con Foni** (`web/src/screens/ConversacionScreen.jsx`, `server/conversacion.py`)

1. Calentamiento: Foni saluda y pregunta el nombre, la edad y con quién vive el niño.
2. Doce adivinanzas con dibujo («completa la frase»), que cubren los sonidos difíciles del español: R fuerte, R suave, S, L y P.
3. El micrófono está siempre activo, como en un asistente de voz, y se puede apagar. Foni dice cada frase completa y solo se calla si el niño habla encima. Si el niño no dice nada, no se pasa a la siguiente pregunta.
4. Foni **solo escucha**: guarda el audio y el video de cada respuesta y no analiza durante la charla. El análisis se hace al final, para no hacer esperar al niño.
5. Solo se califican las palabras de cada adivinanza; el resto de lo que dice el niño es contexto y no se evalúa (`ANALIZAR_TODO_EL_CONTEXTO` en `server/evaluacion_api.py`).

**El análisis** (`server/evaluacion_api.py`, `server/evaluacion.py`, `server/archivo.py`)

- **Audio:** wav2vec2 (fonemas) con puntuación de pronunciación (GOP), Whisper para entender lo que dijo y un clasificador de audio.
- **Video:** modelo de cara completa (68 puntos faciales, TCN + Conformer, 54 clases) que mira la boca cuando el niño dice una palabra que conoce.
- **Reglas fonéticas** por sonido y un **juez combinado** (`models/combinado.joblib`) que decide con todas las señales. Medido con 85 audios de niños: detecta 46 de 53 errores reales y acierta 62 de 78 cuando decide.
- **Modelo de lenguaje local** (Qwen2.5-1.5B, `server/llm.py`): propone qué palabra quiso decir el niño y wav2vec2 lo verifica. Se desactiva con `FONOKIDS_SIN_LLM=1`.
- Se corrige el volumen bajo y se descartan audios sin voz o con demasiado ruido.

**El informe** (`web/src/screens/Resumen.jsx`)

- **Resumen:** bloques separados de audio («lo que se oyó») y video («lo que se vio»).
- **Palabras:** frase por frase; en cada palabra mal dicha se muestra el momento exacto (con botón para verlo en el video o oírlo en la grabación) y cómo solucionarlo.
- **Fonemas:** errores por sonido.
- **Errores:** resumen por tipo (sustitución, omisión, distorsión, adición, inversión) y una tarjeta por error.
- **Recomendaciones:** qué practicar primero, en tres pasos por sonido, y cuándo volver a evaluar.
- También se puede **subir un video o audio** ya grabado en lugar de hacer la charla.

**Demostraciones** (no necesitan niño): `http://localhost:5173/#/demo` muestra el informe con grabaciones de adultos, y `#/demo-charla` muestra la charla con preguntas y respuestas simuladas.

## Estructura

- `server/`: API en FastAPI (`main.py`, `conversacion.py`, `evaluacion_api.py`, `llm.py`, base de datos) y sus pruebas en `server/tests/`.
- `web/`: aplicación React + Vite.
- `scripts/`: utilidades, entrenamiento de audio y generación de documentos.
- `Colab/`: cuadernos para extraer landmarks y entrenar el modelo de cara completa.
- `documentacion/`: artículo, presentación, guías en PDF, documento de lectura labial y HTML de estudio del pipeline.
- `base de datos/`: esquema SQL.
- `data/` y `models/`: datos y modelos (no se versionan; el modelo de lenguaje pesa unos 3 GB).

## Puesta en marcha

Requisitos: Python con `requirements.txt`, Node.js y MariaDB/MySQL (por ejemplo XAMPP) encendido. En `models/` deben estar los modelos entrenados (`audio_classifier.pth`, `best_cara_completa.pth`, `combinado.joblib`, la carpeta `llm/`, las voces de `piper/`, etc.).

Servidor (tarda de 20 a 40 segundos en cargar los modelos):

```bash
pip install -r requirements.txt
python server/main.py
```

Queda en `http://127.0.0.1:8000`.

Aplicación web:

```bash
cd web
npm install
npm run dev
```

Se abre en `http://localhost:5173`. Para la charla el navegador pide permiso de micrófono y cámara.

## Pruebas

```bash
python -m pytest server/tests      # servidor (80 pruebas)
cd web && npm test                 # aplicación web (18 pruebas)
```

## Entrenamiento

El modelo de cara completa se entrena con los cuadernos de `Colab/`: primero `Extraer_Cara_Completa_FonoKids.ipynb` y luego `Entrenar_Cara_Completa_FonoKids.ipynb` (50 épocas, 80/20 estratificado, semilla 42). El clasificador de audio se entrena con `scripts/train_audio_classifier.py`.

## Estado

Versión de prueba para tamizaje. Los umbrales deben calibrarse con más niños, el contenido debe revisarlo un especialista y los resultados no sustituyen la evaluación de un fonoaudiólogo.

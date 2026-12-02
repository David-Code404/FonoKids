# Evaluación Inteligente de la Pronunciación (módulo de FonoKids)

Módulo que analiza producciones orales de niños de 6 a 9 años, detecta **posibles** dificultades por fonema y las organiza en un perfil
revisable por un profesional. **No es un diagnóstico y no tiene validación clínica.**

## Cómo se usa
| Quién | Dónde | Qué hace |
|---|---|---|
| Niño (con un adulto la primera vez) | pestaña **Evaluación** de la app, o `#/evaluacion` | Autorización del tutor y 4 actividades: repetir palabras, nombrar dibujos, repetir frases, habla espontánea |
| Profesional | `#/profesional` (PIN) | Ve resultados, escucha audios, confirma o corrige, imprime o descarga el **PDF**, elimina audios o datos |

El PIN sale de la variable `FONOKIDS_PIN_PROFESIONAL`. Si no está definida, el servidor genera uno al azar y lo muestra en su consola al arrancar.
Requiere **MySQL encendido** (XAMPP): las tablas `eval_ninos`, `eval_sesiones` y `eval_producciones` se crean solas en la base `fonokids`.

## Flujo de análisis
audio → control de calidad (volumen, recorte, ruido, duración, voz) → puntaje GOP por fonema (alineación forzada, wav2vec2) +
reconocimiento libre de fonemas → alineación esperado/producido → clasificación (sustitución, omisión, distorsión, adición) con evidencia →
estado: correcta · posible sustitución/omisión/distorsión/adición · no concluyente · requiere revisión profesional.

Archivos: `evaluacion.py` (lógica y MySQL), `evaluacion_api.py` (endpoints), `evaluacion_pdf.py` (informe), `banco_fonemas.py` (banco de palabras),
`tests/test_evaluacion.py` (pruebas). Interfaz: `web/src/screens/EvaluacionScreen.jsx`, `ProfesionalScreen.jsx`, `web/src/evaluacionApi.js`.

## Reglas de prudencia
- Con audio de mala calidad **nunca** se marca error: queda «no concluyente».
- Si el reconocimiento libre y el puntaje no coinciden, no se declara error: queda un aviso.
- Si el reconocimiento libre acertó menos del 60 % de la palabra, no se fía de él.
- Una adición solo se declara con una vocal entre dos consonantes en un reconocimiento fiable; las consonantes sueltas se ignoran.
- Las distorsiones y las adiciones **siempre** quedan como «requiere revisión»; la vibrante simple /ɾ/ y la múltiple /r/ no se distinguen sola.
- La «confianza» es el nivel de evidencia de la herramienta, no una probabilidad clínica.

## Privacidad
Sin autorización del tutor no se analiza ni se guarda nada. Los audios solo los sirve el endpoint del profesional (PIN); si se define
`FONOKIDS_CLAVE_AUDIO` (clave Fernet) se guardan cifrados. El profesional puede eliminar los audios o todos los datos de un niño.
No se usa ninguna grabación para entrenar modelos.

## Pruebas
- Lógica y almacenamiento: `.venv-fonokids\Scripts\python.exe -m unittest discover -s server/tests -v` (necesita MySQL para las de almacenamiento).
- De punta a punta con audios de referencia (servidor y MySQL encendidos): `.venv-fonokids\Scripts\python.exe scripts\probar_evaluacion.py`.
  Son voces sintéticas de adulto: comprueban que el motor funciona, no el rendimiento con niños.

## Limitaciones pendientes
Sin validación con niños reales ni con especialistas; sin análisis de formantes ni de escape lateral (distorsiones finas); la detección de omisiones y adiciones
con voces sintéticas es débil; no hay autenticación de usuarios (solo PIN compartido para el profesional); el PIN viaja en la dirección del audio y del PDF (uso local).

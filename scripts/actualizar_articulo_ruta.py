import docx
RUTA = "documentacion/articulo/Articulo_FonoKids_borrador.docx"
d = docx.Document(RUTA)
P = list(d.paragraphs)

def reemp(p, viejo, nuevo):
    ok = False
    for r in p.runs:
        if viejo in r.text:
            r.text = r.text.replace(viejo, nuevo); ok = True
    assert ok, (viejo, p.text[:70])

reemp(P[7], "con una prueba inicial corta de 5 palabras en forma de adivinanza, un mapa que marca los sonidos a practicar, ejercicios sonido por sonido con videos de referencia, repaso espaciado,",
      "con una prueba inicial corta de 5 palabras (R suave, RR, S, L y P) que solo evalúa, sin corregir, un resumen de lo que falló, una ruta de 5 niveles por sonido que arma cada palabra por partes (rro, rro-pa, ropa), escucha automática, repaso espaciado,")
reemp(P[10], "with a short initial test of 5 words as a guessing game, a map that marks the sounds to practice, sound-by-sound exercises with reference videos, spaced review,",
      "with a short initial test of 5 words (soft R, RR, S, L and P) that only evaluates without correcting, a summary of what failed, a 5-level route per sound that builds each word by parts, automatic listening, spaced review,")
reemp(P[27], "de 5 palabras con dibujo a modo de adivinanza (R, S, L, D y G): el niño dice qué ve y, si no sabe, la mascota se lo explica. Su resultado marca esos círculos del mapa",
      "de 5 palabras con dibujo (pera, perro, sapo, luna y pato, para la R suave, la RR, la S, la L y la P): el niño dice qué ve, la aplicación avanza sola y no dice si estuvo bien o mal. Al terminar muestra un resumen de los sonidos a practicar y pasa directo a practicarlos. Su resultado marca esos círculos del mapa")
reemp(P[27], "un camino por sonido con pruebas al inicio, a la mitad y al final",
      "para cada sonido a practicar, una ruta de 5 niveles de palabras de fáciles a difíciles, con escucha automática, elogio graduado («¡Bien!», «¡Muy bien!», «¡Excelente!») y palabras armadas por partes que empiezan por el sonido practicado (rro, rro-pa, ropa); dos fallos seguidos activan una explicación y palabras nuevas, y el silencio nunca hace avanzar. Además, un camino por sonido con pruebas al inicio, a la mitad y al final")
reemp(P[30], "con 41 pruebas automáticas.", "con 68 pruebas automáticas de la interfaz y 33 del servidor. La prueba de 5 palabras, la ruta por sonido y la escucha automática no se han probado todavía con niños ni con una calibración con voces reales; el análisis de sílabas y sonidos cortos es el punto más débil.")
d.save(RUTA)
print("ok")

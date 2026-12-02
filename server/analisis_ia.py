"""Análisis para el profesional, armado DIRECTAMENTE de los datos medidos (sin modelo de lenguaje).

Los datos los miden los modelos de IA del proyecto: reconocimiento de voz en español, alineación de fonemas con wav2vec2 (puntaje GOP por sonido)
y la cámara (TCN + Conformer). Este módulo solo los ordena en un texto claro con una conclusión: qué sonidos tienen un posible problema, de qué
tipo (sustitución, omisión, distorsión, adición), cuáles hay que revisar y cuáles no se pudieron observar. No inventa nada: cada frase sale de un dato.
"""
TIPOS = {
    "sustitucion": "sustitución (se dice otro sonido en su lugar)",
    "omision": "omisión (el sonido no se dice)",
    "distorsion": "distorsión (el sonido sale deformado)",
    "adicion": "adición (se agrega un sonido de más)",
}


def _palabras(s):
    return ", ".join(sorted({d["palabra"] for d in s.get("datos", [])}))


def _tipos(s):
    return sorted({e.get("tipo") for d in s.get("datos", []) for e in d.get("errores", []) if e.get("tipo")})


def _detalle(s):
    """Una línea por palabra: qué se esperaba, qué se oyó y con qué puntaje."""
    L = []
    for d in s.get("datos", []):
        txt = f"«{d['palabra']}»: esperado /{d.get('esperado_ipa', '')}/"
        if d.get("producido_ipa"):
            txt += f", el modelo oyó /{d['producido_ipa']}/"
        for e in d.get("errores", []):
            txt += f"; {e.get('tipo')} de /{e.get('esperado')}/ → /{e.get('producido') or '—'}/ (puntaje {e.get('score_gop')})"
        if d.get("via") == "sonidos":
            alt = f" (o «{'», «'.join(d['alternativas'])}»)" if d.get("alternativas") else ""
            txt += f"; DICHA DISTINTO: identificada solo por los sonidos oídos como intento de «{d['palabra']}»{alt}, no por el texto"
        if d.get("camara") is not None:
            c = d["camara"]
            lectura = "boca como en una pronunciación correcta" if c >= 0.7 else ("boca distinta a la correcta" if c <= 0.35 else "cámara no segura")
            txt += f"; cámara: {lectura} ({round(c * 100)} %)"
        L.append("   · " + txt)
    return L


def redactar(resumen):
    """Devuelve (texto, generado_por, segundos)."""
    sonidos = resumen.get("sonidos", [])
    prob = [s for s in sonidos if s["resultado"].startswith("posible")]
    rev = [s for s in sonidos if s["resultado"].startswith("requiere") or s["resultado"].startswith("no conclu")]
    ok = [s for s in sonidos if s["resultado"] == "correcta"]
    noobs = resumen.get("no_observados", [])

    t = ["CONCLUSIÓN"]
    if prob:
        t.append("Se detectó un posible problema en: " + "; ".join(f"{s['nombre']} ({_palabras(s)})" for s in prob) + ".")
    else:
        t.append("No se detectó ningún sonido con posible problema en esta conversación.")
    if rev:
        t.append("Conviene revisar con un profesional: " + "; ".join(f"{s['nombre']} ({_palabras(s)})" for s in rev) + ".")
    if ok:
        t.append("Sin problema observado: " + "; ".join(f"{s['nombre']} ({_palabras(s)})" for s in ok) + ".")
    if noobs:
        t.append("No se pudieron observar (el niño no dijo palabras con estos sonidos): " + ", ".join(noobs) + ".")

    t += ["", "HALLAZGOS POR SONIDO"]
    if not sonidos:
        t.append("No hubo palabras objetivo en las respuestas del niño.")
    for s in sonidos:
        t.append(f"- {s['nombre']} (/{s['fonema']}/): {s['resultado']}.")
        t += _detalle(s)

    t += ["", "POSIBLES PROCESOS"]
    tipos = sorted({x for s in sonidos for x in _tipos(s)})
    if tipos:
        t.append("En los datos aparecen: " + "; ".join(TIPOS.get(x, x) for x in tipos) + ".")
    else:
        t.append("No aparecieron sustituciones, omisiones, distorsiones ni adiciones en los datos.")

    t += ["", "LIMITACIONES",
          (f"Grabación de {resumen.get('duracion_s', '?')} s con {resumen.get('palabras', '?')} palabras analizadas" if resumen.get("origen") == "archivo"
           else f"Una sola conversación de {resumen.get('preguntas', '?')} preguntas") +
          ", con pocas palabras por sonido. El modelo no distingue del todo la R suave de la fuerte, "
          "y con ruido o poca voz el resultado puede ser dudoso. Son posibles dificultades, no un diagnóstico.",
          "", "SUGERENCIAS PARA EL PROFESIONAL"]
    sug = []
    if prob:
        sug.append("Escuchar las grabaciones de " + ", ".join(s["nombre"] for s in prob) + " y confirmar o corregir el resultado.")
    if rev:
        sug.append("Repetir la evaluación de " + ", ".join(s["nombre"] for s in rev) + " con más palabras.")
    if noobs:
        sug.append("Repetir la conversación para observar " + ", ".join(noobs) + ".")
    if not sug:
        sug.append("Repetir la evaluación en unas semanas para confirmar.")
    t += ["- " + x for x in sug]
    return "\n".join(t), "Resumen automático de los datos medidos (sin modelo de lenguaje)", 0.0

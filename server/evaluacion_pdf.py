"""Informe individual en PDF (reportlab). Solo para el profesional: contiene información clínica que no se le muestra al niño."""
import io
import os
import time

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_FUENTE = None


def _fuente():
    """Una fuente con símbolos fonéticos (ɾ, ʝ, tʃ…): DejaVu Sans viene con matplotlib."""
    global _FUENTE
    if _FUENTE:
        return _FUENTE
    try:
        import matplotlib
        ruta = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf")
        negrita = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans-Bold.ttf")
        pdfmetrics.registerFont(TTFont("DejaVu", ruta))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", negrita))
        _FUENTE = ("DejaVu", "DejaVu-Bold")
    except Exception:
        _FUENTE = ("Helvetica", "Helvetica-Bold")
    return _FUENTE


ETIQUETAS_ESTADO = {
    "correcta": "Correcta", "posible_sustitucion": "Posible sustitución", "posible_omision": "Posible omisión", "posible_distorsion": "Posible distorsión",
    "posible_adicion": "Posible adición", "posible_inversion": "Posible inversión", "no_concluyente": "No concluyente", "requiere_revision": "Requiere revisión",
}


def generar_pdf(pf):
    normal, negrita = _fuente()
    est = getSampleStyleSheet()
    cuerpo = ParagraphStyle("c", parent=est["Normal"], fontName=normal, fontSize=9.5, leading=13)
    titulo = ParagraphStyle("t", parent=est["Title"], fontName=negrita, fontSize=17)
    h2 = ParagraphStyle("h2", parent=est["Heading2"], fontName=negrita, fontSize=12, spaceBefore=10, spaceAfter=4)
    chico = ParagraphStyle("s", parent=cuerpo, fontSize=8, textColor=colors.HexColor("#52606d"))

    def tabla(filas, anchos=None):
        t = Table(filas, colWidths=anchos, repeatRows=1)
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), normal), ("FONTNAME", (0, 0), (-1, 0), negrita), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e4e7eb")), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    n = pf.get("nino") or {}
    r = pf["resumen"]
    cont = [Paragraph("Informe de evaluación de la pronunciación", titulo),
            Paragraph(f"Niño/a: <b>{n.get('nombre', '—')}</b> &nbsp; Edad: {n.get('edad') or '—'} &nbsp; Tutor que autorizó: {n.get('tutor') or '—'} "
                      f"&nbsp; Fecha del informe: {time.strftime('%d/%m/%Y')}", cuerpo),
            Paragraph(pf["aviso"], chico), Spacer(1, 6)]

    cont.append(Paragraph("A. Resumen de la evaluación", h2))
    cont.append(tabla([["Palabras evaluadas", "Producciones", "Válidas", "Correctas", "Con posibles dificultades", "No concluyentes", "Sin revisar"],
                       [r["palabras_evaluadas"], r["producciones"], r["validas"], r["correctas"], r["con_dificultades"], r["no_concluyentes"], r["pendientes_de_revision"]]]))

    cont.append(Paragraph("B. Resultados por fonema", h2))
    filas = [["Fonema", "Intentos", "Correctas", "Con posibles errores", "Posiciones afectadas", "Palabras"]]
    for d in pf["por_fonema"]:
        filas.append([f"/{d['fonema']}/", d["intentos"], d["correctas"], d["con_errores"], ", ".join(d["posiciones"]) or "—", ", ".join(d["palabras"])[:60]])
    cont.append(tabla(filas, [1.6 * cm, 1.7 * cm, 1.9 * cm, 3.0 * cm, 3.2 * cm, 5.6 * cm]) if len(filas) > 1 else Paragraph("Sin datos todavía.", cuerpo))

    cont.append(Paragraph("C. Tipos de errores detectados", h2))
    t = pf["tipos_de_error"]
    cont.append(tabla([["Sustituciones", "Omisiones", "Distorsiones", "Adiciones"], [t.get("sustitucion", 0), t.get("omision", 0), t.get("distorsion", 0), t.get("adicion", 0)]]))

    cont.append(Paragraph("D. Evidencias (producciones con posibles dificultades)", h2))
    filas = [["#", "Palabra", "Esperado → producido (IPA)", "Estado (IA)", "Evidencia", "Confianza*", "Profesional"]]
    for p in pf["producciones"]:
        if p["estado_final"] in ("correcta", "no_concluyente") and not p["estado_profesional"]:
            continue
        ev_txt = "; ".join(e.get("evidencia", "") for e in (p["errores"] or p["avisos"]))[:140]
        filas.append([p["id"], p["palabra"], f"{p['ipa_esperado']} → {p['ipa_producido']}"[:46], ETIQUETAS_ESTADO.get(p["estado"], p["estado"]), ev_txt,
                      "—" if p["confianza"] is None else f"{p['confianza']:.2f}",
                      (ETIQUETAS_ESTADO.get(p["estado_profesional"], "") + (" — " + p["observacion"] if p["observacion"] else "")) if p["estado_profesional"] else "sin revisar"])
    cont.append(tabla([[Paragraph(str(c), cuerpo) for c in f] if i else f for i, f in enumerate(filas)], [0.8 * cm, 1.8 * cm, 3.6 * cm, 2.2 * cm, 5.0 * cm, 1.4 * cm, 2.6 * cm])
                if len(filas) > 1 else Paragraph("No hay producciones con posibles dificultades.", cuerpo))
    cont.append(Paragraph("* Nivel de evidencia acústica de la herramienta; no es una probabilidad clínica de trastorno.", chico))

    cont.append(Paragraph("E. Recomendaciones de práctica", h2))
    if pf["recomendaciones"]:
        for rec in pf["recomendaciones"]:
            cont.append(Paragraph(f"• /{rec['fonema']}/ — {rec['motivo']}. Ejercicios sugeridos: {', '.join(rec['ejercicios'])}.", cuerpo))
        cont.append(Paragraph("Son sugerencias de práctica relacionadas con los resultados; no constituyen un tratamiento clínico automático.", chico))
    else:
        cont.append(Paragraph("No hay recomendaciones: no se detectaron posibles dificultades.", cuerpo))

    if pf["evolucion"]:
        cont.append(Paragraph("Evolución entre evaluaciones", h2))
        cont.append(tabla([["Fecha", "Producciones válidas", "Correctas", "% correctas"]] +
                          [[time.strftime("%d/%m/%Y %H:%M", time.localtime(s["ts"])), s["validas"], s["correctas"], f"{round(100 * s['correctas'] / max(s['validas'], 1))} %"] for s in pf["evolucion"]]))

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm,
                      title="Informe de pronunciación — FonoKids").build(cont)
    return buf.getvalue()

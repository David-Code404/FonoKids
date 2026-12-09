"""Genera documentacion/Guia_para_grabar_FonoKids.pdf: una hoja para pasarle a alguien que va a grabar a niños (qué preguntar, cómo grabar y qué enviar).
Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\generar_guia_grabacion.py"""
import io
import os

from PIL import Image as PIL_Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(RAIZ, "documentacion", "Guia_para_grabar_FonoKids.pdf")
FUENTES = r"C:\Windows\Fonts"
pdfmetrics.registerFont(TTFont("Segoe", os.path.join(FUENTES, "segoeui.ttf")))
pdfmetrics.registerFont(TTFont("Segoe-B", os.path.join(FUENTES, "segoeuib.ttf")))
pdfmetrics.registerFontFamily("Segoe", normal="Segoe", bold="Segoe-B")

NOCHE, VERDE, CIAN, AMBAR, GRIS, CLARO = colors.HexColor("#0b1b2b"), colors.HexColor("#1fa971"), colors.HexColor("#0e8fb0"), colors.HexColor("#b97a00"), colors.HexColor("#5a6975"), colors.HexColor("#eef4f8")

base = ParagraphStyle("base", fontName="Segoe", fontSize=11, leading=15.5, textColor=colors.HexColor("#1d2a35"), alignment=TA_LEFT)
h1 = ParagraphStyle("h1", parent=base, fontName="Segoe-B", fontSize=22, leading=26, textColor=colors.white)
sub = ParagraphStyle("sub", parent=base, fontSize=11.5, textColor=colors.HexColor("#bcd3e3"))
h2 = ParagraphStyle("h2", parent=base, fontName="Segoe-B", fontSize=13.5, leading=18, textColor=CIAN, spaceBefore=12, spaceAfter=4)
peq = ParagraphStyle("peq", parent=base, fontSize=9.5, leading=13, textColor=GRIS)
cel = ParagraphStyle("cel", parent=base, fontSize=10.5, leading=14)
celb = ParagraphStyle("celb", parent=cel, fontName="Segoe-B")
cab = ParagraphStyle("cab", parent=cel, fontName="Segoe-B", textColor=colors.white)


EMOJI = {"nombre": "👋", "carro": "🚗", "flor": "🌸", "sopa": "🍲", "globo": "🎈", "serpiente": "🐍", "torre": "🏰",
         "cama": "🛏", "casa": "🏠", "gato": "🐱", "gorra": "🧢", "sapo": "🐸", "cohete": "🚀"}
_cache = {}


def imagen(clave, lado_cm):
    """Imagen a color de la palabra (emoji dibujado con la fuente de Windows), recortada y cuadrada."""
    if clave not in _cache:
        f = ImageFont.truetype(os.path.join(FUENTES, "seguiemj.ttf"), 109)
        im = PIL_Image.new("RGBA", (200, 200), (255, 255, 255, 0))
        ImageDraw.Draw(im).text((100, 100), EMOJI[clave], font=f, embedded_color=True, anchor="mm")
        im = im.crop(im.getbbox())
        lado = max(im.size)
        cuadro = PIL_Image.new("RGBA", (lado, lado), (255, 255, 255, 0))
        cuadro.paste(im, ((lado - im.size[0]) // 2, (lado - im.size[1]) // 2), im)
        _cache[clave] = cuadro.resize((256, 256), PIL_Image.LANCZOS)
    b = io.BytesIO()
    _cache[clave].save(b, format="PNG")
    b.seek(0)
    return Image(b, width=lado_cm * cm, height=lado_cm * cm)


def vinetas(items):
    return [Paragraph(f"<font color='#1fa971'><b>•</b></font>&nbsp;&nbsp;{t}", ParagraphStyle("v", parent=base, leftIndent=14, firstLineIndent=-12, spaceAfter=3)) for t in items]


def build():
    doc = SimpleDocTemplate(SALIDA, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm,
                            title="FonoKids: guía para grabar a los niños", author="FonoKids")
    historia = []
    # solo las imagenes: el niño dice la palabra
    palabras = ["carro", "flor", "sopa", "globo", "serpiente", "torre", "cama", "casa", "gato", "gorra", "sapo", "cohete"]
    filas_t = []
    for i in range(0, len(palabras), 3):
        filas_t.append([Table([[Paragraph(f"<b>{k}</b>", ParagraphStyle("tj", parent=base, fontName="Segoe-B", fontSize=16, alignment=1))], [imagen(k, 3.8)]], colWidths=[5.6 * cm], style=TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")])) for k in palabras[i:i + 3]])
    tj = Table(filas_t, colWidths=[5.8 * cm] * 3, rowHeights=[6.2 * cm] * len(filas_t))
    tj.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6df")), ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6df")), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))

    # pagina 2: juego «una bien, una mal» (palabras dichas mal a proposito, explicadas de forma simple)
    gr = ParagraphStyle("gr", parent=base, fontSize=11.5, leading=15)
    grb = ParagraphStyle("grb", parent=gr, fontName="Segoe-B")
    grc = ParagraphStyle("grc", parent=gr, fontName="Segoe-B", textColor=colors.white, fontSize=11, leading=13)
    # (palabra, sustitucion, omision, distorsion, adicion): cada palabra mal lleva entre parentesis como leerla (silabas)
    err = [
        ("carro", ("calo", "ca-lo"), ("cao", "ca-o"), ("caro", "ca-ro", "la R vibra una sola vez"), ("cararro", "ca-ra-rro")),
        ("flor", ("flol", "flol"), ("flo", "flo"), ("fthor", "f-thor", "lengua entre los dientes"), ("felor", "fe-lor")),
        ("sopa", ("topa", "to-pa"), ("opa", "o-pa"), ("thopa", "tho-pa", "lengua entre los dientes"), ("esopa", "e-so-pa")),
        ("globo", ("grobo", "gro-bo"), ("gobo", "go-bo"), ("gthobo", "g-tho-bo", "lengua entre los dientes"), ("gelobo", "ge-lo-bo")),
        ("serpiente", ("terpiente", "ter-pien-te"), ("sepiente", "se-pien-te"), ("therpiente", "ther-pien-te", "lengua entre los dientes"), ("esserpiente", "es-ser-pien-te")),
        ("torre", ("tole", "to-le"), ("toe", "to-e"), ("tore", "to-re", "la R vibra una sola vez"), ("torrere", "to-rre-re")),
    ]
    peq = ParagraphStyle("peq", parent=gr, fontSize=10, leading=12, textColor=colors.HexColor("#5a6b78"))
    def cel_mal(x, truco=False):
        c = [Paragraph(x[0], grb), Paragraph("se lee: " + x[1], peq)]
        if truco:
            c.append(Paragraph("<i>" + x[2] + "</i>", peq))
        return c
    filas2 = [[Paragraph(h, grc) for h in ("Imagen", "SUSTITUCIÓN<br/>cambia una letra", "OMISIÓN<br/>quita una letra", "DISTORSIÓN<br/>truco con la boca", "ADICIÓN<br/>agrega algo")]]
    for w, su, om, di, ad in err:
        filas2.append([[imagen(w, 1.6), Paragraph(w, ParagraphStyle('pw', parent=grb, alignment=1, fontSize=11))], cel_mal(su), cel_mal(om), cel_mal(di, True), cel_mal(ad)])
    t2 = Table(filas2, colWidths=[2.7 * cm, 3.1 * cm, 3.0 * cm, 5.3 * cm, 3.3 * cm], repeatRows=1)
    t2.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), CIAN), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CLARO]), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6df")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("ALIGN", (0, 1), (0, -1), "CENTER")]))
    historia += [Paragraph("Juego: una bien y otra mal", h2),
                 Paragraph("Para probar que la herramienta detecta los errores, jueguen así con cada imagen:", gr), Spacer(1, 4)] + [
        Paragraph(f"<b>{n}.</b>&nbsp;&nbsp;{t}", ParagraphStyle("pas", parent=gr, leftIndent=18, firstLineIndent=-18, spaceAfter=4)) for n, t in (
            (1, "Muéstrale la imagen y que diga la palabra <b>bien</b>."),
            (2, "Dile: «Ahora hazlo <b>mal</b>, como un robot o un bebé». Léele la palabra mal tal como dice «se lee» y que la repita."),
            (3, "Una bien, una mal, una bien, una mal. Con <b>una palabra mal por imagen</b> alcanza (cambia de columna cada vez)."),
            (4, "Si es muy chiquito para hacerlo, la dice un adulto. <b>Anota cuál dijo.</b>"))] + [Spacer(1, 8), t2, Spacer(1, 6), Paragraph("<b>th</b> = saca la lengua entre los dientes, como en la palabra inglesa «think».", peq)]
    doc.build(historia)
    print("guardado:", SALIDA)


def build_tipos():
    """PDF aparte: solo los 4 tipos de error con su explicación y un ejemplo."""
    salida = SALIDA.replace("Guia_para_grabar_FonoKids", "Tipos_de_error_FonoKids")
    doc = SimpleDocTemplate(salida, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.8 * cm, bottomMargin=1.5 * cm,
                            title="FonoKids: tipos de error", author="FonoKids")
    gr = ParagraphStyle("gr2", parent=base, fontSize=12, leading=16)
    grb = ParagraphStyle("grb2", parent=gr, fontName="Segoe-B")
    grc = ParagraphStyle("grc2", parent=gr, fontName="Segoe-B", textColor=colors.white)
    filas = [[Paragraph(h, grc) for h in ("Tipo", "Qué es", "Ejemplo")]]
    for t, q, e in (("Sustitución", "Cambia un sonido por otro", "«carro» → «calo»"),
                    ("Omisión", "Se come un sonido", "«globo» → «gobo»"),
                    ("Distorsión", "Dice el sonido, pero mal hecho", "S con la lengua entre los dientes, R de una sola vibración"),
                    ("Adición", "Agrega un sonido de más", "«sopa» → «esopa»")):
        filas.append([Paragraph(t, grb), Paragraph(q, gr), Paragraph(e, gr)])
    tb = Table(filas, colWidths=[3.6 * cm, 6.2 * cm, 7.6 * cm])
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), CIAN), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CLARO]), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6df")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    doc.build([Paragraph("Los 4 tipos de error", h2), Spacer(1, 6), tb])
    print("guardado:", salida)


if __name__ == "__main__":
    build()
    build_tipos()

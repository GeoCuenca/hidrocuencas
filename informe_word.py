"""
informe_word.py
---------------
Informe en Word (.docx) de una cuenca con todos los parámetros que calcula GeoCuenca: información general,
parámetros morfométricos con su fuente, índices con fórmula e interpretación, curva hipsométrica, red de drenaje
(con el mismo mapa de la página), mapa de elevaciones, verificaciones (QGIS y Global Watersheds), clima medio
mensual, variabilidad climática, métodos, fuentes y la constancia del uso de inteligencia artificial.

Cada página lleva la marca de agua de GeoCuenca (texto en diagonal en el encabezado, como la «marca de agua» de
Word) y el pie con la constancia. Se arma con python-docx; las gráficas se dibujan con matplotlib.
"""
import datetime
import io
import math

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

import marca
import metodos

AZUL_OSCURO = RGBColor(0x0F, 0x3B, 0x3F)
AZUL = RGBColor(0x1D, 0x6E, 0x8C)
GRIS = RGBColor(0x4A, 0x64, 0x61)
FUENTE = "Calibri"


# ---------------------------------------------------------------
# Utilidades de formato
# ---------------------------------------------------------------
def _es(v, dec=2):
    """Número con formato colombiano (punto de miles, coma decimal), sin ceros de sobra."""
    if v is None:
        return "—"
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, float) and math.isnan(v):
        return "—"
    if float(v).is_integer():
        t = f"{v:,.0f}"
    else:
        t = f"{v:,.{dec}f}"
        if "." in t:
            t = t.rstrip("0").rstrip(".")
    return t.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _sombrear(celda, color_hex):
    tc = celda._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color_hex)
    tc.append(shd)


def _repetir_encabezado(fila):
    trPr = fila._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def _tabla(doc, encabezados, filas, anchos_cm, tam=8.5, grupo_color="E4ECEA"):
    """Tabla con encabezado de color que se repite en cada página. Una fila que es solo una cadena es un subtítulo."""
    t = doc.add_table(rows=1, cols=len(encabezados))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for c, enc in enumerate(encabezados):
        celda = t.rows[0].cells[c]
        celda.text = ""
        r = celda.paragraphs[0].add_run(str(enc))
        r.bold, r.font.size, r.font.color.rgb = True, Pt(tam), RGBColor(0xFF, 0xFF, 0xFF)
        _sombrear(celda, "0F3B3F")
    _repetir_encabezado(t.rows[0])
    for valores in filas:
        fila = t.add_row()
        if isinstance(valores, str):
            celda = fila.cells[0].merge(fila.cells[-1])
            celda.text = ""
            r = celda.paragraphs[0].add_run(valores)
            r.bold, r.font.size, r.font.color.rgb = True, Pt(tam), AZUL
            _sombrear(celda, grupo_color)
            continue
        for c, v in enumerate(valores):
            celda = fila.cells[c]
            celda.text = ""
            p = celda.paragraphs[0]
            r = p.add_run(_es(v, 3) if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v or "—"))
            r.font.size = Pt(tam)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for c, ancho in enumerate(anchos_cm):  # gridCol (LibreOffice/Google) y ancho de cada celda (Word)
        t.columns[c].width = Cm(ancho)
    for fila in t.rows:
        for c, ancho in enumerate(anchos_cm):
            fila.cells[c].width = Cm(ancho)
    doc.add_paragraph()
    return t


def _parrafo(doc, texto, tam=10.5, italica=False, color=None, negrita=False, alinear=None):
    p = doc.add_paragraph()
    r = p.add_run(texto)
    r.font.size, r.italic, r.bold = Pt(tam), italica, negrita
    if color:
        r.font.color.rgb = color
    if alinear:
        p.alignment = alinear
    return p


def _nota(doc, texto):
    return _parrafo(doc, texto, 8.5, italica=True, color=GRIS)


def _imagen(doc, png, ancho_cm=16.5, pie=None):
    doc.add_picture(io.BytesIO(png), width=Cm(ancho_cm))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    if pie:
        p = _nota(doc, pie)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER


# ---------------------------------------------------------------
# Marca de agua (encabezado) y pie
# ---------------------------------------------------------------
_VML = (
    '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">'
    '<w:rPr><w:noProof/></w:rPr><w:pict>'
    '<v:shapetype id="_x0000_t136" coordsize="21600,21600" o:spt="136" adj="10800" '
    'path="m@7,l@8,m@5,21600l@6,21600e">'
    '<v:formulas><v:f eqn="sum #0 0 10800"/><v:f eqn="prod #0 2 1"/><v:f eqn="sum 21600 0 @1"/>'
    '<v:f eqn="sum 0 0 @2"/><v:f eqn="sum 21600 0 @3"/><v:f eqn="if @0 @3 0"/><v:f eqn="if @0 21600 @1"/>'
    '<v:f eqn="if @0 0 @2"/><v:f eqn="if @0 @4 21600"/><v:f eqn="mid @5 @6"/><v:f eqn="mid @8 @5"/>'
    '<v:f eqn="mid @7 @8"/><v:f eqn="mid @6 @7"/><v:f eqn="sum @6 0 @5"/></v:formulas>'
    '<v:path textpathok="t" o:connecttype="custom" o:connectlocs="@9,0;@10,10800;@11,21600;@12,10800" '
    'o:connectangles="270,180,90,0"/><v:textpath on="t" fitshape="t"/>'
    '<v:handles><v:h position="#0,bottomRight" xrange="6629,14971"/></v:handles>'
    '<o:lock v:ext="edit" text="t" shapetype="t"/></v:shapetype>'
    '<v:shape id="GeoCuencaMarcaAgua" o:spid="_x0000_s2049" type="#_x0000_t136" '
    'style="position:absolute;margin-left:0;margin-top:0;width:470pt;height:62pt;rotation:315;z-index:-251654144;'
    'mso-position-horizontal:center;mso-position-horizontal-relative:margin;mso-position-vertical:center;'
    'mso-position-vertical-relative:margin" o:allowincell="f" fillcolor="#C9D6D8" stroked="f">'
    '<v:fill opacity=".35"/>'
    '<v:textpath style="font-family:&quot;Calibri&quot;;font-size:1pt" string="{texto}"/>'
    '</v:shape></w:pict></w:r>')


def _marca_agua(seccion):
    p = seccion.header.paragraphs[0] if seccion.header.paragraphs else seccion.header.add_paragraph()
    p._p.append(parse_xml(_VML.replace("{texto}", marca.MARCA_CORTA)))


def _campo(parrafo, instruccion, tam=8):
    """Campo de Word (número de página, etc.)."""
    for tipo, texto in (("begin", None), (None, instruccion), ("separate", None), (None, "1"), ("end", None)):
        r = parrafo.add_run()
        r.font.size = Pt(tam)
        if tipo:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), tipo)
            r._r.append(fc)
        elif texto == instruccion:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = f" {instruccion} "
            r._r.append(it)
        else:
            r.text = texto


def _encabezado_y_pie(seccion, nombre):
    enc = seccion.header.paragraphs[0]
    r = enc.add_run(f"{marca.MARCA} — Informe de la cuenca {nombre}")
    r.font.size, r.font.color.rgb = Pt(8), GRIS
    _marca_agua(seccion)
    pie = seccion.footer.paragraphs[0]
    r = pie.add_run(f"{marca.CONSTANCIA_IA_CORTA}   ·   {marca.URL}   ·   Página ")
    r.font.size, r.font.color.rgb = Pt(8), GRIS
    _campo(pie, "PAGE")
    r = pie.add_run(" de ")
    r.font.size, r.font.color.rgb = Pt(8), GRIS
    _campo(pie, "NUMPAGES")


# ---------------------------------------------------------------
# Gráficas (matplotlib)
# ---------------------------------------------------------------
def _figura(ancho=7.0, alto=3.6):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.color": "#DDE5E6", "grid.linewidth": 0.6})
    fig, ax = plt.subplots(figsize=(ancho, alto), dpi=160)
    return plt, fig, ax


def _png_figura(plt, fig):
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    plt.close(fig)
    return marca.png_con_marca(buf.getvalue(), opacidad=0.07)


def grafica_hipsometrica(res):
    plt, fig, ax = _figura(6.4, 4.0)
    hmin, hmax = res["cota_min_m"], res["cota_max_cuenca_m"]
    xs = [a for h, a in res["curva_hipsometrica"]]
    ys = [h for h, a in res["curva_hipsometrica"]]
    x = [i / 100 for i in range(101)]
    for nombre, f, color, estilo in (("Juventud", lambda v: 1 - v ** 2, "#E57373", "--"),
                                     ("Madurez", lambda v: 1 - v, "#7CB342", ":"),
                                     ("Vejez", lambda v: (1 - v) ** 2, "#F2B544", "-.")):
        ax.plot(x, [f(v) for v in x], estilo, color=color, lw=1.1, label=f"Etapa de {nombre.lower()}")
    ax.plot(xs, ys, color="#1D6E8C", lw=2.4, label="Cuenca")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Área relativa sobre la cota (a/A)")
    ax.set_ylabel("Altura relativa (h/H)")
    ax.set_title(f"Curva hipsométrica (integral = {_es(res['integral_hipsometrica'], 3)})", fontsize=10)
    ax.legend(fontsize=8, frameon=False)
    return _png_figura(plt, fig)


def grafica_horton(red):
    plt, fig, axs = _figura(7.0, 3.0)
    plt.close(fig)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.0, 3.0), dpi=160)
    ords = [f["orden"] for f in red["por_orden"]]
    a1.bar(ords, [f["numero"] for f in red["por_orden"]], color="#1D6E8C")
    a1.set_yscale("log")
    a1.set_title("Número de cauces por orden", fontsize=9)
    a1.set_xlabel("Orden de Strahler")
    a2.bar(ords, [f["longitud_media_km"] for f in red["por_orden"]], color="#38A3B8")
    a2.set_yscale("log")
    a2.set_title("Longitud media por orden (km)", fontsize=9)
    a2.set_xlabel("Orden de Strahler")
    for a in (a1, a2):
        a.set_xticks(ords)
    return _png_figura(plt, fig)


def grafica_clima(clima):
    m = clima["mensual"]
    plt, fig, ax = _figura(7.0, 3.4)
    meses = m["Mes"]
    if "Precipitación (mm)" in m:
        ax.bar(meses, [v or 0 for v in m["Precipitación (mm)"]], color="#38A3B8", label="Precipitación (mm)")
        ax.set_ylabel("Precipitación (mm)")
    if "Temperatura (°C)" in m:
        ax2 = ax.twinx()
        ax2.plot(meses, m["Temperatura (°C)"], "o-", color="#C2410C", lw=1.8, label="Temperatura (°C)")
        ax2.set_ylabel("Temperatura (°C)")
        ax2.grid(False)
        ax2.spines["right"].set_visible(True)
    ax.set_title(f"Climograma (NASA POWER, {clima.get('periodo', '')})", fontsize=10)
    return _png_figura(plt, fig)


# ---------------------------------------------------------------
# Informe
# ---------------------------------------------------------------
def informe_cuenca(cuenca, params, indices, res=None, red=None, mapas=None, comparacion=None, clima=None,
                   variab=None, fuentes=(), fase_erosiva=None, avisos=()):
    """Devuelve los bytes del .docx."""
    hoy = datetime.date.today()
    nombre = cuenca["nombre"]
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = FUENTE, Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FUENTE)
    for nivel, tam in ((1, 15), (2, 12.5)):
        h = doc.styles[f"Heading {nivel}"]
        h.font.name, h.font.size, h.font.color.rgb, h.font.bold = FUENTE, Pt(tam), AZUL_OSCURO, True
        h.element.rPr.rFonts.set(qn("w:eastAsia"), FUENTE)
        h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(14 if nivel == 1 else 10), Pt(6)
        h.paragraph_format.keep_with_next = True
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.59), Cm(27.94)  # carta
    sec.orientation = WD_ORIENT.PORTRAIT
    for lado in ("left_margin", "right_margin"):
        setattr(sec, lado, Cm(2.2))
    sec.top_margin, sec.bottom_margin = Cm(2.2), Cm(2.0)
    _encabezado_y_pie(sec, nombre)
    doc.core_properties.title = f"Informe de la cuenca {nombre}"
    doc.core_properties.author = "GeoCuenca — Hidrología, Universidad de Pamplona"
    doc.core_properties.comments = marca.CONSTANCIA_IA_CORTA
    doc.core_properties.keywords = "GeoCuenca; cuenca; morfometría; red de drenaje; Claude (Anthropic)"

    # Portada
    for _ in range(5):
        doc.add_paragraph()
    _parrafo(doc, "INFORME DE LA CUENCA", 12, color=AZUL, negrita=True, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, nombre, 24, color=AZUL_OSCURO, negrita=True, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, f'Municipio de {cuenca["municipio"]}, {cuenca["departamento"]} ({cuenca["pais"]})', 12,
             alinear=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_paragraph()
    _parrafo(doc, "Parámetros morfométricos, red de drenaje, hipsometría, clima y variabilidad climática", 11,
             italica=True, color=GRIS, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    for _ in range(6):
        doc.add_paragraph()
    _parrafo(doc, "Hidrología — Universidad de Pamplona", 11, negrita=True, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, f"Generado con GeoCuenca ({marca.URL}) el {hoy.isoformat()}", 10,
             alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, marca.CONSTANCIA_IA_CORTA, 9, italica=True, color=GRIS, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # 1. Información general
    doc.add_heading("1. Información general", 1)
    info = [("Cuenca", nombre), ("Municipio", cuenca["municipio"]), ("Departamento", cuenca["departamento"]),
            ("País", cuenca["pais"])]
    if cuenca.get("autoridad_ambiental"):
        info.append(("Autoridad ambiental", cuenca["autoridad_ambiental"]))
    if cuenca.get("corriente_principal"):
        info.append(("Corriente principal", cuenca["corriente_principal"]))
    if res:
        info += [("Punto de cierre (lat, lon)",
                  f'{_es(res["cierre_ajustado"][0], 5)}; {_es(res["cierre_ajustado"][1], 5)}'),
                 ("Modelo de elevación", f'Copernicus DEM GLO-30 (celdas de ≈{res["resolucion_m"]:.0f} m)')]
    if red:
        info.append(("Umbral de la red de drenaje", f'{_es(red["umbral_km2"], 2)} km² (el elegido en la página)'))
    if cuenca.get("busqueda"):
        info.append(("Origen", "Cuenca encontrada con el buscador; resultados automáticos y provisionales"))
    _tabla(doc, ["Dato", "Detalle"], info, [5.5, 11.5], tam=9.5)
    for a in avisos:
        _nota(doc, f"Aviso: {a}")

    # 2. Resumen de resultados
    doc.add_heading("2. Resumen de resultados", 1)
    por_nombre = {f["Índice"]: f for f in indices}

    def pv(clave):
        p = params.get(clave)
        return p["valor"] if p else None
    datos = [("Área", pv("area"), "km²"), ("Perímetro", pv("perimetro"), "km"),
             ("Longitud axial", pv("longitud_axial"), "km"), ("Longitud del cauce principal", pv("longitud_cauce"), "km"),
             ("Cota mínima (punto de cierre)", pv("cota_min"), "m s.n.m."),
             ("Cota máxima de la cuenca", pv("cota_max_cuenca"), "m s.n.m."),
             ("Pendiente media de la cuenca", pv("pendiente_cuenca"), "%"),
             ("Orden de la cuenca (Strahler)", pv("orden_cuenca"), "—")]
    for ind, uni in (("Coeficiente de compacidad (Kc)", "—"), ("Factor de forma (Kf)", "—"),
                     ("Densidad de drenaje (Dd)", "km/km²"), ("Relación de bifurcación media (Rb)", "—"),
                     ("Tc — promedio de los métodos", "h")):
        datos.append((ind, por_nombre.get(ind, {}).get("Valor"), uni))
    if res:
        datos += [("Integral hipsométrica", round(res["integral_hipsometrica"], 3), "—"),
                  ("Altitud media de la cuenca", round(res["altitud_media_m"], 1), "m s.n.m.")]
    if clima:
        datos += [("Precipitación media anual (NASA POWER)", clima.get("precipitacion_anual"), "mm"),
                  ("Temperatura media (NASA POWER)", clima.get("temperatura_anual"), "°C"),
                  ("Radiación solar media diaria (NASA POWER)", clima.get("radiacion_anual"), "kWh/m²/día")]
    _tabla(doc, ["Dato", "Valor", "Unidad"], datos, [9.5, 4, 3.5], tam=9.5)

    # 3. Parámetros morfométricos
    doc.add_heading("3. Parámetros morfométricos básicos", 1)
    _nota(doc, "Cada valor con su tipo y su fuente para que se pueda verificar. «—» = dato pendiente, sin fuente "
               "verificable todavía.")
    filas = [(p["nombre"], p["valor"], p["unidad"], {"oficial": "Oficial", "calculado": "Calculado",
                                                       "satelital": "Satelital"}.get(p.get("tipo"), p.get("tipo") or "—")
              + (" (provisional)" if p.get("provisional") else ""), p.get("fuente") or "Pendiente")
             for p in params.values()]
    _tabla(doc, ["Parámetro", "Valor", "Unidad", "Tipo", "Fuente"], filas, [4.6, 2.2, 1.8, 2.4, 6.2])
    doc.add_heading("Método de cada parámetro", 2)
    for p in params.values():
        if p.get("metodo") and p["valor"] is not None:
            par = doc.add_paragraph()
            r = par.add_run(f'{p["nombre"]}: ')
            r.bold, r.font.size = True, Pt(9)
            par.add_run(p["metodo"]).font.size = Pt(9)

    # 4. Índices
    doc.add_heading("4. Índices morfométricos", 1)
    filas, grupo = [], None
    for f in indices:
        if f["Grupo"] != grupo:
            grupo = f["Grupo"]
            filas.append(grupo)
        filas.append((f["Índice"], f["Valor"], f["Unidad"], f["Fórmula"], f["Interpretación"] or ""))
    _tabla(doc, ["Índice", "Valor", "Unidad", "Fórmula", "Interpretación"], filas, [4.4, 1.9, 1.6, 4.3, 5.0])
    doc.add_heading("Referencias de los índices", 2)
    vistas = []
    for f in indices:
        r = f.get("Referencia")
        if r and not r.startswith("Requiere") and r not in vistas:
            vistas.append(r)
            _parrafo(doc, r, 9)

    # 5. Hipsometría
    if res and res.get("hipsometria_clases"):
        doc.add_heading("5. Curva hipsométrica", 1)
        hmin, hmax = res["cota_min_m"], res["cota_max_cuenca_m"]
        hi = res["integral_hipsometrica"]
        _parrafo(doc, f"Integral hipsométrica: {_es(hi, 3)}"
                      + (f" — {fase_erosiva(hi)}" if fase_erosiva else "")
                      + f". Cota mínima {_es(round(hmin))} m, mediana {_es(round(res['cota_mediana_m']))} m, media "
                        f"{_es(round(res['altitud_media_m']))} m y máxima {_es(round(hmax))} m s.n.m.; relieve "
                        f"{_es(round(hmax - hmin))} m.")
        _imagen(doc, grafica_hipsometrica(res), 14, "Figura: curva hipsométrica de la cuenca y curvas de referencia "
                                                  "de las etapas del ciclo erosivo (Strahler, 1952).")
        filas = [(c["cota"], round(c["area_bajo_km2"], 3), round(c["area_sobre_km2"], 3),
                  round(min(1.0, c["area_sobre_km2"] / res["area_km2"]), 4),
                  round(min(1.0, max(0.0, (c["cota"] - hmin) / (hmax - hmin))), 4)) for c in res["hipsometria_clases"]]
        _tabla(doc, ["Cota (m s.n.m.)", "Área bajo la cota (km²)", "Área sobre la cota (km²)", "a/A", "h/H"], filas,
               [3.4, 3.6, 3.6, 3.2, 3.2])

    # 6. Red de drenaje
    if red and red.get("por_orden"):
        doc.add_heading("6. Red de drenaje", 1)
        area = res["area_km2"] if res else None
        n_total = sum(f["numero"] for f in red["por_orden"])
        _parrafo(doc, f'Con un umbral de {_es(red["umbral_km2"], 2)} km² la red tiene {_es(n_total)} cauces y '
                      f'{_es(red["longitud_total_km"], 2)} km; la cuenca es de orden {red["orden_max"]} según Strahler'
                      + (f'; relación de bifurcación media {_es(red["rb_medio"], 2)}' if red.get("rb_medio") else "")
                      + (f'; densidad de drenaje {_es(red["longitud_total_km"] / area, 2)} km/km² y frecuencia de '
                         f'cauces {_es(n_total / area, 2)} cauces/km².' if area else "."))
        mapa_red = next((png for t, png in (mapas or []) if "red de drenaje" in t.lower()), None)
        if mapa_red:
            _imagen(doc, mapa_red, 17, "Mapa: red de drenaje por orden de Strahler. Es el mismo mapa de la sección "
                                       "«Red de drenaje» de la página (mismo umbral, colores y números de orden).")
        doc.add_heading("Leyes de Horton por orden", 2)
        filas = [(f["orden"], f["numero"], round(f["longitud_km"], 2), round(f["longitud_media_km"], 3),
                  round(f["rb"], 2) if f["rb"] else "—", round(f["rl"], 2) if f["rl"] else "—")
                 for f in red["por_orden"]]
        _tabla(doc, ["Orden (u)", "Nu", "Longitud total (km)", "Longitud media (km)", "Rb = Nu/Nu+1",
                     "RL = Lu+1/Lu"], filas, [2.2, 2.2, 3.4, 3.4, 3.0, 3.0])
        _imagen(doc, grafica_horton(red), 15, "Figura: número de cauces y longitud media por orden (escala "
                                              "logarítmica).")
        doc.add_heading("Métodos de la red de drenaje", 2)
        _tabla(doc, ["Paso", "Método", "Cómo se aplica en GeoCuenca", "Referencia"],
               [(a, b, f"{c} (Código: {e}.)", d) for a, b, c, d, e in metodos.METODOS_RED], [2.8, 3.0, 6.4, 5.0],
               tam=8)

    # 7. Mapa de elevaciones
    mapa_elev = next((png for t, png in (mapas or []) if "elevaciones" in t.lower()), None)
    if mapa_elev:
        doc.add_heading("7. Mapa de elevaciones", 1)
        _imagen(doc, mapa_elev, 17, "Mapa: elevaciones del Copernicus DEM GLO-30 con sombreado del relieve.")

    # 8. Verificaciones
    ver = cuenca.get("verificacion_qgis")
    if comparacion or ver:
        doc.add_heading("8. Verificación de la delimitación", 1)
    if ver:
        filas = []
        for clave in ("area", "perimetro", "longitud_axial"):
            p, q = params.get(clave), ver.get("valores", {}).get(clave)
            if p and p["valor"] is not None and q is not None:
                filas.append((p["nombre"], p["unidad"], p["valor"], q, round(abs(p["valor"] - q) / q * 100, 2)))
        if filas:
            doc.add_heading("Con QGIS (equipo)", 2)
            _tabla(doc, ["Parámetro", "Unidad", "Página", "QGIS", "Error relativo (%)"], filas, [4.5, 2, 3, 3, 4])
            _nota(doc, f'QGIS: {ver["fuente"]}.')
    if comparacion:
        doc.add_heading("Con Global Watersheds (MERIT-Hydro)", 2)
        dif = comparacion.get("diferencia_pct")
        _tabla(doc, ["Dato", "Valor", "Unidad"], [
            ("Área GeoCuenca (Copernicus DEM)", round(comparacion["area_km2"], 2), "km²"),
            ("Área Global Watersheds", comparacion["area_ref_km2"], "km²"),
            ("Diferencia (GeoCuenca − GW) / GW", round(dif, 2) if dif is not None else "—", "%"),
            ("Coincidencia espacial (índice de Jaccard)", round(comparacion["jaccard"] * 100, 1), "%")],
            [9, 4, 3])
        _nota(doc, f'{comparacion.get("fuente", "")}. Consulta: {comparacion.get("url", "")}')

    # 9. Clima medio mensual
    if clima:
        doc.add_heading("9. Clima medio mensual (NASA POWER)", 1)
        _parrafo(doc, f"Precipitación media anual {_es(clima.get('precipitacion_anual'), 0)} mm, temperatura media "
                      f"{_es(clima.get('temperatura_anual'), 1)} °C y radiación solar media "
                      f"{_es(clima.get('radiacion_anual'), 2)} kWh/m²/día (periodo {clima.get('periodo', '')}). "
                      "Resolución ≈0,5°: representa la región, no cada ladera de la cuenca.")
        _imagen(doc, grafica_clima(clima), 15)
        m = clima["mensual"]
        claves = [k for k in m if k != "Mes"]
        filas = [[m["Mes"][i]] + [round(m[k][i], 2) if isinstance(m[k][i], (int, float)) else m[k][i] for k in claves]
                 for i in range(len(m["Mes"]))]
        ancho = 15.0 / max(1, len(claves))
        _tabla(doc, ["Mes"] + claves, filas, [2.0] + [ancho] * len(claves))
        _nota(doc, f"Consulta: {clima.get('url', '')}")

    # 10. Variabilidad climática
    if variab:
        import variabilidad as v
        doc.add_heading("10. Variabilidad climática", 1)
        anual, normales, tend = variab["anual_df"], variab["normales"], variab["tendencias"]
        filas = []
        for var, cfg in v.VARIABLES.items():
            serie = anual[cfg["columna"]].dropna()
            if serie.empty or normales.get(var) is None:
                continue
            t = tend.get(var)
            filas.append((cfg["nombre"], cfg["unidad"], f'{int(anual.loc[serie.index, "anio"].min())}–'
                          f'{int(anual.loc[serie.index, "anio"].max())}', round(normales[var], 2),
                          round(float(100 * serie.std(ddof=1) / serie.mean()), 1),
                          round(t["sen"] * 10, 3) if t else "—",
                          (("< 0,0001" if t["p"] < 0.0001 else round(t["p"], 4)) if t else "—"),
                          ("Sí" if t["significativa"] else "No") if t else "—"))
        _tabla(doc, ["Variable", "Unidad", "Años", "Normal 1991–2020", "CV (%)", "Sen por década", "p (M-K)",
                     "¿Signif. 5 %?"], filas, [2.9, 2.0, 1.9, 2.4, 1.6, 2.4, 1.8, 2.0], tam=8)
        fases = variab.get("fases") or {}
        if fases:
            ninos = sorted(a for a, f in fases.items() if str(f[0]).startswith("El Niño"))
            ninas = sorted(a for a, f in fases.items() if str(f[0]).startswith("La Niña"))
            _parrafo(doc, f"Años El Niño: {', '.join(map(str, ninos)) or '—'}. Años La Niña: "
                          f"{', '.join(map(str, ninas)) or '—'} (ONI de la NOAA CPC; criterio de GeoCuenca: 6 meses o "
                          "más del año dentro de un episodio).", 9)
        _nota(doc, "Precipitación: GPM IMERG promediada en la cuenca (desde 1999). Temperatura y radiación: NASA "
                   "POWER. Tendencia: pendiente de Sen y prueba de Mann-Kendall.")

    # 11. Métodos
    doc.add_heading("11. Métodos", 1)
    for titulo, lista in (("Delimitación, morfometría e hipsometría", metodos.METODOS_CUENCA),
                          ("Clima, variabilidad y lluvia", metodos.METODOS_CLIMA)):
        doc.add_heading(titulo, 2)
        _tabla(doc, ["Dato", "Método", "Cómo se aplica en GeoCuenca", "Referencia"],
               [(a, b, f"{c} (Código: {e}.)", d) for a, b, c, d, e in lista], [2.8, 3.0, 6.4, 5.0], tam=8)
    _nota(doc, "Los métodos de la red de drenaje están en la sección 6.")

    # 12. Fuentes
    doc.add_heading("12. Fuentes de datos y referencias", 1)
    _tabla(doc, ["Fuente", "Qué aporta", "Condición de uso"], metodos.FUENTES_DATOS, [5.5, 6.0, 5.5], tam=8)
    doc.add_heading("Referencias", 2)
    lista = list(fuentes) + [r for r in metodos.referencias() if r not in fuentes]
    for r in lista:
        p = _parrafo(doc, r, 9)
        p.paragraph_format.left_indent = Cm(0.8)
        p.paragraph_format.first_line_indent = Cm(-0.8)

    # 13. Constancia de IA
    doc.add_heading("13. Constancia de uso de inteligencia artificial", 1)
    _parrafo(doc, marca.CONSTANCIA_IA)
    _parrafo(doc, f"Herramienta: {marca.IA_NOMBRE}. Página: {marca.URL}. Fecha del informe: {hoy.isoformat()}.", 9,
             color=GRIS)

    salida = io.BytesIO()
    doc.save(salida)
    return salida.getvalue()

"""
informe_word.py
---------------
Informe en Word (.docx) de una cuenca con TODO lo que muestra el menú de GeoCuenca, en el mismo orden:
Morfometría, Clima (con la variabilidad climática), Mapa, Red de drenaje y Lluvia y escorrentía, con las mismas
gráficas y tablas de cada sección, más los métodos, las fuentes y la constancia del uso de inteligencia artificial.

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
# Gráficas (matplotlib) — las mismas de cada sección de la página, en versión para imprimir
# ---------------------------------------------------------------
COLORES_ENSO = {"El Niño": "#E57373", "La Niña": "#5C7CE0", "Neutral": "#B8C7CC"}
COLORES_VAR = {"precipitacion": ("#2FA7B8", "#E0A030"), "temperatura": ("#E57373", "#5C7CE0"),
               "radiacion": ("#E0B030", "#7A6BD0")}
MAPAS_CALOR = {"precipitacion": "BrBG", "temperatura": "RdBu_r", "radiacion": "PuOr_r"}
DPI = 300  # resolución de las gráficas: nítidas al imprimir y al ampliar en Word
COLORES_T = ["#9BD5E0", "#38B6CC", "#2F8FC8", "#5C6FD8", "#8E5CC8", "#C8588E", "#E0A030", "#C47A10"]


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.color": "#DDE5E6", "grid.linewidth": 0.6,
                         "axes.titlesize": 10, "axes.titleweight": "bold"})
    return plt


def _figura(ancho=7.0, alto=3.6):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(ancho, alto), dpi=DPI)
    return plt, fig, ax


def _png_figura(plt, fig):
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white", bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    return marca.png_con_marca(buf.getvalue(), opacidad=0.07)


def _num_es(x, dec=0):
    return _es(round(x, dec) if dec else round(x), dec)


def grafica_hipsometrica(res, curva_equipo=None):
    plt, fig, ax = _figura(6.4, 4.2)
    xs = [a for h, a in res["curva_hipsometrica"]]
    ys = [h for h, a in res["curva_hipsometrica"]]
    x = [i / 100 for i in range(101)]
    for nombre, f, color, estilo in (("juventud", lambda v: 1 - v ** 2, "#E57373", "--"),
                                     ("madurez", lambda v: 1 - v, "#7CB342", ":"),
                                     ("vejez", lambda v: (1 - v) ** 2, "#E0A030", "-.")):
        ax.plot(x, [f(v) for v in x], estilo, color=color, lw=1.1, label=f"Etapa de {nombre}")
    ax.plot(xs, ys, color="#1D6E8C", lw=2.4, label="Cuenca (Copernicus DEM)")
    hmin, hmax = res["cota_min_m"], res["cota_max_cuenca_m"]
    marc = [(c["area_sobre_km2"] / res["area_km2"], (c["cota"] - hmin) / (hmax - hmin)) for c in res["hipsometria_clases"]]
    ax.plot([m[0] for m in marc], [m[1] for m in marc], "o", color="#1D6E8C", ms=3.5)
    if curva_equipo:
        ax.plot([a for a, h in curva_equipo], [h for a, h in curva_equipo], color="#5D4037", lw=1.6,
                label="Reporte del equipo (QGIS)")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Área relativa sobre la cota (a/A)")
    ax.set_ylabel("Altura relativa (h/H)")
    ax.set_title(f"Curva hipsométrica (integral = {_es(res['integral_hipsometrica'], 3)})")
    ax.legend(fontsize=7.5, frameon=False)
    return _png_figura(plt, fig)


def grafica_hipsometrica_absoluta(res):
    plt, fig, ax = _figura(6.4, 3.8)
    cl = res["hipsometria_clases"]
    ax.plot([c["area_sobre_km2"] for c in cl], [c["cota"] for c in cl], "o-", color="#0F3B3F", lw=2, ms=3.5)
    ax.set_xlabel("Área sobre la cota (km²)")
    ax.set_ylabel("Cota (m s.n.m.)")
    ax.set_title("Curva hipsométrica en valores absolutos")
    ax.set_xlim(left=0)
    return _png_figura(plt, fig)


def grafica_horton(red):
    plt = _plt()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.0, 3.0), dpi=DPI)
    ords = [f["orden"] for f in red["por_orden"]]
    a1.bar(ords, [f["numero"] for f in red["por_orden"]], color="#1D6E8C")
    a1.set_yscale("log")
    a1.set_title("Número de cauces por orden")
    a1.set_xlabel("Orden de Strahler")
    a2.bar(ords, [f["longitud_media_km"] for f in red["por_orden"]], color="#38A3B8")
    a2.set_yscale("log")
    a2.set_title("Longitud media por orden (km)")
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
    ax.set_title(f"Climograma (NASA POWER, {clima.get('periodo', '')})")
    return _png_figura(plt, fig)


def grafica_radiacion(clima):
    m = clima["mensual"]
    clave = next((k for k in m if k.startswith("Radiación")), None)
    if not clave:
        return None
    plt, fig, ax = _figura(7.0, 2.8)
    ax.plot(m["Mes"], m[clave], "o-", color="#E0A030", lw=2)
    ax.set_ylabel(clave)
    ax.set_title("Radiación solar media diaria por mes (NASA POWER)")
    return _png_figura(plt, fig)


def grafica_variabilidad(serie, var, norm, tend, fases):
    """Igual que en la página: franja con la fase ENSO de cada año, anomalías anuales en barras, media móvil de
    5 años y recta de tendencia de Sen."""
    import variabilidad as v
    cfg = v.VARIABLES[var]
    col, u = cfg["columna"], cfg["unidad"]
    d = serie[["anio", col]].dropna().copy()
    d["anom"] = d[col] - norm
    d["media5"] = d["anom"].rolling(5, center=True, min_periods=5).mean()
    plt = _plt()
    fig, (ax0, ax) = plt.subplots(2, 1, figsize=(7.0, 3.9), dpi=DPI, sharex=True,
                                  gridspec_kw={"height_ratios": [0.6, 6], "hspace": 0.05})
    for a, fase in ((int(a), fases.get(int(a), ("Sin dato",))[0]) for a in d["anio"]):
        ax0.bar(a, 1, width=0.9, color=COLORES_ENSO.get(fase, "#EEEEEE"))
    ax0.set_yticks([])
    ax0.grid(False)
    for s in ("left", "bottom"):
        ax0.spines[s].set_visible(False)
    arriba, abajo = COLORES_VAR[var]
    ax.bar(d["anio"], d["anom"], width=0.85, color=[arriba if x >= 0 else abajo for x in d["anom"]])
    ax.axhline(0, color="#8AA0A6", lw=0.8)
    ax.plot(d["anio"], d["media5"], color="#263238", lw=1.8, label="Media móvil de 5 años")
    if tend:
        a0, a1 = float(d["anio"].min()), float(d["anio"].max())
        ax.plot([a0, a1], [tend["ordenada"] + tend["sen"] * a - norm for a in (a0, a1)], "--", color="#C47A10",
                lw=1.6, label="Tendencia de Sen")
    ax.set_ylabel(f"Anomalía ({u})")
    from matplotlib.patches import Patch
    manejadores = [Patch(color=arriba, label="Por encima de la normal"), Patch(color=abajo, label="Por debajo")]
    manejadores += [Patch(color=c, label=f) for f, c in COLORES_ENSO.items()]
    h, l = ax.get_legend_handles_labels()
    ax.legend(handles=manejadores + h, fontsize=6.8, frameon=False, ncol=4, loc="upper center",
              bbox_to_anchor=(0.5, -0.08))
    ax0.set_title(f"{cfg['nombre']}: anomalía anual respecto a la normal y fase ENSO de cada año")
    return _png_figura(plt, fig)


def grafica_mapa_calor(mensual, var):
    """Anomalía de cada mes respecto a su promedio 1991–2020 (año en x, mes en y), como en la página."""
    import numpy as np
    import variabilidad as v
    cfg = v.VARIABLES[var]
    col, u = cfg["columna"], cfg["unidad"]
    d = mensual[["anio", "mes", col]].dropna().copy()
    if d.empty:
        return None
    ref = d[(d["anio"] >= v.NORMAL[0]) & (d["anio"] <= v.NORMAL[1])].groupby("mes")[col].mean()
    d["anom"] = d[col] - d["mes"].map(ref)
    titulo = f"Anomalía ({u})"
    if var == "precipitacion":
        d["anom"] = 100 * d["anom"] / d["mes"].map(ref).where(d["mes"].map(ref) > 0)
        titulo = "Anomalía (% del promedio del mes)"
    anios = sorted(d["anio"].unique())
    z = np.full((12, len(anios)), np.nan)
    for _, r in d.iterrows():
        z[int(r["mes"]) - 1, anios.index(r["anio"])] = r["anom"]
    lim = float(np.nanquantile(np.abs(z), 0.97)) or 1.0
    plt, fig, ax = _figura(7.0, 3.0)
    im = ax.pcolormesh(np.arange(len(anios) + 1), np.arange(13), z, cmap=MAPAS_CALOR[var], vmin=-lim, vmax=lim,
                       edgecolors="white", linewidth=0.4)  # cada casilla es un mes: se separan para que se lean
    ax.set_yticks(np.arange(12) + 0.5)
    ax.set_yticklabels(["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"], fontsize=7)
    ax.invert_yaxis()
    paso = max(1, len(anios) // 15)
    ax.set_xticks(np.arange(0, len(anios), paso) + 0.5)
    ax.set_xticklabels([str(int(a)) for a in anios[::paso]], fontsize=7, rotation=90)
    ax.grid(False)
    fig.colorbar(im, ax=ax, label=titulo, shrink=0.9)
    ax.set_title(f"{cfg['nombre']}: anomalía de cada mes")
    return _png_figura(plt, fig)


def grafica_maximos(maximos, valores):
    plt, fig, ax = _figura(7.0, 3.0)
    ax.bar([m["anio"] for m in maximos], valores, color="#38B6CC")
    ax.set_xlabel("Año")
    ax.set_ylabel("Lluvia (mm)")
    ax.set_title("Máximo anual de lluvia diaria (NASA GPM IMERG, promedio de la cuenca)")
    return _png_figura(plt, fig)


def grafica_idf(eq, periodos, d_max, log=False):
    import hidrologia
    import numpy as np
    plt, fig, ax = _figura(7.0, 3.9)
    dur = np.geomspace(5, d_max, 120) if log else np.arange(5, d_max + 1, 1)
    for k, T in enumerate(periodos):
        ax.plot(dur, [hidrologia.intensidad(eq, T, d) for d in dur], lw=2, color=COLORES_T[k % len(COLORES_T)],
                label=f"T = {T} años")
    if log:
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks([5, 10, 15, 30, 60, 120, 240, 480, 1440])
        ax.get_xaxis().set_major_formatter(__import__("matplotlib").ticker.ScalarFormatter())
    ax.set_xlabel("Duración (min)")
    ax.set_ylabel("Intensidad (mm/h)")
    ax.set_title("Curvas intensidad-duración-frecuencia" + (" (escala logarítmica, hasta 24 h)" if log else ""))
    ax.legend(fontsize=7.5, frameon=False, ncol=2)
    return _png_figura(plt, fig)


def grafica_simulacion(sim):
    """Hietograma invertido arriba (lluvia total y efectiva) e hidrograma abajo, con el mismo eje de tiempo."""
    plt = _plt()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.0, 4.6), dpi=DPI, sharex=True,
                                 gridspec_kw={"height_ratios": [1.2, 2], "hspace": 0.08})
    dt = sim["t_h"][1] - sim["t_h"][0]
    t0 = [i * dt for i in range(len(sim["hiet"]))]
    a1.bar(t0, sim["hiet"], width=dt, align="edge", color="#7FA5B3", label="Lluvia total", edgecolor="white", lw=0.3)
    a1.bar(t0, sim["pe"], width=dt, align="edge", color="#1D8FA8", label="Lluvia efectiva (escorrentía)",
           edgecolor="white", lw=0.3)
    a1.invert_yaxis()
    a1.set_ylabel("Lluvia (mm)")
    a1.legend(fontsize=7.5, frameon=False, ncol=2, loc="lower right", bbox_to_anchor=(1, 1.02))
    a2.fill_between(sim["t_h"], sim["q"], color="#38B6CC", alpha=0.25)
    a2.plot(sim["t_h"], sim["q"], color="#1D6E8C", lw=2)
    a2.set_xlabel("Tiempo desde el inicio de la lluvia (h)")
    a2.set_ylabel("Caudal (m³/s)")
    a2.set_xlim(0, sim["t_h"][-1])
    a1.set_title("Hietograma e hidrograma en el punto de cierre")
    return _png_figura(plt, fig)


def grafica_picos(picos):
    plt, fig, ax = _figura(6.4, 3.0)
    ax.plot([p["T"] for p in picos], [p["q"] for p in picos], "o-", color="#1D6E8C", lw=2)
    ax.set_xscale("log")
    ax.set_xticks([p["T"] for p in picos])
    ax.get_xaxis().set_major_formatter(__import__("matplotlib").ticker.ScalarFormatter())
    ax.set_xlabel("Periodo de retorno (años)")
    ax.set_ylabel("Caudal pico (m³/s)")
    ax.set_title("Caudal pico para cada periodo de retorno")
    return _png_figura(plt, fig)


# ---------------------------------------------------------------
# Informe
# ---------------------------------------------------------------
def _seguro(doc, nombre, funcion, *args):
    """Agrega una parte del informe; si falla, deja una nota en vez de perder todo el informe."""
    try:
        funcion(doc, *args)
    except Exception as e:  # noqa: BLE001
        _nota(doc, f"No se pudo incluir «{nombre}»: {e}")


def _documento(nombre):
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = FUENTE, Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FUENTE)
    for nivel, tam in ((1, 15), (2, 12.5), (3, 11)):
        h = doc.styles[f"Heading {nivel}"]
        h.font.name, h.font.size, h.font.color.rgb, h.font.bold = FUENTE, Pt(tam), AZUL_OSCURO if nivel < 3 else AZUL, True
        h.element.rPr.rFonts.set(qn("w:eastAsia"), FUENTE)
        h.paragraph_format.space_before, h.paragraph_format.space_after = Pt(14 if nivel == 1 else 9), Pt(5)
        h.paragraph_format.keep_with_next = True
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.59), Cm(27.94)  # carta
    sec.orientation = WD_ORIENT.PORTRAIT
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin, sec.bottom_margin = Cm(2.2), Cm(2.0)
    _encabezado_y_pie(sec, nombre)
    doc.core_properties.title = f"Informe de la cuenca {nombre}"
    doc.core_properties.author = "GeoCuenca — Hidrología, Universidad de Pamplona"
    doc.core_properties.comments = marca.CONSTANCIA_IA_CORTA
    doc.core_properties.keywords = "GeoCuenca; cuenca; morfometría; clima; red de drenaje; IDF; Claude (Anthropic)"
    return doc


def _salto(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _portada(doc, d):
    c = d["cuenca"]
    for _ in range(5):
        doc.add_paragraph()
    _parrafo(doc, "INFORME DE LA CUENCA", 12, color=AZUL, negrita=True, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, c["nombre"], 24, color=AZUL_OSCURO, negrita=True, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, f'Municipio de {c["municipio"]}, {c["departamento"]} ({c["pais"]})', 12,
             alinear=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_paragraph()
    _parrafo(doc, "Morfometría · Clima · Mapa · Red de drenaje · Lluvia y escorrentía", 11, italica=True, color=GRIS,
             alinear=WD_ALIGN_PARAGRAPH.CENTER)
    for _ in range(6):
        doc.add_paragraph()
    _parrafo(doc, "Hidrología — Universidad de Pamplona", 11, negrita=True, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, f"Generado con GeoCuenca ({marca.URL}) el {d['hoy']}", 10, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _parrafo(doc, marca.CONSTANCIA_IA_CORTA, 9, italica=True, color=GRIS, alinear=WD_ALIGN_PARAGRAPH.CENTER)
    _salto(doc)
    doc.add_heading("Contenido", 1)
    for linea in ("1. Información general y resumen de resultados",
                  "2. Morfometría: delimitación, parámetros, índices, curva hipsométrica y verificaciones",
                  "3. Clima: datos oficiales, estimación satelital, climograma y variabilidad climática",
                  "4. Mapa: ubicación de la cuenca y mapa de elevaciones",
                  "5. Red de drenaje: orden de Strahler, leyes de Horton y métodos",
                  "6. Lluvia y escorrentía: lluvias máximas, curvas IDF, número de curva y crecientes de diseño",
                  "7. Métodos", "8. Fuentes de datos y referencias", "9. Constancia de uso de inteligencia artificial"):
        _parrafo(doc, linea, 10.5)
    _nota(doc, "Cada parte reproduce lo que muestra la sección del mismo nombre en la página, con los mismos datos, "
               "gráficas y tablas. Los valores dependen de lo elegido en la página (umbral de la red, parámetros de la "
               "simulación); lo usado se indica en cada sección.")
    _salto(doc)


def _general(doc, d):
    c, res, red, params, por_nombre = d["cuenca"], d["res"], d["red"], d["params"], d["por_nombre"]
    doc.add_heading("1. Información general y resumen de resultados", 1)
    info = [("Cuenca", c["nombre"]), ("Municipio", c["municipio"]), ("Departamento", c["departamento"]),
            ("País", c["pais"])]
    for clave, nombre in (("autoridad_ambiental", "Autoridad ambiental"), ("corriente_principal", "Corriente principal")):
        if c.get(clave):
            info.append((nombre, c[clave]))
    if c.get("corriente_principal_nota"):
        info.append(("Nota sobre la corriente principal", c["corriente_principal_nota"]))
    if res:
        info += [("Punto de cierre (lat, lon)",
                  f'{_es(res["cierre_ajustado"][0], 5)}; {_es(res["cierre_ajustado"][1], 5)}'),
                 ("Modelo de elevación", f'Copernicus DEM GLO-30 (celdas de ≈{res["resolucion_m"]:.0f} m)')]
    if red:
        info.append(("Umbral de la red de drenaje", f'{_es(red["umbral_km2"], 2)} km² (el elegido en la página)'))
    if c.get("busqueda"):
        info.append(("Origen", "Cuenca encontrada con el buscador; resultados automáticos y provisionales"))
    _tabla(doc, ["Dato", "Detalle"], info, [5.5, 11.5], tam=9.5)
    for a in d["avisos"]:
        _nota(doc, f"Aviso: {a}")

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
    clima = d.get("clima")
    if clima:
        datos += [("Precipitación media anual (NASA POWER)", clima.get("precipitacion_anual"), "mm"),
                  ("Temperatura media (NASA POWER)", clima.get("temperatura_anual"), "°C"),
                  ("Radiación solar media diaria (NASA POWER)", clima.get("radiacion_anual"), "kWh/m²/día")]
    ll = d.get("lluvia")
    if ll and ll.get("p24"):
        datos.append(("Lluvia de 24 h, T = 100 años (IMERG, Gumbel)", round(ll["p24"][100], 1), "mm"))
    if ll and ll.get("sim"):
        datos.append((f'Caudal pico, T = {ll["T"]} años', round(ll["sim"]["q_pico"], 2), "m³/s"))
    doc.add_heading("Resumen de resultados", 2)
    _tabla(doc, ["Dato", "Valor", "Unidad"], datos, [9.5, 4, 3.5], tam=9.5)


# ---------- 2. Morfometría ----------
def _morfometria(doc, d):
    res, params, indices = d["res"], d["params"], d["indices"]
    _salto(doc)
    doc.add_heading("2. Morfometría", 1)
    if res:
        doc.add_heading("2.1 Delimitación de la cuenca", 2)
        _parrafo(doc, f"Cuenca delimitada automáticamente: {_es(res['area_km2'], 2)} km² (punto de cierre ajustado "
                      f"{_es(round(res['desplazamiento_snap_m']))} m hacia el cauce).")
        if res.get("toca_borde"):
            _nota(doc, "La cuenca llegó al borde del área descargada: el resultado está INCOMPLETO.")
        if res.get("factor_remuestreo", 1) > 1:
            _nota(doc, f"Cuenca grande: el DEM se leyó a {res['resolucion_m']:.0f} m (promedio de bloques de "
                       f"{res['factor_remuestreo']}×{res['factor_remuestreo']} celdas de 30 m).")
        if d.get("otros"):
            _tabla(doc, ["Dato", "Valor", "Unidad"], d["otros"], [9.5, 4.5, 3])
        _nota(doc, "El Copernicus DEM es un modelo de superficie (incluye vegetación y construcciones). Los resultados "
                   "dependen del DEM y del punto de cierre; se recomienda contrastarlos con la cartografía del IGAC.")
        comp = d.get("comparacion")
        if comp:
            doc.add_heading("Comparación con Global Watersheds (MERIT-Hydro)", 3)
            dif = comp.get("diferencia_pct")
            _tabla(doc, ["Dato", "Valor", "Unidad"], [
                ("Área GeoCuenca (Copernicus DEM)", round(comp["area_km2"], 2), "km²"),
                ("Área Global Watersheds", comp["area_ref_km2"], "km²"),
                ("Diferencia (GeoCuenca − GW) / GW", round(dif, 2) if dif is not None else "—", "%"),
                ("Coincidencia espacial (índice de Jaccard)", round(comp["jaccard"] * 100, 1), "%")], [9, 4, 3])
            _nota(doc, f'{comp.get("fuente", "")}. Consulta: {comp.get("url", "")}. Jaccard = área común ÷ área de la '
                       "unión, sobre la misma malla del DEM.")
    if d.get("nota_equipo"):
        _nota(doc, d["nota_equipo"])

    doc.add_heading("2.2 Parámetros básicos", 2)
    cargados = sum(1 for p in params.values() if p["valor"] is not None)
    _nota(doc, f"Datos morfométricos cargados con fuente: {cargados} de {len(params)}. «—» = dato pendiente, sin fuente "
               "verificable todavía.")
    filas = [(p["nombre"], p["valor"], p["unidad"], {"oficial": "Oficial", "calculado": "Calculado",
                                                       "satelital": "Satelital"}.get(p.get("tipo"), p.get("tipo") or "—")
              + (" (provisional)" if p.get("provisional") else ""), p.get("fuente") or "Pendiente")
             for p in params.values()]
    _tabla(doc, ["Parámetro", "Valor", "Unidad", "Tipo", "Fuente"], filas, [4.6, 2.2, 1.8, 2.4, 6.2])
    doc.add_heading("Fuente y método de cada parámetro", 3)
    for p in params.values():
        if p["valor"] is None:
            continue
        par = doc.add_paragraph()
        r = par.add_run(f'{p["nombre"]}: ')
        r.bold, r.font.size = True, Pt(9)
        partes = [p.get("metodo") or ""]
        if p.get("enlace"):
            partes.append(f'Enlace: {p["enlace"]}.')
        if p.get("fecha_consulta"):
            partes.append(f'Consulta: {p["fecha_consulta"]}.')
        if p.get("licencia"):
            partes.append(f'Licencia: {p["licencia"]}.')
        par.add_run(" ".join(x for x in partes if x)).font.size = Pt(8.5)

    doc.add_heading("2.3 Índices morfométricos", 2)
    filas, grupo = [], None
    for f in indices:
        if f["Grupo"] != grupo:
            grupo = f["Grupo"]
            filas.append(grupo)
        filas.append((f["Índice"], f["Valor"], f["Unidad"], f["Fórmula"], f["Interpretación"] or
                      ("" if f["Valor"] is not None else f["Referencia"])))
    _tabla(doc, ["Índice", "Valor", "Unidad", "Fórmula", "Interpretación"], filas, [4.4, 1.9, 1.6, 4.3, 5.0])
    doc.add_heading("Referencias de los índices", 3)
    vistas = []
    for f in indices:
        r = f.get("Referencia")
        if r and not r.startswith("Requiere") and r not in vistas:
            vistas.append(r)
            _parrafo(doc, r, 9)
    if d.get("ver_qgis"):
        doc.add_heading("Verificación con QGIS (equipo)", 3)
        _tabla(doc, ["Parámetro", "Unidad", "Página", "QGIS", "Error relativo (%)"], d["ver_qgis"]["filas"],
               [4.5, 2, 3, 3, 4])
        _nota(doc, f'QGIS: {d["ver_qgis"]["fuente"]}. Error relativo = |página − QGIS| / QGIS × 100.')

    if res and res.get("hipsometria_clases"):
        doc.add_heading("2.4 Curva hipsométrica", 2)
        hmin, hmax = res["cota_min_m"], res["cota_max_cuenca_m"]
        _imagen(doc, grafica_hipsometrica(res, d.get("curva_equipo")), 14,
                "Figura: curva hipsométrica de la cuenca y curvas de referencia de las etapas del ciclo erosivo "
                "(Strahler, 1952).")
        if d.get("hip_resumen"):
            _tabla(doc, ["Curva", "Integral", "Fase del ciclo erosivo", "Cota mín. (m)", "Cota mediana (m)",
                         "Altitud media (m)", "Cota máx. (m)", "Relieve (m)"], d["hip_resumen"],
                   [3.0, 1.6, 3.4, 1.7, 1.9, 1.9, 1.7, 1.7], tam=7.5)
        _nota(doc, "Integral = (altitud media − cota mínima) / relieve (Pike y Wilson, 1971). Fases según Strahler "
                   "(1952): juventud > 0,60; madurez 0,35–0,60; vejez < 0,35.")
        _imagen(doc, grafica_hipsometrica_absoluta(res), 13)
        filas = [(c["cota"], round(c["area_bajo_km2"], 3), round(c["area_sobre_km2"], 3),
                  round(min(1.0, c["area_sobre_km2"] / res["area_km2"]), 4),
                  round(min(1.0, max(0.0, (c["cota"] - hmin) / (hmax - hmin))), 4)) for c in res["hipsometria_clases"]]
        doc.add_heading(f'Tabla de la curva (clases cada {res["hipsometria_intervalo_m"]} m)', 3)
        _tabla(doc, ["Cota (m s.n.m.)", "Área bajo la cota (km²)", "Área sobre la cota (km²)", "a/A", "h/H"], filas,
               [3.4, 3.6, 3.6, 3.2, 3.2])
        if d.get("hip_margen"):
            doc.add_heading("Margen de error: página web vs. QGIS", 3)
            _tabla(doc, ["Indicador", "Unidad", "Página", "QGIS", "Diferencia", "Error relativo (%)"], d["hip_margen"],
                   [3.6, 2.2, 2.6, 2.6, 2.6, 3.0])
            _nota(doc, "Diferencia = página − QGIS; error relativo con QGIS (delimitación del equipo) como referencia.")
    if d.get("comp_equipo"):
        doc.add_heading("2.5 Comparación: equipo (QGIS) vs. delimitación automática", 2)
        _tabla(doc, ["Parámetro", "Unidad", "Equipo (QGIS)", "Automática"], d["comp_equipo"], [6.5, 2.5, 3.5, 3.5])
        for n in d.get("comp_equipo_notas", []):
            _nota(doc, n)


# ---------- 3. Clima ----------
def _clima(doc, d):
    _salto(doc)
    doc.add_heading("3. Clima", 1)
    doc.add_heading("3.1 Datos de estaciones y documentos oficiales", 2)
    oficiales = d.get("clima_oficial") or []
    if oficiales:
        _tabla(doc, ["Dato", "Valor", "Unidad", "Fuente", "Método"],
               [(p["nombre"], p["valor"], p["unidad"], p.get("fuente") or "—", p.get("metodo") or "—")
                for p in oficiales], [3.6, 1.8, 1.6, 5.0, 5.0], tam=8)
    else:
        _nota(doc, "Aún no hay datos de estación cargados para esta cuenca; se usa la estimación satelital. Para "
                   "reemplazarla, descargue la serie de la estación IDEAM más cercana en el DHIME.")
    clima = d.get("clima")
    if clima:
        doc.add_heading("3.2 Estimación satelital (NASA POWER)", 2)
        p = d.get("punto")
        _tabla(doc, ["Dato", "Valor", "Unidad"], [
            ("Radiación solar media diaria", clima.get("radiacion_anual"), "kWh/m²/día"),
            ("Temperatura media", clima.get("temperatura_anual"), "°C"),
            ("Precipitación media anual", clima.get("precipitacion_anual"), "mm")], [9, 4, 4])
        _nota(doc, f"Climatología de NASA POWER ({clima.get('periodo', '')})"
                   + (f" en el punto ({_es(p[0], 4)}; {_es(p[1], 4)})" if p else "")
                   + ". Resolución aproximada de 0,5° (≈50 km): representa la región, no la cuenca en detalle. "
                     f"Precipitación anual = suma de las medias mensuales. Consulta: {clima.get('url', '')}")
        if clima.get("elevacion_celda_m") is not None:
            _nota(doc, f"Altitud media de la celda de NASA POWER: {_es(round(clima['elevacion_celda_m']))} m s.n.m. Si "
                       "difiere mucho de la altitud de la cuenca, la temperatura real puede ser distinta "
                       "(≈0,6 °C por cada 100 m).")
        doc.add_heading("3.3 Climograma", 2)
        _imagen(doc, grafica_clima(clima), 15)
        rad = grafica_radiacion(clima)
        if rad:
            _imagen(doc, rad, 15)
        m = clima["mensual"]
        claves = [k for k in m if k != "Mes"]
        filas = [[m["Mes"][i]] + [round(m[k][i], 2) if isinstance(m[k][i], (int, float)) else m[k][i] for k in claves]
                 for i in range(len(m["Mes"]))]
        _tabla(doc, ["Mes"] + claves, filas, [2.0] + [15.0 / max(1, len(claves))] * len(claves))
    if d.get("variab"):
        _variabilidad(doc, d["variab"])


def _variabilidad(doc, variab):
    import variabilidad as v
    doc.add_heading("3.4 Variabilidad climática interanual", 2)
    _parrafo(doc, "Cómo cambian la precipitación, la temperatura y la radiación de un año a otro, comparadas con la "
                  "normal climatológica 1991–2020, y su relación con El Niño y La Niña.", 10)
    anual, mensual = variab["anual_df"], variab["mensual_df"]
    normales, tend, fases, resumen = variab["normales"], variab["tendencias"], variab.get("fases") or {}, \
        variab.get("resumen") or {}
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
    for var, cfg in v.VARIABLES.items():
        col, u, dec = cfg["columna"], cfg["unidad"], cfg["decimales"]
        datos = anual[["anio", col]].dropna()
        norm = normales.get(var)
        if datos.empty or norm is None:
            continue
        doc.add_heading(cfg["nombre"], 3)
        maxi, mini = datos.loc[datos[col].idxmax()], datos.loc[datos[col].idxmin()]
        _imagen(doc, grafica_variabilidad(anual, var, norm, tend.get(var), fases), 16)
        _nota(doc, f"Barras: diferencia de cada año con la normal ({_es(round(norm, dec) if dec else round(norm), dec)} "
                   f"{u}). Línea oscura: media móvil de 5 años. Línea punteada: tendencia de Sen. Año más alto: "
                   f"{int(maxi['anio'])} ({_es(round(float(maxi[col]), dec) if dec else round(float(maxi[col])), dec)} {u}); "
                   f"año más bajo: {int(mini['anio'])} "
                   f"({_es(round(float(mini[col]), dec) if dec else round(float(mini[col])), dec)} {u}).")
        if resumen.get(var):
            enc = ["Fase", "Años", f"Media ({u})", f"Anomalía media ({u})"]
            if var == "precipitacion":
                enc.append("% de la normal")
            enc.append("Años incluidos")
            filas = []
            for f in resumen[var]:
                fila = [f["Fase"], f["Años"], round(f["Media"], dec), round(f["Anomalía media"], dec)]
                if var == "precipitacion":
                    fila.append(round(f["% de la normal"]) if f.get("% de la normal") is not None else "—")
                fila.append(f["Lista"])
                filas.append(fila)
            anchos = [2.0, 1.2, 2.2, 2.4] + ([1.8] if var == "precipitacion" else []) + \
                     [17.0 - 7.8 - (1.8 if var == "precipitacion" else 0)]
            _tabla(doc, enc, filas, anchos, tam=7.5)
            dn = {f["Fase"]: f for f in resumen[var]}
            if var == "precipitacion" and "El Niño" in dn and "La Niña" in dn:
                _nota(doc, f"Los años El Niño tuvieron en promedio el {round(dn['El Niño']['% de la normal'])} % de la "
                           f"lluvia normal y los años La Niña el {round(dn['La Niña']['% de la normal'])} %. Es una "
                           "comparación de promedios, no una prueba estadística de causa.")
        calor = grafica_mapa_calor(mensual, var)
        if calor:
            _imagen(doc, calor, 16, "Mapa de calor mensual: cada casilla compara un mes con el promedio de ese mismo "
                                    "mes en los años de 1991–2020 con dato.")
    _nota(doc, "Precipitación: NASA GPM IMERG diario promediado en la cuenca, sumado por mes (no se usa la de MERRA-2 "
               "porque en los Andes da años implausibles). Temperatura (MERRA-2) y radiación (CERES/SRB): serie mensual "
               f"de NASA POWER ({variab.get('url_power', '')}). Fases ENSO: ONI de la NOAA CPC; un año se marca El Niño "
               "o La Niña si 6 meses o más caen en un episodio. Tendencia: pendiente de Sen y prueba de Mann-Kendall "
               "(α = 0,05). Conviene confirmar las tendencias con estaciones del IDEAM.")


# ---------- 4. Mapa ----------
def _mapa(doc, d):
    _salto(doc)
    doc.add_heading("4. Mapa", 1)
    if d.get("mapa_ubicacion"):
        doc.add_heading("4.1 Ubicación y límite de la cuenca", 2)
        _imagen(doc, d["mapa_ubicacion"], 17, "Mapa: límite de la cuenca y cauce principal delimitados sobre el "
                                              "Copernicus DEM GLO-30, punto de cierre, zonas urbanas (DANE) y, en "
                                              "línea violeta, la cuenca del mismo punto según Global Watersheds.")
        for n in d.get("notas_mapa", []):
            _nota(doc, n)
    elev = next((png for t, png in (d.get("mapas") or []) if "elevaciones" in t.lower()), None)
    if elev:
        doc.add_heading("4.2 Mapa de elevaciones", 2)
        _imagen(doc, elev, 17, "Mapa: elevaciones del Copernicus DEM GLO-30 con sombreado del relieve.")
    if not d.get("mapa_ubicacion") and not elev:
        _nota(doc, "El límite de la cuenca aparece cuando se delimita en la sección Morfometría.")


# ---------- 5. Red de drenaje ----------
def _red(doc, d):
    red, res = d["red"], d["res"]
    _salto(doc)
    doc.add_heading("5. Red de drenaje", 1)
    if not red or not red.get("por_orden"):
        _nota(doc, "La red de drenaje se calcula sobre la cuenca delimitada.")
        return
    area = res["area_km2"] if res else None
    n_total = sum(f["numero"] for f in red["por_orden"])
    _tabla(doc, ["Dato", "Valor", "Unidad"], [
        ("Umbral de acumulación (área mínima para que empiece un cauce)", red["umbral_km2"], "km²"),
        ("Orden de la cuenca (Strahler)", red["orden_max"], "—"),
        ("Relación de bifurcación media (Rb)", round(red["rb_medio"], 2) if red.get("rb_medio") else "—", "—"),
        ("Número total de cauces", n_total, "cauces"),
        ("Longitud total de cauces", round(red["longitud_total_km"], 2), "km"),
        ("Densidad de drenaje (Dd)", round(red["longitud_total_km"] / area, 2) if area else "—", "km/km²"),
        ("Frecuencia de cauces (Fs)", round(n_total / area, 2) if area else "—", "cauces/km²")], [10, 3.5, 3.5])
    mapa_red = next((png for t, png in (d.get("mapas") or []) if "red de drenaje" in t.lower()), None)
    if mapa_red:
        _imagen(doc, mapa_red, 17, "Mapa: red de drenaje por orden de Strahler. Es el mismo mapa de la sección «Red "
                                   "de drenaje» de la página (mismo umbral, colores y números de orden).")
    doc.add_heading("Leyes de Horton por orden", 2)
    filas = [(f["orden"], f["numero"], round(f["longitud_km"], 2), round(f["longitud_media_km"], 3),
              round(f["rb"], 2) if f["rb"] else "—", round(f["rl"], 2) if f["rl"] else "—") for f in red["por_orden"]]
    _tabla(doc, ["Orden (u)", "Nu", "Longitud total (km)", "Longitud media (km)", "Rb = Nu/Nu+1", "RL = Lu+1/Lu"],
           filas, [2.2, 2.2, 3.4, 3.4, 3.0, 3.0])
    _imagen(doc, grafica_horton(red), 15, "Figura: número de cauces y longitud media por orden (escala logarítmica).")
    doc.add_heading("Métodos de la red de drenaje", 2)
    _tabla(doc, ["Paso", "Método", "Cómo se aplica en GeoCuenca", "Referencia"],
           [(a, b, f"{c} (Código: {e}.)", r) for a, b, c, r, e in metodos.METODOS_RED], [2.8, 3.0, 6.4, 5.0], tam=8)


# ---------- 6. Lluvia y escorrentía ----------
def _lluvia(doc, d):
    import hidrologia
    ll = d.get("lluvia")
    _salto(doc)
    doc.add_heading("6. Lluvia y escorrentía", 1)
    if not ll:
        _nota(doc, "La lluvia y la escorrentía se calculan sobre la cuenca delimitada.")
        return
    for a in ll.get("avisos", []):
        _nota(doc, f"Aviso: {a}")
    g, p24, eq = ll.get("g"), ll.get("p24"), ll.get("eq")
    if g:
        doc.add_heading("6.1 Lluvia máxima anual y análisis de frecuencia", 2)
        _parrafo(doc, ll["origen"], 9.5)
        _tabla(doc, ["Dato", "Valor"], [
            ("Años analizados", g["n"]), ("Máximo diario medio (mm)", round(g["media"], 1)),
            ("Desviación estándar (mm)", round(g["desv"], 1)),
            ("Lluvia de 24 h, T = 100 años (mm)", round(p24[100], 1)),
            ("Parámetros de Gumbel: α (mm) / u (mm)", f"{_es(g['alfa'], 2)} / {_es(g['u'], 2)}"),
            ("Prueba K-S (α = 0,05)", ("Gumbel aceptado" if g["ks_acepta"] else "Gumbel rechazado")
             + f" — D = {_es(g['ks_d'], 3)} (crítico {_es(g['ks_critico'], 3)})")], [9, 8])
        _imagen(doc, grafica_maximos(ll["maximos"], ll["valores"]), 16)
        _tabla(doc, ["T (años)", "Lluvia diaria (mm)", "Lluvia de 24 horas (mm)"],
               [(T, round(v / hidrologia.FACTOR_24H, 1), round(v, 1)) for T, v in p24.items()], [4, 6, 6])
        _nota(doc, "24 h = 1,13 × diaria (Weiss, 1964). x_T = u − α·ln(−ln(1 − 1/T)). Solo años con al menos 330 días "
                   "con dato.")
        doc.add_heading("Serie de máximos anuales", 3)
        _tabla(doc, ["Año", "Fecha del máximo", "Lluvia diaria (mm)", "Días con dato"],
               [(m["anio"], m.get("fecha", "—"), m["mm"], m.get("dias", "—")) for m in ll["maximos"]],
               [3, 5, 5, 4], tam=8)
    if eq:
        doc.add_heading("6.2 Curvas intensidad-duración-frecuencia (IDF)", 2)
        den = f"(D + {_es(eq['c'], 2)})^{_es(eq['n'], 4)}" if eq.get("c") else f"D^{_es(eq['n'], 4)}"
        _parrafo(doc, f"i = {_es(eq['K'], 2)} · T^{_es(eq['m'], 4)} / {den}   (i en mm/h, T en años, D en minutos)",
                 11, negrita=True, alinear=WD_ALIGN_PARAGRAPH.CENTER)
        if eq.get("r2") is not None:
            _nota(doc, f"Ecuación ajustada por regresión lineal múltiple sobre logaritmos a las intensidades de Dyck y "
                       f"Peschke (R² = {_es(eq['r2'], 4)}). Válida entre 5 y 1440 minutos.")
        _imagen(doc, grafica_idf(eq, hidrologia.PERIODOS, 180), 16)
        _imagen(doc, grafica_idf(eq, hidrologia.PERIODOS, 1440, log=True), 16)
        if ll.get("tabla"):
            enc = list(ll["tabla"][0].keys())
            _tabla(doc, enc, [list(f.values()) for f in ll["tabla"]], [2.3] + [14.7 / (len(enc) - 1)] * (len(enc) - 1),
                   tam=8)
        _nota(doc, "Estas curvas salen de lluvia satelital diaria. Los satélites suelen subestimar los aguaceros más "
                   "intensos en montaña, y la desagregación de Dyck y Peschke es una fórmula general: úselas como primera "
                   "aproximación y compárelas con la curva IDF de una estación del IDEAM.")
    auto = ll.get("cn_auto")
    if ll.get("cn2"):
        doc.add_heading("6.3 Número de curva (CN)", 2)
        _parrafo(doc, f"CN de la cuenca (humedad media, condición II) = {_es(ll['cn2'], 1)}. Origen: {ll['origen_cn']}.")
        if auto:
            _parrafo(doc, "Grupo hidrológico de suelo con más área: "
                          f"{max(auto['grupos'], key=lambda x: x[1])[0]}. Reparto: "
                          + " · ".join(f"{gr}: {_es(round(p, 1), 1)} %" for gr, p in auto["grupos"]), 9.5)
            _tabla(doc, ["Cobertura (fuente)", "Área (%)", "Equivalente del TR-55", "CN medio"],
                   [(str(a), round(b, 1), c, round(dd, 1) if dd is not None else "—")
                    for a, b, c, dd in auto["coberturas"] if b >= 0.05], [5.5, 2, 6.5, 3], tam=8)
            _tabla(doc, ["Suelo (fuente)", "Área (%)", "Grupo por textura", "Poco profundo o mal drenado → D (%)"],
                   [(str(f[0]), round(f[1], 1), f[2], round(f[3], 1) if len(f) > 3 and f[3] is not None else "—")
                    for f in auto["suelos"] if f[1] >= 0.05], [6.5, 2, 3.5, 5], tam=8)
            for a in auto.get("avisos", []):
                _nota(doc, a)
            _nota(doc, "Cada cobertura se lleva a su equivalente del TR-55 y cada textura a su grupo hidrológico (TR-55, "
                       "apéndice A); la parte poco profunda o mal drenada de cada unidad del IGAC pasa al grupo D (NEH-630, "
                       "cap. 7). CN de la cuenca = promedio ponderado por área. Fuentes: "
                       + "; ".join(f"{n} ({u})" for n, u in auto["fuentes"]) + ".")
    sim = ll.get("sim")
    if sim:
        doc.add_heading("6.4 Creciente de diseño", 2)
        _tabla(doc, ["Parámetro", "Valor", "Unidad"], ll["parametros_sim"], [8, 6, 3])
        _nota(doc, f"S = {_es(sim['S_mm'], 1)} mm · Ia = {_es(sim['Ia_mm'], 1)} mm · t_lag = {_es(sim['t_lag_h'], 2)} h · "
                   f"Tp del hidrograma unitario = {_es(sim['tp_h'], 2)} h · intensidad máxima = {_es(sim['i_max'], 1)} mm/h.")
        _imagen(doc, grafica_simulacion(sim), 16)
        _nota(doc, "La página también muestra una simulación 3D de la tormenta sobre el relieve; por ser animada no se "
                   "incluye en este documento.")
    if ll.get("picos"):
        doc.add_heading("6.5 Caudal pico para cada periodo de retorno", 2)
        _tabla(doc, ["T (años)", "Lluvia total (mm)", "Lluvia efectiva (mm)", "Caudal pico (m³/s)", "Hora del pico (h)",
                     "Volumen (hm³)"],
               [(p["T"], round(p["p"], 1), round(p["pe"], 1), round(p["q"], 2), round(p["t"], 2), round(p["v"], 4))
                for p in ll["picos"]], [2.2, 2.8, 3.0, 3.0, 2.8, 3.2])
        _imagen(doc, grafica_picos(ll["picos"]), 14)
    doc.add_heading("6.6 Métodos y limitaciones", 2)
    for paso in ("Lluvia diaria: satélite NASA GPM IMERG (0,1°), promediado sobre las celdas dentro de la cuenca.",
                 "Máximos anuales: mayor lluvia diaria de cada año completo; máximo de 24 h = 1,13 × diaria (Weiss, 1964).",
                 "Análisis de frecuencia: Gumbel por momentos con prueba de Kolmogorov-Smirnov (α = 0,05).",
                 "Duraciones menores: Dyck y Peschke, P_D = P_24h · (D/1440)^0,25; intensidad i = P_D / D.",
                 "Ecuación IDF: i = K · T^m / D^n por regresión lineal múltiple sobre logaritmos.",
                 "Tormenta de diseño: bloques alternos con el bloque mayor en el centro.",
                 "Pérdidas: número de curva del NRCS, S = 25400/CN − 254, Ia = 0,2·S, Pe = (P − Ia)² / (P − Ia + S).",
                 "Caudal: hidrograma unitario adimensional del NRCS (t_lag = 0,6·Tc, Tp = Δt/2 + t_lag, qp = 0,208·A/Tp) "
                 "y convolución con la lluvia efectiva."):
        _parrafo(doc, "• " + paso, 9.5)
    _nota(doc, "Limitaciones: la lluvia satelital no es una medición en sitio y tiene menos precisión en montaña; no se "
               "aplica factor de reducción por área; el resultado depende mucho del CN; el hidrograma unitario del NRCS "
               "no considera tránsito por embalses ni avenidas torrenciales con sedimentos.")
    for r in hidrologia.REFERENCIAS:
        _parrafo(doc, r, 8.5)


# ---------- 7–9. Métodos, fuentes y constancia ----------
def _cierre(doc, d):
    _salto(doc)
    doc.add_heading("7. Métodos", 1)
    for titulo, lista in (("Delimitación, morfometría e hipsometría", metodos.METODOS_CUENCA),
                          ("Clima, variabilidad y lluvia", metodos.METODOS_CLIMA)):
        doc.add_heading(titulo, 2)
        _tabla(doc, ["Dato", "Método", "Cómo se aplica en GeoCuenca", "Referencia"],
               [(a, b, f"{c} (Código: {e}.)", r) for a, b, c, r, e in lista], [2.8, 3.0, 6.4, 5.0], tam=8)
    _nota(doc, "Los métodos de la red de drenaje están en la sección 5 y los de lluvia y escorrentía en la 6.6.")
    doc.add_heading("8. Fuentes de datos y referencias", 1)
    _tabla(doc, ["Fuente", "Qué aporta", "Condición de uso"], metodos.FUENTES_DATOS, [5.5, 6.0, 5.5], tam=8)
    doc.add_heading("Referencias", 2)
    fuentes = list(d.get("fuentes") or [])
    for r in fuentes + [r for r in metodos.referencias() if r not in fuentes]:
        p = _parrafo(doc, r, 9)
        p.paragraph_format.left_indent = Cm(0.8)
        p.paragraph_format.first_line_indent = Cm(-0.8)
    doc.add_heading("9. Constancia de uso de inteligencia artificial", 1)
    _parrafo(doc, marca.CONSTANCIA_IA)
    _parrafo(doc, f"Herramienta: {marca.IA_NOMBRE}. Página: {marca.URL}. Fecha del informe: {d['hoy']}.", 9, color=GRIS)


def informe_cuenca(d):
    """d: diccionario con los datos de todas las secciones (lo arma app.preparar_informe_word). Devuelve el .docx."""
    d = dict(d)
    d.setdefault("avisos", [])
    d["hoy"] = datetime.date.today().isoformat()
    d["por_nombre"] = {f["Índice"]: f for f in d["indices"]}
    doc = _documento(d["cuenca"]["nombre"])
    _portada(doc, d)
    for nombre, parte in (("Información general", _general), ("Morfometría", _morfometria), ("Clima", _clima),
                          ("Mapa", _mapa), ("Red de drenaje", _red), ("Lluvia y escorrentía", _lluvia),
                          ("Métodos y fuentes", _cierre)):
        _seguro(doc, nombre, parte, d)
    salida = io.BytesIO()
    doc.save(salida)
    return salida.getvalue()

"""Exportación a libros de Excel ordenados y fáciles de leer, con gráficas de Excel (editables) y mapas."""
import datetime
import io
import math

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
from openpyxl.chart.axis import ChartLines
from openpyxl.drawing.image import Image as ImagenXL
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# Desde openpyxl 3.1.4 el archivo dice «Microsoft Excel Compatible / Openpyxl» en docProps/app.xml y algunas
# versiones de Excel dibujan mal las gráficas (sin ejes, título encima). Se deja «Microsoft Excel», como hasta 3.1.3.
try:
    from openpyxl.packaging.extended import ExtendedProperties as _EP
    if not getattr(_EP, "_geocuenca", False):
        _init_original = _EP.__init__

        def _init_excel(self, *args, **kwargs):
            _init_original(self, *args, **kwargs)
            self.Application = "Microsoft Excel"

        _EP.__init__ = _init_excel
        _EP._geocuenca = True
except Exception:
    pass

AZUL_OSCURO = "0F3B3F"
AZUL = "1D6E8C"
GRIS_CLARO = "E4ECEA"
BORDE = Border(*(Side(style="thin", color="C9D3D1"),) * 4)


def _titulo(ws, texto, subtitulo=None):
    ws["A1"] = texto
    ws["A1"].font = Font(size=15, bold=True, color=AZUL_OSCURO)
    fila = 2
    if subtitulo:
        ws["A2"] = subtitulo
        ws["A2"].font = Font(italic=True, color="4A6461")
        fila = 3
    return fila + 1


def _tabla(ws, fila, encabezados, filas, anchos, formatos=None, nota=None):
    """Escribe una tabla con encabezado de color; formatos: {columna: formato numérico de Excel}."""
    formatos = formatos or {}
    for c, enc in enumerate(encabezados, 1):
        celda = ws.cell(row=fila, column=c, value=enc)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor=AZUL_OSCURO)
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        celda.border = BORDE
    ws.row_dimensions[fila].height = 32
    for r, valores in enumerate(filas, fila + 1):
        grupo = isinstance(valores, str)  # una cadena sola es un subtítulo de grupo
        if grupo:
            celda = ws.cell(row=r, column=1, value=valores)
            celda.font = Font(bold=True, color=AZUL)
            for c in range(1, len(encabezados) + 1):
                ws.cell(row=r, column=c).fill = PatternFill("solid", fgColor=GRIS_CLARO)
            continue
        for c, v in enumerate(valores, 1):
            celda = ws.cell(row=r, column=c, value=v)
            celda.border = BORDE
            celda.alignment = Alignment(vertical="top", wrap_text=isinstance(v, str))
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                # enteros sin decimales de sobra; decimales con el formato de la columna
                celda.number_format = "#,##0" if float(v).is_integer() else formatos.get(c, "General")
    for c, ancho in enumerate(anchos or [], 1):
        ws.column_dimensions[get_column_letter(c)].width = ancho
    ws.freeze_panes = ws.cell(row=fila + 1, column=1)
    fin = fila + len(filas) + 1
    if nota:
        ws.cell(row=fin + 1, column=1, value=nota).font = Font(italic=True, size=9, color="4A6461")
    return fin + 2


def _imagen(ws, png, celda, ancho_px=900):
    """Inserta una imagen PNG (bytes) con el ancho indicado, conservando la proporción."""
    img = ImagenXL(io.BytesIO(png))
    escala = ancho_px / img.width
    img.width, img.height = int(img.width * escala), int(img.height * escala)
    ws.add_image(img, celda)
    return img.height


def _estilo_grafica(g, titulo, x_titulo, y_titulo, ancho=17, alto=9):
    g.title = titulo
    g.x_axis.title = x_titulo
    g.y_axis.title = y_titulo
    g.width, g.height = ancho, alto
    g.legend.position = "b"
    g.legend.overlay = False
    g.y_axis.majorGridlines = ChartLines()
    # openpyxl 3.1 oculta los ejes si no se pide lo contrario
    g.x_axis.delete = False
    g.y_axis.delete = False
    return g


def _dispersion():
    """Gráfica XY válida para Excel: el esquema de Office exige «scatterStyle» (openpyxl no lo escribe si no se da;
    LibreOffice abre el archivo igual, pero Excel lo marca como contenido con problemas). Eje X abajo."""
    g = ScatterChart(scatterStyle="lineMarker")
    g.x_axis.axPos = "b"
    return g


def _serie_xy(ws, col_x, col_y, fila0, fila1, titulo, color=None, suave=False, ancho_linea=2.25, marcador=False):
    xs = Reference(ws, min_col=col_x, min_row=fila0, max_row=fila1)
    ys = Reference(ws, min_col=col_y, min_row=fila0, max_row=fila1)
    serie = Series(ys, xs, title=titulo)
    serie.smooth = suave
    if color:
        serie.graphicalProperties.line.solidFill = color
    serie.graphicalProperties.line.width = int(ancho_linea * 12700)
    serie.marker.symbol = "circle" if marcador else "none"
    if marcador and color:
        serie.marker.graphicalProperties.solidFill = color
        serie.marker.graphicalProperties.line.solidFill = color
    return serie


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else (v if v is not None else "—")


def libro_morfometria(cuenca, params, indices, res=None, red=None, mapas=None, comparacion=None, clima=None,
                      variab=None, fuentes=()):
    """Devuelve los bytes de un .xlsx con: Resumen, Mapas, Parámetros, Índices, Curva hipsométrica (con gráfica),
    Red de drenaje (con gráfica), Verificación QGIS y Global Watersheds. Si se pasan clima y variab, el libro es
    el informe completo de la cuenca y agrega Clima mensual y las hojas de variabilidad climática, con gráficas.

    mapas: lista de (título, png); comparacion: resultado de delineacion.comparar_con_referencia; clima: lo que
    devuelve clima_nasa.consultar; variab: dict con los argumentos de hojas_variabilidad."""
    wb = Workbook()
    nombre = cuenca["nombre"]
    completo = bool(clima or variab)
    hoy = datetime.date.today().isoformat()
    por_nombre = {f["Índice"]: f for f in indices}

    # 1. Resumen
    ws = wb.active
    ws.title = "Resumen"
    fila = _titulo(ws, f"{'Informe de la cuenca' if completo else 'Morfometría'} — {nombre}",
                   f'{cuenca["municipio"]}, {cuenca["departamento"]} ({cuenca["pais"]}). Generado por GeoCuenca el '
                   f'{hoy}.')
    datos = [("Área", params.get("area", {}).get("valor"), "km²"),
             ("Perímetro", params.get("perimetro", {}).get("valor"), "km"),
             ("Longitud axial", params.get("longitud_axial", {}).get("valor"), "km"),
             ("Longitud del cauce principal", params.get("longitud_cauce", {}).get("valor"), "km"),
             ("Cota mínima (punto de cierre)", params.get("cota_min", {}).get("valor"), "m s.n.m."),
             ("Cota máxima de la cuenca", params.get("cota_max_cuenca", {}).get("valor"), "m s.n.m."),
             ("Pendiente media de la cuenca", params.get("pendiente_cuenca", {}).get("valor"), "%"),
             ("Orden de la cuenca (Strahler)", params.get("orden_cuenca", {}).get("valor"), "—")]
    for ind, uni in (("Coeficiente de compacidad (Kc)", "—"), ("Factor de forma (Kf)", "—"),
                     ("Densidad de drenaje (Dd)", "km/km²"), ("Tc — promedio de los métodos", "h")):
        datos.append((ind, por_nombre.get(ind, {}).get("Valor"), uni))
    if res and res.get("integral_hipsometrica") is not None:
        datos.append(("Integral hipsométrica", round(res["integral_hipsometrica"], 3), "—"))
    if res and res.get("altitud_media_m") is not None:
        datos.append(("Altitud media de la cuenca", round(res["altitud_media_m"], 1), "m s.n.m."))
    if clima:
        datos += [("Precipitación media anual (NASA POWER)", clima.get("precipitacion_anual"), "mm"),
                  ("Temperatura media (NASA POWER)", clima.get("temperatura_anual"), "°C"),
                  ("Radiación solar media diaria (NASA POWER)", clima.get("radiacion_anual"), "kWh/m²/día")]
    fila = _tabla(ws, fila, ["Dato principal", "Valor", "Unidad"], [(a, _num(b), c) for a, b, c in datos],
                  [38, 16, 14], {2: "#,##0.00##"})
    hojas = ["Mapas"] if mapas else []
    hojas += ["Parámetros", "Índices"]
    if res and res.get("hipsometria_clases"):
        hojas.append("Curva hipsométrica")
    if red and red.get("por_orden"):
        hojas.append("Red de drenaje")
    if cuenca.get("verificacion_qgis"):
        hojas.append("Verificación QGIS")
    if comparacion:
        hojas.append("Global Watersheds")
    if clima:
        hojas.append("Clima mensual")
    if variab:
        hojas += ["Variabilidad", "Serie anual", "Serie mensual", "El Niño - La Niña"]
    hojas.append("Métodos y fuentes")
    info = [("Punto de cierre (lat, lon)", f'{res["cierre_ajustado"][0]:.5f}, {res["cierre_ajustado"][1]:.5f}' if res else "—"),
            ("Modelo de elevación", f'Copernicus DEM GLO-30 (≈{res["resolucion_m"]:.0f} m)' if res else "—"),
            ("Umbral de la red de drenaje", f'{red["umbral_km2"]:g} km²' if red else "—"),
            ("Hojas de este libro", ", ".join(hojas)),
            ("Elaborado con", _marca().CONSTANCIA_IA_CORTA)]
    _tabla(ws, fila, ["Información", "Detalle"], info, None)
    for r in range(fila, fila + len(info) + 1):  # el detalle ocupa las columnas B a D para no ensanchar «Valor»
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
    ws.column_dimensions["D"].width = 45
    ws.freeze_panes = None

    # 1b. Mapas
    if mapas:
        ws = wb.create_sheet("Mapas")
        fila = _titulo(ws, "Mapas de la cuenca", "Coordenadas geográficas WGS84. Las fuentes van al pie de cada mapa.")
        for titulo_m, png in mapas:
            ws.cell(row=fila, column=1, value=titulo_m).font = Font(bold=True, size=12, color=AZUL)
            alto = _imagen(ws, png, f"A{fila + 1}", 980)
            fila += 2 + int(alto / 20) + 2  # ≈20 px por fila
        ws.column_dimensions["A"].width = 12

    # 2. Parámetros básicos
    ws = wb.create_sheet("Parámetros")
    fila = _titulo(ws, "Parámetros básicos", "Valor medido sobre la cuenca, con su fuente y método para verificarlo.")
    filas = [(p["nombre"], _num(p["valor"]), p["unidad"], p["fuente"] or "Pendiente", p.get("metodo") or "",
              p.get("enlace") or "") for p in params.values()]
    _tabla(ws, fila, ["Parámetro", "Valor", "Unidad", "Fuente", "Método", "Enlace"], filas,
           [36, 14, 11, 50, 60, 40], {2: "#,##0.00##"})

    # 3. Índices morfométricos, agrupados
    ws = wb.create_sheet("Índices")
    fila = _titulo(ws, "Índices morfométricos", "Calculados a partir de los parámetros básicos.")
    filas, grupo = [], None
    for f in indices:
        if f["Grupo"] != grupo:
            grupo = f["Grupo"]
            filas.append(grupo)
        filas.append((f["Índice"], _num(f["Valor"]), f["Unidad"], f["Fórmula"], f["Interpretación"], f["Referencia"]))
    _tabla(ws, fila, ["Índice", "Valor", "Unidad", "Fórmula", "Interpretación", "Referencia"], filas,
           [40, 13, 11, 42, 48, 60], {2: "#,##0.000#"})

    # 4. Curva hipsométrica
    if res and res.get("hipsometria_clases"):
        ws = wb.create_sheet("Curva hipsométrica")
        hmin, hmax = res["cota_min_m"], res["cota_max_cuenca_m"]
        fila = _titulo(ws, "Curva hipsométrica", f'Clases cada {res["hipsometria_intervalo_m"]} m. a/A = área sobre '
                                                  "la cota / área total; h/H = (cota − cota mínima) / relieve.")
        filas = [(c["cota"], round(c["area_bajo_km2"], 3), round(c["area_sobre_km2"], 3),
                  round(min(1.0, c["area_sobre_km2"] / res["area_km2"]), 4),
                  round(min(1.0, max(0.0, (c["cota"] - hmin) / (hmax - hmin))), 4))
                 for c in res["hipsometria_clases"]]
        _tabla(ws, fila, ["Cota (m s.n.m.)", "Área bajo la cota (km²)", "Área sobre la cota (km²)",
                          "Área relativa a/A", "Altura relativa h/H"], filas, [16, 20, 20, 16, 16],
               {1: "#,##0.0", 2: "#,##0.000", 3: "#,##0.000", 4: "0.0000", 5: "0.0000"},
               nota=f'Integral hipsométrica: {res["integral_hipsometrica"]:.3f} (Pike y Wilson, 1971).')
        f0, f1 = fila + 1, fila + len(filas)
        g = _estilo_grafica(_dispersion(), "Curva hipsométrica", "Área relativa sobre la cota (a/A)",
                            "Altura relativa (h/H)", 16, 11)
        g.style = 13
        g.series.append(_serie_xy(ws, 4, 5, f0, f1, "Cuenca", "1D6E8C", suave=True, ancho_linea=2.75))
        g.x_axis.scaling.min, g.x_axis.scaling.max = 0, 1
        g.y_axis.scaling.min, g.y_axis.scaling.max = 0, 1
        g.x_axis.number_format = g.y_axis.number_format = "0.0"
        ws.add_chart(g, "G4")
        g2 = _estilo_grafica(_dispersion(), "Curva hipsométrica en valores absolutos", "Área sobre la cota (km²)",
                             "Cota (m s.n.m.)", 16, 11)
        g2.series.append(_serie_xy(ws, 3, 1, f0, f1, "Cuenca", "0F3B3F", suave=True, ancho_linea=2.75))
        g2.x_axis.scaling.min = 0
        g2.y_axis.scaling.min = math.floor(hmin / 100) * 100
        g2.y_axis.scaling.max = math.ceil(hmax / 100) * 100
        ws.add_chart(g2, "G27")

    # 5. Red de drenaje (leyes de Horton)
    if red and red.get("por_orden"):
        ws = wb.create_sheet("Red de drenaje")
        fila = _titulo(ws, "Red de drenaje por orden de Strahler",
                       f'Cauces donde el área drenada es ≥ {red["umbral_km2"]:g} km².')
        filas = [(f["orden"], f["numero"], round(f["longitud_km"], 2), round(f["longitud_media_km"], 3),
                  round(f["rb"], 2) if f["rb"] else "—", round(f["rl"], 2) if f["rl"] else "—")
                 for f in red["por_orden"]]
        _tabla(ws, fila, ["Orden (u)", "Número de cauces (Nu)", "Longitud total (km)", "Longitud media (km)",
                          "Rb = Nu / Nu+1", "RL = Lu+1 / Lu"], filas, [12, 20, 18, 18, 16, 16],
               {3: "#,##0.00", 4: "0.000", 5: "0.00", 6: "0.00"},
               nota=f'Relación de bifurcación media: {red["rb_medio"]:.2f}. Strahler (1957); Horton (1945).'
               if red.get("rb_medio") else None)
        f0, f1 = fila + 1, fila + len(filas)
        g = _estilo_grafica(BarChart(), "Número de cauces por orden (ley de Horton)", "Orden de Strahler",
                            "Número de cauces (escala logarítmica)", 15, 9)
        g.add_data(Reference(ws, min_col=2, min_row=fila, max_row=f1), titles_from_data=True)
        g.set_categories(Reference(ws, min_col=1, min_row=f0, max_row=f1))
        g.y_axis.scaling.logBase = 10
        g.series[0].graphicalProperties.solidFill = "1D6E8C"
        g.legend = None
        ws.add_chart(g, "H4")
        g2 = _estilo_grafica(BarChart(), "Longitud media de los cauces por orden", "Orden de Strahler",
                             "Longitud media (km, escala logarítmica)", 15, 9)
        g2.add_data(Reference(ws, min_col=4, min_row=fila, max_row=f1), titles_from_data=True)
        g2.set_categories(Reference(ws, min_col=1, min_row=f0, max_row=f1))
        g2.y_axis.scaling.logBase = 10
        g2.series[0].graphicalProperties.solidFill = "38A3B8"
        g2.legend = None
        ws.add_chart(g2, "H23")
        # El mismo mapa de la sección «Red de drenaje» de la página (mismo umbral, colores y números de orden)
        fila_m = max(f1 + 4, 44)
        mapa_red = next((png for titulo_m, png in (mapas or []) if "red de drenaje" in titulo_m.lower()), None)
        if mapa_red:
            ws.cell(row=fila_m, column=1, value="Mapa de la red de drenaje (el mismo de la página)").font = Font(
                bold=True, size=12, color=AZUL)
            alto = _imagen(ws, mapa_red, f"A{fila_m + 1}", 1000)
            fila_m += 2 + int(alto / 20) + 2
        _tabla_metodos(ws, fila_m, "Métodos de la red de drenaje", _metodos().METODOS_RED)

    # 6. Verificación con QGIS
    ver = cuenca.get("verificacion_qgis")
    if ver:
        filas = []
        for clave in ("area", "perimetro", "longitud_axial"):
            p, q = params.get(clave), ver.get("valores", {}).get(clave)
            if p and p["valor"] is not None and q is not None:
                filas.append((p["nombre"], p["unidad"], p["valor"], q, round(p["valor"] - q, 3),
                              round(abs(p["valor"] - q) / q * 100, 2)))
        if filas:
            ws = wb.create_sheet("Verificación QGIS")
            fila = _titulo(ws, "Verificación con QGIS", f'QGIS: {ver["fuente"]}.')
            _tabla(ws, fila, ["Parámetro", "Unidad", "Página web", "QGIS", "Diferencia (web − QGIS)",
                              "Error relativo (%)"], filas, [22, 10, 14, 14, 20, 16],
                   {3: "#,##0.00", 4: "#,##0.00", 5: "0.000", 6: "0.00"},
                   nota="Error relativo = |página − QGIS| / QGIS × 100.")

    # 7. Verificación con Global Watersheds
    if comparacion:
        ws = wb.create_sheet("Global Watersheds")
        fila = _titulo(ws, "Verificación con Global Watersheds (MERIT-Hydro)", comparacion.get("fuente", ""))
        dif = comparacion.get("diferencia_pct")
        _tabla(ws, fila, ["Dato", "Valor", "Unidad"], [
            ("Área GeoCuenca (Copernicus DEM)", round(comparacion["area_km2"], 2), "km²"),
            ("Área Global Watersheds", comparacion["area_ref_km2"], "km²"),
            ("Diferencia (GeoCuenca − GW) / GW", round(dif, 2) if dif is not None else "—", "%"),
            ("Coincidencia espacial (índice de Jaccard)", round(comparacion["jaccard"] * 100, 1), "%"),
            ("Consulta", comparacion.get("url", "—"), "")], [44, 18, 10], {2: "#,##0.00"},
            "Jaccard = área común ÷ área de la unión de las dos cuencas, medido sobre la misma malla del DEM. "
            "Global Watersheds ajusta el punto a su propia red de ríos de ≈90 m y da el área redondeada al km².")

    # 8. Clima mensual (NASA POWER)
    if clima:
        hoja_clima(wb, clima)

    # 9. Variabilidad climática
    if variab:
        hojas_variabilidad(wb, cuenca, **variab)

    hoja_metodos(wb, fuentes, clima_y_lluvia=completo)
    return _guardar(wb)


def _marca():
    import marca
    return marca


def _metodos():
    import metodos
    return metodos


def _tabla_metodos(ws, fila, titulo, lista, grupos=None):
    """Tabla de métodos (paso, método, cómo se aplica, referencia, código). grupos: [(subtítulo, lista)]."""
    ws.cell(row=fila, column=1, value=titulo).font = Font(bold=True, size=12, color=AZUL)
    filas = []
    for subtitulo, metodos_g in (grupos or [(None, lista)]):
        if subtitulo:
            filas.append(subtitulo)
        filas += [tuple(m) for m in metodos_g]
    fin = _tabla(ws, fila + 1, ["Paso o dato", "Método", "Cómo se aplica en GeoCuenca", "Referencia",
                                "Código (verificable)"], filas, [26, 30, 70, 60, 30])
    ws.freeze_panes = None
    return fin


def hoja_metodos(wb, fuentes=(), clima_y_lluvia=True):
    """Hoja «Métodos y fuentes»: métodos (red de drenaje primero), fuentes de datos, referencias y la constancia del
    uso de inteligencia artificial."""
    m, marca = _metodos(), _marca()
    ws = wb.create_sheet("Métodos y fuentes")
    fila = _titulo(ws, "Métodos y fuentes", "Cómo se calcula cada resultado y de dónde sale cada dato de este libro.")
    grupos = [("Red de drenaje (método principal)", m.METODOS_RED),
              ("Delimitación, morfometría e hipsometría", m.METODOS_CUENCA)]
    if clima_y_lluvia:
        grupos.append(("Clima, variabilidad y lluvia", m.METODOS_CLIMA))
    fila = _tabla_metodos(ws, fila, "Métodos", None, grupos) + 1
    ws.cell(row=fila, column=1, value="Datos que usa GeoCuenca").font = Font(bold=True, size=12, color=AZUL)
    fila = _tabla(ws, fila + 1, ["Fuente", "Qué aporta", "Condición de uso"], m.FUENTES_DATOS, None) + 1
    ws.cell(row=fila, column=1, value="Fuentes y referencias de este libro").font = Font(bold=True, size=12,
                                                                                         color=AZUL)
    lista = list(fuentes) or ["Copernicus DEM GLO-30, ESA (2021), https://doi.org/10.5270/ESA-c5d3d65"]
    lista += [r for r in m.referencias() if r not in lista]
    ini = fila + 1
    fila = _tabla(ws, ini, ["Fuente o referencia"], [[r] for r in lista], None) + 1
    for k, r in enumerate([None] + lista):  # cada referencia ocupa las 5 columnas (≈216 caracteres por línea)
        ws.merge_cells(start_row=ini + k, start_column=1, end_row=ini + k, end_column=5)
        if r:
            ws.row_dimensions[ini + k].height = 15 * max(1, math.ceil(len(r) / 200))
    ws.cell(row=fila, column=1, value="Constancia de uso de inteligencia artificial").font = Font(
        bold=True, size=12, color=AZUL)
    ws.merge_cells(start_row=fila + 1, start_column=1, end_row=fila + 1, end_column=5)
    c = ws.cell(row=fila + 1, column=1, value=marca.CONSTANCIA_IA)
    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[fila + 1].height = 62
    ws.freeze_panes = None
    return ws


def _guardar(wb):
    """Formato común de todos los libros: sin cuadrícula, horizontal, encabezado y pie con la marca de GeoCuenca y la
    constancia del uso de IA, propiedades del archivo y, en pantalla, la marca de agua como fondo de cada hoja."""
    marca = _marca()
    for hoja in wb.worksheets:
        hoja.sheet_view.showGridLines = False
        hoja.page_setup.orientation = "landscape"
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0
        hoja.oddHeader.left.text = marca.MARCA
        hoja.oddHeader.left.size = 8
        hoja.oddHeader.right.text = "&D"
        hoja.oddHeader.right.size = 8
        hoja.oddFooter.left.text = marca.CONSTANCIA_IA_CORTA
        hoja.oddFooter.left.size = 8
        hoja.oddFooter.right.text = "Página &P de &N"
        hoja.oddFooter.right.size = 8
    wb.properties.creator = "GeoCuenca — Hidrología, Universidad de Pamplona"
    wb.properties.title = wb.worksheets[0]["A1"].value or "GeoCuenca"
    wb.properties.description = marca.CONSTANCIA_IA
    wb.properties.keywords = "GeoCuenca; hidrología; cuenca; Universidad de Pamplona; Claude (Anthropic)"
    salida = io.BytesIO()
    wb.save(salida)
    return marca.xlsx_con_fondo(salida.getvalue())


def hoja_clima(wb, clima):
    """Climatología mensual de NASA POWER con gráfica de lluvia (barras) y temperatura (línea)."""
    import clima_nasa
    ws = wb.create_sheet("Clima mensual")
    fila = _titulo(ws, f"Clima medio mensual (NASA POWER, {clima.get('periodo', '')})",
                   f"Consulta: {clima.get('url', '')}")
    m = clima["mensual"]
    claves = [k for k in m if k != "Mes"]
    filas = [[m["Mes"][i]] + [m[k][i] if m[k][i] is not None else None for k in claves] for i in range(len(m["Mes"]))]
    _tabla(ws, fila, ["Mes"] + claves, filas, [12] + [20] * len(claves), {c: "0.0" for c in range(2, len(claves) + 2)},
           f"{clima_nasa.FUENTE}. Resolución ≈0,5°: representa la región, no cada ladera de la cuenca.")
    f0, f1 = fila + 1, fila + len(filas)
    col_p = 2 + claves.index("Precipitación (mm)") if "Precipitación (mm)" in claves else None
    col_t = 2 + claves.index("Temperatura (°C)") if "Temperatura (°C)" in claves else None
    if col_p:
        g = _estilo_grafica(BarChart(), "Precipitación y temperatura medias mensuales", "Mes", "Precipitación (mm)",
                            18, 10)
        g.add_data(Reference(ws, min_col=col_p, min_row=fila, max_row=f1), titles_from_data=True)
        g.set_categories(Reference(ws, min_col=1, min_row=f0, max_row=f1))
        g.series[0].graphicalProperties.solidFill = "38A3B8"
        if col_t:
            lt = LineChart()
            lt.add_data(Reference(ws, min_col=col_t, min_row=fila, max_row=f1), titles_from_data=True)
            lt.y_axis.axId = 200
            lt.y_axis.title = "Temperatura (°C)"
            lt.y_axis.crosses = "max"
            lt.y_axis.delete = False
            lt.series[0].graphicalProperties.line.solidFill = "D9480F"
            lt.series[0].graphicalProperties.line.width = 28575
            lt.series[0].marker.symbol = "circle"
            g += lt
        ws.add_chart(g, f"A{f1 + 4}")
    otras = [c for c in claves if c not in ("Precipitación (mm)", "Temperatura (°C)")]
    if otras:
        col = 2 + claves.index(otras[0])
        g = _estilo_grafica(LineChart(), otras[0], "Mes", otras[0], 18, 9)
        g.add_data(Reference(ws, min_col=col, min_row=fila, max_row=f1), titles_from_data=True)
        g.set_categories(Reference(ws, min_col=1, min_row=f0, max_row=f1))
        g.series[0].graphicalProperties.line.solidFill = "E0A100"
        g.series[0].marker.symbol = "circle"
        g.legend = None
        ws.add_chart(g, f"A{f1 + 26}")


def libro_lluvia(cuenca, origen, maximos, gumbel, p24, eq, tabla_idf, sim=None, parametros_sim=None, referencias=()):
    """.xlsx con hojas: Curva IDF (con gráfica), Máximos anuales (con gráfica), Gumbel, Simulación (hidrograma e
    hietograma, si hay) y Métodos."""
    wb = Workbook()
    hoy = datetime.date.today().isoformat()
    sub = f'{cuenca["municipio"]}, {cuenca["departamento"]} ({cuenca["pais"]}). Generado por GeoCuenca el {hoy}.'

    ws = wb.active
    ws.title = "Curva IDF"
    fila = _titulo(ws, f"Curvas intensidad-duración-frecuencia — {cuenca['nombre']}", sub)
    ws.cell(row=fila, column=1, value="Origen de los datos").font = Font(bold=True)
    ws.cell(row=fila, column=2, value=origen)
    fila += 1
    ws.cell(row=fila, column=1, value="Ecuación").font = Font(bold=True)
    c = eq.get("c", 0.0)
    ws.cell(row=fila, column=2, value=(f"i (mm/h) = {eq['K']:.3f} · T^{eq['m']:.4f} / "
                                       + (f"(D + {c:g})^{eq['n']:.4f}" if c else f"D^{eq['n']:.4f}")
                                       + "   (T en años, D en minutos)"
                                       + (f"   R² = {eq['r2']:.4f}" if eq.get("r2") is not None else "")))
    fila += 2
    enc = list(tabla_idf[0].keys())
    filas = [[f[k] for k in enc] for f in tabla_idf]
    _tabla(ws, fila, [e.replace("T = ", "i (mm/h), T = ") if e.startswith("T =") else e for e in enc], filas,
           [22] + [17] * (len(enc) - 1), {c_: "0.00" for c_ in range(2, len(enc) + 1)},
           "Intensidad máxima media (mm/h) para cada duración y periodo de retorno.")
    f0, f1 = fila + 1, fila + len(filas)
    paleta = ["9ECAE1", "6BAED6", "4292C6", "2171B5", "08519C", "08306B", "D9480F", "7F2704"]
    g = _estilo_grafica(_dispersion(), "Curvas intensidad-duración-frecuencia", "Duración (min)",
                        "Intensidad (mm/h)", 20, 12)
    for k in range(2, len(enc) + 1):
        g.series.append(_serie_xy(ws, 1, k, f0, f1, enc[k - 1], paleta[(k - 2) % len(paleta)], suave=True,
                                  marcador=True))
    g.x_axis.scaling.min = 0
    g.y_axis.scaling.min = 0
    ws.add_chart(g, f"A{f1 + 4}")

    if maximos:
        ws = wb.create_sheet("Máximos anuales")
        fila = _titulo(ws, "Serie de máximos anuales de lluvia diaria", origen)
        _tabla(ws, fila, ["Año", "Fecha del máximo", "Lluvia máxima diaria (mm)", "Días con dato"],
               [[m["anio"], m.get("fecha", "—"), m["mm"], m.get("dias", "—")] for m in maximos], [10, 18, 24, 14],
               {3: "0.00"})
        g = _estilo_grafica(BarChart(), "Lluvia máxima diaria de cada año", "Año", "Lluvia (mm)", 18, 9)
        g.add_data(Reference(ws, min_col=3, min_row=fila, max_row=fila + len(maximos)), titles_from_data=True)
        g.set_categories(Reference(ws, min_col=1, min_row=fila + 1, max_row=fila + len(maximos)))
        g.series[0].graphicalProperties.solidFill = "1D6E8C"
        g.legend = None
        ws.add_chart(g, "F4")

    if gumbel:
        ws = wb.create_sheet("Gumbel")
        fila = _titulo(ws, "Ajuste de Gumbel (método de momentos)",
                       "x_T = u − α·ln(−ln(1 − 1/T));  α = √6·s/π;  u = x̄ − 0,5772·α")
        fila = _tabla(ws, fila, ["Estadístico", "Valor"], [
            ["Número de años (n)", gumbel["n"]], ["Media x̄ (mm)", round(gumbel["media"], 2)],
            ["Desviación estándar s (mm)", round(gumbel["desv"], 2)], ["α (mm)", round(gumbel["alfa"], 3)],
            ["u (mm)", round(gumbel["u"], 3)], ["Kolmogorov-Smirnov: D máximo", round(gumbel["ks_d"], 3)],
            ["Kolmogorov-Smirnov: D crítico (α = 0,05)", round(gumbel["ks_critico"], 3)],
            ["¿Se acepta Gumbel?", "Sí" if gumbel["ks_acepta"] else "No"]], [40, 16], {2: "0.000"})
        _tabla(ws, fila, ["Periodo de retorno T (años)", "Lluvia máxima diaria (mm)", "Lluvia máxima de 24 h (mm)"],
               [[T, round(v / 1.13, 2), round(v, 2)] for T, v in p24.items()], [28, 24, 24], {2: "0.00", 3: "0.00"},
               "Lluvia de 24 h = 1,13 × lluvia diaria (Weiss, 1964).")

    if sim and parametros_sim:
        ws = wb.create_sheet("Simulación")
        fila = _titulo(ws, "Simulación lluvia-escorrentía (NRCS)", sub)
        fila = _tabla(ws, fila, ["Dato", "Valor", "Unidad"], [list(x) for x in parametros_sim], [42, 16, 12],
                      {2: "0.00"})
        dt = sim["t_h"][1] - sim["t_h"][0]
        filas = []
        for k, t in enumerate(sim["t_h"]):
            p = sim["hiet"][k - 1] if 1 <= k <= len(sim["hiet"]) else None
            pe = sim["pe"][k - 1] if 1 <= k <= len(sim["pe"]) else None
            filas.append([round(t, 3), round(t * 60), round(p, 2) if p is not None else "—",
                          round(pe, 2) if pe is not None else "—", round(sim["q"][k], 3)])
        filas = [[None if x == "—" else x for x in f] for f in filas]  # celda vacía = sin lluvia en ese tiempo
        _tabla(ws, fila, ["Tiempo (h)", "Tiempo (min)", "Lluvia del intervalo (mm)", "Lluvia efectiva (mm)",
                          "Caudal (m³/s)"], filas, [12, 12, 22, 20, 16], {1: "0.000", 3: "0.00", 4: "0.00", 5: "0.000"},
               f"La lluvia de cada fila es la caída en el intervalo que termina en ese tiempo (Δt = {dt * 60:g} min).")
        f0, f1 = fila + 1, fila + len(filas)
        g = _estilo_grafica(_dispersion(), "Hidrograma de la creciente", "Tiempo (h)", "Caudal (m³/s)", 20, 10)
        g.series.append(_serie_xy(ws, 1, 5, f0, f1, "Caudal", "1D6E8C", suave=True, ancho_linea=2.75))
        g.x_axis.scaling.min = 0
        g.y_axis.scaling.min = 0
        g.legend = None
        ws.add_chart(g, "H4")
        n_lluvia = len(sim["hiet"])
        g2 = _estilo_grafica(BarChart(), "Hietograma: lluvia total y efectiva por intervalo", "Tiempo (min)",
                             "Lluvia (mm)", 20, 9)
        g2.add_data(Reference(ws, min_col=3, max_col=4, min_row=fila, max_row=fila + 1 + n_lluvia),
                    titles_from_data=True)
        g2.set_categories(Reference(ws, min_col=2, min_row=f0, max_row=fila + 1 + n_lluvia))
        g2.series[0].graphicalProperties.solidFill = "9ECAE1"
        g2.series[1].graphicalProperties.solidFill = "08519C"
        g2.gapWidth = 20
        ws.add_chart(g2, "H26")

    ws = wb.create_sheet("Métodos y fuentes")
    fila = _titulo(ws, "Métodos y referencias")
    fila = _tabla(ws, fila, ["Referencia"], [[r] for r in referencias], [140])
    c = ws.cell(row=fila + 1, column=1, value=_marca().CONSTANCIA_IA)
    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[fila + 1].height = 48
    return _guardar(wb)


def libro_variabilidad(cuenca, punto, anual_df, mensual_df, normales, tendencias, fases, resumen, url_power,
                       referencias=()):
    """.xlsx de variabilidad climática: Resumen, Serie anual (con gráficas), Serie mensual, El Niño / La Niña y
    Métodos."""
    wb = Workbook()
    wb.remove(wb.active)
    hojas_variabilidad(wb, cuenca, punto, anual_df, mensual_df, normales, tendencias, fases, resumen, url_power,
                       hoja_resumen="Resumen")
    ws = wb.create_sheet("Métodos y fuentes")
    fila = _titulo(ws, "Métodos y referencias")
    fila = _tabla(ws, fila, ["Referencia"], [[r] for r in referencias], [140])
    c = ws.cell(row=fila + 1, column=1, value=_marca().CONSTANCIA_IA)
    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[fila + 1].height = 48
    return _guardar(wb)


def hojas_variabilidad(wb, cuenca, punto, anual_df, mensual_df, normales, tendencias, fases, resumen, url_power,
                       hoja_resumen="Variabilidad", referencias=None):
    """Agrega al libro las hojas de variabilidad climática con sus gráficas (serie anual, anomalías y meses)."""
    import variabilidad as v
    hoy = datetime.date.today().isoformat()
    sub = (f'{cuenca["municipio"]}, {cuenca["departamento"]} ({cuenca["pais"]}). Punto ({punto[0]:.4f}, '
           f'{punto[1]:.4f}). Generado por GeoCuenca el {hoy}.')

    ws = wb.create_sheet(hoja_resumen)
    fila = _titulo(ws, f"Variabilidad climática — {cuenca['nombre']}", sub)
    filas = []
    for var, cfg in v.VARIABLES.items():
        col, u = cfg["columna"], cfg["unidad"]
        serie = anual_df[col].dropna()
        if serie.empty or normales.get(var) is None:
            continue
        tend = tendencias.get(var)
        filas.append([cfg["nombre"], u, f'{int(anual_df.loc[serie.index, "anio"].min())}–'
                      f'{int(anual_df.loc[serie.index, "anio"].max())}', round(normales[var], 3),
                      round(float(serie.std(ddof=1)), 3), round(float(100 * serie.std(ddof=1) / serie.mean()), 2),
                      round(tend["sen"] * 10, 4) if tend else "—",
                      ("< 0,0001" if tend["p"] < 0.0001 else round(tend["p"], 4)) if tend else "—",
                      ("Sí" if tend["significativa"] else "No") if tend else "—"])
    _tabla(ws, fila, ["Variable", "Unidad", "Años", "Normal (años de 1991–2020 con dato)", "Desviación estándar", "CV (%)",
                      "Tendencia de Sen (por década)", "p (Mann-Kendall)", "¿Significativa al 5 %?"], filas,
           [22, 13, 12, 17, 17, 10, 20, 15, 16], {4: "0.00", 5: "0.00", 6: "0.0", 7: "0.000", 8: "0.000"},
           "Precipitación: total anual de GPM IMERG (desde 1999). Temperatura y radiación: promedio anual de NASA POWER "
           "ponderado por los días de cada mes. Las gráficas están en la hoja «Serie anual».")

    ws = wb.create_sheet("Serie anual")
    fila = _titulo(ws, "Serie anual y anomalías respecto a la normal (años de 1991–2020 con dato)",
                   f"Temperatura y radiación: {url_power}. Celda vacía = sin dato.")
    cols = [cfg["columna"] for cfg in v.VARIABLES.values()]
    filas = []
    for _, r in anual_df.iterrows():
        a = int(r["anio"])
        fa = fases.get(a, ("—", 0, 0))
        fila_v = [a, fa[0]]
        for var, cfg in v.VARIABLES.items():
            x = r[cfg["columna"]]
            ok = x is not None and not pd_isna(x)
            fila_v += [round(float(x), 3) if ok else None,
                       round(float(x) - normales[var], 3) if ok and normales.get(var) is not None else None]
        filas.append(fila_v)
    enc = ["Año", "Fase ENSO"]
    for cfg in v.VARIABLES.values():
        enc += [cfg["columna"], f'Anomalía ({cfg["unidad"]})']
    _tabla(ws, fila, enc, filas, [8, 12, 18, 16, 16, 16, 20, 18], {c: "0.00" for c in range(3, 9)})
    f0, f1 = fila + 1, fila + len(filas)
    colores = {"precipitacion": ("38A3B8", "1D6E8C"), "temperatura": ("F08C2E", "C2410C"),
               "radiacion": ("F2C230", "B7791F")}
    fila_g = 4
    for k, (var, cfg) in enumerate(v.VARIABLES.items()):
        if var not in normales or normales[var] is None:
            continue
        c_val, c_anom = 3 + 2 * k, 4 + 2 * k
        g = _estilo_grafica(BarChart(), f"{cfg['nombre']}: anomalía anual respecto a la normal", "Año",
                            f"Anomalía ({cfg['unidad']})", 20, 8.5)
        g.add_data(Reference(ws, min_col=c_anom, min_row=fila, max_row=f1), titles_from_data=True)
        g.set_categories(Reference(ws, min_col=1, min_row=f0, max_row=f1))
        g.series[0].graphicalProperties.solidFill = colores[var][0]
        g.series[0].invertIfNegative = False
        g.gapWidth = 40
        g.legend = None
        ws.add_chart(g, f"K{fila_g}")
        g2 = _estilo_grafica(_dispersion(), f"{cfg['nombre']} anual ({cfg['unidad']})", "Año",
                             cfg["columna"], 20, 8.5)
        g2.series.append(_serie_xy(ws, 1, c_val, f0, f1, cfg["nombre"], colores[var][1], marcador=True))
        g2.x_axis.number_format = "0"
        g2.legend = None
        ws.add_chart(g2, f"X{fila_g}")
        fila_g += 18

    ws = wb.create_sheet("Serie mensual")
    fila = _titulo(ws, "Serie mensual (precipitación GPM IMERG; temperatura y radiación NASA POWER)",
                   f"Temperatura y radiación: {url_power}. Celda vacía = sin dato.")
    filas = [[int(r["anio"]), int(r["mes"])] + [round(float(r[c]), 3) if not pd_isna(r[c]) else None for c in cols]
             for _, r in mensual_df.iterrows()]
    _tabla(ws, fila, ["Año", "Mes"] + cols, filas, [8, 6, 18, 16, 20], {3: "0.0", 4: "0.00", 5: "0.00"},
           "Precipitación mensual = suma de la lluvia diaria IMERG (promedio de las celdas de la cuenca). "
           "Radiación = ALLSKY_SFC_SW_DWN / 3,6.")
    # Régimen mensual promedio (todos los años con dato), para la gráfica
    meses = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    prom = mensual_df.groupby("mes")[cols].mean()
    c0 = 8
    ws.cell(row=fila, column=c0, value="Mes").font = Font(bold=True)
    for k, c in enumerate(cols):
        ws.cell(row=fila, column=c0 + 1 + k, value=f"Promedio {c}").font = Font(bold=True)
    for m in range(1, 13):
        ws.cell(row=fila + m, column=c0, value=meses[m - 1])
        for k, c in enumerate(cols):
            x = prom[c].get(m) if m in prom.index else None
            ws.cell(row=fila + m, column=c0 + 1 + k,
                    value=round(float(x), 2) if x is not None and not pd_isna(x) else None)
    g = _estilo_grafica(BarChart(), "Régimen mensual: precipitación y temperatura promedio", "Mes",
                        cols[0], 18, 9)
    g.add_data(Reference(ws, min_col=c0 + 1, min_row=fila, max_row=fila + 12), titles_from_data=True)
    g.set_categories(Reference(ws, min_col=c0, min_row=fila + 1, max_row=fila + 12))
    g.series[0].graphicalProperties.solidFill = "38A3B8"
    lt = LineChart()
    lt.add_data(Reference(ws, min_col=c0 + 2, min_row=fila, max_row=fila + 12), titles_from_data=True)
    lt.y_axis.axId = 200
    lt.y_axis.title = cols[1]
    lt.y_axis.crosses = "max"
    lt.y_axis.delete = False
    lt.series[0].graphicalProperties.line.solidFill = "D9480F"
    lt.series[0].marker.symbol = "circle"
    g += lt
    ws.add_chart(g, f"M{fila}")
    for k, ancho in enumerate([10, 26, 22, 28]):
        ws.column_dimensions[get_column_letter(c0 + k)].width = ancho

    ws = wb.create_sheet("El Niño - La Niña")
    fila = _titulo(ws, "Anomalía media por fase de El Niño – Oscilación del Sur (ENSO)",
                   "Fase anual: El Niño o La Niña si 6 meses o más del año caen en un episodio de la NOAA CPC.")
    filas = []
    for var, lista in resumen.items():
        cfg = v.VARIABLES[var]
        filas.append(cfg["nombre"])
        for f in lista:
            filas.append([f["Fase"], f["Años"], round(f["Media"], 3), round(f["Anomalía media"], 3),
                          round(f["% de la normal"], 1) if f["% de la normal"] is not None else "—", f["Lista"]])
    _tabla(ws, fila, ["Fase", "Número de años", "Media", "Anomalía media", "% de la normal", "Años"], filas,
           [14, 14, 14, 16, 14, 90], {3: "0.00", 4: "0.00", 5: "0.0"})
    if "precipitacion" in resumen and resumen["precipitacion"]:
        lista = resumen["precipitacion"]
        r0 = fila + 2  # primera fila de datos de precipitación (después del subtítulo del grupo)
        g = _estilo_grafica(BarChart(), "Precipitación anual según la fase ENSO (% de la normal)", "Fase",
                            "% de la lluvia normal", 14, 8)
        g.add_data(Reference(ws, min_col=5, min_row=r0, max_row=r0 + len(lista) - 1), titles_from_data=False)
        g.set_categories(Reference(ws, min_col=1, min_row=r0, max_row=r0 + len(lista) - 1))
        g.series[0].graphicalProperties.solidFill = "1D6E8C"
        g.legend = None
        ws.add_chart(g, f"A{fila + len(filas) + 5}")


def pd_isna(x):
    return x is None or (isinstance(x, float) and x != x)

"""Exportación de la morfometría a un libro de Excel ordenado y fácil de leer."""
import datetime
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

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


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else (v if v is not None else "—")


def libro_morfometria(cuenca, params, indices, res=None, red=None):
    """Devuelve los bytes de un .xlsx con hojas: Resumen, Parámetros, Índices, Curva hipsométrica,
    Red de drenaje y Verificación QGIS (las tres últimas solo si hay datos)."""
    wb = Workbook()
    nombre = cuenca["nombre"]
    hoy = datetime.date.today().isoformat()
    por_nombre = {f["Índice"]: f for f in indices}

    # 1. Resumen
    ws = wb.active
    ws.title = "Resumen"
    fila = _titulo(ws, f"Morfometría — {nombre}", f'{cuenca["municipio"]}, {cuenca["departamento"]} '
                                                  f'({cuenca["pais"]}). Generado por GeoCuenca el {hoy}.')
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
    fila = _tabla(ws, fila, ["Dato principal", "Valor", "Unidad"], [(a, _num(b), c) for a, b, c in datos],
                  [38, 16, 14], {2: "#,##0.00##"})
    info = [("Punto de cierre (lat, lon)", f'{res["cierre_ajustado"][0]:.5f}, {res["cierre_ajustado"][1]:.5f}' if res else "—"),
            ("Modelo de elevación", f'Copernicus DEM GLO-30 (≈{res["resolucion_m"]:.0f} m)' if res else "—"),
            ("Umbral de la red de drenaje", f'{red["umbral_km2"]:g} km²' if red else "—"),
            ("Hojas de este libro", "Parámetros, Índices, Curva hipsométrica, Red de drenaje y Verificación QGIS")]
    _tabla(ws, fila, ["Información", "Detalle"], info, None)
    for r in range(fila, fila + len(info) + 1):  # el detalle ocupa las columnas B a D para no ensanchar «Valor»
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
    ws.column_dimensions["D"].width = 45
    ws.freeze_panes = None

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

    for hoja in wb.worksheets:
        hoja.sheet_view.showGridLines = False
        hoja.page_setup.orientation = "landscape"
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()


def libro_lluvia(cuenca, origen, maximos, gumbel, p24, eq, tabla_idf, sim=None, parametros_sim=None, referencias=()):
    """.xlsx con hojas: Curva IDF, Máximos anuales, Gumbel, Simulación (si hay) y Métodos."""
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

    if maximos:
        ws = wb.create_sheet("Máximos anuales")
        fila = _titulo(ws, "Serie de máximos anuales de lluvia diaria", origen)
        _tabla(ws, fila, ["Año", "Fecha del máximo", "Lluvia máxima diaria (mm)", "Días con dato"],
               [[m["anio"], m.get("fecha", "—"), m["mm"], m.get("dias", "—")] for m in maximos], [10, 18, 24, 14],
               {3: "0.00"})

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
        _tabla(ws, fila, ["Tiempo (h)", "Tiempo (min)", "Lluvia del intervalo (mm)", "Lluvia efectiva (mm)",
                          "Caudal (m³/s)"], filas, [12, 12, 22, 20, 16], {1: "0.000", 3: "0.00", 4: "0.00", 5: "0.000"},
               f"La lluvia de cada fila es la caída en el intervalo que termina en ese tiempo (Δt = {dt * 60:g} min).")

    ws = wb.create_sheet("Métodos y fuentes")
    fila = _titulo(ws, "Métodos y referencias")
    _tabla(ws, fila, ["Referencia"], [[r] for r in referencias], [140])
    for hoja in wb.worksheets:
        hoja.sheet_view.showGridLines = False
        hoja.page_setup.orientation = "landscape"
        hoja.page_setup.fitToWidth, hoja.page_setup.fitToHeight = 1, 0
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
"""Exportación de la morfometría a un libro de Excel ordenado y fácil de leer."""
import datetime
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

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


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else (v if v is not None else "—")


def libro_morfometria(cuenca, params, indices, res=None, red=None):
    """Devuelve los bytes de un .xlsx con hojas: Resumen, Parámetros, Índices, Curva hipsométrica,
    Red de drenaje y Verificación QGIS (las tres últimas solo si hay datos)."""
    wb = Workbook()
    nombre = cuenca["nombre"]
    hoy = datetime.date.today().isoformat()
    por_nombre = {f["Índice"]: f for f in indices}

    # 1. Resumen
    ws = wb.active
    ws.title = "Resumen"
    fila = _titulo(ws, f"Morfometría — {nombre}", f'{cuenca["municipio"]}, {cuenca["departamento"]} '
                                                  f'({cuenca["pais"]}). Generado por GeoCuenca el {hoy}.')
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
    fila = _tabla(ws, fila, ["Dato principal", "Valor", "Unidad"], [(a, _num(b), c) for a, b, c in datos],
                  [38, 16, 14], {2: "#,##0.00##"})
    info = [("Punto de cierre (lat, lon)", f'{res["cierre_ajustado"][0]:.5f}, {res["cierre_ajustado"][1]:.5f}' if res else "—"),
            ("Modelo de elevación", f'Copernicus DEM GLO-30 (≈{res["resolucion_m"]:.0f} m)' if res else "—"),
            ("Umbral de la red de drenaje", f'{red["umbral_km2"]:g} km²' if red else "—"),
            ("Hojas de este libro", "Parámetros, Índices, Curva hipsométrica, Red de drenaje y Verificación QGIS")]
    _tabla(ws, fila, ["Información", "Detalle"], info, None)
    for r in range(fila, fila + len(info) + 1):  # el detalle ocupa las columnas B a D para no ensanchar «Valor»
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
    ws.column_dimensions["D"].width = 45
    ws.freeze_panes = None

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

    for hoja in wb.worksheets:
        hoja.sheet_view.showGridLines = False
        hoja.page_setup.orientation = "landscape"
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()

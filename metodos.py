"""
metodos.py
----------
Métodos con los que trabaja GeoCuenca, escritos UNA vez y verificados contra el código (delineacion.py, calculos.py,
hidrologia.py, variabilidad.py, clima_nasa.py). Los usan la página (secciones Red de drenaje y Fuentes), el Excel
(hoja «Métodos y fuentes») y el informe en Word, para que digan lo mismo.

Cada método: (paso, método, cómo se aplica en GeoCuenca, referencia, dónde está en el código).
"""

# ---------------------------------------------------------------
# Red de drenaje (método principal)
# ---------------------------------------------------------------
METODOS_RED = [
    ("1. Modelo de elevación", "Copernicus DEM GLO-30",
     "Celdas de 1 segundo de arco (≈30 m). Solo en cuencas buscadas muy grandes (más de 4 millones de celdas en la "
     "ventana) se lee promediando bloques de 2×2 hasta 6×6 celdas (≈60–180 m); la página lo avisa.",
     "ESA (2021). Copernicus DEM GLO-30. https://doi.org/10.5270/ESA-c5d3d65",
     "delineacion.descargar_ventana"),
    ("2. Corrección hidrológica", "Relleno de depresiones Priority-Flood + ε",
     "Se rellenan los sumideros del DEM subiendo cada celda encerrada apenas por encima de su vecina (ε), para que "
     "toda celda tenga salida y el flujo no se corte.",
     "Barnes, R., Lehman, C. y Mulla, D. (2014). Priority-flood: An optimal depression-filling and watershed-labeling "
     "algorithm for digital elevation models. Computers & Geosciences, 62, 117–127.",
     "delineacion.rellenar_depresiones"),
    ("3. Dirección de flujo", "D8 (ocho direcciones)",
     "Cada celda drena a la vecina, de sus 8, con mayor pendiente de descenso: (z − z vecina) / distancia. La "
     "distancia usa el ancho real de la celda en cada latitud (Δlon · 111,32 km · cos φ) y la diagonal.",
     "O'Callaghan, J. F. y Mark, D. M. (1984). The extraction of drainage networks from digital elevation data. "
     "Computer Vision, Graphics, and Image Processing, 28(3), 323–344.",
     "delineacion.direccion_d8"),
    ("4. Acumulación de flujo", "Área drenada por celda",
     "Se recorre el DEM de la cota más alta a la más baja sumando a cada celda las que drenan hacia ella; el área "
     "drenada es la suma de las áreas reales de esas celdas (km²).",
     "Jenson, S. K. y Domingue, J. O. (1988). Extracting topographic structure from digital elevation data for "
     "geographic information system analysis. Photogrammetric Engineering and Remote Sensing, 54(11), 1593–1600.",
     "delineacion.acumulacion"),
    ("5. Inicio de los cauces", "Umbral constante de área de acumulación",
     "Es cauce toda celda de la cuenca con área drenada ≥ umbral. El umbral se elige en la sección Red de drenaje "
     "(0,05; 0,1; 0,25; 0,5 o 1 km²) y es el mismo que se usa en la morfometría, los mapas, el Excel y el Word.",
     "O'Callaghan y Mark (1984); Tarboton, D. G., Bras, R. L. y Rodríguez-Iturbe, I. (1991). On the extraction of "
     "channel networks from digital elevation data. Hydrological Processes, 5(1), 81–100.",
     "delineacion.red_strahler"),
    ("6. Jerarquía de la red", "Orden de Strahler",
     "Los cauces sin afluentes son de orden 1; dos cauces de orden u forman uno de orden u+1; si se unen órdenes "
     "distintos, sigue el mayor. El orden de la cuenca es el del cauce en el punto de cierre.",
     "Strahler, A. N. (1957). Quantitative analysis of watershed geomorphology. Transactions, American Geophysical "
     "Union, 38(6), 913–920.",
     "delineacion.red_strahler"),
    ("7. Conteo y longitud de cauces", "Tramos por orden",
     "Nu = número de tramos de orden u (un tramo empieza donde no le llega un afluente de su mismo orden). Las "
     "longitudes son la suma de los pasos D8 entre centros de celda (lado o diagonal). En el dibujo del mapa el "
     "trazado se simplifica (1 de cada 2 celdas), pero las longitudes se miden con todas.",
     "Strahler (1957); Horton, R. E. (1945). Erosional development of streams and their drainage basins. "
     "GSA Bulletin, 56(3), 275–370.",
     "delineacion.red_strahler"),
    ("8. Leyes de Horton", "Relación de bifurcación y de longitudes",
     "Rb = Nu / Nu+1 para cada par de órdenes; Rb medio = promedio aritmético de esos valores. RL = L̄u+1 / L̄u "
     "(longitudes medias).",
     "Horton (1945); Strahler (1957).",
     "delineacion.red_strahler; calculos.relacion_bifurcacion"),
    ("9. Índices de la red", "Densidad de drenaje, frecuencia y flujo superficial",
     "Dd = longitud total de cauces / área; Fs = número de cauces / área; Lo = 1 / (2·Dd). Dependen del umbral.",
     "Horton, R. E. (1932). Drainage-basin characteristics. Trans. AGU, 13, 350–361; Horton (1945).",
     "calculos.densidad_drenaje, frecuencia_cauces, longitud_flujo_superficial"),
    ("10. Cauce principal", "Camino de flujo más largo",
     "Recorrido D8 más largo desde la divisoria hasta el punto de cierre. No depende del umbral.",
     "Práctica estándar de los SIG (p. ej., Longest Flow Path de ArcGIS/QGIS) sobre la dirección D8.",
     "delineacion.delimitar_desde_dem"),
]

# ---------------------------------------------------------------
# Delimitación, morfometría e hipsometría
# ---------------------------------------------------------------
METODOS_CUENCA = [
    ("Punto de cierre", "Ajuste al cauce (snap)",
     "El punto se mueve a la celda de mayor acumulación dentro de un radio; en Arboledas y Onzaga, a la celda cuya "
     "área drenada más se parece al área delimitada por el equipo en QGIS.", "—", "delineacion.delimitar_desde_dem"),
    ("Cuenca", "Celdas que drenan al cierre",
     "Todas las celdas cuyo camino D8 llega al punto de cierre. Si la cuenca toca el borde de la ventana, la "
     "ventana se agranda y se repite. En las cuencas buscadas, la ventana se dimensiona con la cuenca de Global "
     "Watersheds (MERIT-Hydro) y el resultado se compara con ella (índice de Jaccard = intersección / unión).",
     "Heberger, M. (2022). Global Watersheds. https://mghydro.com/watersheds; Yamazaki, D. et al. (2019). "
     "MERIT Hydro. Water Resources Research, 55, 5053–5073.", "delineacion.delimitar, comparar_con_referencia"),
    ("Área y perímetro", "Suma de celdas y trazado del borde",
     "Área = suma de las áreas reales de las celdas. Perímetro = longitud del borde trazado (vecindad de Moore) por "
     "los centros de las celdas del límite.", "—", "delineacion.perimetro_contorno"),
    ("Longitud axial", "Distancia recta máxima",
     "Distancia en línea recta del punto de cierre a la celda más alejada de la cuenca.", "—",
     "delineacion.delimitar_desde_dem"),
    ("Pendiente media de la cuenca", "Diferencias centrales",
     "Promedio, sobre todas las celdas de la cuenca, de la pendiente calculada con diferencias centrales del DEM.",
     "—", "delineacion.delimitar_desde_dem"),
    ("Índices de forma, relieve y tiempo de concentración", "Fórmulas clásicas",
     "Kc (Gravelius), Kf (Horton), Re (Schumm), Rc (Miller), rectángulo equivalente, ΔH, Rr (Schumm), pendiente del "
     "cauce, Tc de Kirpich, Témez y Giandotti. Cada índice muestra en la página su fórmula y su referencia.",
     "Ver la columna «Referencia» de la tabla de índices.", "calculos.py"),
    ("Curva e integral hipsométrica", "Área–altitud ponderada",
     "Fracción del área por encima de cada altura relativa, ponderada por el área real de cada celda. Integral "
     "hipsométrica = (H media − H mín) / (H máx − H mín).",
     "Strahler, A. N. (1952). Hypsometric (area-altitude) analysis of erosional topography. GSA Bulletin, 63, "
     "1117–1142; Pike, R. J. y Wilson, S. E. (1971). Elevation-relief ratio, hypsometric integral, and geomorphic "
     "area-altitude analysis. GSA Bulletin, 82(4), 1079–1084.", "delineacion.delimitar_desde_dem"),
]

# ---------------------------------------------------------------
# Clima, variabilidad y lluvia
# ---------------------------------------------------------------
METODOS_CLIMA = [
    ("Clima medio mensual", "Climatología de NASA POWER",
     "Radiación (ALLSKY_SFC_SW_DWN), temperatura (T2M) y precipitación (PRECTOTCORR, MERRA-2) en el punto de cierre; "
     "resolución ≈0,5°: representa la región.", "NASA POWER Project. https://power.larc.nasa.gov", "clima_nasa.py"),
    ("Variabilidad climática", "Series anuales, normal 1991–2020 y tendencia",
     "Precipitación de GPM IMERG (0,1°) promediada en la cuenca; temperatura y radiación de NASA POWER. Tendencia "
     "con la pendiente de Sen y la prueba de Mann-Kendall (5 %); años El Niño / La Niña con el ONI de la NOAA.",
     "Sen (1968); Mann (1945); Kendall (1975); OMM (2017); NOAA CPC (ONI).", "variabilidad.py"),
    ("Curvas IDF y simulación", "Gumbel, Dyck-Peschke, bloques alternos y NRCS",
     "Máximos anuales de lluvia diaria IMERG × 1,13 (Weiss, 1964); ajuste de Gumbel por momentos y prueba de "
     "Kolmogorov-Smirnov; P_D = P_24h·(D/1440)^0,25; i = K·T^m / D^n; tormenta por bloques alternos; número de curva "
     "e hidrograma unitario adimensional del NRCS.",
     "Chow, Maidment y Mays (1988); USDA-NRCS (1986, TR-55); NRCS NEH-630 cap. 16.", "hidrologia.py"),
]

# ---------------------------------------------------------------
# Datos que usa la página
# ---------------------------------------------------------------
FUENTES_DATOS = [
    ("Copernicus DEM GLO-30 (ESA / UE)", "Elevación: delimitación, morfometría, red de drenaje y mapas",
     "Licencia libre; citar © DLR e.V. y © Airbus, programa Copernicus"),
    ("Global Watersheds / MERIT-Hydro", "Cuenca de referencia para comparar las cuencas buscadas",
     "Uso académico; citar a Heberger (2022) y Yamazaki et al. (2019)"),
    ("NASA POWER", "Clima medio mensual; temperatura y radiación anuales", "Libre; citar a NASA POWER Project"),
    ("Sentinel-2 cloudless 2020 (EOX, s2maps.eu)", "Imagen satelital sobre el relieve en la simulación 3D",
     "CC BY-NC-SA 4.0; citar a EOX IT Services GmbH y Copernicus Sentinel"),
    ("NASA GPM IMERG", "Lluvia diaria: variabilidad, curvas IDF y simulación", "Libre; citar a NASA GPM IMERG"),
    ("NOAA CPC — ONI", "Años El Niño y La Niña", "Dominio público; citar a la NOAA CPC"),
    ("DANE — DIVIPOLA y MGN 2025", "Buscador de municipios y centros poblados; zonas urbanas y manzanas",
     "Datos abiertos; citar al DANE"),
    ("OpenStreetMap (Nominatim, Photon, API)", "Buscador de ríos y lugares; desembocadura de los ríos",
     "ODbL; © colaboradores de OpenStreetMap"),
    ("IDEAM Corine Land Cover 2024; IGAC suelos; ESA WorldCover; ISRIC SoilGrids",
     "Coberturas y suelos para el número de curva", "Según cada entidad (WorldCover y SoilGrids: CC BY 4.0)"),
    ("EOT de Onzaga, Minambiente (Santurbán), POMCA río Zulia, Gobernación de Norte de Santander",
     "Datos oficiales y documentales de Arboledas y Onzaga", "Documentos públicos; citar"),
]


def referencias():
    """Referencias de los métodos, sin repetir."""
    vistas = []
    for grupo in (METODOS_RED, METODOS_CUENCA, METODOS_CLIMA):
        for m in grupo:
            for r in [m[3]]:
                if r and r != "—" and r not in vistas and len(r) > 45 and not r.startswith(("Ver ", "Práctica")):
                    vistas.append(r)
    return vistas

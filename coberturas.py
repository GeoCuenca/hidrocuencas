"""
coberturas.py
-------------
Número de curva (CN) automático para cualquier cuenca, a partir de fuentes oficiales y públicas.

En Colombia:
  - Coberturas de la tierra: IDEAM, Mapa nacional de coberturas de la tierra, metodología Corine Land Cover
    adaptada para Colombia, escala 1:100.000, periodo 2024 (servicio Estado_Cobertura_Tierra, capa 10).
  - Suelos: IGAC, Propiedades físicas de los suelos, grupos texturales (estudios generales de suelos de los
    32 departamentos, escala 1:100.000).
Fuera de Colombia, o si un servicio colombiano no responde:
  - Coberturas: ESA WorldCover 10 m v200 (2021).
  - Suelos: ISRIC SoilGrids 250 m (arena y arcilla de 0 a 30 cm).

Cómo se calcula:
  1. Se dibujan los polígonos (o el ráster) sobre una malla que cubre la cuenca delimitada y se toma solo la parte
     dentro de la cuenca.
  2. Cada cobertura se lleva a la cobertura equivalente de la tabla del TR-55 (USDA-NRCS, 1986). Esa
     equivalencia la propone GeoCuenca y se muestra completa para que el usuario la revise y la cambie.
  3. Cada textura se lleva al grupo hidrológico de suelo según el TR-55, apéndice A: A = arenosa, arenosa franca
     y franco arenosa; B = franca, franco limosa (y limosa); C = franco arcillo arenosa; D = franco arcillosa,
     franco arcillo limosa, arcillo arenosa, arcillo limosa y arcillosa.
     En Colombia, además, la parte de cada unidad de suelo del IGAC que es poco profunda (subgrupos «Lithic»:
     roca a menos de 50 cm, Soil Taxonomy), mal drenada (grandes grupos «aqu-») o afloramiento rocoso se lleva al
     grupo D, porque el NRCS (NEH-630, cap. 7) solo admite los grupos A, B y C cuando la capa impermeable está a
     más de 50 cm y el nivel freático a más de 60 cm.
  4. CN de la cuenca = promedio de los CN de cada celda ponderado por área (CN compuesto, TR-55).
"""

import math

import numpy as np
import requests

URL_IDEAM = ("https://visualizador.ideam.gov.co/gisserver/rest/services/Estado_Cobertura_Tierra/MapServer/10/query")
URL_IGAC = ("https://mapas.igac.gov.co/server/rest/services/agrologia/"
            "propiedadesfisicasgrupostexturalesterritorionacional/MapServer/0/query")
URL_WORLDCOVER = ("https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                  "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif")
URL_SOILGRIDS = ("https://maps.isric.org/mapserv?map=/map/{prop}.map&SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage"
                 "&COVERAGEID={prop}_{prof}_mean&FORMAT=image/tiff&SUBSET=long({w},{e})&SUBSET=lat({s},{n})"
                 "&SUBSETTINGCRS=http://www.opengis.net/def/crs/EPSG/0/4326"
                 "&OUTPUTCRS=http://www.opengis.net/def/crs/EPSG/0/4326")

FUENTES = {
    "ideam": ("IDEAM — Mapa nacional de coberturas de la tierra, Corine Land Cover adaptada para Colombia, "
              "escala 1:100.000, periodo 2024", "https://visualizador.ideam.gov.co/gisserver/rest/services/"
              "Estado_Cobertura_Tierra/MapServer/10"),
    "igac": ("IGAC — Propiedades físicas de los suelos: grupos texturales, a partir de los estudios generales de "
             "suelos de los 32 departamentos (escala 1:100.000)", "https://mapas.igac.gov.co/server/rest/services/"
             "agrologia/propiedadesfisicasgrupostexturalesterritorionacional/MapServer/0"),
    "worldcover": ("ESA WorldCover 10 m v200 (2021), Zanaga et al. (2022), licencia CC BY 4.0",
                   "https://esa-worldcover.org"),
    "soilgrids": ("ISRIC SoilGrids 250 m v2.0, arena y arcilla de 0 a 30 cm (Poggio et al., 2021), licencia CC BY 4.0",
                  "https://soilgrids.org"),
}

# Coberturas del TR-55 (USDA-NRCS, 1986, tablas 2-2a, 2-2b y 2-2c), CN para los grupos A, B, C y D.
# Las dos últimas filas no están en el TR-55: el agua, los humedales, la roca y la nieve se toman como superficie
# impermeable (CN 98), supuesto de GeoCuenca.
TR55 = {
    "Comercial (85 % impermeable)": (89, 92, 94, 95),
    "Industrial (72 % impermeable)": (81, 88, 91, 93),
    "Residencial denso (lotes de 1/8 acre, 65 % impermeable)": (77, 85, 90, 92),
    "Residencial (lotes de 1/4 acre, 38 % impermeable)": (61, 75, 83, 87),
    "Zonas verdes urbanas (open space, condición regular)": (49, 69, 79, 84),
    "Vías y superficies pavimentadas": (98, 98, 98, 98),
    "Suelo desnudo (barbecho)": (77, 86, 91, 94),
    "Cultivos en hileras rectas, buena condición": (67, 78, 85, 89),
    "Mosaico de pastos y cultivos (promedio de pastos regular y cultivos)": (58, 73.5, 82, 86.5),
    "Pastos, condición regular": (49, 69, 79, 84),
    "Pastos, buena condición": (39, 61, 74, 80),
    "Pradera sin pastoreo (meadow)": (30, 58, 71, 78),
    "Matorral, buena condición": (30, 48, 65, 73),
    "Matorral, condición regular": (35, 56, 70, 77),
    "Bosque y pasto combinados, condición regular": (43, 65, 76, 82),
    "Bosque, buena condición": (30, 55, 70, 77),
    "Bosque, condición regular": (36, 60, 73, 79),
    "Agua y humedales (se toman como impermeables)": (98, 98, 98, 98),
    "Roca y nieve (se toman como impermeables)": (98, 98, 98, 98),
}
GRUPOS = ("A", "B", "C", "D")

# Equivalencia leyenda Corine Land Cover (Colombia) -> cobertura del TR-55, por prefijo del código (el más largo gana)
CORINE_A_TR55 = {
    "111": "Comercial (85 % impermeable)",
    "112": "Residencial (lotes de 1/4 acre, 38 % impermeable)",
    "11": "Residencial (lotes de 1/4 acre, 38 % impermeable)",
    "121": "Industrial (72 % impermeable)",
    "122": "Vías y superficies pavimentadas",
    "12": "Industrial (72 % impermeable)",
    "13": "Suelo desnudo (barbecho)",
    "14": "Zonas verdes urbanas (open space, condición regular)",
    "21": "Cultivos en hileras rectas, buena condición",
    "221": "Cultivos en hileras rectas, buena condición",
    "22": "Bosque y pasto combinados, condición regular",
    "231": "Pastos, condición regular",
    "232": "Bosque y pasto combinados, condición regular",
    "233": "Pastos, buena condición",
    "23": "Pastos, condición regular",
    "241": "Cultivos en hileras rectas, buena condición",
    "242": "Mosaico de pastos y cultivos (promedio de pastos regular y cultivos)",
    "24": "Bosque y pasto combinados, condición regular",
    "311": "Bosque, buena condición",
    "314": "Bosque, buena condición",
    "312": "Bosque, condición regular",
    "315": "Bosque, condición regular",
    "313": "Bosque y pasto combinados, condición regular",
    "31": "Bosque, condición regular",
    "321": "Pradera sin pastoreo (meadow)",
    "3221": "Matorral, buena condición",
    "3222": "Matorral, condición regular",
    "322": "Matorral, buena condición",
    "323": "Matorral, condición regular",
    "32": "Matorral, condición regular",
    "332": "Roca y nieve (se toman como impermeables)",
    "335": "Roca y nieve (se toman como impermeables)",
    "33": "Suelo desnudo (barbecho)",
    "4": "Agua y humedales (se toman como impermeables)",
    "5": "Agua y humedales (se toman como impermeables)",
}

WORLDCOVER = {
    10: ("Cobertura arbórea", "Bosque, condición regular"),
    20: ("Arbustal", "Matorral, condición regular"),
    30: ("Pastizal", "Pastos, condición regular"),
    40: ("Cultivos", "Cultivos en hileras rectas, buena condición"),
    50: ("Áreas construidas", "Residencial denso (lotes de 1/8 acre, 65 % impermeable)"),
    60: ("Suelo desnudo o vegetación escasa", "Suelo desnudo (barbecho)"),
    70: ("Nieve y hielo", "Roca y nieve (se toman como impermeables)"),
    80: ("Cuerpos de agua", "Agua y humedales (se toman como impermeables)"),
    90: ("Humedal herbáceo", "Agua y humedales (se toman como impermeables)"),
    95: ("Manglar", "Bosque, buena condición"),
    100: ("Musgos y líquenes", "Pradera sin pastoreo (meadow)"),
}

# Grupos texturales del IGAC -> grupo hidrológico (TR-55, apéndice A; agrupación de texturas de la FAO:
# gruesa = arenosa, arenosa franca, franco arenosa; media = franca, franco limosa, limosa; fina y muy fina = arcillosas)
IGAC_A_GRUPO = {
    "Suelos de textura gruesa": "A",
    "Suelos de textura media": "B",
    "Suelos de textura fina": "D",
    "Suelos de textura muy fina": "D",
    "Misceláneo Erosionado": "D",
    "Rocas": "D",
    "Afloramientos rocosos": "D",
}

TEXTURA_A_GRUPO = {
    "Arenosa": "A", "Arenosa franca": "A", "Franco arenosa": "A",
    "Franca": "B", "Franco limosa": "B", "Limosa": "B",
    "Franco arcillo arenosa": "C",
    "Franco arcillosa": "D", "Franco arcillo limosa": "D", "Arcillo arenosa": "D", "Arcillo limosa": "D",
    "Arcillosa": "D",
}


# ---------------------------------------------------------------
# Malla de la cuenca
# ---------------------------------------------------------------
def malla_cuenca(red, lado_max=500):
    """Malla regular sobre la cuenca, con el número de celdas del DEM de la cuenca que cae en cada celda."""
    cel, cols = red["celdas"], red["cols"]
    r, c = cel // cols, cel % cols
    r0, r1, c0, c1 = int(r.min()), int(r.max()), int(c.min()), int(c.max())
    f = max(1, math.ceil(max(r1 - r0 + 1, c1 - c0 + 1) / lado_max))
    ny, nx = (r1 - r0) // f + 1, (c1 - c0) // f + 1
    peso = np.zeros((ny, nx))
    np.add.at(peso, ((r - r0) // f, (c - c0) // f), 1.0)
    oeste = red["lon_oeste"] + c0 * red["res_lon"]
    norte = red["lat_norte"] - r0 * red["res_lat"]
    dx, dy = f * red["res_lon"], f * red["res_lat"]
    lon = oeste + (np.arange(nx) + 0.5) * dx
    lat = norte - (np.arange(ny) + 0.5) * dy
    caja = (oeste, norte - ny * dy, oeste + nx * dx, norte)  # oeste, sur, este, norte
    return {"peso": peso, "lon": lon, "lat": lat, "caja": caja}


def _anillos(geom):
    if geom["type"] == "Polygon":
        return list(geom["coordinates"])
    if geom["type"] == "MultiPolygon":
        return [anillo for poligono in geom["coordinates"] for anillo in poligono]
    return []


def rasterizar(features, campo_valor, malla):
    """Rellena la malla con el índice de cada polígono (regla par-impar por filas; agujeros incluidos).
    Devuelve una matriz de índices (-1 = sin polígono)."""
    lon, lat = malla["lon"], malla["lat"]
    salida = np.full((lat.size, lon.size), -1, dtype=np.int32)
    for k, ft in enumerate(features):
        geom = ft.get("geometry")
        if not geom:
            continue
        aristas = []
        for anillo in _anillos(geom):
            a = np.asarray(anillo, dtype=float)
            if len(a) < 3:
                continue
            b = np.roll(a, -1, axis=0)
            aristas.append(np.hstack([a[:, :2], b[:, :2]]))
        if not aristas:
            continue
        e = np.vstack(aristas)  # x1, y1, x2, y2
        ymin, ymax = e[:, [1, 3]].min(), e[:, [1, 3]].max()
        filas = np.nonzero((lat >= ymin) & (lat <= ymax))[0]
        for i in filas:
            y = lat[i]
            m = (e[:, 1] > y) != (e[:, 3] > y)
            if not m.any():
                continue
            x1, y1, x2, y2 = e[m].T
            xs = np.sort(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            for j in range(0, len(xs) - 1, 2):
                dentro = (lon >= xs[j]) & (lon < xs[j + 1])
                salida[i, dentro] = k
    return salida


def _consulta_arcgis(url, campos, caja):
    o, s, e, n = caja
    params = {"geometry": f"{o},{s},{e},{n}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
              "spatialRel": "esriSpatialRelIntersects", "outFields": campos, "returnGeometry": "true",
              "outSR": 4326, "geometryPrecision": 6, "f": "geojson"}
    r = requests.get(url, params=params, timeout=60)
    r.raise_for_status()
    datos = r.json()
    if "error" in datos:
        raise RuntimeError(datos["error"].get("message", "error del servicio"))
    return datos.get("features", [])


# ---------------------------------------------------------------
# Coberturas
# ---------------------------------------------------------------
def tr55_de_corine(codigo):
    s = str(codigo)
    for n in range(len(s), 0, -1):
        if s[:n] in CORINE_A_TR55:
            return CORINE_A_TR55[s[:n]]
    return None


def coberturas_ideam(malla):
    feats = _consulta_arcgis(URL_IDEAM, "codigo,leyenda", malla["caja"])
    if not feats:
        return None
    idx = rasterizar(feats, "leyenda", malla)
    etiquetas = np.array([f["properties"].get("leyenda") or str(f["properties"].get("codigo")) for f in feats] + [""])
    codigos = [f["properties"].get("codigo") for f in feats]
    tr55 = np.array([tr55_de_corine(c) or "" for c in codigos] + [""], dtype=object)
    return etiquetas[idx], tr55[idx]


def _tile_worldcover(lat, lon):
    la, lo = int(math.floor(lat / 3) * 3), int(math.floor(lon / 3) * 3)
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"


def coberturas_worldcover(malla):
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds
    lon, lat = malla["lon"], malla["lat"]
    clase = np.zeros((lat.size, lon.size), dtype=np.int16)
    dx, dy = lon[1] - lon[0] if lon.size > 1 else 0.001, lat[0] - lat[1] if lat.size > 1 else 0.001
    tiles = {_tile_worldcover(a, b) for a in (lat.min(), lat.max()) for b in (lon.min(), lon.max())}
    for t in tiles:
        la0 = (1 if t[0] == "N" else -1) * int(t[1:3])
        lo0 = (1 if t[3] == "E" else -1) * int(t[4:7])
        cs = np.nonzero((lon >= lo0) & (lon < lo0 + 3))[0]
        rs = np.nonzero((lat >= la0) & (lat < la0 + 3))[0]
        if cs.size == 0 or rs.size == 0:
            continue
        with rasterio.open(URL_WORLDCOVER.format(tile=t)) as src:
            ventana = from_bounds(lon[cs[0]] - dx / 2, lat[rs[-1]] - dy / 2, lon[cs[-1]] + dx / 2, lat[rs[0]] + dy / 2,
                                  src.transform)
            datos = src.read(1, window=ventana, out_shape=(rs.size, cs.size), resampling=Resampling.nearest)
        clase[rs[0]:rs[-1] + 1, cs[0]:cs[-1] + 1] = datos
    etiquetas = np.vectorize(lambda v: WORLDCOVER.get(int(v), ("", ""))[0], otypes=[object])(clase)
    tr55 = np.vectorize(lambda v: WORLDCOVER.get(int(v), ("", ""))[1], otypes=[object])(clase)
    return etiquetas, tr55


# ---------------------------------------------------------------
# Suelos
# ---------------------------------------------------------------
def fraccion_grupo_d(subgrupos, porcentajes):
    """Fracción de una unidad de suelo del IGAC que va al grupo D por ser poco profunda (subgrupo «Lithic»),
    mal drenada (gran grupo con «aqu») o afloramiento rocoso. Usa los porcentajes de la composición."""
    nombres = [n.strip() for n in str(subgrupos or "").split(",") if n.strip()]
    valores = []
    for v in str(porcentajes or "").replace(";", ",").split(","):
        try:
            valores.append(float(v))
        except ValueError:
            pass
    pares = list(zip(nombres, valores))
    total = sum(p for _, p in pares)
    if not pares or total <= 0:
        return 0.0
    def es_d(nombre):
        partes = nombre.split()
        gran_grupo = partes[-1].lower() if partes else ""
        return "lithic" in nombre.lower() or "aqu" in gran_grupo or "aflor" in nombre.lower() or "rocos" in nombre.lower()
    return sum(p for n, p in pares if es_d(n)) / total


def suelos_igac(malla):
    feats = _consulta_arcgis(URL_IGAC, "Grupos_Tex,UCSuelo,SUBGRUPO,PORCENTAJE", malla["caja"])
    if not feats:
        return None
    idx = rasterizar(feats, "Grupos_Tex", malla)
    etiquetas = np.array([f["properties"].get("Grupos_Tex") or "Sin información" for f in feats] + [""], dtype=object)
    fd = np.array([fraccion_grupo_d(f["properties"].get("SUBGRUPO"), f["properties"].get("PORCENTAJE"))
                   for f in feats] + [0.0])
    et = etiquetas[idx]
    grupo = np.vectorize(lambda v: IGAC_A_GRUPO.get(v, ""), otypes=[object])(et)
    return et, grupo, fd[idx]


def clase_textural(arena, arcilla):
    """Clase textural USDA a partir de % de arena y arcilla (triángulo textural)."""
    limo = 100 - arena - arcilla
    condiciones = [
        limo + 1.5 * arcilla < 15,
        limo + 2 * arcilla < 30,
        ((arcilla >= 7) & (arcilla < 20) & (arena > 52)) | ((arcilla < 7) & (limo < 50)),
        (arcilla >= 7) & (arcilla < 27) & (limo >= 28) & (limo < 50) & (arena <= 52),
        ((limo >= 50) & (arcilla >= 12) & (arcilla < 27)) | ((limo >= 50) & (limo < 80) & (arcilla < 12)),
        (limo >= 80) & (arcilla < 12),
        (arcilla >= 20) & (arcilla < 35) & (limo < 28) & (arena > 45),
        (arcilla >= 27) & (arcilla < 40) & (arena > 20) & (arena <= 45),
        (arcilla >= 27) & (arcilla < 40) & (arena <= 20),
        (arcilla >= 35) & (arena > 45),
        (arcilla >= 40) & (limo >= 40),
    ]
    nombres = ["Arenosa", "Arenosa franca", "Franco arenosa", "Franca", "Franco limosa", "Limosa",
               "Franco arcillo arenosa", "Franco arcillosa", "Franco arcillo limosa", "Arcillo arenosa", "Arcillo limosa"]
    return np.select(condiciones, nombres, default="Arcillosa").astype(object)


def suelos_soilgrids(malla):
    from rasterio.io import MemoryFile
    o, s, e, n = malla["caja"]
    lon, lat = malla["lon"], malla["lat"]
    capas = {}
    for prop in ("sand", "clay"):
        total, peso = None, 0
        for prof, espesor in (("0-5cm", 5), ("5-15cm", 10), ("15-30cm", 15)):
            r = requests.get(URL_SOILGRIDS.format(prop=prop, prof=prof, w=o, e=e, s=s, n=n), timeout=90)
            r.raise_for_status()
            with MemoryFile(r.content) as mf, mf.open() as src:
                datos = src.read(1).astype(float)
                t = src.transform
                xx, yy = np.meshgrid(lon, lat)
                columnas = np.clip(np.floor((xx - t.c) / t.a).astype(int), 0, datos.shape[1] - 1)
                filas = np.clip(np.floor((yy - t.f) / t.e).astype(int), 0, datos.shape[0] - 1)
                v = datos[filas, columnas]
            v[v <= 0] = np.nan
            total = v * espesor if total is None else total + v * espesor
            peso += espesor
        capas[prop] = total / peso / 10.0  # g/kg -> %
    validos = ~np.isnan(capas["sand"]) & ~np.isnan(capas["clay"])
    clase = np.full(capas["sand"].shape, "", dtype=object)
    clase[validos] = clase_textural(capas["sand"][validos], capas["clay"][validos])
    grupo = np.vectorize(lambda v: TEXTURA_A_GRUPO.get(v, ""), otypes=[object])(clase)
    return clase, grupo, np.zeros(clase.shape)


# ---------------------------------------------------------------
# CN de la cuenca
# ---------------------------------------------------------------
def cn_cuenca(red, en_colombia=True):
    """Calcula el CN compuesto (condición II) de la cuenca. Devuelve un diccionario con el CN, las tablas de
    coberturas y suelos (porcentaje de área) y las fuentes usadas."""
    malla = malla_cuenca(red)
    peso = malla["peso"]
    avisos, fuentes = [], []

    # Los dos servicios oficiales (coberturas del IDEAM y suelos del IGAC) se consultan al mismo tiempo: cada uno
    # tarda varios segundos en responder y no dependen uno del otro
    fut_cob = fut_sue = None
    if en_colombia:
        from concurrent.futures import ThreadPoolExecutor
        grupo_hilos = ThreadPoolExecutor(max_workers=2)
        fut_cob = grupo_hilos.submit(coberturas_ideam, malla)
        fut_sue = grupo_hilos.submit(suelos_igac, malla)
        grupo_hilos.shutdown(wait=False)

    cob = None
    if en_colombia:
        try:
            cob = fut_cob.result()
            if cob is not None:
                fuentes.append("ideam")
        except Exception as ex:
            avisos.append(f"El servicio de coberturas del IDEAM no respondió ({ex}); se usó ESA WorldCover.")
    if cob is None:
        cob = coberturas_worldcover(malla)
        fuentes.append("worldcover")
    et_cob, tr55 = cob

    sue = None
    if en_colombia:
        try:
            sue = fut_sue.result()
            if sue is not None:
                fuentes.append("igac")
        except Exception as ex:
            avisos.append(f"El servicio de suelos del IGAC no respondió ({ex}); se usó SoilGrids.")
    if sue is None:
        sue = suelos_soilgrids(malla)
        fuentes.append("soilgrids")
    et_sue, grupo, frac_d = sue

    dentro = peso > 0
    # Grupo de suelo para celdas sin textura (zonas urbanas, agua, sin información): el grupo predominante
    con_grupo = dentro & (grupo != "")
    if not con_grupo.any():
        raise RuntimeError("No se encontró información de suelos dentro de la cuenca.")
    areas_textura = {g: float(peso[con_grupo & (grupo == g)].sum()) for g in GRUPOS}
    predominante = max(areas_textura, key=areas_textura.get)
    grupo_usado = np.where(grupo == "", predominante, grupo)
    frac_d = np.where(grupo == "", 0.0, frac_d)
    # reparto final de grupos: la fracción poco profunda o mal drenada pasa a D
    areas_grupo = {g: float((peso * con_grupo * (grupo == g) * (1 - frac_d)).sum()) for g in GRUPOS}
    areas_grupo["D"] += float((peso * con_grupo * frac_d).sum())

    con_cob = dentro & (tr55 != "")
    sin_cob = float(peso[dentro & (tr55 == "")].sum())
    cn_celda = np.zeros(peso.shape)
    for clase_tr55, valores in TR55.items():
        for k, g in enumerate(GRUPOS):
            m = con_cob & (tr55 == clase_tr55) & (grupo_usado == g)
            cn_celda[m] = (1 - frac_d[m]) * valores[k] + frac_d[m] * valores[3]
    w = peso * con_cob
    if w.sum() <= 0:
        raise RuntimeError("No se encontró información de coberturas dentro de la cuenca.")
    cn = float((cn_celda * w).sum() / w.sum())
    total = float(peso[dentro].sum())

    # equivalencia TR-55 de cada cobertura y CN medio de esa cobertura en la cuenca
    t_cob = []
    for v in np.unique(et_cob[dentro]):
        m = dentro & (et_cob == v)
        a = float(peso[m].sum())
        eq = tr55[m][0] if m.any() else ""
        cn_v = float((cn_celda[m] * peso[m]).sum() / a) if eq else None
        t_cob.append((v or "Sin información", a / total * 100, eq or "Sin equivalencia (no entra en el CN)", cn_v))
    t_cob.sort(key=lambda x: -x[1])
    t_sue = []
    for v in np.unique(et_sue[dentro]):
        m = dentro & (et_sue == v)
        g = grupo[m][0] if m.any() else ""
        a = float(peso[m].sum())
        fd_v = float((frac_d[m] * peso[m]).sum() / a * 100) if a else 0.0
        t_sue.append((v or "Sin información", a / total * 100,
                      g or f"{predominante} (se asigna el grupo predominante)", fd_v))
    t_sue.sort(key=lambda x: -x[1])
    t_grupos = [(g, areas_grupo[g] / max(sum(areas_grupo.values()), 1e-9) * 100) for g in GRUPOS]
    if sin_cob > 0:
        avisos.append(f"El {sin_cob / total * 100:.1f} % del área no tiene cobertura con equivalencia y no entra en el CN.")
    return {"cn": cn, "coberturas": t_cob, "suelos": t_sue, "grupos": t_grupos, "predominante": predominante,
            "fuentes": [FUENTES[f] for f in fuentes], "claves_fuente": fuentes, "avisos": avisos}

"""
delineacion.py
--------------
Delimitación AUTOMÁTICA de una cuenca a partir de un punto de cierre (lat, lon),
usando el modelo digital de elevación Copernicus DEM GLO-30 (≈30 m, gratuito).

Pasos (los mismos que se hacen en QGIS/ArcGIS):
  1. Descargar el DEM alrededor del punto (solo la ventana necesaria).
  2. Rellenar depresiones  -> Priority-Flood + ε (Barnes et al., 2014).
  3. Dirección de flujo D8 -> cada celda drena a su vecina de mayor pendiente (O'Callaghan y Mark, 1984).
  4. Acumulación de flujo  -> cuántas celdas drenan a cada celda.
  5. Ajustar el punto de cierre a la celda de mayor acumulación cercana (snap).
  6. Cuenca = todas las celdas cuyo flujo llega al punto de cierre.
  7. Calcular: área, perímetro, cauce principal (camino de flujo más largo),
     longitud axial, longitud total de cauces, cotas y altitud media.

  8. Red de drenaje y orden de Strahler (función red_strahler).

Si la cuenca toca el borde de la ventana descargada, se agranda la ventana y se repite. Para las cuencas
buscadas, el tamaño de la ventana se toma de la cuenca del mismo punto en Global Watersheds (MERIT-Hydro), y el
resultado se compara con esa cuenca de referencia (función comparar_con_referencia).
"""

import heapq
import math

import numpy as np

URL_TILE = ("https://copernicus-dem-30m.s3.amazonaws.com/"
            "Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM/"
            "Copernicus_DSM_COG_10_{ns}{lat:02d}_00_{ew}{lon:03d}_00_DEM.tif")

FUENTE_DEM = ("Copernicus DEM GLO-30 (ESA / Unión Europea, programa Copernicus), "
              "accedido desde https://registry.opendata.aws/copernicus-dem")
LICENCIA_DEM = ("Licencia libre y gratuita del Copernicus DEM. "
                "© DLR e.V. 2010-2014 y © Airbus Defence and Space GmbH 2014-2018, "
                "provisto bajo COPERNICUS por la Unión Europea y la ESA")

METROS_POR_GRADO = 111_320.0
RES_NATIVA = 1 / 3600  # 1 segundo de arco: resolución del Copernicus DEM GLO-30
MAX_CELDAS = 4_000_000  # tope de celdas por ventana (memoria del servidor); por encima se remuestrea el DEM
FACTOR_MAX = 6  # remuestreo máximo (≈180 m); más grueso ya no tiene sentido para la morfometría

URL_GW = "https://mghydro.com/app/watershed_api"
FUENTE_GW = ("Global Watersheds (Heberger, M., 2022, https://mghydro.com/watersheds), modo de alta precisión "
             "sobre MERIT-Hydro (Yamazaki et al., 2019; ≈90 m)")

# Vecinos D8: (fila, columna)
VECINOS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


# ---------------------------------------------------------------
# 1. DESCARGA DEL DEM
# ---------------------------------------------------------------
def url_tile(lat_floor, lon_floor):
    return URL_TILE.format(
        ns="N" if lat_floor >= 0 else "S", lat=abs(lat_floor),
        ew="E" if lon_floor >= 0 else "W", lon=abs(lon_floor),
    )


def tiles_para(oeste, sur, este, norte):
    urls = []
    for la in range(math.floor(sur), math.floor(norte - 1e-9) + 1):
        for lo in range(math.floor(oeste), math.floor(este - 1e-9) + 1):
            urls.append(url_tile(la, lo))
    return urls


def descargar_dem(lat, lon, radio_grados):
    """Lee del servidor solo la ventana alrededor del punto (no el tile completo).
    Devuelve (dem, lat_norte, lon_oeste, res_lat, res_lon, urls)."""
    return descargar_ventana(lon - radio_grados, lat - radio_grados, lon + radio_grados, lat + radio_grados)


_VENTANAS = globals().get("_VENTANAS", {})  # sobrevive al importlib.reload de app.py


def descargar_ventana(oeste, sur, este, norte, factor=1):
    """Igual que _descargar_ventana, pero recuerda las 3 últimas ventanas leídas: la delimitación, la red de drenaje y
    la escena 3D leen la misma ventana del DEM y así no se descarga dos veces. Devuelve una copia del arreglo."""
    clave = (round(oeste, 7), round(sur, 7), round(este, 7), round(norte, 7), factor)
    if clave not in _VENTANAS:
        if len(_VENTANAS) >= 3:
            _VENTANAS.pop(next(iter(_VENTANAS)))
        _VENTANAS[clave] = _descargar_ventana(oeste, sur, este, norte, factor)
    dem, *resto = _VENTANAS[clave]
    return (dem.copy(), *resto[:-1], list(resto[-1]))


def _descargar_ventana(oeste, sur, este, norte, factor=1):
    """Lee la ventana (oeste, sur, este, norte) del Copernicus DEM. Con factor > 1 la lee a una resolución factor
    veces más gruesa, promediando las celdas de 30 m (para cuencas grandes que no caben en memoria a 30 m).
    Los tiles que no existen (mar) se omiten. Devuelve (dem, lat_norte, lon_oeste, res_lat, res_lon, urls)."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.merge import merge

    urls, fuentes = [], []
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3"):
        try:
            for u in tiles_para(oeste, sur, este, norte):
                try:
                    fuentes.append(rasterio.open("/vsicurl/" + u))
                    urls.append(u)
                except rasterio.errors.RasterioIOError:
                    continue  # tile inexistente: océano
            if not fuentes:
                raise ValueError("No hay datos del Copernicus DEM en esa zona (¿punto en el mar?).")
            opciones = {} if factor == 1 else {"res": (RES_NATIVA * factor, RES_NATIVA * factor),
                                                 "resampling": Resampling.average}
            arr, transf = merge(fuentes, bounds=(oeste, sur, este, norte), nodata=-9999, **opciones)
        finally:
            for f in fuentes:
                f.close()
    dem = arr[0].astype("float64")
    return dem, transf.f, transf.c, abs(transf.e), transf.a, urls


# ---------------------------------------------------------------
# Cuenca de referencia: Global Watersheds (MERIT-Hydro)
# ---------------------------------------------------------------
def cuenca_referencia(lat, lon, timeout=120):
    """Cuenca del mismo punto según Global Watersheds en modo de alta precisión (MERIT-Hydro, ≈90 m). Se usa para
    dimensionar la ventana del DEM y para comparar. Devuelve {area_km2, anillos [(lon, lat)…], caja, url}."""
    import requests
    params = {"lat": f"{lat:.6f}", "lng": f"{lon:.6f}", "precision": "high"}
    r = requests.get(URL_GW, params=params, timeout=timeout,
                     headers={"User-Agent": "GeoCuenca/1.1 (proyecto académico, Universidad de Pamplona)"})
    r.raise_for_status()
    f = r.json()["features"][0]
    g = f["geometry"]
    poligonos = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    anillos = [np.asarray(a, dtype=float)[:, :2] for p in poligonos for a in p if len(a) >= 4]
    if not anillos:
        raise ValueError("Global Watersheds no devolvió un polígono")
    todos = np.vstack(anillos)
    # El área viene como texto y, desde 1.000 km², con separador de miles («3,260»)
    area = float(str(f["properties"]["area_km2"]).replace(",", "").strip())
    return {"area_km2": area, "anillos": [a.tolist() for a in anillos],
            "caja": (float(todos[:, 0].min()), float(todos[:, 1].min()), float(todos[:, 0].max()),
                     float(todos[:, 1].max())),
            "url": r.url}


def rasterizar(anillos, lat_norte, lon_oeste, res_lat, res_lon, filas, cols):
    """Máscara de las celdas cuyo centro cae dentro de los anillos (regla par-impar: respeta los huecos)."""
    mascara = np.zeros((filas, cols), dtype=bool)
    x1 = np.concatenate([np.asarray(a)[:-1, 0] for a in anillos])
    y1 = np.concatenate([np.asarray(a)[:-1, 1] for a in anillos])
    x2 = np.concatenate([np.asarray(a)[1:, 0] for a in anillos])
    y2 = np.concatenate([np.asarray(a)[1:, 1] for a in anillos])
    xc = lon_oeste + (np.arange(cols) + 0.5) * res_lon
    for r in range(filas):
        y = lat_norte - (r + 0.5) * res_lat
        cruza = (y1 > y) != (y2 > y)
        if not cruza.any():
            continue
        xs = np.sort(x1[cruza] + (y - y1[cruza]) * (x2[cruza] - x1[cruza]) / (y2[cruza] - y1[cruza]))
        dentro = (np.searchsorted(xs, xc) % 2) == 1
        mascara[r] = dentro
    return mascara


def comparar_con_referencia(res, ref):
    """Compara la cuenca calculada con la de referencia sobre la misma malla: áreas y coincidencia espacial
    (intersección / unión, índice de Jaccard)."""
    red = res["_red"]
    cols = red["cols"]
    filas = int(res["_filas"])
    propia = np.zeros(filas * cols, dtype=bool)
    propia[red["celdas"]] = True
    propia = propia.reshape(filas, cols)
    otra = rasterizar(ref["anillos"], red["lat_norte"], red["lon_oeste"], red["res_lat"], red["res_lon"], filas, cols)
    lats = red["lat_norte"] - (np.arange(filas) + 0.5) * red["res_lat"]
    a_fila = (red["res_lon"] * METROS_POR_GRADO * np.cos(np.radians(lats))) * red["res_lat"] * METROS_POR_GRADO / 1e6
    inter = float(((propia & otra) * a_fila[:, None]).sum())
    union = float(((propia | otra) * a_fila[:, None]).sum())
    a_ref_malla = float((otra * a_fila[:, None]).sum())
    return {"area_ref_km2": ref["area_km2"], "area_ref_malla_km2": a_ref_malla, "area_km2": res["area_km2"],
            "diferencia_pct": (res["area_km2"] - ref["area_km2"]) / ref["area_km2"] * 100 if ref["area_km2"] else None,
            "jaccard": inter / union if union else 0.0,
            "fuera_de_ventana": a_ref_malla < 0.97 * ref["area_km2"]}


# ---------------------------------------------------------------
# 2-4. HIDROLOGÍA SOBRE EL DEM
# ---------------------------------------------------------------
def rellenar_depresiones(dem, nodata_mask):
    """Priority-Flood + ε (Barnes, Lehman y Mulla, 2014). Garantiza que toda celda drene.
    Se trabaja con listas planas de Python y un borde de celdas «cerradas» alrededor de la ventana (no hace falta
    revisar los límites en cada vecino): el resultado es idéntico al de la versión celda a celda con NumPy, pero
    varias veces más rápido."""
    filas, cols = dem.shape
    C = cols + 2
    pad = np.full((filas + 2, C), 0.0)
    pad[1:-1, 1:-1] = dem
    lleno = pad.ravel().tolist()
    cerr = np.ones((filas + 2, C), dtype=np.uint8)
    cerr[1:-1, 1:-1] = 0
    heap = []
    for r in range(filas):
        for c in (0, cols - 1):
            k = (r + 1) * C + c + 1
            if not cerr[r + 1, c + 1]:
                cerr[r + 1, c + 1] = 1
                heap.append((lleno[k], k))
    for c in range(cols):
        for r in (0, filas - 1):
            k = (r + 1) * C + c + 1
            if not cerr[r + 1, c + 1]:
                cerr[r + 1, c + 1] = 1
                heap.append((lleno[k], k))
    cerr[1:-1, 1:-1] |= nodata_mask.astype(np.uint8)
    cerrado = bytearray(cerr.ravel().tobytes())
    heapq.heapify(heap)
    vecinos = [dr * C + dc for dr, dc in VECINOS]
    pop, push, sig, inf = heapq.heappop, heapq.heappush, math.nextafter, math.inf
    while heap:
        z, k = pop(heap)
        for d in vecinos:
            v = k + d
            if not cerrado[v]:
                cerrado[v] = 1
                if lleno[v] <= z:
                    lleno[v] = sig(z, inf)
                push(heap, (lleno[v], v))
    return np.array(lleno, dtype=dem.dtype).reshape(filas + 2, C)[1:-1, 1:-1].copy()


def direccion_d8(lleno, dx_fila, dy):
    """Para cada celda, índice plano de la celda a la que drena (-1 si sale de la ventana)."""
    filas, cols = lleno.shape
    mejor = np.zeros(lleno.shape)
    receptor = np.full(lleno.shape, -1, dtype=np.int64)
    idx = np.arange(filas * cols).reshape(filas, cols)
    pad = np.pad(lleno, 1, constant_values=np.inf)
    dxs = dx_fila[:, None] * np.ones((1, cols))
    for dr, dc in VECINOS:
        vecino = pad[1 + dr:1 + dr + filas, 1 + dc:1 + dc + cols]
        dist = np.sqrt((dc * dxs) ** 2 + (dr * dy) ** 2)
        pendiente = (lleno - vecino) / dist
        r_dest = np.clip(np.arange(filas)[:, None] + dr, 0, filas - 1)
        c_dest = np.clip(np.arange(cols)[None, :] + dc, 0, cols - 1)
        mejora = pendiente > mejor
        mejor = np.where(mejora, pendiente, mejor)
        receptor = np.where(mejora, idx[r_dest, c_dest], receptor)
    return receptor.ravel()


def distancia_paso(receptor, filas, cols, dx_fila, dy):
    """Longitud (m) del paso de cada celda a su receptor."""
    n = filas * cols
    origen = np.arange(n)
    r0, c0 = origen // cols, origen % cols
    valido = receptor >= 0
    r1 = np.where(valido, receptor // cols, r0)
    c1 = np.where(valido, receptor % cols, c0)
    dx = dx_fila[r0]
    return np.where(valido, np.sqrt(((c1 - c0) * dx) ** 2 + ((r1 - r0) * dy) ** 2), 0.0)


def acumulacion(lleno, receptor):
    """Número de celdas que drenan a cada celda (incluida ella misma)."""
    orden = np.argsort(lleno.ravel(), kind="stable")[::-1]  # de arriba hacia abajo
    acum = [1] * receptor.size  # listas de Python: el recorrido celda a celda es mucho más rápido que con NumPy
    rec = receptor.tolist()
    for i in orden.tolist():
        j = rec[i]
        if j >= 0:
            acum[j] += acum[i]
    return np.array(acum, dtype=np.int64), orden


# ---------------------------------------------------------------
# 5-7. CUENCA Y PARÁMETROS
# ---------------------------------------------------------------
def perimetro_contorno(mascara, dx_fila, dy):
    """Traza el borde de la cuenca (Moore) y mide su longitud en metros.
    Devuelve (perimetro_m, lista de (fila, col) del contorno)."""
    filas, cols = mascara.shape
    pos = np.argwhere(mascara)
    if len(pos) == 0:
        return 0.0, []
    inicio = tuple(pos[0])  # primera celda (más arriba, más a la izquierda)
    # Vecinos en sentido horario empezando por el oeste
    dirs = [(0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1)]

    def dentro(r, c):
        return 0 <= r < filas and 0 <= c < cols and mascara[r, c]

    contorno = [inicio]
    actual = inicio
    previo_dir = 0  # llegamos "desde el oeste"
    for _ in range(4 * mascara.size):
        encontrado = False
        for k in range(8):
            d = (previo_dir + 1 + k) % 8  # empezar justo después del vecino de entrada
            r, c = actual[0] + dirs[d][0], actual[1] + dirs[d][1]
            if dentro(r, c):
                previo_dir = (d + 4) % 8  # dirección de regreso
                actual = (r, c)
                encontrado = True
                break
        if not encontrado:  # cuenca de una sola celda
            break
        if actual == inicio:
            break
        contorno.append(actual)
    if len(contorno) < 2:
        lado = (dx_fila[inicio[0]] + dy) * 2
        return lado, contorno
    per = 0.0
    puntos = contorno + [contorno[0]]
    for (r0, c0), (r1, c1) in zip(puntos[:-1], puntos[1:]):
        dx = dx_fila[(r0 + r1) // 2]
        per += math.hypot((c1 - c0) * dx, (r1 - r0) * dy)
    return per, contorno


def delimitar_desde_dem(dem, lat_norte, lon_oeste, res_lat, res_lon, lat_cierre, lon_cierre,
                        radio_snap_m=150.0, umbral_cauces_km2=0.5, nodata=-9999, area_objetivo_km2=None):
    """Delimita la cuenca sobre un DEM ya cargado. Devuelve dict con resultados."""
    filas, cols = dem.shape
    nodata_mask = (dem == nodata) | ~np.isfinite(dem)
    dem = np.where(nodata_mask, np.nanmax(np.where(nodata_mask, np.nan, dem)) + 1000, dem)

    lats = lat_norte - (np.arange(filas) + 0.5) * res_lat
    dy = res_lat * METROS_POR_GRADO
    dx_fila = res_lon * METROS_POR_GRADO * np.cos(np.radians(lats))
    area_celda = dx_fila * dy  # m² por fila

    lleno = rellenar_depresiones(dem, nodata_mask)
    receptor = direccion_d8(lleno, dx_fila, dy)
    acum, orden = acumulacion(lleno, receptor)
    paso = distancia_paso(receptor, filas, cols, dx_fila, dy)

    # 5. Snap del punto de cierre
    r0 = int((lat_norte - lat_cierre) / res_lat)
    c0 = int((lon_cierre - lon_oeste) / res_lon)
    if not (0 <= r0 < filas and 0 <= c0 < cols):
        raise ValueError("El punto de cierre está fuera del DEM descargado.")
    radio_c = max(1, int(round(radio_snap_m / dy)))
    rs = slice(max(0, r0 - radio_c), min(filas, r0 + radio_c + 1))
    cs = slice(max(0, c0 - radio_c), min(cols, c0 + radio_c + 1))
    ventana = acum.reshape(filas, cols)[rs, cs]
    if area_objetivo_km2:
        # Celda cuya área drenada se parece más a un área conocida (por ejemplo, la calculada en QGIS)
        area_v = ventana * area_celda[rs][:, None] / 1e6
        vr, vc = np.unravel_index(np.argmin(np.abs(area_v - area_objetivo_km2)), ventana.shape)
    else:
        vr, vc = np.unravel_index(np.argmax(ventana), ventana.shape)
    rc, cc = rs.start + vr, cs.start + vc
    salida = rc * cols + cc

    # 6. Cuenca y distancia aguas abajo hasta el cierre (orden ascendente: receptores primero)
    en_cuenca = np.zeros(filas * cols, dtype=bool)
    dist_salida = np.zeros(filas * cols)
    en_cuenca[salida] = True
    for i in orden[::-1].tolist():
        j = receptor[i]
        if i != salida and j >= 0 and en_cuenca[j]:
            en_cuenca[i] = True
            dist_salida[i] = dist_salida[j] + paso[i]
    mascara = en_cuenca.reshape(filas, cols)
    toca_borde = bool(mascara[0].any() or mascara[-1].any() or mascara[:, 0].any() or mascara[:, -1].any())

    # 7. Parámetros
    filas_idx = np.arange(filas)[:, None] * np.ones((1, cols), dtype=int)
    area_m2 = float((mascara * area_celda[:, None]).sum())
    perimetro_m, contorno = perimetro_contorno(mascara, dx_fila, dy)

    # Cauce principal = camino de flujo más largo hasta el cierre
    i_lejana = int(np.argmax(np.where(en_cuenca, dist_salida, -1)))
    long_cauce_m = float(dist_salida[i_lejana])
    camino = [i_lejana]
    while camino[-1] != salida and receptor[camino[-1]] >= 0 and len(camino) < filas * cols:
        camino.append(int(receptor[camino[-1]]))
    cota_max_cauce = float(dem.ravel()[i_lejana])
    cota_min = float(dem.ravel()[salida])

    # Longitud axial: distancia en línea recta del cierre al punto más alejado de la cuenca
    rr, cc_ = np.nonzero(mascara)
    dxm = res_lon * METROS_POR_GRADO * math.cos(math.radians(lats[rc]))
    d_axial = np.sqrt(((cc_ - cc) * dxm) ** 2 + ((rr - rc) * dy) ** 2)
    long_axial_m = float(d_axial.max())

    # Red de drenaje: celdas con área de drenaje >= umbral
    area_acum_km2 = acum * area_celda[filas_idx.ravel()] / 1e6
    cauces = en_cuenca & (area_acum_km2 >= umbral_cauces_km2)
    long_cauces_m = float(paso[cauces & (np.arange(filas * cols) != salida)].sum())

    elev = dem[mascara]
    hmin, hmax = float(elev.min()), float(elev.max())
    # Pendiente media de la cuenca: promedio de la pendiente de cada celda (diferencias centrales sobre el DEM)
    dz_dy = np.gradient(dem, dy, axis=0)
    dz_dx = np.gradient(dem, axis=1) / dx_fila[:, None]
    pendiente_media_pct = float(np.sqrt(dz_dx ** 2 + dz_dy ** 2)[mascara].mean() * 100)
    # Longitud en línea recta entre el nacimiento del cauce principal y el punto de cierre (para la sinuosidad)
    r_ini, c_ini = divmod(i_lejana, cols)
    long_recta_m = math.hypot((c_ini - cc) * dxm, (r_ini - rc) * dy)
    rango = hmax - hmin if hmax > hmin else 1.0
    # Curva hipsométrica: fracción del área (a/A) que está por encima de cada altura relativa (h/H),
    # ponderada por el área real de cada celda (las celdas cambian de tamaño con la latitud)
    peso = area_celda[np.nonzero(mascara)[0]]
    orden_e = np.argsort(elev)
    elev_ord, area_bajo = elev[orden_e], np.cumsum(peso[orden_e])
    a_tot = float(area_bajo[-1])

    def area_sobre(cota):  # m² de la cuenca con cota >= cota
        k = np.searchsorted(elev_ord, cota, side="left")
        return a_tot - (float(area_bajo[k - 1]) if k > 0 else 0.0)

    curva_hip = [(k / 100, area_sobre(hmin + k / 100 * rango) / a_tot) for k in range(101)]
    # Clases de cota con un intervalo redondo que deje entre 10 y 20 clases (como el reporte de QGIS)
    intervalo = next((d for d in (10, 20, 25, 50, 100, 200, 250, 500, 1000) if rango / d <= 20), 1000)
    cotas_cl = [hmin] + [c for c in np.arange(math.floor(hmin / intervalo) * intervalo + intervalo, hmax, intervalo)
                         if c - hmin > intervalo * 0.2 and hmax - c > intervalo * 0.2] + [hmax]
    clases_hip = [{"cota": round(float(c), 1), "area_sobre_km2": area_sobre(c) / 1e6,
                   "area_bajo_km2": (a_tot - area_sobre(c)) / 1e6 if c < hmax else a_tot / 1e6}
                  for c in cotas_cl]
    clases_hip[0]["area_bajo_km2"] = 0.0
    clases_hip[-1]["area_sobre_km2"] = 0.0
    k_med = int(np.searchsorted(area_bajo, a_tot / 2))
    cota_mediana = float(elev_ord[min(k_med, elev_ord.size - 1)])
    resultado = {
        "area_km2": area_m2 / 1e6,
        "perimetro_km": perimetro_m / 1000,
        "longitud_cauce_km": long_cauce_m / 1000,
        "longitud_axial_km": long_axial_m / 1000,
        "longitud_total_cauces_km": long_cauces_m / 1000,
        "cota_max_cauce_m": cota_max_cauce,
        "cota_min_m": cota_min,
        "cota_max_cuenca_m": float(elev.max()),
        "altitud_media_m": float(elev.mean()),
        "altitud_mediana_m": float(np.median(elev)),
        "pendiente_media_cuenca_pct": pendiente_media_pct,
        "longitud_recta_cauce_km": long_recta_m / 1000,
        "curva_hipsometrica": curva_hip,
        "hipsometria_clases": clases_hip,
        "hipsometria_intervalo_m": intervalo,
        "cota_mediana_m": cota_mediana,
        "integral_hipsometrica": float((elev.mean() - hmin) / rango),
        "celdas": int(mascara.sum()),
        "toca_borde": toca_borde,
        "cierre_ajustado": (float(lat_norte - (rc + 0.5) * res_lat), float(lon_oeste + (cc + 0.5) * res_lon)),
        "desplazamiento_snap_m": float(math.hypot((cc - c0) * dxm, (rc - r0) * dy)),
        "contorno": [(float(lat_norte - (r + 0.5) * res_lat), float(lon_oeste + (c + 0.5) * res_lon))
                     for r, c in contorno],
        "cauce": [(float(lat_norte - (i // cols + 0.5) * res_lat), float(lon_oeste + (i % cols + 0.5) * res_lon))
                  for i in camino],
        "umbral_cauces_km2": umbral_cauces_km2,
        "area_objetivo_km2": area_objetivo_km2,
        "resolucion_m": dy,
        "_filas": filas,
        # Datos compactos de las celdas de la cuenca para calcular la red de drenaje con cualquier umbral
        "_red": {
            "celdas": orden[en_cuenca[orden]].astype(np.int64),  # de aguas arriba hacia aguas abajo
            "cols": cols, "salida": int(salida),
            "lat_norte": lat_norte, "lon_oeste": lon_oeste, "res_lat": res_lat, "res_lon": res_lon,
        },
    }
    cel = resultado["_red"]["celdas"]
    resultado["_red"]["receptor"] = receptor[cel]
    resultado["_red"]["area_km2"] = area_acum_km2[cel].astype(np.float32)
    resultado["_red"]["paso_m"] = paso[cel].astype(np.float32)
    resultado["_red"]["z"] = dem.reshape(-1)[cel].astype(np.float32)  # altura de cada celda (mapa de elevaciones)
    return resultado


def red_strahler(red, umbral_km2=0.1, simplificar=2):
    """Red de drenaje y orden de Strahler (Strahler, 1957) dentro de la cuenca.

    Un cauce empieza donde el área drenada alcanza el umbral. Dos cauces del mismo
    orden u que se unen forman uno de orden u+1; si se unen órdenes distintos,
    sigue el mayor. Devuelve los tramos para el mapa y el resumen por orden
    (número de cauces, longitud) con las relaciones de Horton."""
    cel, rec, area, paso = red["celdas"], red["receptor"], red["area_km2"], red["paso_m"]
    cols, salida = red["cols"], red["salida"]
    es_cauce = area >= umbral_km2
    ids = cel[es_cauce]
    if ids.size == 0:
        return {"tramos": [], "por_orden": [], "orden_max": 0, "umbral_km2": umbral_km2}
    receptores = rec[es_cauce]
    pasos = paso[es_cauce]
    pos = {int(i): k for k, i in enumerate(ids.tolist())}
    n = ids.size
    orden = np.zeros(n, dtype=np.int16)
    max_in = np.zeros(n, dtype=np.int16)
    cnt_max = np.zeros(n, dtype=np.int16)
    sig = np.full(n, -1, dtype=np.int64)
    for k in range(n):  # de aguas arriba hacia aguas abajo
        if max_in[k] == 0:
            o = 1
        elif cnt_max[k] >= 2:
            o = max_in[k] + 1
        else:
            o = max_in[k]
        orden[k] = o
        if int(ids[k]) == salida:
            continue
        j = pos.get(int(receptores[k]), -1)
        sig[k] = j
        if j >= 0:
            if o > max_in[j]:
                max_in[j], cnt_max[j] = o, 1
            elif o == max_in[j]:
                cnt_max[j] += 1
    # Un tramo de orden u nace en una celda sin afluentes de su mismo orden
    mismo = np.zeros(n, dtype=np.int16)
    for k in range(n):
        j = sig[k]
        if j >= 0 and orden[j] == orden[k]:
            mismo[j] += 1
    inicio = mismo == 0

    def coord(i):
        return [round(float(red["lon_oeste"] + (i % cols + 0.5) * red["res_lon"]), 6),
                round(float(red["lat_norte"] - (i // cols + 0.5) * red["res_lat"]), 6)]

    tramos = []
    for k in np.nonzero(inicio)[0].tolist():
        camino, o, a = [k], int(orden[k]), k
        while sig[a] >= 0 and orden[sig[a]] == o and not inicio[sig[a]]:
            a = int(sig[a])
            camino.append(a)
        fin = int(sig[a])
        puntos = camino[::simplificar] + ([camino[-1]] if len(camino) > 1 and (len(camino) - 1) % simplificar else [])
        if fin >= 0:
            puntos.append(fin)  # se une al cauce receptor para que la red quede continua
        tramos.append({"orden": o, "camino": [coord(int(ids[p])) for p in puntos],
                       "longitud_km": float(pasos[camino].sum()) / 1000})
    orden_max = int(orden.max())
    por_orden = []
    for u in range(1, orden_max + 1):
        nu = int((inicio & (orden == u)).sum())
        lu = float(pasos[(orden == u) & (ids != salida)].sum()) / 1000
        por_orden.append({"orden": u, "numero": nu, "longitud_km": lu,
                          "longitud_media_km": lu / nu if nu else 0.0})
    for i, f in enumerate(por_orden):
        sig_f = por_orden[i + 1] if i + 1 < len(por_orden) else None
        f["rb"] = f["numero"] / sig_f["numero"] if sig_f and sig_f["numero"] else None
        f["rl"] = (sig_f["longitud_media_km"] / f["longitud_media_km"]
                   if sig_f and f["longitud_media_km"] else None)
    rbs = [f["rb"] for f in por_orden if f["rb"]]
    return {"tramos": tramos, "por_orden": por_orden, "orden_max": orden_max, "umbral_km2": umbral_km2,
            "rb_medio": float(np.mean(rbs)) if rbs else None,
            "longitud_total_km": float(sum(f["longitud_km"] for f in por_orden))}


def _celdas(caja, factor=1):
    o, s, e, n = caja
    return (e - o) * (n - s) / (RES_NATIVA * factor) ** 2


def delimitar(lat, lon, radio_inicial=0.08, radio_max=0.64, referencia=False, max_celdas=None, **kw):
    """Descarga el DEM y delimita. Agranda la ventana si la cuenca toca el borde.

    Con referencia=True, la ventana se dimensiona con la cuenca de Global Watersheds del mismo punto (más un
    margen), así no hay que adivinar el tamaño. Si la ventana tiene más de max_celdas celdas de 30 m, el DEM se lee
    a una resolución más gruesa (promedio), y así la cuenca sale completa en vez de cortada. Sin max_celdas
    (Arboledas y Onzaga) siempre se usa el DEM de 30 m, como en la verificación con QGIS."""
    ref = aviso_ref = None
    if referencia:
        try:
            ref = cuenca_referencia(lat, lon)
        except Exception as e:
            aviso_ref = f"Global Watersheds no respondió ({str(e)[:120]}); la ventana se agrandó por pasos."
    r0 = radio_inicial
    if ref:
        o, s, e, n = ref["caja"]
        m = 0.1 * max(e - o, n - s) + 0.02
        caja = (min(o - m, lon - r0), min(s - m, lat - r0), max(e + m, lon + r0), max(n + m, lat + r0))
    else:
        caja = (lon - r0, lat - r0, lon + r0, lat + r0)

    def recortar(c):
        return (max(c[0], lon - radio_max), max(c[1], lat - radio_max), min(c[2], lon + radio_max),
                min(c[3], lat + radio_max))

    caja = recortar(caja)
    while True:
        factor = max(1, math.ceil(math.sqrt(_celdas(caja) / max_celdas))) if max_celdas else 1
        if factor > FACTOR_MAX:
            raise ValueError(
                f"La cuenca es demasiado grande para delimitarla aquí"
                + (f" (≈{ref['area_km2']:,.0f} km² según Global Watersheds)" if ref else "")
                + ". Ubique el punto de cierre más aguas arriba, en un afluente.")
        dem, lat_n, lon_o, res_lat, res_lon, urls = descargar_ventana(*caja, factor=factor)
        res = delimitar_desde_dem(dem, lat_n, lon_o, res_lat, res_lon, lat, lon, **kw)
        del dem
        res.update(urls_dem=urls, factor_remuestreo=factor, ventana=caja,
                   radio_grados=max(lon - caja[0], caja[2] - lon, lat - caja[1], caja[3] - lat),
                   referencia_ventana=ref is not None, aviso_referencia=aviso_ref)
        if not res["toca_borde"]:
            return res
        o, s, e, n = caja
        w, h = e - o, n - s
        nueva = recortar((o - w / 2, s - h / 2, e + w / 2, n + h / 2))
        if nueva == caja:
            return res
        caja = nueva

"""
urbano.py
---------
Zonas urbanas (cabeceras municipales y centros poblados) y su plano de manzanas, para dibujarlas sobre la cuenca.

Fuentes (en este orden):
  1. En Colombia: DANE, Marco Geoestadístico Nacional (MGN) 2025, capas «Zona Urbana» (305) y «Manzana» (215) del
     servicio Serv_CapasMGN_2025 (FeatureServer: el MapServer no entrega la geometría de las manzanas). La zona urbana trae el nombre oficial y la clase (cabecera municipal o centro
     poblado); las manzanas son el plano urbano (los espacios entre manzanas son las calles).
  2. Si el DANE no responde: IDEAM, coberturas de la tierra Corine Land Cover 2024 1:100.000, clases 1.1 (zonas
     urbanizadas) y 1.2 (zonas industriales o comerciales y redes de comunicación). Solo da la mancha urbana.
  3. Fuera de Colombia, o si tampoco responde el IDEAM: ESA WorldCover 10 m v200 (2021), clase 50 «áreas
     construidas». Solo da la mancha urbana.
Nada se inventa: si ninguna fuente responde, la escena se dibuja sin zona urbana y se avisa.
"""

import math

import numpy as np
import requests

from coberturas import URL_IDEAM, URL_WORLDCOVER, _anillos, _tile_worldcover, rasterizar

URL_MGN = "https://geoportal.dane.gov.co/mparcgis/rest/services/MGN2025/Serv_CapasMGN_2025/FeatureServer"
CAPA_ZONA, CAPA_MANZANA = 305, 215
MAX_MANZANAS = 9000

FUENTES = {
    "dane": ("DANE — Marco Geoestadístico Nacional (MGN) 2025: zonas urbanas (cabeceras municipales y centros "
             "poblados) y manzanas", URL_MGN),
    "ideam": ("IDEAM — Coberturas de la tierra Corine Land Cover 2024, escala 1:100.000, clases 1.1 y 1.2 "
              "(zonas urbanizadas, industriales o comerciales)", URL_IDEAM.replace("/query", "")),
    "worldcover": ("ESA WorldCover 10 m v200 (2021), clase 50 «áreas construidas», licencia CC BY 4.0",
                   "https://esa-worldcover.org"),
}
CLASES = {"1": "Cabecera municipal", "2": "Centro poblado"}


def _consulta_mgn(capa, caja, campos, simplificar=None):
    """Consulta por envolvente. El servidor del DANE rechaza la cláusula «where=1=1», por eso no se envía."""
    o, s, e, n = caja
    params = {"geometry": f"{o},{s},{e},{n}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
              "spatialRel": "esriSpatialRelIntersects", "outFields": campos, "returnGeometry": "true",
              "outSR": 4326, "geometryPrecision": 6, "f": "geojson"}
    if simplificar:
        params["maxAllowableOffset"] = simplificar
    r = requests.get(f"{URL_MGN}/{capa}/query", params=params, timeout=60)
    r.raise_for_status()
    datos = r.json()
    if "error" in datos:
        raise RuntimeError(datos["error"].get("message", "error del servicio del DANE"))
    return datos.get("features", [])


def zonas_dane(caja):
    feats = _consulta_mgn(CAPA_ZONA, caja, "ZU_CNMBRE,CLAS_CCDGO,ZU_NANO,MPIO_CDPMP", simplificar=0.00003)
    zonas = []
    for f in feats:
        p, anillos = f.get("properties") or {}, _exteriores(f.get("geometry"))
        if anillos:
            zonas.append({"nombre": (p.get("ZU_CNMBRE") or "").strip().title(),
                          "clase": CLASES.get(str(p.get("CLAS_CCDGO")), "Zona urbana"),
                          "anillos": anillos, "geometry": f["geometry"]})
    return zonas


def manzanas_dane(caja, limite=MAX_MANZANAS):
    """Manzanas dentro de la caja. El servicio entrega como máximo 2000 por consulta y no admite paginación, así que
    la caja se parte en cuatro cada vez que llega al máximo. Devuelve (anillos, completo)."""
    vistos, anillos, pendientes, completo = set(), [], [caja], True
    while pendientes:
        c = pendientes.pop()
        feats = _consulta_mgn(CAPA_MANZANA, c, "OBJECTID", simplificar=0.00002)
        if len(feats) >= 2000 and (c[2] - c[0]) > 0.002:
            o, s, e, n = c
            xm, ym = (o + e) / 2, (s + n) / 2
            pendientes += [(o, s, xm, ym), (xm, s, e, ym), (o, ym, xm, n), (xm, ym, e, n)]
            continue
        for f in feats:
            oid = (f.get("properties") or {}).get("OBJECTID", f.get("id"))
            if oid in vistos:
                continue
            vistos.add(oid)
            anillos += _exteriores(f.get("geometry"))
        if len(anillos) > limite:
            return anillos[:limite], False
    return anillos, completo


def _exteriores(geom):
    if not geom:
        return []
    if geom["type"] == "Polygon":
        return [geom["coordinates"][0]]
    if geom["type"] == "MultiPolygon":
        return [p[0] for p in geom["coordinates"]]
    return []


def mancha_ideam(malla):
    from coberturas import _consulta_arcgis
    feats = _consulta_arcgis(URL_IDEAM, "codigo", malla["caja"])
    urbanas = [f for f in feats if str((f.get("properties") or {}).get("codigo", ""))[:2] in ("11", "12")]
    if not feats:
        raise RuntimeError("el IDEAM no devolvió coberturas para esta zona")
    if not urbanas:
        return np.zeros((malla["lat"].size, malla["lon"].size))
    return (rasterizar(urbanas, None, malla) >= 0).astype(float)


def mancha_worldcover(malla):
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds
    lon, lat = malla["lon"], malla["lat"]
    frac = np.zeros((lat.size, lon.size))
    dx = lon[1] - lon[0] if lon.size > 1 else 0.001
    dy = lat[0] - lat[1] if lat.size > 1 else 0.001
    tiles = {_tile_worldcover(a, b) for a in (lat.min(), lat.max()) for b in (lon.min(), lon.max())}
    for t in tiles:
        la0 = (1 if t[0] == "N" else -1) * int(t[1:3])
        lo0 = (1 if t[3] == "E" else -1) * int(t[4:7])
        cs = np.nonzero((lon >= lo0) & (lon < lo0 + 3))[0]
        rs = np.nonzero((lat >= la0) & (lat < la0 + 3))[0]
        if cs.size == 0 or rs.size == 0:
            continue
        k = 3  # se lee 3×3 veces más fino y se cuenta qué fracción de cada celda es construida
        with rasterio.open(URL_WORLDCOVER.format(tile=t)) as src:
            ventana = from_bounds(lon[cs[0]] - dx / 2, lat[rs[-1]] - dy / 2, lon[cs[-1]] + dx / 2, lat[rs[0]] + dy / 2,
                                  src.transform)
            datos = src.read(1, window=ventana, out_shape=(rs.size * k, cs.size * k), resampling=Resampling.nearest)
        frac[rs[0]:rs[-1] + 1, cs[0]:cs[-1] + 1] = (datos == 50).reshape(rs.size, k, cs.size, k).mean(axis=(1, 3))
    return frac


def consultar(malla, en_colombia=True, con_manzanas=True):
    """Zona urbana sobre una malla regular {lon, lat (centros), caja}.
    Devuelve {mascara (fracción urbana por celda), zonas, manzanas, completo, fuentes, avisos}."""
    salida = {"mascara": None, "zonas": [], "manzanas": [], "completo": True, "fuentes": [], "avisos": []}
    if en_colombia:
        try:
            zonas = zonas_dane(malla["caja"])
            salida["fuentes"].append("dane")
            salida["zonas"] = zonas
            if zonas:
                feats = [{"geometry": z["geometry"]} for z in zonas]
                salida["mascara"] = (rasterizar(feats, None, malla) >= 0).astype(float)
                if con_manzanas:
                    try:
                        salida["manzanas"], salida["completo"] = manzanas_dane(malla["caja"])
                        if not salida["completo"]:
                            salida["avisos"].append(f"Hay más de {MAX_MANZANAS} manzanas: se dibujan solo las "
                                                    f"primeras {MAX_MANZANAS}.")
                    except Exception as e:
                        salida["avisos"].append(f"El DANE no entregó las manzanas ({e}); se muestra solo la zona urbana.")
            else:
                salida["mascara"] = np.zeros((malla["lat"].size, malla["lon"].size))
            return salida
        except Exception as e:
            salida["avisos"].append(f"El servicio del DANE no respondió ({e}); se usa la mancha urbana del IDEAM.")
        try:
            salida["mascara"] = mancha_ideam(malla)
            salida["fuentes"].append("ideam")
            return salida
        except Exception as e:
            salida["avisos"].append(f"El IDEAM tampoco respondió ({e}); se usa ESA WorldCover.")
    try:
        salida["mascara"] = mancha_worldcover(malla)
        salida["fuentes"].append("worldcover")
    except Exception as e:
        salida["avisos"].append(f"No se pudo leer ESA WorldCover ({e}); la escena se dibuja sin zona urbana.")
    return salida


def centroide(anillo):
    """Centroide de un polígono (fórmula del área con signo); si el área es nula, el promedio de los vértices."""
    a = np.asarray(anillo, dtype=float)[:, :2]
    x, y = a[:, 0], a[:, 1]
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    cruz = x * y2 - x2 * y
    area = cruz.sum() / 2
    if abs(area) < 1e-14:
        return float(x.mean()), float(y.mean()), 0.0
    return float(((x + x2) * cruz).sum() / (6 * area)), float(((y + y2) * cruz).sum() / (6 * area)), abs(area)


def para_escena(escena, en_colombia=True):
    """Agrega a los datos de la escena 3D la zona urbana: máscara por celda, nombres y manzanas en coordenadas de la
    malla de la escena. Usa escena['geo'] (georreferencia de la malla)."""
    g = escena["geo"]
    nx, ny, f = escena["nx"], escena["ny"], g["f"]

    def lon_de(gx):
        return g["lon_oeste"] + (g["c0"] + (gx + 0.5) * f) * g["res_lon"]

    def lat_de(gy):
        return g["lat_norte"] - (g["r0"] + (gy + 0.5) * f) * g["res_lat"]

    def a_malla(lon, lat):
        return ((lon - g["lon_oeste"]) / g["res_lon"] - g["c0"]) / f - 0.5, \
               ((g["lat_norte"] - lat) / g["res_lat"] - g["r0"]) / f - 0.5

    lon = np.array([lon_de(i) for i in range(nx)])
    lat = np.array([lat_de(j) for j in range(ny)])
    dx, dy = lon[1] - lon[0], lat[0] - lat[1]
    malla = {"lon": lon, "lat": lat, "caja": (lon[0] - dx / 2, lat[-1] - dy / 2, lon[-1] + dx / 2, lat[0] + dy / 2)}
    u = consultar(malla, en_colombia)
    datos = {"fuentes": [FUENTES[k][0] for k in u["fuentes"]], "avisos": u["avisos"]}
    if u["mascara"] is None or not u["mascara"].any():
        datos["vacia"] = True
        return datos

    datos["u"] = [int(round(v * 100)) for v in u["mascara"].ravel()]
    zonas = []
    for z in u["zonas"]:
        cx, cy, _ = max((centroide(a) for a in z["anillos"]), key=lambda c: c[2])
        gx, gy = a_malla(cx, cy)
        if -1 <= gx <= nx and -1 <= gy <= ny:
            zonas.append({"n": z["nombre"], "t": z["clase"], "c": [round(gx, 2), round(gy, 2)]})
    datos["zonas"] = zonas

    mz = []
    for anillo in u["manzanas"]:
        pts, ultimo = [], None
        for lo, la in (p[:2] for p in anillo[:-1] if len(p) >= 2):
            gx, gy = a_malla(lo, la)
            q = (round(gx, 2), round(gy, 2))
            if q != ultimo:
                pts.append(q)
                ultimo = q
        if len(pts) >= 3 and all(-0.5 <= x <= nx - 0.5 and -0.5 <= y <= ny - 0.5 for x, y in pts):
            mz.append([v for p in pts for v in p])
    datos["mz"] = mz
    datos["completo"] = u["completo"]
    return datos

"""
geocodificar.py
---------------
Búsqueda de lugares y ríos para delimitar cuencas nuevas, con varias fuentes para que no dependa de un solo servicio.

1. Colombia, municipios y centros poblados: DANE — DIVIPOLA / Marco Geoestadístico Nacional 2025 (capas «Centros
   Poblados» y «Municipio» del servicio Serv_DIVIPOLA_MGN_2025). El listado completo (≈8.400 cabeceras y centros
   poblados) está guardado en datos/divipola_2025.csv (descargado del servicio; fuente y fecha en el archivo). Si ese
   archivo falta, se descarga en vivo por cajas de 3° (consulta por envolvente). La búsqueda se hace en la página: no
   distingue tildes ni mayúsculas y tolera errores de escritura. El centro de cada poblado es el centroide de su zona
   urbana.
2. Ríos, quebradas y lugares fuera de Colombia: OpenStreetMap por el servicio Nominatim; si no responde (límite de
   uso o bloqueo), por Photon (komoot), que usa los mismos datos de OpenStreetMap. Para un tramo de río, el punto de
   cierre es su último nodo: en OpenStreetMap los ríos se dibujan en el sentido del flujo.
"""

import concurrent.futures
import csv
import difflib
import math
import os
import re
import time
import unicodedata

import requests

URL_DIVIPOLA = "https://geoportal.dane.gov.co/mparcgis/rest/services/Divipola/Serv_DIVIPOLA_MGN_2025/FeatureServer"
# Mismas capas (305 zonas urbanas / centros poblados, 317 municipios) en el servicio del MGN; se usa si el primero falla
URL_MGN = "https://geoportal.dane.gov.co/mparcgis/rest/services/MGN2025/Serv_CapasMGN_2025/FeatureServer"
# Copia del listado guardada en el repositorio (descargada del servicio anterior; fuente y fecha dentro del archivo)
ARCHIVO_DIVIPOLA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "divipola_2025.csv")
URL_NOMINATIM = "https://nominatim.openstreetmap.org/search"
URL_PHOTON = "https://photon.komoot.io/api/"
URL_OSM_API = "https://api.openstreetmap.org/api/0.6"
AGENTE = {"User-Agent": "GeoCuenca/1.1 (proyecto académico, Universidad de Pamplona; "
                        "robinsonmaceablanco08@gmail.com)"}
CAJA_COLOMBIA = (-79.1, -4.3, -66.8, 13.5)  # oeste, sur, este, norte (incluye San Andrés)
DEPARTAMENTOS = ["05", "08", "11", "13", "15", "17", "18", "19", "20", "23", "25", "27", "41", "44", "47", "50", "52",
                 "54", "63", "66", "68", "70", "73", "76", "81", "85", "86", "88", "91", "94", "95", "97", "99"]
FUENTES = {
    "dane": "DANE — DIVIPOLA / Marco Geoestadístico Nacional 2025 (cabeceras municipales y centros poblados)",
    "nominatim": "© colaboradores de OpenStreetMap (ODbL), servicio Nominatim",
    "photon": "© colaboradores de OpenStreetMap (ODbL), servicio Photon (komoot)",
}
TIPOS_OSM = {"river": "Río", "stream": "Quebrada o arroyo", "canal": "Canal", "city": "Ciudad", "town": "Pueblo",
             "village": "Poblado", "hamlet": "Caserío", "municipality": "Municipio", "locality": "Localidad",
             "administrative": "Municipio", "suburb": "Barrio", "isolated_dwelling": "Vivienda aislada"}
PALABRAS_RIO = ("rio", "quebrada", "cano", "arroyo", "riachuelo", "acequia")
_MINUSCULAS = {"de", "del", "la", "las", "los", "y", "el", "en"}


def normalizar(texto):
    """Minúsculas, sin tildes ni signos, espacios simples."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def titulo(texto):
    """«NORTE DE SANTANDER» -> «Norte de Santander» (conserva las tildes del DANE)."""
    palabras = str(texto or "").strip().lower().split()
    return " ".join(p if (i and p in _MINUSCULAS) else p[:1].upper() + p[1:] for i, p in enumerate(palabras))


# ---------------------------------------------------------------
# 1. Listado oficial del DANE
# ---------------------------------------------------------------
def _centroide(geom):
    """Centroide (fórmula del área con signo) del polígono exterior más grande."""
    if not geom:
        return None
    anillos = ([geom["coordinates"][0]] if geom["type"] == "Polygon" else
               [p[0] for p in geom["coordinates"]] if geom["type"] == "MultiPolygon" else [])
    mejor = None
    for a in anillos:
        if len(a) < 3:
            continue
        s = cx = cy = 0.0
        for (x1, y1), (x2, y2) in zip(a, a[1:] + a[:1]):
            c = x1 * y2 - x2 * y1
            s += c
            cx += (x1 + x2) * c
            cy += (y1 + y2) * c
        area = abs(s) / 2
        if area > 0 and (mejor is None or area > mejor[0]):
            mejor = (area, cx / (3 * s), cy / (3 * s))
    if mejor is None and anillos:
        a = anillos[0]
        return sum(p[1] for p in a) / len(a), sum(p[0] for p in a) / len(a)
    return (mejor[2], mejor[1]) if mejor else None


def _consulta_caja(capa, caja, campos, geometria):
    """Consulta por envolvente, sin cláusula «where» (el servidor del DANE la rechaza desde algunos servidores).
    El servicio entrega máximo 2000 registros por consulta y no pagina: si se llega al máximo, la caja se divide."""
    o, s, e, n = caja
    params = {"geometry": f"{o},{s},{e},{n}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
              "spatialRel": "esriSpatialRelIntersects", "outFields": campos, "returnGeometry": str(geometria).lower(),
              "outSR": 4326, "f": "geojson"}
    if geometria:
        params.update(maxAllowableOffset=0.002, geometryPrecision=4)
    for intento, base in enumerate((URL_DIVIPOLA, URL_MGN, URL_DIVIPOLA, URL_MGN)):
        try:
            r = requests.get(f"{base}/{capa}/query", params=params, timeout=90, headers=AGENTE)
            datos = _json(r)
            break
        except Exception:
            if intento == 3:
                raise
            time.sleep(1.5 * (intento + 1))
    if "error" in datos:
        raise RuntimeError(datos["error"].get("message", "error del servicio del DANE"))
    feats = datos.get("features", [])
    if len(feats) >= 2000 and (e - o) > 0.25:
        xm, ym = (o + e) / 2, (s + n) / 2
        feats = []
        for c in ((o, s, xm, ym), (xm, s, e, ym), (o, ym, xm, n), (xm, ym, e, n)):
            feats += _consulta_caja(capa, c, campos, geometria)
    return feats


def _cajas_colombia(paso=3.0):
    o, s, e, n = CAJA_COLOMBIA
    cajas, y = [], s
    while y < n:
        x = o
        while x < e:
            cajas.append((round(x, 3), round(y, 3), round(min(x + paso, e), 3), round(min(y + paso, n), 3)))
            x += paso
        y += paso
    return cajas


def _preparar(lugares):
    for l in lugares:
        l["_n"], l["_m"], l["_d"] = normalizar(l["nombre"]), normalizar(l["municipio"]), normalizar(l["departamento"])
    return lugares


def listado_archivo(ruta=ARCHIVO_DIVIPOLA):
    """Lee la copia del listado del DANE guardada en el repositorio (datos/divipola_2025.csv). Las líneas que
    empiezan por «#» documentan la fuente, la fecha de descarga y el método."""
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = csv.DictReader(l for l in f if not l.startswith("#"))
        # Cabeceras con nombre oficial largo («MEDELLÍN, DISTRITO ESPECIAL DE …»): se muestra la parte antes de la coma
        lugares = [{"nombre": titulo(r["nombre"].split(",")[0] if r["clase"] == "1" else r["nombre"]), "clase": r["clase"], "codigo": r["codigo"],
                    "municipio": titulo(r["municipio"]), "departamento": titulo(r["departamento"]),
                    "lat": float(r["lat"]), "lon": float(r["lon"])} for r in filas]
    if not lugares:
        raise RuntimeError("el archivo del listado del DANE está vacío")
    return _preparar(lugares)


def listado_dane():
    """Listado del DANE: primero la copia guardada en el repositorio (no depende de la red); si falta o está
    dañada, se descarga del servicio en vivo."""
    try:
        return listado_archivo(), []
    except Exception as e:
        lugares, fallas = listado_servicio()
        return lugares, [f"no se pudo leer {os.path.basename(ARCHIVO_DIVIPOLA)} ({str(e)[:80]})"] + fallas


def listado_servicio():
    """Todas las cabeceras municipales y centros poblados de Colombia, por cajas de 3° (4 consultas a la vez)."""
    mpios, poblados, fallas = {}, {}, []

    def tarea(caja):
        m = _consulta_caja(317, caja, "MPIO_CDPMP,MPIO_CNMBRE,DPTO_CNMBRE", False)
        p = _consulta_caja(305, caja, "ZU_CNMBRE,CLAS_CCDGO,MPIO_CDPMP,ZU_CDIVI", True)
        return m, p

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futuros = {ex.submit(tarea, c): c for c in _cajas_colombia()}
        for fu in concurrent.futures.as_completed(futuros):
            try:
                m, p = fu.result()
            except Exception as e:
                fallas.append(str(e)[:120])
                continue
            for f in m:
                a = f.get("properties") or {}
                mpios[a.get("MPIO_CDPMP")] = (a.get("MPIO_CNMBRE"), a.get("DPTO_CNMBRE"))
            for f in p:
                a = f.get("properties") or {}
                if a.get("ZU_CDIVI") not in poblados:
                    poblados[a.get("ZU_CDIVI")] = (a, f.get("geometry"))
    lugares = []
    for cod, (a, geom) in poblados.items():
        c = _centroide(geom)
        if not c:
            continue
        mpio, dpto = mpios.get(a.get("MPIO_CDPMP"), ("—", "—"))
        lugares.append({"nombre": titulo(a.get("ZU_CNMBRE")), "clase": str(a.get("CLAS_CCDGO")), "codigo": str(cod),
                        "municipio": titulo(mpio), "departamento": titulo(dpto),
                        "lat": round(c[0], 5), "lon": round(c[1], 5)})
    if not lugares:
        raise RuntimeError("el servicio DIVIPOLA del DANE no respondió" + (f" ({fallas[0]})" if fallas else ""))
    return _preparar(lugares), fallas


def buscar_dane(texto, lugares, limite=8):
    """Busca en el listado del DANE. Acepta «nombre» o «nombre, municipio o departamento»."""
    partes = [normalizar(p) for p in str(texto).split(",")]
    q, filtro = partes[0], " ".join(partes[1:]).strip()
    if not q:
        return []
    candidatos = [l for l in lugares if not filtro or filtro in l["_m"] or filtro in l["_d"]
                  or l["_d"].startswith(filtro) or l["_m"].startswith(filtro)]
    puntuados = []
    for l in candidatos:
        n = l["_n"]
        if n == q:
            s = 100
        elif n.startswith(q + " ") or n.startswith(q):
            s = 80
        elif re.search(rf"\b{re.escape(q)}\b", n):
            s = 70
        elif q in n:
            s = 60
        else:
            r = difflib.SequenceMatcher(None, q, n).ratio()
            if r < 0.82:
                continue
            s = 40 + 20 * r
        s += 8 if l["clase"] == "1" else 0          # cabeceras municipales primero
        s += 4 if l["_m"] == q else 0               # el poblado se llama como el municipio
        puntuados.append((s, l))
    puntuados.sort(key=lambda x: (-x[0], x[1]["nombre"]))
    salida = []
    for _, l in puntuados[:limite]:
        tipo = "Cabecera municipal" if l["clase"] == "1" else "Centro poblado"
        salida.append({"osm": f'dane{l["codigo"]}', "nombre": l["nombre"], "tipo": tipo, "es_rio": False,
                       "lat": l["lat"], "lon": l["lon"], "municipio": l["municipio"],
                       "departamento": l["departamento"], "pais": "Colombia", "origen": "dane",
                       "descripcion": f'{tipo} {l["nombre"]}, {l["municipio"]}, {l["departamento"]} '
                                      f'(código DIVIPOLA {l["codigo"]})'})
    return salida


# ---------------------------------------------------------------
# 2. OpenStreetMap: Nominatim y, de respaldo, Photon
# ---------------------------------------------------------------
def _json(r):
    """JSON de la respuesta; si el servicio devuelve una página de error o de límite de uso, un mensaje claro."""
    if r.status_code in (403, 429):
        raise RuntimeError(f"el servicio limitó las consultas (HTTP {r.status_code})")
    r.raise_for_status()
    try:
        return r.json()
    except ValueError:
        raise RuntimeError("el servicio respondió con una página que no es de datos (posible límite de uso)")


def buscar_nominatim(texto, solo_colombia, limite=10):
    params = {"q": texto, "format": "jsonv2", "addressdetails": 1, "limit": limite, "accept-language": "es",
              "polygon_geojson": 1, "polygon_threshold": 0.0005}
    if solo_colombia:
        params["countrycodes"] = "co"
    ultimo = None
    for intento in range(2):
        try:
            datos = _json(requests.get(URL_NOMINATIM, params=params, timeout=20, headers=AGENTE))
            break
        except Exception as e:
            ultimo = e
            time.sleep(1.2)
    else:
        raise ultimo
    salida = []
    for x in datos:
        cat, tipo = x.get("category"), x.get("type")
        if cat not in ("place", "boundary", "waterway") or x.get("addresstype") in ("state", "country", "region"):
            continue
        lat, lon = float(x["lat"]), float(x["lon"])
        if cat == "waterway":
            geo = x.get("geojson") or {}
            tramos = ([geo["coordinates"]] if geo.get("type") == "LineString" else
                      geo.get("coordinates", []) if geo.get("type") == "MultiLineString" else [])
            inicios = {tuple(t[0]) for t in tramos if t}
            finales = [tuple(t[-1]) for t in tramos if t and tuple(t[-1]) not in inicios]
            if finales:
                lon, lat = finales[0]
        a = x.get("address", {})
        salida.append({
            "osm": f'{x.get("osm_type", "")[:1]}{x.get("osm_id")}',
            "nombre": x.get("name") or x["display_name"].split(",")[0],
            "tipo": TIPOS_OSM.get(tipo, tipo), "es_rio": cat == "waterway", "lat": lat, "lon": lon,
            "municipio": a.get("city") or a.get("town") or a.get("village") or a.get("municipality")
                         or a.get("county") or x.get("name"),
            "departamento": a.get("state") or a.get("region") or "—", "pais": a.get("country") or "—",
            "origen": "nominatim", "descripcion": x["display_name"]})
    return salida


def _fin_de_tramo(osm_id):
    """Último nodo de una vía de OpenStreetMap (extremo aguas abajo de un tramo de río)."""
    r = requests.get(f"{URL_OSM_API}/way/{osm_id}/full.json", timeout=15, headers=AGENTE)
    js = _json(r)
    via = next(e for e in js["elements"] if e["type"] == "way")
    nodos = {e["id"]: (e["lat"], e["lon"]) for e in js["elements"] if e["type"] == "node"}
    return nodos[via["nodes"][-1]]


def _distancia_m(a, b):
    """Distancia aproximada (m) entre dos puntos (lat, lon) cercanos."""
    dy = (a[0] - b[0]) * 111_320.0
    dx = (a[1] - b[1]) * 111_320.0 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def desembocadura(osm_id, nombre=None, max_tramos=80, atras_m=500.0):
    """Sigue un río de OpenStreetMap aguas abajo, de tramo en tramo, por las vías que tienen el mismo nombre y
    empiezan donde termina la anterior (en OpenStreetMap los ríos se dibujan en el sentido del flujo), hasta
    donde se acaba: su desembocadura en otro río, un lago o el mar.

    Devuelve el punto final, el nombre de la corriente que lo recibe (si la hay) y un punto de cierre sobre el
    mismo río a atras_m metros aguas arriba del final: así el ajuste al cauce no salta al río que lo recibe."""
    via = _json(requests.get(f"{URL_OSM_API}/way/{osm_id}.json", timeout=15, headers=AGENTE))["elements"][0]
    nombre = nombre or (via.get("tags") or {}).get("name")
    cadena, vistos, receptor = [via], {via["id"]}, None
    for _ in range(max_tramos):
        fin = cadena[-1]["nodes"][-1]
        vias = _json(requests.get(f"{URL_OSM_API}/node/{fin}/ways.json", timeout=15, headers=AGENTE))["elements"]
        agua = [w for w in vias if w["id"] not in vistos and (w.get("tags") or {}).get("waterway")]
        sig = next((w for w in agua if w["tags"].get("name") == nombre and w["nodes"][0] == fin), None)
        if sig is None:
            receptor = next((w["tags"].get("name") for w in agua if w["tags"].get("name")
                             and w["tags"].get("name") != nombre), None)
            break
        cadena.append(sig)
        vistos.add(sig["id"])
    else:
        raise RuntimeError(f"el río tiene más de {max_tramos} tramos; se usa el final del tramo encontrado")
    # Coordenadas de los últimos tramos, de aguas abajo hacia aguas arriba, hasta juntar atras_m metros
    puntos = []
    for w in reversed(cadena):
        full = _json(requests.get(f"{URL_OSM_API}/way/{w['id']}/full.json", timeout=15, headers=AGENTE))
        nod = {e["id"]: (e["lat"], e["lon"]) for e in full["elements"] if e["type"] == "node"}
        coords = [nod[n] for n in w["nodes"] if n in nod]
        puntos += coords[::-1] if not puntos else coords[::-1][1:]
        largo = sum(_distancia_m(a, b) for a, b in zip(puntos, puntos[1:]))
        if largo >= atras_m:
            break
    final = puntos[0]
    cierre, recorrido = puntos[-1], 0.0
    for a, b in zip(puntos, puntos[1:]):
        d = _distancia_m(a, b)
        if recorrido + d >= atras_m:
            t = (atras_m - recorrido) / d
            cierre = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            break
        recorrido += d
    return {"final": final, "cierre": cierre, "receptor": receptor, "tramos": len(cadena), "nombre": nombre,
            "atras_m": min(atras_m, sum(_distancia_m(a, b) for a, b in zip(puntos, puntos[1:])))}


def buscar_photon(texto, solo_colombia, limite=10):
    params = {"q": texto, "limit": limite}
    if solo_colombia:
        params["bbox"] = ",".join(str(v) for v in CAJA_COLOMBIA)
    datos = _json(requests.get(URL_PHOTON, params=params, timeout=20, headers=AGENTE))
    salida, tramos = [], 0
    for f in datos.get("features", []):
        p = f.get("properties") or {}
        clave, valor = p.get("osm_key"), p.get("osm_value")
        es_rio = clave == "waterway" and valor in ("river", "stream", "canal")
        if not es_rio and clave not in ("place", "boundary"):
            continue
        if not es_rio and valor in ("state", "country", "region", "continent"):
            continue
        if solo_colombia and p.get("countrycode", "CO") != "CO":
            continue
        lon, lat = f["geometry"]["coordinates"][:2]
        nota = ""
        if es_rio and p.get("osm_type") == "W" and tramos < 6:
            tramos += 1
            try:
                lat, lon = _fin_de_tramo(p["osm_id"])
                nota = " Cierre en el último nodo del tramo."
            except Exception:
                nota = " Cierre en un punto intermedio del tramo (no se pudo leer su geometría)."
        salida.append({
            "osm": f'{p.get("osm_type", "")}{p.get("osm_id")}', "nombre": p.get("name") or texto,
            "tipo": TIPOS_OSM.get(valor, valor), "es_rio": es_rio, "lat": float(lat), "lon": float(lon),
            "municipio": p.get("city") or p.get("county") or p.get("name") or "—",
            "departamento": p.get("state") or "—", "pais": p.get("country") or "—", "origen": "photon",
            "descripcion": ", ".join(x for x in (p.get("name"), p.get("city"), p.get("county"), p.get("state"),
                                                 p.get("country")) if x) + "." + nota})
    return salida


# ---------------------------------------------------------------
# 3. Búsqueda combinada
# ---------------------------------------------------------------
def _cerca(a, b, km=1.5):
    return abs(a["lat"] - b["lat"]) < km / 111 and abs(a["lon"] - b["lon"]) < km / 111


def buscar(texto, solo_colombia, lugares_dane=None, limite=12):
    """Devuelve (lugares, fuentes usadas, avisos). En Colombia, los poblados salen del DANE y los ríos de
    OpenStreetMap; fuera de Colombia, todo de OpenStreetMap."""
    resultados, fuentes, avisos = [], [], []
    q = normalizar(texto.split(",")[0])
    pide_rio = q.split(" ")[0] in PALABRAS_RIO if q else False
    if solo_colombia and lugares_dane and not pide_rio:
        dane = buscar_dane(texto, lugares_dane)
        if dane:
            resultados += dane
            fuentes.append("dane")
    osm = []
    for nombre, funcion in (("nominatim", buscar_nominatim), ("photon", buscar_photon)):
        try:
            osm = funcion(texto, solo_colombia)
            fuentes.append(nombre)
            break
        except Exception as e:
            avisos.append(f"{'Nominatim' if nombre == 'nominatim' else 'Photon'} no respondió ({e}).")
    if resultados:  # con el DANE, de OpenStreetMap solo interesan los ríos y lo que el DANE no tenga
        osm = [o for o in osm if o["es_rio"] or not any(_cerca(o, d, 3) for d in resultados)]
    resultados += [o for o in osm if not any(_cerca(o, r) and o["es_rio"] == r["es_rio"] for r in resultados)]
    if pide_rio:
        resultados.sort(key=lambda r: not r["es_rio"])
    if not resultados and len(fuentes) == 0 and not lugares_dane:
        raise RuntimeError(" ".join(avisos) or "ningún servicio de búsqueda respondió")
    if any(f in fuentes for f in ("nominatim", "photon")):
        avisos = []  # si una fuente de OpenStreetMap respondió, no hace falta mostrar la falla de la otra
    return resultados[:limite], fuentes, avisos

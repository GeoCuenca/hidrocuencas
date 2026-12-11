"""
escena3d.py
-----------
Escena 3D de la simulación lluvia-escorrentía sobre el relieve real de la cuenca (WebGL puro, sin librerías).

Datos que se usan (todos calculados por la propia página, nada inventado):
  - Relieve: el mismo Copernicus DEM GLO-30 de la delimitación, recortado a la cuenca y reducido de resolución
    solo para dibujar.
  - Trayectorias de escorrentía: se eligen celdas al azar dentro de la cuenca y se sigue su dirección de flujo D8
    (la misma de la delimitación) hasta el punto de cierre. Las partículas viajan por esas trayectorias a la
    velocidad media v = L/Tc de la simulación, de modo que tardan lo mismo que el agua del modelo.
  - Caudal de cada tramo de río: hidrologia.simular_red (método NRCS por subcuenca).
  - Lluvia: hietograma de diseño (bloques alternos) y lluvia efectiva (número de curva).
  - Zona urbana (si la hay): urbano.para_escena (DANE MGN 2025; si no, IDEAM Corine o ESA WorldCover).
"""

import html
import json
import math

import numpy as np


def datos_escena(res, dem, lat_norte, lon_oeste, res_lat, res_lon, red_sim, umbral_canal_km2=0.5,
                 n_trayectorias=520, lado_max=250, semilla=7):
    red = res["_red"]
    cel, rec, area = red["celdas"], red["receptor"], red["area_km2"]
    cols = red["cols"]
    filas_dem, cols_dem = dem.shape
    r_cel, c_cel = cel // cols, cel % cols
    r0, r1, c0, c1 = int(r_cel.min()), int(r_cel.max()), int(c_cel.min()), int(c_cel.max())
    margen = max(10, int(0.08 * max(r1 - r0, c1 - c0)))
    r0, c0 = max(0, r0 - margen), max(0, c0 - margen)
    r1, c1 = min(filas_dem - 1, r1 + margen), min(cols_dem - 1, c1 + margen)
    nr, nc = r1 - r0 + 1, c1 - c0 + 1
    f = max(1, math.ceil(max(nr, nc) / lado_max))
    ny, nx = math.ceil(nr / f), math.ceil(nc / f)

    bloque = dem[r0:r1 + 1, c0:c1 + 1].astype("float64")
    bloque[bloque <= -9000] = np.nan
    relleno = np.full((ny * f, nx * f), np.nan)
    relleno[:nr, :nc] = bloque
    alturas = np.nanmean(relleno.reshape(ny, f, nx, f), axis=(1, 3))
    if np.isnan(alturas).any():
        alturas[np.isnan(alturas)] = np.nanmin(alturas)

    mascara = np.zeros((ny * f, nx * f))
    mascara[r_cel - r0, c_cel - c0] = 1.0
    frac = mascara.reshape(ny, f, nx, f).mean(axis=(1, 3))
    h_cuenca = alturas[frac > 0.5] if (frac > 0.5).any() else alturas.ravel()

    lat_c = lat_norte - (r0 + r1) / 2 * res_lat
    dx_m = f * res_lon * 111320 * math.cos(math.radians(lat_c))
    dy_m = f * res_lat * 110574

    def a_malla(fila, col):
        return round((col - c0 + 0.5) / f - 0.5, 2), round((fila - r0 + 0.5) / f - 0.5, 2)

    def latlon_a_malla(lat, lon):
        return a_malla((lat_norte - lat) / res_lat - 0.5, (lon - lon_oeste) / res_lon - 0.5)

    # Trayectorias D8 desde celdas al azar hasta el punto de cierre
    total = filas_dem * cols_dem
    receptor = np.full(total, -1, dtype=np.int64)
    receptor[cel] = rec
    area_full = np.zeros(total, dtype=np.float32)
    area_full[cel] = area
    salida = red["salida"]
    receptor[salida] = -1
    gen = np.random.default_rng(semilla)
    inicios = gen.choice(cel, size=min(n_trayectorias, cel.size), replace=False)
    trayectorias = []
    for i in inicios.tolist():
        camino = [i]
        while receptor[camino[-1]] >= 0 and len(camino) < 20000:
            camino.append(int(receptor[camino[-1]]))
        if len(camino) < 3:
            continue
        paso = max(1, math.ceil(len(camino) / 48))
        idx = list(range(0, len(camino), paso))
        if idx[-1] != len(camino) - 1:
            idx.append(len(camino) - 1)
        k_canal = next((n for n, j in enumerate(idx) if area_full[camino[j]] >= umbral_canal_km2), len(idx) - 1)
        puntos = []
        for j in idx:
            gx, gy = a_malla(camino[j] // cols, camino[j] % cols)
            puntos += [gx, gy]
        trayectorias.append({"p": puntos, "k": k_canal})

    piezas = [{"c": [list(latlon_a_malla(a, b)) for a, b in p["coords"]], "o": p["orden"]} for p in red_sim["piezas"]]
    return {
        "nx": nx, "ny": ny, "dx": round(dx_m, 2), "dy": round(dy_m, 2),
        "h": [int(round(v)) for v in alturas.ravel()],
        "m": [int(round(v * 100)) for v in frac.ravel()],
        "hmin": float(np.min(h_cuenca)), "hmax": float(np.max(h_cuenca)),
        "contorno": [list(latlon_a_malla(a, b)) for a, b in res["contorno"]],
        "cierre": list(latlon_a_malla(*res["cierre_ajustado"])),
        "tray": trayectorias,
        "piezas": piezas,
        "geo": {"lat_norte": lat_norte, "lon_oeste": lon_oeste, "res_lat": res_lat, "res_lon": res_lon,
                "r0": r0, "c0": c0, "f": f},
    }


def fin_animacion(sim):
    """Último instante que vale la pena animar: cuando, pasada la lluvia y el pico, el caudal directo en el cierre
    baja del 3 % de su pico (más un margen). Así la animación no gasta la mitad del tiempo en la cola."""
    q, base = sim["q"], sim["q"][0]
    pico = max(q) - base
    k_pico = q.index(max(q))
    k = len(q) - 1
    for j in range(max(k_pico, len(sim["hiet"])), len(q)):
        if q[j] - base <= 0.03 * pico:
            k = j
            break
    return min(len(q), k + 1 + max(2, (k + 1) // 10))


def html_escena(escena, sim, caudales, areas, velocidad_kmh, titulo, nota):
    datos = dict(escena)  # «geo» se usa para colocar la imagen satelital sobre el relieve
    n = fin_animacion(sim)
    datos["piezas"] = [dict(p, a=round(max(a, 1e-3), 3), q=[int(round(v * 100)) for v in q[:n]])
                       for p, q, a in zip(escena["piezas"], caudales, areas)]
    datos.update({
        "t": [round(t, 4) for t in sim["t_h"][:n]],
        "hiet": [round(x, 3) for x in sim["hiet"]],
        "pe": [round(x, 3) for x in sim["pe"]],
        "q_cierre": [round(q, 3) for q in sim["q"][:n]],
        "v": round(velocidad_kmh, 4),
        "titulo": titulo,
    })
    texto = json.dumps(datos, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    with open(__file__.replace("escena3d.py", "escena3d.html"), encoding="utf-8") as f:
        plantilla = f.read()
    return plantilla.replace("__DATOS__", texto).replace("__NOTA__", html.escape(nota, quote=False))

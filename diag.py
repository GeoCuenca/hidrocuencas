"""Diagnóstico temporal: busca puntos de cierre cuya cuenca tenga un área y una cota de cierre dadas."""
import io

import numpy as np
import streamlit as st

import delineacion as d


@st.cache_data(show_spinner=False)
def buscar(lat, lon, radio, area_obj, tol_area, cota_obj, tol_cota):
    dem, lat_n, lon_o, res_lat, res_lon, _ = d.descargar_dem(lat, lon, radio)
    filas, cols = dem.shape
    nod = (dem == -9999) | ~np.isfinite(dem)
    dem = np.where(nod, np.nanmax(np.where(nod, np.nan, dem)) + 1000, dem)
    lats = lat_n - (np.arange(filas) + 0.5) * res_lat
    dy = res_lat * d.METROS_POR_GRADO
    dx_fila = res_lon * d.METROS_POR_GRADO * np.cos(np.radians(lats))
    area_celda = dx_fila * dy
    lleno = d.rellenar_depresiones(dem, nod)
    rec = d.direccion_d8(lleno, dx_fila, dy)
    acum, orden = d.acumulacion(lleno, rec)
    area = (acum.reshape(filas, cols) * area_celda[:, None] / 1e6).ravel()
    z = dem.ravel()
    cand = np.nonzero((np.abs(area - area_obj) <= tol_area) & (np.abs(z - cota_obj) <= tol_cota))[0]
    # una sola celda por cauce: la de área más parecida
    grupos = {}
    for i in cand.tolist():
        j = i
        while rec[j] >= 0 and area[rec[j]] <= area_obj + tol_area:
            j = rec[j]
        clave = int(rec[j]) if rec[j] >= 0 else j
        if clave not in grupos or abs(area[i] - area_obj) < abs(area[grupos[clave]] - area_obj):
            grupos[clave] = i
    # donantes en formato CSR para recorrer cada cuenca hacia arriba sin recorrer todo el DEM
    n = filas * cols
    validos = np.nonzero(rec >= 0)[0]
    orden_r = validos[np.argsort(rec[validos], kind="stable")]
    inicio = np.searchsorted(rec[orden_r], np.arange(n + 1))
    salida = []
    for i in grupos.values():
        pila, celdas = [i], [i]
        while pila:
            k = pila.pop()
            hijos = orden_r[inicio[k]:inicio[k + 1]].tolist()
            pila.extend(hijos)
            celdas.extend(hijos)
        en = np.zeros(n, dtype=bool)
        en[celdas] = True
        m = en.reshape(filas, cols)
        rr, cc = np.nonzero(m)
        r0, c0 = i // cols, i % cols
        alto = (rr.max() - rr.min() + 1) * dy / 1000
        ancho = (cc.max() - cc.min() + 1) * dx_fila[r0] / 1000
        sub = m[rr.min():rr.max() + 1, cc.min():cc.max() + 1]
        salida.append({
            "lat": round(float(lat_n - (r0 + 0.5) * res_lat), 5), "lon": round(float(lon_o + (c0 + 0.5) * res_lon), 5),
            "area": round(float(area[i]), 2), "cota_cierre": round(float(z[i]), 1),
            "cota_max": round(float(dem[m].max()), 1), "alto_NS_km": round(float(alto), 2),
            "ancho_EO_km": round(float(ancho), 2),
            "cierre_desde_norte": round(float((r0 - rr.min()) / max(1, rr.max() - rr.min())), 2),
            "mascara": sub, "fila_cierre": int(r0 - rr.min()), "col_cierre": int(c0 - cc.min()),
        })
    return salida


def run():
    q = st.query_params
    lat, lon = float(q.get("lat", 6.32)), float(q.get("lon", -72.82))
    radio = float(q.get("radio", 0.12))
    area_obj, tol_area = float(q.get("area", 15.75)), float(q.get("tola", 1.5))
    cota, tol_cota = float(q.get("cota", 2007)), float(q.get("tolc", 40))
    res = buscar(lat, lon, radio, area_obj, tol_area, cota, tol_cota)
    st.write(f"{len(res)} candidatos")
    from PIL import Image
    cmax = float(q.get("cmax", 3107))
    def puntaje(c):
        return (abs(c["area"] - area_obj) / area_obj + abs(c["cota_max"] - cmax) / 200
                + max(0, 2.2 - c["alto_NS_km"] / c["ancho_EO_km"]) * 0.5 + c["cierre_desde_norte"])
    res = sorted(res, key=puntaje)[: int(q.get("top", 8))]
    for c in res:
        info = {k: v for k, v in c.items() if k != "mascara"}
        st.text(str(info))
        img = (c["mascara"] * 255).astype("uint8")
        im = Image.fromarray(img).convert("RGB")
        im.putpixel((c["col_cierre"], c["fila_cierre"]), (255, 0, 0))
        buf = io.BytesIO()
        im.resize((im.width * 2, im.height * 2)).save(buf, format="PNG")
        st.image(buf.getvalue())

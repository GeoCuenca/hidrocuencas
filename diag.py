"""Diagnóstico temporal: ¿la cuenca del equipo es la cuenca automática recortada por el borde de un DEM?"""
import io

import numpy as np
import streamlit as st

import delineacion as d

COTAS_EQUIPO = [2007.495 + 100 * k for k in range(12)]
AREA_EQUIPO_M2 = [836710.2, 3530784.9, 6181467.7, 8223719.7, 10353699, 12010139.9, 13338311.2, 14316516.9,
                  14971169.5, 15407919.1, 15688080.2, 15748451.6]


@st.cache_data(show_spinner=False)
def preparar(lat, lon, radio, radio_snap_m):
    dem, lat_n, lon_o, res_lat, res_lon, _ = d.descargar_dem(lat, lon, radio)
    filas, cols = dem.shape
    nod = (dem == -9999) | ~np.isfinite(dem)
    dem = np.where(nod, np.nanmax(np.where(nod, np.nan, dem)) + 1000, dem)
    lats = lat_n - (np.arange(filas) + 0.5) * res_lat
    lons = lon_o + (np.arange(cols) + 0.5) * res_lon
    dy = res_lat * d.METROS_POR_GRADO
    dx_fila = res_lon * d.METROS_POR_GRADO * np.cos(np.radians(lats))
    area_celda = dx_fila * dy
    lleno = d.rellenar_depresiones(dem, nod)
    rec = d.direccion_d8(lleno, dx_fila, dy)
    acum, orden = d.acumulacion(lleno, rec)
    r0, c0 = int((lat_n - lat) / res_lat), int((lon - lon_o) / res_lon)
    rad = max(1, int(round(radio_snap_m / dy)))
    v = acum.reshape(filas, cols)[r0 - rad:r0 + rad + 1, c0 - rad:c0 + rad + 1]
    vr, vc = np.unravel_index(np.argmax(v), v.shape)
    sal = (r0 - rad + vr) * cols + (c0 - rad + vc)
    en = np.zeros(filas * cols, dtype=bool)
    en[sal] = True
    for i in orden[::-1].tolist():
        j = rec[i]
        if i != sal and j >= 0 and en[j]:
            en[i] = True
    return en.reshape(filas, cols), dem, area_celda, lats, lons, divmod(sal, cols)


def curva(mascara, dem, area_celda):
    a = (mascara * area_celda[:, None])
    return [float(a[(dem <= c) & mascara].sum()) for c in COTAS_EQUIPO], float(a.sum())


def run():
    q = st.query_params
    lat, lon = float(q.get("lat", 6.34823)), float(q.get("lon", -72.81681))
    m, dem, ac, lats, lons, (rs, cs) = preparar(lat, lon, float(q.get("radio", 0.16)), 30.0)
    st.write(f"Cuenca completa: {float((m * ac[:, None]).sum()) / 1e6:.2f} km², "
             f"cierre {lats[rs]:.5f}, {lons[cs]:.5f}, cota {dem[rs, cs]:.1f} m")
    filas = np.nonzero(m.any(axis=1))[0]
    objetivo = 15748451.6
    # Recorte por el sur (borde inferior de un DEM): se buscan los límites que dejan 15,75 km²
    resultados = []
    for r_cut in range(filas.min() + 1, filas.max() + 1):
        mm = m.copy()
        mm[r_cut:, :] = False
        a = float((mm * ac[:, None]).sum())
        if a >= objetivo:
            ac_eq, tot = curva(mm, dem, ac)
            err = np.abs(np.array(ac_eq) / tot - np.array(AREA_EQUIPO_M2) / AREA_EQUIPO_M2[-1])
            resultados.append(("sur", lats[r_cut], a, float(dem[mm].min()), float(dem[mm].max()), float(err.max()),
                               [round(x / 1e6, 2) for x in ac_eq]))
            break
    for nombre, *datos in resultados:
        st.text(f"Recorte {nombre} en lat {datos[0]:.5f}: área {datos[1] / 1e6:.2f} km², cotas {datos[2]:.1f}–{datos[3]:.1f} m, "
                f"máxima diferencia de la curva acumulada {datos[4] * 100:.1f} puntos %")
        st.text("Clases (m):    " + " ".join(f"{c:7.0f}" for c in COTAS_EQUIPO))
        st.text("Recorte km²:   " + " ".join(f"{x:7.2f}" for x in datos[5]))
        st.text("Equipo km²:    " + " ".join(f"{x / 1e6:7.2f}" for x in AREA_EQUIPO_M2))
    # Recorte rectangular (sur, oriente y occidente): sumas acumuladas por clase de cota
    clases = [(dem <= c) for c in COTAS_EQUIPO] + [dem > COTAS_EQUIPO[-1]]
    pref = []
    for cl in clases:
        z = (m & cl) * ac[:, None]
        p = np.zeros((z.shape[0] + 1, z.shape[1] + 1))
        p[1:, 1:] = z.cumsum(0).cumsum(1)
        pref.append(p)
    pref = np.stack(pref)
    top = int(filas.min())
    cols_m = np.nonzero(m.any(axis=0))[0]
    mejores = []
    paso = 2
    for rb in range(rs + 3, int(filas.max()) + 2, paso):
        cw = np.arange(cols_m.min(), cs + 1, paso)
        ce = np.arange(cs + 1, cols_m.max() + 2, paso)
        W, E = np.meshgrid(cw, ce, indexing="ij")
        caja = pref[:, rb, E] - pref[:, top, E] - pref[:, rb, W] + pref[:, top, W]
        area = caja[11]
        arriba = caja[12]
        ok = (np.abs(area - objetivo) / objetivo < 0.03) & (arriba < 0.05e6)
        if ok.any():
            frac = caja[:12] / np.where(area > 0, area, 1)
            err = np.abs(frac - (np.array(AREA_EQUIPO_M2) / AREA_EQUIPO_M2[-1])[:, None, None]).max(axis=0)
            err = np.where(ok, err, 9)
            k = np.unravel_index(np.argmin(err), err.shape)
            mejores.append((float(err[k]), float(lats[rb - 1]), float(lons[W[k]]), float(lons[E[k] - 1]),
                            float(area[k]), [round(float(x) / 1e6, 2) for x in caja[:12, k[0], k[1]]]))
    mejores.sort()
    st.text(f"Recortes rectangulares que dejan 15,75 km² (±3 %) sin cotas sobre 3107,5 m: {len(mejores)} filas con solución")
    for e, la, lo_w, lo_e, a_, curva_k in mejores[:3]:
        st.text(f"Error {e * 100:.1f} puntos %: sur {la:.5f}, oeste {lo_w:.5f}, este {lo_e:.5f}, área {a_ / 1e6:.2f} km²")
        st.text("Recorte km²:   " + " ".join(f"{x:7.2f}" for x in curva_k))
    # Imagen de la cuenca completa con el recorte
    from PIL import Image
    sub = m[filas.min():filas.max() + 1]
    cc = np.nonzero(m.any(axis=0))[0]
    sub = sub[:, cc.min():cc.max() + 1]
    img = np.stack([sub * 200] * 3, axis=-1).astype("uint8")
    if resultados:
        r_cut = int(np.argmin(np.abs(lats - resultados[0][1]))) - filas.min()
        img[max(0, r_cut), :, :] = [255, 0, 0]
    buf = io.BytesIO()
    Image.fromarray(img).resize((sub.shape[1] * 2, sub.shape[0] * 2)).save(buf, format="PNG")
    st.image(buf.getvalue())

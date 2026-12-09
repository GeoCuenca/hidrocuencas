"""
variabilidad.py
---------------
Variabilidad climática interanual de una cuenca: precipitación, temperatura y radiación solar año por año.

Datos
  - Precipitación: NASA GPM IMERG diario (0,1°, calibrado con pluviómetros), servido por la API diaria de NASA POWER
    (IMERG_PRECTOT), promediado sobre las celdas de la cuenca y sumado por mes. No se usa la precipitación de MERRA-2
    (PRECTOTCORR) porque en los Andes colombianos da años implausibles (p. ej. 1,0 mm/día en 2021 en Onzaga).
  - Temperatura y radiación: NASA POWER, API mensual y anual (temporal/monthly/point), T2M (°C, MERRA-2, desde 1981) y
    ALLSKY_SFC_SW_DWN (MJ/m²/día, CERES/SRB, desde 1984). Se usan solo años completos (12 meses con dato).
  - NOAA Climate Prediction Center, Índice Oceánico de El Niño (ONI), anomalía de la temperatura del mar en la región
    Niño 3.4 en trimestres móviles.

Métodos
  - Precipitación mensual = suma de la lluvia diaria IMERG del mes (si faltan 1 o 2 días, la suma se escala por días
    del mes / días con dato; con más faltantes el mes no cuenta); anual = suma de los 12 meses.
  - Temperatura y radiación anuales = promedio de los 12 meses ponderado por los días de cada mes.
  - Normal climatológica 1991–2020 (periodo de referencia de la OMM, 2017), con los años de ese periodo que tienen
    dato (para IMERG, desde 1999). Anomalía = valor − normal.
  - Tendencia: pendiente de Sen (1968) y prueba de Mann-Kendall (Mann, 1945; Kendall, 1975) con la varianza
    corregida por empates; nivel de significancia del 5 % (bilateral).
  - Episodios de El Niño y La Niña según la NOAA CPC: ONI ≥ +0,5 °C (o ≤ −0,5 °C) en al menos 5 trimestres móviles
    seguidos. Un año se clasifica como El Niño o La Niña si 6 meses o más del año calendario caen dentro de un episodio
    (criterio de GeoCuenca para resumir por año; el mes de cada trimestre es su mes central).
"""

import calendar
import math
import statistics

import pandas as pd
import requests

URL_POWER = "https://power.larc.nasa.gov/api/temporal/monthly/point"
URL_ONI = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
NORMAL = (1991, 2020)
VARIABLES = {
    "precipitacion": {"nombre": "Precipitación", "unidad": "mm", "columna": "Precipitación (mm)", "decimales": 0},
    "temperatura": {"nombre": "Temperatura media", "unidad": "°C", "columna": "Temperatura (°C)", "decimales": 2},
    "radiacion": {"nombre": "Radiación solar", "unidad": "kWh/m²/día", "columna": "Radiación (kWh/m²/día)",
                  "decimales": 2},
}
FUENTES = {
    "power": ("NASA Langley Research Center, POWER Project — API mensual y anual (MERRA-2 para temperatura; CERES/SRB "
              "para radiación)", "https://power.larc.nasa.gov/docs/services/api/temporal/monthly/"),
    "imerg": ("NASA GPM IMERG, precipitación diaria a 0,1° (API diaria de NASA POWER, IMERG_PRECTOT)",
              "https://gpm.nasa.gov/data/imerg"),
    "oni": ("NOAA Climate Prediction Center — Oceanic Niño Index (ONI), ERSST.v5, normales que se actualizan cada 5 años",
            "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/ensostuff/ONI_v5.php"),
}
REFERENCIAS = [
    "Kendall, M. G. (1975). Rank Correlation Methods. Charles Griffin, Londres.",
    "Mann, H. B. (1945). Nonparametric tests against trend. Econometrica, 13(3), 245–259.",
    "Sen, P. K. (1968). Estimates of the regression coefficient based on Kendall's tau. "
    "Journal of the American Statistical Association, 63(324), 1379–1389.",
    "OMM (2017). Directrices de la OMM sobre el cálculo de las normales climáticas (OMM-N° 1203). Ginebra.",
    "NOAA CPC. Cold & Warm Episodes by Season (ONI). "
    "https://origin.cpc.ncep.noaa.gov/products/analysis_monitoring/ensostuff/ONI_v5.php",
    "NASA POWER. Monthly & Annual API. https://power.larc.nasa.gov/docs/services/api/temporal/monthly/",
    "Huffman, G. J. et al. (2019). GPM IMERG Final Precipitation L3 1 day 0.1 degree x 0.1 degree V06/V07. "
    "NASA GES DISC. https://gpm.nasa.gov/data/imerg",
]
_TRIMESTRES = ["DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ"]


def url_power(lat, lon, inicio, fin):
    return (f"{URL_POWER}?parameters=PRECTOTCORR,T2M,ALLSKY_SFC_SW_DWN&community=AG"
            f"&longitude={lon:.4f}&latitude={lat:.4f}&start={inicio}&end={fin}&format=JSON")


def mensual_power(lat, lon, inicio=1981, fin=None):
    """Serie mensual (DataFrame: anio, mes, precipitación, temperatura, radiación) y la URL de la consulta.
    Los meses sin dato (valor de relleno −999) quedan vacíos."""
    import datetime
    fin = fin or datetime.date.today().year - 1
    url = url_power(lat, lon, inicio, fin)
    r = requests.get(url, timeout=90)
    if r.status_code == 422 and fin > inicio + 1:  # el último año todavía no está publicado
        return mensual_power(lat, lon, inicio, fin - 1)
    r.raise_for_status()
    js = r.json()
    p = js["properties"]["parameter"]
    unidades = js.get("parameters", {})
    f_rad = 1 / 3.6 if "MJ" in unidades.get("ALLSKY_SFC_SW_DWN", {}).get("units", "MJ") else 1.0
    relleno = js.get("header", {}).get("fill_value", -999)
    filas = []
    for clave in sorted(p["T2M"]):
        mes = int(clave[4:])
        if mes > 12:  # «13» es el valor anual de POWER; aquí se recalcula
            continue
        anio = int(clave[:4])

        def v(par):
            x = p.get(par, {}).get(clave)
            return None if x is None or x <= relleno + 1 else float(x)

        dias = calendar.monthrange(anio, mes)[1]
        pr, t, rad = v("PRECTOTCORR"), v("T2M"), v("ALLSKY_SFC_SW_DWN")
        filas.append({"anio": anio, "mes": mes, "dias": dias,
                      "Precipitación (mm)": None if pr is None else pr * dias,
                      "Temperatura (°C)": t,
                      "Radiación (kWh/m²/día)": None if rad is None else rad * f_rad})
    return pd.DataFrame(filas), url


def precipitacion_mensual(diaria):
    """Totales mensuales (DataFrame: anio, mes, Precipitación (mm)) a partir de {'AAAAMMDD': mm}.
    Un mes cuenta si le faltan como máximo 2 días; en ese caso el total se escala por días del mes / días con dato."""
    grupos = {}
    for d, v in diaria.items():
        grupos.setdefault((int(d[:4]), int(d[4:6])), []).append(v)
    filas = []
    for (a, m), vals in sorted(grupos.items()):
        dias = calendar.monthrange(a, m)[1]
        if len(vals) >= dias - 2:
            filas.append({"anio": a, "mes": m, "Precipitación (mm)": float(sum(vals)) * dias / len(vals)})
    return pd.DataFrame(filas, columns=["anio", "mes", "Precipitación (mm)"])


def unir_precipitacion(mensual, precip):
    """Reemplaza la precipitación de POWER-MERRA-2 por la de IMERG (vacía en los meses sin IMERG)."""
    base = mensual.drop(columns=["Precipitación (mm)"]).merge(precip, on=["anio", "mes"], how="outer")
    base["dias"] = [calendar.monthrange(int(a), int(m))[1] for a, m in zip(base["anio"], base["mes"])]
    return base.sort_values(["anio", "mes"]).reset_index(drop=True)


def anios_normal(serie_anual, columna, periodo=NORMAL):
    s = serie_anual[(serie_anual["anio"] >= periodo[0]) & (serie_anual["anio"] <= periodo[1])
                    & serie_anual[columna].notna()]["anio"]
    return (int(s.min()), int(s.max())) if len(s) else None


def anual(df):
    """Valores anuales; un año queda vacío en una variable si le falta algún mes."""
    filas = []
    for anio, g in df.groupby("anio"):
        fila = {"anio": int(anio)}
        for var, cfg in VARIABLES.items():
            col = cfg["columna"]
            ok = g[col].notna().sum() == 12
            if not ok:
                fila[col] = None
            elif var == "precipitacion":
                fila[col] = float(g[col].sum())
            else:
                fila[col] = float((g[col] * g["dias"]).sum() / g["dias"].sum())
        filas.append(fila)
    return pd.DataFrame(filas)


def normal(serie_anual, columna, periodo=NORMAL):
    s = serie_anual[(serie_anual["anio"] >= periodo[0]) & (serie_anual["anio"] <= periodo[1])][columna].dropna()
    return float(s.mean()) if len(s) else None, len(s)


def sen_mann_kendall(anios, valores):
    """Pendiente de Sen (unidades por año), ordenada para dibujar la recta y prueba de Mann-Kendall (bilateral)."""
    pares = [(a, v) for a, v in zip(anios, valores) if v is not None and not (isinstance(v, float) and math.isnan(v))]
    n = len(pares)
    if n < 8:
        return None
    x = [a for a, _ in pares]
    y = [v for _, v in pares]
    sen = statistics.median((y[j] - y[i]) / (x[j] - x[i]) for i in range(n) for j in range(i + 1, n) if x[j] != x[i])
    ordenada = statistics.median(yi - sen * xi for xi, yi in zip(x, y))
    s = sum((1 if y[j] > y[i] else -1 if y[j] < y[i] else 0) for i in range(n) for j in range(i + 1, n))
    empates = pd.Series(y).value_counts()
    var = (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in empates if t > 1)) / 18
    z = 0.0 if s == 0 else (s - 1) / math.sqrt(var) if s > 0 else (s + 1) / math.sqrt(var)
    p = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
    return {"sen": sen, "ordenada": ordenada, "s": s, "z": z, "p": p, "n": n, "significativa": p < 0.05}


def oni():
    """Serie mensual del ONI (DataFrame: anio, mes, oni, fase) con la fase del episodio según la NOAA CPC."""
    r = requests.get(URL_ONI, timeout=60)
    r.raise_for_status()
    filas = []
    for linea in r.text.splitlines():
        partes = linea.split()
        if len(partes) == 4 and partes[0] in _TRIMESTRES:
            filas.append({"anio": int(partes[1]), "mes": _TRIMESTRES.index(partes[0]) + 1, "oni": float(partes[3])})
    df = pd.DataFrame(filas).sort_values(["anio", "mes"]).reset_index(drop=True)
    fase = ["Neutral"] * len(df)
    for umbral, nombre in ((0.5, "El Niño"), (-0.5, "La Niña")):
        cumple = (df["oni"] >= umbral) if umbral > 0 else (df["oni"] <= umbral)
        i = 0
        while i < len(df):
            if cumple.iloc[i]:
                j = i
                while j < len(df) and cumple.iloc[j]:
                    j += 1
                if j - i >= 5:
                    for k in range(i, j):
                        fase[k] = nombre
                i = j
            else:
                i += 1
    df["fase"] = fase
    return df


def fase_anual(df_oni):
    """Fase de cada año calendario: El Niño o La Niña si 6 meses o más caen en un episodio; si no, Neutral."""
    salida = {}
    for anio, g in df_oni.groupby("anio"):
        if len(g) < 12:
            continue
        nino, nina = int((g["fase"] == "El Niño").sum()), int((g["fase"] == "La Niña").sum())
        salida[int(anio)] = ("El Niño" if nino >= 6 else "La Niña" if nina >= 6 else "Neutral", nino, nina)
    return salida


def resumen_enso(serie_anual, fases, columna, norm):
    """Anomalía media de la variable en los años de cada fase."""
    filas = []
    for f in ("El Niño", "Neutral", "La Niña"):
        anios = [a for a, (fa, _, _) in fases.items() if fa == f]
        vals = serie_anual[serie_anual["anio"].isin(anios)][columna].dropna()
        if len(vals) and norm is not None:
            filas.append({"Fase": f, "Años": len(vals), "Media": float(vals.mean()),
                          "Anomalía media": float(vals.mean() - norm),
                          "% de la normal": float(100 * vals.mean() / norm) if norm else None,
                          "Lista": ", ".join(str(a) for a in sorted(serie_anual[serie_anual["anio"].isin(anios)
                                                                                & serie_anual[columna].notna()]["anio"]))})
    return filas

"""
hidrologia.py
-------------
Curvas IDF y simulación lluvia-escorrentía para cualquier cuenca de GeoCuenca.

Cadena de cálculo (cada paso con su referencia, para que se pueda verificar):
    1. Lluvia diaria satelital NASA GPM IMERG (0,1°), servida por la API diaria de NASA POWER,
       promediada sobre las celdas que caen dentro de la cuenca.
    2. Serie de máximos anuales de lluvia diaria -> máximo de 24 h con el factor 1,13 (Weiss, 1964; OMM, 2009).
    3. Ajuste de Gumbel por momentos (Chow, Maidment y Mays, 1988) y prueba de Kolmogorov-Smirnov.
    4. Desagregación a duraciones menores con Dyck y Peschke: P_D = P_24h · (D/1440)^0,25.
    5. Ecuación IDF ajustada por regresión: i = K · T^m / D^n.
    6. Tormenta de diseño por bloques alternos (Chow et al., 1988).
    7. Lluvia efectiva con el número de curva del NRCS (USDA, 1986, TR-55; NRCS, NEH-630 cap. 10).
    8. Hidrograma unitario adimensional del NRCS (NEH-630 cap. 16) y convolución.
"""

import math

import numpy as np
import requests

# ---------------------------------------------------------------
# 1. LLUVIA DIARIA SATELITAL (NASA GPM IMERG vía NASA POWER)
# ---------------------------------------------------------------
API_DIARIA = "https://power.larc.nasa.gov/api/temporal/daily/point"
INICIO_IMERG = "19980601"
FUENTE_IMERG = ("NASA GPM IMERG (Integrated Multi-satellitE Retrievals for GPM), precipitación diaria a 0,1°, "
                "servida por la API diaria de NASA POWER (parámetro IMERG_PRECTOT, día UTC)")
LICENCIA_IMERG = "Datos de NASA de acceso libre; citar «NASA GPM IMERG» y «NASA POWER Project»"
ENLACE_IMERG = "https://gpm.nasa.gov/data/imerg"


def url_serie(lat, lon, fin):
    return (f"{API_DIARIA}?parameters=IMERG_PRECTOT&community=AG&longitude={lon:.2f}&latitude={lat:.2f}"
            f"&start={INICIO_IMERG}&end={fin}&format=JSON&time-standard=UTC")


def serie_diaria(lat, lon, fin):
    """Lluvia diaria (mm) de la celda IMERG que contiene el punto. Devuelve ({'AAAAMMDD': mm}, url)."""
    url = url_serie(lat, lon, fin)
    r = requests.get(url, timeout=90)
    r.raise_for_status()
    datos = r.json()["properties"]["parameter"]["IMERG_PRECTOT"]
    return {k: float(v) for k, v in datos.items() if v is not None and v > -998}, url


def _dentro(lat, lon, poligono):
    """Punto dentro de polígono (regla del rayo). poligono = [(lat, lon), ...]."""
    dentro, n = False, len(poligono)
    for i in range(n):
        (y1, x1), (y2, x2) = poligono[i], poligono[(i + 1) % n]
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            dentro = not dentro
    return dentro


def celdas_imerg(contorno, maximo=9):
    """Centros de las celdas IMERG (malla de 0,1° con centros en x,x5) que caen dentro de la cuenca.
    Si ninguna cae dentro (cuenca más pequeña que una celda), se usa la celda que contiene el centroide."""
    lats = [p[0] for p in contorno]
    lons = [p[1] for p in contorno]
    cen = (sum(lats) / len(lats), sum(lons) / len(lons))

    def centro(x):
        return math.floor(x * 10) / 10 + 0.05

    celdas = []
    la = centro(min(lats))
    while la <= max(lats) + 1e-9:
        lo = centro(min(lons))
        while lo <= max(lons) + 1e-9:
            if _dentro(la, lo, contorno):
                celdas.append((round(la, 2), round(lo, 2)))
            lo += 0.1
        la += 0.1
    if not celdas:
        celdas = [(round(centro(cen[0]), 2), round(centro(cen[1]), 2))]
    if len(celdas) > maximo:  # cuencas grandes: muestra repartida de forma uniforme
        paso = len(celdas) / maximo
        celdas = [celdas[int(i * paso)] for i in range(maximo)]
    return celdas, cen


def promedio_areal(series):
    """Promedio diario de varias celdas, solo en los días en que todas tienen dato."""
    comunes = set(series[0])
    for s in series[1:]:
        comunes &= set(s)
    return {d: sum(s[d] for s in series) / len(series) for d in sorted(comunes)}


def maximos_anuales(diaria, dias_minimos=330):
    """Máximo de lluvia diaria de cada año con al menos «dias_minimos» días con dato."""
    por_anio = {}
    for d, v in diaria.items():
        por_anio.setdefault(int(d[:4]), []).append((v, d))
    salida = []
    for anio in sorted(por_anio):
        vals = por_anio[anio]
        if len(vals) >= dias_minimos:
            v, d = max(vals)
            salida.append({"anio": anio, "fecha": f"{d[:4]}-{d[4:6]}-{d[6:]}", "mm": round(v, 2), "dias": len(vals)})
    return salida


# ---------------------------------------------------------------
# 2. ANÁLISIS DE FRECUENCIA (GUMBEL)
# ---------------------------------------------------------------
FACTOR_24H = 1.13  # lluvia de un día fijo de observación -> máximo de 24 h móviles (Weiss, 1964; OMM-N.º 1045, 2009)
EULER = 0.5772156649
PERIODOS = (2, 5, 10, 25, 50, 100)

# Valores críticos de Kolmogorov-Smirnov para α = 0,05 (Massey, 1951); para n > 35 se usa 1,36/√n
KS_CRITICO = {5: 0.565, 10: 0.410, 15: 0.338, 20: 0.294, 25: 0.270, 30: 0.240, 35: 0.230}


def gumbel(valores):
    """Ajuste de Gumbel (máximos) por el método de momentos. Devuelve parámetros y prueba K-S."""
    x = np.asarray(valores, dtype=float)
    n = len(x)
    media, desv = float(x.mean()), float(x.std(ddof=1))
    alfa = math.sqrt(6) * desv / math.pi
    u = media - EULER * alfa
    # Prueba de Kolmogorov-Smirnov con posiciones de graficación de Weibull m/(n+1)
    orden = np.sort(x)
    f_emp = np.arange(1, n + 1) / (n + 1)
    f_teo = np.exp(-np.exp(-(orden - u) / alfa))
    d_max = float(np.max(np.abs(f_emp - f_teo)))
    if n > 35:
        critico = 1.36 / math.sqrt(n)
    else:
        claves = sorted(KS_CRITICO)
        n_ = min(max(n, claves[0]), claves[-1])
        i = max(k for k in claves if k <= n_)
        j = min(k for k in claves if k >= n_)
        critico = KS_CRITICO[i] if i == j else KS_CRITICO[i] + (KS_CRITICO[j] - KS_CRITICO[i]) * (n_ - i) / (j - i)
    return {"n": n, "media": media, "desv": desv, "alfa": alfa, "u": u,
            "ks_d": d_max, "ks_critico": critico, "ks_acepta": bool(d_max < critico),
            "empirica": list(zip(orden.tolist(), f_emp.tolist(), f_teo.tolist()))}


def gumbel_cuantil(g, T):
    """Valor con periodo de retorno T (años): x_T = u − α·ln(−ln(1 − 1/T))."""
    return g["u"] - g["alfa"] * math.log(-math.log(1 - 1 / T))


# ---------------------------------------------------------------
# 3. CURVAS IDF
# ---------------------------------------------------------------
DURACIONES_MIN = (5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 360, 480, 720, 1080, 1440)


def dyck_peschke(p24, duracion_min):
    """Lluvia máxima de duración D (min) a partir de la de 24 h: P_D = P_24h · (D/1440)^0,25."""
    return p24 * (duracion_min / 1440) ** 0.25


def tabla_idf(p24_por_T, duraciones=DURACIONES_MIN):
    """Intensidades (mm/h) por duración y periodo de retorno con Dyck y Peschke."""
    filas = []
    for d in duraciones:
        fila = {"Duración (min)": d}
        for T, p24 in p24_por_T.items():
            fila[f"T = {T} años"] = round(dyck_peschke(p24, d) * 60 / d, 2)
        filas.append(fila)
    return filas


def ajustar_idf(p24_por_T, duraciones=DURACIONES_MIN):
    """Regresión lineal múltiple sobre logaritmos: ln i = ln K + m·ln T − n·ln D  (D en minutos)."""
    X, y = [], []
    for T, p24 in p24_por_T.items():
        for d in duraciones:
            i = dyck_peschke(p24, d) * 60 / d
            X.append([1.0, math.log(T), math.log(d)])
            y.append(math.log(i))
    X, y = np.asarray(X), np.asarray(y)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ coef
    r2 = 1 - float(((y - pred) ** 2).sum()) / float(((y - y.mean()) ** 2).sum())
    return {"K": float(math.exp(coef[0])), "m": float(coef[1]), "n": float(-coef[2]), "c": 0.0, "r2": r2}


def intensidad(eq, T, duracion_min):
    """i (mm/h) = K · T^m / (D + c)^n, con D en minutos."""
    return eq["K"] * T ** eq["m"] / (duracion_min + eq.get("c", 0.0)) ** eq["n"]


# ---------------------------------------------------------------
# 4. TORMENTA DE DISEÑO, PÉRDIDAS Y CAUDAL
# ---------------------------------------------------------------
def bloques_alternos(eq, T, duracion_min, dt_min):
    """Hietograma por bloques alternos: el bloque mayor va al centro y los demás se alternan a la derecha
    y a la izquierda (Chow, Maidment y Mays, 1988, sección 14.4). Devuelve la lámina de cada intervalo (mm)."""
    n = int(round(duracion_min / dt_min))
    acum = [intensidad(eq, T, k * dt_min) * k * dt_min / 60 for k in range(1, n + 1)]
    bloques = [acum[0]] + [acum[k] - acum[k - 1] for k in range(1, n)]
    bloques = sorted(bloques, reverse=True)
    hiet = [0.0] * n
    centro = (n - 1) // 2
    for k, b in enumerate(bloques):
        desplaz = (k + 1) // 2
        pos = centro + desplaz if k % 2 == 1 else centro - desplaz
        hiet[min(max(pos, 0), n - 1)] += b
    return hiet


def cn_por_humedad(cn2, condicion):
    """Número de curva para la condición de humedad antecedente I, II o III (Chow et al., 1988, ec. 5.5.6 y 5.5.7)."""
    if condicion == "I":
        return 4.2 * cn2 / (10 - 0.058 * cn2)
    if condicion == "III":
        return 23 * cn2 / (10 + 0.13 * cn2)
    return float(cn2)


def lluvia_efectiva(hiet, cn):
    """Lluvia efectiva de cada intervalo con el método del número de curva (λ = 0,2):
    S = 25400/CN − 254 (mm), Ia = 0,2·S, Pe = (P − Ia)² / (P − Ia + S) para P > Ia."""
    S = 25400 / cn - 254
    Ia = 0.2 * S
    p_acum, pe_prev, salida = 0.0, 0.0, []
    for p in hiet:
        p_acum += p
        pe = (p_acum - Ia) ** 2 / (p_acum - Ia + S) if p_acum > Ia else 0.0
        salida.append(pe - pe_prev)
        pe_prev = pe
    return salida, S, Ia


# Hidrograma unitario adimensional del NRCS (NEH-630, cap. 16, tabla 16-1)
HU_T = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0,
        2.2, 2.4, 2.6, 2.8, 3.0, 3.2, 3.4, 3.6, 3.8, 4.0, 4.5, 5.0]
HU_Q = [0.0, 0.030, 0.100, 0.190, 0.310, 0.470, 0.660, 0.820, 0.930, 0.990, 1.000, 0.990, 0.930, 0.860, 0.780,
        0.680, 0.560, 0.460, 0.390, 0.330, 0.280, 0.207, 0.147, 0.107, 0.077, 0.055, 0.040, 0.029, 0.021, 0.015,
        0.011, 0.005, 0.0]


def hidrograma_unitario(area_km2, tc_h, dt_h):
    """Hidrograma unitario del NRCS para 1 mm de lluvia efectiva caída en dt_h horas.
    t_lag = 0,6·Tc ; Tp = dt/2 + t_lag ; qp = 0,208·A/Tp (m³/s por mm; A en km², Tp en h).
    Las ordenadas se escalan para que el volumen sea exactamente 1 mm sobre el área."""
    t_lag = 0.6 * tc_h
    tp = dt_h / 2 + t_lag
    qp = 0.208 * area_km2 / tp
    n = int(math.ceil(5 * tp / dt_h)) + 1
    t = np.arange(n) * dt_h
    q = np.interp(t / tp, HU_T, HU_Q, right=0.0) * qp
    volumen_objetivo = area_km2 * 1e6 * 1e-3  # m³ de 1 mm sobre la cuenca
    volumen = float(q.sum()) * dt_h * 3600
    if volumen > 0:
        q *= volumen_objetivo / volumen
    return q, {"t_lag_h": t_lag, "tp_h": tp, "qp_m3s_mm": qp}


def simular(eq, T, duracion_min, dt_min, cn, area_km2, tc_h, caudal_base=0.0):
    """Simulación completa de una creciente de diseño."""
    dt_h = dt_min / 60
    hiet = bloques_alternos(eq, T, duracion_min, dt_min)
    pe, S, Ia = lluvia_efectiva(hiet, cn)
    hu, info_hu = hidrograma_unitario(area_km2, tc_h, dt_h)
    q = np.convolve(np.asarray(pe), hu) + caudal_base
    n = len(q)
    t_h = np.arange(n + 1) * dt_h
    q = np.concatenate([[caudal_base], q])  # el hidrograma empieza en el caudal base en t = 0
    p_total, pe_total = sum(hiet), sum(pe)
    k_pico = int(np.argmax(q))
    volumen = float((q - caudal_base).clip(min=0).sum()) * dt_h * 3600
    return {
        "t_h": t_h.tolist(), "q": q.tolist(),
        "hiet": hiet, "pe": pe, "S_mm": S, "Ia_mm": Ia,
        "p_total": p_total, "pe_total": pe_total, "coef_escorrentia": pe_total / p_total if p_total else 0.0,
        "q_pico": float(q[k_pico]), "t_pico_h": float(t_h[k_pico]),
        "volumen_m3": volumen, "hu": hu.tolist(), **info_hu,
        "i_max": max(hiet) * 60 / dt_min if hiet else 0.0,
    }


# ---------------------------------------------------------------
# 5. NÚMERO DE CURVA (USDA-NRCS, 1986, TR-55, tablas 2-2a, 2-2b y 2-2c; condición II)
# ---------------------------------------------------------------
TABLA_CN = {
    "Bosque — buena condición": (30, 55, 70, 77),
    "Bosque — condición regular": (36, 60, 73, 79),
    "Bosque — mala condición": (45, 66, 77, 83),
    "Bosque y pasto combinados — regular": (43, 65, 76, 82),
    "Matorral (rastrojo) — buena condición": (30, 48, 65, 73),
    "Matorral (rastrojo) — condición regular": (35, 56, 70, 77),
    "Matorral (rastrojo) — mala condición": (48, 67, 77, 83),
    "Pastos (potrero, páramo herbáceo) — buena condición": (39, 61, 74, 80),
    "Pastos (potrero, páramo herbáceo) — condición regular": (49, 69, 79, 84),
    "Pastos (potrero, páramo herbáceo) — mala condición": (68, 79, 86, 89),
    "Pradera sin pastoreo (meadow)": (30, 58, 71, 78),
    "Cultivos en hileras rectas — buena condición": (67, 78, 85, 89),
    "Cultivos en hileras rectas — mala condición": (72, 81, 88, 91),
    "Suelo desnudo (barbecho)": (77, 86, 91, 94),
    "Caseríos y fincas (farmsteads)": (59, 74, 82, 86),
    "Zona residencial (lotes de 1/4 acre, 38 % impermeable)": (61, 75, 83, 87),
    "Superficie impermeable (vías pavimentadas, techos)": (98, 98, 98, 98),
}
GRUPOS_SUELO = {"A": 0, "B": 1, "C": 2, "D": 3}
DESCRIPCION_GRUPOS = {
    "A": "A — arenas profundas, infiltración alta (bajo potencial de escorrentía)",
    "B": "B — suelos francos, infiltración moderada",
    "C": "C — suelos franco-arcillosos, infiltración lenta",
    "D": "D — arcillas expansivas o suelos delgados sobre roca, infiltración muy lenta",
}


def cn_ponderado(composicion, grupo):
    """CN de la cuenca ponderado por el porcentaje de área de cada cobertura."""
    total = sum(p for _, p in composicion if p > 0)
    if total <= 0:
        return None
    return sum(TABLA_CN[c][GRUPOS_SUELO[grupo]] * p for c, p in composicion if p > 0) / total


REFERENCIAS = [
    "Chow, V. T., Maidment, D. R. y Mays, L. W. (1988). Applied Hydrology. McGraw-Hill. "
    "(Ed. en español: Hidrología aplicada, 1994). Cap. 5 (número de curva), 7 (hidrograma unitario), "
    "12 (análisis de frecuencia, Gumbel) y 14 (tormenta de diseño, bloques alternos).",
    "USDA-NRCS (1986). Urban Hydrology for Small Watersheds, Technical Release 55 (TR-55), 2.ª ed. "
    "Tablas 2-2a, 2-2b y 2-2c.",
    "USDA-NRCS (2007). National Engineering Handbook, Part 630 Hydrology, Chapter 16: Hydrographs. "
    "Tabla 16-1 (hidrograma unitario adimensional).",
    "Weiss, L. L. (1964). Ratio of true to fixed-interval maximum rainfall. Journal of the Hydraulics Division, "
    "ASCE, 90(1), 77–82. Factor 1,13 (también en OMM-N.º 1045, 2009, Manual on Estimation of Probable "
    "Maximum Precipitation).",
    "Dyck, S. y Peschke, G. Grundlagen der Hydrologie. VEB Verlag für Bauwesen, Berlín. Desagregación "
    "P_D = P_24h · (D/1440)^0,25; aplicada, por ejemplo, en Aporte Santiaguino (UNASAM): "
    "https://revistas.unasam.edu.pe/index.php/Aporte_Santiaguino/article/view/1194",
    "Massey, F. J. (1951). The Kolmogorov-Smirnov test for goodness of fit. Journal of the American "
    "Statistical Association, 46(253), 68–78.",
    "Huffman, G. J. et al. (2019). GPM IMERG Final Precipitation L3, V07. NASA GES DISC. "
    "https://gpm.nasa.gov/data/imerg",
]


# ---------------------------------------------------------------
# 6. SIMULACIÓN SOBRE LA RED DE DRENAJE (para la animación en el mapa)
# ---------------------------------------------------------------
def red_simulacion(red, umbral_km2=0.5, largo_pieza_km=0.6):
    """Divide la red de drenaje en piezas cortas. Para cada pieza guarda su orden de Strahler, el área que drena
    y la longitud del cauce más largo aguas arriba (en su extremo de aguas abajo).
    «red» es el diccionario «_red» de la delimitación (celdas en orden de aguas arriba hacia aguas abajo)."""
    cel, rec, area, paso = red["celdas"], red["receptor"], red["area_km2"], red["paso_m"]
    cols, salida = red["cols"], red["salida"]
    es_cauce = area >= umbral_km2
    ids = cel[es_cauce]
    if ids.size == 0:
        return {"piezas": [], "largo_max_km": 0.0}
    receptores, pasos, areas = rec[es_cauce], paso[es_cauce] / 1000.0, area[es_cauce]
    pos = {int(i): k for k, i in enumerate(ids.tolist())}
    n = ids.size
    orden = np.zeros(n, dtype=np.int16)
    max_in = np.zeros(n, dtype=np.int16)
    cnt_max = np.zeros(n, dtype=np.int16)
    sig = np.full(n, -1, dtype=np.int64)
    arriba = np.zeros(n)  # longitud del cauce más largo que llega a cada celda (km)
    for k in range(n):
        o = 1 if max_in[k] == 0 else (max_in[k] + 1 if cnt_max[k] >= 2 else max_in[k])
        orden[k] = o
        if int(ids[k]) == salida:
            continue
        j = pos.get(int(receptores[k]), -1)
        sig[k] = j
        if j >= 0:
            arriba[j] = max(arriba[j], arriba[k] + pasos[k])
            if o > max_in[j]:
                max_in[j], cnt_max[j] = o, 1
            elif o == max_in[j]:
                cnt_max[j] += 1
    mismo = np.zeros(n, dtype=np.int16)
    for k in range(n):
        if sig[k] >= 0 and orden[sig[k]] == orden[k]:
            mismo[sig[k]] += 1
    inicio = mismo == 0

    def coord(k):
        i = int(ids[k])
        return [round(float(red["lat_norte"] - (i // cols + 0.5) * red["res_lat"]), 5),
                round(float(red["lon_oeste"] + (i % cols + 0.5) * red["res_lon"]), 5)]

    piezas = []
    for k in np.nonzero(inicio)[0].tolist():
        camino, o, a = [k], int(orden[k]), k
        while sig[a] >= 0 and orden[sig[a]] == o and not inicio[sig[a]]:
            a = int(sig[a])
            camino.append(a)
        fin = int(sig[a])
        actual, largo = [camino[0]], 0.0
        for c in camino[1:]:
            actual.append(c)
            largo += pasos[c]
            if largo >= largo_pieza_km:
                piezas.append((actual, o, c))
                actual, largo = [c], 0.0
        propio = actual[-1]
        if fin >= 0:
            actual.append(fin)  # se une al cauce receptor para que la red quede continua
        if len(actual) >= 2:
            piezas.append((actual, o, propio))
    salida_k = pos.get(int(salida), int(np.argmax(areas)))
    resultado = []
    for camino, o, propio in piezas:
        puntos = camino[::2] + ([camino[-1]] if (len(camino) - 1) % 2 else [])
        resultado.append({"orden": o, "coords": [coord(p) for p in puntos],
                          "area_km2": float(areas[propio]), "arriba_km": float(arriba[propio] + pasos[propio])})
    return {"piezas": resultado, "largo_max_km": float(arriba[salida_k]), "area_salida_km2": float(areas[salida_k]),
            "orden_max": int(orden.max())}


def simular_red(red_sim, sim, area_cuenca_km2, tc_h, caudal_base=0.0):
    """Hidrograma en cada pieza de la red con el mismo método del punto de cierre (NRCS), usando el área que drena
    cada pieza y su propio tiempo de concentración. Se supone lluvia uniforme y una velocidad media de viaje
    constante v = L / Tc, con L el cauce más largo de la cuenca; así Tc_pieza = L_pieza / v y en el punto de cierre
    se recupera exactamente el Tc y el hidrograma de la simulación principal.
    Devuelve, por pieza, el caudal en cada instante de sim["t_h"] (m³/s), la velocidad v (km/h) y el área
    drenada de cada pieza ajustada al área de la cuenca (km²)."""
    dt_h = sim["t_h"][1] - sim["t_h"][0]
    n_t = len(sim["t_h"])
    pe = np.asarray(sim["pe"])
    L = max(red_sim["largo_max_km"], 1e-6)
    v = L / tc_h  # km/h
    escala = area_cuenca_km2 / max(red_sim["area_salida_km2"], 1e-6)
    cache_hu = {}
    caudales, areas = [], []
    for p in red_sim["piezas"]:
        tc_p = max(min(p["arriba_km"], L) / v, 0.05)
        clave = round(tc_p, 2)
        if clave not in cache_hu:
            hu, _ = hidrograma_unitario(1.0, clave, dt_h)
            cache_hu[clave] = np.convolve(pe, hu)
        a = min(p["area_km2"] * escala, area_cuenca_km2)
        areas.append(a)
        q = np.concatenate([[0.0], cache_hu[clave] * a])
        q = np.pad(q, (0, max(0, n_t - len(q))))[:n_t] + caudal_base * a / area_cuenca_km2
        caudales.append(q)
    return caudales, v, areas

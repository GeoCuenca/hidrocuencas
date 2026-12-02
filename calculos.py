"""
calculos.py
-----------
Funciones de cálculo hidrológico y morfométrico.

Cada función devuelve el resultado Y la fórmula/referencia usada,
para que la página pueda mostrar cómo se obtuvo cada valor
(trazabilidad: cualquiera puede rehacer el cálculo).
"""

import math


def coeficiente_compacidad(perimetro_km, area_km2):
    """Coeficiente de compacidad de Gravelius (Kc).
    Kc = 0.282 * P / sqrt(A)
    Kc = 1 -> cuenca circular; mayor a 1 -> más alargada.
    """
    kc = 0.282 * perimetro_km / math.sqrt(area_km2)
    return {
        "valor": round(kc, 3),
        "formula": "Kc = 0.282 · P / √A",
        "referencia": "Gravelius (1914), citado en Monsalve, G. (1999). Hidrología en la Ingeniería.",
    }


def interpretar_kc(kc):
    if kc < 1.25:
        return "Casi redonda a oval redonda: mayor tendencia a crecientes rápidas."
    if kc < 1.50:
        return "Oval redonda a oval oblonga: tendencia media a crecientes."
    return "Oval oblonga a rectangular oblonga: menor tendencia a crecientes."


def factor_forma(area_km2, longitud_axial_km):
    """Factor de forma de Horton (Kf). Kf = A / L²"""
    kf = area_km2 / longitud_axial_km ** 2
    return {
        "valor": round(kf, 3),
        "formula": "Kf = A / L²",
        "referencia": "Horton, R. E. (1932). Drainage-basin characteristics. Trans. AGU, 13, 350-361.",
    }


def densidad_drenaje(longitud_total_cauces_km, area_km2):
    """Densidad de drenaje (Dd). Dd = Lt / A  [km/km²]"""
    dd = longitud_total_cauces_km / area_km2
    return {
        "valor": round(dd, 3),
        "formula": "Dd = Lt / A",
        "referencia": "Horton, R. E. (1945). Erosional development of streams and their drainage basins. GSA Bulletin, 56, 275-370.",
    }


def pendiente_cauce(cota_max_m, cota_min_m, longitud_cauce_km):
    """Pendiente media del cauce principal. S = ΔH / L  [m/m]"""
    s = (cota_max_m - cota_min_m) / (longitud_cauce_km * 1000)
    return {
        "valor": round(s, 4),
        "formula": "S = (Hmax − Hmin) / L",
        "referencia": "Chow, V. T., Maidment, D. R. y Mays, L. W. (1994). Hidrología aplicada. McGraw-Hill.",
    }


def tc_kirpich(longitud_cauce_km, pendiente_m_m):
    """Tiempo de concentración de Kirpich.
    Tc [min] = 0.0195 · L^0.77 · S^-0.385   (L en metros, S en m/m)
    """
    l_m = longitud_cauce_km * 1000
    tc_min = 0.0195 * l_m ** 0.77 * pendiente_m_m ** -0.385
    return {
        "valor": round(tc_min / 60, 2),
        "unidad": "h",
        "formula": "Tc = 0.0195 · L^0.77 · S^−0.385  (L en m, S en m/m, Tc en min)",
        "referencia": "Kirpich, Z. P. (1940). Time of concentration of small agricultural watersheds. Civil Engineering, 10(6), 362.",
    }


def tc_temez(longitud_cauce_km, pendiente_m_m):
    """Tiempo de concentración de Témez.
    Tc [h] = 0.3 · (L / S^0.25)^0.76   (L en km, S en m/m)
    """
    tc_h = 0.3 * (longitud_cauce_km / pendiente_m_m ** 0.25) ** 0.76
    return {
        "valor": round(tc_h, 2),
        "unidad": "h",
        "formula": "Tc = 0.3 · (L / S^0.25)^0.76  (L en km, S en m/m)",
        "referencia": "Témez, J. R. (1978). Cálculo hidrometeorológico de caudales máximos en pequeñas cuencas naturales. MOPU, España.",
    }


def caudal_racional(c, intensidad_mm_h, area_km2):
    """Método racional. Q [m³/s] = C · I · A / 3.6  (I en mm/h, A en km²)"""
    q = c * intensidad_mm_h * area_km2 / 3.6
    return {
        "valor": round(q, 2),
        "formula": "Q = C · I · A / 3.6",
        "referencia": "Chow, V. T., Maidment, D. R. y Mays, L. W. (1994). Hidrología aplicada. McGraw-Hill.",
    }


# ---------------------------------------------------------------
# Índices de forma
# ---------------------------------------------------------------
def interpretar_kf(kf):
    if kf < 0.22:
        return "Muy alargada: baja tendencia a crecientes súbitas."
    if kf < 0.30:
        return "Alargada."
    if kf < 0.37:
        return "Ligeramente alargada."
    if kf < 0.45:
        return "Ni alargada ni ensanchada."
    if kf < 0.60:
        return "Ligeramente ensanchada."
    if kf < 0.80:
        return "Ensanchada."
    return "Muy ensanchada: alta tendencia a crecientes súbitas."


def relacion_elongacion(area_km2, longitud_axial_km):
    """Relación de elongación de Schumm. Re = 1.128 · √A / L"""
    re = 1.128 * math.sqrt(area_km2) / longitud_axial_km
    return {"valor": round(re, 3), "formula": "Re = 1.128 · √A / La",
            "referencia": "Schumm, S. A. (1956). Evolution of drainage systems and slopes in badlands at Perth Amboy, "
                          "New Jersey. GSA Bulletin, 67, 597-646."}


def interpretar_re(re):
    if re < 0.5:
        return "Más alargada."
    if re < 0.7:
        return "Alargada."
    if re < 0.8:
        return "Menos alargada."
    if re < 0.9:
        return "Oval."
    return "Circular."


def coeficiente_circularidad(area_km2, perimetro_km):
    """Coeficiente de circularidad de Miller. Rc = 4πA / P²"""
    rc = 4 * math.pi * area_km2 / perimetro_km ** 2
    return {"valor": round(rc, 3), "formula": "Rc = 4π · A / P²",
            "referencia": "Miller, V. C. (1953). A quantitative geomorphic study of drainage basin characteristics "
                          "in the Clinch Mountain area. Columbia University, Technical Report 3."}


def ancho_promedio(area_km2, longitud_axial_km):
    """Ancho promedio de la cuenca. B = A / La"""
    return {"valor": round(area_km2 / longitud_axial_km, 2), "formula": "B = A / La",
            "referencia": "Monsalve, G. (1999). Hidrología en la Ingeniería. Escuela Colombiana de Ingeniería."}


def rectangulo_equivalente(kc, area_km2):
    """Lados del rectángulo equivalente (misma área, perímetro y Kc que la cuenca).
    L, l = (Kc·√A / 1.12) · (1 ± √(1 − (1.12/Kc)²)). Solo existe si Kc ≥ 1.12."""
    if kc < 1.12:
        return None
    base = kc * math.sqrt(area_km2) / 1.12
    raiz = math.sqrt(1 - (1.12 / kc) ** 2)
    ref = "Roche, M. (1963). Hydrologie de surface. Gauthier-Villars; citado en Monsalve, G. (1999)."
    formula = "L, l = (Kc·√A / 1.12) · (1 ± √(1 − (1.12/Kc)²))"
    return ({"valor": round(base * (1 + raiz), 2), "formula": formula, "referencia": ref},
            {"valor": round(base * (1 - raiz), 2), "formula": formula, "referencia": ref})


# ---------------------------------------------------------------
# Índices de relieve
# ---------------------------------------------------------------
def desnivel(cota_max_m, cota_min_m):
    """Desnivel (relieve) de la cuenca. ΔH = Hmax − Hmin"""
    return {"valor": round(cota_max_m - cota_min_m), "formula": "ΔH = Hmax cuenca − Hmin",
            "referencia": "Strahler, A. N. (1952). Hypsometric (area-altitude) analysis of erosional topography. "
                          "GSA Bulletin, 63, 1117-1142."}


def relacion_relieve(desnivel_m, longitud_axial_km):
    """Relación de relieve de Schumm. Rr = ΔH / La (adimensional)"""
    return {"valor": round(desnivel_m / (longitud_axial_km * 1000), 4), "formula": "Rr = ΔH / La",
            "referencia": "Schumm, S. A. (1956). GSA Bulletin, 67, 597-646."}


# ---------------------------------------------------------------
# Índices de la red de drenaje
# ---------------------------------------------------------------
def interpretar_dd(dd):
    if dd < 0.5:
        return "Baja: drenaje pobre, suelos permeables o poca escorrentía."
    if dd < 2.0:
        return "Moderada."
    if dd < 3.5:
        return "Alta: buen drenaje, respuesta rápida a la lluvia."
    return "Muy alta."


def frecuencia_cauces(numero_cauces, area_km2):
    """Frecuencia de cauces de Horton. Fs = N / A"""
    return {"valor": round(numero_cauces / area_km2, 2), "formula": "Fs = N / A",
            "referencia": "Horton, R. E. (1932). Drainage-basin characteristics. Trans. AGU, 13, 350-361."}


def relacion_bifurcacion(rb_medio):
    return {"valor": round(rb_medio, 2), "formula": "Rb = promedio de Nu / Nu+1",
            "referencia": "Horton, R. E. (1945). GSA Bulletin, 56, 275-370; Strahler, A. N. (1957). "
                          "Quantitative analysis of watershed geomorphology. Trans. AGU, 38, 913-920."}


def interpretar_rb(rb):
    if rb < 3:
        return "Baja: red poco ramificada, crecientes más concentradas."
    if rb <= 5:
        return "Normal en cuencas naturales (3–5): la geología no controla mucho la red."
    return "Alta: red alargada o controlada por la estructura geológica."


def longitud_flujo_superficial(dd):
    """Longitud del flujo superficial de Horton. Lo = 1 / (2·Dd)  [km]"""
    return {"valor": round(1 / (2 * dd), 3), "formula": "Lo = 1 / (2 · Dd)",
            "referencia": "Horton, R. E. (1945). GSA Bulletin, 56, 275-370."}


def sinuosidad(longitud_cauce_km, longitud_recta_km):
    """Sinuosidad del cauce principal. Si = Lc / Lrecta"""
    return {"valor": round(longitud_cauce_km / longitud_recta_km, 3), "formula": "Si = Lc / L recta",
            "referencia": "Monsalve, G. (1999). Hidrología en la Ingeniería. Escuela Colombiana de Ingeniería."}


def interpretar_sinuosidad(si):
    if si < 1.25:
        return "Baja sinuosidad: cauce casi recto, alta velocidad del flujo."
    if si < 1.5:
        return "Sinuosidad moderada."
    return "Cauce sinuoso (meándrico)."


# ---------------------------------------------------------------
# Tiempos de concentración adicionales
# ---------------------------------------------------------------
def tc_giandotti(area_km2, longitud_cauce_km, altitud_media_m, cota_cierre_m):
    """Giandotti. Tc [h] = (4·√A + 1.5·L) / (0.8·√H), H = altitud media − cota del cierre (m)."""
    h = altitud_media_m - cota_cierre_m
    if h <= 0:
        return None
    tc = (4 * math.sqrt(area_km2) + 1.5 * longitud_cauce_km) / (0.8 * math.sqrt(h))
    return {"valor": round(tc, 2), "unidad": "h",
            "formula": "Tc = (4·√A + 1.5·L) / (0.8·√H)  (A en km², L en km, H = altitud media − cota de cierre, en m)",
            "referencia": "Giandotti, M. (1934). Previsione delle piene e delle magre dei corsi d'acqua. "
                          "Memorie e Studi Idrografici, 8. Roma."}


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

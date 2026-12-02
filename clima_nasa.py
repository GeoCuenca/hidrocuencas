"""
clima_nasa.py
-------------
Climatología satelital de NASA POWER para un punto (lat, lon).
Devuelve radiación solar, temperatura y precipitación (anual y mensual)
junto con el enlace exacto de la consulta, para que se pueda verificar.
"""

import requests

API = "https://power.larc.nasa.gov/api/temporal/climatology/point"
PARAMETROS = "ALLSKY_SFC_SW_DWN,T2M,PRECTOTCORR"
MESES = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MESES_ES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
DIAS_MES = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

FUENTE = ("NASA Langley Research Center, POWER Project (Prediction Of Worldwide Energy Resources), "
          "API de climatología")
LICENCIA = "Datos de NASA de acceso libre; citar «NASA POWER Project»"


def url_consulta(lat, lon):
    return (f"{API}?parameters={PARAMETROS}&community=RE"
            f"&longitude={lon:.4f}&latitude={lat:.4f}&format=JSON")


def _valor(serie, clave):
    v = serie.get(clave)
    return None if v is None or v <= -998 else float(v)


def consultar(lat, lon):
    url = url_consulta(lat, lon)
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    js = resp.json()
    datos = js["properties"]["parameter"]
    unidades = js.get("parameters", {})

    rad = datos["ALLSKY_SFC_SW_DWN"]
    factor_rad = 1 / 3.6 if "MJ" in unidades.get("ALLSKY_SFC_SW_DWN", {}).get("units", "") else 1.0
    tem = datos["T2M"]
    pre = datos["PRECTOTCORR"]  # mm/día

    precip_mes = [(_valor(pre, m) or 0.0) * d for m, d in zip(MESES, DIAS_MES)]
    rad_mes = [(_valor(rad, m) or 0.0) * factor_rad for m in MESES]
    tem_mes = [_valor(tem, m) for m in MESES]

    cab = js.get("header", {})
    periodo = f'{cab.get("start", "")}–{cab.get("end", "")}'.strip("–") or "climatología de largo plazo"
    elev = js.get("geometry", {}).get("coordinates", [None, None, None])
    return {
        "url": url,
        "periodo": periodo,
        "elevacion_celda_m": elev[2] if len(elev) > 2 else None,
        "radiacion_anual": round((_valor(rad, "ANN") or 0.0) * factor_rad, 2),
        "temperatura_anual": round(_valor(tem, "ANN"), 1) if _valor(tem, "ANN") is not None else None,
        "precipitacion_anual": round(sum(precip_mes)),
        "mensual": {
            "Mes": MESES_ES,
            "Precipitación (mm)": [round(x, 1) for x in precip_mes],
            "Temperatura (°C)": [round(x, 1) if x is not None else None for x in tem_mes],
            "Radiación (kWh/m²/día)": [round(x, 2) for x in rad_mes],
        },
    }

"""
app.py — GeoCuenca
---------------------
Página web para consultar los datos principales de cuencas hidrográficas,
con la fuente de cada dato para que se pueda verificar.

Navegación en 3 pantallas (cada una ocupa toda la ventana):
    1. INICIO   -> se elige la cuenca
    2. MENÚ     -> se elige qué consultar (morfometría, clima, mapa...)
    3. SECCIÓN  -> se muestran los datos

Ejecutar con:   streamlit run app.py
"""

import json
import math
from pathlib import Path

import pandas as pd
import streamlit as st

import importlib

import calculos
import clima_nasa
import delineacion
import estilo

# Recargar los módulos propios en cada ejecución: así los cambios publicados se ven sin reiniciar la app
for _modulo in (calculos, clima_nasa, delineacion, estilo):
    importlib.reload(_modulo)

# ---------------------------------------------------------------
# 1. CONFIGURACIÓN Y ESTILO
# ---------------------------------------------------------------
st.set_page_config(page_title="GeoCuenca", page_icon="💧", layout="wide",
                   initial_sidebar_state="collapsed")

estilo.aplicar()

ETIQUETA_TIPO = {"oficial": "🟢 Oficial", "calculado": "🔵 Calculado", "satelital": "🟡 Satelital"}


def etiqueta(p):
    texto = ETIQUETA_TIPO.get(p["tipo"], p["tipo"])
    return texto + " · 🟠 Provisional" if p.get("provisional") else texto

SECCIONES = {
    "morfometria": ("📐", "Morfometría", "Área, perímetro, Kc, Kf, pendiente y tiempo de concentración"),
    "clima": ("🌦️", "Clima", "Precipitación, temperatura y radiación solar"),
    "mapa": ("🗺️", "Mapa", "Ubicación y límite de la cuenca"),
    "red": ("🌊", "Red de drenaje", "Cauces y su orden de Strahler, relación de bifurcación y densidad de drenaje"),
    "calculadora": ("🧮", "Calculadora", "Cálculos hidrológicos con sus propios datos"),
    "documentos": ("📄", "Información documental", "Datos publicados en EOT, POMCA y estudios oficiales"),
    "fuentes": ("📚", "Fuentes y metodología", "De dónde sale cada dato y bajo qué licencia"),
}


# ---------------------------------------------------------------
# 2. DATOS (todo sale de datos/cuencas.json)
# ---------------------------------------------------------------
RUTA_DATOS = Path(__file__).parent / "datos" / "cuencas.json"


@st.cache_data
def cargar_cuencas(fecha_modificacion):
    # fecha_modificacion hace que, si se edita el JSON, se vuelva a leer automáticamente
    with open(RUTA_DATOS, encoding="utf-8") as f:
        return json.load(f)["cuencas"]


cuencas = cargar_cuencas(RUTA_DATOS.stat().st_mtime)

# Estado de navegación (se guarda mientras el navegador esté abierto)
st.session_state.setdefault("cuenca_id", None)
st.session_state.setdefault("seccion", None)
st.session_state.setdefault("cuencas_buscadas", {})  # cuencas encontradas con el buscador en esta sesión
por_id = {c["id"]: c for c in cuencas} | st.session_state.cuencas_buscadas


def ir(cuenca_id=None, seccion=None):
    st.session_state.cuenca_id = cuenca_id
    st.session_state.seccion = seccion


# ---------------------------------------------------------------
# 3. FUNCIONES DE APOYO
# ---------------------------------------------------------------
def valor(cuenca, clave):
    p = cuenca["parametros"].get(clave)
    return p["valor"] if p else None


def texto_valor(p):
    return "Pendiente" if p is None or p["valor"] is None else f'{p["valor"]} {p["unidad"]}'


def ficha_fuente(p):
    if p.get("provisional"):
        st.warning("🟠 Dato provisional: se calculó con un punto de cierre provisional. Revisar y reemplazar.")
    if p["valor"] is None:
        st.warning("Dato aún no cargado. No se muestra ningún valor hasta tener una fuente verificable.")
    st.write(f'**Fuente:** {p["fuente"] or "—"}')
    if p["enlace"]:
        st.write(f'**Enlace para verificar:** [{p["enlace"]}]({p["enlace"]})')
    st.write(f'**Fecha de consulta:** {p["fecha_consulta"] or "—"}')
    st.write(f'**Licencia:** {p["licencia"] or "—"}')
    st.write(f'**Método:** {p["metodo"] or "—"}')


def mostrar_parametro(p):
    col1, col2 = st.columns([2, 3])
    with col1:
        st.metric(p["nombre"], texto_valor(p))
    with col2:
        with st.expander(f'ⓘ Ver fuente — {etiqueta(p)}'):
            ficha_fuente(p)


def calcular_indices(cuenca, red=None):
    """Índices morfométricos agrupados (forma, relieve, drenaje y tiempo de concentración)."""
    A, P = valor(cuenca, "area"), valor(cuenca, "perimetro")
    La, Lc = valor(cuenca, "longitud_axial"), valor(cuenca, "longitud_cauce")
    Lt, N = valor(cuenca, "longitud_total_cauces"), valor(cuenca, "numero_cauces")
    Hmax, Hmin = valor(cuenca, "cota_max"), valor(cuenca, "cota_min")
    Hcuenca, Hmed = valor(cuenca, "cota_max_cuenca"), valor(cuenca, "altitud_media")
    Lrecta = valor(cuenca, "longitud_recta_cauce")
    filas = []

    def fila(grupo, nombre, r, unidad, requiere, interp=""):
        if r is None:
            filas.append({"Grupo": grupo, "Índice": nombre, "Valor": None, "Unidad": unidad, "Fórmula": "—",
                          "Referencia": f"Requiere: {requiere}", "Interpretación": ""})
        else:
            filas.append({"Grupo": grupo, "Índice": nombre, "Valor": r["valor"], "Unidad": r.get("unidad", unidad),
                          "Fórmula": r["formula"], "Referencia": r["referencia"], "Interpretación": interp})

    # Forma
    kc = calculos.coeficiente_compacidad(P, A) if A and P else None
    fila("Forma", "Coeficiente de compacidad (Kc)", kc, "—", "área y perímetro",
         calculos.interpretar_kc(kc["valor"]) if kc else "")
    kf = calculos.factor_forma(A, La) if A and La else None
    fila("Forma", "Factor de forma (Kf)", kf, "—", "área y longitud axial", calculos.interpretar_kf(kf["valor"]) if kf else "")
    re_ = calculos.relacion_elongacion(A, La) if A and La else None
    fila("Forma", "Relación de elongación (Re)", re_, "—", "área y longitud axial",
         calculos.interpretar_re(re_["valor"]) if re_ else "")
    fila("Forma", "Coeficiente de circularidad (Rc)", calculos.coeficiente_circularidad(A, P) if A and P else None, "—",
         "área y perímetro", "1 = círculo; cuanto menor, más alargada.")
    fila("Forma", "Ancho promedio (B)", calculos.ancho_promedio(A, La) if A and La else None, "km", "área y longitud axial")
    rect = calculos.rectangulo_equivalente(kc["valor"], A) if kc else None
    nota_rect = "" if rect or not kc else "No existe: Kc < 1,12."
    fila("Forma", "Rectángulo equivalente: lado mayor (L)", rect[0] if rect else None, "km",
         nota_rect or "área y perímetro")
    fila("Forma", "Rectángulo equivalente: lado menor (l)", rect[1] if rect else None, "km",
         nota_rect or "área y perímetro")

    # Relieve
    dh = calculos.desnivel(Hcuenca, Hmin) if Hcuenca is not None and Hmin is not None else None
    fila("Relieve", "Desnivel de la cuenca (ΔH)", dh, "m", "cota máxima de la cuenca y cota mínima")
    fila("Relieve", "Relación de relieve (Rr)", calculos.relacion_relieve(dh["valor"], La) if dh and La else None, "—",
         "desnivel y longitud axial", "Mayor valor = relieve más empinado y escorrentía más rápida.")
    s = None
    if Lc and Hmax is not None and Hmin is not None and Hmax > Hmin:
        s = calculos.pendiente_cauce(Hmax, Hmin, Lc)
    fila("Relieve", "Pendiente media del cauce principal", s, "m/m", "longitud del cauce y cotas",
         f"{s['valor'] * 100:.1f} %" if s else "")

    # Red de drenaje
    dd = calculos.densidad_drenaje(Lt, A) if A and Lt else None
    fila("Drenaje", "Densidad de drenaje (Dd)", dd, "km/km²", "área y longitud total de cauces",
         calculos.interpretar_dd(dd["valor"]) if dd else "")
    fila("Drenaje", "Frecuencia de cauces (Fs)", calculos.frecuencia_cauces(N, A) if A and N else None, "cauces/km²",
         "área y número de cauces")
    rb = calculos.relacion_bifurcacion(red["rb_medio"]) if red and red.get("rb_medio") else None
    fila("Drenaje", "Relación de bifurcación media (Rb)", rb, "—", "red de drenaje",
         calculos.interpretar_rb(rb["valor"]) if rb else "")
    fila("Drenaje", "Longitud del flujo superficial (Lo)", calculos.longitud_flujo_superficial(dd["valor"]) if dd else None,
         "km", "densidad de drenaje", "Distancia media que recorre el agua por la ladera antes de llegar a un cauce.")
    si = calculos.sinuosidad(Lc, Lrecta) if Lc and Lrecta else None
    fila("Drenaje", "Sinuosidad del cauce principal (Si)", si, "—", "longitud del cauce y longitud en línea recta",
         calculos.interpretar_sinuosidad(si["valor"]) if si else "")

    # Tiempo de concentración
    tcs = []
    tk = calculos.tc_kirpich(Lc, s["valor"]) if s else None
    tt = calculos.tc_temez(Lc, s["valor"]) if s else None
    tg = calculos.tc_giandotti(A, Lc, Hmed, Hmin) if A and Lc and Hmed is not None and Hmin is not None else None
    for nombre, r, req in (("Kirpich", tk, "longitud del cauce y cotas"), ("Témez", tt, "longitud del cauce y cotas"),
                           ("Giandotti", tg, "área, longitud del cauce y altitud media")):
        fila("Tiempo de concentración", f"Tc — {nombre}", r, "h", req)
        if r:
            tcs.append(r["valor"])
    if len(tcs) >= 2:
        fila("Tiempo de concentración", "Tc — promedio de los métodos", {
            "valor": round(sum(tcs) / len(tcs), 2), "unidad": "h", "formula": "Promedio de los valores anteriores",
            "referencia": "Promedio aritmético de los métodos calculados arriba, como referencia para comparar."},
             "h", "")
    return filas


def pie_de_pagina():
    estilo.pie(
        "GeoCuenca es un proyecto académico sin ánimo de lucro de la asignatura de Hidrología, Universidad de "
        "Pamplona. Los datos pertenecen a sus entidades (IDEAM, Corponor, CAS, municipios de Arboledas y Onzaga, "
        "ESA/Copernicus y NASA) y se usan sin fines comerciales. Cada valor indica su fuente para que pueda verificarse."
    )


# ---------------------------------------------------------------
# 3b. BÚSQUEDA DE CUENCAS NUEVAS (OpenStreetMap / Nominatim)
# ---------------------------------------------------------------
TIPOS_LUGAR = {"river": "Río", "stream": "Quebrada o arroyo", "canal": "Canal", "city": "Ciudad", "town": "Pueblo",
               "village": "Poblado", "hamlet": "Caserío", "municipality": "Municipio", "locality": "Localidad",
               "administrative": "Municipio", "suburb": "Barrio"}


@st.cache_data(show_spinner=False, ttl=86400)
def buscar_lugares(texto, solo_colombia):
    """Busca lugares y ríos con el servicio Nominatim de OpenStreetMap (datos ODbL)."""
    import requests
    params = {"q": texto, "format": "jsonv2", "addressdetails": 1, "limit": 10, "accept-language": "es",
              "polygon_geojson": 1, "polygon_threshold": 0.0005}
    if solo_colombia:
        params["countrycodes"] = "co"
    r = requests.get("https://nominatim.openstreetmap.org/search", params=params, timeout=20, headers={
        "User-Agent": "GeoCuenca/1.0 (proyecto académico, Universidad de Pamplona; robinsonmaceablanco08@gmail.com)"})
    r.raise_for_status()
    salida = []
    for x in r.json():
        cat, tipo = x.get("category"), x.get("type")
        if cat not in ("place", "boundary", "waterway") or x.get("addresstype") in ("state", "country", "region"):
            continue
        lat, lon = float(x["lat"]), float(x["lon"])
        if cat == "waterway":
            # En OpenStreetMap los ríos se dibujan en el sentido del flujo: la desembocadura es el extremo final
            # que no es el inicio de otro tramo
            geo = x.get("geojson") or {}
            tramos = ([geo["coordinates"]] if geo.get("type") == "LineString" else
                      geo.get("coordinates", []) if geo.get("type") == "MultiLineString" else [])
            inicios = {tuple(t[0]) for t in tramos if t}
            finales = [tuple(t[-1]) for t in tramos if t and tuple(t[-1]) not in inicios]
            if finales:
                lon, lat = finales[0]
        a = x.get("address", {})
        salida.append({
            "osm": f'{x.get("osm_type", "")[:1]}{x.get("osm_id")}', "nombre": x.get("name") or x["display_name"].split(",")[0],
            "tipo": TIPOS_LUGAR.get(tipo, tipo), "es_rio": cat == "waterway", "lat": lat, "lon": lon,
            "municipio": a.get("city") or a.get("town") or a.get("village") or a.get("municipality")
                         or a.get("county") or x.get("name"),
            "departamento": a.get("state") or a.get("region") or "—", "pais": a.get("country") or "—",
            "descripcion": x["display_name"]})
    return salida


def crear_cuenca_buscada(lugar):
    """Cuenca con la misma estructura de las del JSON: todo se calcula con la delimitación automática."""
    import copy
    import datetime
    plantilla = copy.deepcopy(cuencas[0]["parametros"])
    for p in plantilla.values():
        p.update(valor=None, fuente=None, enlace=None, fecha_consulta=None, licencia=None, metodo=None,
                 tipo="calculado" if p.get("grupo") == "morfometria" else p.get("tipo"))
    radio = 300 if lugar["es_rio"] else 1000
    hoy = datetime.date.today().isoformat()
    ubic = "la desembocadura del río según el sentido de dibujo de OpenStreetMap" if lugar["es_rio"] else \
        f"el centro de «{lugar['nombre']}»"
    return {
        "id": f'busq_{lugar["osm"]}', "busqueda": True,
        "nombre": f'Cuenca del {lugar["nombre"]}' if lugar["es_rio"] else f'Cuenca en {lugar["nombre"]}',
        "corriente_principal": lugar["nombre"] if lugar["es_rio"] else None,
        "municipio": lugar["municipio"], "departamento": lugar["departamento"], "pais": lugar["pais"],
        "autoridad_ambiental": "por identificar", "ubicacion": {"lat": lugar["lat"], "lon": lugar["lon"]},
        "parametros": plantilla, "referencias": [], "radio_max_grados": 0.32,
        "punto_cierre": {"lat": lugar["lat"], "lon": lugar["lon"], "radio_snap_m": radio, "provisional": True,
                         "fuente": f"Punto de cierre en {ubic}, según OpenStreetMap (Nominatim, consulta del {hoy}: "
                                   f"{lugar['descripcion']}). Se ajusta a la celda con mayor acumulación de flujo "
                                   f"dentro de {radio} m. Verifique que corresponda a la cuenca que busca."},
    }


def quitar_cuenca_buscada(cuenca_id):
    """Elimina de la sesión una cuenca buscada (nunca las del JSON) y los ajustes que se hicieron sobre ella."""
    if cuenca_id in por_id and not por_id[cuenca_id].get("busqueda"):
        return
    st.session_state.cuencas_buscadas.pop(cuenca_id, None)
    for clave in [k for k in st.session_state if str(k).endswith(f"_{cuenca_id}")]:
        del st.session_state[clave]
    ir()


def abrir_cuenca_buscada(lugar):
    c = crear_cuenca_buscada(lugar)
    st.session_state.cuencas_buscadas[c["id"]] = c
    ir(c["id"])


def bloque_busqueda_nueva(texto):
    st.subheader("Buscar una cuenca nueva")
    st.caption("La página ubica el lugar o el río en OpenStreetMap, delimita la cuenca con el Copernicus DEM y "
               "calcula los mismos parámetros que en Onzaga y Arboledas: morfometría, red de drenaje, curva "
               "hipsométrica, clima satelital y mapa. Funciona mejor con municipios, veredas, pueblos o ríos pequeños "
               "y medianos.")
    c1, c2 = st.columns([1.3, 1])
    solo_co = c1.toggle("Buscar solo en Colombia", value=True, key="solo_co")
    if c2.button(f"🔎 Buscar «{texto}» en el mapa", type="primary", use_container_width=True, key="btn_buscar"):
        st.session_state.busqueda_hecha = (texto, solo_co)
    if st.session_state.get("busqueda_hecha") != (texto, solo_co):
        return
    try:
        with st.spinner("Buscando en OpenStreetMap…"):
            lugares = buscar_lugares(texto, solo_co)
    except Exception as e:
        st.error(f"No se pudo consultar OpenStreetMap: {e}")
        return
    if not lugares:
        st.warning("No se encontraron municipios, poblados ni ríos con ese nombre. Pruebe con otro nombre, agregue el "
                   "departamento (por ejemplo, «Chitagá, Norte de Santander») o desactive «Buscar solo en Colombia».")
        return
    for i in range(0, len(lugares), 2):
        cols = st.columns(2)
        for col, lug in zip(cols, lugares[i:i + 2]):
            with col:
                with st.container(border=True, height=215):
                    estilo.tarjeta("🌊" if lug["es_rio"] else "📍", lug["nombre"],
                                   f'{lug["tipo"]} · {lug["municipio"]}, {lug["departamento"]} ({lug["pais"]})<br>'
                                   + ("Cierre al final del tramo: " if lug["es_rio"] else "Centro: ")
                                   + f'{lug["lat"]:.5f}, {lug["lon"]:.5f}')
                    st.button("Delimitar y ver la cuenca", key=f'busq_{lug["osm"]}', on_click=abrir_cuenca_buscada,
                              args=(lug,), type="primary", use_container_width=True)
    if any(l["es_rio"] for l in lugares):
        st.caption("🌊 OpenStreetMap divide los ríos en tramos: cada tarjeta de río cierra la cuenca en el extremo de "
                   "aguas abajo de ese tramo. Elija el tramo cercano al municipio que le interesa; cuanto más aguas "
                   "abajo, más grande la cuenca. Los 📍 municipios y poblados cierran la cuenca en el cauce principal "
                   "más cercano a su centro.")
    st.caption("Resultados de © colaboradores de OpenStreetMap (licencia ODbL), servicio Nominatim.")


# ---------------------------------------------------------------
# 4. PANTALLA 1 — INICIO: elegir la cuenca
# ---------------------------------------------------------------
def pantalla_inicio():
    estilo.encabezado("GeoCuenca", "Consulte la forma, el relieve y el clima de cuencas hidrográficas. "
                      "Cada dato indica de dónde sale, para que usted lo pueda verificar.", clase="hc-portada")

    izq, _ = st.columns([3, 2])
    with izq:
        texto = st.text_input("Buscar cuenca", placeholder="Buscar por nombre, municipio, departamento o río",
                              label_visibility="collapsed").strip()
    busqueda = texto.lower()
    st.subheader("Cuencas disponibles")

    todas = cuencas + list(st.session_state.cuencas_buscadas.values())
    lista = [c for c in todas
             if busqueda in f'{c["nombre"]} {c["municipio"]} {c["departamento"]} {c["pais"]}'.lower()]
    if not lista:
        st.info("No hay una cuenca guardada con ese nombre. Puede buscarla como cuenca nueva aquí abajo.")

    # Tarjetas grandes: 2 por fila (se centran si hay una sola)
    for i in range(0, len(lista), 2):
        grupo = lista[i:i + 2]
        cols = st.columns(2) if len(grupo) == 2 else st.columns([1, 2, 1])[1:2]
        for col, c in zip(cols, grupo):
            with col:
                with st.container(border=True, height=245):
                    estilo.tarjeta("🔎" if c.get("busqueda") else "🏞️", c["nombre"],
                                   f"{c['municipio']}, {c['departamento']} ({c['pais']})<br>"
                                   f"Autoridad ambiental: {c['autoridad_ambiental']}<br>"
                                   f"Corriente principal: {c.get('corriente_principal') or 'por definir'}")
                    if c.get("busqueda"):
                        b1, b2 = st.columns([2, 1])
                        b1.button("Ver cuenca", key=f'sel_{c["id"]}', on_click=ir, args=(c["id"],),
                                  type="primary", use_container_width=True)
                        b2.button("🗑️ Quitar", key=f'quitar_{c["id"]}', on_click=quitar_cuenca_buscada,
                                  args=(c["id"],), use_container_width=True,
                                  help="Quita esta cuenca buscada de la portada. Onzaga y Arboledas no se pueden quitar.")
                    else:
                        st.button("Ver cuenca", key=f'sel_{c["id"]}', on_click=ir, args=(c["id"],),
                                  type="primary", use_container_width=True)
    if texto:
        bloque_busqueda_nueva(texto)
    pie_de_pagina()


# ---------------------------------------------------------------
# 5. PANTALLA 2 — MENÚ: elegir qué consultar
# ---------------------------------------------------------------
ACCIONES = {"morfometria": "Ver morfometría", "clima": "Ver clima", "mapa": "Ver mapa", "red": "Ver red de drenaje",
            "calculadora": "Usar calculadora", "documentos": "Ver documentos", "fuentes": "Ver fuentes"}


def barra_superior(cuenca, con_menu=False):
    c1, c2, _ = st.columns([1.5, 1.7, 4], gap="small")
    c1.button("← Todas las cuencas", on_click=ir, type="tertiary")
    if con_menu:
        c2.button(f"← Menú de {cuenca['municipio']}", on_click=ir, args=(cuenca["id"],), type="tertiary")


def pantalla_menu(cuenca):
    barra_superior(cuenca)
    estilo.encabezado(cuenca["nombre"],
                      f"Municipio de {cuenca['municipio']}, {cuenca['departamento']} ({cuenca['pais']}). "
                      f"Autoridad ambiental: {cuenca['autoridad_ambiental']}.",
                      f"Corriente principal: {cuenca['corriente_principal']}" if cuenca.get("corriente_principal") else None)
    if cuenca.get("corriente_principal_nota"):
        st.caption(f'🟠 {cuenca["corriente_principal_nota"]}')
    if cuenca.get("busqueda"):
        st.info("🔎 Cuenca encontrada con el buscador. Todos sus datos se calculan automáticamente (Copernicus DEM, "
                "NASA POWER) y quedan marcados como provisionales hasta revisar el punto de cierre en Morfometría. "
                "No se guarda: se conserva mientras la página esté abierta. Para dejarla fija hay que agregarla a "
                "datos/cuencas.json.")
        st.button("🗑️ Quitar esta cuenca de la portada", key=f'quitar_menu_{cuenca["id"]}',
                  on_click=quitar_cuenca_buscada, args=(cuenca["id"],))
    st.subheader("¿Qué quiere consultar?")

    claves = list(SECCIONES)
    por_fila = 4 if len(claves) > 6 else 3
    for i in range(0, len(claves), por_fila):
        cols = st.columns(por_fila)
        for col, clave in zip(cols, claves[i:i + por_fila]):
            icono, titulo, texto = SECCIONES[clave]
            with col:
                with st.container(border=True, height=225):
                    estilo.tarjeta(icono, titulo, texto)
                    st.button(ACCIONES[clave], key=f"sec_{clave}", on_click=ir, args=(cuenca["id"], clave),
                              type="primary", use_container_width=True)
    pie_de_pagina()


# ---------------------------------------------------------------
# 6. PANTALLA 3 — SECCIONES
# ---------------------------------------------------------------
# ---------- Delimitación automática (Copernicus DEM) ----------
@st.cache_data(show_spinner=False, max_entries=20)
def delimitar_cache(lat, lon, radio_snap_m=90, area_objetivo_km2=None, radio_max=0.64, version=5):
    # version: se sube cuando cambia lo que devuelve delineacion.py, para no reutilizar resultados viejos
    import delineacion
    return delineacion.delimitar(lat, lon, radio_snap_m=radio_snap_m, area_objetivo_km2=area_objetivo_km2,
                                 radio_max=radio_max)


@st.cache_data(show_spinner=False, max_entries=40)
def red_cache(lat, lon, radio_snap_m, area_objetivo_km2, umbral_km2, radio_max=0.64):
    import delineacion
    res = delimitar_cache(lat, lon, radio_snap_m, area_objetivo_km2, radio_max)
    return delineacion.red_strahler(res["_red"], umbral_km2)


def red_por_defecto(cuenca):
    """Red de drenaje con el umbral por defecto de la cuenca (el mismo de la sección Red de drenaje al abrirla)."""
    punto = punto_de_cierre(cuenca)
    if not punto:
        return None
    try:
        return red_cache(round(punto[0], 6), round(punto[1], 6), radio_snap(cuenca), area_objetivo(cuenca),
                         cuenca.get("umbral_red_km2", 0.1), radio_maximo(cuenca))
    except Exception:
        return None


def punto_de_cierre(cuenca):
    """Punto elegido en esta sesión, o el guardado en cuencas.json."""
    elegido = st.session_state.get(f'cierre_{cuenca["id"]}')
    if elegido:
        return elegido
    pc = cuenca.get("punto_cierre")
    return (pc["lat"], pc["lon"]) if pc else None


def radio_snap(cuenca):
    """Radio (m) para ajustar el punto al cauce: el elegido en el panel, el guardado en el JSON o 90 m."""
    if st.session_state.get(f'radio_{cuenca["id"]}'):
        return st.session_state[f'radio_{cuenca["id"]}']
    if st.session_state.get(f'cierre_{cuenca["id"]}') or not cuenca.get("punto_cierre"):
        return 90
    return cuenca["punto_cierre"].get("radio_snap_m", 90)


def area_objetivo(cuenca):
    """Área conocida (km²) para ubicar el punto de cierre: la del panel o la guardada en el JSON."""
    clave = f'aobj_{cuenca["id"]}'
    if clave in st.session_state:
        return st.session_state[clave] or None
    return (cuenca.get("punto_cierre") or {}).get("area_objetivo_km2")


def coincide_con_equipo(cuenca, res):
    a_eq = cuenca["parametros"]["area"]["valor"]
    return bool(res and a_eq and abs(res["area_km2"] - a_eq) / a_eq <= 0.10)


def radio_maximo(cuenca):
    """Medio lado máximo (grados) de la ventana del DEM. Las cuencas buscadas usan una ventana menor para que el
    servidor no se quede sin memoria con ríos muy grandes."""
    return cuenca.get("radio_max_grados", 0.64)


def cierre_provisional(cuenca):
    if st.session_state.get(f'cierre_{cuenca["id"]}'):
        return False
    return bool((cuenca.get("punto_cierre") or {}).get("provisional"))


def resultado_automatico(cuenca, mostrar_errores=True):
    punto = punto_de_cierre(cuenca)
    if not punto:
        return None
    try:
        with st.spinner("Descargando el DEM y delimitando la cuenca… (la primera vez puede tardar 1–2 minutos)"):
            return delimitar_cache(round(punto[0], 6), round(punto[1], 6), radio_snap(cuenca), area_objetivo(cuenca),
                                   radio_maximo(cuenca))
    except ImportError:
        if mostrar_errores:
            st.error("Falta instalar la librería **rasterio**. En la terminal ejecute:  `pip install rasterio`  "
                     "y vuelva a abrir la página.")
    except Exception as e:  # sin internet, punto fuera de cobertura, etc.
        if mostrar_errores:
            st.error(f"No se pudo delimitar la cuenca automáticamente: {e}")
    return None


def cuenca_con_automatico(cuenca, res):
    """Copia de la cuenca donde los parámetros vacíos se llenan con la delimitación automática.
    Los valores que vienen de una fuente documental (cargados en el JSON) tienen prioridad."""
    import copy
    import delineacion
    nueva = copy.deepcopy(cuenca)
    if not res:
        return nueva
    equipo = hay_morfometria_equipo(cuenca)
    if equipo and not coincide_con_equipo(cuenca, res):
        return nueva  # los datos del equipo no se mezclan con una delimitación de otra cuenca
    lat_c, lon_c = res["cierre_ajustado"]
    metodo_base = (f"Delimitación automática D8 desde el punto de cierre ({lat_c:.5f}, {lon_c:.5f}) "
                   f"sobre el DEM de {res['resolucion_m']:.0f} m: relleno Priority-Flood+ε, dirección D8, "
                   f"acumulación de flujo. Código: delineacion.py. Tiles: "
                   + ", ".join(u.rsplit("/", 1)[-1] for u in res["urls_dem"]))
    red = red_por_defecto(cuenca)
    mapa = {
        "area": (round(res["area_km2"], 2), "Suma de áreas de las celdas de la cuenca."),
        "perimetro": (round(res["perimetro_km"], 2), "Longitud del contorno trazado por los centros de las celdas de borde."),
        "longitud_axial": (round(res["longitud_axial_km"], 2), "Distancia en línea recta del cierre al punto más alejado de la cuenca."),
        "longitud_cauce": (round(res["longitud_cauce_km"], 2), "Camino de flujo más largo hasta el punto de cierre."),
        "longitud_total_cauces": (round(res["longitud_total_cauces_km"], 2),
                                  f"Suma de cauces con área drenada ≥ {res['umbral_cauces_km2']} km² (depende del umbral)."),
        "cota_max": (round(res["cota_max_cauce_m"]), "Cota del DEM en el inicio del cauce principal."),
        "cota_min": (round(res["cota_min_m"]), "Cota del DEM en el punto de cierre."),
        "cota_max_cuenca": (round(res["cota_max_cuenca_m"]), "Cota más alta del DEM dentro de la cuenca."),
        "altitud_media": (round(res["altitud_media_m"]), "Promedio de las cotas de todas las celdas de la cuenca."),
        "pendiente_cuenca": (round(res["pendiente_media_cuenca_pct"], 1) if "pendiente_media_cuenca_pct" in res else None,
                             "Promedio de la pendiente de cada celda, calculada con diferencias centrales sobre el DEM."),
        "longitud_recta_cauce": (round(res["longitud_recta_cauce_km"], 2) if "longitud_recta_cauce_km" in res else None,
                                 "Distancia en línea recta entre el nacimiento del cauce principal y el punto de cierre."),
    }
    if red and red["tramos"]:
        u = red["umbral_km2"]
        mapa["longitud_total_cauces"] = (round(red["longitud_total_km"], 2),
                                         f"Suma de todos los cauces con área drenada ≥ {u:g} km² (la misma red de la "
                                         "sección Red de drenaje). Depende del umbral.")
        mapa["numero_cauces"] = (sum(f["numero"] for f in red["por_orden"]),
                                 f"Número de cauces según Strahler (1957), con umbral de {u:g} km².")
        mapa["orden_cuenca"] = (red["orden_max"], f"Orden de Strahler en el punto de cierre, con umbral de {u:g} km².")
    for clave, (val, detalle) in mapa.items():
        p = nueva["parametros"].get(clave)
        if p and p["valor"] is None and val is not None:
            p.update({
                "valor": val, "tipo": "calculado",
                "fuente": "Cálculo GeoCuenca sobre " + delineacion.FUENTE_DEM,
                "enlace": "https://registry.opendata.aws/copernicus-dem",
                "fecha_consulta": pd.Timestamp.today().strftime("%Y-%m-%d"),
                "licencia": delineacion.LICENCIA_DEM,
                "metodo": ((f"Completado con la delimitación automática, que coincide con la del equipo (área "
                             f"{res['area_km2']:.2f} km² frente a {cuenca['parametros']['area']['valor']} km²). ") if equipo else "")
                          + detalle + " " + metodo_base,
                "provisional": cierre_provisional(cuenca),
            })
    return nueva


def hay_morfometria_equipo(cuenca):
    return any(p["valor"] is not None for p in cuenca["parametros"].values() if p["grupo"] == "morfometria")


def fase_erosiva(hi):
    if hi > 0.6:
        return "Juventud (cuenca en desequilibrio, alto potencial erosivo)"
    if hi >= 0.35:
        return "Madurez (cuenca en equilibrio)"
    return "Vejez (relieve ampliamente erosionado)"


# Curvas de referencia de las etapas del ciclo erosivo (formas descritas por Strahler, 1952)
REFERENCIAS_HIPS = [
    ("Etapa de juventud", lambda x: 1 - x ** 2, "#E06666", [6, 4]),
    ("Etapa de madurez", lambda x: 1 - x, "#6AA84F", [2, 3]),
    ("Etapa de vejez", lambda x: (1 - x) ** 2, "#45A29E", [8, 3, 2, 3]),
]


def grafica_hipsometrica(linea, marcadores, nombre):
    """linea y marcadores: listas de (a/A, h/H). Devuelve el gráfico con la curva y las tres de referencia."""
    import altair as alt
    xs = [k / 50 for k in range(51)]
    filas = [{"a/A": a, "h/H": h, "Curva": nombre, "i": k} for k, (a, h) in enumerate(linea)]
    for etiqueta, f, _, _ in REFERENCIAS_HIPS:
        filas += [{"a/A": x, "h/H": f(x), "Curva": etiqueta, "i": k} for k, x in enumerate(xs)]
    dominio = [nombre] + [r[0] for r in REFERENCIAS_HIPS]
    colores = ["#2E75B6"] + [r[2] for r in REFERENCIAS_HIPS]
    trazos = [[1, 0]] + [r[3] for r in REFERENCIAS_HIPS]
    eje = dict(values=[0, 0.2, 0.4, 0.6, 0.8, 1.0], format=".1f", grid=True, gridColor="#8C8C8C", gridOpacity=0.45,
               titleFontSize=14, titleFontWeight="bold", labelFontSize=12, titleColor="#1F1F1F", labelColor="#1F1F1F")
    x = alt.X("a/A:Q", title="Área relativa (a/A)", scale=alt.Scale(domain=[0, 1], nice=False), axis=alt.Axis(**eje))
    y = alt.Y("h/H:Q", title="Altura relativa (h/H)", scale=alt.Scale(domain=[0, 1], nice=False), axis=alt.Axis(**eje))
    leyenda = alt.Legend(orient="bottom", columns=2, title=None, labelFontSize=13, symbolStrokeWidth=3,
                         symbolType="stroke", symbolSize=500, columnPadding=30)
    # color y tipo de trazo con el mismo campo y la misma leyenda: Vega-Lite las une en una sola
    color = alt.Color("Curva:N", scale=alt.Scale(domain=dominio, range=colores), legend=leyenda)
    trazo = alt.StrokeDash("Curva:N", scale=alt.Scale(domain=dominio, range=trazos), legend=leyenda)
    datos = pd.DataFrame(filas)
    lineas = alt.Chart(datos).mark_line(strokeWidth=2).encode(
        x=x, y=y, color=color, strokeDash=trazo, order="i:Q",
        size=alt.condition(alt.datum.Curva == nombre, alt.value(3.2), alt.value(1.6)),
        tooltip=[alt.Tooltip("Curva:N"), alt.Tooltip("a/A:Q", format=".3f"), alt.Tooltip("h/H:Q", format=".3f")])
    puntos = alt.Chart(pd.DataFrame([{"a/A": a, "h/H": h, "Curva": nombre} for a, h in marcadores])).mark_point(
        filled=True, size=75, color="#2E75B6", opacity=1, stroke="#1F4E79", strokeWidth=1).encode(
        x=x, y=y, tooltip=[alt.Tooltip("a/A:Q", format=".3f"), alt.Tooltip("h/H:Q", format=".3f")])
    return ((lineas + puntos).properties(width=640, height=470)
            .configure_view(stroke="#8C8C8C", strokeWidth=1).configure(background="#FFFFFF", padding=16))


def curva_desde_tabla(datos):
    """(línea, marcadores, cota mínima, cota máxima) a partir de una tabla de cotas y áreas acumuladas bajo cada cota.
    Si la primera clase ya trae área, sus cotas son límites superiores y se agrega el límite inferior (área 0)."""
    datos = list(datos)
    if len(datos) >= 2 and datos[0]["area_acum_m2"] > 0:
        datos.insert(0, {"cota": datos[0]["cota"] - (datos[1]["cota"] - datos[0]["cota"]), "area_acum_m2": 0})
    hmin, hmax, a_total = datos[0]["cota"], datos[-1]["cota"], datos[-1]["area_acum_m2"]
    pts = [(1 - x["area_acum_m2"] / a_total, (x["cota"] - hmin) / (hmax - hmin)) for x in datos]
    return pts, pts, hmin, hmax


def margen_error_hipsometria(hip, datos, res):
    """Diferencias entre la curva de la página (Copernicus DEM) y la del equipo en QGIS, con QGIS como referencia."""
    st.markdown("#### Margen de error: página web vs. QGIS")
    filas = []

    def fila(nombre, web, qgis, dec, unidad):
        if web is None or qgis is None:
            return
        dif = web - qgis
        filas.append({"Indicador": nombre, "Unidad": unidad, "Página web": round(web, dec), "QGIS": round(qgis, dec),
                      "Diferencia (web − QGIS)": round(dif, dec),
                      "Error relativo (%)": round(abs(dif) / abs(qgis) * 100, 2) if qgis else None})

    fila("Integral hipsométrica", res["integral_hipsometrica"], hip.get("integral"), 3, "—")
    if datos:
        _, _, hmin_q, hmax_q = curva_desde_tabla(datos)
        hmin_q, hmax_q = hip.get("cota_min", hmin_q), hip.get("cota_max", hmax_q)
        fila("Cota mínima", res["cota_min_m"], hmin_q, 1, "m s.n.m.")
        fila("Cota mediana", res.get("cota_mediana_m"), hip.get("cota_mediana"), 1, "m s.n.m.")
        fila("Cota máxima", res["cota_max_cuenca_m"], hmax_q, 1, "m s.n.m.")
        fila("Relieve", res["cota_max_cuenca_m"] - res["cota_min_m"], hmax_q - hmin_q, 1, "m")
    st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)
    st.caption("Diferencia = valor de la página − valor de QGIS. Error relativo = |página − QGIS| / QGIS × 100, "
               "tomando QGIS (delimitación del equipo) como valor de referencia.")

    if datos:
        # Error de la curva: a/A de la página en las mismas alturas relativas h/H de cada clase de QGIS
        linea_q, _, _, _ = curva_desde_tabla(datos)
        hs = [h for h, _ in res["curva_hipsometrica"]]
        as_ = [a for _, a in res["curva_hipsometrica"]]

        def a_web(h):
            for k in range(1, len(hs)):
                if h <= hs[k]:
                    t = (h - hs[k - 1]) / (hs[k] - hs[k - 1]) if hs[k] > hs[k - 1] else 0
                    return as_[k - 1] + t * (as_[k] - as_[k - 1])
            return as_[-1]

        puntos = [{"h/H": round(h, 4), "a/A QGIS": round(a, 4), "a/A página": round(a_web(h), 4),
                   "Diferencia (puntos %)": round((a_web(h) - a) * 100, 2)} for a, h in linea_q]
        difs = [p["Diferencia (puntos %)"] for p in puntos]
        eam = sum(abs(x) for x in difs) / len(difs)
        ecm = (sum(x * x for x in difs) / len(difs)) ** 0.5
        c1, c2, c3 = st.columns(3)
        c1.metric("Error absoluto medio de la curva", f"{eam:.2f} puntos %",
                  help="Promedio de |a/A página − a/A QGIS| en las alturas relativas de las clases de QGIS.")
        c2.metric("Raíz del error cuadrático medio", f"{ecm:.2f} puntos %",
                  help="RMSE = √(promedio de las diferencias al cuadrado). Castiga más las diferencias grandes.")
        c3.metric("Diferencia máxima", f"{max(difs, key=abs):.2f} puntos %",
                  help="La mayor diferencia de a/A entre las dos curvas a una misma altura relativa.")
        with st.expander("Diferencia punto por punto entre las dos curvas"):
            st.dataframe(pd.DataFrame(puntos), use_container_width=True, hide_index=True)
            st.caption("Para cada clase de QGIS se toma su altura relativa h/H y se compara su área relativa a/A con "
                       "la de la página a la misma h/H (interpolación lineal en la curva de 101 puntos). Un punto "
                       "porcentual = 0,01 de a/A.")
    else:
        st.caption("El reporte de QGIS de esta cuenca solo trae la integral, así que solo se puede comparar ese valor. "
                   "Si cargan la tabla de cotas y áreas de QGIS, la página también calcula el error de la curva "
                   "punto por punto.")
    rel_hi = abs(res["integral_hipsometrica"] - hip["integral"]) / hip["integral"] * 100 if hip.get("integral") else 0
    if rel_hi > 20:
        st.warning("🟠 La diferencia es grande. Antes de usarla como margen de error, revise que las dos curvas "
                   "correspondan a la misma cuenca y a un DEM completo. " + (hip.get("nota") or ""))
    else:
        st.caption("Las diferencias se explican por el DEM (Copernicus GLO-30 en la página; el que usó el equipo en "
                   "QGIS), su resolución y el método de cálculo de la integral (relación elevación-relieve en la página).")


def seccion_hipsometria(cuenca, res):
    hip = cuenca.get("hipsometria") or {}
    datos = hip.get("datos") or []
    nombre = f'Cuenca de {cuenca["municipio"]}'
    st.subheader("Curva hipsométrica")
    resumen = []

    if res and res.get("hipsometria_clases"):
        hmin, hmax = res["cota_min_m"], res["cota_max_cuenca_m"]
        rel = hmax - hmin
        linea = [(a, h) for h, a in res["curva_hipsometrica"]]
        clases = res["hipsometria_clases"]
        marcadores = [(c["area_sobre_km2"] / res["area_km2"], (c["cota"] - hmin) / rel) for c in clases]
        st.altair_chart(grafica_hipsometrica(linea, marcadores, nombre), use_container_width=False)
        hi = res["integral_hipsometrica"]
        resumen.append({"Curva": "Cuenca completa (delimitación)", "Integral hipsométrica": round(hi, 3),
                        "Fase del ciclo erosivo": fase_erosiva(hi), "Cota mínima (m)": round(hmin),
                        "Cota mediana (m)": round(res["cota_mediana_m"]), "Altitud media (m)": round(res["altitud_media_m"]),
                        "Cota máxima (m)": round(hmax), "Relieve (m)": round(rel)})
        with st.expander(f'📋 Tabla de la curva hipsométrica (clases cada {res["hipsometria_intervalo_m"]} m)'):
            tabla = pd.DataFrame([{
                "Cota (m s.n.m.)": c["cota"], "Área bajo la cota (km²)": round(c["area_bajo_km2"], 3),
                "Área sobre la cota (km²)": round(c["area_sobre_km2"], 3),
                "Área relativa a/A": round(c["area_sobre_km2"] / res["area_km2"], 4),
                "Altura relativa h/H": round((c["cota"] - hmin) / rel, 4)} for c in clases])
            st.dataframe(tabla, use_container_width=True, hide_index=True)
            st.download_button("⬇️ Descargar tabla (CSV)", tabla.to_csv(index=False).encode("utf-8-sig"),
                               file_name=f'curva_hipsometrica_{cuenca["id"]}.csv', mime="text/csv",
                               key=f'hip_csv_{cuenca["id"]}')
    elif datos:
        linea, marcadores, hmin, hmax = curva_desde_tabla(datos)
        st.altair_chart(grafica_hipsometrica(linea, marcadores, nombre), use_container_width=False)

    if hip:
        resumen.append({"Curva": "Reporte del equipo (QGIS)", "Integral hipsométrica": round(hip["integral"], 3),
                        "Fase del ciclo erosivo": fase_erosiva(hip["integral"]),
                        "Cota mínima (m)": round(hip.get("cota_min") or curva_desde_tabla(datos)[2]) if datos else None,
                        "Cota mediana (m)": round(hip["cota_mediana"]) if hip.get("cota_mediana") else None,
                        "Altitud media (m)": None,
                        "Cota máxima (m)": round(hip.get("cota_max") or datos[-1]["cota"]) if datos else None,
                        "Relieve (m)": round((hip.get("cota_max") or datos[-1]["cota"])
                                             - (hip.get("cota_min") or curva_desde_tabla(datos)[2])) if datos else None})
    if resumen:
        st.dataframe(pd.DataFrame(resumen).astype(object).where(pd.DataFrame(resumen).notna(), "—"),
                     use_container_width=True, hide_index=True)
    if hip and res and res.get("hipsometria_clases"):
        margen_error_hipsometria(hip, datos, res)
    st.caption("Cuenca completa: área sobre cada cota calculada con el área real de cada celda del Copernicus DEM; "
               "integral = (altitud media − cota mínima) / relieve (Pike y Wilson, 1971). Fases según Strahler (1952): "
               "juventud > 0,60; madurez 0,35–0,60; vejez < 0,35. Curvas de referencia idealizadas de cada etapa: "
               "juventud h/H = 1 − (a/A)², madurez h/H = 1 − a/A, vejez h/H = (1 − a/A)².")

    if hip:
        imagen = Path(__file__).parent / hip["imagen"] if hip.get("imagen") else None
        with st.expander("Curva del reporte hipsométrico del equipo (QGIS)", expanded=not res):
            if imagen and imagen.exists():
                st.image(str(imagen))
            elif datos and res and res.get("hipsometria_clases"):
                linea, marcadores, _, _ = curva_desde_tabla(datos)
                st.altair_chart(grafica_hipsometrica(linea, marcadores, "Reporte del equipo"),
                                use_container_width=False)
            st.caption(f'Fuente: {hip["fuente"]}. {hip.get("nota", "")}')


def panel_delimitacion(cuenca):
    pc = punto_de_cierre(cuenca)
    with st.expander("⚙️ Delimitación automática desde el modelo de elevación (DEM)", expanded=pc is None or cierre_provisional(cuenca)):
        st.write("La página descarga el **Copernicus DEM GLO-30** alrededor del punto de cierre y delimita la "
                 "cuenca sola (relleno de depresiones, dirección de flujo D8 y acumulación), igual que en QGIS. "
                 "Cualquiera puede repetir el cálculo con el mismo punto y el mismo DEM.")
        base = pc or (cuenca["ubicacion"]["lat"], cuenca["ubicacion"]["lon"])
        c1, c2, c3, c4, c5 = st.columns([2, 2, 1.6, 1.6, 1.3])
        lat = c1.number_input("Latitud del punto de cierre", value=float(base[0]), format="%.6f",
                              key=f'lat_{cuenca["id"]}')
        lon = c2.number_input("Longitud del punto de cierre", value=float(base[1]), format="%.6f",
                              key=f'lon_{cuenca["id"]}')
        radio = c3.number_input("Radio de ajuste al cauce (m)", min_value=30, max_value=3000, step=30,
                                value=int(radio_snap(cuenca)), key=f'rad_{cuenca["id"]}',
                                help="El punto se mueve a la celda con mayor acumulación de flujo dentro de este radio.")
        aobj = c4.number_input("Área conocida (km², opcional)", min_value=0.0, step=0.5, format="%.2f",
                               value=float(area_objetivo(cuenca) or 0.0), key=f'aobj_in_{cuenca["id"]}',
                               help="Si conoce el área de la cuenca (por ejemplo, la de QGIS), el punto se ubica en la "
                                    "celda del cauce cuya área drenada se parece más a ese valor.")
        c5.write("")
        if c5.button("Delimitar", type="primary", use_container_width=True, key=f'del_{cuenca["id"]}'):
            st.session_state[f'cierre_{cuenca["id"]}'] = (lat, lon)
            st.session_state[f'radio_{cuenca["id"]}'] = int(radio)
            st.session_state[f'aobj_{cuenca["id"]}'] = float(aobj) or None
            st.rerun()
        if cuenca.get("punto_cierre"):
            st.caption(f'Punto guardado: {cuenca["punto_cierre"].get("fuente", "")}')
        if cierre_provisional(cuenca):
            st.warning("🟠 Este punto de cierre es PROVISIONAL. Ingrese el punto definitivo y presione «Delimitar».")
        if pc is None:
            st.info("Esta cuenca aún no tiene punto de cierre. Ingrese sus coordenadas y presione «Delimitar».")


def verificacion_qgis(ver, cuenca, indices_web):
    """Compara los valores calculados por la página con los del equipo en QGIS (QGIS como referencia)."""
    st.subheader("Verificación con QGIS")
    st.caption("Los valores de la página son los que calcula ella misma con el Copernicus DEM. Los de QGIS se usan "
               "solo para verificar que el cálculo está bien hecho.")
    filas = []

    def fila(nombre, unidad, web, qgis):
        if web is None or qgis is None:
            return
        dif = web - qgis
        filas.append({"Parámetro o índice": nombre, "Unidad": unidad, "Página web": web, "QGIS": qgis,
                      "Diferencia (web − QGIS)": round(dif, 3),
                      "Error relativo (%)": round(abs(dif) / abs(qgis) * 100, 2) if qgis else None})

    for clave, qgis in ver.get("valores", {}).items():
        p = cuenca["parametros"].get(clave)
        if p:
            fila(p["nombre"], p["unidad"], p["valor"], qgis)
    for nombre, qgis in ver.get("indices", {}).items():
        f = indices_web.get(nombre, {})
        fila(nombre, f.get("Unidad", "—"), f.get("Valor"), qgis)
    if not filas:
        return
    tabla = pd.DataFrame(filas)
    st.dataframe(tabla, use_container_width=True, hide_index=True)
    nombres = tabla["Parámetro o índice"]
    red = nombres.str.contains("cauces|drenaje|Orden|Número", case=False)
    pend = nombres.str.contains("Pendiente", case=False)
    forma = tabla[~red & ~pend]
    c1, c2, c3 = st.columns(3)
    if len(forma):
        c1.metric("Error medio: forma y tamaño", f"{forma['Error relativo (%)'].mean():.2f} %",
                  help="Área, perímetro, longitud, cotas e índices de forma (Kc, Kf, Re, Rc).")
    if red.any():
        c2.metric("Error medio: red de drenaje", f"{tabla[red]['Error relativo (%)'].mean():.2f} %",
                  help="Depende del umbral de acumulación con que cada programa extrae los cauces.")
    if pend.any():
        c3.metric("Error: pendiente media", f"{tabla[pend]['Error relativo (%)'].mean():.2f} %",
                  help="Depende del DEM: el Copernicus es un modelo de superficie (incluye vegetación y construcciones) "
                       "y su resolución y el método de cálculo de la pendiente cambian el resultado.")
    st.caption(f'QGIS: {ver["fuente"]}' + (f' ({ver["fecha"]})' if ver.get("fecha") else "") + ". "
               "Diferencia = página − QGIS. Error relativo = |página − QGIS| / QGIS × 100. Las diferencias en la red "
               "de drenaje (longitud total, número de cauces, orden, Dd y Fs) se deben sobre todo al umbral de "
               "acumulación con que cada programa extrae los cauces; la página usa el umbral de la sección Red de "
               "drenaje.")
    if ver.get("nota"):
        st.warning(f'🟠 {ver["nota"]}')


def seccion_morfometria(cuenca):
    panel_delimitacion(cuenca)
    res = resultado_automatico(cuenca)
    if res:
        st.success(f"Cuenca delimitada automáticamente: {res['area_km2']:.2f} km² "
                   f"(punto de cierre ajustado {res['desplazamiento_snap_m']:.0f} m hacia el cauce).")
        if res["toca_borde"]:
            st.warning("La cuenca llegó al borde del área descargada: es más grande de lo que esta herramienta puede "
                       "delimitar y el resultado está INCOMPLETO. Mueva el punto de cierre aguas arriba (panel de "
                       "arriba) para trabajar con una cuenca más pequeña.")
        if cierre_provisional(cuenca):
            st.warning("🟠 Resultados PROVISIONALES: dependen de un punto de cierre provisional (ver el panel de arriba).")
    original = cuenca
    cuenca = cuenca_con_automatico(cuenca, res)
    red = red_por_defecto(original) if res else None
    equipo_aparte = original.get("morfometria_equipo")
    if original.get("parametros_no_cargados_qgis"):
        st.warning(f'🟠 {original["parametros_no_cargados_qgis"]}')
    if res and equipo_aparte:
        st.info("La morfometría se calculó sobre la delimitación automática, que tiene la misma forma, el mismo punto "
                "de cierre y la misma cota de salida que la delimitación del equipo en QGIS. El área y la cota máxima "
                "del reporte hipsométrico del equipo no coinciden; se muestran al final para comparar.")
    if res and hay_morfometria_equipo(original):
        if coincide_con_equipo(original, res):
            st.success("La delimitación automática coincide con la del equipo (QGIS): los datos del equipo se "
                       "conservan y los que faltaban se completaron con la delimitación automática.")
        else:
            st.info("La morfometría de esta página viene de la delimitación del equipo (QGIS). La delimitación "
                    "automática se muestra solo como comparación, al final de la sección.")
    params = {k: p for k, p in cuenca["parametros"].items() if p["grupo"] == "morfometria"}
    indices = calcular_indices(cuenca, red)
    por_nombre = {f["Índice"]: f for f in indices}

    def ind(nombre, unidad=""):
        v = por_nombre.get(nombre, {}).get("Valor")
        return "Pendiente" if v is None else f"{v}{unidad}"

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Área", texto_valor(params.get("area")))
    m2.metric("Perímetro", texto_valor(params.get("perimetro")))
    m3.metric("Kc", ind("Coeficiente de compacidad (Kc)"))
    m4.metric("Tc promedio", ind("Tc — promedio de los métodos", " h"))
    m5, m6, m7, m8 = st.columns(4)
    m5.metric("Kf", ind("Factor de forma (Kf)"))
    m6.metric("Densidad de drenaje", ind("Densidad de drenaje (Dd)", " km/km²"))
    m7.metric("Orden de la cuenca", texto_valor(params.get("orden_cuenca")).replace(" —", ""))
    m8.metric("Pendiente media de la cuenca", texto_valor(params.get("pendiente_cuenca")))

    cargados = sum(1 for p in params.values() if p["valor"] is not None)
    if cargados < len(params):
        st.info(f"Datos morfométricos cargados con fuente: {cargados} de {len(params)}. "
                "Los valores faltantes aparecen como «Pendiente» hasta tener una fuente verificable.")

    st.subheader("Parámetros básicos")
    tabla_param = pd.DataFrame([{
        "Parámetro": p["nombre"], "Valor": p["valor"], "Unidad": p["unidad"],
        "Tipo": etiqueta(p), "Fuente": p["fuente"] or "Pendiente",
        "Verificar": p["enlace"],
    } for p in params.values()])
    st.dataframe(tabla_param, use_container_width=True, hide_index=True,
                 column_config={"Verificar": st.column_config.LinkColumn("Verificar", display_text="Abrir fuente")})

    st.subheader("Índices morfométricos calculados")
    tabla_ind = pd.DataFrame(indices)
    for grupo in tabla_ind["Grupo"].unique():
        st.markdown(f"**{grupo}**")
        st.dataframe(tabla_ind[tabla_ind["Grupo"] == grupo].drop(columns="Grupo"), use_container_width=True,
                     hide_index=True)
    st.caption("Cada índice se calcula automáticamente a partir de los parámetros básicos, "
               "con la fórmula y la referencia indicadas para que el cálculo se pueda rehacer.")
    if original.get("verificacion_qgis"):
        verificacion_qgis(original["verificacion_qgis"], cuenca, por_nombre)

    with st.expander("ⓘ Ver detalle de la fuente de cada parámetro"):
        for p in params.values():
            st.markdown(f'**{p["nombre"]}** — {texto_valor(p)}')
            ficha_fuente(p)
            st.markdown("---")

    if res:
        st.subheader("Otros resultados de la delimitación")
        st.dataframe(pd.DataFrame([
            {"Dato": "Altitud mediana de la cuenca", "Valor": round(res.get("altitud_mediana_m", res["altitud_media_m"])),
             "Unidad": "m s.n.m."},
            {"Dato": "Punto de cierre ajustado (lat, lon)",
             "Valor": f'{res["cierre_ajustado"][0]:.5f}, {res["cierre_ajustado"][1]:.5f}', "Unidad": "°"},
            {"Dato": "Resolución del DEM", "Valor": round(res["resolucion_m"], 1), "Unidad": "m"},
            {"Dato": "Umbral para la red de drenaje (longitud total, número y orden de cauces)",
             "Valor": red["umbral_km2"] if red else res["umbral_cauces_km2"], "Unidad": "km²"},
        ]), use_container_width=True, hide_index=True)
        st.caption("Nota: el Copernicus DEM es un modelo de superficie (incluye vegetación y construcciones). "
                   "Los resultados dependen del DEM y del punto de cierre; se recomienda contrastarlos con "
                   "la cartografía del IGAC.")

    seccion_hipsometria(original, res)

    if res and (hay_morfometria_equipo(original) or equipo_aparte):
        st.subheader("Comparación: equipo (QGIS) vs. delimitación automática")
        claves = {"area": ("area_km2", 2), "perimetro": ("perimetro_km", 2), "longitud_axial": ("longitud_axial_km", 2),
                  "longitud_cauce": ("longitud_cauce_km", 2), "longitud_total_cauces": ("longitud_total_cauces_km", 2),
                  "cota_max": ("cota_max_cauce_m", 0), "cota_min": ("cota_min_m", 0),
                  "cota_max_cuenca": ("cota_max_cuenca_m", 0)}
        if equipo_aparte:
            del claves["longitud_total_cauces"]
            eq = {"area": equipo_aparte.get("area_km2"), "cota_min": equipo_aparte.get("cota_min_m"),
                  "cota_max_cuenca": equipo_aparte.get("cota_max_m")}
        else:
            eq = {k: original["parametros"][k]["valor"] for k in claves if k in original["parametros"]}
        st.dataframe(pd.DataFrame([{
            "Parámetro": cuenca["parametros"][k]["nombre"], "Unidad": cuenca["parametros"][k]["unidad"],
            "Equipo (QGIS)": eq.get(k), "Automática": round(res[rk], dec),
        } for k, (rk, dec) in claves.items() if k in cuenca["parametros"]]), use_container_width=True, hide_index=True)
        a_eq = eq.get("area")
        if original.get("diagnostico_area"):
            st.info(f'🔎 **¿Por qué no coinciden las áreas?** {original["diagnostico_area"]}')
        if equipo_aparte:
            st.warning(f'🟠 {equipo_aparte["nota"]}')
            st.caption(f'Equipo: {equipo_aparte["fuente"]}.')
        elif a_eq and abs(res["area_km2"] - a_eq) / a_eq > 0.1:
            st.warning(f"Las áreas difieren en {abs(res['area_km2'] - a_eq) / a_eq * 100:.0f} %: el punto de cierre "
                       "automático no corresponde a la misma cuenca del equipo. Ajuste el punto en el panel de arriba.")

    csv = pd.concat([tabla_param, tabla_ind.rename(columns={"Índice": "Parámetro"})], ignore_index=True)
    st.download_button("⬇️ Descargar morfometría (CSV)", csv.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f'{cuenca["id"]}_morfometria.csv', mime="text/csv")


@st.cache_data(show_spinner=False, ttl=7 * 24 * 3600)
def clima_satelital(lat, lon):
    import clima_nasa
    return clima_nasa.consultar(lat, lon)


def seccion_clima(cuenca):
    import clima_nasa
    st.subheader("Datos de estaciones y documentos oficiales")
    oficiales = [p for p in cuenca["parametros"].values()
                 if p["grupo"] == "clima" and p["tipo"] != "satelital" and p["valor"] is not None]
    for p in oficiales:
        mostrar_parametro(p)
    if not oficiales:
        st.info("🟠 Aún no hay datos de estación cargados para esta cuenca; provisionalmente se usa la "
                "estimación satelital de abajo. Para reemplazarla, descargue la serie de la estación IDEAM "
                "más cercana en el DHIME (http://dhime.ideam.gov.co/atencionciudadano/).")

    st.subheader("Estimación satelital (NASA POWER)")
    punto = punto_de_cierre(cuenca) or (cuenca["ubicacion"]["lat"], cuenca["ubicacion"]["lon"])
    try:
        with st.spinner("Consultando NASA POWER…"):
            sat = clima_satelital(round(punto[0], 4), round(punto[1], 4))
    except Exception as e:
        st.error(f"No se pudo consultar NASA POWER en este momento: {e}")
        return
    metodo = (f"Climatología de NASA POWER ({sat['periodo']}) en el punto ({punto[0]:.4f}, {punto[1]:.4f}). "
              "Resolución aproximada de 0,5° (≈50 km): representa la región, no la cuenca en detalle. "
              "Precipitación anual = suma de las medias mensuales.")
    for nombre, val, unidad in [("Radiación solar media diaria", sat["radiacion_anual"], "kWh/m²/día"),
                                ("Temperatura media", sat["temperatura_anual"], "°C"),
                                ("Precipitación media anual", sat["precipitacion_anual"], "mm")]:
        mostrar_parametro({
            "nombre": nombre, "valor": val, "unidad": unidad, "tipo": "satelital",
            "fuente": clima_nasa.FUENTE, "enlace": sat["url"],
            "fecha_consulta": pd.Timestamp.today().strftime("%Y-%m-%d"),
            "licencia": clima_nasa.LICENCIA, "metodo": metodo,
        })
    if sat.get("elevacion_celda_m") is not None:
        st.caption(f"Altitud media de la celda de NASA POWER: {sat['elevacion_celda_m']:.0f} m s.n.m. "
                   "Si difiere mucho de la altitud de la cuenca, la temperatura real puede ser distinta "
                   "(≈0,6 °C por cada 100 m).")

    st.subheader("Climograma (NASA POWER)")
    tabla = pd.DataFrame(sat["mensual"])
    graf = tabla.set_index(pd.Index([f"{i + 1:02d}-{m}" for i, m in enumerate(tabla["Mes"])], name="Mes"))
    c1, c2 = st.columns(2)
    with c1:
        st.caption("Precipitación mensual (mm)")
        st.bar_chart(graf["Precipitación (mm)"])
    with c2:
        st.caption("Temperatura media mensual (°C)")
        st.line_chart(graf["Temperatura (°C)"])
    st.dataframe(tabla, use_container_width=True, hide_index=True)


def seccion_mapa(cuenca):
    import pydeck as pdk
    u = cuenca["ubicacion"]
    res = resultado_automatico(cuenca, mostrar_errores=False)
    capas = []
    if res:
        poligono = [[lon, lat] for lat, lon in res["contorno"]]
        capas.append(pdk.Layer("PolygonLayer", data=[{"polygon": poligono}], get_polygon="polygon",
                               get_fill_color=[30, 136, 229, 60], get_line_color=[13, 71, 161],
                               line_width_min_pixels=2, stroked=True, filled=True))
        capas.append(pdk.Layer("PathLayer", data=[{"path": [[lon, lat] for lat, lon in res["cauce"]]}],
                               get_path="path", get_color=[0, 90, 200], width_min_pixels=3))
        lat_c, lon_c = res["cierre_ajustado"]
        lats = [p[0] for p in res["contorno"]]
        lons = [p[1] for p in res["contorno"]]
        centro_lat, centro_lon = (max(lats) + min(lats)) / 2, (max(lons) + min(lons)) / 2
        extension = max(max(lats) - min(lats), max(lons) - min(lons), 0.005)
        zoom = max(8.0, min(15.0, math.log2(360 / extension) - 1.3))
    else:
        lat_c, lon_c = u["lat"], u["lon"]
        centro_lat, centro_lon, zoom = lat_c, lon_c, 11
    capas.append(pdk.Layer("ScatterplotLayer", data=[{"lat": lat_c, "lon": lon_c}],
                           get_position="[lon, lat]", get_fill_color=[220, 38, 38], get_radius=120))
    st.pydeck_chart(pdk.Deck(layers=capas, initial_view_state=pdk.ViewState(
        latitude=centro_lat, longitude=centro_lon, zoom=zoom), tooltip=False), height=560)
    if res and cierre_provisional(cuenca):
        st.warning("🟠 Límite PROVISIONAL: se delimitó con un punto de cierre provisional.")
    if res and hay_morfometria_equipo(cuenca) and not coincide_con_equipo(cuenca, res):
        st.warning("Este límite automático NO coincide con la cuenca delimitada por el equipo en QGIS.")
    if res:
        st.caption("🟦 Límite de la cuenca y 🔵 cauce principal, delimitados automáticamente sobre el Copernicus "
                   "DEM GLO-30. 🔴 Punto de cierre.")
    else:
        st.caption(u["nota"])
        st.caption("El límite de la cuenca aparece aquí cuando se delimita en la sección Morfometría.")


# Como en QGIS: azul claro para los cauces de orden 1 y cada vez más oscuro y grueso al subir el orden
COLORES_ORDEN = ["#9ECAE1", "#6BAED6", "#4292C6", "#2171B5", "#08519C", "#08306B", "#041C40", "#000000"]
UMBRALES_RED = [0.05, 0.1, 0.25, 0.5, 1.0]


def seccion_red(cuenca):
    import altair as alt
    res = resultado_automatico(cuenca)
    if not res:
        st.info("La red de drenaje se calcula sobre la cuenca delimitada. Ingrese el punto de cierre en la "
                "sección Morfometría.")
        return
    equipo_distinto = hay_morfometria_equipo(cuenca) and not coincide_con_equipo(cuenca, res)
    if equipo_distinto:
        st.error(f"La cuenca delimitada aquí ({res['area_km2']:.2f} km²) NO es la misma del equipo en QGIS "
                 f"({cuenca['parametros']['area']['valor']} km²). La red de abajo corresponde a la cuenca automática, "
                 "no a la del equipo. Corrija el punto de cierre en Morfometría.")
    elif cierre_provisional(cuenca):
        st.warning("🟠 Red PROVISIONAL: la cuenca se delimitó con un punto de cierre provisional.")

    c1, c2 = st.columns([3, 1.4])
    umbral_def = cuenca.get("umbral_red_km2", 0.1)
    umbral = c1.select_slider(
        "Área mínima para que empiece un cauce (umbral de acumulación)", options=UMBRALES_RED,
        value=umbral_def if umbral_def in UMBRALES_RED else 0.1, key=f'umbral_{cuenca["id"]}',
        format_func=lambda v: f"{v:g} km² (≈{v * 1e6 / res['resolucion_m'] ** 2:.0f} celdas)",
        help="Es el mismo umbral que se pide en QGIS (r.stream.extract, Channel network u otras herramientas). "
             "Un umbral menor genera más cauces de orden 1 y puede subir el orden de la cuenca.")
    con_numeros = c2.toggle("Mostrar el número de orden", value=True, key=f'num_{cuenca["id"]}')
    punto = punto_de_cierre(cuenca)
    with st.spinner("Calculando la red de drenaje y el orden de Strahler…"):
        red = red_cache(round(punto[0], 6), round(punto[1], 6), radio_snap(cuenca), area_objetivo(cuenca), umbral,
                        radio_maximo(cuenca))
    if not red["tramos"]:
        st.warning("Con este umbral no aparece ningún cauce. Elija un umbral menor.")
        return

    area = res["area_km2"]
    n_total = sum(f["numero"] for f in red["por_orden"])
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Orden de la cuenca", red["orden_max"], help="Orden de Strahler del cauce en el punto de cierre.")
    m2.metric("Relación de bifurcación media", f"{red['rb_medio']:.2f}" if red["rb_medio"] else "—",
              help="Promedio de Rb = Nu / Nu+1 (Horton, 1945). En cuencas naturales suele estar entre 3 y 5.")
    m3.metric("Densidad de drenaje", f"{red['longitud_total_km'] / area:.2f} km/km²",
              help="Dd = longitud total de cauces / área (Horton, 1945). Depende del umbral elegido.")
    m4.metric("Frecuencia de cauces", f"{n_total / area:.2f} cauces/km²",
              help="Fs = número total de cauces / área (Horton, 1945).")

    # Mapa de la red (Altair/Vega-Lite): límite punteado en rojo, cauces por orden y número de orden en cada tramo
    alt.data_transformers.disable_max_rows()
    n_ord = red["orden_max"]
    colores = [COLORES_ORDEN[min(u, len(COLORES_ORDEN)) - 1] for u in range(1, n_ord + 1)]
    lineas = pd.DataFrame([(k, t["orden"], i, lon, lat) for k, t in enumerate(red["tramos"])
                           for i, (lon, lat) in enumerate(t["camino"])], columns=["tramo", "orden", "i", "lon", "lat"])
    lineas["ancho"] = 0.8 + 0.7 * (lineas["orden"] - 1)
    contorno = list(res["contorno"]) + [res["contorno"][0]]
    borde = pd.DataFrame([{"i": i, "lon": lon, "lat": lat} for i, (lat, lon) in enumerate(contorno)])
    lat_c, lon_c = res["cierre_ajustado"]
    geo = {"longitude": "lon:Q", "latitude": "lat:Q"}
    capas = [
        alt.Chart(borde).mark_line(color="#DC323C", strokeDash=[6, 4], strokeWidth=2).encode(**geo, order="i:Q"),
        alt.Chart(lineas).mark_line(strokeCap="round", strokeJoin="round").encode(
            **geo, detail="tramo:N", order="i:Q",
            color=alt.Color("orden:O", scale=alt.Scale(domain=list(range(1, n_ord + 1)), range=colores), legend=None),
            strokeWidth=alt.StrokeWidth("ancho:Q", scale=None, legend=None),
            tooltip=[alt.Tooltip("orden:O", title="Orden de Strahler")]),
        alt.Chart(pd.DataFrame([{"lon": lon_c, "lat": lat_c}])).mark_point(
            filled=True, color="#DC2626", size=110, opacity=1).encode(**geo),
    ]
    if con_numeros:
        muchos = len(red["tramos"]) > 400
        etiquetas = pd.DataFrame([{"lon": t["camino"][len(t["camino"]) // 2][0],
                                   "lat": t["camino"][len(t["camino"]) // 2][1], "texto": str(t["orden"])}
                                  for t in red["tramos"] if len(t["camino"]) > 1
                                  and (not muchos or (t["orden"] >= 2 and t["longitud_km"] >= 0.8))])
        if not etiquetas.empty:
            capas.append(alt.Chart(etiquetas).mark_text(fontSize=11, fontWeight="bold", stroke="white",
                                                        strokeWidth=3).encode(**geo, text="texto:N"))
            capas.append(alt.Chart(etiquetas).mark_text(fontSize=11, fontWeight="bold", color="#1F1F1F")
                         .encode(**geo, text="texto:N"))
    mapa = (alt.layer(*capas).project(type="mercator").properties(height=640)
            .configure_view(stroke=None).configure(background="#FFFFFF"))
    st.altair_chart(mapa, use_container_width=True)
    leyenda = " ".join(
        f"<span style='display:inline-flex;align-items:center;gap:6px;margin-right:16px'>"
        f"<span style='display:inline-block;width:28px;height:{max(2, round(1 + 0.9 * (u - 1)))}px;"
        f"background:{colores[u - 1]}'></span>Orden {u}</span>"
        for u in range(1, n_ord + 1))
    st.markdown(f"<div style='margin:4px 0 2px'>{leyenda}"
                "<span style='color:#DC323C;font-weight:700'>- - -</span> Límite de la cuenca &nbsp; "
                "<span style='color:#DC2626'>●</span> Punto de cierre</div>", unsafe_allow_html=True)
    if con_numeros and len(red["tramos"]) > 400:
        st.caption("Para que el mapa se lea, el número de orden solo aparece en los tramos de orden 2 o mayor "
                   "con 0,8 km o más; la tabla incluye todos los cauces. Pase el cursor sobre un cauce para ver su orden.")

    st.subheader("Leyes de Horton por orden")
    tabla = pd.DataFrame([{
        "Orden (u)": f["orden"], "Número de cauces (Nu)": f["numero"],
        "Longitud total (km)": round(f["longitud_km"], 2), "Longitud media (km)": round(f["longitud_media_km"], 3),
        "Rb = Nu / Nu+1": round(f["rb"], 2) if f["rb"] else None,
        "RL = Lu+1 / Lu": round(f["rl"], 2) if f["rl"] else None} for f in red["por_orden"]])
    c1, c2 = st.columns([1.6, 1])
    c1.dataframe(tabla, use_container_width=True, hide_index=True)
    with c2:
        st.caption("Número de cauces por orden")
        st.bar_chart(tabla.set_index("Orden (u)")["Número de cauces (Nu)"], height=230)

    st.caption(
        f"Cálculo GeoCuenca sobre el Copernicus DEM GLO-30 ({res['resolucion_m']:.0f} m): dirección de flujo D8 "
        f"(O'Callaghan y Mark, 1984), cauces donde el área drenada es ≥ {umbral:g} km², orden según Strahler (1957): "
        "dos cauces de orden u forman uno de orden u+1 y, si se unen órdenes distintos, sigue el mayor. Relaciones de "
        "Horton (1945). Código: delineacion.py (función red_strahler). El orden y el número de cauces dependen del "
        "umbral y del DEM, así que para comparar con QGIS use el mismo umbral y el mismo punto de cierre.")


def seccion_calculadora(cuenca):
    cuenca = cuenca_con_automatico(cuenca, resultado_automatico(cuenca, mostrar_errores=False))
    A, P = valor(cuenca, "area"), valor(cuenca, "perimetro")
    La, Lc = valor(cuenca, "longitud_axial"), valor(cuenca, "longitud_cauce")
    Hmax, Hmin = valor(cuenca, "cota_max"), valor(cuenca, "cota_min")

    st.write("Ingrese sus propios datos o use los de la cuenca seleccionada.")
    c1, c2 = st.columns(2)
    with c1:
        a = st.number_input("Área (km²)", min_value=0.0, value=float(A or 0))
        per = st.number_input("Perímetro (km)", min_value=0.0, value=float(P or 0))
        la = st.number_input("Longitud axial (km)", min_value=0.0, value=float(La or 0))
    with c2:
        lc = st.number_input("Longitud del cauce principal (km)", min_value=0.0, value=float(Lc or 0))
        hmax = st.number_input("Cota máxima (m s.n.m.)", value=float(Hmax or 0))
        hmin = st.number_input("Cota mínima (m s.n.m.)", value=float(Hmin or 0))

    def res(nombre, r, unidad=""):
        st.metric(nombre, f'{r["valor"]} {r.get("unidad", unidad)}')
        st.caption(f'Fórmula: {r["formula"]}  \nReferencia: {r["referencia"]}')

    if st.button("Calcular", type="primary"):
        if a > 0 and per > 0:
            res("Kc", calculos.coeficiente_compacidad(per, a))
        if a > 0 and la > 0:
            res("Kf", calculos.factor_forma(a, la))
        if lc > 0 and hmax > hmin:
            s = calculos.pendiente_cauce(hmax, hmin, lc)
            res("Pendiente", s, "m/m")
            res("Tc Kirpich", calculos.tc_kirpich(lc, s["valor"]))
            res("Tc Témez", calculos.tc_temez(lc, s["valor"]))

    st.markdown("---")
    st.subheader("Caudal pico — Método racional")
    c = st.number_input("Coeficiente de escorrentía C", 0.0, 1.0, 0.5)
    i = st.number_input("Intensidad de lluvia (mm/h)", min_value=0.0, value=0.0)
    ar = st.number_input("Área para el método racional (km²)", min_value=0.0, value=float(A or 0))
    if i > 0 and ar > 0:
        res("Caudal pico Q", calculos.caudal_racional(c, i, ar), "m³/s")
        st.warning("El método racional es recomendado para cuencas pequeñas; verifique su aplicabilidad.")


def seccion_fuentes(cuenca):
    st.markdown(
        """
**Fuentes usadas en esta página**

| Fuente | Qué aporta | Condición de uso |
|---|---|---|
| Copernicus DEM GLO-30 (ESA / UE) | Modelo de elevación para la delimitación automática y la morfometría | Licencia libre, citar © DLR / Airbus, Copernicus |
| NASA POWER | Radiación, temperatura y precipitación satelitales; climograma | Libre, citar a NASA POWER Project |
| EOT de Onzaga (2000, 2002) | Clima local y microcuencas | Documento público, citar |
| Minambiente (2009), Santurbán | Estación IDEAM 1602005 de Arboledas | Documento público, citar |
| POMCA río Zulia (Corponor, 2019) | Cuenca mayor del río Arboledas | Documento público, citar |
| Gobernación de Norte de Santander | Nacimiento y desembocadura del río Arboledas | Documento público, citar |

**Fuentes recomendadas para ampliar**

| Fuente | Qué aportaría | Condición de uso |
|---|---|---|
| IDEAM – DHIME / datos.gov.co | Series de precipitación, caudal y temperatura de estaciones | Uso no comercial, citar al IDEAM |
| IGAC – Colombia en Mapas | Cartografía oficial para contrastar la delimitación | CC BY 4.0, citar al IGAC |
| HydroSHEDS | Límites de cuencas y ríos a nivel mundial | v2: CC BY 4.0, citar |
"""
    )
    st.subheader("Clasificación de los datos")
    st.write("🟢 Dato oficial: tal cual lo publica la entidad.")
    st.write("🔵 Calculado por el equipo: se indica fórmula, datos de entrada y referencia.")
    st.write("🟡 Estimación satelital / global: no es medición en sitio; se indica su resolución.")
    st.write("🟠 Provisional: dato completado temporalmente (por ejemplo, con un punto de cierre provisional); "
             "debe revisarse y reemplazarse.")


def seccion_documentos(cuenca):
    refs = cuenca.get("referencias", [])
    st.warning(
        "Estos datos se copian tal como aparecen en cada documento y se refieren a las unidades "
        "(microcuencas, cuencas mayores, estaciones) **según las define ese documento**. "
        "No necesariamente coinciden con la cuenca delimitada por el equipo, por eso no se usan "
        "directamente en la morfometría."
    )
    if not refs:
        st.info("Aún no hay información documental cargada para esta cuenca.")
        return
    tabla = pd.DataFrame([{
        "Tema": x["tema"], "Dato": x["dato"], "Valor": x["valor"],
        "Fuente": x["fuente"], "Ubicación en el documento": x["ubicacion"],
        "Nota": x.get("nota", ""), "Verificar": x["enlace"],
    } for x in refs])
    for tema in tabla["Tema"].unique():
        st.subheader(tema)
        st.dataframe(
            tabla[tabla["Tema"] == tema].drop(columns="Tema"),
            use_container_width=True, hide_index=True,
            column_config={"Verificar": st.column_config.LinkColumn("Verificar", display_text="Abrir documento")},
        )
    st.download_button("⬇️ Descargar información documental (CSV)",
                       tabla.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f'{cuenca["id"]}_documental.csv', mime="text/csv")


FUNCIONES_SECCION = {
    "documentos": seccion_documentos,
    "morfometria": seccion_morfometria,
    "clima": seccion_clima,
    "mapa": seccion_mapa,
    "red": seccion_red,
    "calculadora": seccion_calculadora,
    "fuentes": seccion_fuentes,
}


def pantalla_seccion(cuenca, clave):
    barra_superior(cuenca, con_menu=True)
    icono, titulo, _ = SECCIONES[clave]
    estilo.titulo_seccion(icono, titulo, f'{cuenca["nombre"]}, {cuenca["municipio"]} ({cuenca["departamento"]})')
    FUNCIONES_SECCION[clave](cuenca)
    pie_de_pagina()


# ---------------------------------------------------------------
# 7. ¿QUÉ PANTALLA SE MUESTRA?
# ---------------------------------------------------------------
cid, sec = st.session_state.cuenca_id, st.session_state.seccion
if cid not in por_id:
    pantalla_inicio()
elif sec not in SECCIONES:
    pantalla_menu(por_id[cid])
else:
    pantalla_seccion(por_id[cid], sec)

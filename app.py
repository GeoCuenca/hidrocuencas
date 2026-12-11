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

import functools
import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import importlib

import calculos
import clima_nasa
import delineacion
import estilo
import hidrologia
import escena3d
import coberturas
import urbano
import variabilidad
import geocodificar
import informe
import marca
import metodos

try:  # la exportación a Excel necesita openpyxl; si el servidor aún no la instaló, se ofrece CSV
    import exportar
except ImportError:
    exportar = None

# Recargar los módulos propios en cada ejecución: así los cambios publicados se ven sin reiniciar la app
for _modulo in (calculos, clima_nasa, delineacion, estilo, hidrologia, escena3d, coberturas, urbano, variabilidad, geocodificar, informe, marca, metodos) + ((exportar,) if exportar else ()):
    importlib.reload(_modulo)

# ---------------------------------------------------------------
# 0. CRONÓMETRO (diagnóstico de velocidad): con ?tiempos=1 en la dirección se muestra al final cuánto tardó cada parte
# ---------------------------------------------------------------
_T0 = time.perf_counter()
_TIEMPOS = []


def _cronometrar(f, nombre=None):
    if getattr(f, "_cronometrada", False):
        return f
    etiqueta = nombre or f.__name__

    @functools.wraps(f)
    def g(*a, **k):
        t = time.perf_counter()
        try:
            return f(*a, **k)
        finally:
            _TIEMPOS.append((etiqueta, time.perf_counter() - t))
    g._cronometrada = True
    return g


def _cronometrar_modulo(modulo, prefijo, nombres=None):
    import inspect
    for n, f in list(vars(modulo).items()):
        if inspect.isfunction(f) and f.__module__ == modulo.__name__ and (nombres is None or n in nombres):
            setattr(modulo, n, _cronometrar(f, f"{prefijo}.{n}"))


def _mostrar_tiempos():
    if st.query_params.get("tiempos") != "1":
        return
    total = time.perf_counter() - _T0
    agg = {}
    for n, s in _TIEMPOS:
        c, acum = agg.get(n, (0, 0.0))
        agg[n] = (c + 1, acum + s)
    filas = sorted(({"Parte": n, "Llamadas": c, "Tiempo (s)": round(s, 3)} for n, (c, s) in agg.items()),
                   key=lambda r: -r["Tiempo (s)"])
    with st.expander(f"⏱️ Tiempos de esta ejecución: {total:.2f} s", expanded=True):
        st.dataframe(pd.DataFrame(filas[:60]), use_container_width=True, hide_index=True)


# ---------------------------------------------------------------
# 0b. ARCHIVOS YA ARMADOS (Excel y Word): se guardan en memoria del servidor y se reutilizan mientras los datos de
#     entrada sean los mismos, para no rehacer el archivo en cada clic de la página
# ---------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def _almacen_archivos():
    import collections
    import threading
    return {"datos": collections.OrderedDict(), "candado": threading.Lock()}


def archivo_memo(tipo, fabrica, *partes, maximo=24, guardar=lambda r: True):
    """Devuelve fabrica() y la recuerda con una huella (SHA-1) de todo lo que entra al archivo («partes»). Si algo no
    se puede serializar para la huella, el archivo se arma sin guardarlo."""
    import hashlib
    import pickle
    try:
        # la huella incluye la fecha de modificación de los módulos: si se publica código nuevo, el archivo se rehace
        codigo = tuple(sorted((f.name, f.stat().st_mtime) for f in Path(__file__).parent.glob("*.py")))
        clave = (tipo, hashlib.sha1(pickle.dumps((partes, codigo), protocol=4)).hexdigest())
    except Exception:
        return fabrica()
    alm = _almacen_archivos()
    with alm["candado"]:
        if clave in alm["datos"]:
            alm["datos"].move_to_end(clave)
            return alm["datos"][clave]
    resultado = fabrica()
    if guardar(resultado):
        with alm["candado"]:
            alm["datos"][clave] = resultado
            del_tipo = [k for k in alm["datos"] if k[0] == tipo]
            while len(del_tipo) > maximo:
                alm["datos"].pop(del_tipo.pop(0))
    return resultado


def _adelantar(*tareas):
    """Ejecuta en segundo plano funciones con caché (función, argumentos) para que su resultado ya esté guardado
    cuando la página lo pida. Si algo falla aquí no pasa nada: la página lo vuelve a intentar y muestra el error."""
    import threading
    try:
        from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx
        ctx = get_script_run_ctx()
    except Exception:
        return

    def correr(f, a):
        try:
            f(*a)
        except Exception:
            pass
    for f, a in tareas:
        hilo = threading.Thread(target=correr, args=(f, a), daemon=True)
        add_script_run_ctx(hilo, ctx)
        hilo.start()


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
    "lluvia": ("⛈️", "Lluvia y escorrentía", "Curvas IDF y simulador de crecientes para cada periodo de retorno"),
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
        f"<br><br>🤖 {marca.CONSTANCIA_IA}"
    )


# ---------------------------------------------------------------
# 3b. BÚSQUEDA DE CUENCAS NUEVAS (OpenStreetMap / Nominatim)
# ---------------------------------------------------------------
TIPOS_LUGAR = {"river": "Río", "stream": "Quebrada o arroyo", "canal": "Canal", "city": "Ciudad", "town": "Pueblo",
               "village": "Poblado", "hamlet": "Caserío", "municipality": "Municipio", "locality": "Localidad",
               "administrative": "Municipio", "suburb": "Barrio"}


@st.cache_data(show_spinner=False, ttl=30 * 24 * 3600)
def listado_dane_cache(version=3):
    """Cabeceras municipales y centros poblados de Colombia (DANE, DIVIPOLA / MGN 2025)."""
    return geocodificar.listado_dane()


def buscar_lugares(texto, solo_colombia):
    """Lugares y ríos: DANE para los poblados de Colombia y OpenStreetMap (Nominatim o Photon) para los ríos.
    Solo se guarda en la sesión una búsqueda en la que respondieron todas las fuentes."""
    memoria = st.session_state.setdefault("memoria_busquedas", {})
    clave = (geocodificar.normalizar(texto), solo_colombia)
    if clave in memoria:
        return memoria[clave]
    dane, avisos_dane = None, []
    if solo_colombia:
        try:
            dane, fallas = listado_dane_cache()
            if fallas:
                avisos_dane.append(f"El DANE no entregó {len(fallas)} zona(s) del país; puede faltar algún poblado.")
        except Exception as e:
            avisos_dane.append(f"No se pudo cargar el listado del DANE ({e}); se busca solo en OpenStreetMap.")
    lugares, fuentes, avisos = geocodificar.buscar(texto, solo_colombia, dane)
    resultado = (lugares, fuentes, avisos_dane + avisos)
    if not resultado[2]:
        memoria[clave] = resultado
    return resultado


@st.cache_data(show_spinner=False, max_entries=50, ttl=7 * 24 * 3600)
def desembocadura_cache(osm_id, nombre, version=1):
    return geocodificar.desembocadura(osm_id, nombre)


def crear_cuenca_buscada(lugar):
    """Cuenca con la misma estructura de las del JSON: todo se calcula con la delimitación automática."""
    import copy
    import datetime
    plantilla = copy.deepcopy(cuencas[0]["parametros"])
    for p in plantilla.values():
        p.update(valor=None, fuente=None, enlace=None, fecha_consulta=None, licencia=None, metodo=None,
                 tipo="calculado" if p.get("grupo") == "morfometria" else p.get("tipo"))
    radio = 300 if lugar["es_rio"] else 1000
    lat, lon = lugar["lat"], lugar["lon"]
    hoy = datetime.date.today().isoformat()
    origen = lugar.get("origen", "nominatim")
    nota_rio = None
    if origen == "dane":
        ubic, servicio = f"el centro de la zona urbana de «{lugar['nombre']}»", "el DANE (DIVIPOLA / MGN 2025"
    else:
        ubic = ("el extremo aguas abajo del tramo de río según el sentido de dibujo de OpenStreetMap"
                if lugar["es_rio"] else f"el centro de «{lugar['nombre']}»")
        servicio = f"OpenStreetMap ({'Photon' if origen == 'photon' else 'Nominatim'}"
    descripcion = lugar["descripcion"]
    osm = str(lugar.get("osm", ""))
    if lugar["es_rio"] and lugar.get("desembocadura", True) and osm[:1] in ("W", "w") and osm[1:].isdigit():
        # Cuenca completa del río: se sigue el río aguas abajo hasta su desembocadura
        try:
            fin = desembocadura_cache(int(osm[1:]), lugar["nombre"])
            lat, lon = fin["cierre"]
            radio = 150
            descripcion = descripcion.replace(" Cierre en el último nodo del tramo.", "")
            hacia = f" en el {fin['receptor']}" if fin["receptor"] else ""
            ubic = (f"el río {fin['atras_m']:.0f} m aguas arriba de su desembocadura{hacia} "
                    f"({fin['final'][0]:.5f}, {fin['final'][1]:.5f}), después de seguir {fin['tramos']} tramos con el "
                    f"mismo nombre aguas abajo; así el ajuste al cauce no salta al río que lo recibe")
        except Exception as e:
            nota_rio = f"No se pudo seguir el río hasta su desembocadura ({str(e)[:100]}); se cierra en el tramo encontrado."
    return {
        "id": f'busq_{lugar["osm"]}' + ("_d" if lugar["es_rio"] and lugar.get("desembocadura", True) else ""),
        "busqueda": True,
        "nombre": (f'Cuenca en {lugar["nombre"]}' if not lugar["es_rio"] else f'Cuenca del {lugar["nombre"]}'
                   + ("" if lugar.get("desembocadura", True) or lugar["municipio"] in ("—", lugar["nombre"])
                      else f' (tramo en {lugar["municipio"]})')),
        "corriente_principal": lugar["nombre"] if lugar["es_rio"] else None,
        "corriente_principal_nota": nota_rio,
        "municipio": lugar["municipio"], "departamento": lugar["departamento"], "pais": lugar["pais"],
        "autoridad_ambiental": "por identificar", "ubicacion": {"lat": lat, "lon": lon},
        "parametros": plantilla, "referencias": [], "radio_max_grados": 1.5,
        "punto_cierre": {"lat": lat, "lon": lon, "radio_snap_m": radio, "provisional": True,
                         "fuente": f"Punto de cierre en {ubic}, según {servicio}, consulta del {hoy}: "
                                   f"{descripcion}). Se ajusta a la celda con mayor acumulación de flujo "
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
    with st.spinner("Siguiendo el río hasta su desembocadura…" if lugar["es_rio"] else "Preparando la cuenca…"):
        c = crear_cuenca_buscada(lugar)
    st.session_state.cuencas_buscadas[c["id"]] = c
    ir(c["id"])


def bloque_busqueda_nueva(texto):
    st.subheader("Buscar una cuenca nueva")
    st.caption("La página ubica el municipio o centro poblado en el listado oficial del DANE (DIVIPOLA 2025) y los "
               "ríos y quebradas en OpenStreetMap; luego delimita la cuenca con el Copernicus DEM y calcula los mismos "
               "parámetros que en Onzaga y Arboledas. Puede escribir solo el nombre, «nombre, departamento» "
               "(por ejemplo «Pamplona, Norte de Santander») o «río …» / «quebrada …» para buscar corrientes. "
               "No importan las tildes ni las mayúsculas.")
    solo_co = st.toggle("Buscar solo en Colombia", value=True, key="solo_co")
    if st.session_state.get("busqueda_hecha") != (texto, solo_co):
        st.caption(f"Presione la lupa 🔎 junto al buscador para buscar «{texto}» en el mapa.")
        return
    try:
        with st.spinner("Buscando en el DANE y en OpenStreetMap… (la primera búsqueda descarga el listado del DANE)"):
            lugares, fuentes, avisos = buscar_lugares(texto, solo_co)
    except Exception as e:
        st.error(f"No se pudo hacer la búsqueda en este momento: {e}. Intente de nuevo en un minuto.")
        return
    for aviso in avisos:
        st.caption(f"⚠️ {aviso}")
    if not lugares:
        st.warning("No se encontraron municipios, poblados ni ríos con ese nombre. Pruebe con otro nombre, agregue el "
                   "departamento (por ejemplo, «Chitagá, Norte de Santander») o desactive «Buscar solo en Colombia».")
        return
    for i in range(0, len(lugares), 2):
        cols = st.columns(2)
        for col, lug in zip(cols, lugares[i:i + 2]):
            with col:
                with st.container(border=True, height=285 if lug["es_rio"] else 235):
                    lugar_txt = (f'{lug["municipio"]}, {lug["departamento"]}' if lug["municipio"] != lug["nombre"]
                                 else lug["departamento"])
                    estilo.tarjeta("🌊" if lug["es_rio"] else ("🏙️" if lug["tipo"] == "Cabecera municipal" else "📍"),
                                   lug["nombre"],
                                   f'{lug["tipo"]} · {lugar_txt} ({lug["pais"]})<br>'
                                   + ("Tramo encontrado, extremo aguas abajo: " if lug["es_rio"] else "Centro: ")
                                   + f'{lug["lat"]:.5f}, {lug["lon"]:.5f}'
                                   + (" · DANE" if lug.get("origen") == "dane" else " · OpenStreetMap"))
                    if lug["es_rio"]:
                        st.button("Cuenca completa (hasta la desembocadura)", key=f'busq_{lug["osm"]}_d',
                                  on_click=abrir_cuenca_buscada, args=(dict(lug, desembocadura=True),),
                                  type="primary", use_container_width=True)
                        st.button("Cerrar la cuenca en este tramo", key=f'busq_{lug["osm"]}',
                                  on_click=abrir_cuenca_buscada, args=(dict(lug, desembocadura=False),),
                                  use_container_width=True)
                    else:
                        st.button("Delimitar y ver la cuenca", key=f'busq_{lug["osm"]}',
                                  on_click=abrir_cuenca_buscada, args=(lug,), type="primary",
                                  use_container_width=True)
    if any(l["es_rio"] for l in lugares):
        st.caption("🌊 OpenStreetMap divide los ríos en tramos. «Cuenca completa» sigue el río aguas abajo, tramo por "
                   "tramo, hasta donde desemboca en otro río, un lago o el mar, y cierra la cuenca ahí. «Cerrar en "
                   "este tramo» la cierra en el extremo aguas abajo del tramo encontrado (cuenca más pequeña). Los 📍 "
                   "municipios y poblados cierran la cuenca en el cauce principal más cercano a su centro.")
    st.caption("Fuentes de esta búsqueda: " + "; ".join(geocodificar.FUENTES[f] for f in fuentes) + ".")


# ---------------------------------------------------------------
# 4. PANTALLA 1 — INICIO: elegir la cuenca
# ---------------------------------------------------------------
def pantalla_inicio():
    estilo.encabezado("GeoCuenca", "Consulte la forma, el relieve y el clima de cuencas hidrográficas. "
                      "Cada dato indica de dónde sale, para que usted lo pueda verificar.", clase="hc-portada",
                      fuentes=["Copernicus DEM GLO-30", "NASA POWER e IMERG", "IDEAM", "IGAC", "DANE", "OpenStreetMap"])

    izq, _ = st.columns([3, 2])
    with izq:
        # Lupa pegada al buscador: busca el texto como cuenca nueva (DANE y OpenStreetMap)
        c_txt, c_lupa = st.container(key="buscador").columns([11, 1.4], gap="small", vertical_alignment="center")
        texto = c_txt.text_input("Buscar cuenca", placeholder="Buscar por nombre, municipio, departamento o río",
                                 label_visibility="collapsed").strip()
        if c_lupa.button("🔎", key="btn_lupa", type="primary", use_container_width=True,
                         help="Buscar este nombre como cuenca nueva en el mapa (DANE y OpenStreetMap)") and texto:
            st.session_state.busqueda_hecha = (texto, st.session_state.get("solo_co", True))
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
                with st.container(border=True, height=262):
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
            "lluvia": "Abrir simulador",
            "calculadora": "Usar calculadora", "documentos": "Ver documentos", "fuentes": "Ver fuentes"}


def barra_superior(cuenca, con_menu=False):
    c1, c2, _ = st.columns([2.1, 2.6, 3.3], gap="small")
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
    bloque_informe_word(cuenca)
    st.subheader("¿Qué quiere consultar?")

    claves = list(SECCIONES)
    por_fila = 4 if len(claves) > 6 else 3
    for i in range(0, len(claves), por_fila):
        cols = st.columns(por_fila)
        for col, clave in zip(cols, claves[i:i + por_fila]):
            icono, titulo, texto = SECCIONES[clave]
            with col:
                with st.container(border=True, height=252):
                    estilo.tarjeta(icono, titulo, texto)
                    st.button(ACCIONES[clave], key=f"sec_{clave}", on_click=ir, args=(cuenca["id"], clave),
                              type="primary", use_container_width=True)
    pie_de_pagina()


MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def bloque_informe_word(cuenca):
    """Botón del menú de la cuenca: informe en Word con todos los parámetros de la página."""
    clave = f'word_{cuenca["id"]}'
    with st.container(border=True):
        c1, c2 = st.columns([3, 1.6], vertical_alignment="center")
        c1.markdown("**📄 Informe en Word de la cuenca** — todo el menú con sus gráficas y tablas: Morfometría, "
                    "Clima (con la variabilidad climática), Mapa, Red de drenaje y Lluvia y escorrentía (curvas IDF, "
                    "número de curva y crecientes de diseño), más los métodos y las fuentes.")
        if c2.button("📄 Generar informe en Word", key=f"btn_{clave}", type="primary", use_container_width=True,
                     help="La primera vez puede tardar 2–3 minutos (delimitación, NASA POWER, GPM IMERG, NOAA, coberturas y "
                          "suelos para el número de curva)."):
            with st.spinner("Preparando el informe en Word: morfometría, clima, mapas, red de drenaje y lluvia y "
                            "escorrentía…"):
                cid = cuenca["id"]
                st.session_state[clave] = archivo_memo(
                    "docx", lambda: preparar_informe_word(cuenca),
                    cuenca, st.session_state.get(f"sim_elegido_{cid}"), umbral_elegido(cuenca), numeros_elegidos(cuenca),
                    str(__import__("datetime").date.today()),
                    maximo=8, guardar=lambda r: r[0] is not None and not any(a.startswith("No se") for a in r[1]))
        if clave in st.session_state:
            datos, avisos = st.session_state[clave]
            if datos:
                c2.download_button("⬇️ Descargar informe (Word)", datos, file_name=f'{cuenca["id"]}_informe.docx',
                                   mime=MIME_DOCX, use_container_width=True, key=f"dl_{clave}")
            for a in avisos:
                st.caption(f"⚠️ {a}")


def preparar_informe_word(cuenca):
    """Reúne lo mismo que muestran las secciones del menú (Morfometría, Clima, Mapa, Red de drenaje y Lluvia y
    escorrentía) y arma el .docx. Devuelve (bytes o None, avisos)."""
    import informe_word
    avisos = []
    try:
        res = resultado_automatico(cuenca, mostrar_errores=False)
        if not res:
            avisos.append("No se pudo delimitar la cuenca: el informe no trae morfometría automática, hipsometría, "
                          "red de drenaje, mapas ni lluvia y escorrentía. Revise el punto de cierre en Morfometría.")
        completa = cuenca_con_automatico(cuenca, res)
        red = red_por_defecto(cuenca) if res else None
        params = {k: p for k, p in completa["parametros"].items() if p["grupo"] == "morfometria"}
        indices = calcular_indices(completa, red)
        mapas = mapas_cuenca(cuenca, res, red)
        comp = ref = None
        if res:
            c, ref = comparacion_referencia(res)
            if c:
                comp = dict(c, url=ref["url"], fuente=delineacion.FUENTE_GW)
            else:
                ref = None
        punto = punto_de_cierre(cuenca) or (cuenca["ubicacion"]["lat"], cuenca["ubicacion"]["lon"])
        clima = variab = lluvia = None
        try:
            clima = clima_satelital(round(punto[0], 4), round(punto[1], 4))
        except Exception as e:
            avisos.append(f"No se incluyó el clima medio de NASA POWER: {e}")
        try:
            variab = datos_variabilidad(cuenca, punto)
        except Exception as e:
            avisos.append(f"No se incluyó la variabilidad climática: {e}")
        if res:
            try:
                lluvia = datos_lluvia_informe(cuenca, completa, res, indices)
            except Exception as e:
                avisos.append(f"No se incluyó la lluvia y escorrentía: {e}")
        if res and cierre_provisional(cuenca):
            avisos.append("Resultados provisionales: la cuenca se delimitó con un punto de cierre provisional.")
        d = dict(cuenca=cuenca, params=params, indices=indices, res=res, red=red, mapas=mapas, comparacion=comp,
                 clima=clima, variab=variab, lluvia=lluvia, punto=punto,
                 clima_oficial=[p for p in cuenca["parametros"].values()
                                if p["grupo"] == "clima" and p["tipo"] != "satelital" and p["valor"] is not None],
                 fuentes=fuentes_informe(indices, res, comp, clima, variab),
                 avisos=[a for a in avisos if a.startswith(("Resultados provisionales", "No se pudo delimitar"))])
        d.update(datos_morfometria_informe(cuenca, completa, res, red))
        if res:
            d.update(datos_mapa_informe(cuenca, res, ref))
        return informe_word.informe_cuenca(d), avisos
    except Exception as e:
        return None, avisos + [f"No se pudo generar el informe en Word: {e}"]


def datos_morfometria_informe(original, cuenca, res, red):
    """Las tablas de la sección Morfometría que no salen directamente de los parámetros."""
    d = {}
    if res:
        d["otros"] = [("Altitud mediana de la cuenca", round(res.get("altitud_mediana_m", res["altitud_media_m"])),
                       "m s.n.m."),
                      ("Punto de cierre ajustado (lat, lon)",
                       f'{res["cierre_ajustado"][0]:.5f}; {res["cierre_ajustado"][1]:.5f}'.replace(".", ","), "°"),
                      ("Desplazamiento del punto de cierre hacia el cauce", round(res["desplazamiento_snap_m"]), "m"),
                      ("Resolución del DEM", round(res["resolucion_m"], 1), "m"),
                      ("Celdas de la cuenca", res["celdas"], "celdas"),
                      ("Umbral de la red de drenaje", red["umbral_km2"] if red else res["umbral_cauces_km2"], "km²")]
    notas = []
    if original.get("parametros_no_cargados_qgis"):
        notas.append(original["parametros_no_cargados_qgis"])
    if res and hay_morfometria_equipo(original):
        notas.append("La delimitación automática coincide con la del equipo (QGIS): los datos del equipo se conservan y "
                     "los que faltaban se completaron con la delimitación automática."
                     if coincide_con_equipo(original, res) else
                     "La morfometría viene de la delimitación del equipo (QGIS); la automática se muestra solo como "
                     "comparación.")
    d["nota_equipo"] = " ".join(notas)
    ver = original.get("verificacion_qgis")
    if ver:
        filas = []
        for clave in ("area", "perimetro", "longitud_axial"):
            p, q = cuenca["parametros"].get(clave), ver.get("valores", {}).get(clave)
            if p and p["valor"] is not None and q is not None:
                filas.append((p["nombre"], p["unidad"], p["valor"], q, round(abs(p["valor"] - q) / q * 100, 2)))
        if filas:
            d["ver_qgis"] = {"filas": filas, "fuente": ver["fuente"]}
    hip = original.get("hipsometria") or {}
    datos = hip.get("datos") or []
    if res and res.get("hipsometria_clases"):
        hmin, hmax = res["cota_min_m"], res["cota_max_cuenca_m"]
        hi = res["integral_hipsometrica"]
        resumen = [("Cuenca completa (delimitación)", round(hi, 3), fase_erosiva(hi), round(hmin),
                    round(res["cota_mediana_m"]), round(res["altitud_media_m"]), round(hmax), round(hmax - hmin))]
        if hip and datos:
            linea, _, hmin_q, hmax_q = curva_desde_tabla(datos)
            hmin_q, hmax_q = hip.get("cota_min", hmin_q), hip.get("cota_max", hmax_q)
            d["curva_equipo"] = linea
            resumen.append(("Reporte del equipo (QGIS)", round(hip["integral"], 3), fase_erosiva(hip["integral"]),
                            round(hmin_q), round(hip["cota_mediana"]) if hip.get("cota_mediana") else "—", "—",
                            round(hmax_q), round(hmax_q - hmin_q)))
            margen = []
            for nombre, web, q, dec, u in (
                    ("Integral hipsométrica", hi, hip.get("integral"), 3, "—"),
                    ("Cota mínima", hmin, hmin_q, 1, "m s.n.m."),
                    ("Cota mediana", res.get("cota_mediana_m"), hip.get("cota_mediana"), 1, "m s.n.m."),
                    ("Cota máxima", hmax, hmax_q, 1, "m s.n.m."), ("Relieve", hmax - hmin, hmax_q - hmin_q, 1, "m")):
                if web is not None and q is not None:
                    margen.append((nombre, u, round(web, dec), round(q, dec), round(web - q, dec),
                                   round(abs(web - q) / abs(q) * 100, 2) if q else "—"))
            d["hip_margen"] = margen
        d["hip_resumen"] = resumen
    equipo_aparte = original.get("morfometria_equipo")
    if res and (hay_morfometria_equipo(original) or equipo_aparte):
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
        d["comp_equipo"] = [(cuenca["parametros"][k]["nombre"], cuenca["parametros"][k]["unidad"],
                             eq.get(k) if eq.get(k) is not None else "—", round(res[rk], dec))
                            for k, (rk, dec) in claves.items() if k in cuenca["parametros"]]
        notas = []
        if original.get("diagnostico_area"):
            notas.append(f'¿Por qué no coinciden las áreas? {original["diagnostico_area"]}')
        if equipo_aparte:
            notas.append(f'{equipo_aparte["nota"]} Equipo: {equipo_aparte["fuente"]}.')
        d["comp_equipo_notas"] = notas
    return d


def datos_mapa_informe(cuenca, res, ref):
    """El mapa de la sección Mapa (sin mapa base): cuenca, cauce, cierre, zonas urbanas y cuenca de Global Watersheds."""
    lats = [p[0] for p in res["contorno"]]
    lons = [p[1] for p in res["contorno"]]
    extension = max(max(lats) - min(lats), max(lons) - min(lons), 0.005)
    margen = 0.1 * extension
    caja = (round(min(lons) - margen, 4), round(min(lats) - margen, 4), round(max(lons) + margen, 4),
            round(max(lats) + margen, 4))
    notas, urb = [], None
    try:
        urb = urbano_mapa_cache(caja, "colombia" in str(cuenca.get("pais", "")).lower())
        if urb and urb["zonas"]:
            notas.append("Zonas urbanas (cabeceras municipales y centros poblados) con su plano de manzanas: "
                         f"{urbano.FUENTES['dane'][0]} ({urbano.FUENTES['dane'][1]}).")
        notas += list((urb or {}).get("avisos", []))
    except Exception as e:
        notas.append(f"No se pudieron consultar las zonas urbanas: {e}")
    if cierre_provisional(cuenca):
        notas.append("Límite PROVISIONAL: se delimitó con un punto de cierre provisional.")
    if hay_morfometria_equipo(cuenca) and not coincide_con_equipo(cuenca, res):
        notas.append("Este límite automático NO coincide con la cuenca delimitada por el equipo en QGIS.")
    lat, lon = res["cierre_ajustado"]
    sub = (f'{cuenca["municipio"]}, {cuenca["departamento"]} ({cuenca["pais"]}). Punto de cierre: '
           f'{informe._es(f"{lat:.5f}")}; {informe._es(f"{lon:.5f}")}.')
    fuente = (f"Fuente: Copernicus DEM GLO-30 (≈{res['resolucion_m']:.0f} m), delimitación automática D8 con GeoCuenca"
              + ("; zonas urbanas y manzanas: DANE, MGN 2025" if urb and urb["zonas"] else "")
              + ("; cuenca de referencia: Global Watersheds (MERIT-Hydro)" if ref else "")
              + ". Coordenadas geográficas WGS84.")
    png = informe.mapa_ubicacion(res, f'Mapa de ubicación: {cuenca["nombre"]}', sub, fuente, urb,
                                 ref["anillos"] if ref else None)
    return {"mapa_ubicacion": png, "notas_mapa": notas}


def datos_lluvia_informe(cuenca, completa, res, indices):
    """Lo mismo que calcula la sección Lluvia y escorrentía con la opción automática (lluvia satelital IMERG y CN
    automático), con los parámetros de la simulación que se hayan elegido en la página o, si no, los de defecto."""
    import datetime
    cid = cuenca["id"]
    ss = st.session_state
    area = valor(completa, "area")
    d = {"avisos": []}
    celdas, _ = hidrologia.celdas_imerg(res["contorno"])
    maximos, urls, _ = lluvia_imerg_cache(tuple(celdas), f"{datetime.date.today().year - 1}1231")
    if not maximos:
        d["avisos"].append("NASA GPM IMERG no devolvió años completos para esta cuenca.")
        return d
    valores = [m["mm"] for m in maximos]
    g = hidrologia.gumbel(valores)
    p24 = {T: hidrologia.FACTOR_24H * hidrologia.gumbel_cuantil(g, T) for T in hidrologia.PERIODOS}
    eq = hidrologia.ajustar_idf(p24)
    d.update(maximos=maximos, valores=valores, g=g, p24=p24, eq=eq, tabla=hidrologia.tabla_idf(p24),
             origen=f"{hidrologia.FUENTE_IMERG}. Promedio diario de {len(celdas)} celda(s) de 0,1° dentro de la cuenca, "
                    f"{maximos[0]['anio']}–{maximos[-1]['anio']}. Consultas: " + " · ".join(urls[:3])
                    + (" …" if len(urls) > 3 else ""))
    tcs = {f["Índice"].replace("Tc — ", ""): f["Valor"] for f in indices
           if f["Grupo"] == "Tiempo de concentración" and f["Valor"] is not None}
    if not tcs or not area:
        d["avisos"].append("Sin tiempo de concentración no se puede simular la creciente.")
        return d
    e = ss.get(f"sim_elegido_{cid}") or {}  # lo elegido en el simulador de la página, si se usó
    if e:
        metodo_tc, tc, T, dt, dur, amc, qb = e["metodo_tc"], e["tc"], e["T"], e["dt"], e["dur"], e["amc"], e["qb"]
    else:
        metodo_tc = "promedio de los métodos" if "promedio de los métodos" in tcs else list(tcs)[0]
        tc, T, amc, qb = tcs[metodo_tc], 25, "II", 0.0
        op_dt = [5, 10, 15, 20, 30, 60]
        dt = op_dt[max(i for i, v in enumerate(op_dt) if v <= max(0.133 * tc * 60, 5))]
        dur = min(24.0, max(dt / 60, math.ceil(tc)))
        d["avisos"].append("La simulación usa los valores por defecto de la página (T = 25 años, Tc promedio, humedad "
                           "media II, sin caudal base y CN automático). Si usa el simulador antes de generar el "
                           "informe, el informe toma lo que usted elija allí.")
    dur_min = round(dur * 60 / dt) * dt
    cn2, origen_cn, auto = None, "", None
    if e and not e.get("cn_auto"):
        cn2, origen_cn = float(e["cn2"]), e["origen_cn"]
    if not cn2:
        try:
            pc = punto_de_cierre(cuenca)
            auto = cn_auto_cache(round(pc[0], 6), round(pc[1], 6), radio_snap(cuenca), area_objetivo(cuenca),
                                 radio_maximo(cuenca), "colombia" in str(cuenca.get("pais", "")).lower())
        except Exception as e:
            d["avisos"].append(f"No se pudo calcular el CN automático: {e}")
        if auto:
            cn2 = auto["cn"]
            nombres = " y ".join(f[0].split(" — ")[0].split(",")[0] for f in auto["fuentes"])
            origen_cn = f"Automático ({nombres}) con valores del TR-55 (USDA-NRCS, 1986)"
    if not cn2:
        return d
    cn = min(hidrologia.cn_por_humedad(cn2, amc), 99.9)
    sim = hidrologia.simular(eq, T, dur_min, dt, cn, area, tc, qb)
    picos = []
    for T_ in hidrologia.PERIODOS:
        s_ = hidrologia.simular(eq, T_, dur_min, dt, cn, area, tc, qb)
        picos.append({"T": T_, "p": s_["p_total"], "pe": s_["pe_total"], "q": s_["q_pico"], "t": s_["t_pico_h"],
                      "v": s_["volumen_m3"] / 1e6})
    d.update(T=T, cn2=cn2, origen_cn=origen_cn, cn_auto=auto, sim=sim, picos=picos, parametros_sim=[
        ("Periodo de retorno", T, "años"), ("Duración de la tormenta", dur_min / 60, "h"),
        ("Intervalo de cálculo Δt", dt, "min"), ("Área de la cuenca", round(area, 2), "km²"),
        ("Tiempo de concentración", round(tc, 3), "h"), ("Método de Tc", metodo_tc, ""),
        ("CN (condición II)", round(cn2, 1), "—"), ("Humedad antecedente", amc, ""),
        ("CN usado", round(cn, 1), "—"), ("Caudal base", qb, "m³/s"),
        ("Lluvia total", round(sim["p_total"], 2), "mm"), ("Lluvia efectiva", round(sim["pe_total"], 2), "mm"),
        ("Coeficiente de escorrentía", round(sim["coef_escorrentia"], 3), "—"),
        ("Caudal pico", round(sim["q_pico"], 2), "m³/s"), ("Hora del pico", round(sim["t_pico_h"], 2), "h"),
        ("Volumen escurrido", round(sim["volumen_m3"]), "m³")])
    return d


# ---------------------------------------------------------------
# 6. PANTALLA 3 — SECCIONES
# ---------------------------------------------------------------
# ---------- Delimitación automática (Copernicus DEM) ----------
@st.cache_data(show_spinner=False, max_entries=20)
def delimitar_cache(lat, lon, radio_snap_m=90, area_objetivo_km2=None, radio_max=0.64, version=8):
    # version: se sube cuando cambia lo que devuelve delineacion.py, para no reutilizar resultados viejos.
    # radio_max puede ser (radio, True) para las cuencas buscadas: ventana a la medida de la cuenca de Global
    # Watersheds y DEM remuestreado si la cuenca es muy grande (ver radio_maximo).
    import delineacion
    buscada = isinstance(radio_max, tuple) and radio_max[1]
    radio = radio_max[0] if isinstance(radio_max, tuple) else radio_max
    return delineacion.delimitar(lat, lon, radio_snap_m=radio_snap_m, area_objetivo_km2=area_objetivo_km2,
                                 radio_max=radio, referencia=buscada,
                                 max_celdas=delineacion.MAX_CELDAS if buscada else None)


@st.cache_data(show_spinner=False, max_entries=40, ttl=7 * 24 * 3600)
def referencia_cache(lat, lon, version=1):
    """Cuenca del mismo punto de cierre según Global Watersheds (MERIT-Hydro), para comparar."""
    import delineacion
    return delineacion.cuenca_referencia(lat, lon, timeout=45)


def comparacion_referencia(res):
    """Compara la cuenca calculada con la de Global Watersheds en el mismo punto de cierre (ya ajustado al cauce).
    Devuelve (comparación, referencia) o (None, mensaje de error). Si el servicio falla, no se vuelve a consultar
    ese punto en la misma sesión (para no hacer esperar la página en cada clic)."""
    lat, lon = round(res["cierre_ajustado"][0], 6), round(res["cierre_ajustado"][1], 6)
    fallas = st.session_state.setdefault("gw_fallas", {})
    if (lat, lon) in fallas:
        return None, fallas[(lat, lon)]
    try:
        ref = referencia_cache(lat, lon)
        return _comparar_cache(res, lat, lon, res["celdas"], res["resolucion_m"]), ref
    except Exception as e:
        fallas[(lat, lon)] = str(e)[:160]
        return None, fallas[(lat, lon)]


@st.cache_data(show_spinner=False, max_entries=40)
def _comparar_cache(_res, lat, lon, celdas, resolucion_m):
    # _res no se usa como clave (es grande); la identifican el punto de cierre, el número de celdas y la resolución
    import delineacion
    return delineacion.comparar_con_referencia(_res, referencia_cache(lat, lon))


@st.cache_data(show_spinner=False, max_entries=40)
def red_cache(lat, lon, radio_snap_m, area_objetivo_km2, umbral_km2, radio_max=0.64):
    import delineacion
    res = delimitar_cache(lat, lon, radio_snap_m, area_objetivo_km2, radio_max)
    return delineacion.red_strahler(res["_red"], umbral_km2)


def umbral_elegido(cuenca):
    """Umbral de la red de drenaje: el que se eligió en la sección Red de drenaje o, si no se ha abierto, el de la
    cuenca. Así la morfometría, los mapas, el Excel y el Word usan la MISMA red que se ve en la página."""
    return st.session_state.get(f'umbral_elegido_{cuenca["id"]}', cuenca.get("umbral_red_km2", 0.1))


def numeros_elegidos(cuenca):
    return st.session_state.get(f'numeros_elegido_{cuenca["id"]}', True)


def red_por_defecto(cuenca):
    """Red de drenaje con el umbral elegido en la sección Red de drenaje (ver umbral_elegido)."""
    punto = punto_de_cierre(cuenca)
    if not punto:
        return None
    try:
        return red_cache(round(punto[0], 6), round(punto[1], 6), radio_snap(cuenca), area_objetivo(cuenca),
                         umbral_elegido(cuenca), radio_maximo(cuenca))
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
    """Medio lado máximo (grados) de la ventana del DEM. Para las cuencas buscadas devuelve (radio, True): la ventana
    se dimensiona con la cuenca de Global Watersheds del mismo punto y, si pasa de 4 millones de celdas, el DEM se
    lee remuestreado (promedio) para que la cuenca salga completa sin agotar la memoria del servidor."""
    if cuenca.get("busqueda"):
        return (cuenca.get("radio_max_grados", 1.5), True)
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
    ("Etapa de juventud", lambda x: 1 - x ** 2, "#F28B82", [6, 4]),
    ("Etapa de madurez", lambda x: 1 - x, "#9BD67E", [2, 3]),
    ("Etapa de vejez", lambda x: (1 - x) ** 2, "#F2B544", [8, 3, 2, 3]),
]


def grafica_hipsometrica(linea, marcadores, nombre):
    """linea y marcadores: listas de (a/A, h/H). Devuelve el gráfico con la curva y las tres de referencia."""
    import altair as alt
    xs = [k / 50 for k in range(51)]
    filas = [{"a/A": a, "h/H": h, "Curva": nombre, "i": k} for k, (a, h) in enumerate(linea)]
    for etiqueta, f, _, _ in REFERENCIAS_HIPS:
        filas += [{"a/A": x, "h/H": f(x), "Curva": etiqueta, "i": k} for k, x in enumerate(xs)]
    dominio = [nombre] + [r[0] for r in REFERENCIAS_HIPS]
    colores = ["#38D3E3"] + [r[2] for r in REFERENCIAS_HIPS]
    trazos = [[1, 0]] + [r[3] for r in REFERENCIAS_HIPS]
    eje = dict(values=[0, 0.2, 0.4, 0.6, 0.8, 1.0], format=".1f", grid=True, gridColor="#93B3BD", gridOpacity=0.16,
               titleFontSize=14, titleFontWeight="bold", labelFontSize=12, titleColor="#E4F2F5", labelColor="#93B3BD",
               domainColor="#2A4A58", tickColor="#2A4A58")
    x = alt.X("a/A:Q", title="Área relativa (a/A)", scale=alt.Scale(domain=[0, 1], nice=False), axis=alt.Axis(**eje))
    y = alt.Y("h/H:Q", title="Altura relativa (h/H)", scale=alt.Scale(domain=[0, 1], nice=False), axis=alt.Axis(**eje))
    leyenda = alt.Legend(orient="bottom", columns=2, title=None, labelFontSize=13, symbolStrokeWidth=3,
                         symbolType="stroke", symbolSize=500, columnPadding=30, labelColor="#E4F2F5")
    # color y tipo de trazo con el mismo campo y la misma leyenda: Vega-Lite las une en una sola
    color = alt.Color("Curva:N", scale=alt.Scale(domain=dominio, range=colores), legend=leyenda)
    trazo = alt.StrokeDash("Curva:N", scale=alt.Scale(domain=dominio, range=trazos), legend=leyenda)
    datos = pd.DataFrame(filas)
    lineas = alt.Chart(datos).mark_line(strokeWidth=2).encode(
        x=x, y=y, color=color, strokeDash=trazo, order="i:Q",
        size=alt.condition(alt.datum.Curva == nombre, alt.value(3.2), alt.value(1.6)),
        tooltip=[alt.Tooltip("Curva:N"), alt.Tooltip("a/A:Q", format=".3f"), alt.Tooltip("h/H:Q", format=".3f")])
    puntos = alt.Chart(pd.DataFrame([{"a/A": a, "h/H": h, "Curva": nombre} for a, h in marcadores])).mark_point(
        filled=True, size=75, color="#38D3E3", opacity=1, stroke="#06141B", strokeWidth=1.5).encode(
        x=x, y=y, tooltip=[alt.Tooltip("a/A:Q", format=".3f"), alt.Tooltip("h/H:Q", format=".3f")])
    return ((lineas + puntos).properties(width=640, height=470)
            .configure_view(stroke="#2A4A58", strokeWidth=1).configure(background="#081A24", padding=16))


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
    """Compara el área, el perímetro y la longitud axial de la página con los del equipo en QGIS."""
    filas = []
    for clave in ("area", "perimetro", "longitud_axial"):
        p, qgis = cuenca["parametros"].get(clave), ver.get("valores", {}).get(clave)
        if not p or p["valor"] is None or qgis is None:
            continue
        dif = p["valor"] - qgis
        filas.append({"Parámetro": p["nombre"], "Unidad": p["unidad"], "Página web": p["valor"], "QGIS": qgis,
                      "Diferencia (web − QGIS)": round(dif, 3), "Error relativo (%)": round(abs(dif) / qgis * 100, 2)})
    if not filas:
        return
    st.subheader("Verificación con QGIS")
    st.caption("Los valores de la página son los que calcula ella misma con el Copernicus DEM. Los de QGIS se usan "
               "solo para verificar que el cálculo está bien hecho.")
    st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)
    st.caption(f'QGIS: {ver["fuente"]}' + (f' ({ver["fecha"]})' if ver.get("fecha") else "") + ". "
               "Diferencia = página − QGIS. Error relativo = |página − QGIS| / QGIS × 100.")


def bloque_referencia(cuenca, res):
    """Verificación independiente: la misma cuenca según Global Watersheds (MERIT-Hydro, ≈90 m)."""
    import delineacion
    with st.expander("🛰️ Verificación con Global Watersheds (MERIT-Hydro)", expanded=bool(cuenca.get("busqueda"))):
        with st.spinner("Consultando Global Watersheds…"):
            comp, ref = comparacion_referencia(res)
        if comp is None:
            st.caption(f"No se pudo consultar Global Watersheds en este momento ({ref}). La delimitación de la "
                       "página no depende de ese servicio.")
            return
        c1, c2, c3 = st.columns(3)
        c1.metric(f"Área GeoCuenca (Copernicus, {res['resolucion_m']:.0f} m)", f"{comp['area_km2']:,.2f} km²")
        c2.metric("Área Global Watersheds", f"{comp['area_ref_km2']:,.0f} km²",
                  f"{comp['diferencia_pct']:+.1f} % GeoCuenca frente a GW" if comp["diferencia_pct"] is not None else None,
                  delta_color="off")
        c3.metric("Coincidencia espacial", f"{comp['jaccard'] * 100:.0f} %",
                  help="Índice de Jaccard: área común ÷ área de la unión de las dos cuencas, medido sobre la misma "
                       "malla del DEM. 100 % = las dos cuencas son idénticas.")
        if comp["jaccard"] >= 0.85 and abs(comp["diferencia_pct"] or 0) <= 10:
            st.success("Las dos delimitaciones coinciden: la cuenca y su punto de cierre son consistentes.")
        elif comp["jaccard"] >= 0.6 and abs(comp["diferencia_pct"] or 0) <= 20:
            st.info("Las dos delimitaciones se parecen, con diferencias en los bordes, normales entre un DEM de 30 m "
                    "y uno de 90 m.")
        else:
            st.warning("Las dos delimitaciones NO coinciden. Lo más común es que Global Watersheds haya movido el "
                       "punto de cierre a otro cauce de su red (en su mapa de 90 m) o que el punto quede justo en una "
                       "confluencia. Revise el punto de cierre en el panel de arriba y compare los dos límites en la "
                       "sección Mapa."
                       + (" En esta cuenca manda la verificación con QGIS del equipo, que sí coincide con la página."
                          if cuenca.get("verificacion_qgis") or hay_morfometria_equipo(cuenca) else ""))
        if comp["fuera_de_ventana"]:
            st.caption("Parte de la cuenca de Global Watersheds queda fuera del área descargada del DEM; la "
                       "coincidencia espacial se midió solo dentro de ella.")
        st.caption(f"Referencia: {delineacion.FUENTE_GW}, consultada en el punto de cierre ajustado "
                   f"({res['cierre_ajustado'][0]:.5f}, {res['cierre_ajustado'][1]:.5f}). Global Watersheds ajusta el "
                   "punto a su propia red de ríos y da el área redondeada al km². Consulta: "
                   f"[{ref['url']}]({ref['url']}).")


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
        if res.get("factor_remuestreo", 1) > 1:
            st.info(f"La cuenca es grande: para que cupiera completa en la memoria del servidor, el DEM se leyó a "
                    f"{res['resolucion_m']:.0f} m (promedio de bloques de {res['factor_remuestreo']}×"
                    f"{res['factor_remuestreo']} celdas de 30 m). El área casi no cambia; el perímetro y las longitudes "
                    "de cauces salen algo más cortos que con 30 m y la pendiente media algo menor.")
        if res.get("aviso_referencia"):
            st.caption(f'⚠️ {res["aviso_referencia"]}')
        if cierre_provisional(cuenca):
            st.warning("🟠 Resultados PROVISIONALES: dependen de un punto de cierre provisional (ver el panel de arriba).")
        bloque_referencia(cuenca, res)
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

    if exportar is None:
        csv = pd.concat([tabla_param, tabla_ind.rename(columns={"Índice": "Parámetro"})], ignore_index=True)
        st.download_button("⬇️ Descargar morfometría (CSV)", csv.to_csv(index=False, sep=";", decimal=",")
                           .encode("utf-8-sig"), file_name=f'{cuenca["id"]}_morfometria.csv', mime="text/csv")
        return
    bloque_descargas(original, params, indices, res, red)


# ---------- Archivos de descarga: mapas, gráficas e informe completo ----------
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@st.cache_data(show_spinner=False, max_entries=12)
def _mapas_cache(_res, _red, clave, nombre, lugar, con_numeros=True, version=5):
    """PNG de los mapas de elevaciones y de la red de drenaje. «clave» identifica la cuenca y el umbral (_res y _red
    no se usan como clave porque son grandes)."""
    import delineacion
    import informe
    lat, lon = _res["cierre_ajustado"]
    area_txt = informe._es(f"{_res['area_km2']:,.2f}")
    sub = (f"{lugar}. Punto de cierre: {informe._es(f'{lat:.5f}')}; {informe._es(f'{lon:.5f}')}. "
           f"Área: {area_txt} km².")
    dem = (f"Fuente: Copernicus DEM GLO-30 (≈{_res['resolucion_m']:.0f} m), {delineacion.LICENCIA_DEM.split('. ', 1)[-1]}. "
           "Delimitación automática D8 con GeoCuenca. Coordenadas geográficas WGS84.")
    mapas = []
    elev = informe.mapa_elevacion(_res, f"Mapa de elevaciones: {nombre}", sub,
                                  dem + " Sombreado del relieve con luz del noroeste.")
    if elev:
        mapas.append(("Mapa de elevaciones", elev))
    if _red:
        mapas.append(("Red de drenaje y orden de Strahler",
                      informe.mapa_red(_res, _red, f"Red de drenaje: {nombre}", sub,
                                       dem + f" Red: celdas con área drenada ≥ {_red['umbral_km2']:g} km²; "
                                             "orden de Strahler (1957).", con_numeros=con_numeros)))
    return mapas


def mapas_cuenca(cuenca, res, red):
    if not res:
        return []
    try:
        clave = (cuenca["id"], round(res["cierre_ajustado"][0], 6), round(res["cierre_ajustado"][1], 6),
                 res["celdas"], res["resolucion_m"], red["umbral_km2"] if red else None, "z" in res["_red"])
        return _mapas_cache(res, red, clave, cuenca["nombre"],
                            f'{cuenca["municipio"]}, {cuenca["departamento"]} ({cuenca["pais"]})',
                            con_numeros=numeros_elegidos(cuenca))
    except Exception as e:
        st.caption(f"No se pudieron dibujar los mapas para el archivo: {e}")
        return []


def datos_variabilidad(cuenca, punto):
    """Los mismos datos de la sección de variabilidad climática, para el informe completo."""
    mensual, url = variabilidad_power_cache(round(punto[0], 4), round(punto[1], 4))
    res = resultado_automatico(cuenca, mostrar_errores=False)
    if res:
        celdas, _ = hidrologia.celdas_imerg(res["contorno"])
    else:
        celdas = [(round(math.floor(punto[0] * 10) / 10 + 0.05, 2), round(math.floor(punto[1] * 10) / 10 + 0.05, 2))]
    try:
        precip, _ = imerg_mensual_cache(tuple(celdas), f"{pd.Timestamp.today().year - 1}1231")
        mensual = variabilidad.unir_precipitacion(mensual, precip)
    except Exception:
        mensual = mensual.assign(**{"Precipitación (mm)": None})
    serie = variabilidad.anual(mensual)
    try:
        fases = variabilidad.fase_anual(oni_cache())
    except Exception:
        fases = {}
    normales, tendencias, resumen = {}, {}, {}
    for var, cfg in variabilidad.VARIABLES.items():
        col = cfg["columna"]
        datos = serie[["anio", col]].dropna()
        norm, _ = variabilidad.normal(serie, col)
        normales[var] = norm
        if datos.empty or norm is None:
            continue
        tendencias[var] = variabilidad.sen_mann_kendall(list(datos["anio"]), list(datos[col]))
        if fases:
            resumen[var] = variabilidad.resumen_enso(serie, fases, col, norm)
    return dict(punto=punto, anual_df=serie, mensual_df=mensual, normales=normales, tendencias=tendencias,
                fases=fases, resumen=resumen, url_power=url)


def fuentes_informe(indices, res, comparacion=None, clima=None, variab=None):
    """Lista de fuentes y referencias de lo que contiene el libro."""
    import clima_nasa
    import delineacion
    lista = []
    if res:
        lista.append(f"{delineacion.FUENTE_DEM}. {delineacion.LICENCIA_DEM}. Celdas de ≈{res['resolucion_m']:.0f} m.")
    for f in indices:
        if f.get("Referencia") and f["Referencia"] not in lista:
            lista.append(f["Referencia"])
    lista += ["Strahler, A. N. (1957). Quantitative analysis of watershed geomorphology. Transactions, American "
              "Geophysical Union, 38(6), 913–920.",
              "Pike, R. J., y Wilson, S. E. (1971). Elevation-relief ratio, hypsometric integral, and geomorphic "
              "area-altitude analysis. Geological Society of America Bulletin, 82(4), 1079–1084."]
    if comparacion:
        lista.append(f"{delineacion.FUENTE_GW}. Consulta: {comparacion.get('url', '')}")
    if clima:
        lista.append(f"{clima_nasa.FUENTE}. {clima_nasa.LICENCIA}. Consulta: {clima.get('url', '')}")
    if variab:
        lista += [f"{t}: {u}" for t, u in variabilidad.FUENTES.values()]
        lista += [r for r in variabilidad.REFERENCIAS if r not in lista]
    return lista


def bloque_descargas(cuenca, params, indices, res, red):
    """Descargas de la morfometría: libro con mapas y gráficas, e informe completo con clima y variabilidad."""
    import delineacion
    st.subheader("Descargas")
    with st.spinner("Preparando los mapas y las gráficas del archivo…"):
        mapas = mapas_cuenca(cuenca, res, red)
    comp = None
    if res:
        c, ref = comparacion_referencia(res)
        if c:
            comp = dict(c, url=ref["url"], fuente=delineacion.FUENTE_GW)
    c1, c2 = st.columns(2)
    with c1:
        st.download_button(
            "⬇️ Morfometría con mapas y gráficas (Excel)",
            archivo_memo("xlsx_morfometria",
                         lambda: exportar.libro_morfometria(cuenca, params, indices, res, red, mapas=mapas,
                                                            comparacion=comp, fuentes=fuentes_informe(indices, res, comp)),
                         cuenca, params, indices, res, red, mapas, comp),
            file_name=f'{cuenca["id"]}_morfometria.xlsx', mime=MIME_XLSX, type="primary", use_container_width=True,
            help="Hojas: Resumen, Mapas (elevaciones y red de drenaje), Parámetros, Índices, Curva hipsométrica con "
                 "gráficas, Red de drenaje con gráficas, verificaciones (QGIS y Global Watersheds) y fuentes.")
        for titulo, png in mapas:
            st.download_button(f"🗺️ {titulo} (PNG)", png, file_name=f'{cuenca["id"]}_{titulo.split()[0].lower()}_'
                               f'{"elevaciones" if "elevaciones" in titulo else "red"}.png', mime="image/png",
                               use_container_width=True, key=f'png_{cuenca["id"]}_{titulo}')
    with c2:
        clave = f'informe_{cuenca["id"]}'
        if st.button("📦 Preparar el informe completo de la cuenca", use_container_width=True, key=f"btn_{clave}",
                     help="Un solo Excel con la morfometría, los mapas, la red de drenaje, el clima medio mensual y la "
                          "variabilidad climática (precipitación, temperatura y radiación por año), con sus gráficas "
                          "y fuentes. La primera vez puede tardar 1–2 minutos."):
            punto = punto_de_cierre(cuenca) or (cuenca["ubicacion"]["lat"], cuenca["ubicacion"]["lon"])
            avisos, clima, variab = [], None, None
            with st.spinner("Consultando NASA POWER, GPM IMERG y el ONI de la NOAA…"):
                try:
                    clima = clima_satelital(round(punto[0], 4), round(punto[1], 4))
                except Exception as e:
                    avisos.append(f"Clima medio de NASA POWER: {e}")
                try:
                    variab = datos_variabilidad(cuenca, punto)
                except Exception as e:
                    avisos.append(f"Variabilidad climática: {e}")
                st.session_state[clave] = (
                    exportar.libro_morfometria(cuenca, params, indices, res, red, mapas=mapas, comparacion=comp,
                                               clima=clima, variab=variab,
                                               fuentes=fuentes_informe(indices, res, comp, clima, variab)),
                    avisos)
        if clave in st.session_state:
            libro, avisos = st.session_state[clave]
            st.download_button("⬇️ Descargar el informe completo (Excel)", libro,
                               file_name=f'{cuenca["id"]}_informe_completo.xlsx', mime=MIME_XLSX, type="primary",
                               use_container_width=True, key=f"dl_{clave}")
            for a in avisos:
                st.caption(f"⚠️ No se incluyó: {a}")
    st.caption("Las gráficas del Excel son gráficas de Excel (se pueden editar y copiar a Word); los mapas son "
               "imágenes con cuadrícula de coordenadas, norte, escala, leyenda y fuente.")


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
    seccion_variabilidad(cuenca, punto)


@st.cache_data(show_spinner=False, ttl=7 * 24 * 3600)
def variabilidad_power_cache(lat, lon):
    df, url = variabilidad.mensual_power(lat, lon)
    return df, url


@st.cache_data(show_spinner=False, ttl=7 * 24 * 3600)
def imerg_mensual_cache(celdas, fin):
    """Lluvia diaria IMERG promediada sobre las celdas y sumada por mes."""
    series, urls = [], []
    for la, lo in celdas:
        s, u = hidrologia.serie_diaria(la, lo, fin)
        series.append(s)
        urls.append(u)
    return variabilidad.precipitacion_mensual(hidrologia.promedio_areal(series)), urls


@st.cache_data(show_spinner=False, ttl=24 * 3600)
def oni_cache():
    return variabilidad.oni()


# Colores de cada variable: [anomalía positiva, anomalía negativa]
COLORES_VAR = {"precipitacion": ["#38D3E3", "#F2B544"], "temperatura": ["#F28B82", "#6E8BF0"],
               "radiacion": ["#F2B544", "#4F7C8E"]}
COLORES_ENSO = {"El Niño": "#F28B82", "La Niña": "#6E8BF0", "Neutral": "#2A4A58"}


def grafica_variabilidad(serie, var, norm, tend, fases):
    """Franja ENSO arriba, anomalías anuales en barras, media móvil de 5 años y recta de tendencia de Sen."""
    import altair as alt
    cfg = variabilidad.VARIABLES[var]
    col, u = cfg["columna"], cfg["unidad"]
    d = serie[["anio", col]].dropna().copy()
    d["anomalia"] = d[col] - norm
    d["signo"] = d["anomalia"].apply(lambda a: "Por encima de la normal" if a >= 0 else "Por debajo de la normal")
    d["media5"] = d["anomalia"].rolling(5, center=True, min_periods=5).mean()
    d["pct"] = 100 * d[col] / norm if var == "precipitacion" and norm else None
    d["fase"] = d["anio"].map(lambda a: fases.get(int(a), ("Sin dato",))[0])
    d["x0"], d["x1"] = d["anio"] - 0.45, d["anio"] + 0.45
    x_esc = alt.Scale(domain=[float(d["anio"].min()) - 0.6, float(d["anio"].max()) + 0.6], nice=False)
    eje_x = alt.Axis(format="d", labelAngle=0, tickMinStep=5, grid=False)
    alto_y = float(d["anomalia"].max()) if d["anomalia"].max() > 0 else 0.0
    bajo_y = float(d["anomalia"].min()) if d["anomalia"].min() < 0 else 0.0
    rango = (alto_y - bajo_y) or 1.0
    y_esc = alt.Scale(domain=[bajo_y - 0.06 * rango, alto_y + 0.2 * rango], nice=False)
    franja = alt.Chart(d).mark_rect(opacity=0.95).encode(
        x=alt.X("x0:Q", scale=x_esc, axis=None), x2="x1:Q", y=alt.value(2), y2=alt.value(14),
        color=alt.Color("fase:N", scale=alt.Scale(domain=list(COLORES_ENSO), range=list(COLORES_ENSO.values())),
                        legend=alt.Legend(title="Fase ENSO del año", orient="top", direction="horizontal")),
        tooltip=[alt.Tooltip("anio:Q", title="Año", format="d"), alt.Tooltip("fase:N", title="Fase ENSO")])
    tips = [alt.Tooltip("anio:Q", title="Año", format="d"),
            alt.Tooltip(f"{col}:Q", title=f"Valor ({u})", format=".2f" if cfg["decimales"] else ".0f"),
            alt.Tooltip("anomalia:Q", title=f"Anomalía ({u})", format="+.2f" if cfg["decimales"] else "+.0f"),
            alt.Tooltip("fase:N", title="Fase ENSO")]
    if var == "precipitacion":
        tips.insert(3, alt.Tooltip("pct:Q", title="% de la normal", format=".0f"))
    barras = alt.Chart(d).mark_bar(cornerRadius=2).encode(
        x=alt.X("x0:Q", scale=x_esc, axis=eje_x, title=None), x2="x1:Q",
        y=alt.Y("anomalia:Q", title=f"Anomalía ({u})", scale=y_esc), y2=alt.datum(0),
        color=alt.Color("signo:N", scale=alt.Scale(domain=["Por encima de la normal", "Por debajo de la normal"],
                                                   range=COLORES_VAR[var]),
                        legend=alt.Legend(title=None, orient="bottom", direction="horizontal")),
        tooltip=tips)
    cero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#93B3BD", opacity=0.5).encode(y="y:Q")
    media = alt.Chart(d).mark_line(color="#E4F2F5", strokeWidth=2.2, interpolate="monotone").encode(
        x=alt.X("anio:Q", scale=x_esc), y="media5:Q")
    capas = [barras, cero, media]
    if tend:
        a0, a1 = float(d["anio"].min()), float(d["anio"].max())
        rt = pd.DataFrame({"anio": [a0, a1], "y": [tend["ordenada"] + tend["sen"] * a - norm for a in (a0, a1)]})
        capas.append(alt.Chart(rt).mark_line(color="#F2B544" if var != "radiacion" else "#E4F2F5",
                                             strokeDash=[7, 4], strokeWidth=2).encode(
            x=alt.X("anio:Q", scale=x_esc), y="y:Q"))
    return alt.layer(franja, *capas).properties(height=320).resolve_scale(color="independent")


def mapa_calor_variabilidad(mensual, var):
    """Anomalía de cada mes respecto a su promedio 1991–2020 (año en x, mes en y)."""
    import altair as alt
    cfg = variabilidad.VARIABLES[var]
    col, u = cfg["columna"], cfg["unidad"]
    d = mensual[["anio", "mes", col]].dropna().copy()
    ref = d[(d["anio"] >= variabilidad.NORMAL[0]) & (d["anio"] <= variabilidad.NORMAL[1])].groupby("mes")[col].mean()
    d["anomalia"] = d[col] - d["mes"].map(ref)
    if var == "precipitacion":
        d["anomalia"] = 100 * d["anomalia"] / d["mes"].map(ref).where(d["mes"].map(ref) > 0)
        titulo, fmt = "Anomalía (% del promedio del mes)", "+.0f"
    else:
        titulo, fmt = f"Anomalía ({u})", "+.2f"
    meses = clima_nasa_meses()
    d["Mes"] = d["mes"].map(lambda m: meses[m - 1])
    lim = float(d["anomalia"].abs().quantile(0.97)) or 1.0
    bajo, alto = COLORES_VAR[var][1], COLORES_VAR[var][0]
    return alt.Chart(d).mark_rect().encode(
        x=alt.X("anio:O", title=None, axis=alt.Axis(labelAngle=-90, labelFontSize=9)),
        y=alt.Y("Mes:N", sort=meses, title=None),
        color=alt.Color("anomalia:Q", title=titulo,
                        scale=alt.Scale(domain=[-lim, 0, lim], range=[bajo, "#0C2230", alto], clamp=True),
                        legend=alt.Legend(orient="bottom", gradientLength=320)),
        tooltip=[alt.Tooltip("anio:O", title="Año"), alt.Tooltip("Mes:N"),
                 alt.Tooltip(f"{col}:Q", title=f"Valor ({u})", format=".1f"),
                 alt.Tooltip("anomalia:Q", title=titulo, format=fmt)]
    ).properties(height=260)


def clima_nasa_meses():
    import clima_nasa
    return clima_nasa.MESES_ES


def seccion_variabilidad(cuenca, punto):
    import altair as alt
    st.subheader("Variabilidad climática interanual")
    st.caption("Cómo cambian la precipitación, la temperatura y la radiación de un año a otro, comparadas con la "
               "normal climatológica 1991–2020, y su relación con El Niño y La Niña.")
    try:
        with st.spinner("Consultando la serie mensual de NASA POWER…"):
            mensual, url = variabilidad_power_cache(round(punto[0], 4), round(punto[1], 4))
    except Exception as e:
        st.error(f"No se pudo consultar la serie mensual de NASA POWER en este momento: {e}")
        return
    res = resultado_automatico(cuenca, mostrar_errores=False)
    if res:
        celdas, _ = hidrologia.celdas_imerg(res["contorno"])
        donde = f"promedio de {len(celdas)} celda(s) IMERG de 0,1° dentro de la cuenca"
    else:
        celdas = [(round(math.floor(punto[0] * 10) / 10 + 0.05, 2), round(math.floor(punto[1] * 10) / 10 + 0.05, 2))]
        donde = "celda IMERG de 0,1° del punto de cierre (la cuenca aún no está delimitada)"
    urls_imerg = []
    try:
        with st.spinner("Consultando la lluvia diaria de NASA GPM IMERG…"):
            precip, urls_imerg = imerg_mensual_cache(tuple(celdas), f"{pd.Timestamp.today().year - 1}1231")
        mensual = variabilidad.unir_precipitacion(mensual, precip)
    except Exception as e:
        mensual = mensual.assign(**{"Precipitación (mm)": None})
        st.warning(f"No se pudo consultar NASA GPM IMERG ({e}); la pestaña de precipitación queda sin datos.")
    serie = variabilidad.anual(mensual)
    fases, aviso_oni = {}, None
    try:
        fases = variabilidad.fase_anual(oni_cache())
    except Exception as e:
        aviso_oni = f"No se pudo consultar el índice ONI de la NOAA ({e}); la gráfica se muestra sin las fases ENSO."

    pestanas = st.tabs(["🌧️ Precipitación", "🌡️ Temperatura", "☀️ Radiación solar"])
    normales, tendencias, resumen = {}, {}, {}
    for pest, var in zip(pestanas, variabilidad.VARIABLES):
        cfg = variabilidad.VARIABLES[var]
        col, u, dec = cfg["columna"], cfg["unidad"], cfg["decimales"]
        datos = serie[["anio", col]].dropna()
        norm, n_norm = variabilidad.normal(serie, col)
        rango_n = variabilidad.anios_normal(serie, col)
        etiqueta_n = f"Normal {rango_n[0]}–{rango_n[1]}" if rango_n else "Normal"
        normales[var] = norm
        if datos.empty or norm is None:
            with pest:
                st.info("NASA POWER no tiene datos suficientes de esta variable en este punto.")
            continue
        tend = variabilidad.sen_mann_kendall(list(datos["anio"]), list(datos[col]))
        tendencias[var] = tend
        if fases:
            resumen[var] = variabilidad.resumen_enso(serie, fases, col, norm)
        desv = float(datos[col].std(ddof=1))
        fmt = (lambda x: f"{x:,.0f}".replace(",", ".")) if dec == 0 else (lambda x: f"{x:.2f}".replace(".", ","))
        maxi, mini = datos.loc[datos[col].idxmax()], datos.loc[datos[col].idxmin()]
        with pest:
            m1, m2, m3, m4 = st.columns(4)
            m1.metric(etiqueta_n, f"{fmt(norm)} {u}",
                      help=f"Promedio de los {n_norm} años completos con dato dentro del periodo de referencia "
                           "1991–2020 de la OMM.")
            m2.metric("Variabilidad (CV)", f"{100 * desv / norm:.1f} %".replace(".", ","),
                      help=f"Coeficiente de variación = desviación estándar ({fmt(desv)} {u}) / media.")
            if tend:
                por_decada = tend["sen"] * 10
                texto_t = f"{por_decada:+.0f} {u}" if dec == 0 else f"{por_decada:+.2f} {u}".replace(".", ",")
                m3.metric("Tendencia por década", texto_t, help="Pendiente de Sen (1968) × 10 años.")
                m4.metric("Mann-Kendall", "Significativa" if tend["significativa"] else "No significativa",
                          delta=("p < 0,001" if tend["p"] < 0.001 else f"p = {tend['p']:.3f}".replace(".", ",")),
                          delta_color="off",
                          help="Prueba de tendencia de Mann-Kendall, bilateral, α = 0,05.")
            st.altair_chart(grafica_variabilidad(serie, var, norm, tend, fases), use_container_width=True)
            st.caption(f"Barras: diferencia entre cada año y la {etiqueta_n.lower()}. Línea clara: media móvil de 5 años. "
                       f"Línea punteada: tendencia de Sen. Año más alto: {int(maxi['anio'])} ({fmt(maxi[col])} {u}); "
                       f"año más bajo: {int(mini['anio'])} ({fmt(mini[col])} {u}).")
            if var in resumen and resumen[var]:
                st.markdown("**Años El Niño, La Niña y neutrales**")
                filas = []
                for f in resumen[var]:
                    fila = {"Fase": f["Fase"], "Años": f["Años"],
                            f"Media ({u})": round(f["Media"], dec if dec else 0),
                            f"Anomalía media ({u})": round(f["Anomalía media"], dec if dec else 0)}
                    if var == "precipitacion":
                        fila["% de la normal"] = round(f["% de la normal"], 0)
                    fila["Años incluidos"] = f["Lista"]
                    filas.append(fila)
                st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)
                d_n = {f["Fase"]: f for f in resumen[var]}
                if var == "precipitacion" and "El Niño" in d_n and "La Niña" in d_n:
                    st.caption(f"En este punto, los años El Niño tuvieron en promedio el "
                               f"{d_n['El Niño']['% de la normal']:.0f} % de la lluvia normal y los años La Niña el "
                               f"{d_n['La Niña']['% de la normal']:.0f} %. Es una comparación de promedios, no una "
                               "prueba estadística de causa.")
            with st.expander("Mapa de calor mensual: qué meses fueron más o menos de lo normal"):
                st.altair_chart(mapa_calor_variabilidad(mensual, var), use_container_width=True)
                st.caption("Cada casilla compara un mes con el promedio de ese mismo mes en los años de 1991–2020 "
                           "con dato.")

    if aviso_oni:
        st.caption(aviso_oni)
    anios = serie.dropna(subset=["Temperatura (°C)"])["anio"]
    anios_p = serie.dropna(subset=["Precipitación (mm)"])["anio"]
    enlace_p = f"[NASA GPM IMERG]({urls_imerg[0]})" if urls_imerg else "NASA GPM IMERG"
    st.caption(f"Precipitación: {enlace_p} diario ({donde}"
               + (f", {int(anios_p.min())}–{int(anios_p.max())}" if len(anios_p) else "") + "), sumado por mes; "
               "no se usa la de MERRA-2 porque en los Andes da años implausibles. "
               f"Temperatura y radiación: [NASA POWER, serie mensual {int(anios.min())}–{int(anios.max())}]({url}) "
               f"en el punto ({punto[0]:.4f}, {punto[1]:.4f}); temperatura de MERRA-2 (≈0,5° × 0,625°) y "
               "radiación de CERES/SRB (≈1°, desde 1984). Representan la región, no cada ladera de la cuenca. "
               f"Fases ENSO: [ONI de la NOAA CPC]({variabilidad.FUENTES['oni'][1]}): episodio cuando el ONI es "
               "≥ +0,5 °C o ≤ −0,5 °C en 5 trimestres móviles seguidos; un año se marca El Niño o La Niña si 6 meses "
               "o más caen en un episodio (criterio de GeoCuenca para resumir por año). Tendencia: pendiente de Sen y "
               "prueba de Mann-Kendall (α = 0,05). Las series satelitales y de reanálisis pueden diferir de las "
               "medidas en tierra: conviene confirmar las tendencias con estaciones del IDEAM antes de usarlas en un "
               "informe.")
    if exportar:
        try:
            libro = archivo_memo("xlsx_variabilidad",
                                 lambda: exportar.libro_variabilidad(cuenca, punto, serie, mensual, normales, tendencias,
                                                                     fases, resumen, url, variabilidad.REFERENCIAS),
                                 cuenca, punto, serie, mensual, normales, tendencias, fases, resumen, url)
            st.download_button("⬇️ Descargar la variabilidad climática (Excel)", data=libro,
                               file_name=f'{cuenca["id"]}_variabilidad_climatica.xlsx',
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               type="primary", key=f'var_xlsx_{cuenca["id"]}',
                               help="Hojas: Resumen, Serie anual, Serie mensual, El Niño - La Niña y Métodos.")
        except Exception as e:
            st.caption(f"No se pudo preparar el Excel: {e}")


def seccion_mapa(cuenca):
    import pydeck as pdk
    u = cuenca["ubicacion"]
    res = resultado_automatico(cuenca, mostrar_errores=False)
    capas, urb = [], None
    if res:
        poligono = [[lon, lat] for lat, lon in res["contorno"]]
        capas.append(pdk.Layer("PolygonLayer", data=[{"polygon": poligono}], get_polygon="polygon",
                               get_fill_color=[56, 211, 227, 40], get_line_color=[56, 211, 227],
                               line_width_min_pixels=2, stroked=True, filled=True))
        capas.append(pdk.Layer("PathLayer", data=[{"path": [[lon, lat] for lat, lon in res["cauce"]]}],
                               get_path="path", get_color=[155, 234, 242], width_min_pixels=3))
        lat_c, lon_c = res["cierre_ajustado"]
        lats = [p[0] for p in res["contorno"]]
        lons = [p[1] for p in res["contorno"]]
        centro_lat, centro_lon = (max(lats) + min(lats)) / 2, (max(lons) + min(lons)) / 2
        extension = max(max(lats) - min(lats), max(lons) - min(lons), 0.005)
        zoom = max(8.0, min(15.0, math.log2(360 / extension) - 1.3))
        margen = 0.1 * extension
        caja = (round(min(lons) - margen, 4), round(min(lats) - margen, 4),
                round(max(lons) + margen, 4), round(max(lats) + margen, 4))
        try:
            urb = urbano_mapa_cache(caja, "colombia" in str(cuenca.get("pais", "")).lower())
        except Exception:
            urb = None
        if urb and urb["manzanas"]:
            capas.append(pdk.Layer("PolygonLayer", data=[{"polygon": a} for a in urb["manzanas"]],
                                   get_polygon="polygon", get_fill_color=[238, 230, 214, 220],
                                   get_line_color=[120, 108, 92], line_width_min_pixels=0.5, stroked=True, filled=True))
        if urb and urb["zonas"]:
            capas.insert(0, pdk.Layer("PolygonLayer", data=[{"polygon": a, "nombre": z["nombre"]}
                                                            for z in urb["zonas"] for a in z["anillos"]],
                                      get_polygon="polygon", get_fill_color=[242, 181, 68, 40],
                                      get_line_color=[242, 181, 68], line_width_min_pixels=1.5, stroked=True,
                                      filled=True))
            etiquetas = []
            for z in urb["zonas"]:
                cx, cy, _ = max((urbano.centroide(a) for a in z["anillos"]), key=lambda c: c[2])
                etiquetas.append({"lon": cx, "lat": cy, "texto": z["nombre"]})
            capas.append(pdk.Layer("TextLayer", data=etiquetas, get_position="[lon, lat]", get_text="texto",
                                   get_size=15, get_color=[255, 226, 170], get_text_anchor="'middle'",
                                   get_alignment_baseline="'center'", font_weight=700,
                                   outline_width=3, outline_color=[6, 20, 27], font_settings={"sdf": True}))
    else:
        lat_c, lon_c = u["lat"], u["lon"]
        centro_lat, centro_lon, zoom = lat_c, lon_c, 11
    ref_gw = None
    if res and st.toggle("Mostrar la cuenca de Global Watersheds (comparación)", value=bool(cuenca.get("busqueda")),
                         key=f'gw_mapa_{cuenca["id"]}'):
        comp, ref_gw = comparacion_referencia(res)
        if comp is None:
            st.caption(f"No se pudo consultar Global Watersheds ({ref_gw}).")
            ref_gw = None
        else:
            capas.append(pdk.Layer("PathLayer", data=[{"path": a} for a in ref_gw["anillos"]], get_path="path",
                                   get_color=[200, 150, 255], width_min_pixels=2))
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
                   "DEM GLO-30. 🔴 Punto de cierre."
                   + (" 🟪 Línea violeta: la cuenca del mismo punto según Global Watersheds (MERIT-Hydro, ≈90 m)."
                      if ref_gw else ""))
        if urb and urb["zonas"]:
            st.caption("🟧 Zonas urbanas (cabeceras municipales y centros poblados) con su plano de manzanas: "
                       f"[{urbano.FUENTES['dane'][0]}]({urbano.FUENTES['dane'][1]}).")
        for aviso in (urb or {}).get("avisos", []):
            st.caption(aviso)
        mapas = mapas_cuenca(cuenca, res, red_por_defecto(cuenca))
        if mapas:
            cols = st.columns(len(mapas))
            for col, (titulo, png) in zip(cols, mapas):
                col.download_button(f"🗺️ Descargar {titulo.lower()} (PNG)", png,
                                    file_name=f'{cuenca["id"]}_{"elevaciones" if "elevaciones" in titulo else "red"}.png',
                                    mime="image/png", use_container_width=True, key=f'png_mapa_{cuenca["id"]}_{titulo}')
            st.caption("Mapas para informes, con cuadrícula de coordenadas, norte, escala, leyenda y fuente.")
    else:
        st.caption(u["nota"])
        st.caption("El límite de la cuenca aparece aquí cuando se delimita en la sección Morfometría.")


# Sobre fondo oscuro: los cauces de orden 1 tenues y cada vez más brillantes y gruesos al subir el orden
COLORES_ORDEN = ["#2B6578", "#2F8EA3", "#33B4C7", "#38D3E3", "#7FE6F0", "#BDF4F8", "#E8FCFD", "#FFFFFF"]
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
    # Se guarda la elección (fuera del widget) para que la morfometría, los mapas, el Excel y el Word usen esta red
    st.session_state[f'umbral_elegido_{cuenca["id"]}'] = umbral
    st.session_state[f'numeros_elegido_{cuenca["id"]}'] = con_numeros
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
              help="Fs = número total de cauces / área (Horton, 1932).")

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
        alt.Chart(borde).mark_line(color="#F2B544", strokeDash=[6, 4], strokeWidth=2).encode(**geo, order="i:Q"),
        alt.Chart(lineas).mark_line(strokeCap="round", strokeJoin="round").encode(
            **geo, detail="tramo:N", order="i:Q",
            color=alt.Color("orden:O", scale=alt.Scale(domain=list(range(1, n_ord + 1)), range=colores), legend=None),
            strokeWidth=alt.StrokeWidth("ancho:Q", scale=None, legend=None),
            tooltip=[alt.Tooltip("orden:O", title="Orden de Strahler")]),
        alt.Chart(pd.DataFrame([{"lon": lon_c, "lat": lat_c}])).mark_point(
            filled=True, color="#FF6B6B", size=120, opacity=1, stroke="#06141B", strokeWidth=1.5).encode(**geo),
    ]
    if con_numeros:
        muchos = len(red["tramos"]) > 400
        etiquetas = pd.DataFrame([{"lon": t["camino"][len(t["camino"]) // 2][0],
                                   "lat": t["camino"][len(t["camino"]) // 2][1], "texto": str(t["orden"])}
                                  for t in red["tramos"] if len(t["camino"]) > 1
                                  and (not muchos or (t["orden"] >= 2 and t["longitud_km"] >= 0.8))])
        if not etiquetas.empty:
            capas.append(alt.Chart(etiquetas).mark_text(fontSize=11, fontWeight="bold", stroke="#06141B",
                                                        strokeWidth=3).encode(**geo, text="texto:N"))
            capas.append(alt.Chart(etiquetas).mark_text(fontSize=11, fontWeight="bold", color="#FFFFFF")
                         .encode(**geo, text="texto:N"))
    mapa = (alt.layer(*capas).project(type="mercator").properties(height=640)
            .configure_view(stroke=None).configure(background="#081A24"))
    st.altair_chart(mapa, use_container_width=True)
    leyenda = " ".join(
        f"<span style='display:inline-flex;align-items:center;gap:6px;margin-right:16px'>"
        f"<span style='display:inline-block;width:28px;height:{max(2, round(1 + 0.9 * (u - 1)))}px;"
        f"background:{colores[u - 1]}'></span>Orden {u}</span>"
        for u in range(1, n_ord + 1))
    st.markdown(f"<div style='margin:4px 0 2px'>{leyenda}"
                "<span style='color:#F2B544;font-weight:700'>- - -</span> Límite de la cuenca &nbsp; "
                "<span style='color:#FF6B6B'>●</span> Punto de cierre</div>", unsafe_allow_html=True)
    if con_numeros and len(red["tramos"]) > 400:
        st.caption("Para que el mapa se lea, el número de orden solo aparece en los tramos de orden 2 o mayor "
                   "con 0,8 km o más; la tabla incluye todos los cauces. Pase el cursor sobre un cauce para ver su orden.")
    mapas = mapas_cuenca(cuenca, res, red)
    png_red = next((png for titulo, png in mapas if "red de drenaje" in titulo.lower()), None)
    if png_red:
        st.download_button("🗺️ Descargar este mapa (PNG)", png_red, file_name=f'{cuenca["id"]}_red_drenaje.png',
                           mime="image/png", key=f'png_red_{cuenca["id"]}',
                           help="El mismo mapa de arriba (mismo umbral y números de orden), con cuadrícula de "
                                "coordenadas, norte, escala, leyenda y fuente. Es el que va en el Excel y en el Word.")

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
    with st.expander("📐 Métodos con los que se calcula la red de drenaje", expanded=False):
        st.dataframe(pd.DataFrame(metodos.METODOS_RED, columns=["Paso", "Método", "Cómo se aplica en GeoCuenca",
                                                                "Referencia", "Código"]),
                     use_container_width=True, hide_index=True)
        st.caption("El umbral elegido arriba es el que usan también la morfometría, los mapas, el Excel y el informe "
                   "en Word.")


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
    st.subheader("Fuentes de datos que usa la página")
    st.dataframe(pd.DataFrame(metodos.FUENTES_DATOS, columns=["Fuente", "Qué aporta", "Condición de uso"]),
                 use_container_width=True, hide_index=True)
    st.markdown(
        """
**Fuentes recomendadas para ampliar**

| Fuente | Qué aportaría | Condición de uso |
|---|---|---|
| IDEAM – DHIME / datos.gov.co | Series de precipitación, caudal y temperatura de estaciones | Uso no comercial, citar al IDEAM |
| IGAC – Colombia en Mapas | Cartografía oficial para contrastar la delimitación | CC BY 4.0, citar al IGAC |
| HydroSHEDS | Límites de cuencas y ríos a nivel mundial | v2: CC BY 4.0, citar |
"""
    )
    st.subheader("Métodos")
    columnas = ["Paso o dato", "Método", "Cómo se aplica en GeoCuenca", "Referencia", "Código"]
    for titulo, lista in (("Red de drenaje (método principal)", metodos.METODOS_RED),
                          ("Delimitación, morfometría e hipsometría", metodos.METODOS_CUENCA),
                          ("Clima, variabilidad y lluvia", metodos.METODOS_CLIMA)):
        st.markdown(f"**{titulo}**")
        st.dataframe(pd.DataFrame(lista, columns=columnas), use_container_width=True, hide_index=True)
    st.subheader("Constancia de uso de inteligencia artificial")
    st.info(f"🤖 {marca.CONSTANCIA_IA}")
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


# ---------------------------------------------------------------
# LLUVIA Y ESCORRENTÍA (curvas IDF + simulador de crecientes)
# ---------------------------------------------------------------
@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False)
def lluvia_imerg_cache(celdas, fin):
    # las celdas se descargan al mismo tiempo (cada consulta a NASA POWER tarda 1–3 s); el orden se conserva
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(celdas)))) as grupo:
        resultados = list(grupo.map(lambda c: hidrologia.serie_diaria(c[0], c[1], fin), celdas))
    series = [s for s, _ in resultados]
    urls = [u for _, u in resultados]
    diaria = hidrologia.promedio_areal(series)
    return hidrologia.maximos_anuales(diaria), urls, len(diaria)


@st.cache_data(show_spinner=False, max_entries=20, ttl=30 * 24 * 3600)
def cn_auto_cache(lat, lon, radio_snap_m, area_objetivo_km2, radio_max, en_colombia, version=2):
    """CN compuesto de la cuenca con coberturas y suelos oficiales (ver coberturas.py).
    «version» se cambia cuando cambia el método, para que no se usen resultados guardados de la versión anterior."""
    res = delimitar_cache(lat, lon, radio_snap_m, area_objetivo_km2, radio_max)
    return coberturas.cn_cuenca(res["_red"], en_colombia)


@st.cache_data(show_spinner=False, max_entries=12)
def escena_cache(lat, lon, radio_snap_m, area_objetivo_km2, radio_max, umbral_km2, largo_pieza_km, en_colombia=True,
                 version=5):
    """Red de drenaje en piezas, datos del relieve y zona urbana para la escena 3D (vuelve a leer la misma ventana
    del DEM). «version» se cambia cuando cambian los datos de la escena."""
    res = delimitar_cache(lat, lon, radio_snap_m, area_objetivo_km2, radio_max)
    red_sim = hidrologia.red_simulacion(res["_red"], umbral_km2, largo_pieza_km)
    # Misma ventana y resolución de la delimitación, para que las celdas de la red caigan en el mismo DEM
    dem, lat_n, lon_o, res_lat, res_lon, _ = delineacion.descargar_ventana(*res["ventana"],
                                                                         factor=res.get("factor_remuestreo", 1))
    escena = escena3d.datos_escena(res, dem, lat_n, lon_o, res_lat, res_lon, red_sim, umbral_km2)
    try:
        escena["urb"] = urbano.para_escena(escena, en_colombia)
    except Exception as e:
        escena["urb"] = {"vacia": True, "fuentes": [], "avisos": [f"No se pudo consultar la zona urbana: {e}"]}
    return red_sim, escena


@st.cache_data(show_spinner=False, max_entries=20, ttl=30 * 24 * 3600)
def urbano_mapa_cache(caja, en_colombia, version=2):
    """Zonas urbanas y manzanas (en longitud y latitud) para el mapa de ubicación."""
    o, s, e, n = caja
    lon = np.linspace(o, e, 200)
    lat = np.linspace(n, s, 200)
    u = urbano.consultar({"lon": lon, "lat": lat, "caja": caja}, en_colombia)
    zonas = [{"nombre": z["nombre"], "clase": z["clase"], "anillos": z["anillos"]} for z in u["zonas"]]
    return {"zonas": zonas, "manzanas": u["manzanas"], "fuentes": u["fuentes"], "avisos": u["avisos"]}


def leer_valores_estacion(texto):
    """Lee «año valor» o solo «valor» por línea; acepta coma decimal."""
    salida = []
    for linea in texto.strip().splitlines():
        partes = [p.replace(",", ".") for p in linea.replace(";", " ").replace("\t", " ").split()]
        try:
            nums = [float(p) for p in partes]
        except ValueError:
            continue
        if len(nums) >= 2 and nums[0].is_integer() and 1900 <= nums[0] <= 2100:
            salida.append({"anio": int(nums[0]), "mm": nums[1]})
        elif len(nums) == 1:
            salida.append({"anio": len(salida) + 1, "mm": nums[0]})
    return [x for x in salida if x["mm"] > 0]


def grafica_idf(eq, periodos, d_max=180, escala="Normal"):
    import altair as alt
    if escala == "Normal":
        dur = list(range(5, d_max + 1, 1 if d_max <= 180 else 5))
        marcas = None
    else:
        dur = [d for d in (5, 7, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 360, 480, 720, 1080, 1440) if d <= d_max]
        marcas = [d for d in (5, 10, 15, 30, 60, 120, 240, 480, 1440) if d <= d_max]
    datos = pd.DataFrame([{"Duración (min)": d, "Intensidad (mm/h)": hidrologia.intensidad(eq, T, d),
                           "Periodo de retorno": f"{T} años", "orden": T} for T in periodos for d in dur])
    eje = dict(labelFontSize=12, titleFontSize=13, grid=True, gridColor="#93B3BD", gridOpacity=0.18)
    tipo = "linear" if escala == "Normal" else "log"
    return alt.Chart(datos).mark_line(strokeWidth=2.6, interpolate="monotone").encode(
        x=alt.X("Duración (min):Q", scale=alt.Scale(type=tipo, domain=[0 if tipo == "linear" else 5, d_max], nice=False),
                axis=alt.Axis(values=marcas, **eje) if marcas else alt.Axis(**eje)),
        y=alt.Y("Intensidad (mm/h):Q", scale=alt.Scale(type=tipo, zero=tipo == "linear"), axis=alt.Axis(**eje)),
        color=alt.Color("Periodo de retorno:N", sort=alt.SortField("orden"),
                        scale=alt.Scale(range=["#9BEAF2", "#38D3E3", "#3BA7E0", "#6E8BF0", "#A77CEB", "#E58FB1",
                                               "#F2B544", "#FFD68A"]),
                        legend=alt.Legend(orient="right", title="T")),
        tooltip=["Periodo de retorno", "Duración (min)", alt.Tooltip("Intensidad (mm/h):Q", format=".1f")],
    ).properties(height=430)


def grafica_simulacion(sim, k=None):
    """Hietograma invertido arriba (lluvia total y efectiva) e hidrograma abajo, con el mismo eje de tiempo."""
    import altair as alt
    dt = sim["t_h"][1] - sim["t_h"][0]
    lluvia = pd.DataFrame(
        [{"inicio": i * dt, "fin": (i + 1) * dt, "Lámina (mm)": p, "Tipo": "Lluvia total"} for i, p in enumerate(sim["hiet"])]
        + [{"inicio": i * dt, "fin": (i + 1) * dt, "Lámina (mm)": p, "Tipo": "Lluvia efectiva (escorrentía)"}
           for i, p in enumerate(sim["pe"])])
    caudal = pd.DataFrame({"Tiempo (h)": sim["t_h"], "Caudal (m³/s)": sim["q"]})
    t_max = sim["t_h"][-1]
    escala_x = alt.Scale(domain=[0, t_max], nice=False)
    colores = alt.Scale(domain=["Lluvia total", "Lluvia efectiva (escorrentía)"], range=["#4F7C8E", "#38D3E3"])
    if k is not None:
        t_k = sim["t_h"][k]
        lluvia["Ya cayó"] = lluvia["inicio"] < t_k - 1e-9
        caudal_vista = caudal.iloc[:k + 1]
    else:
        lluvia["Ya cayó"] = True
        caudal_vista = caudal
    arriba = alt.Chart(lluvia).mark_bar(stroke="#06141B", strokeWidth=0.3).encode(
        x=alt.X("inicio:Q", scale=escala_x, title=None, axis=alt.Axis(labels=False, ticks=False)), x2="fin:Q",
        y=alt.Y("Lámina (mm):Q", stack=None, scale=alt.Scale(reverse=True), title="Lluvia (mm)"), y2=alt.datum(0),
        color=alt.Color("Tipo:N", scale=colores, legend=alt.Legend(orient="top", title=None)),
        opacity=alt.condition("datum['Ya cayó']", alt.value(1.0), alt.value(0.18)),
        tooltip=[alt.Tooltip("inicio:Q", title="Desde (h)", format=".2f"), alt.Tooltip("fin:Q", title="Hasta (h)", format=".2f"),
                 "Tipo", alt.Tooltip("Lámina (mm):Q", format=".2f")],
    )
    fondo = alt.Chart(caudal).mark_line(color="#4A6B76", strokeDash=[4, 3]).encode(
        x=alt.X("Tiempo (h):Q", scale=escala_x), y="Caudal (m³/s):Q")
    linea = alt.Chart(caudal_vista).mark_area(line={"color": "#38D3E3", "strokeWidth": 2.5}, color="#38D3E3",
                                              opacity=0.18).encode(
        x=alt.X("Tiempo (h):Q", scale=escala_x, title="Tiempo desde el inicio de la lluvia (h)"),
        y=alt.Y("Caudal (m³/s):Q", title="Caudal (m³/s)"),
        tooltip=[alt.Tooltip("Tiempo (h):Q", format=".2f"), alt.Tooltip("Caudal (m³/s):Q", format=".2f")])
    abajo = fondo + linea
    if k is not None:
        regla = alt.Chart(pd.DataFrame({"t": [sim["t_h"][k]]})).mark_rule(color="#F2B544", strokeWidth=2).encode(x="t:Q")
        arriba, abajo = arriba + regla, abajo + regla
    return alt.vconcat(arriba.properties(height=170), abajo.properties(height=300), spacing=4).resolve_scale(x="shared")


def seccion_lluvia(cuenca):
    import datetime
    import streamlit.components.v1 as components
    cid = cuenca["id"]
    res = resultado_automatico(cuenca)
    cuenca_a = cuenca_con_automatico(cuenca, res)
    area = valor(cuenca_a, "area")
    if not res or not area:
        st.info("La lluvia y la escorrentía se calculan sobre la cuenca delimitada. Ingrese el punto de cierre "
                "en la sección Morfometría.")
        return
    if hay_morfometria_equipo(cuenca) and not coincide_con_equipo(cuenca, res):
        st.error("La cuenca delimitada aquí no coincide con la del equipo en QGIS: corrija el punto de cierre en "
                 "Morfometría antes de usar estos resultados.")
    elif cierre_provisional(cuenca):
        st.warning("🟠 Resultados PROVISIONALES: la cuenca se delimitó con un punto de cierre provisional.")
    indices = calcular_indices(cuenca_a, red_por_defecto(cuenca))
    tcs = {f["Índice"].replace("Tc — ", ""): f["Valor"] for f in indices
           if f["Grupo"] == "Tiempo de concentración" and f["Valor"] is not None}

    # Las tres consultas lentas de esta sección (lluvia IMERG, CN automático y escena 3D) no dependen una de otra:
    # se empiezan al mismo tiempo en segundo plano y, más abajo, cada una toma su resultado ya guardado en caché
    _pc = punto_de_cierre(cuenca)
    _col = "colombia" in str(cuenca.get("pais", "")).lower()
    _adelantar(
        (lluvia_imerg_cache, (tuple(hidrologia.celdas_imerg(res["contorno"])[0]),
                              f"{datetime.date.today().year - 1}1231")),
        (cn_auto_cache, (round(_pc[0], 6), round(_pc[1], 6), radio_snap(cuenca), area_objetivo(cuenca),
                         radio_maximo(cuenca), _col)),
        (escena_cache, (round(_pc[0], 6), round(_pc[1], 6), radio_snap(cuenca), area_objetivo(cuenca),
                        radio_maximo(cuenca), round(max(0.5, area / 700), 2), round(max(0.6, math.sqrt(area) / 30), 2),
                        _col)))

    tab_idf, tab_sim, tab_met = st.tabs(["📈 Curvas IDF", "🌊 Simulador de crecientes", "📚 Métodos y fuentes"])
    eq = maximos = g = p24 = tabla = None
    origen = ""

    # ---------------- Curvas IDF ----------------
    with tab_idf:
        opciones = ["Satélite NASA GPM IMERG (automático)", "Máximos anuales de una estación (pegar valores)",
                    "Ecuación IDF de un estudio (IDEAM u otro)"]
        modo = st.radio("¿De dónde salen las lluvias?", opciones, key=f"idf_origen_{cid}", horizontal=True)
        if modo == opciones[0]:
            celdas, centro = hidrologia.celdas_imerg(res["contorno"])
            fin = f"{datetime.date.today().year - 1}1231"
            try:
                with st.spinner(f"Descargando la lluvia diaria de {len(celdas)} celda(s) IMERG desde 1998…"):
                    maximos, urls, n_dias = lluvia_imerg_cache(tuple(celdas), fin)
            except Exception as e:
                st.error(f"No se pudo consultar NASA POWER (IMERG) en este momento: {e}")
                maximos, urls = None, []
            if maximos:
                origen = (f"{hidrologia.FUENTE_IMERG}. Promedio diario de {len(celdas)} celda(s) de 0,1° dentro de la "
                          f"cuenca, {maximos[0]['anio']}–{maximos[-1]['anio']}.")
                st.caption(f"🟡 Estimación satelital. {origen} Se usan solo los años con al menos 330 días con dato. "
                           "Consultas exactas: " + " · ".join(f"[celda {i + 1}]({u})" for i, u in enumerate(urls)))
                valores = [m["mm"] for m in maximos]
        elif modo == opciones[1]:
            c1, c2 = st.columns([2, 1.3])
            with c1:
                texto = st.text_area("Máximos anuales de lluvia (un año por línea: «año valor» o solo el valor, en mm)",
                                     height=200, key=f"idf_texto_{cid}",
                                     placeholder="1990 85,2\n1991 102,4\n1992 77,0\n…")
            with c2:
                estacion = st.text_input("Estación y fuente (obligatorio)", key=f"idf_est_{cid}",
                                         placeholder="Ej.: IDEAM 1602005 PM Arboledas, DHIME")
                ya_24h = st.checkbox("Los valores ya son máximos de 24 h (pluviógrafo)", key=f"idf_24_{cid}",
                                     help="Si son máximos de lluvia diaria (pluviómetro, lectura a hora fija), "
                                          "se multiplican por 1,13 (Weiss, 1964).")
                st.caption("Descargue la serie en el DHIME del IDEAM (http://dhime.ideam.gov.co/atencionciudadano/): "
                           "variable «precipitación máxima en 24 horas», valores máximos mensuales, y tome el mayor "
                           "de cada año.")
            maximos = leer_valores_estacion(texto or "")
            if maximos and not estacion.strip():
                st.warning("Escriba la estación y la fuente de los datos para continuar.")
                maximos = None
            elif maximos and len(maximos) < 10:
                st.warning(f"Hay {len(maximos)} valores. Para un análisis de frecuencia se necesitan al menos 10 años.")
                maximos = None
            if maximos:
                origen = f"Máximos anuales de la estación {estacion.strip()} ({len(maximos)} años), ingresados por el usuario."
                valores = [m["mm"] / (hidrologia.FACTOR_24H if ya_24h else 1) for m in maximos]
        else:
            st.write("Escriba los coeficientes de la ecuación  **i = K · T^m / (D + c)^n**  (i en mm/h, T en años, "
                     "D en minutos). Si su ecuación usa D en horas, conviértala antes.")
            c = st.columns(5)
            K = c[0].number_input("K", min_value=0.0, value=None, key=f"idf_K_{cid}")
            m = c[1].number_input("m", value=None, format="%.4f", key=f"idf_m_{cid}")
            cc = c[2].number_input("c (min)", min_value=0.0, value=0.0, key=f"idf_c_{cid}")
            n = c[3].number_input("n", min_value=0.0, value=None, format="%.4f", key=f"idf_n_{cid}")
            fuente_eq = c[4].text_input("Fuente (obligatorio)", key=f"idf_fte_{cid}", placeholder="Ej.: IDEAM, estación…")
            if None not in (K, m, n) and K > 0 and n > 0 and fuente_eq.strip():
                eq = {"K": K, "m": m, "n": n, "c": cc, "r2": None}
                origen = f"Ecuación IDF de {fuente_eq.strip()}, ingresada por el usuario."
                tabla = [{"Duración (min)": d, **{f"T = {T} años": round(hidrologia.intensidad(eq, T, d), 2)
                                                 for T in hidrologia.PERIODOS}} for d in hidrologia.DURACIONES_MIN]
            else:
                st.info("Complete K, m, n y la fuente para ver las curvas.")

        if maximos and modo != opciones[2]:
            g = hidrologia.gumbel(valores)
            p24 = {T: hidrologia.FACTOR_24H * hidrologia.gumbel_cuantil(g, T) for T in hidrologia.PERIODOS}
            eq = hidrologia.ajustar_idf(p24)
            tabla = hidrologia.tabla_idf(p24)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Años analizados", g["n"])
            m2.metric("Máximo diario medio", f"{g['media']:.1f} mm")
            m3.metric("Lluvia de 24 h, T = 100 años", f"{p24[100]:.1f} mm")
            m4.metric("Prueba K-S (α = 0,05)", "Gumbel aceptado" if g["ks_acepta"] else "Gumbel rechazado",
                      f"D = {g['ks_d']:.3f} (crítico {g['ks_critico']:.3f})", delta_color="off")
            c1, c2 = st.columns([1.5, 1])
            with c1:
                import altair as alt
                st.markdown("**Máximo anual de lluvia diaria**")
                dfm = pd.DataFrame(maximos)
                dfm["Lluvia (mm)"] = valores
                st.altair_chart(alt.Chart(dfm).mark_bar(color="#38D3E3", cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                    x=alt.X("anio:O", title="Año"), y=alt.Y("Lluvia (mm):Q"),
                    tooltip=[alt.Tooltip("anio:O", title="Año")] + (["fecha"] if "fecha" in dfm else [])
                            + [alt.Tooltip("Lluvia (mm):Q", format=".1f")]).properties(height=260),
                    use_container_width=True)
            with c2:
                st.markdown("**Lluvia máxima por periodo de retorno (Gumbel)**")
                st.dataframe(pd.DataFrame([{"T (años)": T, "Diaria (mm)": round(v / hidrologia.FACTOR_24H, 1),
                                            "24 horas (mm)": round(v, 1)} for T, v in p24.items()]),
                             hide_index=True, use_container_width=True)
                st.caption("24 h = 1,13 × diaria (Weiss, 1964). x_T = u − α·ln(−ln(1 − 1/T)), "
                           f"α = {g['alfa']:.2f} mm, u = {g['u']:.2f} mm.")

        if eq:
            st.markdown("#### Curvas intensidad-duración-frecuencia")
            c1, c2 = st.columns([2, 1])
            d_max = c1.select_slider("Duración máxima que muestra la gráfica (min)", [60, 120, 180, 360, 720, 1440],
                                     value=180, key=f"idf_dmax_{cid}")
            escala = c2.radio("Escala de los ejes", ["Normal", "Logarítmica"], horizontal=True, key=f"idf_esc_{cid}",
                              help="En escala logarítmica las curvas se ven rectas porque la ecuación es potencial; "
                                   "en escala normal se ve la forma curva clásica de la IDF.")
            st.altair_chart(grafica_idf(eq, hidrologia.PERIODOS, d_max, escala), use_container_width=True)
            den = f"(D + {eq['c']:g})^{{{eq['n']:.4f}}}" if eq.get("c") else f"D^{{{eq['n']:.4f}}}"
            st.latex(rf"i = \frac{{{eq['K']:.2f}\; T^{{{eq['m']:.4f}}}}}{{{den}}}\qquad "
                     r"(i\ \text{en mm/h},\ T\ \text{en años},\ D\ \text{en minutos})")
            if eq.get("r2") is not None:
                st.caption(f"Ecuación ajustada por regresión lineal múltiple sobre logaritmos a las intensidades de "
                           f"Dyck y Peschke (R² = {eq['r2']:.4f}). Válida entre 5 y 1440 minutos.")
            st.dataframe(pd.DataFrame(tabla), hide_index=True, use_container_width=True)
            if modo == opciones[0]:
                st.warning("🟡 Estas curvas salen de lluvia satelital diaria. Los satélites suelen subestimar los "
                           "aguaceros más intensos en zonas de montaña, y la desagregación de Dyck y Peschke es una "
                           "fórmula general. Úselas como primera aproximación; para un diseño, compárelas con la curva "
                           "IDF de una estación del IDEAM (segunda o tercera opción de arriba).")

    # ---------------- Simulador ----------------
    sim = parametros_sim = None
    with tab_sim:
        if not eq:
            st.info("Primero obtenga la curva IDF en la pestaña «Curvas IDF».")
        else:
            st.caption(f"Curva IDF usada: {origen}  Área de la cuenca: {area:.2f} km².")
            c1, c2, c3 = st.columns(3)
            with c1:
                T = st.select_slider("Periodo de retorno (años)", hidrologia.PERIODOS, value=25, key=f"sim_T_{cid}")
                op_tc = list(tcs) + ["Valor propio"]
                defecto = op_tc.index("promedio de los métodos") if "promedio de los métodos" in op_tc else 0
                metodo_tc = st.selectbox("Tiempo de concentración", op_tc, index=defecto, key=f"sim_tcm_{cid}",
                                         format_func=lambda x: x if x == "Valor propio" else f"{x}: {tcs[x]:.2f} h")
                tc = (st.number_input("Tc propio (h)", min_value=0.05, value=1.0, key=f"sim_tc_{cid}")
                      if metodo_tc == "Valor propio" else tcs[metodo_tc])
            with c2:
                dt_sug = 0.133 * tc * 60  # NEH-630 cap. 16: Δt ≈ 0,133·Tc
                op_dt = [5, 10, 15, 20, 30, 60]
                dt = st.selectbox("Intervalo de cálculo Δt (min)", op_dt, key=f"sim_dt_{cid}",
                                  index=max([i for i, v in enumerate(op_dt) if v <= max(dt_sug, 5)]),
                                  help="El NRCS (NEH-630, cap. 16) recomienda Δt ≈ 0,133·Tc.")
                dur_def = min(24.0, max(dt / 60, math.ceil(tc)))
                dur = st.number_input("Duración de la tormenta (h)", min_value=dt / 60, max_value=24.0,
                                      value=float(dur_def), step=0.5, key=f"sim_dur_{cid}",
                                      help="Debe ser al menos igual al Tc para que toda la cuenca aporte.")
                dur_min = round(dur * 60 / dt) * dt
            with c3:
                amc = st.radio("Humedad antecedente del suelo", ["I", "II", "III"], index=1, horizontal=True,
                               key=f"sim_amc_{cid}", help="I = suelo seco, II = condición media (diseño), "
                                                          "III = suelo saturado por lluvias de los 5 días previos.")
                qb = st.number_input("Caudal base (m³/s)", min_value=0.0, value=0.0, key=f"sim_qb_{cid}",
                                     help="Caudal del río antes de la tormenta. Si tiene un aforo, escríbalo aquí; "
                                          "si no, déjelo en 0 (se simula solo la escorrentía directa).")

            st.markdown("##### Número de curva (CN)")
            en_colombia = "colombia" in str(cuenca.get("pais", "")).lower()
            st.caption("El CN depende de la cobertura de la tierra y del tipo de suelo. La opción automática los toma "
                       + ("del IDEAM (coberturas Corine Land Cover 2024) y del IGAC (grupos texturales del suelo)"
                          if en_colombia else "de ESA WorldCover (coberturas) y de ISRIC SoilGrids (textura del suelo)")
                       + " y aplica los valores del TR-55 (USDA-NRCS, 1986). También puede definirlo usted.")
            modo_cn = st.radio("¿Cómo quiere definir el CN?",
                               ["Automático (fuentes oficiales)", "Por coberturas de la cuenca", "Escribir el CN"],
                               horizontal=True, key=f"sim_mcn_{cid}")
            cn2 = None
            origen_cn = modo_cn
            if modo_cn.startswith("Automático"):
                try:
                    with st.spinner("Consultando coberturas y suelos dentro de la cuenca…"):
                        auto = cn_auto_cache(round(punto_de_cierre(cuenca)[0], 6), round(punto_de_cierre(cuenca)[1], 6),
                                             radio_snap(cuenca), area_objetivo(cuenca), radio_maximo(cuenca), en_colombia)
                except Exception as e:
                    auto = None
                    st.error(f"No se pudo calcular el CN automático en este momento: {e}. Use otra opción.")
                if auto:
                    cn2 = auto["cn"]
                    nombres = " y ".join(f[0].split(" — ")[0].split(",")[0] for f in auto["fuentes"])
                    origen_cn = f"Automático ({nombres}) con valores del TR-55"
                    st.success(f"CN de la cuenca (humedad media, condición II) = **{cn2:.1f}**, calculado con {nombres}. "
                               f"Grupo hidrológico de suelo con más área: **{max(auto['grupos'], key=lambda x: x[1])[0]}**.")
                    for aviso in auto["avisos"]:
                        st.warning(aviso)
                    with st.expander("Ver de dónde sale el CN (coberturas, suelos y fuentes)"):
                        st.markdown("**Coberturas de la tierra dentro de la cuenca**")
                        st.dataframe(pd.DataFrame([{"Cobertura (fuente)": str(a), "Área (%)": round(b, 1),
                                                    "Cobertura equivalente del TR-55": c,
                                                    "CN medio": round(d, 1) if d is not None else None}
                                                   for a, b, c, d in auto["coberturas"] if b >= 0.05]),
                                     hide_index=True, use_container_width=True)
                        st.markdown("**Suelos dentro de la cuenca**")
                        st.dataframe(pd.DataFrame([{"Suelo (fuente)": str(a), "Área (%)": round(b, 1),
                                                    "Grupo por textura": g,
                                                    "Parte poco profunda o mal drenada → grupo D (%)":
                                                        round(fila[3], 1) if len(fila) > 3 else None}
                                                   for fila in auto["suelos"] for a, b, g in [fila[:3]] if b >= 0.05]),
                                     hide_index=True, use_container_width=True)
                        st.caption("Reparto de grupos hidrológicos (áreas con textura conocida): " + " · ".join(
                            f"{g}: {p:.1f} %" for g, p in auto["grupos"]))
                        st.markdown(
                            "**Cómo se calcula.** Cada cobertura se lleva a su equivalente en la tabla del TR-55 "
                            "(equivalencia propuesta por GeoCuenca; agua, humedales, roca y nieve se toman como "
                            "superficie impermeable, CN 98). Cada textura se lleva a su grupo hidrológico según el "
                            "TR-55, apéndice A: A = arenosa, arenosa franca y franco arenosa; B = franca y franco "
                            "limosa; C = franco arcillo arenosa; D = arcillosas y franco arcillosas. En Colombia, la "
                            "parte de cada unidad de suelo del IGAC que es poco profunda (subgrupos «Lithic», roca a "
                            "menos de 50 cm), mal drenada (grandes grupos «aqu-») o afloramiento rocoso pasa al grupo "
                            "D, según el criterio de profundidad del NRCS (NEH-630, cap. 7). Donde no hay "
                            "textura (zonas urbanas, agua) se usa el grupo predominante. El CN de la cuenca es el "
                            "promedio de los CN ponderado por área (CN compuesto). Si conoce mejor las coberturas o los "
                            "suelos, use la opción «Por coberturas de la cuenca».")
                        st.markdown("**Fuentes**\n" + "\n".join(f"- {n}: {u}" for n, u in auto["fuentes"]) +
                                    "\n- USDA-NRCS (1986). Urban Hydrology for Small Watersheds, TR-55, tablas 2-2a, "
                                    "2-2b, 2-2c y apéndice A.\n- USDA-NRCS (2009). National Engineering Handbook, "
                                    "Part 630, Chapter 7: Hydrologic Soil Groups.")
            elif modo_cn == "Por coberturas de la cuenca":
                c1, c2 = st.columns([2.2, 1])
                with c1:
                    base = st.session_state.get(f"sim_cob_base_{cid}",
                                                pd.DataFrame({"Cobertura": pd.Series(dtype="str"),
                                                              "Área (%)": pd.Series(dtype="float")}))
                    cob = st.data_editor(base, num_rows="dynamic", use_container_width=True, key=f"sim_cob_{cid}",
                                         column_config={
                                             "Cobertura": st.column_config.SelectboxColumn(
                                                 options=list(hidrologia.TABLA_CN), required=True, width="large"),
                                             "Área (%)": st.column_config.NumberColumn(min_value=0, max_value=100,
                                                                                       step=1, required=True)})
                with c2:
                    grupo = st.selectbox("Grupo hidrológico de suelo", list(hidrologia.GRUPOS_SUELO), index=None,
                                         placeholder="Elija A, B, C o D", key=f"sim_gr_{cid}",
                                         format_func=lambda x: hidrologia.DESCRIPCION_GRUPOS[x])
                comp = [(r["Cobertura"], float(r["Área (%)"])) for _, r in cob.dropna().iterrows()
                        if r["Cobertura"] in hidrologia.TABLA_CN]
                total = sum(p for _, p in comp)
                if not comp or grupo is None:
                    st.info("Agregue las coberturas con su porcentaje de área (botón ＋ de la tabla) y elija el grupo "
                            "de suelo.")
                else:
                    if abs(total - 100) > 0.5:
                        st.warning(f"Los porcentajes suman {total:g} %; se reparten en proporción.")
                    cn2 = hidrologia.cn_ponderado(comp, grupo)
                    st.caption("CN de cada cobertura: " + "; ".join(
                        f"{c_} → {hidrologia.TABLA_CN[c_][hidrologia.GRUPOS_SUELO[grupo]]}" for c_, _ in comp))
            else:
                cn2 = st.number_input("CN para humedad media (condición II)", min_value=30.0, max_value=100.0,
                                      value=None, step=1.0, key=f"sim_cn_{cid}", placeholder="Entre 30 y 100")
                if cn2 is None:
                    st.info("Escriba el CN de la cuenca.")

            if cn2:
                cn = min(cn_ := hidrologia.cn_por_humedad(cn2, amc), 99.9)
                sim = hidrologia.simular(eq, T, dur_min, dt, cn, area, tc, qb)
                # Se guarda lo elegido (fuera de los widgets) para que el informe en Word use la misma simulación
                st.session_state[f"sim_elegido_{cid}"] = dict(T=T, metodo_tc=metodo_tc, tc=tc, dt=dt, dur=dur, amc=amc,
                                                              qb=qb, cn2=cn2, origen_cn=origen_cn,
                                                              cn_auto=modo_cn.startswith("Automático"))
                st.markdown("---")
                m = st.columns(6)
                m[0].metric("Caudal pico", f"{sim['q_pico']:.1f} m³/s")
                m[1].metric("Hora del pico", f"{sim['t_pico_h']:.2f} h")
                m[2].metric("Lluvia total", f"{sim['p_total']:.1f} mm")
                m[3].metric("Lluvia efectiva", f"{sim['pe_total']:.1f} mm")
                m[4].metric("Coef. de escorrentía", f"{sim['coef_escorrentia']:.2f}")
                m[5].metric("Volumen escurrido", f"{sim['volumen_m3'] / 1e6:.3f} hm³")
                st.caption(f"CN usado = {cn_:.1f} (condición {amc}; CN II = {cn2:.1f}) · S = {sim['S_mm']:.1f} mm · "
                           f"Ia = {sim['Ia_mm']:.1f} mm · Tc = {tc:.2f} h · t_lag = {sim['t_lag_h']:.2f} h · "
                           f"Tp del hidrograma unitario = {sim['tp_h']:.2f} h · intensidad máxima = {sim['i_max']:.1f} mm/h.")

                st.markdown("##### Simulación 3D de la tormenta sobre la cuenca")
                punto = punto_de_cierre(cuenca)
                umbral_sim = round(max(0.5, area / 700), 2)
                largo_pieza = round(max(0.6, math.sqrt(area) / 30), 2)
                try:
                    with st.spinner("Preparando el relieve, la red de drenaje y las trayectorias del agua…"):
                        red_sim, escena = escena_cache(round(punto[0], 6), round(punto[1], 6), radio_snap(cuenca),
                                                       area_objetivo(cuenca), radio_maximo(cuenca), umbral_sim,
                                                       largo_pieza,
                                                       "colombia" in str(cuenca.get("pais", "")).lower())
                except Exception as e:
                    red_sim = escena = None
                    st.warning(f"No se pudo preparar la escena 3D en este momento: {e}")
                if red_sim and red_sim["piezas"]:
                    caudales, v, areas_p = hidrologia.simular_red(red_sim, sim, area, tc, qb)
                    nota = (f"Relieve: Copernicus DEM GLO-30 (el mismo de la delimitación). Lluvia de diseño uniforme "
                            f"sobre la cuenca (T = {T} años, {dur_min / 60:g} h, CN = {cn_:.0f}). Cada punto de luz es "
                            "agua de escorrentía que sigue la dirección de flujo D8 del DEM a la velocidad media "
                            f"v = L/Tc = {v:.2f} km/h (L = {red_sim['largo_max_km']:.1f} km), y aparece en proporción "
                            "a la lluvia efectiva. El ancho y el color de cada río salen del caudal calculado en ese "
                            "tramo con el método del NRCS (área drenada y Tc propios); en el punto de cierre coincide "
                            "con el hidrograma de arriba. El cielo, las nubes y sus sombras, los rayos, las salpicaduras, "
                            "el corte lateral del terreno y la exageración del relieve son solo visuales. Imagen "
                            "satelital sobre el relieve: Sentinel-2 cloudless 2020 (s2maps.eu, EOX IT Services GmbH; "
                            "contiene datos Copernicus Sentinel modificados; licencia CC BY-NC-SA 4.0). Simulación "
                            "hidrológica simplificada: no resuelve la hidráulica del cauce.")
                    urb = escena.get("urb") or {}
                    if urb.get("fuentes") and not urb.get("vacia"):
                        nota += (" Zona urbana: " + "; ".join(urb["fuentes"]) + "."
                                 + (" Las manzanas se levantan un poco sobre el relieve solo para que se vean: esa "
                                    "altura no es la de las construcciones." if urb.get("mz") else ""))
                    if urb.get("avisos"):
                        nota += " " + " ".join(urb["avisos"])
                    titulo = f"{cuenca['nombre']} · tormenta de {T} años"
                    components.html(escena3d.html_escena(escena, sim, caudales, areas_p, v, titulo, nota),
                                    height=780, scrolling=True)
                with st.expander("Hietograma e hidrograma en el punto de cierre (gráfica fija)"):
                    st.altair_chart(grafica_simulacion(sim), use_container_width=True)

                st.markdown("##### Caudal pico para cada periodo de retorno")
                picos = []
                for T_ in hidrologia.PERIODOS:
                    s_ = hidrologia.simular(eq, T_, dur_min, dt, cn, area, tc, qb)
                    picos.append({"T (años)": T_, "Lluvia total (mm)": round(s_["p_total"], 1),
                                  "Lluvia efectiva (mm)": round(s_["pe_total"], 1),
                                  "Caudal pico (m³/s)": round(s_["q_pico"], 2), "Hora del pico (h)": round(s_["t_pico_h"], 2),
                                  "Volumen (hm³)": round(s_["volumen_m3"] / 1e6, 4)})
                st.dataframe(pd.DataFrame(picos), hide_index=True, use_container_width=True)
                parametros_sim = [
                    ("Periodo de retorno", T, "años"), ("Duración de la tormenta", dur_min / 60, "h"),
                    ("Intervalo de cálculo Δt", dt, "min"), ("Área de la cuenca", round(area, 2), "km²"),
                    ("Tiempo de concentración", round(tc, 3), "h"), ("Método de Tc", metodo_tc, ""),
                    ("CN (condición II)", round(cn2, 1), "—"), ("Origen del CN", origen_cn, ""),
                    ("Humedad antecedente", amc, ""),
                    ("CN usado", round(cn_, 1), "—"), ("Caudal base", qb, "m³/s"),
                    ("Lluvia total", round(sim["p_total"], 2), "mm"), ("Lluvia efectiva", round(sim["pe_total"], 2), "mm"),
                    ("Coeficiente de escorrentía", round(sim["coef_escorrentia"], 3), "—"),
                    ("Caudal pico", round(sim["q_pico"], 2), "m³/s"), ("Hora del pico", round(sim["t_pico_h"], 2), "h"),
                    ("Volumen escurrido", round(sim["volumen_m3"]), "m³")]

    # ---------------- Métodos ----------------
    with tab_met:
        st.markdown("""
**Cómo se calcula cada paso**

1. **Lluvia diaria.** Satélite NASA GPM IMERG (0,1° ≈ 11 km), servido por la API diaria de NASA POWER, promediado
   sobre las celdas que caen dentro de la cuenca. También puede usar datos de una estación o una ecuación IDF publicada.
2. **Máximos anuales.** Mayor lluvia diaria de cada año completo. La lluvia de un día fijo se convierte en máximo
   de 24 horas multiplicándola por 1,13 (Weiss, 1964).
3. **Análisis de frecuencia.** Distribución de Gumbel por el método de momentos, con la prueba de
   Kolmogorov-Smirnov (α = 0,05) para verificar el ajuste.
4. **Duraciones menores.** Dyck y Peschke: P_D = P_24h · (D/1440)^0,25, e intensidad i = P_D / D.
5. **Ecuación IDF.** i = K · T^m / D^n, ajustada por regresión lineal múltiple sobre logaritmos.
6. **Tormenta de diseño.** Bloques alternos: la intensidad de la curva IDF se reparte en intervalos Δt con el bloque
   mayor en el centro.
7. **Pérdidas.** Número de curva del NRCS: S = 25400/CN − 254, Ia = 0,2·S, Pe = (P − Ia)² / (P − Ia + S).
8. **Caudal.** Hidrograma unitario adimensional del NRCS (t_lag = 0,6·Tc, Tp = Δt/2 + t_lag, qp = 0,208·A/Tp)
   y convolución con la lluvia efectiva.

**Limitaciones que hay que decir al presentar**

- La lluvia satelital no es una medición en sitio. Según la NASA, IMERG tiene menos precisión en terreno montañoso.
- No se aplica factor de reducción por área: la lluvia se supone uniforme en toda la cuenca.
- El CN y el grupo de suelo los define el usuario; el resultado depende mucho de ellos.
- El método del hidrograma unitario del NRCS no considera tránsito por embalses ni crecientes por deshielo o
  avenidas torrenciales con sedimentos.
""")
        st.markdown("**Referencias**")
        for r in hidrologia.REFERENCIAS:
            st.markdown(f"- {r}")

    if eq and exportar is not None:
        _maximos = maximos if modo != opciones[2] else None
        st.download_button("⬇️ Descargar curvas IDF y simulación (Excel)", archivo_memo(
            "xlsx_lluvia", lambda: exportar.libro_lluvia(cuenca, origen, _maximos, g, p24 or {}, eq, tabla, sim,
                                                         parametros_sim, hidrologia.REFERENCIAS),
            cuenca, origen, _maximos, g, p24, eq, tabla, sim, parametros_sim), file_name=f"{cid}_lluvia_escorrentia.xlsx",
            type="primary",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


FUNCIONES_SECCION = {
    "lluvia": seccion_lluvia,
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
# 6b. COMENTARIOS (botón fijo arriba a la derecha)
# ---------------------------------------------------------------
URL_ISSUES = "https://github.com/GeoCuenca/hidrocuencas/issues/new"
# Los comentarios llegan a este correo por FormSubmit (https://formsubmit.co), un servicio gratuito que reenvía
# formularios al correo sin servidor de correo propio. El primer envío manda al correo un mensaje de activación.
# Para no dejar el correo escrito en el código se puede poner en los secretos de Streamlit: comentarios_correo.
CORREO_COMENTARIOS = "robinsonmaceablanco08@gmail.com"
TIPOS_COMENTARIO = {"💡 Sugerencia de mejora": "Mejora", "🐞 Error en la página": "Error",
                    "📊 Dato incorrecto": "Dato", "💬 Otro": "Comentario"}


def correo_comentarios():
    try:
        return st.secrets.get("comentarios_correo", CORREO_COMENTARIOS)
    except Exception:
        return CORREO_COMENTARIOS


def enviar_comentario(asunto, datos):
    """Envía el comentario al correo con la API AJAX de FormSubmit. Devuelve (enviado, mensaje)."""
    import requests
    cuerpo = {"_subject": asunto, "_template": "table", "_captcha": "false", **datos}
    if datos.get("Correo para responder"):
        cuerpo["_replyto"] = datos["Correo para responder"]
    try:
        # FormSubmit a veces tarda más de un minuto en responder
        r = requests.post(f"https://formsubmit.co/ajax/{correo_comentarios()}", json=cuerpo, timeout=150,
                          headers={"Accept": "application/json", "Origin": "https://hidrocuencas.streamlit.app",
                                   "Referer": "https://hidrocuencas.streamlit.app/"})
    except requests.Timeout:
        return False, "el servicio de correo no respondió a tiempo"
    except Exception as e:
        return False, f"no se pudo conectar con el servicio de correo ({str(e)[:120]})"
    try:
        js = r.json()
    except ValueError:
        return False, f"respuesta inesperada del servicio de correo (HTTP {r.status_code}: {r.text[:160]!r})"
    ok = str(js.get("success", "")).lower() == "true"
    mensaje = str(js.get("message") or js.get("error") or "")
    return ok, mensaje or f"respuesta del servicio: HTTP {r.status_code}, {str(js)[:200]}"


@st.dialog("Deje un comentario sobre GeoCuenca", width="large")
def dialogo_comentarios(cuenca=None, seccion=None):
    """Formulario de comentarios: llega al correo del equipo (no hace falta cuenta en ningún servicio)."""
    st.caption("Su comentario le llega por correo al equipo de GeoCuenca. Si quiere respuesta, deje su correo "
               "(opcional).")
    tipo = st.radio("Tipo de comentario", list(TIPOS_COMENTARIO), horizontal=True, key="com_tipo")
    lugares = ["Página de inicio y buscador"] + [f"{v[0]} {v[1]}" for v in SECCIONES.values()] + ["Otra parte"]
    actual = 0
    if seccion in SECCIONES:
        actual = lugares.index(f"{SECCIONES[seccion][0]} {SECCIONES[seccion][1]}")
    donde = st.selectbox("¿En qué parte de la página?", lugares, index=actual, key="com_donde")
    titulo = st.text_input("Resumen en una línea", max_chars=90, key="com_titulo",
                           placeholder="Por ejemplo: la curva hipsométrica no carga en el celular")
    texto = st.text_area("Comentario", height=160, max_chars=3000, key="com_texto",
                         placeholder="Cuéntenos qué mejorar o qué falló, y si es un error, qué hizo antes de que "
                                     "apareciera.")
    c1, c2 = st.columns(2)
    nombre = c1.text_input("Nombre o curso (opcional)", max_chars=80, key="com_nombre")
    correo = c2.text_input("Su correo, para responderle (opcional)", max_chars=120, key="com_correo")
    if st.session_state.get("com_enviado"):
        st.success("✅ ¡Gracias! Su comentario fue enviado al equipo de GeoCuenca.")
        if st.button("Escribir otro comentario", use_container_width=True, key="com_otro"):
            for k in ("com_enviado", "com_titulo", "com_texto"):
                st.session_state.pop(k, None)
            st.rerun()
        return
    listo = bool(titulo.strip() and texto.strip())
    if correo.strip() and "@" not in correo:
        st.caption("⚠️ El correo no parece válido; revíselo o déjelo vacío.")
        listo = False
    if st.button("📨 Enviar comentario", type="primary", use_container_width=True, disabled=not listo,
                 key="com_enviar", help=None if listo else "Escriba el resumen y el comentario."):
        import datetime
        datos = {"Tipo": tipo, "Resumen": titulo.strip(), "Comentario": texto.strip(), "Parte de la página": donde,
                 "Cuenca": f"{cuenca['nombre']} ({cuenca['municipio']}, {cuenca['departamento']})" if cuenca
                 else "ninguna (página de inicio)",
                 "Nombre": nombre.strip() or "—", "Correo para responder": correo.strip(),
                 "Fecha": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                 "Página": "https://hidrocuencas.streamlit.app"}
        with st.spinner("Enviando… (el servicio de correo puede tardar hasta un minuto)"):
            ok, mensaje = enviar_comentario(f"GeoCuenca · {TIPOS_COMENTARIO[tipo]}: {titulo.strip()}", datos)
        if ok:
            st.session_state.com_enviado = True
            st.rerun()
        elif "activ" in mensaje.lower() or "confirm" in mensaje.lower():
            st.warning("El correo de destino aún no está activado en el servicio de envío (FormSubmit): el equipo "
                       "debe abrir el mensaje «Activate Form» que le llegó y confirmar. Después de eso los "
                       "comentarios se entregan.")
        else:
            st.error(f"No se pudo enviar el comentario: {mensaje or 'error desconocido'}. Intente de nuevo en un "
                     "momento.")
    st.caption("También puede publicarlo en el repositorio del proyecto en GitHub (necesita cuenta): "
               f"[abrir un issue]({URL_ISSUES}).")


if st.query_params.get("tiempos") == "1":
    for _n in [n for n, f in list(globals().items()) if callable(f) and getattr(f, "__module__", "") == "__main__"
               and not n.startswith("_") and not isinstance(f, type)]:
        globals()[_n] = _cronometrar(globals()[_n])
    FUNCIONES_SECCION = {k: globals()[f.__name__] for k, f in FUNCIONES_SECCION.items()}
    for _m, _p in ((exportar, "exportar"), (informe, "informe"), (delineacion, "delineacion"), (hidrologia, "hidrologia"),
                   (urbano, "urbano"), (coberturas, "coberturas"), (variabilidad, "variabilidad"), (marca, "marca"),
                   (escena3d, "escena3d"), (clima_nasa, "clima_nasa")):
        if _m:
            _cronometrar_modulo(_m, _p)
    import informe_word as _iw
    importlib.reload(_iw)
    _cronometrar_modulo(_iw, "informe_word")
    _iw._cronometrado = True
else:
    import sys as _sys
    if getattr(_sys.modules.get("informe_word"), "_cronometrado", False):
        importlib.reload(_sys.modules["informe_word"])
        _sys.modules["informe_word"]._cronometrado = False

# ---------------------------------------------------------------
# 7. ¿QUÉ PANTALLA SE MUESTRA?
# ---------------------------------------------------------------
cid, sec = st.session_state.cuenca_id, st.session_state.seccion
if st.button("💬 Comentarios", key="btn_comentarios",
             help="Sugiera una mejora o reporte un error de la página"):
    dialogo_comentarios(por_id.get(cid), sec)
if cid not in por_id:
    pantalla_inicio()
elif sec not in SECCIONES:
    pantalla_menu(por_id[cid])
else:
    pantalla_seccion(por_id[cid], sec)
_mostrar_tiempos()

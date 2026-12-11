"""Mapas e imágenes para los archivos de descarga (Excel).

Los mapas se dibujan con Pillow (viene con Streamlit), a partir de los mismos resultados que muestra la página:
el contorno de la cuenca, la red de drenaje con su orden de Strahler, el cauce principal, el punto de cierre y las
alturas del Copernicus DEM de cada celda de la cuenca. Cada mapa lleva cuadrícula de coordenadas (WGS84), flecha
del norte, barra de escala, leyenda y la fuente de los datos.
"""
import io
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ESCALA = 3  # se dibuja al triple de tamaño y se reduce: bordes suaves
SALIDA = 2  # el PNG final mide el doble de ANCHO × ALTO (2800 × 2000 px): nítido al imprimir y al ampliar en Word
ANCHO, ALTO = 1400, 1000  # tamaño de diseño (px); las medidas del dibujo están en estas unidades
FONDO = (255, 255, 255)
TINTA = (24, 38, 44)
GRIS = (110, 125, 130)
CUENCA_RELLENO = (226, 240, 243)
CUENCA_BORDE = (15, 59, 63)
CAUCE = (21, 101, 192)
CIERRE = (220, 38, 38)
# Colores por orden de Strahler (de los cauces pequeños a los grandes)
COLORES_ORDEN = [(120, 180, 214), (78, 152, 204), (44, 123, 188), (24, 96, 168), (10, 70, 140), (8, 48, 107),
                 (4, 30, 70), (2, 18, 45)]
# Rampa de colores hipsométrica (fracción de la altura, color)
RAMPA = [(0.00, (46, 125, 50)), (0.20, (124, 179, 66)), (0.40, (221, 208, 110)), (0.60, (191, 144, 76)),
         (0.80, (141, 98, 64)), (0.93, (200, 190, 182)), (1.00, (250, 250, 250))]

_RUTAS_FUENTE = {
    False: ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"],
    True: ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
           "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
}


def _rutas(negrita):
    """Rutas posibles de DejaVu Sans: la del sistema y la que trae matplotlib (en requirements.txt), que sirve en
    Streamlit Community Cloud aunque el servidor no tenga fuentes instaladas. Tiene tildes, ñ, ², ° y ≈."""
    rutas = list(_RUTAS_FUENTE[negrita])
    try:
        import os
        import matplotlib
        rutas.insert(0, os.path.join(matplotlib.get_data_path(), "fonts", "ttf",
                                     "DejaVuSans-Bold.ttf" if negrita else "DejaVuSans.ttf"))
    except Exception:
        pass
    return rutas


def _fuente(tam, negrita=False):
    tam = int(tam * ESCALA)
    for ruta in _rutas(negrita):
        try:
            return ImageFont.truetype(ruta, tam)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tam)  # Pillow ≥ 10.1
    except TypeError:
        return ImageFont.load_default()


def _png(img):
    img = img.resize((ANCHO * SALIDA, ALTO * SALIDA), Image.LANCZOS)
    try:  # marca de agua de GeoCuenca (marca.py), clara sobre fondo oscuro y gris sobre fondo blanco
        import marca
        oscuro = sum(img.getpixel((5, 5))[:3]) < 300
        img = marca.sobre_imagen(img, color=(190, 215, 222) if oscuro else (120, 132, 138),
                                 opacidad=0.07 if oscuro else 0.08)
    except Exception:
        pass
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _paso_bonito(rango, n=5):
    """Intervalo «redondo» (1, 2 o 5 × 10^k) para unas n divisiones del rango."""
    crudo = rango / n
    pot = 10 ** math.floor(math.log10(crudo))
    for m in (1, 2, 5, 10):
        if m * pot >= crudo:
            return m * pot
    return 10 * pot


def _formato_grado(v, eje):
    hemi = ("N" if v >= 0 else "S") if eje == "lat" else ("E" if v >= 0 else "O")
    return f"{abs(v):.2f}° {hemi}".replace(".", ",")


class _Lienzo:
    """Marco del mapa: convierte (lon, lat) a píxeles conservando la proporción (km iguales en x e y)."""

    def __init__(self, oeste, sur, este, norte, titulo, subtitulo, tema=None):
        tema = tema or {}
        self.fondo = tema.get("fondo", FONDO)
        self.tinta = tema.get("tinta", TINTA)
        self.gris = tema.get("gris", GRIS)
        self.rejilla = tema.get("rejilla", (214, 222, 224))
        self.img = Image.new("RGB", (ANCHO * ESCALA, ALTO * ESCALA), self.fondo)
        self.d = ImageDraw.Draw(self.img)
        s = ESCALA
        self.marco = (95 * s, 105 * s, (ANCHO - 330) * s, (ALTO - 90) * s)  # x0, y0, x1, y1
        x0, y0, x1, y1 = self.marco
        lat_c = (sur + norte) / 2
        self.kx = math.cos(math.radians(lat_c))
        ancho_g, alto_g = (este - oeste) * self.kx, (norte - sur)
        # margen del 6 % alrededor de la cuenca y misma escala en los dos ejes
        m = 0.06 * max(ancho_g, alto_g)
        ancho_g, alto_g = ancho_g + 2 * m, alto_g + 2 * m
        esc = min((x1 - x0) / ancho_g, (y1 - y0) / alto_g)
        self.esc = esc  # píxeles por grado de latitud
        cx, cy = (oeste + este) / 2, lat_c
        self.lon0 = cx - (x1 - x0) / 2 / esc / self.kx
        self.lat0 = cy + (y1 - y0) / 2 / esc
        self.lon1 = cx + (x1 - x0) / 2 / esc / self.kx
        self.lat1 = cy - (y1 - y0) / 2 / esc
        self.d.text((x0, 28 * s), titulo, font=_fuente(26, True), fill=self.tinta)
        self.d.text((x0, 66 * s), subtitulo, font=_fuente(14), fill=self.gris)

    def xy(self, lon, lat):
        x0, y0, _, _ = self.marco
        return x0 + (lon - self.lon0) * self.kx * self.esc, y0 + (self.lat0 - lat) * self.esc

    def cuadricula(self):
        """Líneas de coordenadas y sus etiquetas en el borde del marco."""
        s = ESCALA
        x0, y0, x1, y1 = self.marco
        f = _fuente(12)
        paso = _paso_bonito(max(self.lat0 - self.lat1, (self.lon1 - self.lon0)), 5)
        v = math.ceil(self.lon0 / paso) * paso
        while v < self.lon1:
            x, _ = self.xy(v, self.lat0)
            self.d.line([(x, y0), (x, y1)], fill=self.rejilla, width=s)
            t = _formato_grado(v, "lon")
            w = self.d.textlength(t, font=f)
            self.d.text((x - w / 2, y1 + 8 * s), t, font=f, fill=self.gris)
            v += paso
        v = math.ceil(self.lat1 / paso) * paso
        while v < self.lat0:
            _, y = self.xy(self.lon0, v)
            self.d.line([(x0, y), (x1, y)], fill=self.rejilla, width=s)
            t = _formato_grado(v, "lat")
            w = self.d.textlength(t, font=f)
            self.d.text((x0 - w - 8 * s, y - 8 * s), t, font=f, fill=self.gris)
            v += paso

    def borde(self):
        self.d.rectangle(self.marco, outline=self.tinta, width=2 * ESCALA)

    def norte_y_escala(self):
        s = ESCALA
        x0, y0, x1, y1 = self.marco
        # Flecha del norte (arriba a la derecha, dentro del marco)
        cx, cy = x1 - 45 * s, y0 + 60 * s
        self.d.polygon([(cx, cy - 32 * s), (cx - 14 * s, cy + 12 * s), (cx, cy + 3 * s)], fill=self.tinta)
        self.d.polygon([(cx, cy - 32 * s), (cx + 14 * s, cy + 12 * s), (cx, cy + 3 * s)], fill=self.fondo,
                       outline=self.tinta)
        f = _fuente(16, True)
        self.d.text((cx - self.d.textlength("N", font=f) / 2, cy + 14 * s), "N", font=f, fill=self.tinta)
        # Barra de escala (abajo a la izquierda, dentro del marco)
        km_por_px = 111.32 / self.esc
        largo_km = _paso_bonito(km_por_px * (x1 - x0) / 4, 1)
        largo_px = largo_km / km_por_px
        bx, by = x0 + 25 * s, y1 - 40 * s
        mitad = largo_px / 2
        self.d.rectangle([bx, by, bx + mitad, by + 8 * s], fill=self.tinta)
        self.d.rectangle([bx + mitad, by, bx + largo_px, by + 8 * s], fill=self.fondo, outline=self.tinta,
                         width=s)
        f = _fuente(12)
        etiqueta = _es(f"{largo_km:g}") + " km"
        self.d.text((bx, by + 12 * s), "0", font=f, fill=self.tinta)
        self.d.text((bx + largo_px - self.d.textlength(etiqueta, font=f) / 2, by + 12 * s), etiqueta, font=f,
                    fill=self.tinta)

    def leyenda(self, elementos, titulo="Convenciones", y_inicio=None):
        """elementos: (tipo, color, texto, grosor) con tipo «linea», «area», «punto» o «texto»."""
        s = ESCALA
        x = (ANCHO - 300) * s
        y = y_inicio if y_inicio is not None else self.marco[1]
        self.d.text((x, y), titulo, font=_fuente(16, True), fill=self.tinta)
        y += 32 * s
        f = _fuente(13)
        for tipo, color, texto, grosor in elementos:
            if tipo == "linea":
                self.d.line([(x, y + 9 * s), (x + 34 * s, y + 9 * s)], fill=color, width=max(1, int(grosor * s)))
            elif tipo == "area":
                self.d.rectangle([x, y, x + 34 * s, y + 18 * s], fill=color[0], outline=color[1], width=2 * s)
            elif tipo == "orden":
                _insignia(self.d, x + 17 * s, y + 9 * s, grosor, color)
            elif tipo == "punto":
                self.d.ellipse([x + 10 * s, y + 2 * s, x + 24 * s, y + 16 * s], fill=color,
                               outline=(6, 20, 27) if self.fondo != FONDO else (255, 255, 255), width=2 * s)
            elif tipo == "discontinua":
                _discontinua(self.d, [(x, y + 9 * s), (x + 34 * s, y + 9 * s)], color, max(1, int(grosor * s)))
            self.d.text((x + (0 if tipo == "texto" else 46 * s), y), texto, font=f,
                        fill=self.tinta if tipo != "texto" else self.gris)
            y += 26 * s
        return y

    def pie(self, texto):
        s = ESCALA
        f = _fuente(11)
        x, y = self.marco[0], (ALTO - 52) * s
        for linea in _partir(self.d, texto, f, (ANCHO - 120) * s)[:2]:
            self.d.text((x, y), linea, font=f, fill=self.gris)
            y += 16 * s
        try:
            import marca
            self.d.text((x, (ALTO - 20) * s), f"{marca.MARCA} — {marca.CONSTANCIA_IA_CORTA}", font=_fuente(10, True),
                        fill=self.gris)
        except Exception:
            pass


def _partir(d, texto, fuente, ancho):
    lineas, actual = [], ""
    for palabra in texto.split():
        prueba = (actual + " " + palabra).strip()
        if d.textlength(prueba, font=fuente) <= ancho:
            actual = prueba
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas


def _es(texto):
    """Número con formato colombiano: punto de miles y coma decimal («1.234,56»)."""
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _caja(res, red=None):
    lats = [p[0] for p in res["contorno"]]
    lons = [p[1] for p in res["contorno"]]
    return min(lons), min(lats), max(lons), max(lats)


# Mapa de la red con el MISMO aspecto que el mapa de la sección «Red de drenaje» de la página (app.py, seccion_red):
# fondo oscuro, cauces por orden con la misma paleta y grosor, límite punteado ámbar, punto de cierre rojo y el número
# de orden en blanco a la mitad de cada tramo.
FONDO_RED = (8, 26, 36)          # #081A24
LIMITE_RED = (242, 181, 68)      # #F2B544
CIERRE_RED = (255, 107, 107)     # #FF6B6B
CONTORNO_TEXTO = (6, 20, 27)     # #06141B
COLORES_ORDEN_PAGINA = [(43, 101, 120), (47, 142, 163), (51, 180, 199), (56, 211, 227), (127, 230, 240),
                        (189, 244, 248), (232, 252, 253), (255, 255, 255)]
TEMA_OSCURO = {"fondo": FONDO_RED, "tinta": (232, 244, 246), "gris": (150, 178, 186), "rejilla": (28, 52, 63)}


def _color_pagina(u):
    return COLORES_ORDEN_PAGINA[min(u, len(COLORES_ORDEN_PAGINA)) - 1]


def _discontinua(d, pts, color, ancho, raya=6, hueco=4):
    """Línea punteada (raya y hueco en píxeles finales, como strokeDash=[6, 4] del mapa de la página)."""
    raya, hueco = raya * ESCALA, hueco * ESCALA
    dibujando, resto = True, raya
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        largo = math.dist((x0, y0), (x1, y1))
        pos = 0.0
        while pos < largo:
            paso = min(resto, largo - pos)
            if dibujando:
                a, b = pos / largo, (pos + paso) / largo
                d.line([(x0 + a * (x1 - x0), y0 + a * (y1 - y0)), (x0 + b * (x1 - x0), y0 + b * (y1 - y0))],
                       fill=color, width=ancho)
            pos += paso
            resto -= paso
            if resto <= 1e-9:
                dibujando = not dibujando
                resto = raya if dibujando else hueco


def etiquetas_orden(tramos):
    """Los mismos números de orden que pone la página: a la mitad de cada tramo; si hay más de 400 tramos, solo los de
    orden 2 o mayor con 0,8 km o más (para que el mapa se lea)."""
    muchos = len(tramos) > 400
    return [(t["camino"][len(t["camino"]) // 2][0], t["camino"][len(t["camino"]) // 2][1], t["orden"])
            for t in tramos if len(t["camino"]) > 1
            and (not muchos or (t["orden"] >= 2 and t["longitud_km"] >= 0.8))]


def mapa_red(res, red, titulo, subtitulo, fuente, con_numeros=True):
    """Mapa de la red de drenaje igual al de la página: mismos colores, grosores, límite, punto de cierre y números de
    orden, con la misma red (mismo umbral). Se agregan cuadrícula de coordenadas, norte, escala, leyenda y fuente."""
    lz = _Lienzo(*_caja(res), titulo, subtitulo, tema=TEMA_OSCURO)
    s = ESCALA
    lz.cuadricula()
    contorno = [lz.xy(lon, lat) for lat, lon in res["contorno"]]
    orden_max = max([t["orden"] for t in red["tramos"]], default=0) if red else 0
    if red:
        for t in sorted(red["tramos"], key=lambda t: t["orden"]):
            u = t["orden"]
            pts = [lz.xy(lon, lat) for lon, lat in t["camino"]]
            if len(pts) >= 2:
                lz.d.line(pts, fill=_color_pagina(u), width=max(1, int(round((0.8 + 0.7 * (u - 1)) * 1.3 * s))),
                          joint="curve")
    _discontinua(lz.d, contorno + [contorno[0]], LIMITE_RED, int(2 * 1.3 * s))
    if red and con_numeros:
        f = _fuente(12, True)
        for lon, lat, u in etiquetas_orden(red["tramos"]):
            x, y = lz.xy(lon, lat)
            texto = str(u)
            caja = lz.d.textbbox((0, 0), texto, font=f)
            lz.d.text((x - (caja[0] + caja[2]) / 2, y - (caja[1] + caja[3]) / 2), texto, font=f,
                      fill=(255, 255, 255), stroke_width=int(1.6 * s), stroke_fill=CONTORNO_TEXTO)
    cx, cy = lz.xy(res["cierre_ajustado"][1], res["cierre_ajustado"][0])
    r = 7 * s
    lz.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CIERRE_RED, outline=CONTORNO_TEXTO, width=int(1.5 * s))
    lz.borde()
    lz.norte_y_escala()
    elementos = []
    if red:
        elementos.append(("texto", None, f"Red de drenaje (umbral {red['umbral_km2']:g} km²)".replace(".", ","), 0))
        for u in range(1, orden_max + 1):
            elementos.append(("linea", _color_pagina(u), f"Orden {u}", (0.8 + 0.7 * (u - 1)) * 1.3))
        if con_numeros:
            elementos.append(("texto", None, "Número sobre el cauce = orden de Strahler", 0))
    elementos += [("discontinua", LIMITE_RED, "Límite de la cuenca", 2.6), ("punto", CIERRE_RED, "Punto de cierre", 0)]
    y = lz.leyenda(elementos)
    datos = [_es(f"Área: {res['area_km2']:,.2f} km²"), _es(f"Perímetro: {res['perimetro_km']:,.2f} km")]
    if red and red.get("tramos"):
        n_total = sum(f["numero"] for f in red["por_orden"])
        datos += [f"Orden de la cuenca: {red['orden_max']}", _es(f"Número de cauces: {n_total:,}"),
                  _es(f"Longitud de cauces: {red['longitud_total_km']:,.2f} km"),
                  _es(f"Dd: {red['longitud_total_km'] / res['area_km2']:,.2f} km/km²")]
    datos.append("Cierre: " + _es(f"{res['cierre_ajustado'][0]:.5f}") + "; " + _es(f"{res['cierre_ajustado'][1]:.5f}"))
    lz.leyenda([("texto", None, t, 0) for t in datos], "Datos", y + 16 * s)
    lz.pie(fuente)
    return _png(lz.img)


def _insignia(d, x, y, orden, color):
    """Círculo con el número de orden de Strahler (borde blanco para que se lea sobre los cauces)."""
    s = ESCALA
    r = 9 * s
    d.ellipse([x - r, y - r, x + r, y + r], fill=color, outline=(255, 255, 255), width=2 * s)
    f = _fuente(11, True)
    t = str(orden)
    caja = d.textbbox((0, 0), t, font=f)
    d.text((x - (caja[0] + caja[2]) / 2, y - (caja[1] + caja[3]) / 2), t, font=f, fill=(255, 255, 255))


def _punto_medio(pts):
    """Punto a la mitad del recorrido de una polilínea (en píxeles) y su longitud."""
    largos = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    total = sum(largos)
    mitad, acum = total / 2, 0.0
    for (a, b), l in zip(zip(pts, pts[1:]), largos):
        if acum + l >= mitad and l > 0:
            t = (mitad - acum) / l
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), total
        acum += l
    return pts[len(pts) // 2], total


def _numerar_ordenes(lz, tramos):
    """Pone el número de orden de Strahler sobre los cauces, a la mitad de cada tramo. Primero los órdenes altos y
    los tramos largos; se omiten los números que se tocarían con otro o que repetirían el mismo orden muy cerca,
    para que el mapa se pueda leer. Todos los órdenes quedan numerados al menos una vez."""
    s = ESCALA
    candidatos = []
    for t in tramos:
        pts = [lz.xy(lon, lat) for lon, lat in t["camino"]]
        if len(pts) < 2:
            continue
        p, largo = _punto_medio(pts)
        candidatos.append((t["orden"], largo, p))
    if not candidatos:
        return
    orden_max = max(c[0] for c in candidatos)
    candidatos.sort(key=lambda c: (-c[0], -c[1]))
    puestos = []
    vistos = set()
    for u, largo, (x, y) in candidatos:
        minimo = (28 if u >= 3 else 45 if u == 2 else 60) * s  # largo mínimo del tramo para numerarlo
        if largo < minimo and u in vistos:
            continue
        if any(math.dist((x, y), (px, py)) < 24 * s for px, py, _ in puestos):
            continue
        separacion = (70 if u == orden_max else 90 if u >= 3 else 120) * s
        if any(pu == u and math.dist((x, y), (px, py)) < separacion for px, py, pu in puestos):
            continue
        _insignia(lz.d, x, y, u, COLORES_ORDEN[min(u - 1, len(COLORES_ORDEN) - 1)])
        puestos.append((x, y, u))
        vistos.add(u)


def _extender(rejilla, pasos=3):
    """Copia hacia afuera las alturas del borde de la cuenca (unas celdas), para que el sombreado no marque un
    escalón falso en el límite; el resto se llena con la media."""
    z = rejilla.copy()
    for _ in range(pasos):
        vacio = np.isnan(z)
        if not vacio.any():
            break
        suma = np.zeros_like(z)
        n = np.zeros_like(z)
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            vecino = np.roll(z, (dr, dc), axis=(0, 1))
            ok = ~np.isnan(vecino)
            suma[ok] += vecino[ok]
            n[ok] += 1
        llenar = vacio & (n > 0)
        z[llenar] = suma[llenar] / n[llenar]
    return np.where(np.isnan(z), np.nanmean(rejilla), z)


def _color_rampa(f):
    f = np.clip(f, 0, 1)
    salida = np.zeros(f.shape + (3,))
    for (f0, c0), (f1, c1) in zip(RAMPA, RAMPA[1:]):
        m = (f >= f0) & (f <= f1)
        t = ((f - f0) / (f1 - f0))[m][:, None]
        salida[m] = np.array(c0) * (1 - t) + np.array(c1) * t
    return salida


def mapa_elevacion(res, titulo, subtitulo, fuente):
    """Mapa de alturas de la cuenca (Copernicus DEM) con sombreado del relieve, cauce principal y punto de cierre.
    Necesita las alturas de cada celda (res["_red"]["z"]); si no están, devuelve None."""
    red = res.get("_red", {})
    if "z" not in red:
        return None
    cel, cols, z = red["celdas"], red["cols"], np.asarray(red["z"], dtype=float)
    filas_c, cols_c = cel // cols, cel % cols
    r0, c0 = int(filas_c.min()), int(cols_c.min())
    nr, nc = int(filas_c.max()) - r0 + 1, int(cols_c.max()) - c0 + 1
    rejilla = np.full((nr, nc), np.nan)
    rejilla[filas_c - r0, cols_c - c0] = z
    lat_n = red["lat_norte"] - r0 * red["res_lat"]
    lon_o = red["lon_oeste"] + c0 * red["res_lon"]
    lz = _Lienzo(*_caja(res), titulo, subtitulo)
    s = ESCALA
    # Sombreado del relieve (luz del noroeste, 45° de altura)
    relleno = _extender(rejilla)
    lat_c = lat_n - nr / 2 * red["res_lat"]
    dy = red["res_lat"] * 111_320.0
    dx = red["res_lon"] * 111_320.0 * math.cos(math.radians(lat_c))
    gy, gx = np.gradient(relleno, dy, dx)
    pendiente = np.arctan(np.hypot(gx, gy))
    aspecto = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(45)
    sombra = np.sin(alt) * np.cos(pendiente) + np.cos(alt) * np.sin(pendiente) * np.cos(az - aspecto)
    hmin, hmax = float(np.nanmin(rejilla)), float(np.nanmax(rejilla))
    colores = _color_rampa((relleno - hmin) / max(hmax - hmin, 1e-6))
    colores = colores * (0.55 + 0.45 * np.clip(sombra, 0, 1))[..., None]
    rgba = np.zeros((nr, nc, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(colores, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.where(np.isnan(rejilla), 0, 255).astype(np.uint8)
    capa = Image.fromarray(rgba, "RGBA")
    x_a, y_a = lz.xy(lon_o, lat_n)
    x_b, y_b = lz.xy(lon_o + nc * red["res_lon"], lat_n - nr * red["res_lat"])
    tam = (max(1, int(round(x_b - x_a))), max(1, int(round(y_b - y_a))))
    color = capa.convert("RGB").resize(tam, Image.BILINEAR)  # color suave
    mascara = capa.getchannel("A").resize(tam, Image.NEAREST)  # borde nítido: sin halo
    capa = color.convert("RGBA")
    capa.putalpha(mascara)
    lz.cuadricula()
    lz.img.paste(capa, (int(round(x_a)), int(round(y_a))), capa)
    contorno = [lz.xy(lon, lat) for lat, lon in res["contorno"]]
    cauce = [lz.xy(lon, lat) for lat, lon in res["cauce"]]
    if len(cauce) >= 2:
        lz.d.line(cauce, fill=(255, 255, 255), width=int(6 * s), joint="curve")
        lz.d.line(cauce, fill=CAUCE, width=int(3 * s), joint="curve")
    lz.d.line(contorno + [contorno[0]], fill=TINTA, width=int(2.5 * s), joint="curve")
    cx, cy = lz.xy(res["cierre_ajustado"][1], res["cierre_ajustado"][0])
    r = 8 * s
    lz.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CIERRE, outline=(255, 255, 255), width=3 * s)
    lz.borde()
    lz.norte_y_escala()
    # Barra de colores
    x = (ANCHO - 300) * s
    y = lz.marco[1]
    lz.d.text((x, y), "Altitud (m s.n.m.)", font=_fuente(16, True), fill=TINTA)
    alto_b = 300 * s
    yb = y + 36 * s
    barra = _color_rampa(np.linspace(1, 0, alto_b)[:, None].repeat(28 * s, axis=1))
    lz.img.paste(Image.fromarray(barra.astype(np.uint8), "RGB"), (x, yb))
    lz.d.rectangle([x, yb, x + 28 * s, yb + alto_b], outline=TINTA, width=s)
    f = _fuente(13)
    paso = _paso_bonito(hmax - hmin, 5)
    v = math.ceil(hmin / paso) * paso
    while v <= hmax:
        yy = yb + (hmax - v) / max(hmax - hmin, 1e-6) * alto_b
        lz.d.line([(x + 28 * s, yy), (x + 36 * s, yy)], fill=TINTA, width=s)
        lz.d.text((x + 42 * s, yy - 8 * s), f"{v:,.0f}".replace(",", "."), font=f, fill=TINTA)
        v += paso
    y = yb + alto_b + 30 * s
    y = lz.leyenda([("linea", CAUCE, "Cauce principal", 3), ("linea", TINTA, "Límite de la cuenca", 2.5),
                    ("punto", CIERRE, "Punto de cierre", 0)], "Convenciones", y)
    datos = [_es(f"Cota mínima: {hmin:,.0f} m"), _es(f"Cota máxima: {hmax:,.0f} m"),
             _es(f"Altitud media: {res['altitud_media_m']:,.0f} m"), _es(f"Relieve: {hmax - hmin:,.0f} m")]
    lz.leyenda([("texto", None, t, 0) for t in datos], "Datos", y + 16 * s)
    lz.pie(fuente)
    return _png(lz.img)


# Mapa de ubicación: lo mismo que muestra la sección «Mapa» de la página (límite de la cuenca, cauce principal, punto
# de cierre, zonas urbanas con sus manzanas y, si se pide, la cuenca de Global Watersheds), sin el mapa base.
URBANO_RELLENO = (252, 236, 200)
URBANO_BORDE = (214, 150, 40)
MANZANA = (238, 230, 214)
MANZANA_BORDE = (150, 136, 116)
GW_LINEA = (140, 90, 210)


def mapa_ubicacion(res, titulo, subtitulo, fuente, urb=None, anillos_gw=None):
    """urb: {"zonas": [{"nombre", "anillos": [[lon, lat]…]}], "manzanas": [[[lon, lat]…]…]};
    anillos_gw: [[(lon, lat)…]…] de la cuenca de Global Watersheds."""
    o, s_, e, n = _caja(res)
    if anillos_gw:
        lons = [p[0] for a in anillos_gw for p in a]
        lats = [p[1] for a in anillos_gw for p in a]
        o, s_, e, n = min(o, min(lons)), min(s_, min(lats)), max(e, max(lons)), max(n, max(lats))
    lz = _Lienzo(o, s_, e, n, titulo, subtitulo)
    s = ESCALA
    lz.cuadricula()
    contorno = [lz.xy(lon, lat) for lat, lon in res["contorno"]]
    lz.d.polygon(contorno, fill=CUENCA_RELLENO)
    x0, y0, x1, y1 = lz.marco

    def dentro(pts):
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in pts)

    zonas = (urb or {}).get("zonas") or []
    for z in zonas:
        for a in z["anillos"]:
            pts = [lz.xy(lon, lat) for lon, lat in a]
            if len(pts) >= 3 and dentro(pts):
                lz.d.polygon(pts, fill=URBANO_RELLENO, outline=URBANO_BORDE)
    for m in (urb or {}).get("manzanas") or []:
        pts = [lz.xy(lon, lat) for lon, lat in m]
        if len(pts) >= 3 and dentro(pts):
            lz.d.polygon(pts, fill=MANZANA, outline=MANZANA_BORDE)
    cauce = [lz.xy(lon, lat) for lat, lon in res["cauce"]]
    if len(cauce) >= 2:
        lz.d.line(cauce, fill=(255, 255, 255), width=int(6 * s), joint="curve")
        lz.d.line(cauce, fill=CAUCE, width=int(3 * s), joint="curve")
    lz.d.line(contorno + [contorno[0]], fill=CUENCA_BORDE, width=int(2.5 * s), joint="curve")
    for a in anillos_gw or []:
        pts = [lz.xy(lon, lat) for lon, lat in a]
        if len(pts) >= 2:
            _discontinua(lz.d, pts, GW_LINEA, int(2.2 * s), raya=8, hueco=4)
    f = _fuente(12, True)
    for z in zonas:
        anillo = max(z["anillos"], key=len)
        lon_c = sum(p[0] for p in anillo) / len(anillo)
        lat_c = sum(p[1] for p in anillo) / len(anillo)
        x, y = lz.xy(lon_c, lat_c)
        if x0 < x < x1 and y0 < y < y1:
            caja = lz.d.textbbox((0, 0), z["nombre"], font=f)
            lz.d.text((x - (caja[0] + caja[2]) / 2, y - 20 * s), z["nombre"], font=f, fill=(90, 60, 10),
                      stroke_width=int(1.5 * s), stroke_fill=(255, 255, 255))
    cx, cy = lz.xy(res["cierre_ajustado"][1], res["cierre_ajustado"][0])
    r = 8 * s
    lz.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CIERRE, outline=(255, 255, 255), width=3 * s)
    lz.borde()
    lz.norte_y_escala()
    elementos = [("area", (CUENCA_RELLENO, CUENCA_BORDE), "Cuenca (Copernicus DEM)", 2),
                 ("linea", CAUCE, "Cauce principal", 3), ("punto", CIERRE, "Punto de cierre", 0)]
    if zonas:
        elementos += [("area", (URBANO_RELLENO, URBANO_BORDE), "Zona urbana (DANE)", 2),
                      ("area", (MANZANA, MANZANA_BORDE), "Manzanas", 2)]
    if anillos_gw:
        elementos.append(("discontinua", GW_LINEA, "Cuenca de Global Watersheds", 2.2))
    y = lz.leyenda(elementos)
    lat, lon = res["cierre_ajustado"]
    datos = [_es(f"Área: {res['area_km2']:,.2f} km²"), _es(f"Perímetro: {res['perimetro_km']:,.2f} km"),
             "Cierre: " + _es(f"{lat:.5f}") + "; " + _es(f"{lon:.5f}")]
    if zonas:
        datos.append("Zonas urbanas: " + ", ".join(sorted({z["nombre"] for z in zonas}))[:60])
    lz.leyenda([("texto", None, t, 0) for t in datos], "Datos", y + 16 * s)
    lz.pie(fuente)
    return _png(lz.img)

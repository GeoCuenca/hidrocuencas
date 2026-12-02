"""
estilo.py
---------
Identidad visual de GeoCuenca: curvas de nivel, paleta de páramo y río.
"""

import base64
import math
import random

import streamlit as st

PARAMO = "#0F3B3F"   # verde páramo oscuro: encabezados y títulos
RIO = "#1D6E8C"      # azul río: botones y acentos
NEBLINA = "#F3F6F5"  # fondo
MUSGO = "#4A6461"    # texto secundario
ROCA = "#D6E0DD"     # bordes
AGUA = "#8FD1DE"     # curvas de nivel sobre fondo oscuro


def _curvas_de_nivel(ancho=1200, alto=380, n=16):
    """Patrón de curvas de nivel (SVG) para los encabezados. Cada quinta curva es más gruesa, como en un mapa."""
    rnd = random.Random(7)
    cx, cy = ancho * 0.8, alto * 0.7
    f = [rnd.uniform(0, 2 * math.pi) for _ in range(3)]
    caminos = []
    for k in range(1, n + 1):
        r = 24 * k
        pts = []
        for i in range(97):
            t = i / 96 * 2 * math.pi
            d = r * (1 + 0.17 * math.sin(3 * t + f[0]) + 0.08 * math.sin(5 * t + f[1] + k * 0.18)
                     + 0.05 * math.sin(2 * t + f[2] - k * 0.1))
            pts.append(f"{cx + d * math.cos(t) * 1.4:.1f},{cy + d * math.sin(t):.1f}")
        grosor = 2.2 if k % 5 == 0 else 1.1
        caminos.append(f'<path stroke-width="{grosor}" d="M{" L".join(pts)} Z"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho} {alto}" preserveAspectRatio="xMaxYMid slice">'
           f'<g fill="none" stroke="{AGUA}" stroke-opacity="0.3">{"".join(caminos)}</g></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@75..100,500..800&display=swap');

[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none; }
#MainMenu, footer { visibility: hidden; }
.block-container { padding-top: 4.2rem; max-width: 1180px; }

[data-testid="stAppViewContainer"] {
  background: linear-gradient(rgba(243, 246, 245, 0.45), rgba(243, 246, 245, 0.6)),
              url("app/static/fondo.jpg") center / cover fixed, #F3F6F5;
}
[data-testid="stHeader"] { background: transparent; }
/* Con el fondo más visible, los bloques de datos llevan su propio fondo blanco para leerse bien */
[data-testid="stExpander"] details, [data-testid="stDataFrame"], [data-testid="stVegaLiteChart"],
[data-testid="stDeckGlJsonChart"], [data-testid="stTable"] { background: rgba(255, 255, 255, 0.94); border-radius: 10px; }
h1, h2, h3, [data-testid="stCaptionContainer"], [data-testid="stMarkdownContainer"] p, .hc-pie {
  text-shadow: 0 0 6px rgba(255, 255, 255, 0.95), 0 0 2px rgba(255, 255, 255, 0.95);
}
.hc-hero h1, .hc-hero p, .hc-hero .hc-dato, .hc-tarjeta p, .hc-tarjeta h3 { text-shadow: none; }

h1, h2, h3 { font-family: 'Archivo', sans-serif; font-stretch: 88%; letter-spacing: -0.01em; color: __PARAMO__; }

.hc-hero {
  background: __PARAMO__ url("__CURVAS__") right center / cover no-repeat;
  border-radius: 18px; padding: 3rem 2.6rem 2.5rem; margin: 0.4rem 0 1.6rem;
}
.hc-hero.hc-portada {
  background: linear-gradient(90deg, rgba(15, 59, 63, 0.94) 0%, rgba(15, 59, 63, 0.7) 45%, rgba(15, 59, 63, 0.1) 100%),
              url("app/static/fondo.jpg") center 62% / cover no-repeat, __PARAMO__;
  min-height: 300px; display: flex; flex-direction: column; justify-content: flex-end;
}
.hc-hero h1 { color: #FFFFFF; font-size: 3rem; font-weight: 800; line-height: 1.05; margin: 0 0 0.5rem; padding: 0; }
.hc-hero p { color: #D7ECEF; font-size: 1.12rem; line-height: 1.5; max-width: 38rem; margin: 0; }
.hc-hero .hc-dato {
  display: inline-block; margin-top: 1.1rem; color: #FFFFFF; font-size: 0.95rem;
  border: 1px solid rgba(143, 209, 222, 0.5); border-radius: 999px; padding: 0.3rem 0.9rem;
}

.hc-icono {
  width: 46px; height: 46px; border-radius: 10px; background: #E1EEF0;
  display: flex; align-items: center; justify-content: center; font-size: 1.5rem; margin-bottom: 0.7rem;
}
.hc-tarjeta h3 { font-size: 1.3rem; margin: 0 0 0.35rem; padding: 0; }
.hc-tarjeta p { color: __MUSGO__; margin: 0; line-height: 1.45; min-height: 2.9em; }

[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 12px; background: #FFFFFF; }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .hc-tarjeta) { border-radius: 12px; background: rgba(255, 255, 255, 0.95); }
div.stButton > button[kind="primary"] { border-radius: 8px; min-height: 2.7rem; font-weight: 600; }
div.stButton > button[kind="tertiary"] {
  color: __PARAMO__; font-weight: 600; font-size: 0.95rem; background: #E1EEF0;
  border: 1px solid #C5DCE0; border-radius: 999px; padding: 0.4rem 1.1rem; white-space: nowrap;
}
div.stButton > button[kind="tertiary"]:hover { background: #CFE3E7; color: __PARAMO__; }
[data-testid="stTextInput"] input { min-height: 2.9rem; border-radius: 10px; }

[data-testid="stMetric"] {
  background: #FFFFFF; border: 1px solid __ROCA__; border-left: 4px solid __RIO__;
  border-radius: 10px; padding: 0.8rem 1rem;
}

.hc-seccion { display: flex; gap: 1rem; align-items: center; margin: 0.2rem 0 1.4rem; }
.hc-seccion .hc-icono { width: 56px; height: 56px; font-size: 1.8rem; margin: 0; }
.hc-seccion h1 { font-size: 2.2rem; margin: 0; padding: 0; }
.hc-seccion p { margin: 0.15rem 0 0; color: __MUSGO__; }

.hc-pie { margin-top: 3rem; padding-top: 1rem; border-top: 1px solid __ROCA__; color: __MUSGO__; font-size: 0.87rem; line-height: 1.5; }

button:focus-visible, input:focus-visible { outline: 2px solid __RIO__; outline-offset: 2px; }

@media (max-width: 640px) {
  .hc-hero { padding: 2rem 1.3rem 1.8rem; border-radius: 14px; }
  .hc-hero h1 { font-size: 2.2rem; }
  .hc-seccion h1 { font-size: 1.7rem; }
}
"""


def _preparar_fondo():
    """Si en static/ solo está la imagen original (pesada), crea una versión liviana fondo.jpg para la web."""
    from pathlib import Path
    carpeta = Path(__file__).parent / "static"
    destino = carpeta / "fondo.jpg"
    if destino.exists() or not carpeta.exists():
        return
    originales = [p for p in sorted(carpeta.glob("*.png")) + sorted(carpeta.glob("*.jp*g"))
                  if not p.name.startswith("curva") and p.name != "fondo.jpg"]
    if not originales:
        return
    try:
        from PIL import Image
        with Image.open(originales[0]) as im:
            im = im.convert("RGB")
            im.thumbnail((1920, 1080))
            im.save(destino, "JPEG", quality=72, optimize=True, progressive=True)
    except Exception:
        pass  # sin imagen de fondo la página sigue funcionando con el color de base


def aplicar():
    _preparar_fondo()
    css = CSS
    for token, valor in {"__PARAMO__": PARAMO, "__RIO__": RIO, "__MUSGO__": MUSGO, "__ROCA__": ROCA,
                         "__CURVAS__": _curvas_de_nivel()}.items():
        css = css.replace(token, valor)
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def encabezado(titulo, texto, dato=None, clase=""):
    extra = f"<span class='hc-dato'>{dato}</span>" if dato else ""
    st.markdown(f"<section class='hc-hero {clase}'><h1>{titulo}</h1><p>{texto}</p>{extra}</section>",
                unsafe_allow_html=True)


def tarjeta(icono, titulo, texto_html):
    st.markdown(f"<div class='hc-tarjeta'><div class='hc-icono'>{icono}</div><h3>{titulo}</h3><p>{texto_html}</p></div>",
                unsafe_allow_html=True)


def titulo_seccion(icono, titulo, subtitulo):
    st.markdown(f"<div class='hc-seccion'><div class='hc-icono'>{icono}</div>"
                f"<div><h1>{titulo}</h1><p>{subtitulo}</p></div></div>", unsafe_allow_html=True)


def pie(texto):
    st.markdown(f"<div class='hc-pie'>{texto}</div>", unsafe_allow_html=True)

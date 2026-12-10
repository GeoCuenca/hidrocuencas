"""
estilo.py
---------
Identidad visual de GeoCuenca: una consola de cuenca de noche sobre el páramo.
Fondo azul de páramo nocturno, paneles de vidrio, agua de glaciar como color principal y el ocre de las rampas
hipsométricas (cota) como único acento. Las curvas de nivel son el motivo gráfico: en la portada se dibujan una vez
al cargar (se omite si el usuario pidió reducir el movimiento).
"""

import base64
import math
import random

import streamlit as st

NOCHE = "#06141B"     # fondo
LECHO = "#0C2230"     # paneles
CORRIENTE = "#38D3E3" # agua de glaciar: botones, enlaces, foco de datos
COTA = "#F2B544"      # ocre hipsométrico: único acento cálido
GLACIAR = "#E4F2F5"   # texto
NEBLINA = "#93B3BD"   # texto secundario

# Compatibilidad con módulos que importen los nombres anteriores
PARAMO, RIO, MUSGO, ROCA, AGUA = GLACIAR, CORRIENTE, NEBLINA, "rgba(56,211,227,.16)", CORRIENTE


def _caminos_curvas(ancho=1200, alto=420, n=18, cx=None, cy=None, semilla=7):
    """Curvas de nivel concéntricas e irregulares, como un cerro visto en planta. Cada quinta curva es índice."""
    rnd = random.Random(semilla)
    cx = ancho * 0.78 if cx is None else cx
    cy = alto * 0.62 if cy is None else cy
    f = [rnd.uniform(0, 2 * math.pi) for _ in range(3)]
    caminos = []
    for k in range(1, n + 1):
        r = 22 * k
        pts = []
        for i in range(60):
            t = i / 60 * 2 * math.pi
            d = r * (1 + 0.17 * math.sin(3 * t + f[0]) + 0.08 * math.sin(5 * t + f[1] + k * 0.18)
                     + 0.05 * math.sin(2 * t + f[2] - k * 0.1))
            pts.append(f"{cx + d * math.cos(t) * 1.45:.0f} {cy + d * math.sin(t):.0f}")
        caminos.append((k, f'M{pts[0]}L{" ".join(pts[1:])}Z'))
    return caminos


def _svg_hero():
    """SVG en línea (no imagen) para poder animar el trazo de cada curva."""
    partes = []
    for k, d in _caminos_curvas():
        indice = k % 5 == 0
        partes.append(f'<path pathLength="1" class="{"hc-indice" if indice else ""}" '
                      f'style="animation-delay:{0.04 * k:.2f}s" d="{d}"/>')
    return (f'<svg class="hc-curvas" viewBox="0 0 1200 420" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">'
            f'{"".join(partes)}</svg>')


def _patron_fondo():
    """Curvas de nivel muy tenues para el fondo de toda la página."""
    caminos = "".join(f'<path stroke-width="{1.3 if k % 5 == 0 else 0.7}" d="{d}"/>'
                      for k, d in _caminos_curvas(900, 900, 22, 300, 640, semilla=3))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 900">'
           f'<g fill="none" stroke="{CORRIENTE}" stroke-opacity="0.05">{caminos}</g></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Unbounded:wght@500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');

:root {
  --hc-noche: __NOCHE__; --hc-lecho: __LECHO__; --hc-corriente: __CORRIENTE__; --hc-cota: __COTA__;
  --hc-glaciar: __GLACIAR__; --hc-neblina: __NEBLINA__;
  --hc-vidrio: rgba(12, 34, 48, 0.72); --hc-borde: rgba(56, 211, 227, 0.16); --hc-borde-vivo: rgba(56, 211, 227, 0.5);
  --hc-titulo: 'Unbounded', 'Manrope', sans-serif; --hc-cuerpo: 'Manrope', 'Segoe UI', system-ui, sans-serif;
}

[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none; }
#MainMenu, footer { visibility: hidden; }
.block-container { padding-top: 3.6rem; max-width: 1200px; }

/* ---------- fondo: foto oscurecida + curvas de nivel tenues ---------- */
[data-testid="stAppViewContainer"] {
  background:
    url("__PATRON__") right -120px top -80px / 900px auto no-repeat,
    radial-gradient(1200px 600px at 12% -10%, rgba(56, 211, 227, 0.10), transparent 60%),
    linear-gradient(180deg, rgba(6, 20, 27, 0.80) 0%, rgba(6, 20, 27, 0.93) 38%, rgba(6, 20, 27, 0.98) 100%),
    url("app/static/fondo.jpg") center top / cover fixed,
    var(--hc-noche);
}
[data-testid="stHeader"] { background: transparent; }
/* Sin los íconos «Fork» y GitHub de Streamlit; en su lugar va el botón de comentarios */
[data-testid="stToolbar"], [data-testid="stToolbarActions"], [data-testid="stAppDeployButton"] { display: none !important; }
.st-key-btn_comentarios { position: fixed; top: 0.7rem; right: 1.1rem; z-index: 1000000; width: auto !important; }
.st-key-btn_comentarios button { border-radius: 999px; padding: 0.35rem 0.95rem; font-weight: 600;
  background: rgba(12, 34, 48, 0.85); border: 1px solid var(--hc-corriente); color: var(--hc-glaciar);
  backdrop-filter: blur(10px); box-shadow: 0 4px 18px rgba(0, 0, 0, 0.35); }
.st-key-btn_comentarios button:hover { background: rgba(56, 211, 227, 0.18); color: #FFFFFF; }

/* ---------- tipografía ---------- */
.stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea, .stApp button, .stApp td, .stApp th,
.stApp [data-testid="stMarkdownContainer"], .stApp [data-testid="stCaptionContainer"], .stApp [data-testid="stMetricValue"] {
  font-family: var(--hc-cuerpo) !important;
}
.stApp h1, .stApp h2, .stApp h3 { font-family: var(--hc-titulo) !important; color: var(--hc-glaciar); letter-spacing: -0.015em; }
.stApp h2 { font-size: 1.55rem; font-weight: 600; }
.stApp h3 { font-size: 1.2rem; font-weight: 600; }
.stApp h4, .stApp h5 { font-family: var(--hc-cuerpo) !important; font-weight: 700; color: var(--hc-glaciar); }
[data-testid="stCaptionContainer"] { color: var(--hc-neblina) !important; }
.stApp a { color: var(--hc-corriente); text-underline-offset: 3px; }
.stApp a:hover { color: #7FE6F0; }

/* ---------- portada y encabezados ---------- */
.hc-hero {
  position: relative; overflow: hidden; isolation: isolate;
  border-radius: 22px; padding: 2.8rem 2.6rem 2.4rem; margin: 0.4rem 0 1.8rem;
  background: linear-gradient(120deg, rgba(12, 34, 48, 0.96) 0%, rgba(9, 28, 39, 0.9) 55%, rgba(6, 20, 27, 0.7) 100%);
  border: 1px solid var(--hc-borde);
}
.hc-hero.hc-portada {
  min-height: 360px; display: flex; flex-direction: column; justify-content: flex-end; padding-bottom: 2.6rem;
  background:
    linear-gradient(90deg, rgba(6, 20, 27, 0.97) 0%, rgba(6, 20, 27, 0.82) 42%, rgba(6, 20, 27, 0.25) 100%),
    linear-gradient(0deg, rgba(6, 20, 27, 0.85) 0%, transparent 45%),
    url("app/static/fondo.jpg") center 58% / cover no-repeat, var(--hc-noche);
}
.hc-curvas { position: absolute; inset: 0; width: 100%; height: 100%; z-index: -1; pointer-events: none; }
.hc-curvas path { fill: none; stroke: var(--hc-corriente); stroke-width: 1; stroke-opacity: 0.32;
                  stroke-dasharray: 1; stroke-dashoffset: 1; animation: hc-trazar 2.6s cubic-bezier(.3,.7,.2,1) forwards; }
.hc-curvas path.hc-indice { stroke: var(--hc-cota); stroke-width: 1.6; stroke-opacity: 0.55; }
@keyframes hc-trazar { to { stroke-dashoffset: 0; } }

.hc-hero h1 {
  font-family: var(--hc-titulo) !important; color: #FFFFFF; font-weight: 700; line-height: 1.02;
  font-size: clamp(2.2rem, 5.2vw, 4rem); letter-spacing: -0.035em; margin: 0 0 0.7rem; padding: 0;
}
.hc-hero:not(.hc-portada) h1 { font-size: clamp(1.8rem, 3.6vw, 2.7rem); }
.hc-hero p { color: #C9DEE4; font-size: 1.1rem; line-height: 1.55; max-width: 36rem; margin: 0; }
.hc-hero .hc-dato {
  display: inline-flex; align-items: center; gap: 0.5rem; margin-top: 1.2rem; color: var(--hc-glaciar); font-size: 0.95rem;
  background: rgba(242, 181, 68, 0.08); border: 1px solid rgba(242, 181, 68, 0.45); border-radius: 999px; padding: 0.35rem 0.95rem;
}
.hc-hero .hc-dato::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--hc-cota);
                            box-shadow: 0 0 10px var(--hc-cota); }
.hc-fuentes { display: flex; flex-wrap: wrap; gap: 0.45rem; margin-top: 1.4rem; max-width: 40rem; }
.hc-fuentes span {
  font-size: 0.82rem; color: #BFE9EE; padding: 0.28rem 0.7rem; border-radius: 8px;
  background: rgba(56, 211, 227, 0.07); border: 1px solid var(--hc-borde);
}

/* ---------- tarjetas (contenedores con borde que llevan .hc-tarjeta) ---------- */
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .hc-tarjeta) {
  background: var(--hc-vidrio); border: 1px solid var(--hc-borde) !important; border-radius: 18px;
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  transition: border-color .25s ease, box-shadow .25s ease, transform .25s ease;
}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .hc-tarjeta):hover {
  border-color: var(--hc-borde-vivo) !important; transform: translateY(-2px);
  box-shadow: 0 0 0 1px rgba(56, 211, 227, 0.12), 0 18px 44px -22px rgba(56, 211, 227, 0.55);
}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .hc-tarjeta) > :last-child { margin-top: auto; }
.hc-hero [data-testid="stHeaderActionElements"], .hc-tarjeta [data-testid="stHeaderActionElements"],
.hc-seccion [data-testid="stHeaderActionElements"] { display: none; }
.hc-icono {
  width: 44px; height: 44px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
  font-size: 1.35rem; margin-bottom: 0.65rem;
  background: radial-gradient(circle at 35% 30%, rgba(56, 211, 227, 0.22), rgba(56, 211, 227, 0.04) 70%);
  box-shadow: inset 0 0 0 1px rgba(56, 211, 227, 0.45);
}
.hc-tarjeta h3 { font-size: 1.06rem; line-height: 1.25; margin: 0 0 0.4rem; padding: 0; color: #FFFFFF; }
.hc-tarjeta p { color: var(--hc-neblina); margin: 0; line-height: 1.5; font-size: 0.95rem; min-height: 2.9em; }

/* ---------- paneles de datos ---------- */
[data-testid="stExpander"] details, [data-testid="stDataFrame"], [data-testid="stTable"],
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"], [data-testid="stDeckGlJsonChart"] {
  background: var(--hc-vidrio); border-radius: 14px; border: 1px solid var(--hc-borde);
}
[data-testid="stExpander"] summary:hover { color: var(--hc-corriente); }
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] { overflow: hidden; }
[data-testid="stDeckGlJsonChart"] { overflow: hidden; }

[data-testid="stMetric"] {
  position: relative; overflow: hidden; background: var(--hc-vidrio); border: 1px solid var(--hc-borde);
  border-radius: 14px; padding: 0.9rem 1rem 0.85rem;
}
[data-testid="stMetric"]::before { content: ""; position: absolute; left: 0; top: 0; right: 0; height: 2px;
  background: linear-gradient(90deg, var(--hc-corriente), transparent 80%); }
[data-testid="stMetricLabel"] { color: var(--hc-neblina) !important; }
[data-testid="stMetricValue"] { color: #FFFFFF; font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: -0.01em;
                                font-size: clamp(1.3rem, 2.1vw, 1.85rem) !important; }

[data-testid="stAlert"] { border-radius: 12px; backdrop-filter: blur(10px); }

/* ---------- controles ---------- */
[data-testid="stBaseButton-primary"] {
  border-radius: 10px; min-height: 2.75rem; font-weight: 700; letter-spacing: 0.01em; color: #04212A !important;
  background: linear-gradient(180deg, #5BE0EC 0%, #2BBFD1 100%); border: 0;
  box-shadow: 0 6px 20px -10px rgba(56, 211, 227, 0.8), inset 0 1px 0 rgba(255, 255, 255, 0.35);
  transition: filter .2s ease, box-shadow .2s ease;
}
[data-testid="stBaseButton-primary"] p { font-weight: 700; }
[data-testid="stBaseButton-primary"]:hover { filter: brightness(1.08);
  box-shadow: 0 8px 26px -8px rgba(56, 211, 227, 0.9), inset 0 1px 0 rgba(255, 255, 255, 0.4); }
[data-testid="stBaseButton-secondary"] {
  border-radius: 10px; min-height: 2.75rem; background: rgba(12, 34, 48, 0.6); border: 1px solid var(--hc-borde);
  color: var(--hc-glaciar);
}
[data-testid="stBaseButton-secondary"]:hover { border-color: var(--hc-borde-vivo); color: #FFFFFF; }
[data-testid="stBaseButton-tertiary"] {
  color: var(--hc-glaciar) !important; font-weight: 600; font-size: 0.93rem; white-space: nowrap;
  background: rgba(12, 34, 48, 0.7); border: 1px solid var(--hc-borde); border-radius: 999px; padding: 0.4rem 0.95rem;
  backdrop-filter: blur(10px);
}
[data-testid="stBaseButton-tertiary"]:hover { border-color: var(--hc-borde-vivo); color: #FFFFFF !important; }

[data-testid="stTextInput"] [data-baseweb="input"] {
  min-height: 3.1rem; border-radius: 14px; background: rgba(12, 34, 48, 0.82); border: 1px solid var(--hc-borde);
  backdrop-filter: blur(12px);
}
[data-testid="stTextInput"] [data-baseweb="input"]:focus-within { border-color: var(--hc-corriente);
  box-shadow: 0 0 0 3px rgba(56, 211, 227, 0.18); }
[data-testid="stTextInput"] input { font-size: 1.02rem; }
/* Lupa junto al buscador: misma altura y esquinas que la caja de texto */
.st-key-btn_lupa button { min-height: 3.1rem; border-radius: 14px; font-size: 1.25rem; padding: 0; }
/* En pantallas angostas Streamlit apila las columnas: la lupa se queda en la misma fila del buscador */
.st-key-buscador [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 0.5rem; }
.st-key-buscador [data-testid="stColumn"] { min-width: 0 !important; flex: 1 1 0% !important; width: auto !important; }
.st-key-buscador [data-testid="stColumn"]:has(.st-key-btn_lupa) {
  flex: 0 0 3.4rem !important; width: 3.4rem !important; min-width: 3.4rem !important; }

[data-baseweb="tab-list"] { gap: 0.3rem; }
[data-baseweb="tab"] { font-family: var(--hc-cuerpo) !important; font-weight: 600; }

/* ---------- títulos de sección y pie ---------- */
.hc-seccion { display: flex; gap: 1.1rem; align-items: center; margin: 0.4rem 0 1.6rem; padding-bottom: 1.2rem;
              border-bottom: 1px solid var(--hc-borde); }
.hc-seccion .hc-icono { width: 60px; height: 60px; font-size: 1.8rem; margin: 0; }
.hc-seccion h1 { font-family: var(--hc-titulo) !important; font-size: clamp(1.6rem, 3vw, 2.3rem); font-weight: 700;
                 letter-spacing: -0.03em; margin: 0; padding: 0; color: #FFFFFF; }
.hc-seccion p { margin: 0.25rem 0 0; color: var(--hc-neblina); }

.hc-pie { margin-top: 3.4rem; padding-top: 1.2rem; border-top: 1px solid var(--hc-borde); color: var(--hc-neblina);
          font-size: 0.86rem; line-height: 1.6; }
.hc-pie b { font-family: var(--hc-titulo); font-weight: 600; color: var(--hc-glaciar); letter-spacing: -0.01em; }

button:focus-visible, input:focus-visible, a:focus-visible, summary:focus-visible {
  outline: 2px solid var(--hc-cota) !important; outline-offset: 2px; }

@media (prefers-reduced-motion: reduce) {
  .hc-curvas path { animation: none; stroke-dashoffset: 0; }
  [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .hc-tarjeta) { transition: none; }
  [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .hc-tarjeta):hover { transform: none; }
}
@media (max-width: 640px) {
  .hc-hero { padding: 2rem 1.3rem 1.8rem; border-radius: 16px; }
  .hc-hero.hc-portada { min-height: 300px; }
  .hc-seccion .hc-icono { width: 48px; height: 48px; font-size: 1.5rem; }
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
    for token, valor in {"__NOCHE__": NOCHE, "__LECHO__": LECHO, "__CORRIENTE__": CORRIENTE, "__COTA__": COTA,
                         "__GLACIAR__": GLACIAR, "__NEBLINA__": NEBLINA, "__PATRON__": _patron_fondo()}.items():
        css = css.replace(token, valor)
    st.markdown(f"<style>{css}{_css_marca_agua()}</style>", unsafe_allow_html=True)


def _css_marca_agua():
    """Marca de agua de toda la página: el texto de GeoCuenca repetido en diagonal, muy tenue, encima del contenido
    pero sin bloquear clics (pointer-events: none). Se ve también en las capturas de pantalla e impresiones."""
    import base64
    try:
        import marca
        texto = marca.MARCA
    except Exception:
        texto = "GeoCuenca · Hidrología · Universidad de Pamplona"
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' width='520' height='300'>"
           "<text x='20' y='170' transform='rotate(-24 260 150)' fill='#BDF4F8' fill-opacity='0.045' "
           "font-family='Segoe UI, Helvetica, Arial, sans-serif' font-size='22' font-weight='700'>"
           f"{texto}</text></svg>")
    datos = base64.b64encode(svg.encode("utf-8")).decode()
    return (".stApp::after { content: ''; position: fixed; inset: 0; pointer-events: none; z-index: 999990; "
            f"background-image: url('data:image/svg+xml;base64,{datos}'); background-repeat: repeat; }}")


def encabezado(titulo, texto, dato=None, clase="", fuentes=None):
    extra = f"<span class='hc-dato'>{dato}</span>" if dato else ""
    chips = ("<div class='hc-fuentes'>" + "".join(f"<span>{f}</span>" for f in fuentes) + "</div>") if fuentes else ""
    st.markdown(f"<section class='hc-hero {clase}'>{_svg_hero()}<h1>{titulo}</h1><p>{texto}</p>{extra}{chips}</section>",
                unsafe_allow_html=True)


def tarjeta(icono, titulo, texto_html):
    st.markdown(f"<div class='hc-tarjeta'><div class='hc-icono'>{icono}</div><h3>{titulo}</h3><p>{texto_html}</p></div>",
                unsafe_allow_html=True)


def titulo_seccion(icono, titulo, subtitulo):
    st.markdown(f"<div class='hc-seccion'><div class='hc-icono'>{icono}</div>"
                f"<div><h1>{titulo}</h1><p>{subtitulo}</p></div></div>", unsafe_allow_html=True)


def pie(texto):
    st.markdown(f"<div class='hc-pie'><b>GeoCuenca</b><br>{texto}</div>", unsafe_allow_html=True)

"""
marca.py
--------
Marca de agua y constancia de autoría de todo lo que produce GeoCuenca: la página, los mapas (PNG), los libros de
Excel y el informe en Word. Los textos están en un solo lugar para que sean iguales en todos los archivos.
"""
import io
import math

MARCA = "GeoCuenca · Hidrología · Universidad de Pamplona"
MARCA_CORTA = "GeoCuenca · U. de Pamplona"
URL = "https://hidrocuencas.streamlit.app"

# Constancia del uso de inteligencia artificial (se repite en la página, los mapas, el Excel y el Word)
IA_NOMBRE = "Claude (Anthropic)"
CONSTANCIA_IA = (
    "Constancia de uso de inteligencia artificial: GeoCuenca (el código de la página, los cálculos automáticos, los "
    "mapas y los informes descargables) se desarrolló con el apoyo de Claude, modelo de inteligencia artificial de "
    "Anthropic, como asistente de programación, verificación y redacción, bajo la dirección y revisión del equipo de "
    "Hidrología de la Universidad de Pamplona. Los datos no los genera la IA: vienen de las fuentes citadas en cada "
    "valor y los cálculos se pueden rehacer con las fórmulas y el código indicados.")
CONSTANCIA_IA_CORTA = "Elaborado con GeoCuenca, desarrollada con apoyo de IA: Claude (Anthropic)."


def pie_archivo():
    """Línea para el pie de página de los archivos (Excel y Word)."""
    return f"{MARCA} — {URL} — {CONSTANCIA_IA_CORTA}"


# ---------------------------------------------------------------
# Imágenes (Pillow)
# ---------------------------------------------------------------
def _fuente(tam, negrita=True):
    from PIL import ImageFont
    try:
        import informe
        for ruta in informe._rutas(negrita):
            try:
                return ImageFont.truetype(ruta, int(tam))
            except OSError:
                continue
    except Exception:
        pass
    try:
        return ImageFont.load_default(size=int(tam))
    except TypeError:
        return ImageFont.load_default()


# Cachés en memoria que sobreviven al importlib.reload que hace app.py en cada ejecución
_MASCARAS = globals().get("_MASCARAS", {})
_FONDO_HOJA = globals().get("_FONDO_HOJA", {})


def _mascara(texto, tam, alfa, diag):
    clave = (texto, tam, alfa, diag)
    if clave not in _MASCARAS:
        if len(_MASCARAS) >= 6:
            _MASCARAS.pop(next(iter(_MASCARAS)))
        _MASCARAS[clave] = _mascara_nueva(texto, tam, alfa, diag)
    return _MASCARAS[clave]


def _mascara_nueva(texto, tam, alfa, diag):
    """Capa de la marca (solo transparencia, un canal) ya girada 30°. Se guarda en memoria: girar la capa es lo más
    lento de poner la marca y es igual para todas las imágenes del mismo tamaño."""
    from PIL import Image, ImageDraw
    f = _fuente(tam)
    medida = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), texto, font=f)
    tw, th = medida[2] - medida[0], medida[3] - medida[1]
    capa = Image.new("L", (diag, diag), 0)
    d = ImageDraw.Draw(capa)
    paso_x, paso_y = int(tw * 1.7), int(th * 6)
    for k, y in enumerate(range(0, diag, paso_y)):
        for x in range(-paso_x + (k % 2) * paso_x // 2, diag, paso_x):
            d.text((x, y), texto, font=f, fill=alfa)
    return capa.rotate(30, resample=Image.BICUBIC)


def sobre_imagen(img, color=(128, 140, 145), opacidad=0.10, tam=None, texto=MARCA_CORTA):
    """Devuelve la imagen con el texto de la marca repetido en diagonal (semitransparente, no tapa los datos)."""
    from PIL import Image
    base = img.convert("RGB")
    w, h = base.size
    tam = tam or max(14, int(min(w, h) / 22) // 6 * 6)  # en pasos de 6 px, para reutilizar la capa
    diag = -(-int(math.hypot(w, h)) // 128) * 128  # redondeado: imágenes de tamaño parecido comparten la capa
    capa = _mascara(texto, tam, int(255 * opacidad), diag)
    x0, y0 = (diag - w) // 2, (diag - h) // 2
    base.paste(Image.new("RGB", (w, h), tuple(color)), (0, 0), capa.crop((x0, y0, x0 + w, y0 + h)))
    return base


def png_con_marca(png_bytes, **kw):
    from PIL import Image
    img = sobre_imagen(Image.open(io.BytesIO(png_bytes)), **kw)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def fondo_hoja_png():
    """Imagen para el fondo de las hojas de Excel (Excel la repite como un mosaico detrás de las celdas, igual que la
    marca de agua de la página). Fondo blanco y texto gris muy claro."""
    if "png" in _FONDO_HOJA:
        return _FONDO_HOJA["png"]
    from PIL import Image, ImageDraw
    w, h = 1100, 520
    img = Image.new("RGB", (w, h), (255, 255, 255))
    capa = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    f = _fuente(30)
    f2 = _fuente(15, negrita=False)
    d.text((70, 170), MARCA, font=f, fill=(222, 230, 231, 255))
    d.text((70, 222), "Elaborado con apoyo de IA: Claude (Anthropic)", font=f2, fill=(226, 233, 234, 255))
    capa = capa.rotate(12, resample=Image.BICUBIC, center=(w / 2, h / 2))
    img.paste(capa, (0, 0), capa)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    _FONDO_HOJA["png"] = buf.getvalue()
    return _FONDO_HOJA["png"]


# ---------------------------------------------------------------
# Excel: fondo de hoja (marca de agua en pantalla) — se agrega al .xlsx ya guardado por openpyxl
# ---------------------------------------------------------------
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TIPO_IMAGEN = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
# Elementos que el esquema de SpreadsheetML pone DESPUÉS de <picture> en una hoja (el orden importa para Excel)
_DESPUES_DE_PICTURE = ("<oleObjects", "<controls", "<webPublishItems", "<tableParts", "<extLst")


def xlsx_con_fondo(xlsx_bytes):
    """Agrega a cada hoja de cálculo el fondo con la marca de agua (<picture r:id>, «Fondo» en Excel: Diseño de
    página > Fondo). Si algo no cuadra, devuelve el archivo sin cambios."""
    import re
    import zipfile
    try:
        zin = zipfile.ZipFile(io.BytesIO(xlsx_bytes))
        nombres = zin.namelist()
        hojas = [n for n in nombres if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
        salida = io.BytesIO()
        media = "xl/media/geocuenca_marca.png"
        rels_hojas = {n.replace("worksheets/", "worksheets/_rels/") + ".rels" for n in hojas}
        with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in nombres:
                if n in rels_hojas or n == media:
                    continue  # se escriben abajo
                datos = zin.read(n)
                if n == "[Content_Types].xml":
                    t = datos.decode("utf-8")
                    if 'Extension="png"' not in t:
                        t = t.replace("<Default ", '<Default Extension="png" ContentType="image/png"/><Default ', 1)
                    datos = t.encode("utf-8")
                elif n in hojas:
                    t = datos.decode("utf-8")
                    if "<picture " not in t:
                        etiqueta = '<picture r:id="rIdGeoCuencaMarca"/>'
                        if 'xmlns:r="' not in t[:t.index(">", t.index("<worksheet"))]:
                            t = t.replace("<worksheet ", f'<worksheet xmlns:r="{_NS_REL}" ', 1)
                        pos = [t.find(e) for e in _DESPUES_DE_PICTURE if t.find(e) >= 0]
                        corte = min(pos) if pos else t.rindex("</worksheet>")
                        t = t[:corte] + etiqueta + t[corte:]
                    datos = t.encode("utf-8")
                zout.writestr(n, datos)
            for n in hojas:
                rels = n.replace("worksheets/", "worksheets/_rels/") + ".rels"
                rel = (f'<Relationship Id="rIdGeoCuencaMarca" Type="{_TIPO_IMAGEN}" '
                       f'Target="../media/geocuenca_marca.png"/>')
                if rels in nombres:
                    t = zin.read(rels).decode("utf-8")
                    if "rIdGeoCuencaMarca" not in t:
                        t = t.replace("</Relationships>", rel + "</Relationships>")
                    zout.writestr(rels, t)
                else:
                    zout.writestr(rels, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                                        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                                        f'relationships">{rel}</Relationships>')
            zout.writestr(media, fondo_hoja_png())
        return salida.getvalue()
    except Exception:
        return xlsx_bytes


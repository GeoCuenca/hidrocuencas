# HidroCuencas 💧

Plataforma web para la **consulta trazable** de parámetros morfométricos e hidroclimáticos de cuencas
hidrográficas. Caso de estudio: cuencas de **Arboledas** (Norte de Santander) y **Onzaga** (Santander), Colombia.

Proyecto académico sin ánimo de lucro — Hidrología, Universidad de Pamplona.

## Qué hace

- Delimita la cuenca automáticamente desde un punto de cierre usando el **Copernicus DEM GLO-30**
  (relleno Priority-Flood+ε, dirección de flujo D8, acumulación).
- Calcula área, perímetro, longitudes, cotas, Kc, Kf, densidad de drenaje, pendiente y tiempo de concentración.
- Muestra clima e información documental (EOT, POMCA, IDEAM) con **la fuente de cada dato** para que se pueda verificar.

## Estructura

```
app.py              # La página (Streamlit)
calculos.py         # Fórmulas hidrológicas con su referencia
delineacion.py      # Delimitación automática de cuencas
clima_nasa.py       # Clima satelital (NASA POWER) y climograma
datos/cuencas.json  # Base de datos de las cuencas y sus fuentes
requirements.txt    # Librerías necesarias
```

## Ejecutar en un computador

```
pip install -r requirements.txt
streamlit run app.py
```

## Fuentes y licencias

Los datos pertenecen a sus respectivas entidades (IDEAM, IGAC, Corponor, CAS, ESA/Copernicus, NASA).
Copernicus DEM: © DLR e.V. 2010-2014 y © Airbus Defence and Space GmbH 2014-2018, provisto bajo COPERNICUS
por la Unión Europea y la ESA. Uso no comercial de los datos del IDEAM.

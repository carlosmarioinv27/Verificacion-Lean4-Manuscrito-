# Auditoría inicial de datos espectrales (`auditoria_datos_espectrales.py`)

Script pensado para **Google Colab** que descarga, verifica y explora el
conjunto de datos corregido de Rible et al., publicado en Zenodo
(DOI [10.5281/zenodo.18896271](https://doi.org/10.5281/zenodo.18896271)).

## Qué hace

1. **Descarga** el archivo `Data_Corrected.zip` desde Zenodo a
   `/content/Data_Corrected.zip` (solo si no existe ya).
2. **Verifica la integridad** calculando el MD5 del zip y comparándolo con
   el hash publicado (`11f979187630698099dfc6a72bce9820`). Si no coincide,
   detiene la ejecución con un `ValueError` en vez de continuar con datos
   potencialmente corruptos.
3. **Extrae** el contenido a `/content/datos_gotas_corregidos` y lista todos
   los `.csv` encontrados.
4. **Localiza la tabla de espectros** (`SpectraData.csv` o el primer CSV
   cuyo nombre contenga "spectra") y la carga con `pandas`.
5. **Detecta columnas relevantes** por nombre normalizado:
   - Columnas de frecuencia (contienen `freq`/`frequency`).
   - Columnas de modo (`axisymmetric`, `horizontal`, `transverse`).
   - Columnas de composición del fluido o de identificación de muestra
     (`fluid`, `video`, `trial`, `sample`, `file`, `id`).
6. **Audita la calidad** de cada variable de frecuencia: valores nulos,
   ceros, negativos y estadística descriptiva.
7. **Extrae el código de fluido** de cada gota, ya sea de una columna
   explícita o mediante un patrón regex sobre el identificador
   (`DW`, `N1S1`, `N2S1`, `N3S1`, `N1`, `N2`, `N3`, `S1`).
8. **Resume por composición**: tabla de `count`/`mean`/`std`/`median` por
   código de fluido y modo, más un boxplot por cada variable de frecuencia.
9. **Exporta** la tabla final a
   `/content/auditoria_inicial_espectros.csv` para revisión posterior.

## Cómo ejecutarlo

Pensado para correr en **Google Colab** (usa `display()`, propio del
entorno de notebooks). Para usarlo:

1. Abrir un notebook nuevo en Colab.
2. Pegar el contenido del script en una celda (o subirlo y usar `%run`).
3. Ejecutar. La primera corrida descarga ~cientos de MB desde Zenodo, así
   que puede tardar según la conexión.

Dependencias: `requests`, `numpy`, `pandas`, `matplotlib` (todas vienen
preinstaladas en Colab).

## Salidas

| Ruta | Contenido |
|---|---|
| `/content/Data_Corrected.zip` | Descarga cruda de Zenodo |
| `/content/datos_gotas_corregidos/` | Contenido extraído del zip |
| `/content/auditoria_inicial_espectros.csv` | Tabla de espectros con `fluid_code` añadido |

## Advertencias importantes

- Es un script **exploratorio**, no un análisis final. El propio script
  imprime al final una advertencia: antes de interpretar diferencias
  físicas entre composiciones, revisar en el artículo original las
  unidades, los modos, las réplicas, los valores ausentes y el criterio de
  extracción de frecuencia.
- La detección de columnas por nombre es heurística (busca subcadenas como
  `freq`, `fluid`, `trial`, etc.). Si el CSV real usa nombres distintos, las
  listas impresas en consola quedan vacías y hay que fijar las columnas a
  mano.
- Si el hash MD5 no coincide con el esperado, el script se detiene
  deliberadamente: no continuar el análisis sin antes confirmar por qué
  cambió el archivo descargado.

# ============================================================
# MÓDULO XXII — AUDITORÍA INICIAL DE DATOS EXPERIMENTALES
# Fuente: conjunto corregido de Rible y colaboradores
# Zenodo DOI: 10.5281/zenodo.18896271
#
# Ejecutar en Google Colab.
# ============================================================

import os
import re
import hashlib
import zipfile
import requests
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

URL = (
    "https://zenodo.org/records/18896271/"
    "files/Data_Corrected.zip?download=1"
)

ZIP_PATH = Path("/content/Data_Corrected.zip")
OUT_DIR = Path("/content/datos_gotas_corregidos")

# ------------------------------------------------------------
# 1. Descargar la versión corregida
# ------------------------------------------------------------

if not ZIP_PATH.exists():
    print("Descargando datos publicados...")
    response = requests.get(URL, timeout=180)
    response.raise_for_status()
    ZIP_PATH.write_bytes(response.content)

print("Tamaño descargado:", ZIP_PATH.stat().st_size, "bytes")

# Hash MD5 publicado por Zenodo para comprobar integridad.
md5 = hashlib.md5()

with open(ZIP_PATH, "rb") as archivo:
    for bloque in iter(lambda: archivo.read(1024 * 1024), b""):
        md5.update(bloque)

md5_obtenido = md5.hexdigest()
md5_esperado = "11f979187630698099dfc6a72bce9820"

print("MD5 calculado:", md5_obtenido)
print("MD5 esperado:", md5_esperado)
print("Integridad:", "CORRECTA" if md5_obtenido == md5_esperado
      else "NO VERIFICADA")

if md5_obtenido != md5_esperado:
    raise ValueError(
        "El archivo no coincide con el hash publicado. "
        "No continúes con el análisis hasta verificar la descarga."
    )

# ------------------------------------------------------------
# 2. Extraer el archivo
# ------------------------------------------------------------

OUT_DIR.mkdir(parents=True, exist_ok=True)

with zipfile.ZipFile(ZIP_PATH, "r") as z:
    z.extractall(OUT_DIR)

csv_files = list(OUT_DIR.rglob("*.csv"))

print(f"\nArchivos CSV encontrados: {len(csv_files)}")

for f in csv_files:
    print(" -", f.relative_to(OUT_DIR))

# ------------------------------------------------------------
# 3. Identificar la tabla de espectros
# ------------------------------------------------------------

candidatos = [
    f for f in csv_files
    if f.name.lower() == "spectradata.csv"
]

if not candidatos:
    candidatos = [
        f for f in csv_files
        if "spectra" in f.name.lower()
    ]

if not candidatos:
    raise FileNotFoundError(
        "No se encontró la tabla de espectros. "
        "Revisa la lista de archivos CSV anterior."
    )

spectra_path = candidatos[0]
df = pd.read_csv(spectra_path)

print("\nTABLA DE ESPECTROS")
print("Archivo:", spectra_path.name)
print("Dimensiones:", df.shape)

print("\nColumnas:")
for col in df.columns:
    print(" -", repr(col))

print("\nPrimeras filas:")
display(df.head())

# ------------------------------------------------------------
# 4. Normalizar nombres de columnas para localizarlas
# ------------------------------------------------------------

def normalizar(nombre):
    return re.sub(
        r"[^a-z0-9]+", "_", str(nombre).lower()
    ).strip("_")

columnas_normalizadas = {
    col: normalizar(col) for col in df.columns
}

columnas_frecuencia = [
    col for col, norm in columnas_normalizadas.items()
    if "freq" in norm or "frequency" in norm
]

columnas_modo = [
    col for col, norm in columnas_normalizadas.items()
    if any(p in norm for p in [
        "axisymmetric", "horizontal", "transverse"
    ])
]

print("\nColumnas que parecen contener frecuencias:")
print(columnas_frecuencia)

print("\nColumnas que parecen identificar modos:")
print(columnas_modo)

# ------------------------------------------------------------
# 5. Revisar calidad de las variables de frecuencia
# ------------------------------------------------------------

if columnas_frecuencia:
    for col in columnas_frecuencia:
        df[col] = pd.to_numeric(df[col], errors="coerce")

        validos = df[col].dropna()

        print(f"\nVariable: {col}")
        print("Valores no nulos:", len(validos))
        print("Ceros:", int((validos == 0).sum()))
        print("Negativos:", int((validos < 0).sum()))

        if len(validos):
            print(validos.describe())

    print("\nResumen estadístico de frecuencias:")
    display(df[columnas_frecuencia].describe().T)

else:
    print(
        "\nNo se detectaron automáticamente las columnas "
        "de frecuencia. Usa los nombres impresos arriba "
        "para definirlas explícitamente."
    )

# ------------------------------------------------------------
# 6. Identificar la composición de cada gota
# ------------------------------------------------------------

posibles_columnas_fluido = [
    col for col, norm in columnas_normalizadas.items()
    if "fluid" in norm
]

posibles_columnas_id = [
    col for col, norm in columnas_normalizadas.items()
    if any(p in norm for p in [
        "video", "trial", "sample", "file", "id"
    ])
]

print("\nPosibles columnas de composición:")
print(posibles_columnas_fluido)

print("\nPosibles columnas de identificación:")
print(posibles_columnas_id)

# Si no existe una columna explícita de fluido,
# intenta extraer el código de un identificador.
if posibles_columnas_fluido:
    columna_fluido = posibles_columnas_fluido[0]
    df["fluid_code"] = df[columna_fluido].astype(str)

elif posibles_columnas_id:
    columna_id = posibles_columnas_id[0]

    patron = r"_(DW|N1S1|N2S1|N3S1|N1|N2|N3|S1)_"

    df["fluid_code"] = (
        df[columna_id].astype(str)
        .str.extract(patron, flags=re.IGNORECASE)[0]
        .str.upper()
    )
else:
    df["fluid_code"] = np.nan

print("\nDistribución de códigos de fluido:")
display(df["fluid_code"].value_counts(dropna=False).to_frame())

# ------------------------------------------------------------
# 7. Resumen por composición, cuando sea posible
# ------------------------------------------------------------

if columnas_frecuencia and df["fluid_code"].notna().any():
    resumen = (
        df.groupby("fluid_code")[columnas_frecuencia]
        .agg(["count", "mean", "std", "median"])
    )

    print("\nFrecuencias por composición:")
    display(resumen)

    # Gráficas separadas para no mezclar modos
    for col in columnas_frecuencia:
        datos = df[["fluid_code", col]].dropna()

        if datos.empty:
            continue

        plt.figure(figsize=(10, 5))
        datos.boxplot(column=col, by="fluid_code")
        plt.title(f"{col}: comparación por composición")
        plt.suptitle("")
        plt.xlabel("Código de fluido")
        plt.ylabel("Frecuencia (unidades según fuente)")
        plt.grid(True, alpha=0.3)
        plt.tight_layout()
        plt.show()

else:
    print(
        "\nEl análisis por composición no se ejecutó "
        "automáticamente porque falta una identificación "
        "fiable del fluido o de las frecuencias."
    )

# ------------------------------------------------------------
# 8. Exportar una copia de la tabla para revisión
# ------------------------------------------------------------

salida = Path("/content/auditoria_inicial_espectros.csv")
df.to_csv(salida, index=False)

print("\nAuditoría exploratoria terminada.")
print("Tabla exportada a:", salida)
print(
    "Antes de interpretar diferencias físicas, revisa "
    "unidades, modos, réplicas, valores ausentes y criterios "
    "de extracción de frecuencia descritos en el artículo."
)

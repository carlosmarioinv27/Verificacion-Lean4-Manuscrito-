# AUDITORÍA REPRODUCIBLE DEL FLUJO DE HARTMANN 1D
# Google Colab: pega esta celda completa y ejecútala.
# Sube perfiles.csv, convergencia.csv, metadatos.json y resumen.csv cuando se solicite.
# El script genera informe_auditoria.txt, informe_auditoria.tex y un ZIP, y descarga el ZIP automáticamente.

from google.colab import files
import io, json, math, os, zipfile
import numpy as np
import pandas as pd

print("Sube los cuatro archivos originales: perfiles.csv, convergencia.csv, metadatos.json y resumen.csv")
uploaded = files.upload()
required = {"perfiles.csv", "convergencia.csv", "metadatos.json", "resumen.csv"}
missing = required - set(uploaded.keys())
if missing:
    raise ValueError("Faltan archivos requeridos: " + ", ".join(sorted(missing)))

profiles = pd.read_csv(io.BytesIO(uploaded["perfiles.csv"]))
conv = pd.read_csv(io.BytesIO(uploaded["convergencia.csv"]))
summary = pd.read_csv(io.BytesIO(uploaded["resumen.csv"]))
meta = json.loads(uploaded["metadatos.json"].decode("utf-8"))

# ---------- Validación de estructura ----------
required_profiles = {"B_T", "x_m", "u_numerica_m_s", "u_analitica_m_s", "error_absoluto_m_s"}
required_conv = {"B_T", "Nx", "dx_m", "error_maximo_m_s"}
required_summary = {"B_T", "Hartmann", "Nx", "u_max_m_s", "caudal_por_ancho_m2_s",
                    "error_maximo_m_s", "simetria_maxima_m_s", "velocidad_minima_m_s"}
for label, df, cols in [
    ("perfiles.csv", profiles, required_profiles),
    ("convergencia.csv", conv, required_conv),
    ("resumen.csv", summary, required_summary)
]:
    missing_cols = cols - set(df.columns)
    if missing_cols:
        raise ValueError(f"{label}: faltan columnas {sorted(missing_cols)}")

rho = float(meta["rho_kg_m3"])
sigma = float(meta["sigma_S_m"])
nu = float(meta["nu_m2_s"])
mu = float(meta["mu_Pa_s"])
a = float(meta["a_m"])
G = float(meta["G_Pa_m"])
fields = sorted(profiles["B_T"].dropna().unique())

# ---------- Modelo analítico ----------
def hartmann_number(B):
    return abs(B) * a * math.sqrt(sigma / mu)

def analytic_velocity(x, B):
    # Forma estable cerca de B=0: usar el límite de Poiseuille.
    Ha = hartmann_number(B)
    if abs(B) < 1e-12 or Ha < 1e-5:
        return G * (a*a - x*x) / (2.0 * mu)
    # u = G/(sigma B^2) * [1 - cosh(Ha*x/a)/cosh(Ha)]
    # La razón de cosh se evalúa con exponentes escalados para evitar overflow.
    z = Ha * np.asarray(x, dtype=float) / a
    # cosh(z)/cosh(Ha) = exp(|z|-Ha)*(1+exp(-2|z|))/(1+exp(-2Ha))
    az = np.abs(z)
    ratio = np.exp(az - Ha) * (1.0 + np.exp(-2.0*az)) / (1.0 + np.exp(-2.0*Ha))
    return (G / (sigma * B * B)) * (1.0 - ratio)

def analytic_umax(B):
    return float(analytic_velocity(np.array([0.0]), B)[0])

def analytic_flow_per_width(B):
    # Integral exacta de u(x) de -a a +a.
    Ha = hartmann_number(B)
    if abs(B) < 1e-12 or Ha < 1e-5:
        return 2.0 * G * a**3 / (3.0 * mu)
    return (G / (sigma * B**2)) * (2.0*a) * (1.0 - math.tanh(Ha)/Ha)

# ---------- Métricas por perfil ----------
profile_metrics = []
for B, group in profiles.groupby("B_T", sort=True):
    g = group.sort_values("x_m")
    x = g["x_m"].to_numpy(float)
    un = g["u_numerica_m_s"].to_numpy(float)
    ua_file = g["u_analitica_m_s"].to_numpy(float)
    ua_calc = analytic_velocity(x, float(B))
    err_file = np.abs(un - ua_file)
    err_recalc = np.abs(un - ua_calc)
    umax = max(float(np.max(np.abs(ua_calc))), np.finfo(float).tiny)
    # Emparejar coordenadas +/- x para medir simetría.
    sym = np.nan
    if len(x) % 2 == 1 and np.allclose(x, -x[::-1], rtol=0, atol=1e-12):
        sym = float(np.max(np.abs(un - un[::-1])))
    profile_metrics.append({
        "B_T": float(B), "n_puntos": int(len(g)),
        "error_max_vs_analitica_archivo_m_s": float(np.max(err_file)),
        "error_max_vs_analitica_recalculada_m_s": float(np.max(err_recalc)),
        "error_relativo_max_pct": float(100*np.max(err_recalc)/umax),
        "error_max_columna_reportada_m_s": float(np.max(g["error_absoluto_m_s"].to_numpy(float))),
        "simetria_max_m_s": sym,
        "u_min_m_s": float(np.min(un)), "u_max_m_s": float(np.max(un)),
        "u_max_analitica_m_s": float(np.max(ua_calc)),
        "caudal_integrado_trapz_m2_s": float(np.trapezoid(un, x))
    })
pm = pd.DataFrame(profile_metrics)

# ---------- Convergencia ----------
conv = conv.sort_values("Nx").copy()
conv["orden_observado"] = np.nan
if len(conv) >= 2:
    e = conv["error_maximo_m_s"].to_numpy(float)
    h = conv["dx_m"].to_numpy(float)
    p = np.full(len(conv), np.nan)
    valid = (e[:-1] > 0) & (e[1:] > 0) & (h[:-1] > 0) & (h[1:] > 0) & (h[:-1] != h[1:])
    idx = np.where(valid)[0] + 1
    p[idx] = np.log(e[:-1][valid] / e[1:][valid]) / np.log(h[:-1][valid] / h[1:][valid])
    conv["orden_observado"] = p
conv["reduccion_error_factor"] = np.nan
if len(conv) >= 2:
    ee = conv["error_maximo_m_s"].to_numpy(float)
    conv.loc[conv.index[1:], "reduccion_error_factor"] = ee[:-1] / ee[1:]

# ---------- Resumen físico y verificaciones ----------
rho_from_mu_nu = mu / nu
viscosity_relative_error_pct = abs(rho_from_mu_nu - rho) / rho * 100
summary_checks = []
for _, r in summary.sort_values("B_T").iterrows():
    B = float(r["B_T"])
    Ha_calc = hartmann_number(B)
    u_theory = analytic_umax(B)
    q_theory = analytic_flow_per_width(B)
    q_profile = pm.loc[np.isclose(pm["B_T"], B), "caudal_integrado_trapz_m2_s"]
    q_num = float(q_profile.iloc[0]) if len(q_profile) else float("nan")
    summary_checks.append({
        "B_T": B, "Ha_archivo": float(r["Hartmann"]), "Ha_recalculado": Ha_calc,
        "diferencia_Ha": float(r["Hartmann"] - Ha_calc),
        "u_max_archivo_m_s": float(r["u_max_m_s"]),
        "u_max_analitica_m_s": u_theory,
        "error_u_max_pct": 100*abs(float(r["u_max_m_s"])-u_theory)/max(abs(u_theory), 1e-300),
        "q_archivo_m2_s": float(r["caudal_por_ancho_m2_s"]),
        "q_analitico_m2_s": q_theory,
        "error_q_pct": 100*abs(float(r["caudal_por_ancho_m2_s"])-q_theory)/max(abs(q_theory), 1e-300),
        "q_integral_perfiles_m2_s": q_num,
        "simetria_reportada_m_s": float(r["simetria_maxima_m_s"]),
        "u_min_reportada_m_s": float(r["velocidad_minima_m_s"])
    })
sc = pd.DataFrame(summary_checks)

# Pruebas de estructura/valores
checks = []
def add_check(name, passed, detail):
    checks.append((name, bool(passed), str(detail)))
add_check("Propiedades viscosas", viscosity_relative_error_pct < 1e-8,
          f"mu/nu={rho_from_mu_nu:.12g} kg/m^3; rho={rho:.12g}; diferencia relativa={viscosity_relative_error_pct:.3g}%")
add_check("Velocidades finitas", np.isfinite(profiles[["u_numerica_m_s","u_analitica_m_s"]].to_numpy()).all(),
          "Comprueba NaN/Inf en columnas de velocidad.")
add_check("Errores absolutos consistentes", np.allclose(
    profiles["error_absoluto_m_s"].to_numpy(float),
    np.abs(profiles["u_numerica_m_s"].to_numpy(float)-profiles["u_analitica_m_s"].to_numpy(float)),
    rtol=1e-5, atol=1e-14), "Compara la columna de error con |u_numérica-u_analítica_archivo|.")
add_check("Condiciones de pared", all(
    abs(float(g.sort_values("x_m")["u_numerica_m_s"].iloc[0])) < 1e-10 and
    abs(float(g.sort_values("x_m")["u_numerica_m_s"].iloc[-1])) < 1e-10
    for _,g in profiles.groupby("B_T")), "Velocidad en extremos x=±a.")
add_check("Simetría de perfiles", bool(pm["simetria_max_m_s"].dropna().max() < 1e-10),
          f"Máxima diferencia entre puntos simétricos={pm['simetria_max_m_s'].max():.6g} m/s.")
finite_orders = conv["orden_observado"].dropna()
add_check("Convergencia aproximadamente de orden 2",
          len(finite_orders)>0 and bool(np.all((finite_orders > 1.7) & (finite_orders < 2.3))),
          "Órdenes observados: " + ", ".join(f"{v:.4f}" for v in finite_orders))
add_check("Hartmann recalculado", bool(np.allclose(sc["Ha_archivo"], sc["Ha_recalculado"], rtol=1e-8, atol=1e-12)),
          f"Máxima discrepancia |Ha_archivo-Ha_recalculado|={np.max(np.abs(sc['diferencia_Ha'])):.3g}.")

# ---------- Informe TXT ----------
lines = []
lines += [
    "AUDITORÍA REPRODUCIBLE — FLUJO DE HARTMANN 1D",
    "="*62,
    "Alcance: auditoría de archivos de salida y comparación con la solución analítica.",
    "No es validación experimental ni certificación del código fuente del solver.",
    "",
    "1. PARÁMETROS DEL MODELO",
    f"Modelo: {meta.get('modelo','no especificado')}",
    f"rho = {rho:.9g} kg/m^3",
    f"sigma = {sigma:.9g} S/m",
    f"nu = {nu:.9g} m^2/s",
    f"mu = {mu:.9g} Pa s",
    f"a = {a:.9g} m",
    f"G = {G:.9g} Pa/m",
    f"Campos en perfiles: {', '.join(f'{b:g}' for b in fields)} T",
    f"Declaración de datos experimentales: {meta.get('datos_experimentales', 'no indicado')}",
    f"Advertencia de metadatos: {meta.get('advertencia', 'ninguna')}",
    "",
    "2. ECUACIONES DE REFERENCIA",
    "Ha = |B| a sqrt(sigma/mu)",
    "mu u'' - sigma B^2 u = -G",
    "u(x) = G/(sigma B^2) [1 - cosh(Ha x/a)/cosh(Ha)], para B != 0",
    "u(x) = G(a^2-x^2)/(2 mu), para B = 0",
    "q = integral[-a,a] u(x) dx",
    "",
    "3. PRUEBAS AUTOMÁTICAS"
]
for name, passed, detail in checks:
    lines.append(f"[{'OK' if passed else 'REVISAR'}] {name}: {detail}")
lines += ["", "4. MÉTRICAS POR PERFIL", pm.to_string(index=False, float_format=lambda x: f"{x:.8g}"),
          "", "5. CONVERGENCIA", conv.to_string(index=False, float_format=lambda x: f"{x:.8g}"),
          "", "6. RESUMEN FÍSICO COMPARADO CON TEORÍA",
          sc.to_string(index=False, float_format=lambda x: f"{x:.8g}"),
          "", "7. INTERPRETACIÓN Y LIMITACIONES",
          "- Un error pequeño frente a la solución analítica demuestra consistencia de la salida con esa referencia, no exactitud experimental.",
          "- El orden observado se estima a partir de errores reportados en mallas sucesivas; no identifica por sí solo el esquema de discretización.",
          "- La simetría y las condiciones de pared son pruebas necesarias, pero no suficientes para validar la implementación.",
          "- La ley de Ohm vectorial es J = sigma(E + u x B); el signo de la fuerza de Lorentz depende de la orientación de los ejes y debe verificarse en el código del solver.",
          "- El modelo supone fluido newtoniano, propiedades constantes, campo uniforme, flujo estacionario y geometría idealizada.",
          "- No hay datos experimentales declarados en los metadatos. No se afirma validación experimental.",
          "", "8. VEREDICTO",
          "Los archivos permiten auditar la consistencia numérica y física de las salidas con la solución analítica. ",
          "Para una auditoría de implementación, también se necesita el código que generó los CSV, especialmente el signo del término electromagnético, ",
          "la discretización, el solver y el cálculo del caudal."]
report_txt = "\n".join(lines)

# ---------- Informe LaTeX ----------
def latex_escape(s):
    s = str(s)
    for old, new in [(r'\\',r'\\textbackslash{}'), ('&',r'\\&'), ('%',r'\\%'), ('$',r'\\$'),
                     ('#',r'\\#'), ('_',r'\\_'), ('{',r'\\{'), ('}',r'\\}'),
                     ('~',r'\\textasciitilde{}'), ('^',r'\\textasciicircum{}')]:
        s = s.replace(old, new)
    return s

tex = r"""\documentclass[11pt]{article}
\usepackage[spanish]{babel}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{geometry}
\usepackage{amsmath}
\usepackage{longtable}
\usepackage{booktabs}
\usepackage{listings}
\geometry{margin=2.2cm}
\title{Auditoría reproducible del flujo de Hartmann 1D}
\author{Informe generado automáticamente desde los archivos CSV y JSON}
\date{\today}
\begin{document}
\maketitle
\section*{Alcance}
Auditoría de archivos de salida y comparación con la solución analítica. Este informe no constituye validación experimental ni certificación del código fuente del solver.
\section{Parámetros}
"""
tex += "\\begin{itemize}\n"
for k, v in [
    ("Modelo", meta.get("modelo","no especificado")),
    ("Densidad, rho (kg/m$^3$)", f"{rho:.9g}"),
    ("Conductividad, sigma (S/m)", f"{sigma:.9g}"),
    ("Viscosidad cinemática, nu (m$^2$/s)", f"{nu:.9g}"),
    ("Viscosidad dinámica, mu (Pa s)", f"{mu:.9g}"),
    ("Semiespesor, a (m)", f"{a:.9g}"),
    ("Gradiente de presión, G (Pa/m)", f"{G:.9g}"),
    ("Datos experimentales", meta.get("datos_experimentales", "no indicado")),
]:
    tex += "\\item \\textbf{" + latex_escape(k) + ":} " + latex_escape(v) + "\n"
tex += r"""\end{itemize}
\section{Ecuaciones de referencia}
\[
Ha=|B|a\sqrt{\frac{\sigma}{\mu}},\qquad
\mu\frac{d^2u}{dx^2}-\sigma B^2u=-G.
\]
Para $B\ne0$:
\[
u(x)=\frac{G}{\sigma B^2}\left[1-\frac{\cosh(Ha\,x/a)}{\cosh(Ha)}\right].
\]
Para $B=0$:
\[
u(x)=\frac{G}{2\mu}(a^2-x^2).
\]
\section{Pruebas automáticas}
\begin{longtable}{p{0.32\textwidth}p{0.08\textwidth}p{0.52\textwidth}}
\toprule Prueba & Estado & Detalle\\\midrule
"""
for name, passed, detail in checks:
    tex += latex_escape(name) + " & " + ("OK" if passed else "REVISAR") + " & " + latex_escape(detail) + r" \\" + "\n"
tex += r"""\bottomrule
\end{longtable}
\section{Métricas por perfil}
\begin{verbatim}
""" + pm.to_string(index=False, float_format=lambda x: f"{x:.6g}") + r"""
\end{verbatim}
\section{Convergencia}
\begin{verbatim}
""" + conv.to_string(index=False, float_format=lambda x: f"{x:.6g}") + r"""
\end{verbatim}
\section{Resumen físico frente a la teoría}
\begin{verbatim}
""" + sc.to_string(index=False, float_format=lambda x: f"{x:.6g}") + r"""
\end{verbatim}
\section{Interpretación y limitaciones}
\begin{itemize}
\item Un error pequeño frente a la solución analítica demuestra consistencia con esa referencia, no exactitud experimental.
\item El orden observado no identifica por sí solo el esquema de discretización.
\item La simetría y las condiciones de pared son pruebas necesarias, pero no suficientes para validar la implementación.
\item La ley vectorial de Ohm es $\mathbf{J}=\sigma(\mathbf{E}+\mathbf{u}\times\mathbf{B})$. El signo de la fuerza de Lorentz debe verificarse con la orientación de ejes y el código.
\item No hay datos experimentales declarados en los metadatos. No se afirma validación experimental.
\end{itemize}
\section{Veredicto}
Los archivos permiten auditar la consistencia numérica y física de las salidas con la solución analítica. Para auditar la implementación, se necesita también el código que generó los CSV, especialmente el signo del término electromagnético, la discretización, el solver y el cálculo del caudal.
\end{document}
"""

with open("informe_auditoria.txt", "w", encoding="utf-8") as f:
    f.write(report_txt)
with open("informe_auditoria.tex", "w", encoding="utf-8") as f:
    f.write(tex)
# Exportar también tablas limpias de métricas para reproducibilidad
pm.to_csv("metricas_perfiles.csv", index=False)
conv.to_csv("metricas_convergencia.csv", index=False)
sc.to_csv("comparacion_teoria_resumen.csv", index=False)

with zipfile.ZipFile("auditoria_hartmann_resultados.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for fn in ["informe_auditoria.txt", "informe_auditoria.tex",
               "metricas_perfiles.csv", "metricas_convergencia.csv",
               "comparacion_teoria_resumen.csv"]:
        z.write(fn)

print("\nAuditoría terminada. Pruebas:")
for name, passed, detail in checks:
    print(("OK" if passed else "REVISAR"), "-", name, ":", detail)
print("\nDescargando ZIP con informe TXT, fuente LaTeX y tablas calculadas...")
files.download("auditoria_hartmann_resultados.zip")

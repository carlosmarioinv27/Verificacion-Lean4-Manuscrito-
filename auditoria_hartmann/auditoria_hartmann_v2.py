# AUDITORÍA REPRODUCIBLE DEL FLUJO DE HARTMANN 1D — v2
# Google Colab: pega esta celda completa y ejecútala (también funciona fuera de Colab:
#   HARTMANN_DIR=<carpeta con los 4 archivos> python auditoria_hartmann_v2.py).
# Sube perfiles.csv, convergencia.csv, metadatos.json y resumen.csv cuando se solicite.
# Genera informe_auditoria.txt, informe_auditoria.tex, tablas CSV, checks.json y un ZIP.
#
# Cambios respecto a v1 (ver INFORME_AUDITORIA_SCRIPT.md): convergencia agrupada por B_T,
# cierre eléctrico explícito (E=0 / paredes aislantes), referencia analítica sin cancelación,
# pruebas con umbral (v1 no rechazaba un error del 5 %), LaTeX compilable, veredicto condicionado.

import hashlib, io, json, math, os, platform, re, sys, zipfile
from datetime import datetime, timezone
import numpy as np
import pandas as pd

try:
    from google.colab import files as _colab_files
except ImportError:
    _colab_files = None

VERSION = "2.0"
trapz = getattr(np, "trapezoid", None) or np.trapz   # NumPy>=2 renombró trapz -> trapezoid

# ---------- Tolerancias (sobrescribibles con meta["tolerancias"]; quedan registradas en el informe) ----------
TOL = dict(
    prop_rel=1e-6,        # |mu/nu - rho|/rho
    ha_rel=1e-8,          # Ha del archivo vs recalculado
    ref_rel=1e-6,         # u_analitica del archivo vs recalculada (relativo a u_max)
    arch_rel=1e-8,        # coherencia resumen <-> perfiles (relativo a u_max)
    q_quad_rel=1e-3,      # caudal del archivo vs trapecio sobre los perfiles (regla de cuadratura desconocida)
    gross_pct=1.0,        # error relativo máximo aceptable frente a la referencia (%), prueba de error GRUESO
    wall_rel=1e-10,       # |u(±a)| / u_max
    sym_rel=1e-10,        # asimetría / u_max
    neg_rel=1e-12,        # tolerancia de positividad y monotonía / u_max
    grid_rel=1e-6,        # extremos y uniformidad de la malla (precisión típica de un CSV)
    order_lo=1.8, order_hi=2.2,   # banda del orden observado (solo pares en régimen asintótico)
    ha_dx_asint=0.5,      # régimen asintótico: Ha*dx_grueso/a <= este valor
    noise_floor_rel=1e-12,  # errores por debajo de esto * u_max son ruido de redondeo (orden indefinido)
    disc_rel=1e-8,        # coincidencia con la solución discreta exacta FD-3 puntos (INFO)
    sep_factor=100.0,     # el discriminador de cierre exige separación > sep_factor * error
)

# ---------- Carga de archivos ----------
required = {"perfiles.csv", "convergencia.csv", "metadatos.json", "resumen.csv"}


def _norm(name):                         # Colab renombra re-subidas como "perfiles (1).csv"
    return re.sub(r" \(\d+\)(?=\.[^.]+$)", "", name)


if _colab_files is not None:
    print("Sube los cuatro archivos originales: perfiles.csv, convergencia.csv, metadatos.json y resumen.csv")
    _raw = _colab_files.upload()
else:
    _d = os.environ.get("HARTMANN_DIR", ".")
    _raw = {fn: open(os.path.join(_d, fn), "rb").read() for fn in os.listdir(_d) if _norm(fn) in required}
uploaded = {_norm(k): v for k, v in _raw.items()}
missing = required - set(uploaded)
if missing:
    raise ValueError("Faltan archivos requeridos: " + ", ".join(sorted(missing)))

sha256 = {k: hashlib.sha256(uploaded[k]).hexdigest() for k in sorted(required)}
profiles = pd.read_csv(io.BytesIO(uploaded["perfiles.csv"]))
conv_in = pd.read_csv(io.BytesIO(uploaded["convergencia.csv"]))
summary = pd.read_csv(io.BytesIO(uploaded["resumen.csv"]))
meta = json.loads(uploaded["metadatos.json"].decode("utf-8"))
TOL.update(meta.get("tolerancias", {}))

required_profiles = {"B_T", "x_m", "u_numerica_m_s", "u_analitica_m_s", "error_absoluto_m_s"}
required_conv = {"B_T", "Nx", "dx_m", "error_maximo_m_s"}
required_summary = {"B_T", "Hartmann", "Nx", "u_max_m_s", "caudal_por_ancho_m2_s",
                    "error_maximo_m_s", "simetria_maxima_m_s", "velocidad_minima_m_s"}
for label, df, cols in [("perfiles.csv", profiles, required_profiles),
                        ("convergencia.csv", conv_in, required_conv),
                        ("resumen.csv", summary, required_summary)]:
    miss = cols - set(df.columns)
    if miss:
        raise ValueError(f"{label}: faltan columnas {sorted(miss)}")

for k in ("rho_kg_m3", "sigma_S_m", "nu_m2_s", "mu_Pa_s", "a_m", "G_Pa_m"):
    if k not in meta:
        raise ValueError(f"metadatos.json: falta la clave '{k}'")
rho, sigma, nu, mu = (float(meta[k]) for k in ("rho_kg_m3", "sigma_S_m", "nu_m2_s", "mu_Pa_s"))
a, G = float(meta["a_m"]), float(meta["G_Pa_m"])
sG = 1.0 if G >= 0 else -1.0

# Cierre eléctrico: el único dato físico que los CSV no pueden revelar y que cambia el caudal en un factor ~Ha.
_CL = {"e0": "E0", "e=0": "E0", "cortocircuito": "E0", "conductoras": "E0",
       "aislante": "aislante", "aislantes": "aislante", "insulating": "aislante", "i=0": "aislante"}
closure_declared = _CL.get(str(meta.get("cierre_electrico", "")).strip().lower())
closure = closure_declared or "E0"
CLOSURE_NAME = {"E0": "E = 0 (paredes perfectamente conductoras / cortocircuito)",
                "aislante": "corriente neta nula (paredes aislantes)"}


# ---------- Modelo analítico (forma factorizada: sin overflow ni cancelación) ----------
def hartmann_number(B):
    return abs(B) * a * math.sqrt(sigma / mu)


def _em(y):                              # 1 - exp(-y), exacta para y pequeño
    return -np.expm1(-y)


def analytic_velocity(x, B, cl=None):
    """E0:       mu u'' - sigma B^2 u        = -G  ->  u = G/(sigma B^2) [1 - cosh(Ha x/a)/cosh(Ha)]
       aislante: mu u'' - sigma B^2 (u - <u>) = -G  ->  u = G Ha/(sigma B^2) [cosh(Ha) - cosh(Ha x/a)]/sinh(Ha)
       Identidad: cosh(Ha) - cosh(Ha xi) = 2 sinh(A) sinh(C), A = Ha(1+xi)/2, C = Ha(1-xi)/2."""
    cl = cl or closure
    x = np.asarray(x, dtype=float)
    Ha = hartmann_number(B)
    if Ha < 1e-12:                       # límite de Poiseuille (truncamiento O(Ha^2) < 1e-24)
        return G * (a * a - x * x) / (2.0 * mu)
    xi = x / a
    num = _em(Ha * (1 + xi)) * _em(Ha * (1 - xi))
    if cl == "E0":
        return G / (sigma * B * B) * num / (1.0 + math.exp(-2.0 * Ha))
    return G * Ha / (sigma * B * B) * num / _em(2.0 * Ha)


def analytic_umax(B, cl=None):
    return float(analytic_velocity(np.array([0.0]), B, cl)[0])


def analytic_flow_per_width(B, cl=None):
    """q = integral_{-a}^{a} u dx.  E0: 2aG/(sigma B^2) (1 - tanh Ha/Ha);  aislante: 2aG/(sigma B^2) (Ha coth Ha - 1)."""
    cl = cl or closure
    Ha = hartmann_number(B)
    if Ha < 1e-12:
        return 2.0 * G * a**3 / (3.0 * mu)
    if Ha < 0.05:                        # series: evitan la cancelación de 1 - tanh(Ha)/Ha
        h2 = Ha * Ha
        if cl == "E0":
            s = h2 * (1/3 + h2 * (-2/15 + h2 * (17/315 + h2 * (-62/2835 + h2 * 1382/155925))))
        else:
            s = h2 * (1/3 + h2 * (-1/45 + h2 * (2/945 + h2 * (-1/4725 + h2 * 2/93555))))
    else:
        s = 1.0 - math.tanh(Ha) / Ha if cl == "E0" else Ha / math.tanh(Ha) - 1.0
    return G / (sigma * B**2) * 2.0 * a * s


def discrete_fd3_E0(x, B):
    """Solución EXACTA del esquema de diferencias finitas centradas de 3 puntos (malla uniforme, nodos en ±a):
       u_i = G/(sigma B^2) [1 - cosh(lam x_i)/cosh(lam a)],  lam = (2/h) asinh(h k/2),  k = Ha/a."""
    h = float(np.mean(np.diff(x)))
    k = hartmann_number(B) / a
    lam = (2.0 / h) * math.asinh(h * k / 2.0)
    if lam * a < 1e-12:
        return G * (a * a - x * x) / (2.0 * mu)
    return G / (sigma * B * B) * _em(lam * (a + x)) * _em(lam * (a - x)) / (1.0 + math.exp(-2.0 * lam * a))


# ---------- Métricas por perfil ----------
checks = []                              # (id, nombre, estado, detalle); estado ∈ OK / REVISAR / AVISO / INFO / N/E


def add_check(cid, name, status, detail):
    checks.append((cid, name, status, str(detail)))


def ok_or(passed, detail):
    return ("OK" if passed else "REVISAR"), detail


pm_rows, prof_flags = [], {}
for B, group in profiles.groupby("B_T", sort=True):
    B = float(B)
    g = group.sort_values("x_m")
    x = g["x_m"].to_numpy(float)
    un = g["u_numerica_m_s"].to_numpy(float)
    ua_file = g["u_analitica_m_s"].to_numpy(float)
    err_col = g["error_absoluto_m_s"].to_numpy(float)
    Ha = hartmann_number(B)
    ua = analytic_velocity(x, B)
    ua_E0, ua_AI = analytic_velocity(x, B, "E0"), analytic_velocity(x, B, "aislante")
    us = max(float(np.max(np.abs(ua))), np.finfo(float).tiny)          # escala de velocidad
    dxs = np.diff(x)
    h = float(np.mean(dxs)) if len(dxs) else float("nan")
    uniform = bool(len(dxs) and np.max(np.abs(dxs - h)) <= TOL["grid_rel"] * abs(h))
    walls_ok = bool(abs(x[0] + a) <= TOL["grid_rel"] * a and abs(x[-1] - a) <= TOL["grid_rel"] * a)
    symmetric_grid = bool(np.allclose(x, -x[::-1], rtol=0, atol=TOL["grid_rel"] * a))
    sym = float(np.max(np.abs(un - un[::-1]))) if symmetric_grid else float("nan")
    right, left = un[x >= 0], un[x <= 0]
    mono_viol = max(float(np.max(np.diff(sG * right))) if len(right) > 1 else 0.0,
                    float(np.max(-np.diff(sG * left))) if len(left) > 1 else 0.0)
    e_sel = float(np.max(np.abs(un - ua)))
    e_E0, e_AI = float(np.max(np.abs(un - ua_E0))), float(np.max(np.abs(un - ua_AI)))
    sep = float(np.max(np.abs(ua_E0 - ua_AI))) / us                    # separación relativa entre cierres
    u_disc = disc_rel = float("nan")
    if closure == "E0" and uniform and walls_ok and Ha > 0:
        u_disc = discrete_fd3_E0(x, B)
        disc_rel = float(np.max(np.abs(un - u_disc))) / us
    pm_rows.append({
        "B_T": B, "Ha": Ha, "n_puntos": int(len(g)),
        "h_m": h, "Ha_h_sobre_a": Ha * h / a if h == h else float("nan"),
        "malla_uniforme": uniform, "extremos_en_pm_a": walls_ok,
        "error_max_vs_analitica_archivo_m_s": float(np.max(np.abs(un - ua_file))),
        "error_max_vs_analitica_recalculada_m_s": e_sel,
        "error_relativo_max_pct": 100.0 * e_sel / us,
        "dif_analitica_archivo_vs_recalc_rel": float(np.max(np.abs(ua_file - ua))) / us,
        "error_max_columna_reportada_m_s": float(np.max(err_col)),
        "dif_columna_error_vs_def": float(np.max(np.abs(err_col - np.abs(un - ua_file)))),
        "u_pared_izq_rel": abs(un[0]) / us, "u_pared_der_rel": abs(un[-1]) / us,
        "simetria_max_m_s": sym, "violacion_monotonia_m_s": mono_viol,
        "u_min_m_s": float(np.min(un)), "u_max_m_s": float(np.max(un)),
        "u_max_analitica_m_s": float(np.max(ua)),
        "caudal_integrado_trapz_m2_s": float(trapz(un, x)),
        "error_vs_E0_m_s": e_E0, "error_vs_aislante_m_s": e_AI, "separacion_cierres_rel": sep,
        "dif_vs_FD3_exacta_rel": disc_rel, "u_escala_m_s": us,
    })
pm = pd.DataFrame(pm_rows)

# ---------- Convergencia (agrupada por B_T; v1 mezclaba campos distintos) ----------
conv_rows = []
for B, grp in conv_in.groupby("B_T", sort=True):
    B = float(B)
    cg = grp.sort_values("Nx").reset_index(drop=True)
    Ha = hartmann_number(B)
    us = max(abs(analytic_umax(B)), np.finfo(float).tiny)
    e, hh = cg["error_maximo_m_s"].to_numpy(float), cg["dx_m"].to_numpy(float)
    cells = []
    for Nx, dx in zip(cg["Nx"], cg["dx_m"]):
        cells.append(Nx if abs(dx * Nx - 2 * a) <= TOL["grid_rel"] * 2 * a
                     else (Nx - 1 if abs(dx * (Nx - 1) - 2 * a) <= TOL["grid_rel"] * 2 * a else np.nan))
    for i in range(len(cg)):
        noise = bool(e[i] < TOL["noise_floor_rel"] * us)
        row = dict(B_T=B, Ha=Ha, Nx=int(cg.loc[i, "Nx"]), dx_m=hh[i], error_maximo_m_s=e[i],
                   celdas=cells[i], Ha_dx_sobre_a=Ha * hh[i] / a, ruido_redondeo=noise,
                   orden_observado=np.nan, reduccion_error_factor=np.nan, asintotico=False, error_predicho_FD3=np.nan)
        if i > 0:
            row["reduccion_error_factor"] = e[i - 1] / e[i] if e[i] > 0 else np.nan
            if (e[i] > 0 and e[i - 1] > 0 and hh[i] > 0 and hh[i - 1] > hh[i] and not noise
                    and not conv_rows[-1]["ruido_redondeo"]):
                row["orden_observado"] = math.log(e[i - 1] / e[i]) / math.log(hh[i - 1] / hh[i])
                row["asintotico"] = bool(Ha * hh[i - 1] / a <= TOL["ha_dx_asint"])
        if Ha > 0 and cells[i] == cells[i] and closure == "E0":     # predicción exacta del error de un FD-3 uniforme
            xg = np.linspace(-a, a, int(cells[i]) + 1)
            row["error_predicho_FD3"] = float(np.max(np.abs(discrete_fd3_E0(xg, B) - analytic_velocity(xg, B, "E0"))))
        conv_rows.append(row)
if not conv_rows:
    raise ValueError("convergencia.csv no contiene filas")
conv = pd.DataFrame(conv_rows)

# ---------- Resumen vs teoría y vs perfiles ----------
sc_rows = []
for _, r in summary.sort_values("B_T").iterrows():
    B = float(r["B_T"])
    Ha_calc = hartmann_number(B)
    u_th, q_th = analytic_umax(B), analytic_flow_per_width(B)
    j = int(np.argmin(np.abs(pm["B_T"].to_numpy() - B))) if len(pm) else -1
    match = j >= 0 and abs(pm["B_T"].iloc[j] - B) <= 1e-9 * max(1.0, abs(B))
    p = pm.iloc[j] if match else None
    us = max(abs(u_th), np.finfo(float).tiny)
    sc_rows.append({
        "B_T": B, "Ha_archivo": float(r["Hartmann"]), "Ha_recalculado": Ha_calc,
        "dif_Ha_rel": abs(float(r["Hartmann"]) - Ha_calc) / max(Ha_calc, 1e-300) if Ha_calc > 0 else abs(float(r["Hartmann"])),
        "u_max_archivo_m_s": float(r["u_max_m_s"]), "u_max_analitica_m_s": u_th,
        "error_u_max_pct": 100 * abs(float(r["u_max_m_s"]) - u_th) / us,
        "q_archivo_m2_s": float(r["caudal_por_ancho_m2_s"]), "q_analitico_m2_s": q_th,
        "error_q_pct": 100 * abs(float(r["caudal_por_ancho_m2_s"]) - q_th) / max(abs(q_th), 1e-300),
        "perfil_encontrado": bool(match),
        "dif_umax_vs_perfil_rel": abs(float(r["u_max_m_s"]) - p["u_max_m_s"]) / us if match else np.nan,
        "dif_q_vs_trapz_rel": abs(float(r["caudal_por_ancho_m2_s"]) - p["caudal_integrado_trapz_m2_s"]) / max(abs(q_th), 1e-300) if match else np.nan,
        "dif_simetria_rel": abs(float(r["simetria_maxima_m_s"]) - p["simetria_max_m_s"]) / us if match and p["simetria_max_m_s"] == p["simetria_max_m_s"] else np.nan,
        "dif_umin_rel": abs(float(r["velocidad_minima_m_s"]) - p["u_min_m_s"]) / us if match else np.nan,
        "dif_error_max_rel": abs(float(r["error_maximo_m_s"]) - p["error_max_vs_analitica_archivo_m_s"]) / us if match else np.nan,
        "Nx_archivo": int(r["Nx"]), "n_puntos_perfil": int(p["n_puntos"]) if match else np.nan,
    })
sc = pd.DataFrame(sc_rows)


def _worst(df, col, fn=np.nanmax):
    v = df[col].to_numpy(float)
    return float(fn(v)) if np.isfinite(v).any() else float("nan")


def _offenders(df, col, thr, key="B_T"):
    v = df[col].to_numpy(float)
    bad = df.loc[np.isfinite(v) & (v > thr), key]
    return ", ".join(f"{b:.4g}" for b in bad)


# ---------- Pruebas ----------
rho_from_mu_nu = mu / nu
dprop = abs(rho_from_mu_nu - rho) / rho
add_check("P01", "Propiedades viscosas", *ok_or(dprop <= TOL["prop_rel"],
          f"mu/nu={rho_from_mu_nu:.12g} kg/m^3; rho={rho:.12g}; dif. relativa={dprop:.3g} (tol {TOL['prop_rel']:g})"))
add_check("P02", "Velocidades finitas", *ok_or(bool(np.isfinite(profiles[["u_numerica_m_s", "u_analitica_m_s"]].to_numpy()).all()),
          "Sin NaN/Inf en columnas de velocidad."))
bad = pm.loc[~(pm["extremos_en_pm_a"]), "B_T"]
add_check("P03", "Malla cubre [-a, +a]", *ok_or(len(bad) == 0,
          "Extremos en x=±a" if len(bad) == 0 else "Extremos de malla distintos de ±a para B=" + ", ".join(f"{b:.4g}" for b in bad)
          + " (la prueba de paredes de v1 no lo detectaba)"))
nu_ = pm.loc[~pm["malla_uniforme"], "B_T"]
add_check("P04", "Malla uniforme", "OK" if len(nu_) == 0 else "INFO",
          "Malla uniforme" if len(nu_) == 0 else "Malla no uniforme en B=" + ", ".join(f"{b:.4g}" for b in nu_)
          + "; se omite la comparación con la solución discreta exacta.")
wall = np.maximum(pm["u_pared_izq_rel"], pm["u_pared_der_rel"])
add_check("P05", "Condiciones de pared u(±a)=0", *ok_or(bool((wall <= TOL["wall_rel"]).all()),
          f"max |u(±a)|/u_max = {wall.max():.3g} (tol {TOL['wall_rel']:g})"))
sym_v = pm["simetria_max_m_s"].to_numpy(float) / pm["u_escala_m_s"].to_numpy(float)
if np.isfinite(sym_v).any():
    add_check("P06", "Simetría de perfiles", *ok_or(bool(np.nanmax(sym_v) <= TOL["sym_rel"]),
              f"max |u(x)-u(-x)|/u_max = {np.nanmax(sym_v):.3g} (tol {TOL['sym_rel']:g})"
              + ("" if np.isfinite(sym_v).all() else "; algún perfil con malla no simétrica: no evaluado")))
else:
    add_check("P06", "Simetría de perfiles", "N/E", "Ninguna malla es simétrica respecto a x=0.")
neg = -pm["u_min_m_s"].to_numpy(float) * sG / pm["u_escala_m_s"].to_numpy(float)
mono = pm["violacion_monotonia_m_s"].to_numpy(float) / pm["u_escala_m_s"].to_numpy(float)
add_check("P07", "Principio del máximo (u de signo constante, unimodal)", *ok_or(
          bool((neg <= TOL["neg_rel"]).all() and (mono <= TOL["neg_rel"]).all()),
          f"max(-u_min/u_max)={max(neg.max(), 0.0):.3g}; máx. violación de monotonía/u_max={max(mono.max(), 0.0):.3g} (tol {TOL['neg_rel']:g})"))
d_ref = pm["dif_analitica_archivo_vs_recalc_rel"]
add_check("P08", "u_analitica del archivo = referencia recalculada (cierre %s)" % closure,
          *ok_or(bool((d_ref <= TOL["ref_rel"]).all()),
                 f"max |ua_archivo-ua_recalc|/u_max = {d_ref.max():.3g} (tol {TOL['ref_rel']:g})"
                 + ("" if (d_ref <= TOL["ref_rel"]).all() else "; B=" + _offenders(pm.assign(d=d_ref), "d", TOL["ref_rel"])
                    + ". v1 no comparaba estas dos columnas.")))
add_check("P09", "Columna de error consistente con |u_num-u_analitica_archivo|", *ok_or(
          bool((pm["dif_columna_error_vs_def"] <= 1e-5 * pm["error_max_columna_reportada_m_s"] + 1e-12 * pm["u_escala_m_s"]).all()),
          f"max desviación = {pm['dif_columna_error_vs_def'].max():.3g} m/s"))
add_check("P10", "Error grueso vs referencia (cota física)", *ok_or(
          bool((pm["error_relativo_max_pct"] <= TOL["gross_pct"]).all()),
          f"max error relativo = {pm['error_relativo_max_pct'].max():.4g} % (tol {TOL['gross_pct']:g} %)"
          + ("" if (pm["error_relativo_max_pct"] <= TOL["gross_pct"]).all() else "; B=" + _offenders(pm, "error_relativo_max_pct", TOL["gross_pct"]))))

# Discriminador del cierre eléctrico: ¿qué referencia reproduce mejor la salida numérica?
disc_rows = []
for _, r in pm.iterrows():
    best = "E0" if r["error_vs_E0_m_s"] <= r["error_vs_aislante_m_s"] else "aislante"
    err_best = min(r["error_vs_E0_m_s"], r["error_vs_aislante_m_s"])
    decidable = r["separacion_cierres_rel"] * r["u_escala_m_s"] > TOL["sep_factor"] * err_best
    disc_rows.append((r["B_T"], best, decidable))
dec = [d for d in disc_rows if d[2]]
if not dec:
    add_check("P11", "Cierre eléctrico: modelo más cercano a la salida", "N/E",
              "Los dos cierres son indistinguibles con estos datos (Ha pequeño o error numérico grande).")
else:
    mism = [f"B={b:.4g}→{best}" for b, best, _ in dec if best != closure]
    add_check("P11", "Cierre eléctrico: modelo más cercano a la salida", *ok_or(len(mism) == 0,
              f"Cierre usado como referencia: {closure}. Perfiles discriminables: {len(dec)}/{len(disc_rows)}."
              + ("" if not mism else " La salida numérica se parece más a otro cierre en: " + "; ".join(mism))))
add_check("P12", "Cierre eléctrico declarado en metadatos", "OK" if closure_declared else "AVISO",
          f"cierre_electrico = '{meta.get('cierre_electrico')}' -> {CLOSURE_NAME[closure]}" if closure_declared else
          "No hay clave 'cierre_electrico' en metadatos.json: se asume E=0. Con paredes aislantes el caudal es ~Ha veces mayor.")

add_check("P13", "Hartmann recalculado", *ok_or(bool((sc["dif_Ha_rel"] <= TOL["ha_rel"]).all()),
          f"max dif. relativa Ha = {sc['dif_Ha_rel'].max():.3g} (tol {TOL['ha_rel']:g})"))
nf = sc.loc[~sc["perfil_encontrado"], "B_T"]
add_check("P14", "Cada fila de resumen.csv tiene perfil en perfiles.csv", *ok_or(len(nf) == 0,
          "Todas emparejadas" if len(nf) == 0 else "Sin perfil para B=" + ", ".join(f"{b:.4g}" for b in nf)))
cons = {c: _worst(sc, c) for c in ("dif_umax_vs_perfil_rel", "dif_simetria_rel", "dif_umin_rel", "dif_error_max_rel")}
add_check("P15", "resumen.csv coherente con perfiles.csv (u_max, simetría, u_min, error máx.)", *ok_or(
          all((v != v) or v <= TOL["arch_rel"] for v in cons.values()),
          "; ".join(f"{k}={v:.3g}" for k, v in cons.items()) + f" (tol {TOL['arch_rel']:g})"))
dq = _worst(sc, "dif_q_vs_trapz_rel")
add_check("P16", "Caudal del resumen = integral de los perfiles (cuadratura)", *ok_or(
          (dq != dq) or dq <= TOL["q_quad_rel"], f"max dif. relativa = {dq:.3g} (tol {TOL['q_quad_rel']:g})"))
add_check("P17", "u_max y caudal del resumen vs teoría (cota física)", *ok_or(
          bool((sc["error_u_max_pct"] <= TOL["gross_pct"]).all() and (sc["error_q_pct"] <= TOL["gross_pct"]).all()),
          f"max error u_max = {sc['error_u_max_pct'].max():.4g} %; max error q = {sc['error_q_pct'].max():.4g} % (tol {TOL['gross_pct']:g} %)"))
nn = sc[(sc["perfil_encontrado"]) & (sc["n_puntos_perfil"] != sc["Nx_archivo"] + 1)]
add_check("P18", "Nx del resumen = n_puntos - 1", "OK" if len(nn) == 0 else "AVISO",
          "Coherente (Nx celdas, Nx+1 nodos)" if len(nn) == 0 else "Nx != n_puntos-1 en B=" + ", ".join(f"{b:.4g}" for b in nn["B_T"])
          + " (¿malla centrada en celdas o convención distinta?)")

# Convergencia
bad_cells = conv[conv["celdas"].isna()]
add_check("P19", "dx_m coherente con Nx (dx*Nx = 2a)", "OK" if bad_cells.empty else "AVISO",
          "dx*Nx=2a (o dx*(Nx-1)=2a) en todas las filas" if bad_cells.empty else
          f"{len(bad_cells)} filas con dx*Nx != 2a: convención de malla no reconocida")
pos = conv[(conv["Ha"] > 0) & conv["asintotico"] & conv["orden_observado"].notna()]
if pos.empty:
    add_check("P20", "Convergencia de orden ~2 (régimen asintótico, B>0)", "N/E",
              f"Ningún par de mallas con Ha*dx/a <= {TOL['ha_dx_asint']} y error sobre el piso de redondeo.")
else:
    out = pos[(pos["orden_observado"] < TOL["order_lo"]) | (pos["orden_observado"] > TOL["order_hi"])]
    add_check("P20", "Convergencia de orden ~2 (régimen asintótico, B>0)", *ok_or(out.empty,
              f"{len(pos)} pares evaluados; órdenes en [{pos['orden_observado'].min():.4f}, {pos['orden_observado'].max():.4f}] "
              f"(banda [{TOL['order_lo']}, {TOL['order_hi']}])"
              + ("" if out.empty else "; fuera de banda: " + "; ".join(f"B={r.B_T:.4g},Nx={r.Nx}: {r.orden_observado:.3f}" for r in out.itertuples()))))
pre = conv[(conv["Ha"] > 0) & (~conv["asintotico"]) & conv["orden_observado"].notna()]
if not pre.empty:
    add_check("P21", "Pares en régimen pre-asintótico (informativo)", "INFO",
              f"{len(pre)} pares con Ha*dx/a > {TOL['ha_dx_asint']} no se usan en P20 (el orden observado ahí no es 2 aunque el esquema lo sea).")
b0 = conv[(conv["Ha"] == 0)]
if not b0.empty:
    add_check("P22", "B=0: Poiseuille", "INFO", f"Error máx. {b0['error_maximo_m_s'].max():.3g} m/s: un esquema de 3 puntos es exacto para una parábola "
              "(u''''=0), el error es redondeo y el orden de convergencia no está definido. Excluido de P20.")
under = pm.loc[pm["Ha_h_sobre_a"] > 1.0, "B_T"]
add_check("P23", "Resolución de la capa de Hartmann (Ha*h/a <= 1)", "OK" if len(under) == 0 else "AVISO",
          f"max Ha*h/a = {pm['Ha_h_sobre_a'].max():.3g}" if len(under) == 0 else
          "Capa de Hartmann (espesor a/Ha) con menos de una celda en B=" + ", ".join(f"{b:.4g}" for b in under))
# Reproducción de caja negra del esquema FD-3 (solo INFO: el esquema es una hipótesis)
dd = pm["dif_vs_FD3_exacta_rel"].to_numpy(float)
if closure != "E0":
    add_check("P24", "Reproducción exacta del esquema FD de 3 puntos", "N/E", "Solo implementado para el cierre E0.")
elif np.isfinite(dd).any():
    st = "OK" if np.nanmax(dd) <= TOL["disc_rel"] else "INFO"
    add_check("P24", "Reproducción exacta del esquema FD de 3 puntos", st,
              f"max |u_num - u_FD3_exacta|/u_max = {np.nanmax(dd):.3g} (umbral {TOL['disc_rel']:g}). "
              + ("La salida coincide con la solución discreta cerrada de un FD centrado de 3 puntos: esquema, condiciones de contorno y unidades reproducidos."
                 if st == "OK" else "No coincide: otro esquema (volúmenes finitos, orden superior…) o tolerancia de un solver iterativo; no implica error."))
else:
    add_check("P24", "Reproducción exacta del esquema FD de 3 puntos", "N/E", "Requiere malla uniforme con nodos en ±a y Ha>0.")
cp = conv[conv["error_predicho_FD3"].notna() & (conv["Ha"] > 0) & ~conv["ruido_redondeo"]]
if not cp.empty:
    ratio = (cp["error_maximo_m_s"] / cp["error_predicho_FD3"]).to_numpy(float)
    add_check("P25", "Errores de convergencia vs error predicho por FD-3 exacto", "OK" if np.all(np.abs(ratio - 1) < 1e-3) else "INFO",
              f"reportado/predicho en [{ratio.min():.6f}, {ratio.max():.6f}] sobre {len(cp)} mallas")
add_check("P26", "Datos experimentales", "INFO", f"Metadatos: {meta.get('datos_experimentales', 'no indicado')}. No se afirma validación experimental.")

n_rev = sum(c[2] == "REVISAR" for c in checks)
n_av = sum(c[2] == "AVISO" for c in checks)
n_ne = sum(c[2] == "N/E" for c in checks)

# ---------- Informe TXT ----------
now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
prov = [f"Script: auditoria_hartmann_v2.py v{VERSION}; ejecución {now}",
        f"Python {platform.python_version()}, NumPy {np.__version__}, pandas {pd.__version__}"]
prov += [f"SHA-256 {k}: {v}" for k, v in sha256.items()]
prov.append("Tolerancias: " + ", ".join(f"{k}={v:g}" for k, v in TOL.items()))

if n_rev:
    verdict = [f"NO CONCLUYENTE / RECHAZADO: {n_rev} prueba(s) en REVISAR ("
               + ", ".join(c[0] for c in checks if c[2] == "REVISAR") + "). No se debe citar la salida como verificada hasta resolverlas."]
else:
    verdict = [f"CONSISTENTE con la referencia analítica ({CLOSURE_NAME[closure]}) dentro de las tolerancias declaradas; 0 pruebas en REVISAR."]
    if n_av or n_ne:
        verdict.append(f"Reservas: {n_av} AVISO(s) y {n_ne} prueba(s) no evaluables (ver sección 3).")
    verdict.append("Esto verifica consistencia numérica y de archivos, NO exactitud experimental ni el código fuente del solver.")

lines = ["AUDITORÍA REPRODUCIBLE — FLUJO DE HARTMANN 1D (v%s)" % VERSION, "=" * 62,
         "Alcance: auditoría de archivos de salida y comparación con la solución analítica.",
         "No es validación experimental ni certificación del código fuente del solver.", "",
         "0. PROCEDENCIA", *prov, "",
         "1. PARÁMETROS DEL MODELO", f"Modelo: {meta.get('modelo', 'no especificado')}",
         f"rho = {rho:.9g} kg/m^3", f"sigma = {sigma:.9g} S/m", f"nu = {nu:.9g} m^2/s", f"mu = {mu:.9g} Pa s",
         f"a = {a:.9g} m", f"G = {G:.9g} Pa/m",
         f"Campos en perfiles: {', '.join(f'{b:g}' for b in sorted(profiles['B_T'].dropna().unique()))} T",
         f"Cierre eléctrico: {CLOSURE_NAME[closure]}" + ("" if closure_declared else "  [NO DECLARADO: supuesto por defecto]"),
         f"Advertencia de metadatos: {meta.get('advertencia', 'ninguna')}", "",
         "2. ECUACIONES DE REFERENCIA",
         "Ha = |B| a sqrt(sigma/mu);  J = sigma (E + u x B);  F_z = -sigma B^2 (u - u_E)",
         "E = 0:               mu u'' - sigma B^2 u = -G,          u = G/(sigma B^2) [1 - cosh(Ha x/a)/cosh(Ha)],  q = 2aG/(sigma B^2) (1 - tanh(Ha)/Ha)",
         "I_neta = 0:          mu u'' - sigma B^2 (u - <u>) = -G,  u = G Ha/(sigma B^2) [cosh(Ha) - cosh(Ha x/a)]/sinh(Ha),  q = 2aG/(sigma B^2) (Ha coth(Ha) - 1)",
         "B = 0:               u = G (a^2 - x^2)/(2 mu),  q = 2 G a^3/(3 mu)",
         "FD 3 puntos (E=0):   u_i = G/(sigma B^2) [1 - cosh(lam x_i)/cosh(lam a)],  lam = (2/h) asinh(h Ha/(2a))", "",
         "3. PRUEBAS AUTOMÁTICAS (OK / REVISAR / AVISO / INFO / N/E = no evaluable)"]
lines += [f"[{s}] {cid} {name}: {detail}" for cid, name, s, detail in checks]
lines += ["", f"Resumen: {sum(c[2] == 'OK' for c in checks)} OK, {n_rev} REVISAR, {n_av} AVISO, {n_ne} N/E, {sum(c[2] == 'INFO' for c in checks)} INFO.", ""]

pm_cols = ["B_T", "Ha", "n_puntos", "Ha_h_sobre_a", "error_relativo_max_pct", "error_max_vs_analitica_recalculada_m_s",
           "dif_analitica_archivo_vs_recalc_rel", "simetria_max_m_s", "u_min_m_s", "u_max_m_s", "u_max_analitica_m_s",
           "caudal_integrado_trapz_m2_s", "dif_vs_FD3_exacta_rel"]
cv_cols = ["B_T", "Ha", "Nx", "dx_m", "error_maximo_m_s", "orden_observado", "reduccion_error_factor", "Ha_dx_sobre_a",
           "asintotico", "ruido_redondeo", "error_predicho_FD3"]
sc_cols = ["B_T", "Ha_archivo", "Ha_recalculado", "u_max_archivo_m_s", "u_max_analitica_m_s", "error_u_max_pct",
           "q_archivo_m2_s", "q_analitico_m2_s", "error_q_pct"]
fmt = lambda x: f"{x:.8g}"
lines += ["4. MÉTRICAS POR PERFIL", pm[pm_cols].to_string(index=False, float_format=fmt), "",
          "5. CONVERGENCIA (agrupada por B_T; orden solo informativo fuera del régimen asintótico)",
          conv[cv_cols].to_string(index=False, float_format=fmt), "",
          "6. RESUMEN FÍSICO COMPARADO CON TEORÍA", sc[sc_cols].to_string(index=False, float_format=fmt), "",
          "7. INTERPRETACIÓN Y LIMITACIONES",
          "- Un error pequeño frente a la solución analítica demuestra consistencia con esa referencia, no exactitud experimental.",
          "- El resultado depende de la hipótesis eléctrica, que los CSV no revelan: con E=0 el caudal escala como 1/B^2 y con paredes aislantes como 1/B",
          "  (cociente de caudales ≈ Ha para Ha >> 1). Declárala en metadatos.json ('cierre_electrico'); P11 comprueba cuál reproduce mejor la salida.",
          "  Paredes de conductancia finita quedan entre ambos casos y NO están cubiertas por esta referencia.",
          "- Con B uniforme y E fijo la fuerza es -sigma B^2 (u - u_E), independiente del signo de B y de la orientación de ejes. Un signo erróneo daría",
          "  soluciones oscilatorias que P10/P11 detectan; lo que sí puede estar mal sin que los CSV lo delaten es el cierre eléctrico.",
          "- El orden observado solo es interpretable en régimen asintótico (Ha*dx/a pequeño) y por encima del piso de redondeo; B=0 es exacto para FD de 3 puntos.",
          "- P24/P25 reproducen en caja negra la solución exacta de un FD de 3 puntos; si coinciden se verifican esquema, contornos y unidades, pero eso no certifica el código fuente.",
          "- Las pruebas de simetría, paredes y principio del máximo son necesarias, no suficientes.",
          "- Modelo: fluido newtoniano, propiedades constantes, campo uniforme, flujo estacionario, láminas paralelas infinitas.",
          "", "8. VEREDICTO", *verdict]
report_txt = "\n".join(lines)

# ---------- Informe LaTeX ----------
_TEX = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$', '#': r'\#', '_': r'\_', '{': r'\{', '}': r'\}',
        '~': r'\textasciitilde{}', '^': r'\textasciicircum{}',
        '≤': r'$\leq$', '≥': r'$\geq$', '≈': r'$\approx$', '→': r'$\rightarrow$', '≠': r'$\neq$', '·': r'$\cdot$',
        '±': r'$\pm$', 'σ': r'$\sigma$', 'μ': r'$\mu$', 'ξ': r'$\xi$', 'λ': r'$\lambda$', 'Δ': r'$\Delta$', '…': r'\ldots{}'}


def tex_escape(s):
    """Un solo paso carácter a carácter (v1 reemplazaba en cascada y con barras dobles, generando LaTeX inválido)."""
    return "".join(_TEX.get(c, c if ord(c) < 256 else "?") for c in str(s))


def tex_table(df, cols, heads):
    spec = "l" + "r" * (len(cols) - 1)
    out = [r"{\footnotesize\setlength{\tabcolsep}{3pt}", r"\begin{longtable}{" + spec + "}", r"\toprule",
           " & ".join(tex_escape(h) for h in heads) + r" \\ \midrule", r"\endhead"]
    for _, r in df[cols].iterrows():
        cells = []
        for c in cols:
            v = r[c]
            cells.append(tex_escape("sí" if isinstance(v, (bool, np.bool_)) and v else "no" if isinstance(v, (bool, np.bool_)) else
                                    (f"{v:.4g}" if isinstance(v, (float, np.floating)) else v)))
        out.append(" & ".join(cells) + r" \\")
    out += [r"\bottomrule", r"\end{longtable}}"]
    return "\n".join(out)


tex = [r"\documentclass[11pt]{article}", r"\usepackage[spanish]{babel}", r"\usepackage[utf8]{inputenc}",
       r"\usepackage[T1]{fontenc}", r"\usepackage{geometry}", r"\usepackage{amsmath}", r"\usepackage{longtable}",
       r"\usepackage{booktabs}", r"\geometry{margin=2.2cm}",
       r"\title{Auditor\'ia reproducible del flujo de Hartmann 1D}",
       r"\author{Informe generado autom\'aticamente desde los archivos CSV y JSON}", r"\date{\today}",
       r"\begin{document}", r"\maketitle", r"\section*{Alcance}",
       "Auditoría de archivos de salida y comparación con la solución analítica. "
       "Este informe no constituye validación experimental ni certificación del código fuente del solver.",
       r"\section{Procedencia}", r"\begin{itemize}"]
tex += [r"\item " + tex_escape(p) for p in prov[:2]]
tex += [r"\item \texttt{" + tex_escape(k) + r"}: {\scriptsize\texttt{" + v + "}}" for k, v in sha256.items()]
tex += [r"\end{itemize}", r"\section{Par\'ametros}", r"\begin{itemize}"]
for k, v in [("Modelo", meta.get("modelo", "no especificado")), (r"Densidad $\rho$ (kg/m$^3$)", f"{rho:.9g}"),
             (r"Conductividad $\sigma$ (S/m)", f"{sigma:.9g}"), (r"Viscosidad cinem\'atica $\nu$ (m$^2$/s)", f"{nu:.9g}"),
             (r"Viscosidad din\'amica $\mu$ (Pa\,s)", f"{mu:.9g}"), (r"Semiespesor $a$ (m)", f"{a:.9g}"),
             (r"Gradiente de presi\'on $G$ (Pa/m)", f"{G:.9g}"),
             (r"Cierre el\'ectrico", CLOSURE_NAME[closure] + ("" if closure_declared else " [NO DECLARADO]")),
             ("Datos experimentales", meta.get("datos_experimentales", "no indicado"))]:
    tex.append(r"\item \textbf{" + k + ":} " + tex_escape(v))        # k es LaTeX deliberado; v se escapa
tex += [r"\end{itemize}", r"\section{Ecuaciones de referencia}",
        r"\[ Ha=|B|a\sqrt{\sigma/\mu},\qquad \mathbf{J}=\sigma(\mathbf{E}+\mathbf{u}\times\mathbf{B}). \]",
        r"Con $\mathbf{E}=0$ (paredes perfectamente conductoras):",
        r"\[ \mu u''-\sigma B^2u=-G,\quad u=\frac{G}{\sigma B^2}\left[1-\frac{\cosh(Ha\,x/a)}{\cosh Ha}\right],\quad "
        r"q=\frac{2aG}{\sigma B^2}\left(1-\frac{\tanh Ha}{Ha}\right). \]",
        r"Con corriente neta nula (paredes aislantes):",
        r"\[ \mu u''-\sigma B^2(u-\langle u\rangle)=-G,\quad u=\frac{G\,Ha}{\sigma B^2}\,\frac{\cosh Ha-\cosh(Ha\,x/a)}{\sinh Ha},\quad "
        r"q=\frac{2aG}{\sigma B^2}\left(Ha\coth Ha-1\right). \]",
        r"Para $B=0$: $u=\dfrac{G}{2\mu}(a^2-x^2)$.",
        r"\section{Pruebas autom\'aticas}", r"{\footnotesize\setlength{\tabcolsep}{3pt}",
        r"\begin{longtable}{p{0.05\textwidth}p{0.27\textwidth}p{0.09\textwidth}p{0.50\textwidth}}", r"\toprule",
        r"Id & Prueba & Estado & Detalle \\ \midrule", r"\endhead"]
for cid, name, s, detail in checks:
    tex.append(" & ".join(tex_escape(t) for t in (cid, name, s, detail)) + r" \\")
tex += [r"\bottomrule", r"\end{longtable}}",
        r"\section{M\'etricas por perfil}",
        tex_table(pm, ["B_T", "Ha", "n_puntos", "error_relativo_max_pct", "simetria_max_m_s", "u_min_m_s", "u_max_m_s", "u_max_analitica_m_s"],
                  ["B (T)", "Ha", "n", "err. rel. (%)", "asim. (m/s)", "u_min", "u_max", "u_max teor."]),
        r"\section{Convergencia}",
        tex_table(conv, ["B_T", "Ha", "Nx", "dx_m", "error_maximo_m_s", "orden_observado", "Ha_dx_sobre_a", "asintotico"],
                  ["B (T)", "Ha", "Nx", "dx (m)", "error (m/s)", "orden", "Ha dx/a", "asint."]),
        r"\section{Resumen f\'isico frente a la teor\'ia}",
        tex_table(sc, ["B_T", "Ha_archivo", "u_max_archivo_m_s", "u_max_analitica_m_s", "error_u_max_pct",
                       "q_archivo_m2_s", "q_analitico_m2_s", "error_q_pct"],
                  ["B (T)", "Ha", "u_max", "u_max teor.", "err. (%)", "q", "q teor.", "err. q (%)"]),
        r"\section{Interpretaci\'on y limitaciones}", r"\begin{itemize}",
        r"\item Un error peque\~no frente a la soluci\'on anal\'itica demuestra consistencia con esa referencia, no exactitud experimental.",
        r"\item El resultado depende del cierre el\'ectrico: con $\mathbf{E}=0$ el caudal escala como $1/B^2$ y con paredes aislantes como $1/B$ "
        r"(cociente $\approx Ha$ para $Ha\gg1$). Los CSV no lo revelan; debe declararse en los metadatos.",
        r"\item Con $B$ uniforme la fuerza es $-\sigma B^2(u-u_E)$, independiente del signo de $B$; un signo err\'oneo producir\'ia soluciones oscilatorias.",
        r"\item El orden observado solo es interpretable en r\'egimen asint\'otico y sobre el piso de redondeo; para $B=0$ un esquema de 3 puntos es exacto.",
        r"\item Las pruebas de simetr\'ia, paredes y principio del m\'aximo son necesarias, no suficientes.",
        r"\end{itemize}", r"\section{Veredicto}", tex_escape(" ".join(verdict)), r"\end{document}"]
report_tex = "\n".join(tex)

# ---------- Salidas ----------
with open("informe_auditoria.txt", "w", encoding="utf-8") as f:
    f.write(report_txt)
with open("informe_auditoria.tex", "w", encoding="utf-8") as f:
    f.write(report_tex)
pm.to_csv("metricas_perfiles.csv", index=False)
conv.to_csv("metricas_convergencia.csv", index=False)
sc.to_csv("comparacion_teoria_resumen.csv", index=False)
with open("checks.json", "w", encoding="utf-8") as f:
    json.dump({"version": VERSION, "fecha_utc": now, "sha256": sha256, "tolerancias": TOL, "cierre": closure,
               "cierre_declarado": bool(closure_declared),
               "checks": [dict(id=c[0], nombre=c[1], estado=c[2], detalle=c[3]) for c in checks],
               "veredicto": verdict}, f, ensure_ascii=False, indent=1)
OUT_FILES = ["informe_auditoria.txt", "informe_auditoria.tex", "metricas_perfiles.csv", "metricas_convergencia.csv",
             "comparacion_teoria_resumen.csv", "checks.json"]
with zipfile.ZipFile("auditoria_hartmann_resultados.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for fn in OUT_FILES:
        z.write(fn)

print("\nAuditoría terminada. Pruebas:")
for cid, name, s, detail in checks:
    print(f"{s:8s} {cid} {name}: {detail}")
print("\nVEREDICTO:", *verdict, sep="\n  ")
if _colab_files is not None:
    print("\nDescargando ZIP con informe TXT, fuente LaTeX, tablas y checks.json...")
    _colab_files.download("auditoria_hartmann_resultados.zip")

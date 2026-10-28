"""Pruebas de mutación: se inyecta un fallo conocido en datos sintéticos y se comprueba si el
script original lo detecta (alguna prueba en REVISAR). Uso: mutaciones.py <script> <dir_base>"""
import io, json, math, os, re, shutil, subprocess, sys
import numpy as np
import pandas as pd

script, base = (os.path.abspath(p) for p in sys.argv[1:3])
HERE = os.path.dirname(os.path.abspath(__file__))
rho, mu, sigma, a, G = 1000.0, 2.0e-3, 1.0e6, 0.01, 10.0


def run(tag, prof=None, conv=None, summ=None, meta=None):
    d = f"{base}/mut_{tag}"
    shutil.rmtree(d, ignore_errors=True); shutil.rmtree(f"{base}/out_{tag}", ignore_errors=True)   # sin restos de otra versión
    shutil.copytree(f"{base}/datos", d)
    if prof is not None: prof.to_csv(f"{d}/perfiles.csv", index=False)
    if conv is not None: conv.to_csv(f"{d}/convergencia.csv", index=False)
    if summ is not None: summ.to_csv(f"{d}/resumen.csv", index=False)
    if meta is not None: json.dump(meta, open(f"{d}/metadatos.json", "w"))
    r = subprocess.run([sys.executable, f"{HERE}/run_original.py", script, d, f"{base}/out_{tag}"],
                       capture_output=True, text=True)
    cj = f"{base}/out_{tag}/checks.json"          # v2 escribe checks.json; v1 solo imprime "OK -"/"REVISAR -"
    if os.path.exists(cj):
        ch = json.load(open(cj))["checks"]
        lines = [f"REVISAR - {c['id']} {c['nombre']}: {c['detalle']}" for c in ch if c["estado"] == "REVISAR"]
        ntot = sum(c["estado"] in ("OK", "REVISAR") for c in ch)
        extra = [f"AVISO   - {c['id']} {c['nombre']}" for c in ch if c["estado"] == "AVISO"]
    else:
        out = [l for l in r.stdout.splitlines() if l.startswith(("OK -", "REVISAR -"))]
        lines = [l for l in out if l.startswith("REVISAR")]; ntot = len(out); extra = []
    print(f"[{tag}] pruebas en REVISAR: {len(lines)}/{ntot}"
          + ("" if r.returncode == 0 else f"  (ERROR de ejecución: {r.stderr.strip().splitlines()[-1]})"))
    for l in lines + extra:
        print("      ", l[:170])
    return r


P = pd.read_csv(f"{base}/datos/perfiles.csv")
C = pd.read_csv(f"{base}/datos/convergencia.csv")
S = pd.read_csv(f"{base}/datos/resumen.csv")

# Línea base: solver correcto. (ya sabemos que falla convergencia por el bug de agrupación)
run("base_multiB")

# C1: convergencia filtrada a un solo B>0 (sin el bug de mezcla), para aislar el resto
b1 = C.B_T.unique()[2]
C1 = C[C.B_T == b1]
run("base_unB", conv=C1)

# M1: la solución numérica está 5 % inflada (y la columna de error se recalcula coherentemente)
P2 = P.copy(); P2["u_numerica_m_s"] *= 1.05
P2["error_absoluto_m_s"] = (P2.u_numerica_m_s - P2.u_analitica_m_s).abs()
S2 = S.copy(); S2["u_max_m_s"] *= 1.05; S2["caudal_por_ancho_m2_s"] *= 1.05
run("M1_5pct", prof=P2, conv=C1, summ=S2)

# M2: dominio mal construido: la malla solo cubre ±0.9a pero u=0 en los extremos (off-by-one / escala)
P3 = P.copy()
P3["x_m"] *= 0.9
run("M2_dominio_0p9a", prof=P3, conv=C1)

# M3: el 'solver' resuelve OTRA física (paredes aislantes) y el archivo trae su misma 'analítica'
rows = []
for B, g in P.groupby("B_T"):
    x = g.x_m.to_numpy(); Ha = abs(B) * a * math.sqrt(sigma / mu)
    if Ha < 1e-5:
        u = G * (a * a - x * x) / (2 * mu)
    else:
        u = G / (sigma * B * B) * Ha * (np.cosh(Ha) - np.cosh(Ha * x / a)) / np.sinh(Ha)
    rows.append(pd.DataFrame(dict(B_T=B, x_m=x, u_numerica_m_s=u, u_analitica_m_s=u, error_absoluto_m_s=0.0)))
P4 = pd.concat(rows)
S4 = S.copy()
for i, r in S4.iterrows():
    sub = P4[np.isclose(P4.B_T, r.B_T)]
    S4.loc[i, "u_max_m_s"] = sub.u_numerica_m_s.max()
    S4.loc[i, "caudal_por_ancho_m2_s"] = np.trapezoid(sub.u_numerica_m_s, sub.x_m)
    S4.loc[i, "error_maximo_m_s"] = 0.0
run("M3_aislantes", prof=P4, conv=C1, summ=S4)

# M4: malla con número par de nodos (simétrica, sin nodo central) -> ¿falso REVISAR en simetría?
rows = []
for B, g in P.groupby("B_T"):
    Nx = 201; Ha = abs(B) * a * math.sqrt(sigma / mu)
    x = np.linspace(-a, a, Nx + 1); k = Ha / a
    u = G * (a * a - x * x) / (2 * mu) if Ha < 1e-5 else G / (sigma * B**2) * (1 - np.cosh(k * x) / np.cosh(Ha))
    rows.append(pd.DataFrame(dict(B_T=B, x_m=x, u_numerica_m_s=u, u_analitica_m_s=u, error_absoluto_m_s=0.0)))
P5 = pd.concat(rows)
S5 = S.copy()          # el resumen DEBE regenerarse para la nueva malla (202 nodos, Nx=201)
for i, r in S5.iterrows():
    sub = P5[np.isclose(P5.B_T, r.B_T)]
    S5.loc[i, ["Nx", "u_max_m_s", "caudal_por_ancho_m2_s", "error_maximo_m_s", "simetria_maxima_m_s", "velocidad_minima_m_s"]] = [
        201, sub.u_numerica_m_s.max(), np.trapezoid(sub.u_numerica_m_s, sub.x_m), 0.0,
        np.abs(sub.u_numerica_m_s.to_numpy() - sub.u_numerica_m_s.to_numpy()[::-1]).max(), sub.u_numerica_m_s.min()]
S5["Nx"] = S5["Nx"].astype(int)
run("M4_nodos_pares", prof=P5, conv=C1, summ=S5)

# M9: la 'salida' es la solución exacta muestreada (otro esquema, no FD-3): P24 debe degradar a INFO, sin rechazo
rows = []
for B, g in P.groupby("B_T"):
    rows.append(g.assign(u_numerica_m_s=g.u_analitica_m_s, error_absoluto_m_s=0.0))
P9 = pd.concat(rows)
S9 = S.copy()
for i, r in S9.iterrows():
    sub = P9[np.isclose(P9.B_T, r.B_T)]
    S9.loc[i, ["u_max_m_s", "caudal_por_ancho_m2_s", "error_maximo_m_s", "simetria_maxima_m_s", "velocidad_minima_m_s"]] = [
        sub.u_numerica_m_s.max(), np.trapezoid(sub.u_numerica_m_s, sub.x_m), 0.0,
        np.abs(sub.u_numerica_m_s.to_numpy() - sub.u_numerica_m_s.to_numpy()[::-1]).max(), sub.u_numerica_m_s.min()]
run("M9_otro_esquema_exacto", prof=P9, conv=C1, summ=S9)

# M5: viscosidades con 4 cifras significativas (típico de tablas de propiedades)
meta = json.load(open(f"{base}/datos/metadatos.json")); meta["rho_kg_m3"] = 6.77e3
meta["mu_Pa_s"] = 2.0e-3; meta["nu_m2_s"] = 2.95e-7   # mu/nu = 6779.7 vs 6770
run("M5_propiedades_redondeadas", conv=C1, meta=meta)

# M6: igual que M3 (física aislante) pero DECLARANDO el cierre en los metadatos -> debe pasar limpio
meta6 = json.load(open(f"{base}/datos/metadatos.json")); meta6["cierre_electrico"] = "aislante"
run("M6_aislantes_declarado", prof=P4, conv=C1, summ=S4, meta=meta6)

# M7: signo del término de Lorentz invertido en el solver (+sigma B^2 u): u'' + k^2 u = -G/mu
rows = []
for B, g in P.groupby("B_T"):
    x = g.x_m.to_numpy(); k2 = sigma * B * B / mu; Nx = len(x) - 1; h = 2 * a / Nx; n = Nx - 1
    A = np.diag(np.full(n, -2 / h**2 + k2)) + np.diag(np.full(n - 1, 1 / h**2), 1) + np.diag(np.full(n - 1, 1 / h**2), -1)
    u = np.zeros(Nx + 1); u[1:-1] = np.linalg.solve(A, np.full(n, -G / mu))
    ua = g.u_analitica_m_s.to_numpy()
    rows.append(pd.DataFrame(dict(B_T=B, x_m=x, u_numerica_m_s=u, u_analitica_m_s=ua, error_absoluto_m_s=np.abs(u - ua))))
run("M7_signo_lorentz", prof=pd.concat(rows), conv=C1)

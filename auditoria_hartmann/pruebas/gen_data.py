"""Genera un conjunto sintético de los cuatro archivos que espera el script de auditoría.

Solver independiente: diferencias finitas centradas de 3 puntos para
    mu u'' - sigma B^2 u = -G,   u(±a) = 0
resuelto con el algoritmo de Thomas. Modelo eléctrico: E = 0 (el mismo que usa la
solución analítica del script). Sirve para ejercitar el script, no como "datos reales".
"""
import json, math, sys
import numpy as np
import pandas as pd

OUT = sys.argv[1]
rho, mu, sigma, a, G = 1000.0, 2.0e-3, 1.0e6, 0.01, 10.0
nu = mu / rho
Has = [0.0, 1.0, 5.0, 10.0, 20.0]
Bs = [h / (a * math.sqrt(sigma / mu)) for h in Has]


def thomas(lo, di, up, rhs):
    n = len(di)
    c = np.zeros(n); d = np.zeros(n)
    c[0] = up[0] / di[0]; d[0] = rhs[0] / di[0]
    for i in range(1, n):
        m = di[i] - lo[i] * c[i - 1]
        c[i] = up[i] / m if i < n - 1 else 0.0
        d[i] = (rhs[i] - lo[i] * d[i - 1]) / m
    x = np.zeros(n); x[-1] = d[-1]
    for i in range(n - 2, -1, -1):
        x[i] = d[i] - c[i] * x[i + 1]
    return x


def solve_fd(B, Nx):
    h = 2 * a / Nx
    x = np.linspace(-a, a, Nx + 1)
    k2 = sigma * B * B / mu
    n = Nx - 1
    lo = np.full(n, 1 / h**2); up = np.full(n, 1 / h**2)
    di = np.full(n, -2 / h**2 - k2)
    rhs = np.full(n, -G / mu)
    u = np.zeros(Nx + 1)
    u[1:-1] = thomas(lo, di, up, rhs)
    return x, u, h


def ua_E0(x, B):
    Ha = abs(B) * a * math.sqrt(sigma / mu)
    if Ha < 1e-5:
        return G * (a * a - x * x) / (2 * mu)
    z = Ha * np.abs(x) / a
    ratio = np.exp(z - Ha) * (1 + np.exp(-2 * z)) / (1 + np.exp(-2 * Ha))
    return G / (sigma * B * B) * (1 - ratio)


prof, conv, summ = [], [], []
for B in Bs:
    Ha = abs(B) * a * math.sqrt(sigma / mu)
    for Nx in (25, 50, 100, 200):
        x, u, h = solve_fd(B, Nx)
        ua = ua_E0(x, B)
        err = np.abs(u - ua).max()
        conv.append(dict(B_T=B, Nx=Nx, dx_m=h, error_maximo_m_s=err))
        if Nx == 200:
            for xi, ui, uai in zip(x, u, ua):
                prof.append(dict(B_T=B, x_m=xi, u_numerica_m_s=ui, u_analitica_m_s=uai,
                                 error_absoluto_m_s=abs(ui - uai)))
            q = np.trapezoid(u, x)
            qth = 2 * G * a**3 / (3 * mu) if Ha < 1e-5 else G / (sigma * B**2) * 2 * a * (1 - math.tanh(Ha) / Ha)
            summ.append(dict(B_T=B, Hartmann=Ha, Nx=Nx, u_max_m_s=u.max(), caudal_por_ancho_m2_s=q,
                             error_maximo_m_s=err, simetria_maxima_m_s=np.abs(u - u[::-1]).max(),
                             velocidad_minima_m_s=u.min()))

pd.DataFrame(prof).to_csv(f"{OUT}/perfiles.csv", index=False)
pd.DataFrame(conv).to_csv(f"{OUT}/convergencia.csv", index=False)
pd.DataFrame(summ).to_csv(f"{OUT}/resumen.csv", index=False)
json.dump(dict(modelo="Hartmann 1D estacionario, FD 3 puntos, E=0", rho_kg_m3=rho, sigma_S_m=sigma,
               nu_m2_s=nu, mu_Pa_s=mu, a_m=a, G_Pa_m=G,
               datos_experimentales="ninguno", advertencia="datos sintéticos de prueba"),
          open(f"{OUT}/metadatos.json", "w"), ensure_ascii=False, indent=1)
print("OK", OUT)

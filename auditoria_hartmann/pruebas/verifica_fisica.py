"""Verificaciones matemáticas independientes (sin usar el script auditado salvo T1)."""
import math
import numpy as np
import pandas as pd

rho, mu, sigma, a, G = 1000.0, 2.0e-3, 1.0e6, 0.01, 10.0
np.set_printoptions(linewidth=140)


def Ha_of(B): return abs(B) * a * math.sqrt(sigma / mu)


# ---------------------------------------------------------------------------------------------
print("=" * 100)
print("T1. Cancelación en 1 - cosh(z x)/cosh(Ha) cerca del umbral Ha<1e-5 (código original)")
print("=" * 100)


def u_script(x, B):                       # copia literal de analytic_velocity del script
    Ha = Ha_of(B)
    if abs(B) < 1e-12 or Ha < 1e-5:
        return G * (a * a - x * x) / (2.0 * mu)
    z = Ha * np.asarray(x, float) / a
    az = np.abs(z)
    ratio = np.exp(az - Ha) * (1.0 + np.exp(-2.0 * az)) / (1.0 + np.exp(-2.0 * Ha))
    return (G / (sigma * B * B)) * (1.0 - ratio)


def u_estable(x, B):                      # 1 - cosh(zξ)/cosh(Ha) = 2 sinh(Ha(1+ξ)/2) sinh(Ha(1-ξ)/2)/cosh(Ha)
    Ha = Ha_of(B); xi = np.asarray(x, float) / a
    num = 2 * np.sinh(Ha * (1 + xi) / 2) * np.sinh(Ha * (1 - xi) / 2)
    return (G / (sigma * B * B)) * num / np.cosh(Ha)


x = np.linspace(-a, a, 201)
print(f"{'Ha':>10} {'rel.err script (max)':>22} {'origen':>40}")
for Ha in [1e-7, 1e-6, 0.99e-5, 1.01e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1.0]:
    B = Ha / (a * math.sqrt(sigma / mu))
    ref = u_estable(x, B) if Ha >= 1e-3 else None
    if Ha < 1e-3:   # en este rango la "referencia estable" es la propia u_estable (sin cancelación)
        ref = u_estable(x, B)
    sc = u_script(x, B)
    m = slice(1, -1)
    rel = np.max(np.abs(sc[m] - ref[m]) / ref[m])
    orig = "rama Poiseuille (truncamiento O(Ha^2))" if Ha < 1e-5 else "rama cosh (cancelación ~eps/Ha^2)"
    print(f"{Ha:10.2e} {rel:22.3e} {orig:>40}")

# ---------------------------------------------------------------------------------------------
print()
print("=" * 100)
print("T2. Modelo eléctrico: E=0 (el del script) vs paredes aislantes (corriente neta nula)")
print("=" * 100)
print("Ley de Ohm: J = sigma (E + u x B).  Con B ∥ x y flujo ∥ z:  F_z = -sigma B^2 (u - E_y/(-B)) ")
print("  E=0           ->  mu u'' - sigma B^2 u          = -G        (lo que resuelve el script)")
print("  I_neta = 0    ->  mu u'' - sigma B^2 (u - <u>)  = -G        (paredes aislantes)")


def fd_insulating(B, Nx):
    h = 2 * a / Nx; k2 = sigma * B * B / mu; n = Nx - 1
    xs = np.linspace(-a, a, Nx + 1)
    # incógnitas u_1..u_{n}; <u> = (1/2a) trapz(u) = h/(2a) * sum(u_interior) (u=0 en paredes)
    A = np.zeros((n, n))
    for i in range(n):
        A[i, i] = -2 / h**2 - k2
        if i > 0: A[i, i - 1] = 1 / h**2
        if i < n - 1: A[i, i + 1] = 1 / h**2
    A += k2 * (h / (2 * a)) * np.ones((n, n))
    u = np.zeros(Nx + 1); u[1:-1] = np.linalg.solve(A, np.full(n, -G / mu))
    return xs, u


def u_ins_exact(x, B):
    Ha = Ha_of(B)
    return G / (sigma * B * B) * Ha * (np.cosh(Ha) - np.cosh(Ha * x / a)) / np.sinh(Ha)


print(f"\n{'Ha':>6} {'max|FD_aisl - exacta_aisl|':>28} {'<u> E=0':>12} {'<u> aislante':>14} {'cociente':>10} {'Ha':>6}")
for Ha in [0.5, 1, 2, 5, 10, 20]:
    B = Ha / (a * math.sqrt(sigma / mu))
    xs, ufd = fd_insulating(B, 400)
    err = np.abs(ufd - u_ins_exact(xs, B)).max()
    q0 = G / (sigma * B**2) * (1 - math.tanh(Ha) / Ha)             # <u> con E=0
    qi = G / (sigma * B**2) * (Ha / math.tanh(Ha) - 1)             # <u> aislante
    print(f"{Ha:6.1f} {err:28.3e} {q0:12.5g} {qi:14.5g} {qi / q0:10.4f} {Ha:6.1f}")
print("-> el cociente de caudales aislante/E=0 crece como Ha: la hipótesis eléctrica NO es un detalle.")

# ---------------------------------------------------------------------------------------------
print()
print("=" * 100)
print("T3. Solución discreta EXACTA del esquema FD de 3 puntos (E=0, nodos en ±a, malla uniforme)")
print("    u_i = G/(sigma B^2) [1 - cosh(lam x_i)/cosh(lam a)],   lam = (2/h) asinh(h k/2),  k = Ha/a")
print("=" * 100)
exec(open(__file__.replace("verifica_fisica.py", "gen_data.py")).read().split("prof, conv, summ")[0].replace(
    "OUT = sys.argv[1]", "OUT = '.'"), globals())   # reutiliza solve_fd, ua_E0, parámetros


def u_discreta(xs, B, h):
    k = Ha_of(B) / a; lam = (2 / h) * math.asinh(h * k / 2)
    return G / (sigma * B * B) * (1 - np.cosh(lam * xs) / np.cosh(lam * a))


print(f"\n{'Ha':>5} {'Nx':>5} {'k·h':>7} {'max|FD - discreta|':>20} {'err_FD vs cont.':>16} "
      f"{'err pred.(discreta)':>20} {'orden obs.':>11}")
rows = []
for Ha in [1.0, 5.0, 10.0, 20.0]:
    B = Ha / (a * math.sqrt(sigma / mu)); prev = None
    for Nx in (25, 50, 100, 200, 400):
        xs, u, h = solve_fd(B, Nx)
        ud = u_discreta(xs, B, h)
        e_fd = np.abs(u - ua_E0(xs, B)).max()
        e_pred = np.abs(ud - ua_E0(xs, B)).max()
        p = "" if prev is None else f"{math.log(prev / e_fd) / math.log(2):11.4f}"
        print(f"{Ha:5.1f} {Nx:5d} {Ha * h / a:7.3f} {np.abs(u - ud).max():20.3e} {e_fd:16.6e} {e_pred:20.6e} {p:>11}")
        prev = e_fd
    print()
print("Caso B=0: el esquema de 3 puntos es EXACTO para la parábola (u''''=0):")
for Nx in (25, 100, 400):
    xs, u, h = solve_fd(0.0, Nx)
    print(f"   Nx={Nx:4d}  max|FD - Poiseuille| = {np.abs(u - G * (a * a - xs**2) / (2 * mu)).max():.3e}  (ruido de redondeo; el 'orden' no está definido)")

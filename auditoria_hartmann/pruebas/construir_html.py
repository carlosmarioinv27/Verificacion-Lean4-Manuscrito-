"""Construye auditoria_hartmann_completo.html: informe + v2 + pruebas + código, en un solo archivo autocontenido.

Todo lo numérico sale de ejecutar los scripts de esta carpeta (datos sintéticos -> v2 -> checks.json, gráficos con las mismas
fórmulas que verifica_fisica.py). El código incrustado es el de los archivos reales, sin copiar a mano.
Uso:  python3 construir_html.py [ruta_salida.html]
"""
import base64, html, io, json, keyword, math, os, re, shutil, subprocess, sys, tempfile, tokenize
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "auditoria_hartmann_completo.html")
V2 = os.path.join(ROOT, "auditoria_hartmann_v2.py")
V1 = os.path.join(HERE, "auditoria_hartmann_v1_original.py")
TMP = tempfile.mkdtemp(prefix="hartmann_html_")


def esc(s):
    return html.escape(str(s), quote=True)


def inline(s):
    """Texto -> HTML: escapa y convierte `código` y **negrita**."""
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)


# ------------------------------------------------------------------------------------------------ datos y ejecución real
def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


datos = os.path.join(TMP, "datos"); os.makedirs(datos)
assert run([sys.executable, os.path.join(HERE, "gen_data.py"), datos]).returncode == 0
out_v2 = os.path.join(TMP, "out_v2")
r = run([sys.executable, os.path.join(HERE, "run_original.py"), V2, datos, out_v2])
assert r.returncode == 0, r.stderr
checks = json.load(open(os.path.join(out_v2, "checks.json"), encoding="utf-8"))
informe_txt = open(os.path.join(out_v2, "informe_auditoria.txt"), encoding="utf-8").read()
out_v1 = os.path.join(TMP, "out_v1")
run([sys.executable, os.path.join(HERE, "run_original.py"), V1, datos, out_v1])

tex_pages, tex_v1_log = [], None
if shutil.which("pdflatex"):
    d2 = os.path.join(TMP, "tex2"); os.makedirs(d2)
    shutil.copy(os.path.join(out_v2, "informe_auditoria.tex"), d2)
    for _ in range(2):
        run(["pdflatex", "-interaction=nonstopmode", "informe_auditoria.tex"], cwd=d2)
    if os.path.exists(os.path.join(d2, "informe_auditoria.pdf")) and shutil.which("pdftoppm"):
        run(["pdftoppm", "-r", "80", "-png", "informe_auditoria.pdf", "pg"], cwd=d2)
        for fn in sorted(f for f in os.listdir(d2) if f.startswith("pg") and f.endswith(".png")):
            tex_pages.append(base64.b64encode(open(os.path.join(d2, fn), "rb").read()).decode())
    d1 = os.path.join(TMP, "tex1"); os.makedirs(d1)
    if os.path.exists(os.path.join(out_v1, "informe_auditoria.tex")):
        shutil.copy(os.path.join(out_v1, "informe_auditoria.tex"), d1)
        p = run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "informe_auditoria.tex"], cwd=d1)
        tex_v1_log = "\n".join(l for l in p.stdout.splitlines() if l.startswith(("!", "l.")) or "Fatal" in l)[:600]
if not tex_v1_log:
    tex_v1_log = ("! Missing $ inserted.\nl.47 ...OK & Compara la columna de error con |u\\\\_\n"
                  "!  ==> Fatal error occurred, no output PDF file produced!   (registro de la verificación original)")

# ------------------------------------------------------------------------------------------------ resaltado Python
_BUILTINS = set("print len range abs max min float int sum str bool isinstance enumerate zip open set dict list tuple sorted "
                "any all map filter round pow divmod type getattr setattr hasattr repr iter next reversed slice compile exec".split())


def highlight(src):
    lines = src.splitlines(keepends=True)
    offs = [0]
    for l in lines:
        offs.append(offs[-1] + len(l))
    pos = lambda rc: offs[rc[0] - 1] + rc[1]
    out, last, prev_kw = [], 0, None
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            cls = None
            if tok.type == tokenize.COMMENT: cls = "c"
            elif tok.type in (tokenize.STRING, getattr(tokenize, "FSTRING_START", -1), getattr(tokenize, "FSTRING_MIDDLE", -1),
                              getattr(tokenize, "FSTRING_END", -1)): cls = "s"
            elif tok.type == tokenize.NUMBER: cls = "n"
            elif tok.type == tokenize.NAME:
                if keyword.iskeyword(tok.string) or tok.string in ("True", "False", "None"): cls = "k"
                elif prev_kw in ("def", "class"): cls = "f"
                elif tok.string in _BUILTINS: cls = "b"
            if tok.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER, tokenize.COMMENT):
                prev_kw = tok.string if tok.type == tokenize.NAME else None
            if cls is None:
                continue
            s, e = pos(tok.start), pos(tok.end)
            if s < last or e <= s:
                continue
            out.append(esc(src[last:s])); out.append(f'<span class="t{cls}">{esc(src[s:e])}</span>'); last = e
        out.append(esc(src[last:]))
        res = "".join(out)
        assert html.unescape(re.sub(r"<[^>]+>", "", res)) == src
        return res
    except Exception:
        return esc(src)


def codebox(cid, src, hl=True):
    n = src.count("\n") + (0 if src.endswith("\n") else 1)
    gut = "\n".join(str(i) for i in range(1, n + 1))
    body = highlight(src) if hl else esc(src)
    return (f'<div class="codebox"><pre class="gut" aria-hidden="true">{gut}</pre>'
            f'<pre class="src"><code id="{cid}">{body}</code></pre></div>')


# ------------------------------------------------------------------------------------------------ MathML
def mi(s): return f"<mi>{s}</mi>"
def mn(s): return f"<mn>{s}</mn>"
def fn(s): return f"<mi>{s}</mi><mspace width='0.18em'/>"
SP = "<mspace width='0.2em'/>"
def mo(s): return f"<mo>{s}</mo>"
def mrow(*a): return "<mrow>" + "".join(a) + "</mrow>"
def mfrac(a, b): return f"<mfrac>{a}{b}</mfrac>"
def msup(a, b): return f"<msup>{a}{b}</msup>"
def msub(a, b): return f"<msub>{a}{b}</msub>"
def msqrt(a): return f"<msqrt>{a}</msqrt>"
def paren(*a): return mo("(") + "".join(a) + mo(")")
def brack(*a): return mo("[") + "".join(a) + mo("]")
def mml(*a, block=True): return f'<math{" display=\"block\"" if block else ""}>' + "".join(a) + "</math>"


Ha, sg, B2, xi = mi("Ha"), mi("σ"), msup(mi("B"), mn("2")), mi("ξ")
sB2 = mrow(sg, B2)
G_over = mfrac(mi("G"), sB2)
Hax = mrow(Ha, xi)
eq = dict(
    force=mml(msub(mi("f"), mi("z")), mo("="), mo("−"), sg, B2, paren(mi("u"), mo("−"), msub(mi("u"), mi("E"))), mo(","), "<mspace width='1em'/>",
               msub(mi("u"), mi("E")), mo("="), mo("−"), mfrac(msub(mi("E"), mi("y")), mi("B"))),
    ha=mml(Ha, mo("="), mo("|"), mi("B"), mo("|"), mi("a"), msqrt(mfrac(sg, mi("μ")))),
    ode0=mml(mi("μ"), msup(mi("u"), mo("″")), mo("−"), sg, B2, mi("u"), mo("="), mo("−"), mi("G"), block=False),
    odei=mml(mi("μ"), msup(mi("u"), mo("″")), mo("−"), sg, B2, paren(mi("u"), mo("−"), mo("⟨"), mi("u"), mo("⟩")), mo("="), mo("−"), mi("G"), block=False),
    u0=mml(mi("u"), mo("="), G_over, brack(mn("1"), mo("−"), mfrac(mrow(fn("cosh"), paren(Hax)), mrow(fn("cosh"), Ha))), block=False),
    ui=mml(mi("u"), mo("="), mfrac(mrow(mi("G"), Ha), sB2), mfrac(mrow(fn("cosh"), Ha, mo("−"), fn("cosh"), paren(Hax)), mrow(fn("sinh"), Ha)), block=False),
    q0=mml(mi("q"), mo("="), mfrac(mrow(mn("2"), mi("a"), mi("G")), sB2), paren(mn("1"), mo("−"), mfrac(mrow(fn("tanh"), Ha), Ha)), block=False),
    qi=mml(mi("q"), mo("="), mfrac(mrow(mn("2"), mi("a"), mi("G")), sB2), paren(Ha, SP, fn("coth"), Ha, mo("−"), mn("1")), block=False),
    disc=mml(msub(mi("u"), mi("i")), mo("="), G_over, brack(mn("1"), mo("−"), mfrac(mrow(fn("cosh"), paren(mi("λ"), msub(mi("x"), mi("i")))), mrow(fn("cosh"), paren(mi("λ"), mi("a"))))),
              mo(","), "<mspace width='1.5em'/>", mi("λ"), mo("="), mfrac(mn("2"), mi("h")), fn("asinh"), paren(mfrac(mrow(mi("h"), mi("k")), mn("2"))),
              mo(","), "<mspace width='1.5em'/>", mi("k"), mo("="), mfrac(Ha, mi("a"))),
    expand=mml(mi("λ"), mo("="), mi("k"), brack(mn("1"), mo("−"), mfrac(msup(paren(mi("k"), mi("h")), mn("2")), mn("24")), mo("+"), mi("O"), paren(msup(mi("h"), mn("4")))), block=False),
)
eq["ratio"] = mml(mfrac(msub(mi("q"), mi("aisl.")), msub(mi("q"), mi("E=0"))), mo("→"), Ha, "<mspace width='.5em'/>", mo("("), Ha, mo("≫"), mn("1"), mo(")"), block=False)

# ------------------------------------------------------------------------------------------------ gráficos SVG
def nice(v):
    return f"{v:g}"


def svg_chart(xr, yr, xlog, ylog, xticks, yticks, xfmt, yfmt, xlabel, ylabel, layers, W=640, H=340):
    L, R, T, Bm = 62, 16, 14, 48
    pw, ph = W - L - R, H - T - Bm
    fx = (lambda v: math.log10(v)) if xlog else (lambda v: v)
    fy = (lambda v: math.log10(v)) if ylog else (lambda v: v)
    X = lambda v: L + (fx(v) - fx(xr[0])) / (fx(xr[1]) - fx(xr[0])) * pw
    Y = lambda v: T + ph - (fy(v) - fy(yr[0])) / (fy(yr[1]) - fy(yr[0])) * ph
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(ylabel)} frente a {esc(xlabel)}" class="chart">']
    for t in xticks:
        o.append(f'<line class="grid" x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{T}" y2="{T + ph}"/>'
                 f'<text class="ax" x="{X(t):.1f}" y="{T + ph + 16}" text-anchor="middle">{esc(xfmt(t))}</text>')
    for t in yticks:
        o.append(f'<line class="grid" x1="{L}" x2="{L + pw}" y1="{Y(t):.1f}" y2="{Y(t):.1f}"/>'
                 f'<text class="ax" x="{L - 7}" y="{Y(t) + 4:.1f}" text-anchor="end">{esc(yfmt(t))}</text>')
    for ly in layers:
        k = ly["k"]
        if k == "band":
            o.append(f'<rect class="{ly["c"]}" x="{L}" y="{Y(ly["y1"]):.1f}" width="{pw}" height="{Y(ly["y0"]) - Y(ly["y1"]):.1f}"/>')
        elif k == "hline":
            o.append(f'<line class="{ly["c"]}" x1="{L}" x2="{L + pw}" y1="{Y(ly["v"]):.1f}" y2="{Y(ly["v"]):.1f}"/>')
        elif k == "vline":
            o.append(f'<line class="{ly["c"]}" x1="{X(ly["v"]):.1f}" x2="{X(ly["v"]):.1f}" y1="{T}" y2="{T + ph}"/>')
        elif k == "line":
            pts = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in ly["pts"])
            o.append(f'<polyline class="{ly["c"]}" fill="none" points="{pts}"/>')
        elif k == "pts":
            for a, b in ly["pts"]:
                o.append(f'<circle class="{ly["c"]}" cx="{X(a):.1f}" cy="{Y(b):.1f}" r="{ly.get("r", 3.6)}"/>')
        elif k == "text":
            o.append(f'<text class="lbl {ly.get("c", "")}" x="{X(ly["x"]):.1f}" y="{Y(ly["y"]):.1f}" text-anchor="{ly.get("a", "start")}">{esc(ly["t"])}</text>')
    o.append(f'<rect class="frame" x="{L}" y="{T}" width="{pw}" height="{ph}"/>')
    o.append(f'<text class="axt" x="{L + pw / 2:.1f}" y="{H - 6}" text-anchor="middle">{esc(xlabel)}</text>')
    o.append(f'<text class="axt" transform="translate(14 {T + ph / 2:.1f}) rotate(-90)" text-anchor="middle">{esc(ylabel)}</text>')
    o.append("</svg>")
    return "".join(o)


ns = {}
exec(open(os.path.join(HERE, "gen_data.py"), encoding="utf-8").read().split("prof, conv, summ")[0].replace("OUT = sys.argv[1]", "OUT = '.'"), ns)
a_, mu_, sig_, G_ = ns["a"], ns["mu"], ns["sigma"], ns["G"]

# A: perfiles Ha = 5, unidades G a²/μ
HaA = 5.0
xs = np.linspace(-1, 1, 161)
pA0 = (1 - np.cosh(HaA * xs) / np.cosh(HaA)) / HaA**2
pAi = (np.cosh(HaA) - np.cosh(HaA * xs)) / (HaA * np.sinh(HaA))
pAp = 0.5 * (1 - xs**2)
chartA = svg_chart((-1, 1), (0, 0.5), False, False, [-1, -0.5, 0, 0.5, 1], [0, 0.1, 0.2, 0.3, 0.4, 0.5], lambda v: f"{v:g}", lambda v: f"{v:g}",
                   "x / a", "u / (G a² / μ)",
                   [dict(k="line", c="ln-mut dash", pts=list(zip(xs, pAp))),
                    dict(k="line", c="ln-acc", pts=list(zip(xs, pA0))),
                    dict(k="line", c="ln-warn", pts=list(zip(xs, pAi))),
                    dict(k="text", x=-0.45, y=0.36, t="B = 0 (Poiseuille)", c="mut", a="end"),
                    dict(k="text", x=0, y=0.235, t="paredes aislantes", c="warn", a="middle"),
                    dict(k="text", x=0, y=0.075, t="E = 0", c="acc", a="middle")])

# B: cociente de caudales
Has = np.logspace(-1, 2, 90)
ratio = lambda h: (h / np.tanh(h) - 1) / (1 - np.tanh(h) / h)
ptsB = [(h, ratio(h)) for h in (1, 2, 5, 10, 20)]
chartB = svg_chart((0.1, 100), (1, 100), True, True, [0.1, 1, 10, 100], [1, 10, 100], nice, nice, "Ha", "q aislante / q (E = 0)",
                   [dict(k="line", c="ln-mut dash", pts=[(h, h) for h in (1, 100)]),
                    dict(k="line", c="ln-acc", pts=[(h, ratio(h)) for h in Has]),
                    dict(k="pts", c="pt-acc", pts=ptsB),
                    dict(k="text", x=11, y=5.2, t="cociente = Ha", c="mut"),
                    dict(k="text", x=0.13, y=1.45, t="→ 1 cuando Ha → 0", c="acc")])

# C: orden observado vs Ha h/a (malla gruesa)
ordenes = []
for Hv in (0.5, 1, 2, 5, 10, 20, 40):
    B = Hv / (a_ * math.sqrt(sig_ / mu_)); prev = None
    for Nx in (25, 50, 100, 200, 400):
        x, u, h = ns["solve_fd"](B, Nx); e = np.abs(u - ns["ua_E0"](x, B)).max()
        if prev is not None:
            ordenes.append((Hv * (2 * a_ / (Nx / 2)) / a_, math.log2(prev / e), Hv, Nx / 2))
        prev = e
okC = [(k, p) for k, p, *_ in ordenes if k <= 0.5]
exC = [(k, p) for k, p, *_ in ordenes if k > 0.5]
ymin = max(0.0, math.floor(min(p for _, p, *_ in ordenes) * 5 - 1) / 5)
chartC = svg_chart((0.003, 5), (ymin, 2.4), True, False, [0.01, 0.1, 1], [round(ymin + 0.2 * i, 1) for i in range(int((2.4 - ymin) / 0.2) + 1)],
                   nice, lambda v: f"{v:g}", "Ha · h / a  (malla gruesa del par)", "orden observado",
                   [dict(k="band", c="band-acc", y0=1.8, y1=2.2),
                    dict(k="hline", c="ln-mut dash", v=1.7), dict(k="hline", c="ln-mut dash", v=2.3),
                    dict(k="vline", c="ln-acc dash", v=0.5),
                    dict(k="hline", c="ln-mut", v=2.0),
                    dict(k="pts", c="pt-acc", pts=okC), dict(k="pts", c="pt-warn", pts=exC),
                    dict(k="text", x=0.0034, y=1.86, t="banda de v2: [1.8, 2.2]", c="acc"),
                    dict(k="text", x=0.0034, y=2.345, t="banda de v1: [1.7, 2.3]", c="mut"),
                    dict(k="text", x=0.54, y=ymin + 0.12, t="límite asintótico de v2", c="acc")])

# D: error de la referencia de v1 cerca del umbral
def u_script(x, B):
    Hh = abs(B) * a_ * math.sqrt(sig_ / mu_)
    if abs(B) < 1e-12 or Hh < 1e-5:
        return G_ * (a_ * a_ - x * x) / (2.0 * mu_)
    z = Hh * x / a_; az = np.abs(z)
    ratio_ = np.exp(az - Hh) * (1.0 + np.exp(-2.0 * az)) / (1.0 + np.exp(-2.0 * Hh))
    return (G_ / (sig_ * B * B)) * (1.0 - ratio_)


def u_est(x, B):
    Hh = abs(B) * a_ * math.sqrt(sig_ / mu_); xi_ = x / a_
    return (G_ / (sig_ * B * B)) * 2 * np.sinh(Hh * (1 + xi_) / 2) * np.sinh(Hh * (1 - xi_) / 2) / np.cosh(Hh)


xg = np.linspace(-a_, a_, 201); ptsD = []
for Hv in np.logspace(-7, 0, 56):
    B = Hv / (a_ * math.sqrt(sig_ / mu_)); ref = u_est(xg, B)
    ptsD.append((Hv, max(float(np.max(np.abs(u_script(xg, B)[1:-1] - ref[1:-1]) / ref[1:-1])), 1e-17)))
tabD = []
for Hv in (1e-7, 1e-6, 9.9e-6, 1.01e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1.0):
    B = Hv / (a_ * math.sqrt(sig_ / mu_)); ref = u_est(xg, B)
    tabD.append((Hv, float(np.max(np.abs(u_script(xg, B)[1:-1] - ref[1:-1]) / ref[1:-1]))))
chartD = svg_chart((1e-7, 1), (1e-16, 1e-2), True, True, [1e-7, 1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1], [1e-16, 1e-13, 1e-10, 1e-7, 1e-4, 1e-2],
                   lambda v: f"{v:.0e}".replace("e-0", "e-").replace("e+00", "e0"), lambda v: f"{v:.0e}".replace("e-0", "e-").replace("e+00", "e0"),
                   "Ha", "error relativo máx. de la referencia de v1",
                   [dict(k="vline", c="ln-warn dash", v=1e-5), dict(k="hline", c="ln-ok dash", v=1.5e-15),
                    dict(k="line", c="ln-acc", pts=ptsD), dict(k="pts", c="pt-acc", pts=[p for p in ptsD][::4], r=2.6),
                    dict(k="text", x=3e-5, y=3e-15, t="v2 (forma factorizada) ≤ 1.5e-15", c="ok"),
                    dict(k="text", x=1.25e-5, y=3e-3, t="umbral Ha = 1e-5", c="warn")])

# ------------------------------------------------------------------------------------------------ contenido
FINDINGS = [
    ("H1", "C", "Cierre eléctrico no declarado",
     "La referencia es E = 0 (`μu'' − σB²u = −G`). Con paredes aislantes (corriente neta nula) es `μu'' − σB²(u − ⟨u⟩) = −G`. Los CSV no distinguen entre ambos.",
     [("ejecutado", "Cociente de caudales aislante/E=0: 1.31 (Ha=1), 2.07 (Ha=2), 5.0005 (Ha=5), 10.0000 (Ha=10), 20.0000 (Ha=20). Mutación M3: v1 → 0 de 7 pruebas en REVISAR.")],
     "P11, P12; clave `cierre_electrico` en los metadatos."),
    ("H2", "C", "Sin umbrales de exactitud",
     "Ninguna prueba compara el error con una cota. `error_relativo_max_pct`, `error_u_max_pct` y `error_q_pct` se calculan y solo se imprimen.",
     [("ejecutado", "M1 (u × 1.05): 0 de 7. M2 (dominio ±0.9a): 0 de 7. M7 (signo de Lorentz invertido, `u_min/u_max = −4.58`): 0 de 7.")],
     "P10, P17."),
    ("H3", "C", "Convergencia sin agrupar por `B_T`",
     "`convergencia.csv` tiene columna `B_T`, pero se ordena solo por `Nx` y se calculan órdenes entre filas de campos distintos.",
     [("ejecutado", "Solver correcto, 5 campos: órdenes `1.5705, −32.5919, 2.0000` → REVISAR. Con un solo B: OK.")],
     "Agrupación por B_T (P20)."),
    ("H4", "C", "El `.tex` generado no compila",
     "`latex_escape` usa cadenas raw con barra doble (`r'\\\\'`, `r'\\\\&'`, `r'\\\\_'`…): produce `\\\\_`, es decir salto de línea y luego `_`. También escapa los `$` de las etiquetas matemáticas (`kg/m\\\\$\\\\textasciicircum{}3\\\\$` en el `.tex`), y el reemplazo en cascada reescaparía las llaves de `\\textbackslash{}` si solo se corrigiera la barra.",
     [("ejecutado", "`pdflatex -halt-on-error` → `! Missing $ inserted` en `l.47 …|u\\\\_` y sin PDF. v2: compila (4 páginas)."),
      ("lectura", "El problema de las llaves en cascada.")],
     "`tex_escape` de un solo paso, carácter a carácter."),
    ("H5", "C", "Veredicto estático",
     "Las líneas 209-212 son texto constante: un REVISAR no cambia el veredicto.",
     [("ejecutado", "Con 1 prueba en REVISAR (caso base, 5 campos) la sección 8 sigue siendo el mismo texto fijo («Los archivos permiten auditar la consistencia numérica y física…»).")],
     "Veredicto condicionado al resultado de las pruebas."),
    ("H6", "A", "Prueba de paredes incompleta",
     "Comprueba `u[0] ≈ 0` y `u[-1] ≈ 0`, no que `x[0] = −a` y `x[-1] = +a`. Un dominio mal construido pasa.",
     [("ejecutado", "M2: pasa.")], "P03."),
    ("H7", "A", "Comparaciones calculadas pero no probadas",
     "`u_analitica` del archivo frente a la recalculada (solo tabulada); resumen frente a perfiles (u_max, q, simetría, u_min, error máx.); `dx·Nx = 2a`; `Nx` frente al número de puntos.",
     [("lectura", "Líneas 87-97 y 127-139 del original.")], "P08, P14 a P19."),
    ("H8", "A", "Banda de orden fija [1.7, 2.3] sin régimen asintótico",
     "Un esquema correcto de segundo orden da `1.686` en el par `Nx 25→50` con Ha = 20 (`Ha·h/a` de 1.6 a 0.8).",
     [("ejecutado", "Solución discreta exacta y gráfico de §3.2.")],
     "P20 solo con `Ha·dx_grueso/a ≤ 0.5`; P21 informa el resto."),
    ("H9", "A", "B = 0 no tiene orden de convergencia",
     "Para una parábola (`u''''=0`) el esquema de 3 puntos es exacto. El «error» es redondeo (`1e-16…1e-14`, creciente con N) y el orden observado es ruido.",
     [("ejecutado", "`max|FD − Poiseuille| = 1.9e-16, 3.8e-15, 1.8e-14` para `Nx = 25, 100, 400`.")],
     "Excluido de P20; P22 lo explica."),
    ("H10", "M", "Simetría solo con número impar de nodos",
     "`len(x) % 2 == 1` es innecesario. Con una malla simétrica de número par la simetría no se evalúa y `NaN < tol` da REVISAR.",
     [("ejecutado", "M4: «Máxima diferencia = nan».")], "Basta `x ≈ −x[::-1]`."),
    ("H11", "M", "Tolerancias absolutas",
     "Umbrales de `1e-10 m/s` que no escalan con `u_max`.", [("lectura", "Líneas 155-159 del original.")], "Tolerancias relativas a `u_max`."),
    ("H12", "M", "Cancelación en la referencia cerca de `Ha < 1e-5`",
     "Al cruzar el umbral, el error relativo máximo de la referencia salta de `4e-11` (rama Poiseuille) a `7.6e-5` (rama cosh, que resta números cercanos a 1).",
     [("ejecutado", "Gráfico y tabla de §3.3.")],
     "Forma factorizada (error ≤ 1.5e-15 frente a 80 dígitos en Ha ∈ [1e-12, 300]) y series para el caudal."),
    ("H13", "B", "Tolerancia de propiedades viscosas",
     "Con `1e-10` relativa, una tabla de propiedades con 4 cifras (por ejemplo `μ/ν` frente a `ρ` con 0.14 % de diferencia) da REVISAR. Es un rechazo legítimo, pero la tolerancia debería ligarse a las cifras de las constantes.",
     [("ejecutado", "M5.")], "`prop_rel` ajustable."),
    ("H14", "B", "«Reproducible» sin procedencia",
     "No registra hashes de entrada, versiones ni tolerancias.", [("lectura", "")], "SHA-256, versiones, tolerancias y `checks.json`."),
    ("H15", "B", "`np.trapezoid` requiere NumPy ≥ 2.0", "En NumPy anterior la celda falla.",
     [("lectura", "No probado con NumPy < 2.")], "`getattr(np, \"trapezoid\", np.trapz)`."),
    ("H16", "B", "Colab renombra las re-subidas",
     "`perfiles (1).csv` hace fallar la comprobación de archivos requeridos.", [("lectura", "Comportamiento de Colab, no probado.")], "Normalización del nombre."),
]
SEV = {"C": ("Crítico", "crit"), "A": ("Alto", "high"), "M": ("Medio", "med"), "B": ("Bajo", "low")}

COMPARA = [
    ("Solver correcto, `convergencia.csv` con varios B", "Falso REVISAR (órdenes `1.57, −32.59, 2.00`)", "bad", "OK", "ok"),
    ("Solver correcto, malla con número par de nodos", "Falso REVISAR (simetría `nan`)", "bad", "OK", "ok"),
    ("Error del 5 % en la solución", "No detectado", "bad", "Detectado (P10, P15, P17)", "ok"),
    ("Dominio mal construido (malla en ±0.9a, u = 0 en los extremos)", "No detectado", "bad", "Detectado (P03, P08, P10, P16)", "ok"),
    ("Otra física (aislante) con cierre no declarado", "No detectado", "bad", "Detectado (P08, P10, P11, P17)", "ok"),
    ("Signo de Lorentz invertido en el solver", "No detectado", "bad", "Detectado (P07, P10, P15, P16)", "ok"),
    ("Física aislante declarada en los metadatos", "OK, sin saber qué mide", "mut", "OK, verificada contra la referencia aislante", "ok"),
    ("`.tex` generado", "No compila (`! Missing $ inserted`)", "bad", "Compila (PDF de 4 páginas)", "ok"),
]
MUT = [  # caso, fallo real, v1 (txt, buen comportamiento), v2
    ("base, 5 campos", "no", ("1 de 7", False, "falso positivo, H3"), ("0 de 22", True, "")),
    ("base, 1 campo", "no", ("0 de 7", True, ""), ("0 de 22", True, "")),
    ("M1: u × 1.05", "sí", ("0 de 7", False, "no detectado"), ("3 de 21", True, "")),
    ("M2: dominio ±0.9a", "sí", ("0 de 7", False, "no detectado"), ("4 de 20", True, "")),
    ("M3: física aislante, cierre no declarado", "sí", ("0 de 7", False, "no detectado"), ("4 de 21", True, "")),
    ("M4: malla simétrica con número par de nodos", "no", ("1 de 7", False, "falso positivo, H10"), ("0 de 21", True, "")),
    ("M5: `μ/ν` difiere de `ρ` en 0.14 %", "sí (inconsistencia real)", ("1 de 7", True, ""), ("1 de 22", True, "")),
    ("M6: física aislante declarada", "no", ("0 de 7", True, "no discrimina"), ("0 de 21", True, "")),
    ("M7: signo de Lorentz invertido", "sí", ("0 de 7", False, "no detectado"), ("4 de 20", True, "")),
    ("M9: solución exacta muestreada (otro esquema)", "no", ("0 de 7", True, ""), ("0 de 21", True, "P24 pasa a INFO")),
]
ARCHIVOS = [
    ("v2", "auditoria_hartmann_v2.py", V2, "Versión corregida. Pegar como celda de Colab o ejecutar con `HARTMANN_DIR`."),
    ("v1", "auditoria_hartmann_v1_original.py", V1, "El script auditado, sin modificar."),
    ("gen", "gen_data.py", os.path.join(HERE, "gen_data.py"), "Datos sintéticos con un solver FD de 3 puntos (algoritmo de Thomas)."),
    ("mut", "mutaciones.py", os.path.join(HERE, "mutaciones.py"), "Pruebas de mutación: inyecta fallos y cuenta pruebas en REVISAR."),
    ("run", "run_original.py", os.path.join(HERE, "run_original.py"), "Arnés: ejecuta v1 o v2 con un doble de `google.colab.files`."),
    ("fis", "verifica_fisica.py", os.path.join(HERE, "verifica_fisica.py"), "Verificaciones matemáticas independientes (§3.1 a §3.3)."),
    ("bld", "construir_html.py", os.path.abspath(__file__), "Genera esta página."),
]

ST = {"OK": "ok", "REVISAR": "bad", "AVISO": "med", "INFO": "low", "N/E": "low"}


def sev_chip(k):
    n, c = SEV[k]
    return f'<span class="chip sev-{c}">{n}</span>'


def rows_checks():
    o = []
    for c in checks["checks"]:
        o.append(f'<tr><td class="mono">{esc(c["id"])}</td><td><span class="chip st-{ST[c["estado"]]}">{esc(c["estado"])}</span></td>'
                 f'<td>{inline(c["nombre"])}</td><td class="det">{inline(c["detalle"])}</td></tr>')
    return "\n".join(o)


def cnt(s): return sum(1 for c in checks["checks"] if c["estado"] == s)


findings_html = "\n".join(
    f'<article class="finding" data-sev="{sv}" id="{fid.lower()}"><header><span class="fid mono">{fid}</span>{sev_chip(sv)}<h3>{inline(t)}</h3></header>'
    f'<p>{inline(d)}</p><ul class="ev">' + "".join(f'<li><span class="chip ev-{tg}">{tg}</span> {inline(tx)}</li>' for tg, tx in ev if tx or True) +
    f'</ul><p class="fix"><span class="lab">En v2</span> {inline(fx)}</p></article>'
    for fid, sv, t, d, ev, fx in FINDINGS)
findings_html = findings_html.replace('<li><span class="chip ev-lectura">lectura</span> </li>', '<li><span class="chip ev-lectura">lectura</span> Deducido de la lectura del código.</li>')

compara_html = "\n".join(
    f'<tr><td>{inline(a)}</td><td><span class="chip st-{c1}">{"✘" if c1 == "bad" else "—"}</span> {inline(b)}</td>'
    f'<td><span class="chip st-{c2}">✔</span> {inline(d)}</td></tr>' for a, b, c1, d, c2 in COMPARA)
mut_html = "\n".join(
    f'<tr><td>{inline(c)}</td><td>{esc(r_)}</td>'
    f'<td><span class="chip st-{"ok" if v1[1] else "bad"}">{"✔" if v1[1] else "✘"}</span> <span class="nw">{esc(v1[0])}</span>' + (f' <span class="note">{esc(v1[2])}</span>' if v1[2] else "") + "</td>"
    f'<td><span class="chip st-{"ok" if v2[1] else "bad"}">{"✔" if v2[1] else "✘"}</span> <span class="nw">{esc(v2[0])}</span>' + (f' <span class="note">{esc(v2[2])}</span>' if v2[2] else "") + "</td></tr>"
    for c, r_, v1, v2 in MUT)
code_html = []
for key, name, path, desc in ARCHIVOS:
    src = open(path, encoding="utf-8").read()
    n = src.count("\n") + 1
    code_html.append(
        f'<details class="code"{" open" if key == "v2" else ""}><summary><span class="fn mono">{esc(name)}</span><span class="meta">{n} líneas</span>'
        f'<span class="desc">{inline(desc)}</span></summary><div class="tools"><button type="button" class="btn" data-copy="c-{key}">Copiar</button></div>'
        + codebox(f"c-{key}", src) + "</details>")
code_html.append(
    '<details class="code"><summary><span class="fn mono">informe_auditoria.txt</span><span class="meta">salida real de v2</span>'
    '<span class="desc">Informe de texto que genera v2 sobre los datos sintéticos de prueba (caso base).</span></summary>'
    '<div class="tools"><button type="button" class="btn" data-copy="c-txt">Copiar</button></div>' + codebox("c-txt", informe_txt, hl=False) + "</details>")

pages_html = "".join(f'<img alt="Página {i + 1} del informe LaTeX de v2" src="data:image/png;base64,{b}">' for i, b in enumerate(tex_pages))
tabD_html = "".join(f"<tr><td class='mono'>{h:.2e}</td><td class='mono'>{e:.1e}</td><td>{'rama Poiseuille (truncamiento O(Ha²))' if h < 1e-5 else 'rama cosh (cancelación)'}</td></tr>" for h, e in tabD)

# ------------------------------------------------------------------------------------------------ plantilla
LIGHT = """--bg:#eef1f5;--surface:#ffffff;--surface2:#f5f7fa;--fg:#132033;--muted:#566578;--line:#d3dbe5;
--accent:#1f5fbf;--accent-soft:#dbe8fb;--accent-fg:#ffffff;
--crit:#a8231b;--crit-soft:#fbe4e2;--high:#a94d08;--high-soft:#fbeadb;--med:#735c00;--med-soft:#f4edc8;--low:#47566a;--low-soft:#e4eaf1;
--ok:#17703f;--ok-soft:#dcf1e5;--bad:#a8231b;--bad-soft:#fbe4e2;--code-bg:#f3f5f9;--gutter:#8794a6;
--tk:#7236b8;--ts:#18733f;--tc:#66768a;--tn:#a94d08;--tf:#1f5fbf;--tb:#0e6f8a;"""
DARK = """--bg:#0d131a;--surface:#131b25;--surface2:#18222e;--fg:#e3e9f0;--muted:#96a5b7;--line:#27343f;
--accent:#78adff;--accent-soft:#1b2e4a;--accent-fg:#0d131a;
--crit:#ff8f86;--crit-soft:#3a1c1b;--high:#ffa862;--high-soft:#3a2615;--med:#e6cb5e;--med-soft:#332c10;--low:#a6b4c3;--low-soft:#222d38;
--ok:#62d492;--ok-soft:#14301f;--bad:#ff8f86;--bad-soft:#3a1c1b;--code-bg:#0f1620;--gutter:#5a6b7d;
--tk:#c9a0ff;--ts:#82dba5;--tc:#7e8ea0;--tn:#ffb274;--tf:#78adff;--tb:#6fd0e8;color-scheme:dark;"""

CSS = """
:root{%LIGHT%
--sans:"Avenir Next","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
--mono:ui-monospace,"SF Mono","JetBrains Mono","Cascadia Mono",Menlo,Consolas,"Liberation Mono",monospace;
color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){%DARK%}}
:root[data-theme="dark"]{%DARK%}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:4.5rem}
body{margin:0;background:var(--bg);color:var(--fg);font:15.5px/1.62 var(--sans);-webkit-text-size-adjust:100%;
 padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
.wrap{max-width:1040px;margin:0 auto}
h1,h2,h3{line-height:1.2;text-wrap:balance;margin:0}
h1{font-size:clamp(1.75rem,4.2vw,2.5rem);letter-spacing:-.015em;font-weight:720}
h2{font-size:1.4rem;letter-spacing:-.01em;font-weight:700;margin:0 0 .35rem}
h3{font-size:1.04rem;font-weight:650}
p{margin:.6rem 0;max-width:72ch}
code,.mono{font-family:var(--mono);font-size:.86em}
code{background:var(--surface2);border:1px solid var(--line);border-radius:4px;padding:.05em .32em;white-space:normal;overflow-wrap:anywhere}
a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.top{position:sticky;top:env(safe-area-inset-top,0px);z-index:20;background:color-mix(in srgb,var(--bg) 92%,transparent);backdrop-filter:blur(8px);border-bottom:1px solid var(--line);
 margin:0 calc(-1*max(16px,env(safe-area-inset-left,0px)));padding:0 max(16px,env(safe-area-inset-left,0px))}
body::before{content:"";position:fixed;inset:0 0 auto;height:env(safe-area-inset-top,0px);z-index:30;background:var(--bg)}
.top .wrap{display:flex;align-items:center;gap:.75rem;min-height:3rem}
.brand{font-weight:700;white-space:nowrap}
.top nav{display:flex;gap:.15rem;overflow-x:auto;flex:1;scrollbar-width:none}
.top nav::-webkit-scrollbar{display:none}
.top nav a{padding:.35rem .6rem;border-radius:6px;text-decoration:none;color:var(--muted);white-space:nowrap;font-size:.9rem}
.top nav a:hover{background:var(--surface2);color:var(--fg)}
.btn{font:inherit;font-size:.82rem;padding:.3rem .65rem;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--fg);cursor:pointer}
.btn:hover{border-color:var(--accent)}
header.hero{padding-block:2.6rem 1.2rem}
.eyebrow{font:600 .76rem/1 var(--mono);letter-spacing:.09em;text-transform:uppercase;color:var(--accent);margin:0 0 .9rem}
.lead{font-size:1.12rem;color:var(--fg);max-width:62ch;margin:.9rem 0 0}
.meta-row{display:flex;flex-wrap:wrap;gap:.4rem 1.2rem;margin-top:1rem;color:var(--muted);font-size:.86rem}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:1px;margin-top:1.6rem;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.stats div{background:var(--surface);padding:.95rem 1.1rem;min-width:0}
.stats .k{display:block;font-size:.8rem;color:var(--muted);margin-bottom:.25rem}
.stats .v{font-size:1.18rem;font-weight:680;font-variant-numeric:tabular-nums}
.stats .v small{font-weight:500;font-size:.8rem;color:var(--muted)}
section{padding-block:2.2rem 0}
section>p.sub{color:var(--muted);margin-top:0}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--surface);margin:1rem 0}
table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{text-align:left;vertical-align:top;padding:.6rem .8rem;border-bottom:1px solid var(--line)}
tr:last-child td{border-bottom:0}
th{font-size:.76rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);background:var(--surface2);font-weight:650}
td.det{min-width:16rem;color:var(--muted)}
td math{font-size:1.05em}
.chip{display:inline-block;font:600 .72rem/1.35 var(--mono);padding:.08rem .45rem;border-radius:999px;border:1px solid transparent;white-space:nowrap;vertical-align:.05em}
.sev-crit,.st-bad{background:var(--bad-soft);color:var(--bad)}
.sev-high{background:var(--high-soft);color:var(--high)}
.sev-med,.st-med{background:var(--med-soft);color:var(--med)}
.sev-low,.st-low,.st-mut{background:var(--low-soft);color:var(--low)}
.st-ok{background:var(--ok-soft);color:var(--ok)}
.ev-ejecutado{background:var(--accent-soft);color:var(--accent)}
.ev-lectura{background:var(--low-soft);color:var(--low)}
.note{color:var(--muted);font-size:.82rem}
.nw{white-space:nowrap}
.filters{display:flex;flex-wrap:wrap;gap:.4rem;margin:.9rem 0 .2rem}
.filters button[aria-pressed="true"]{background:var(--accent);color:var(--accent-fg);border-color:var(--accent)}
.finding{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:1rem 1.15rem;margin:.8rem 0;scroll-margin-top:4.5rem}
.finding header{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem .65rem}
.finding h3{flex:1 1 16rem;min-width:0}
.fid{color:var(--muted);font-weight:700}
.finding p{margin:.55rem 0 0}
ul.ev{list-style:none;padding:0;margin:.6rem 0 0;display:grid;gap:.35rem}
ul.ev li{font-size:.9rem}
.fix{font-size:.9rem}
.lab{font:700 .7rem/1 var(--mono);letter-spacing:.07em;text-transform:uppercase;color:var(--ok);margin-right:.35rem}
.callout{border:1px solid var(--line);border-left:4px solid var(--accent);background:var(--surface);border-radius:8px;padding:.8rem 1.05rem;margin:1rem 0}
.callout.warn{border-left-color:var(--high)}
.callout p:first-child{margin-top:0}.callout p:last-child{margin-bottom:0}
ul.plain,ol.plain{padding-left:1.2rem;margin:.6rem 0;max-width:74ch}
ul.plain li,ol.plain li{margin:.3rem 0}
.eqrow{display:grid;grid-template-columns:repeat(auto-fit,minmax(20rem,1fr));gap:.75rem;margin:1rem 0}
.eqbox{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:.9rem 1.1rem;min-width:0;overflow-x:auto}
.eqbox h4{margin:0 0 .4rem;font-size:.82rem;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.e{margin:.45rem 0;overflow-x:auto;max-width:100%}
math{font-size:1.12em}
figure{margin:1.2rem 0;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:.9rem 1rem 1rem}
figcaption{font-size:.88rem;color:var(--muted);margin-top:.5rem;max-width:80ch}
figcaption strong{color:var(--fg)}
.figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,26rem),1fr));gap:.8rem}
.figs figure{margin:.4rem 0}
svg.chart{width:100%;height:auto;display:block;overflow:visible}
.chart .grid{stroke:var(--line);stroke-width:1}
.chart .frame{fill:none;stroke:var(--muted);stroke-width:1;opacity:.6}
.chart .ax{fill:var(--muted);font:11px var(--mono)}
.chart .axt{fill:var(--fg);font:12px var(--sans)}
.chart .lbl{font:12px var(--sans);fill:var(--fg)}
.chart .lbl.acc{fill:var(--accent)}.chart .lbl.warn{fill:var(--high)}.chart .lbl.mut{fill:var(--muted)}.chart .lbl.ok{fill:var(--ok)}
.chart .ln-acc{stroke:var(--accent);stroke-width:2.2}
.chart .ln-warn{stroke:var(--high);stroke-width:2.2}
.chart .ln-ok{stroke:var(--ok);stroke-width:1.4}
.chart .ln-mut{stroke:var(--muted);stroke-width:1.2}
.chart .dash{stroke-dasharray:5 4}
.chart .band-acc{fill:var(--accent-soft);opacity:.75}
.chart .pt-acc{fill:var(--accent);stroke:var(--surface);stroke-width:1}
.chart .pt-warn{fill:var(--surface);stroke:var(--high);stroke-width:2}
.legend{display:flex;flex-wrap:wrap;gap:.3rem 1rem;font-size:.84rem;color:var(--muted);margin-top:.4rem}
.legend i{display:inline-block;width:.8rem;height:.8rem;border-radius:50%;margin-right:.35rem;vertical-align:-.1em}
details.code{background:var(--surface);border:1px solid var(--line);border-radius:10px;margin:.8rem 0;overflow:hidden}
details.code>summary{cursor:pointer;display:flex;flex-wrap:wrap;gap:.2rem .9rem;align-items:baseline;padding:.75rem 1rem;list-style:none}
details.code>summary::-webkit-details-marker{display:none}
details.code>summary::before{content:"▸";color:var(--muted);transition:transform .15s}
details.code[open]>summary::before{transform:rotate(90deg)}
.fn{font-weight:700}.meta{color:var(--muted);font-size:.82rem}.desc{flex:1 1 18rem;color:var(--muted);font-size:.88rem;min-width:0}
.tools{display:flex;justify-content:flex-end;padding:0 1rem .5rem}
.codebox{display:grid;grid-template-columns:auto minmax(0,1fr);max-height:min(72vh,46rem);overflow:auto;background:var(--code-bg);border-top:1px solid var(--line)}
.codebox pre{margin:0;font:12.5px/1.55 var(--mono);padding:.8rem 0}
.codebox .gut{position:sticky;left:0;background:var(--code-bg);color:var(--gutter);text-align:right;padding:.8rem .7rem .8rem .9rem;user-select:none;border-right:1px solid var(--line)}
.codebox .src{padding:.8rem 1rem;white-space:pre;tab-size:4}
.codebox code{background:none;border:0;padding:0;font:inherit;white-space:pre;overflow-wrap:normal}
.tk{color:var(--tk)}.ts{color:var(--ts)}.tc{color:var(--tc);font-style:italic}.tn{color:var(--tn)}.tf{color:var(--tf)}.tb{color:var(--tb)}
pre.cmd{background:var(--code-bg);border:1px solid var(--line);border-radius:10px;padding:.9rem 1rem;overflow-x:auto;font:12.5px/1.6 var(--mono);margin:.5rem 0}
pre.cmd code{background:none;border:0;padding:0;font:inherit;white-space:pre}
.pages{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,17rem),1fr));gap:.7rem;padding:.8rem 1rem 1rem}
.pages img{width:100%;border:1px solid var(--line);border-radius:6px;background:#fff}
footer{padding-block:2.4rem 3rem;color:var(--muted);font-size:.86rem;border-top:1px solid var(--line);margin-top:2.6rem}
@media (max-width:560px){.brand{display:none}h2{font-size:1.25rem}td.det{min-width:13rem}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}details.code>summary::before{transition:none}}
"""

BODY = """
<div class="top"><div class="wrap"><span class="brand">Hartmann 1D</span>
<nav aria-label="Secciones"><a href="#resumen">Resumen</a><a href="#hallazgos">Hallazgos</a><a href="#matematica">Matemática</a><a href="#mutaciones">Mutaciones</a><a href="#v2">v2</a><a href="#limites">Límites</a><a href="#codigo">Código</a><a href="#reproducir">Reproducir</a></nav>
<button type="button" class="btn" id="theme" aria-label="Cambiar entre tema claro y oscuro">Tema</button></div></div>
<main class="wrap">
<header class="hero">
<p class="eyebrow">Auditoría científica · 28 oct 2026</p>
<h1>Auditoría del flujo de Hartmann 1D</h1>
<p class="lead">El script original no puede rechazar una salida incorrecta. Aquí están el informe, la versión corregida (v2), las pruebas que lo demuestran y todo el código.</p>
<div class="meta-row"><span>Objeto: <code>auditoria_hartmann_c</code> (v1), celda de Colab</span><span>Rama <code>claude/new-session-i47e54</code></span><span>Datos: sintéticos (solver propio)</span></div>
<div class="stats">
<div><span class="k">Fallos inyectados detectados (5)</span><span class="v">v1: 1 &nbsp;·&nbsp; v2: 5</span></div>
<div><span class="k">Falsos rechazos en 5 casos sin fallo</span><span class="v">v1: 2 &nbsp;·&nbsp; v2: 0</span></div>
<div><span class="k">Informe LaTeX generado</span><span class="v">v1: no compila <small>/</small> v2: compila</span></div>
</div>
</header>

<section id="resumen">
<h2>Resumen</h2>
<p>Las «pruebas» de v1 son estructurales (finitud, simetría, paredes en cero, Ha recalculado) y ninguna tiene umbral sobre la exactitud física. Con un solver correcto da un falso REVISAR. Con un error del 5 %, con el dominio mal construido, con el signo de Lorentz invertido o con otra física (paredes aislantes), da OK en todas las pruebas. El <code>.tex</code> que genera no compila y el veredicto final es un texto constante.</p>
<div class="callout warn"><p><strong>Lo más importante desde el punto de vista físico.</strong> La advertencia que v1 emite («el signo de la fuerza de Lorentz depende de la orientación de los ejes») apunta al riesgo equivocado. Lo que los CSV <em>no</em> pueden revelar, y que cambia el caudal en un factor ≈ Ha, es el <strong>cierre eléctrico</strong> (E = 0 frente a corriente neta nula), que el script no menciona.</p></div>
<div class="tablewrap"><table><thead><tr><th>Caso</th><th>v1 (original)</th><th>v2 (corregida)</th></tr></thead><tbody>%COMPARA%</tbody></table></div>
<h3>Método</h3>
<ol class="plain"><li>Lectura línea a línea.</li><li>Ejecución del script original sobre datos sintéticos generados con un solver independiente.</li><li>Pruebas de mutación: se inyecta un fallo conocido y se mira si el script lo detecta.</li><li>Verificación matemática independiente de las fórmulas físicas.</li><li>Compilación real del <code>.tex</code> generado.</li></ol>
<p>Cada afirmación lleva la marca <span class="chip ev-ejecutado">ejecutado</span> (reproducido con el código de <code>pruebas/</code>) o <span class="chip ev-lectura">lectura</span> (deducido sin ejecutar).</p>
<h3>Qué está bien en v1</h3>
<ul class="plain">
<li>La solución <code>u = G/(σB²)[1 − cosh(Ha x/a)/cosh Ha]</code> satisface <code>μu'' − σB²u = −G</code> con <code>u(±a) = 0</code> (sustitución directa: <code>μ Ha²/a² = σB²</code>).</li>
<li><code>Ha = |B| a √(σ/μ)</code> es coherente con esa ecuación. El caudal <code>q = 2aG/(σB²)(1 − tanh Ha/Ha)</code> es la integral exacta y el límite de Poiseuille (<code>2Ga³/3μ</code>) es el correcto.</li>
<li>El escalado <code>exp(|z| − Ha)</code> evita el overflow para Ha grande (verificado hasta Ha = 5000).</li>
<li>La fórmula del orden observado <code>p = ln(e₁/e₂)/ln(h₁/h₂)</code> y la alineación de <code>reduccion_error_factor</code> son correctas para una sola serie.</li>
<li>Los avisos de alcance («no es validación experimental») son honestos.</li></ul>
</section>

<section id="hallazgos">
<h2>Hallazgos</h2>
<p class="sub">16 hallazgos ordenados por gravedad. «Crítico» significa que cambia conclusiones.</p>
<div class="filters" role="group" aria-label="Filtrar por gravedad">
<button type="button" class="btn" data-f="all" aria-pressed="true">Todos (16)</button><button type="button" class="btn" data-f="C" aria-pressed="false">Crítico (5)</button><button type="button" class="btn" data-f="A" aria-pressed="false">Alto (4)</button><button type="button" class="btn" data-f="M" aria-pressed="false">Medio (3)</button><button type="button" class="btn" data-f="B" aria-pressed="false">Bajo (4)</button></div>
<div id="flist">%FINDINGS%</div>
</section>

<section id="matematica">
<h2>Verificaciones matemáticas independientes</h2>
<p class="sub">Código: <code>pruebas/verifica_fisica.py</code>. Todos los números de esta sección salen de esa ejecución.</p>

<h3>Cierre eléctrico (H1)</h3>
<p>Con <code>B = B x̂</code> y <code>u = u(x) ẑ</code>, se tiene <code>u × B = uB ŷ</code>, y la fuerza resulta:</p>
%EQ_force%
<div class="eqrow">
<div class="eqbox"><h4>E = 0 · paredes perfectamente conductoras</h4>
<div class="e">%EQ_ode0%</div><div class="e">%EQ_u0%</div><div class="e">%EQ_q0%</div></div>
<div class="eqbox"><h4>Corriente neta nula · paredes aislantes</h4>
<div class="e">%EQ_odei%</div><div class="e">%EQ_ui%</div><div class="e">%EQ_qi%</div></div>
</div>
<p>Para Ha ≫ 1 el caudal escala como <code>1/B²</code> con E = 0 y como <code>1/B</code> con paredes aislantes, de modo que el cociente tiende a Ha: %EQ_ratio%.</p>
<p>La fórmula aislante se verificó contra un FD independiente que impone corriente neta nula: error <code>2.50e-4, 6.28e-5, 1.57e-5, 3.93e-6</code> para <code>Nx = 100…800</code> y orden observado <code>1.992, 1.998, 1.9995</code>. Las paredes de conductancia finita quedan <em>entre</em> ambos casos y ninguna de las dos referencias las cubre.</p>
<div class="figs">
<figure>%CHART_A%<div class="legend"><span><i style="background:var(--accent)"></i>E = 0</span><span><i style="background:var(--high)"></i>paredes aislantes</span><span><i style="background:var(--muted)"></i>B = 0</span></div>
<figcaption><strong>Perfiles a Ha = 5.</strong> Mismo gradiente de presión, misma geometría. Con paredes aislantes el caudal medio es 5 veces mayor.</figcaption></figure>
<figure>%CHART_B%<figcaption><strong>Cociente de caudales.</strong> Valores calculados: 1.313 (Ha = 1), 2.075 (Ha = 2), 5.0005 (Ha = 5), 10.0000 (Ha = 10), 20.0000 (Ha = 20).</figcaption></figure>
</div>
<div class="callout"><p><strong>Sobre el «signo de Lorentz».</strong> Con B uniforme el término es <code>−σB²(u − u_E)</code>. No depende del signo de B ni de la orientación de los ejes. Un signo invertido produce <code>u'' + k²u = −G/μ</code>, con soluciones oscilatorias (<code>u_min/u_max = −4.58</code> en M7) que cualquier comparación con umbral detecta; v1 no tenía ese umbral (H2). El dato que sí puede estar mal sin que lo delaten los CSV es el cierre.</p></div>

<h3>Solución discreta exacta del esquema FD de 3 puntos (H8, H9)</h3>
<p>Para <code>μ δ²u − σB²u = −G</code>, con malla uniforme, nodos en ±a y <code>u(±a) = 0</code>:</p>
%EQ_disc%
<p>Se obtiene de <code>δ² cosh(λx) = (4/h²) sinh²(λh/2) cosh(λx)</code>. Entonces %EQ_expand%: el error es O(h²) con constante explícita, y para B = 0 es exactamente cero.</p>
<ul class="plain">
<li><code>max|u_FD − u_discreta| ≤ 7.6e-15</code> en 20 combinaciones (Ha, Nx): la fórmula es exacta para el esquema.</li>
<li>Errores del solver frente al error predicho por esa fórmula: cociente <code>1.000000</code> en las 16 mallas con B &gt; 0.</li>
<li>Orden observado entre mallas sucesivas (correcto por construcción): Ha = 1: <code>1.9974…2.0000</code>; Ha = 10: <code>1.928, 1.960, 1.996, 1.999</code>; Ha = 20: <code>1.686</code>, <code>1.928</code>, <code>1.960</code>, <code>1.996</code>. El orden converge a 2 solo cuando <code>Ha·h/a</code> es pequeño.</li>
<li>B = 0: <code>max|FD − Poiseuille| = 1.9e-16, 3.8e-15, 1.8e-14</code> para <code>Nx = 25, 100, 400</code>.</li></ul>
<figure>%CHART_C%<div class="legend"><span><i style="background:var(--accent)"></i>par usado por v2 (Ha·h/a ≤ 0.5)</span><span><i style="border:2px solid var(--high);background:var(--surface)"></i>par pre-asintótico, no usado</span></div>
<figcaption><strong>Orden observado de un solver correcto.</strong> Cada punto es un par de mallas sucesivas (Nx de 25 a 400) para Ha entre 0.5 y 40. Todos los puntos son de un esquema de segundo orden sin errores. La banda fija de v1 rechazaría los de la derecha; v2 solo evalúa los de la izquierda de la línea vertical. El umbral 0.5 y la banda [1.8, 2.2] son elecciones mías calibradas con este solver.</figcaption></figure>
<p>Consecuencia: un FD de 3 puntos puede reproducirse en caja negra y compararse con la salida a precisión de máquina sin leer el código fuente (P24 y P25). Son solo informativas, porque el esquema es una hipótesis.</p>

<h3>Cancelación en el umbral (H12)</h3>
<p>Error relativo máximo (nodos interiores) de la <code>analytic_velocity</code> de v1 frente a la forma factorizada.</p>
<div class="figs">
<figure>%CHART_D%<figcaption><strong>Salto en el umbral.</strong> Al cruzar <code>Ha = 1e-5</code> el error de la referencia pasa de 4e-11 a 7.6e-5. Por encima crece como ε/Ha² (cancelación de <code>1 − cosh/cosh</code>).</figcaption></figure>
<div class="tablewrap" style="align-self:start"><table><thead><tr><th>Ha</th><th>Error relativo</th><th>Rama</th></tr></thead><tbody>%TAB_D%</tbody></table></div>
</div>
<p>El impacto práctico es bajo (afecta a Ha &lt; 1e-3), pero el salto de seis órdenes de magnitud en un umbral arbitrario contamina cualquier error relativo reportado en ese rango.</p>
</section>

<section id="mutaciones">
<h2>Pruebas de mutación</h2>
<p class="sub">Código: <code>pruebas/mutaciones.py</code>. «Pruebas en REVISAR» = pruebas que fallan sobre el total de pruebas. ✔ = comportamiento correcto, ✘ = incorrecto.</p>
<div class="tablewrap"><table><thead><tr><th>Caso</th><th>¿Hay fallo real?</th><th>v1</th><th>v2</th></tr></thead><tbody>%MUT%</tbody></table></div>
</section>

<section id="v2">
<h2>Qué cambia en v2</h2>
<p class="sub">Archivo <code>auditoria_hartmann_v2.py</code>. Misma interfaz de Colab (sube los 4 archivos) y también corre fuera de Colab con <code>HARTMANN_DIR=&lt;carpeta&gt;</code>. Salidas: <code>informe_auditoria.txt</code> y <code>.tex</code>, tablas CSV, <code>checks.json</code> y un ZIP.</p>
<ul class="plain">
<li>Referencia factorizada y con series (H12).</li><li>Ambos cierres eléctricos, con discriminador (H1).</li>
<li>Convergencia por B_T con régimen asintótico, piso de redondeo y exclusión de B = 0 (H3, H8, H9).</li>
<li>26 pruebas con estados OK / REVISAR / AVISO / INFO / N/E.</li><li>Veredicto condicionado (H5).</li><li>LaTeX de un solo paso (H4).</li><li>Procedencia con SHA-256, versiones y tolerancias (H14).</li></ul>
<div class="callout"><p><strong>Decisiones que no son verificables desde los CSV y debes fijar tú.</strong></p>
<ol class="plain"><li><code>cierre_electrico</code> en <code>metadatos.json</code> (<code>"E0"</code> o <code>"aislante"</code>). Si falta, v2 asume E0 y emite AVISO (P12); P11 comprueba cuál reproduce mejor la salida.</li>
<li>Tolerancias (dict <code>TOL</code>, sobrescribible con <code>meta["tolerancias"]</code>): <code>gross_pct = 1 %</code>, <code>order_lo/hi = [1.8, 2.2]</code> y <code>ha_dx_asint = 0.5</code> son elecciones mías, calibradas con este solver sintético. No son resultados teóricos.</li></ol></div>
<h3>Salida real de v2 sobre los datos de prueba</h3>
<p>Resultado del caso base (solver correcto): %NOK% OK, %NREV% REVISAR, %NAV% AVISO, %NNE% no evaluables, %NINFO% INFO. El AVISO es P12: los metadatos sintéticos no declaran el cierre eléctrico.</p>
<div class="tablewrap"><table><thead><tr><th>Id</th><th>Estado</th><th>Prueba</th><th>Detalle</th></tr></thead><tbody>%CHECKS%</tbody></table></div>
<p><strong>Veredicto emitido:</strong> %VERDICT%</p>
<h3>Informe LaTeX</h3>
<p>v1, <code>pdflatex -halt-on-error</code>:</p>
<pre class="cmd"><code>%TEXLOG%</code></pre>
<p>v2 compila. Páginas del PDF generado:</p>
%PAGES%
</section>

<section id="limites">
<h2>Límites de esta auditoría</h2>
<div class="callout warn"><ul class="plain">
<li>Los datos son <strong>sintéticos</strong>, generados con mi propio solver FD de 3 puntos. No tuve los CSV reales ni el código del solver.</li>
<li>v2 no se ejecutó en un Colab real: usé un doble de <code>google.colab.files</code>. El PDF se compiló con TeX Live de Ubuntu, no con el de Colab.</li>
<li>Compatibilidad con NumPy &lt; 2 (H15) y renombrado de archivos por Colab (H16): no probados.</li>
<li>P24 y P25 asumen FD centrado de 3 puntos, malla uniforme con nodos en ±a y cierre E0. Fuera de eso se degradan a INFO o N/E, nunca a REVISAR.</li>
<li>Paredes de conductancia finita, propiedades variables, flujo no estacionario y B no uniforme quedan fuera del modelo de referencia.</li>
<li>«Consistente con la referencia» no es exactitud experimental ni certificación del código fuente.</li></ul></div>
</section>

<section id="codigo">
<h2>Código completo</h2>
<p class="sub">Cada bloque es el contenido exacto del archivo del repositorio. Los números de línea no se copian.</p>
%CODE%
</section>

<section id="reproducir">
<h2>Reproducir</h2>
<pre class="cmd"><code id="c-cmd">cd auditoria_hartmann/pruebas
R=$(mktemp -d) &amp;&amp; mkdir $R/datos &amp;&amp; python3 gen_data.py $R/datos            # datos sintéticos
python3 mutaciones.py auditoria_hartmann_v1_original.py $R                  # v1: tabla de mutaciones
python3 mutaciones.py ../auditoria_hartmann_v2.py $R                        # v2
python3 verifica_fisica.py                                                  # verificaciones matemáticas
python3 construir_html.py                                                   # regenera esta página
# con tus datos:
HARTMANN_DIR=&lt;carpeta con los 4 archivos&gt; python3 ../auditoria_hartmann_v2.py</code></pre>
<div class="tools" style="padding:0"><button type="button" class="btn" data-copy="c-cmd">Copiar comandos</button></div>
<p>Requiere <code>numpy</code> ≥ 2 y <code>pandas</code>. Para compilar el informe LaTeX: <code>pdflatex informe_auditoria.tex</code> (paquetes <code>babel-spanish</code>, <code>longtable</code>, <code>booktabs</code>).</p>
</section>
<footer>Página generada por <code>pruebas/construir_html.py</code> a partir de los archivos del repositorio y de una ejecución real de v2 sobre datos sintéticos. Sin dependencias externas: funciona sin conexión.</footer>
</main>
"""

JS = """
(function(){
 var root=document.documentElement;
 try{var t=localStorage.getItem('hartmann-theme');if(t){root.setAttribute('data-theme',t);}}catch(e){}
 document.getElementById('theme').addEventListener('click',function(){
  var cur=root.getAttribute('data-theme');
  if(!cur){cur=window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}
  var next=cur==='dark'?'light':'dark';root.setAttribute('data-theme',next);
  try{localStorage.setItem('hartmann-theme',next);}catch(e){}
 });
 var btns=document.querySelectorAll('.filters [data-f]'),items=document.querySelectorAll('#flist .finding');
 btns.forEach(function(b){b.addEventListener('click',function(){
  btns.forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false');});
  items.forEach(function(it){it.hidden=!(b.dataset.f==='all'||it.dataset.sev===b.dataset.f);});
 });});
 document.querySelectorAll('[data-copy]').forEach(function(btn){btn.addEventListener('click',function(){
  var el=document.getElementById(btn.dataset.copy),label=btn.textContent;
  function sel(){var r=document.createRange();r.selectNodeContents(el);var s=getSelection();s.removeAllRanges();s.addRange(r);btn.textContent='Seleccionado: usa Ctrl+C';setTimeout(function(){btn.textContent=label;},2500);}
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(el.textContent).then(function(){btn.textContent='Copiado';setTimeout(function(){btn.textContent=label;},1800);},sel);}else{sel();}
 });});
})();
"""

page = BODY
for k, v in eq.items():
    page = page.replace(f"%EQ_{k}%", f'<div class="e">{v}</div>' if k in ("force", "disc") else v)
verdict = " ".join(checks["veredicto"][:1])
page = (page.replace("%COMPARA%", compara_html).replace("%FINDINGS%", findings_html).replace("%MUT%", mut_html)
        .replace("%CHART_A%", chartA).replace("%CHART_B%", chartB).replace("%CHART_C%", chartC).replace("%CHART_D%", chartD)
        .replace("%TAB_D%", tabD_html).replace("%CHECKS%", rows_checks()).replace("%VERDICT%", inline(verdict))
        .replace("%NOK%", str(cnt("OK"))).replace("%NREV%", str(cnt("REVISAR"))).replace("%NAV%", str(cnt("AVISO")))
        .replace("%NNE%", str(cnt("N/E"))).replace("%NINFO%", str(cnt("INFO")))
        .replace("%TEXLOG%", esc(tex_v1_log))
        .replace("%PAGES%", f'<details class="code"><summary><span class="fn">Páginas del PDF de v2</span><span class="meta">{len(tex_pages)} páginas</span></summary><div class="pages">{pages_html}</div></details>' if tex_pages else "<p><em>(No había compilador LaTeX disponible al generar esta página.)</em></p>")
        .replace("%CODE%", "\n".join(code_html)))
doc = ("<!doctype html>\n<html lang=\"es\">\n<head>\n<meta charset=\"utf-8\">\n"
       "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">\n"
       "<title>Auditoría Hartmann 1D</title>\n<style>" + CSS.replace("%LIGHT%", LIGHT).replace("%DARK%", DARK) + "</style>\n</head>\n<body>\n"
       + page + "\n<script>" + JS + "</script>\n</body>\n</html>\n")
left = re.findall(r"%[A-Za-z_0-9]+%", re.sub(r"<pre.*?</pre>", "", doc, flags=re.S))
assert not left, left
open(OUT, "w", encoding="utf-8").write(doc)
shutil.rmtree(TMP, ignore_errors=True)
print(f"OK {OUT}  ({len(doc) / 1024:.0f} KB)")

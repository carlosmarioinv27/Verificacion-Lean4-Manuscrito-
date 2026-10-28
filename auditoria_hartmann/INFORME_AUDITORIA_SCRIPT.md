# Auditoría del script `auditoria_hartmann_c` (v1) y versión corregida (v2)

**Objeto auditado:** celda de Colab que audita las salidas (`perfiles.csv`, `convergencia.csv`, `metadatos.json`, `resumen.csv`) de un solver de flujo de Hartmann 1D contra la solución analítica.
**Método:** (i) lectura línea a línea; (ii) ejecución del script original sobre datos sintéticos generados con un solver independiente; (iii) pruebas de mutación (inyectar un fallo conocido y ver si el script lo detecta); (iv) verificación matemática independiente de las fórmulas físicas; (v) compilación real del `.tex` generado.
Cada afirmación abajo está marcada **[ejecutado]** (reproducido con código en `pruebas/`) o **[lectura]** (deducido sin ejecutar).

---

## 0. Resumen ejecutivo

El script **no puede rechazar una salida incorrecta**: sus "pruebas" son estructurales (finitud, simetría, paredes en cero, Ha recalculado) y ninguna tiene umbral sobre la exactitud física. Con un solver correcto da un falso `REVISAR`; con un solver con un error del 5 %, con el dominio mal construido, con el signo de Lorentz invertido o con otra física (paredes aislantes), da `OK` en todas las pruebas. Además, el `.tex` que genera no compila y el veredicto final es un texto constante.

Lo más importante desde el punto de vista físico: la advertencia que el script emite ("el signo de la fuerza de Lorentz depende de la orientación de los ejes") apunta al riesgo equivocado. Lo que los CSV **no** pueden revelar y que cambia el caudal en un factor ≈ Ha es el **cierre eléctrico** (E = 0 vs. corriente neta nula), que el script no menciona.

| | v1 (original) | v2 (corregida) |
|---|---|---|
| Solver correcto, `convergencia.csv` con varios B | **falso REVISAR** (órdenes `1.57, −32.59, 2.00`) | OK |
| Solver correcto, malla con nº par de nodos | **falso REVISAR** (simetría `nan`) | OK |
| Error del 5 % en la solución | **no detectado** | detectado (P10, P15, P17) |
| Dominio mal construido (malla en ±0.9a, u=0 en extremos) | **no detectado** | detectado (P03, P08, P10, P16) |
| Otra física (aislante) con cierre no declarado | **no detectado** | detectado (P08, P10, P11, P17) |
| Signo de Lorentz invertido en el solver | **no detectado** | detectado (P07, P10, P15, P16) |
| Física aislante **declarada** en metadatos | OK (sin saber qué mide) | OK, y verifica contra la referencia aislante |
| `.tex` generado | **no compila** (`! Missing $ inserted`) | compila (PDF de 4 págs.) |

---

## 1. Qué está bien en v1 **[ejecutado / verificado a mano]**

- La solución `u = G/(σB²)[1 − cosh(Ha x/a)/cosh Ha]` satisface `μu'' − σB²u = −G` con `u(±a)=0` (sustitución directa: `μ Ha²/a² = σB²`).
- `Ha = |B| a √(σ/μ)` es coherente con esa ecuación; el caudal `q = 2aG/(σB²)(1 − tanh Ha/Ha)` es la integral exacta; el límite de Poiseuille (`2Ga³/3μ`) es el correcto.
- El escalado `exp(|z|−Ha)` evita el overflow para Ha grande (verificado hasta Ha = 5000).
- La fórmula del orden observado `p = ln(e₁/e₂)/ln(h₁/h₂)` y la alineación de `reduccion_error_factor` son correctas *para una sola serie*.
- Los avisos de alcance ("no es validación experimental") son honestos.

---

## 2. Hallazgos

Severidad: **C** = cambia conclusiones · **A** = alto · **M** = medio · **B** = bajo.

| # | Sev. | Hallazgo | Evidencia | v2 |
|---|---|---|---|---|
| H1 | C | **Cierre eléctrico no declarado.** La referencia es E = 0 (`μu'' − σB²u = −G`). Con paredes aislantes (corriente neta nula) es `μu'' − σB²(u − ⟨u⟩) = −G`. Los CSV no distinguen. | **[ejecutado]** §3.1: cociente de caudales aislante/E=0 = 1.31 (Ha=1), 2.07 (Ha=2), 5.0005 (Ha=5), 10.0000 (Ha=10), 20.0000 (Ha=20). Mutación M3: v1 → 0/7 pruebas en REVISAR. | P11, P12; clave `cierre_electrico` |
| H2 | C | **Sin umbrales de exactitud.** Ninguna prueba compara el error con una cota. `error_relativo_max_pct`, `error_u_max_pct`, `error_q_pct` se calculan y solo se imprimen. | **[ejecutado]** M1 (u·1.05): 0/7. M2 (dominio ±0.9a): 0/7. M7 (signo de Lorentz invertido, `u_min/u_max = −4.58`): 0/7. | P10, P17 |
| H3 | C | **Convergencia sin agrupar por `B_T`.** `convergencia.csv` tiene columna `B_T`, pero se ordena solo por `Nx` y se calculan órdenes entre filas de campos distintos. | **[ejecutado]** Solver correcto, 5 campos: órdenes `1.5705, −32.5919, 2.0000` → `REVISAR`. Con un solo B: OK. | Agrupación por B_T (P20) |
| H4 | C | **`.tex` no compila.** `latex_escape` usa cadenas *raw* con barra doble (`r'\\'`, `r'\\&'`, `r'\\_'`…): produce `\\_` = salto de línea + `_`. Además escapa los `$` de las etiquetas matemáticas (`kg/m\\$\\textasciicircum{}3\\$` en el `.tex` generado) **[ejecutado]**, y el reemplazo en cascada reescaparía las llaves de `\textbackslash{}` si se corrigiera solo la barra **[lectura]**. | **[ejecutado]** `pdflatex -halt-on-error` → `! Missing $ inserted` en `l.47 …|u\\_` y sin PDF. v2: compila (4 págs.). | `tex_escape` de un solo paso |
| H5 | C | **Veredicto estático.** Las líneas 209-212 son texto constante: un `REVISAR` no cambia el veredicto. | **[ejecutado]** con 1 prueba en `REVISAR` (caso base, 5 campos) la sección 8 sigue siendo el mismo texto fijo ("Los archivos permiten auditar la consistencia numérica y física…"). | Veredicto condicionado a P-checks |
| H6 | A | **Prueba de paredes incompleta.** Comprueba `u[0]≈0` y `u[-1]≈0`, no que `x[0] = −a` y `x[-1] = +a`. Un dominio mal construido pasa. | **[ejecutado]** M2: pasa. | P03 |
| H7 | A | **Comparaciones calculadas pero no probadas:** `u_analitica` del archivo vs. recalculada (solo tabuladas); resumen vs. perfiles (u_max, q, simetría, u_min, error máx.); `dx·Nx = 2a`; `Nx` vs. nº de puntos. | **[lectura]** (líneas 87-97, 127-139). | P08, P14-P19 |
| H8 | A | **Banda de orden fija [1.7, 2.3] sin régimen asintótico.** Un esquema correcto de 2.º orden da `1.686` en el par `Nx 25→50` con Ha=20 (`Ha·h/a = 1.6 → 0.8`). | **[ejecutado]** §3.2. | P20 solo con `Ha·dx_grueso/a ≤ 0.5`; P21 informa el resto |
| H9 | A | **B=0 no tiene orden de convergencia.** Para una parábola (`u''''=0`) el esquema de 3 puntos es exacto; el "error" es redondeo (`1e-16…1e-14`, creciente con N) y el orden observado es ruido. | **[ejecutado]** §3.2. | Excluido de P20; P22 lo explica |
| H10 | M | **Simetría solo con nº impar de nodos.** `len(x) % 2 == 1` es innecesario; con malla simétrica de nº par la simetría no se evalúa y `NaN < tol` da `REVISAR`. | **[ejecutado]** M4: `Máxima diferencia = nan`. | Basta `x ≈ −x[::-1]` |
| H11 | M | **Tolerancias absolutas** (`1e-10 m/s`) que no escalan con `u_max`. | **[lectura]** | Relativas a `u_max` |
| H12 | M | **Cancelación en la referencia cerca del umbral `Ha<1e-5`.** Al cruzar el umbral, el error relativo máximo de la referencia salta de `4e-11` (rama Poiseuille) a `7.6e-5` (rama cosh: `1 − cosh/cosh` resta números ≈ 1). | **[ejecutado]** §3.3. | Forma factorizada (error ≤ 1.5e-15 vs. 80 dígitos en Ha ∈ [1e-12, 300]) y series para el caudal |
| H13 | B | `Propiedades viscosas` con tolerancia `1e-10` relativa: cualquier tabla de propiedades con 4 cifras (p. ej. `μ/ν` vs. `ρ` con 0.14 % de diferencia) da `REVISAR`. Es un rechazo legítimo, pero la tolerancia debería ligarse a las cifras de las constantes. | **[ejecutado]** M5 | `prop_rel` ajustable |
| H14 | B | "Reproducible" sin procedencia: no registra hashes de entrada, versiones ni tolerancias. | **[lectura]** | SHA-256, versiones, tolerancias, `checks.json` |
| H15 | B | `np.trapezoid` requiere NumPy ≥ 2.0. | **[lectura]** (no probado con NumPy < 2) | `getattr(np, "trapezoid", np.trapz)` |
| H16 | B | Colab renombra re-subidas (`perfiles (1).csv`) y el script falla con "faltan archivos". | **[lectura]** (comportamiento de Colab, no probado) | Normalización del nombre |

---

## 3. Verificaciones matemáticas independientes **[ejecutado: `pruebas/verifica_fisica.py`]**

### 3.1 Cierre eléctrico (H1)

Con `B = B x̂`, `u = u(x) ẑ`: `u×B = uB ŷ`, y la fuerza `f = J×B = −σB(E_y + uB) ẑ = −σB²(u − u_E) ẑ` con `u_E = −E_y/B`.

| Cierre | Ecuación | Perfil | Caudal por ancho |
|---|---|---|---|
| `E = 0` (paredes perfectamente conductoras) | `μu'' − σB²u = −G` | `G/(σB²)[1 − cosh(Ha ξ)/cosh Ha]` | `2aG/(σB²)(1 − tanh Ha/Ha)` |
| `I_neta = 0` (paredes aislantes) | `μu'' − σB²(u − ⟨u⟩) = −G` | `G Ha/(σB²)[cosh Ha − cosh(Ha ξ)]/sinh Ha` | `2aG/(σB²)(Ha coth Ha − 1)` |

Para Ha ≫ 1 el caudal escala como `1/B²` (E=0) frente a `1/B` (aislante): cociente → Ha. La fórmula aislante se verificó contra un FD independiente que impone `I_neta = 0` (error `2.50e-4, 6.28e-5, 1.57e-5, 3.93e-6` para `Nx = 100…800`, orden observado `1.992, 1.998, 1.9995`). Las paredes de conductancia finita quedan **entre** ambos casos y ninguna de las dos referencias las cubre.

**Sobre el "signo de Lorentz":** con B uniforme, el término es `−σB²(u − u_E)`; no depende del signo de B ni de la orientación de los ejes. Un signo invertido produce `u'' + k²u = −G/μ` (soluciones oscilatorias, `u_min/u_max = −4.58` en M7) que cualquier comparación con umbral detecta; v1 no tenía ese umbral (H2). El dato que sí puede estar mal sin que lo delaten los CSV es el cierre.

### 3.2 Solución discreta exacta del esquema FD de 3 puntos (H8, H9)

Para `μ δ²u − σB²u = −G`, malla uniforme con nodos en ±a, `u(±a)=0`:

```
u_i = G/(σB²) [1 − cosh(λ x_i)/cosh(λ a)],     λ = (2/h) asinh(h k/2),   k = Ha/a
```
(se obtiene de `δ²cosh(λx) = (4/h²) sinh²(λh/2) cosh(λx)`). Entonces `λ = k[1 − (kh)²/24 + O(h⁴)]`: el error es O(h²) con constante explícita, y para B=0 es exactamente cero.

- `max|u_FD − u_discreta| ≤ 7.6e-15` en 20 combinaciones (Ha, Nx): la fórmula es exacta para el esquema.
- Errores del solver vs. error predicho por esa fórmula: cociente `1.000000` en las 16 mallas con B>0.
- Orden observado entre mallas sucesivas (correcto por construcción): Ha=1: `1.9974…2.0000`; Ha=10: `1.928, 1.960, 1.996, 1.999`; Ha=20: **`1.686`**, `1.928`, `1.960`, `1.996`. El orden converge a 2 solo cuando `Ha·h/a` es pequeño.
- B=0: `max|FD − Poiseuille| = 1.9e-16, 3.8e-15, 1.8e-14` para `Nx = 25, 100, 400`.

Consecuencia: un FD de 3 puntos puede reproducirse **en caja negra** y compararse con la salida a precisión de máquina sin leer el código fuente (P24/P25, solo informativas porque el esquema es una hipótesis).

### 3.3 Cancelación en el umbral (H12)

Error relativo máximo (nodos interiores) de la `analytic_velocity` de v1 frente a la forma factorizada:

| Ha | 1e-7 | 1e-6 | 9.9e-6 | **1.01e-5** | 1e-4 | 1e-3 | 1e-2 | 1e-1 | 1 |
|---|---|---|---|---|---|---|---|---|---|
| error | 6e-15 | 4e-13 | 4e-11 | **7.6e-5** | 7.6e-7 | 4.9e-9 | 5.9e-11 | 8e-13 | 1e-14 |

Impacto práctico bajo (afecta a Ha < 1e-3), pero el salto de 6 órdenes de magnitud en un umbral arbitrario contamina cualquier error relativo reportado en ese rango.

---

## 4. Pruebas de mutación **[ejecutado: `pruebas/mutaciones.py`]**

Líneas con ✔ = comportamiento correcto; ✘ = comportamiento incorrecto. "REVISAR" = nº de pruebas que fallan / nº de pruebas.

| Caso | ¿Hay fallo real? | v1 | v2 |
|---|---|---|---|
| base, 5 campos | no | 1/7 ✘ (falso positivo, H3) | 0/22 ✔ |
| base, 1 campo | no | 0/7 ✔ | 0/22 ✔ |
| M1: u × 1.05 | **sí** | 0/7 ✘ | 3/21 ✔ |
| M2: dominio ±0.9a | **sí** | 0/7 ✘ | 4/20 ✔ |
| M3: física aislante, cierre no declarado | **sí** | 0/7 ✘ | 4/21 ✔ |
| M4: malla simétrica con nº par de nodos | no | 1/7 ✘ (falso positivo, H10) | 0/21 ✔ |
| M5: `μ/ν` difiere de `ρ` en 0.14 % | sí (inconsistencia real) | 1/7 ✔ | 1/22 ✔ |
| M6: física aislante **declarada** | no | 0/7 (sin discriminar) | 0/21 ✔ |
| M7: signo de Lorentz invertido | **sí** | 0/7 ✘ | 4/20 ✔ |
| M9: solución exacta muestreada (otro esquema) | no | 0/7 ✔ | 0/21 ✔ (P24 → INFO) |

---

## 5. Qué cambia en v2 y qué decide cada usuario

Archivo: `auditoria_hartmann_v2.py` (misma interfaz de Colab: sube los 4 archivos; además corre fuera de Colab con `HARTMANN_DIR=<carpeta>`). Salidas: `informe_auditoria.txt/.tex`, tablas CSV, `checks.json`, ZIP.

Cambios: referencia factorizada y con series (H12); ambos cierres eléctricos con discriminador (H1); convergencia por B_T con régimen asintótico, piso de redondeo y exclusión de B=0 (H3, H8, H9); 26 pruebas con estados `OK / REVISAR / AVISO / INFO / N/E`; veredicto condicionado (H5); LaTeX de un solo paso (H4); procedencia (H14).

**Decisiones que no son verificables desde los CSV y debes fijar tú:**
1. **`cierre_electrico`** en `metadatos.json` (`"E0"` o `"aislante"`). Si falta, v2 asume E0 y emite `AVISO` (P12); P11 comprueba cuál reproduce mejor la salida.
2. **Tolerancias** (dict `TOL`, sobrescribible con `meta["tolerancias"]`): `gross_pct = 1 %`, `order_lo/hi = [1.8, 2.2]`, `ha_dx_asint = 0.5` son **elecciones mías**, calibradas con este solver sintético; no son resultados teóricos.

---

## 6. Límites de esta auditoría (lo que NO se verificó)

- Los datos son **sintéticos**, generados con mi propio solver FD de 3 puntos. No tuve tus CSV reales ni el código de tu solver.
- v2 no se ejecutó en un Colab real: usé un doble de `google.colab.files`. El PDF se compiló con TeX Live de Ubuntu, no con el de Colab.
- Compatibilidad con NumPy < 2 (H15) y renombrado de archivos por Colab (H16): no probados.
- P24/P25 asumen FD centrado de 3 puntos, malla uniforme con nodos en ±a y cierre E0; fuera de eso se degradan a `INFO`/`N/E`, nunca a `REVISAR`.
- Paredes de conductancia finita, propiedades variables, flujo no estacionario y B no uniforme quedan fuera del modelo de referencia.
- "Consistente con la referencia" no es exactitud experimental ni certificación del código fuente.

## 7. Cómo reproducir

```bash
cd auditoria_hartmann/pruebas
R=$(mktemp -d) && mkdir $R/datos && python3 gen_data.py $R/datos            # datos sintéticos
python3 mutaciones.py auditoria_hartmann_v1_original.py $R                  # v1: tabla de §4
python3 mutaciones.py ../auditoria_hartmann_v2.py $R                        # v2
python3 verifica_fisica.py                                                  # §3.1-3.3
# con tus datos:  HARTMANN_DIR=<carpeta con los 4 archivos> python3 ../auditoria_hartmann_v2.py
```
Requiere `numpy` ≥ 2 y `pandas`. Para compilar el informe: `pdflatex informe_auditoria.tex` (paquetes `babel-spanish`, `longtable`, `booktabs`).

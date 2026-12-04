# Verification audits

Carlos Mario Acevedo Carvajal · independent researcher, Cartagena, Colombia · ORCID [0009-0001-7247-1288](https://orcid.org/0009-0001-7247-1288)

This repository collects audits I carry out on mathematical and scientific work: checking that a statement says what it claims, that the evidence behind it holds, and stating plainly what was not checked.

## 1. What Lean verifies and what it does not: an audit of an AI-generated Navier–Stokes blow-up proof (December 2026)

In September 2026, OpenAI released a written proof of finite-time blow-up for the 3D Navier–Stokes equations with a smooth applied force, together with a Lean 4 formalization ([openai/NavierStokesAndEuler](https://github.com/openai/NavierStokesAndEuler)). This audit asks what that release actually establishes.

Findings, on a fresh clone at commit `f9e8bc5`:

- The Lean challenge states the Clay problem's alternatives (C) and (D) faithfully, clause by clause, including Clay's erratum on periodic pressure.
- The solution modules contain no `sorry`, no `axiom` declarations and no unsafe constructs. The 5 `sorry` tokens in the repository are all in `ComparatorChallenges/`, where they mark the open challenge statements by design.
- The 16 definitions the solution shares with the challenge are identical.
- Two mismatches between the written proof and the formalization, reported by Bastounis, Circelli and Hansen ([arXiv:2610.08144](https://arxiv.org/abs/2610.08144)), are present in the code at the files and lines they cite: Lemma 8.6 and the pressure-flux bound (10.19).

Conclusion: if the project compiles and Comparator accepts it, the Lean theorem proves (C) and (D). It does not certify the written argument. **I did not recompile the project.**

| File | Content |
| --- | --- |
| [`navier-stokes-lean-audit/lean_audit_navier_stokes.pdf`](navier-stokes-lean-audit/lean_audit_navier_stokes.pdf) | The audit note (5 pages) |
| [`navier-stokes-lean-audit/lean_audit_navier_stokes.tex`](navier-stokes-lean-audit/lean_audit_navier_stokes.tex) | LaTeX source |
| [`navier-stokes-lean-audit/check_repo.sh`](navier-stokes-lean-audit/check_repo.sh) | Reproduces every repository check in the note |

To reproduce the checks:

```bash
bash navier-stokes-lean-audit/check_repo.sh
```

The script clones the repository at `f9e8bc5`, counts files and lines, searches for `sorry`, axioms and unsafe constructs, compares the shared definitions and locates both lemmas. It needs `git` and `python3`, and it does not compile anything.

**AI assistance.** This audit was carried out with the help of an AI assistant (Anthropic's Claude), used to retrieve sources, inspect the repository and draft the text. Every claim was checked against its primary source, and the repository checks can be reproduced with the script above.

## 2. Droplet spectra data audit (October 2026)

[`scripts/auditoria_datos_espectrales.py`](scripts/auditoria_datos_espectrales.py) is a Google Colab script that downloads the corrected droplet-oscillation dataset of Rible et al. from Zenodo ([10.5281/zenodo.18896271](https://doi.org/10.5281/zenodo.18896271)), checks its MD5 against the published hash, and audits the frequency columns for nulls, zeros and negative values before summarizing them by fluid composition. Documentation, in Spanish, is in [`scripts/README.md`](scripts/README.md).

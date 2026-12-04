#!/usr/bin/env bash
# Reproduces the repository checks in Section 3 of lean_audit_navier_stokes.pdf.
# Usage:  bash check_repo.sh                 (clones openai/NavierStokesAndEuler at f9e8bc5)
#         bash check_repo.sh /path/to/clone  (uses an existing clone, checked out at f9e8bc5)
# Text search only: it does not compile the project.
set -euo pipefail
COMMIT=f9e8bc5
DIR="${1:-}"
if [ -z "$DIR" ]; then
  DIR="$(mktemp -d)/NavierStokesAndEuler"
  git clone --quiet https://github.com/openai/NavierStokesAndEuler.git "$DIR"
  git -C "$DIR" checkout --quiet "$COMMIT"
fi
cd "$DIR"
echo "commit:                $(git rev-parse --short HEAD)"
echo "toolchain:             $(cat lean-toolchain)"
echo ".lean files:           $(git ls-files '*.lean' | wc -l)"
echo "lines of Lean:         $(git ls-files '*.lean' | xargs cat | wc -l)"
echo "sorry (all files):     $(git ls-files '*.lean' | xargs grep -nE '\bsorry\b' | wc -l)"
echo "sorry (outside ComparatorChallenges/): $(git ls-files '*.lean' | grep -v '^ComparatorChallenges/' | xargs grep -nE '\bsorry\b' | wc -l || true)"
for pat in '^\s*axiom\b' '\badmit\b' 'native_decide' 'implemented_by' '@\[extern' 'ofReduceBool'; do
  printf '%-22s %s\n' "$pat:" "$(git ls-files '*.lean' | xargs grep -nE "$pat" | wc -l || true)"
done
python3 - <<'PY'
import re
def norm(path):
    s = open(path, encoding="utf-8").read()
    s = re.sub(r'/-.*?-/', '', s, flags=re.S)   # block comments and docstrings
    s = re.sub(r'--.*', '', s)                   # line comments
    return [l.rstrip() for l in s.splitlines() if l.strip()]
def decls(lines):
    out, cur = {}, None
    for l in lines:
        if re.match(r'\s*end\b', l):
            cur = None; continue
        m = re.match(r'\s*(?:noncomputable\s+)?(?:def|structure|abbrev|theorem|lemma|class|instance)\s+(\S+)', l)
        if m: cur = m.group(1); out[cur] = []
        if cur: out[cur].append(l.strip())
    return out
ch = decls(norm('ComparatorChallenges/NavierStokes.lean'))
so = decls(norm('NavierStokes/ComparatorDefinitions.lean'))
common = [k for k in ch if k in so]
same = [k for k in common if ch[k] == so[k]]
print(f"shared definitions:    {len(same)} of {len(common)} identical, "
      f"{sum(len(ch[k]) for k in common)} lines of code")
PY
echo "Lemma 8.6 (Lean):      $(grep -n 'theorem norm_derivativeWord_inverse_le' NavierStokes/SmoothFamilyTorusInverse.lean | cut -d: -f1) in NavierStokes/SmoothFamilyTorusInverse.lean"
echo "Eq. (10.19) (Lean):    $(grep -n 'theorem exists_uniform_actual_pressure_flux_bound' NavierStokes/R3/PressureFlux.lean | cut -d: -f1) in NavierStokes/R3/PressureFlux.lean"

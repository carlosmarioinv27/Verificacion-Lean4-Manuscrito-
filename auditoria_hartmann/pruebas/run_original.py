"""Ejecuta un script de auditoría (v1 o v2) sin modificar, con un doble de google.colab.files que
lee los archivos desde un directorio. Uso: run_original.py <script> <dir_datos> <dir_salida>"""
import sys, types, os, pathlib

script, data_dir, out_dir = (os.path.abspath(p) for p in sys.argv[1:4])
fake = types.ModuleType("google.colab")


class _Files:
    @staticmethod
    def upload():
        return {p.name: p.read_bytes() for p in pathlib.Path(data_dir).glob("*") if p.is_file()}

    @staticmethod
    def download(name):
        print("[stub] download", name)


fake.files = _Files
pkg = types.ModuleType("google"); pkg.colab = fake
sys.modules["google"] = pkg; sys.modules["google.colab"] = fake
os.makedirs(out_dir, exist_ok=True); os.chdir(out_dir)
exec(compile(open(script, encoding="utf-8").read(), script, "exec"), {"__name__": "__main__"})

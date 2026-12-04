"""Baut die Pakete in dist/ (ohne Daten und Ablage).

    python werkzeuge/paket_bauen.py                  Digitale-Muellabfuhr-<Version>.zip (Windows und Linux, Python nötig)
    python werkzeuge/paket_bauen.py --mit-python     zusätzlich Digitale-Muellabfuhr-<Version>-windows.zip mit
                                                     eingebettetem Python von python.org (nichts installieren nötig)

Für --mit-python muss die offizielle Datei python-<X.Y.Z>-embed-amd64.zip von
https://www.python.org/downloads/windows/ in werkzeuge/_cache/ liegen (oder mit --python-zip PFAD angegeben werden).
Das Skript lädt nichts selbst herunter.
"""
import argparse
import glob
import os
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import mailsammler  # noqa: E402

FILES = ["mailsammler.py", "mailsammler_tk.py", "dashboard.py", "Mailsammler starten.pyw", "README.md",
         "Installieren (Windows).cmd", "installieren-linux.sh"]
OPTIONAL = ["LICENSE"]
DIRS = ["web", "symbol", "werkzeuge"]
SKIP_DIRS = {"__pycache__", "_cache"}
EXEC = {"Mailsammler starten.pyw", "installieren-linux.sh"}
TOP = "Digitale-Muellabfuhr/"


def collect():
    out = list(FILES) + [f for f in OPTIONAL if os.path.exists(os.path.join(ROOT, f))]
    for d in DIRS:
        for base, subdirs, names in os.walk(os.path.join(ROOT, d)):
            subdirs[:] = [s for s in subdirs if s not in SKIP_DIRS]
            out += [os.path.relpath(os.path.join(base, n), ROOT).replace(os.sep, "/") for n in names]
    return sorted(out)


def _write(z, name, data, mtime, exe=False):
    info = zipfile.ZipInfo(name, time.localtime(mtime)[:6])
    info.create_system = 3                     # Unix-Rechte mitgeben
    info.external_attr = (0o100755 if exe else 0o100644) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    z.writestr(info, data)


def _add_app(z):
    for rel in collect():
        path = os.path.join(ROOT, rel)
        with open(path, "rb") as f:
            _write(z, TOP + rel, f.read(), os.path.getmtime(path), rel in EXEC)


def build_plain(dist):
    target = os.path.join(dist, f"Digitale-Muellabfuhr-{mailsammler.APP_VERSION}.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        _add_app(z)
    print(target, os.path.getsize(target), "Bytes")


def find_embed(explicit):
    if explicit:
        return explicit
    found = sorted(glob.glob(os.path.join(ROOT, "werkzeuge", "_cache", "python-*-embed-amd64.zip")))
    if not found:
        raise SystemExit("Keine python-<Version>-embed-amd64.zip in werkzeuge/_cache gefunden "
                         "(von https://www.python.org/downloads/windows/ laden: 'Windows embeddable package (64-bit)').")
    return found[-1]


def build_windows(dist, embed):
    with zipfile.ZipFile(embed) as src:
        names = src.namelist()
        if "python.exe" not in names or "pythonw.exe" not in names:
            raise SystemExit(f"{embed} ist kein eingebettetes Python-Paket (python.exe/pythonw.exe fehlen).")
        pth = [n for n in names if n.endswith("._pth")]
        target = os.path.join(dist, f"Digitale-Muellabfuhr-{mailsammler.APP_VERSION}-windows.zip")
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            _add_app(z)
            for info in src.infolist():
                data = src.read(info)
                if info.filename in pth:
                    # Programmordner (eine Ebene über python\) in den Suchpfad, damit die Module gefunden werden
                    data = data.rstrip(b"\r\n") + b"\r\n..\r\n"
                _write(z, TOP + "python/" + info.filename, data, time.mktime(info.date_time + (0, 0, -1)))
    print(target, os.path.getsize(target), "Bytes", "(Python aus", os.path.basename(embed) + ")")


def main():
    ap = argparse.ArgumentParser(description="Pakete der Digitalen Müllabfuhr bauen")
    ap.add_argument("--mit-python", action="store_true", help="zusätzlich Windows-Paket mit eingebettetem Python")
    ap.add_argument("--python-zip", help="Pfad zu python-<Version>-embed-amd64.zip")
    a = ap.parse_args()
    dist = os.path.join(ROOT, "dist")
    os.makedirs(dist, exist_ok=True)
    build_plain(dist)
    if a.mit_python or a.python_zip:
        build_windows(dist, find_embed(a.python_zip))


if __name__ == "__main__":
    main()

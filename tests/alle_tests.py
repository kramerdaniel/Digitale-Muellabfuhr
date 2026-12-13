"""Führt alle Tests nacheinander aus. Nichts geht ins Internet: Testserver laufen lokal."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = ["test_kern.py", "test_loeschen_alt.py", "test_leeren.py", "test_antworten.py", "test_neu_weiter.py",
         "test_links.py"]

failed = []
for t in TESTS:
    r = subprocess.run([sys.executable, "-W", "error::SyntaxWarning", os.path.join(HERE, t)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = r.returncode == 0
    print(("OK    " if ok else "FEHLER"), t)
    if not ok:
        failed.append(t)
        print(r.stdout[-2000:], r.stderr[-2000:], sep="\n")
print("Alle Tests bestanden." if not failed else f"{len(failed)} Test(s) fehlgeschlagen.")
sys.exit(1 if failed else 0)

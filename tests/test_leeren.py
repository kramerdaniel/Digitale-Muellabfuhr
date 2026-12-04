import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
def _tmpdir():
    """Testdaten unter tests/_tmp (wird nicht eingecheckt)."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp")
    os.makedirs(d, exist_ok=True)
    return d


TMP = tempfile.mkdtemp(dir=_tmpdir(), prefix="leeren-")
os.environ["MAILSAMMLER_DATEN"] = os.path.join(TMP, "daten"); os.environ["MAILSAMMLER_ABLAGE"] = os.path.join(TMP, "ablage")
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import mailsammler as core, testserver as ts
for caps in (("MOVE", "UIDPLUS"), ()):
    srv = ts.start(caps)
    ACC = {"name": "T", "host": "127.0.0.1", "port": srv.server_address[1], "security": "PLAIN", "user": "u", "password": core.protect("p"), "folder": "INBOX"}
    for bad in ("INBOX", "Gesendet", "Archiv/2026", "Gibtsnicht"):
        try: core.empty_folder(ACC, bad); raise SystemExit("Fehler erwartet: " + bad)
        except ValueError as e: print("  abgelehnt:", bad, "-", e)
    assert len(ts.BOX.data["INBOX"]) == 8 and len(ts.BOX.data["Gesendet"]) == 2
    r = core.empty_folder(ACC, "Spam"); print(caps, "Spam:", r, ts.BOX.summary())
    assert r == (6, "trash:Papierkorb") and not ts.BOX.data["Spam"] and len(ts.BOX.data["Papierkorb"]) == 10
    r = core.empty_folder(ACC, "Papierkorb"); print(caps, "Papierkorb:", r)
    assert r == (10, "expunged") and not ts.BOX.data["Papierkorb"]
    assert core.empty_folder(ACC, "Papierkorb") == (0, "empty")
    assert len(ts.BOX.data["INBOX"]) == 8, "Posteingang unverändert"
    srv.shutdown()
print("LEEREN OK")

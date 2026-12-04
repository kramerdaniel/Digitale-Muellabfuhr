"""Tests der IMAP-Kernfunktionen für Ordner, Verschieben, Anlegen, Löschen/Ablage im Unterordner."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _tmpdir():
    """Testdaten unter tests/_tmp (wird nicht eingecheckt)."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp")
    os.makedirs(d, exist_ok=True)
    return d


TMP = tempfile.mkdtemp(dir=_tmpdir(), prefix="kern-")
os.environ["MAILSAMMLER_DATEN"] = os.path.join(TMP, "daten")
os.environ["MAILSAMMLER_ABLAGE"] = os.path.join(TMP, "ablage")
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import mailsammler as core  # noqa: E402
import testserver as ts  # noqa: E402

assert core.ARCHIVE_DIR.startswith(TMP) and core.CONFIG_DIR.startswith(TMP)


def account(srv):
    return {"name": "WEB.DE: Test", "host": "127.0.0.1", "port": srv.server_address[1], "security": "PLAIN",
            "user": "u", "password": core.protect("p"), "folder": "INBOX"}


for caps in (("MOVE", "UIDPLUS"), ("UIDPLUS",), ()):
    srv = ts.start(caps)
    ACC = account(srv)
    print(f"--- Server mit {caps or 'ohne MOVE/UIDPLUS'}")

    # Ordnerbaum
    fs = core.list_folders(ACC)
    rows = [(f["depth"], f["label"], f["special"], f["selectable"], f["unseen"], f["total"]) for f in fs]
    if caps == ("MOVE", "UIDPLUS"):
        for r in rows:
            print("   " + "  " * r[0], r[1:])
    order = [f["label"] for f in fs]
    assert order[:6] == ["Posteingang", "Rechnungen", "Entwürfe", "Gesendet", "Spam", "Papierkorb"], order
    by = {f["name"]: f for f in fs}
    assert by["INBOX"]["unseen"] == 5 and by["INBOX"]["total"] == 8
    assert by["Archiv/2026/Steuer"]["depth"] == 2 and by["Archiv/2026/Steuer"]["path"] == "Archiv/2026/Steuer"
    assert by["Gemeinde B&APw-rgerb&APw-ro/Antr&AOQ-ge"]["label"] == "Anträge"
    assert by["Vereine &- Ehrenamt"]["label"] == "Vereine & Ehrenamt"
    assert by["[Alt]"]["selectable"] is False and by["[Alt]"]["unseen"] is None
    assert by["Archiv"]["special"] == "archive" and by["Gesendet"]["special"] == "sent"

    # Kopfzeilen beliebiger Ordner
    sent = core.fetch_headers(ACC, 50, "Gesendet")
    assert {m["to"] for m in sent} == {"Amt", "Verein"} and all(m["folder"] == "Gesendet" for m in sent)
    deep = core.fetch_headers(ACC, 50, "Gemeinde B&APw-rgerb&APw-ro/Antr&AOQ-ge")
    assert [m["subject"] for m in deep] == ["Antrag Bauvoranfrage"] and deep[0]["unread"]

    # Lesen + gelesen markieren im Unterordner
    msg = core.fetch_message(ACC, deep[0]["uid"], "Gemeinde B&APw-rgerb&APw-ro/Antr&AOQ-ge")
    assert msg["Subject"] and "Bauvoranfrage" in core.decode_header(msg["Subject"])
    core.mark_seen(ACC, deep[0]["uid"], "Gemeinde B&APw-rgerb&APw-ro/Antr&AOQ-ge")
    assert not core.fetch_headers(ACC, 50, "Gemeinde B&APw-rgerb&APw-ro/Antr&AOQ-ge")[0]["unread"]
    assert "\\Seen" not in ts.BOX.data["INBOX"][1][1], "Posteingang darf nicht verändert werden"

    # Ablage aus Unterordner
    arch = core.fetch_headers(ACC, 50, "Archiv/2026")
    path = core.save_message(ACC, arch[0]["uid"], folder="Archiv/2026")
    assert os.path.exists(path) and path.startswith(core.ARCHIVE_DIR)

    # Verschieben INBOX -> Archiv/2026/Steuer (mehrere)
    r = core.move_messages(ACC, ["1", "2"], "Archiv/2026/Steuer")
    assert r == "Archiv/2026/Steuer", r
    assert 1 not in ts.BOX.data["INBOX"] and 2 not in ts.BOX.data["INBOX"]
    assert len(ts.BOX.data["Archiv/2026/Steuer"]) == 2
    used = [l.split(" ", 2)[2] for l in ts.BOX.log if " UID " in l and ("MOVE" in l or "COPY" in l)]
    print("   Befehl:", used[-1])
    assert ("MOVE" in used[-1]) == ("MOVE" in caps)

    # Verschieben aus Unterordner in Ordner mit Umlaut und &
    r = core.move_messages(ACC, [str(u) for u in sorted(ts.BOX.data["Archiv/2026/Steuer"])], "Vereine &- Ehrenamt",
                           folder="Archiv/2026/Steuer")
    assert r == "Vereine & Ehrenamt" and not ts.BOX.data["Archiv/2026/Steuer"] and len(ts.BOX.data["Vereine &- Ehrenamt"]) == 2

    # Fehlerfälle
    for bad, why in ((("3",), "[Alt]"), (("3",), "Gibtsnicht"), (("3",), "INBOX"), (("x",), "Spam")):
        try:
            core.move_messages(ACC, list(bad), why)
            raise SystemExit(f"Fehler erwartet: {bad} -> {why}")
        except ValueError as e:
            print("   abgelehnt:", why, "–", e)
    assert 3 in ts.BOX.data["INBOX"]

    # Löschen im Unterordner -> Papierkorb; im Papierkorb -> endgültig
    vu = sorted(ts.BOX.data["Vereine &- Ehrenamt"])
    n0 = len(ts.BOX.data["Papierkorb"])
    r = core.delete_messages(ACC, [str(vu[0])], folder="Vereine &- Ehrenamt")
    assert r == "trash:Papierkorb" and len(ts.BOX.data["Papierkorb"]) == n0 + 1, r
    tu = sorted(ts.BOX.data["Papierkorb"])
    r = core.delete_messages(ACC, [str(tu[-1])], folder="Papierkorb")
    assert r == "expunged" and len(ts.BOX.data["Papierkorb"]) == n0, r

    # Ordner anlegen (oberste Ebene + Unterordner, Umlaut)
    n = core.create_folder(ACC, "Übersicht")
    assert n == "&ANw-bersicht" and n in ts.BOX.data
    n2 = core.create_folder(ACC, "Kita & Schule", parent="Archiv")
    assert n2 == "Archiv/Kita &- Schule"
    fs = core.list_folders(ACC)
    assert any(f["path"] == "Archiv/Kita & Schule" and f["depth"] == 1 for f in fs)
    for bad in ("", "a/b", "Übersicht"):
        try:
            core.create_folder(ACC, bad)
            raise SystemExit("Fehler erwartet: " + bad)
        except ValueError as e:
            print("   Anlegen abgelehnt:", repr(bad), "–", e)
    srv.shutdown()
    print("   ok")

print("ALLE KERNTESTS OK")

"""Minimaler IMAP-Server zum Testen von Löschen (MOVE / COPY+EXPUNGE / endgültig) und Ablage."""
import os, re, socketserver, sys, tempfile, threading

def _tmpdir():
    """Testdaten unter tests/_tmp (wird nicht eingecheckt)."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp")
    os.makedirs(d, exist_ok=True)
    return d


HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(dir=_tmpdir())
os.environ["MAILSAMMLER_DATEN"] = os.path.join(TMP, "daten")
os.environ["MAILSAMMLER_ABLAGE"] = os.path.join(TMP, "ablage")
sys.path.insert(0, os.path.dirname(HERE))
import mailsammler as core

MSG = (b"From: =?utf-8?q?J=C3=BCrgen_M=C3=BCller?= <jm@example.org>\r\nTo: d@example.org\r\n"
       b"Subject: Rechnung: Mai/Juni?\r\nDate: Mon, 30 Nov 2026 10:00:00 +0100\r\n\r\nHallo\r\n")


class Box:
    def __init__(self, caps, folders):
        self.caps, self.folders = caps, folders
        self.data = {"INBOX": {1: MSG, 2: MSG, 3: MSG}}
        for _, n in folders:
            self.data.setdefault(n, {})
        self.deleted = set()
        self.log = []


BOX = None


class H(socketserver.StreamRequestHandler):
    def w(self, s):
        self.wfile.write(s.encode() + b"\r\n")

    def handle(self):
        sel = None
        self.w("* OK test")
        while True:
            line = self.rfile.readline().decode().strip()
            if not line:
                return
            tag, cmd, *rest = line.split(" ", 2)
            arg = rest[0] if rest else ""
            c = cmd.upper()
            BOX.log.append(line)
            if c == "CAPABILITY":
                self.w("* CAPABILITY IMAP4rev1 " + " ".join(BOX.caps))
            elif c == "LOGIN":
                pass
            elif c == "LOGOUT":
                self.w("* BYE"); self.w(tag + " OK"); return
            elif c == "LIST":
                for flags, n in BOX.folders:
                    self.w(f'* LIST ({flags}) "/" "{n}"')
            elif c in ("SELECT", "EXAMINE"):
                sel = arg.strip('"')
                self.w(f"* {len(BOX.data[sel])} EXISTS")
            elif c == "EXPUNGE":
                for u in list(BOX.deleted):
                    BOX.data[sel].pop(u, None)
                BOX.deleted.clear()
            elif c == "UID":
                sub, rest2 = arg.split(" ", 1)
                sub = sub.upper()
                uidset, *more = rest2.split(" ", 1)
                uids = [int(u) for u in uidset.split(",")]
                if sub == "FETCH":
                    for u in uids:
                        if u in BOX.data[sel]:
                            raw = BOX.data[sel][u]
                            self.wfile.write(f"* {u} FETCH (UID {u} BODY[] {{{len(raw)}}}\r\n".encode() + raw + b")\r\n")
                elif sub in ("MOVE", "COPY"):
                    dest = more[0].strip('"')
                    for u in uids:
                        BOX.data[dest][u] = BOX.data[sel][u]
                        if sub == "MOVE":
                            BOX.data[sel].pop(u)
                elif sub == "STORE":
                    BOX.deleted.update(uids)
                elif sub == "EXPUNGE":
                    for u in uids:
                        if u in BOX.deleted:
                            BOX.data[sel].pop(u, None)
                    BOX.deleted -= set(uids)
            self.w(tag + " OK done")


srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ACC = {"name": "GMX: Test", "host": "127.0.0.1", "port": srv.server_address[1], "security": "PLAIN",
       "user": "u", "password": core.protect("p"), "folder": "INBOX"}

# 1) MOVE + RFC-6154-Attribut
BOX = Box(["MOVE", "UIDPLUS"], [(r"\HasNoChildren", "INBOX"), (r"\HasNoChildren \Trash", "Papierkorb")])
r = core.delete_messages(ACC, ["2"])
assert r == "trash:Papierkorb" and 2 not in BOX.data["INBOX"] and 2 in BOX.data["Papierkorb"], (r, BOX.data)
print("1 MOVE ok:", r)

# 2) ohne MOVE, Papierkorb nur per Name (GMX: Gelöscht in modified UTF-7), ohne UIDPLUS
BOX = Box([], [(r"\HasNoChildren", "INBOX"), (r"\HasNoChildren", "Gel&APY-scht")])
r = core.delete_messages(ACC, ["1", "3"])
assert r == "trash:Gelöscht" and set(BOX.data["INBOX"]) == {2} and set(BOX.data["Gel&APY-scht"]) == {1, 3}, (r, BOX.data)
print("2 COPY+EXPUNGE ok:", r)

# 3) kein Papierkorb -> NoTrashError, nichts gelöscht; danach endgültig
BOX = Box(["UIDPLUS"], [(r"\HasNoChildren", "INBOX"), (r"\HasNoChildren", "Archiv")])
try:
    core.delete_messages(ACC, ["1"]); raise SystemExit("Fehler erwartet")
except core.NoTrashError:
    assert set(BOX.data["INBOX"]) == {1, 2, 3}
r = core.delete_messages(ACC, ["1"], permanent=True)
assert r == "expunged" and set(BOX.data["INBOX"]) == {2, 3}
print("3 kein Papierkorb / endgültig ok:", r)

# 4) Ablage
p1 = core.save_message(ACC, "2"); p2 = core.save_message(ACC, "2")
print("4 Ablage:", p1, "|", os.path.basename(p2))
assert open(p1, "rb").read() == MSG and p1 != p2 and os.path.dirname(p1).startswith(os.environ["MAILSAMMLER_ABLAGE"])

# 5) ungültige UID
try:
    core.delete_messages(ACC, ["1 2"]); raise SystemExit("Fehler erwartet")
except ValueError:
    print("5 ungültige UID abgewiesen")
print("ALLE TESTS OK")

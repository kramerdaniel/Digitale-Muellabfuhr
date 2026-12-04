"""Kleiner Test-IMAP-Server für die Digitale Müllabfuhr.

Kann: CAPABILITY, LOGIN, LOGOUT, LIST (Hierarchie mit "/", RFC-6154-Attribute, \\Noselect),
STATUS (MESSAGES UNSEEN), SELECT/EXAMINE beliebiger Ordner, UID SEARCH/FETCH/STORE/COPY/MOVE/EXPUNGE,
EXPUNGE, CREATE, SUBSCRIBE. MOVE und UIDPLUS lassen sich abschalten.
"""
import re
import socketserver
import threading


def mk(subject, frm="Jürgen Müller <jm@example.org>", to="d@example.org", day=30, hour=10):
    from email.header import Header
    name, addr = frm.split(" <")
    return (f"From: {Header(name, 'utf-8').encode()} <{addr}\r\nTo: {to}\r\n"
            f"Subject: {Header(subject, 'utf-8').encode()}\r\n"
            f"Date: Mon, {day:02d} Nov 2026 {hour:02d}:00:00 +0100\r\n\r\nInhalt von {subject}\r\n").encode()


FOLDERS = [  # (Attribute, Name auf dem Server)
    (r"\HasChildren", "INBOX"),
    (r"\HasNoChildren", "INBOX/Rechnungen"),
    (r"\HasNoChildren \Drafts", "Entw&APw-rfe"),
    (r"\HasNoChildren \Sent", "Gesendet"),
    (r"\HasNoChildren \Junk", "Spam"),
    (r"\HasNoChildren \Trash", "Papierkorb"),
    (r"\HasChildren \Archive", "Archiv"),
    (r"\HasChildren", "Archiv/2026"),
    (r"\HasNoChildren", "Archiv/2026/Steuer"),
    (r"\HasNoChildren", "Vereine &- Ehrenamt"),
    (r"\HasChildren", "Gemeinde B&APw-rgerb&APw-ro"),
    (r"\HasNoChildren", "Gemeinde B&APw-rgerb&APw-ro/Antr&AOQ-ge"),
    (r"\Noselect \HasChildren", "[Alt]"),
    (r"\HasNoChildren", "[Alt]/Kram"),
]


class Box:
    def __init__(self, caps=("MOVE", "UIDPLUS")):
        self.caps = list(caps)
        self.folders = list(FOLDERS)
        self.data = {n: {} for _, n in self.folders}      # Ordner -> {uid: [raw, flags:set]}
        self.next_uid = {n: 1 for _, n in self.folders}
        self.log = []
        self.appended = []
        self.lock = threading.RLock()
        for i in range(1, 9):
            self.add("INBOX", mk(f"Testmail Nr. {i}", day=20 + i), seen=i > 5)
        self.add("Gesendet", mk("Antwort an Amt", frm="Erika <d@example.org>", to="Amt <amt@example.org>"), seen=True)
        self.add("Gesendet", mk("Anfrage Verein", frm="Erika <d@example.org>", to="Verein <v@example.org>"), seen=True)
        for i in range(1, 4):
            self.add("Archiv/2026", mk(f"Altes Schreiben {i}", day=10 + i), seen=i != 2)
        self.add("Papierkorb", mk("Schon weggeworfen"), seen=True)
        for i, t in enumerate(["Gewinnspiel!!!", "Ihr Paket wartet", "Kredit ohne Schufa", "Rolex billig",
                               "Konto gesperrt", "Sie haben gewonnen"], 1):
            self.add("Spam", mk(t, frm="Spammer <s@spam.example>", day=20 + i))
        for i in range(2, 5):
            self.add("Papierkorb", mk(f"Alter Newsletter {i}", day=i))
        self.add("Gemeinde B&APw-rgerb&APw-ro/Antr&AOQ-ge", mk("Antrag Bauvoranfrage", day=5))

    def add(self, folder, raw, seen=False):
        u = self.next_uid[folder]
        self.next_uid[folder] += 1
        self.data[folder][u] = [raw, {"\\Seen"} if seen else set()]
        return u

    def summary(self):
        return {k: sorted(v) for k, v in self.data.items() if v}


BOX = None


def tokens(s):
    """IMAP-Argumente zerlegen: "quoted", (Liste) als Ganzes, Atome."""
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == " ":
            i += 1
        elif c == '"':
            j, buf = i + 1, []
            while s[j] != '"':
                if s[j] == "\\":
                    j += 1
                buf.append(s[j])
                j += 1
            out.append("".join(buf))
            i = j + 1
        elif c == "(":
            depth, j = 0, i
            while True:
                if s[j] == "(":
                    depth += 1
                elif s[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            out.append(s[i:j + 1])
            i = j + 1
        else:
            j = s.find(" ", i)
            j = len(s) if j < 0 else j
            # Atom mit eckigen Klammern (BODY.PEEK[...]) komplett nehmen
            out.append(s[i:j])
            i = j
    return out


def q(name):
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def uidset(spec, existing):
    out = []
    for part in spec.split(","):
        if ":" in part:
            a, b = part.split(":")
            hi = max(existing) if existing else 0
            a = int(a)
            b = hi if b == "*" else int(b)
            out += [u for u in existing if a <= u <= b]
        else:
            out.append(int(part))
    return out


class H(socketserver.StreamRequestHandler):
    def w(self, s):
        self.wfile.write(s.encode() + b"\r\n")

    def handle(self):
        sel, ro = None, False
        self.w("* OK Test-IMAP bereit")
        while True:
            line = self.rfile.readline().decode("utf-8", "replace").rstrip("\r\n")
            if not line:
                return
            tag, cmd, *rest = line.split(" ", 2)
            arg = rest[0] if rest else ""
            c = cmd.upper()
            lit = re.search(r"\{(\d+)\}$", line)
            if c == "APPEND" and lit:
                self.w("+ bereit")
                data = self.rfile.read(int(lit.group(1)))
                self.rfile.readline()
                t = tokens(arg[:lit.start() - len(line) + len(arg)].strip())
                with BOX.lock:
                    BOX.log.append(line)
                    if t[0] not in BOX.data:
                        self.w(tag + " NO [TRYCREATE] no such mailbox")
                        continue
                    flags = t[1] if len(t) > 1 and t[1].startswith("(") else ""
                    BOX.add(t[0], data, seen="\\Seen" in flags)
                    BOX.appended.append((t[0], data))
                self.w(tag + " OK APPEND done")
                continue
            with BOX.lock:
                BOX.log.append(line)
                ok = self.command(tag, c, arg, sel, ro)
                if isinstance(ok, tuple):
                    sel, ro = ok
                elif ok == "BYE":
                    return

    def command(self, tag, c, arg, sel, ro):
        names = {n for _, n in BOX.folders}
        if c == "CAPABILITY":
            self.w("* CAPABILITY IMAP4rev1 " + " ".join(BOX.caps))
        elif c == "LOGIN":
            pass
        elif c == "LOGOUT":
            self.w("* BYE")
            self.w(tag + " OK")
            return "BYE"
        elif c in ("LIST", "LSUB"):
            for flags, n in BOX.folders:
                self.w(f'* {c} ({flags}) "/" {q(n)}')
        elif c == "STATUS":
            t = tokens(arg)
            n = t[0]
            if n not in BOX.data:
                self.w(tag + " NO no such mailbox")
                return
            msgs = BOX.data[n]
            unseen = sum(1 for raw, fl in msgs.values() if "\\Seen" not in fl)
            self.w(f"* STATUS {q(n)} (MESSAGES {len(msgs)} UNSEEN {unseen})")
        elif c in ("SELECT", "EXAMINE"):
            n = tokens(arg)[0]
            flags = dict((nn, f) for f, nn in BOX.folders)
            if n not in BOX.data or "\\Noselect" in flags.get(n, ""):
                self.w(tag + " NO no such mailbox")
                return (None, False)
            self.w(f"* {len(BOX.data[n])} EXISTS")
            self.w(tag + (" OK [READ-ONLY] done" if c == "EXAMINE" else " OK [READ-WRITE] done"))
            return (n, c == "EXAMINE")
        elif c == "CREATE":
            n = tokens(arg)[0]
            if n in names:
                self.w(tag + " NO exists")
                return
            BOX.folders.append((r"\HasNoChildren", n))
            BOX.data[n], BOX.next_uid[n] = {}, 1
        elif c == "SUBSCRIBE":
            pass
        elif c == "EXPUNGE":
            for u in [u for u, (r, f) in BOX.data[sel].items() if "\\Deleted" in f]:
                BOX.data[sel].pop(u)
        elif c == "UID":
            sub, rest2 = arg.split(" ", 1)
            sub = sub.upper()
            if sel is None:
                self.w(tag + " BAD no mailbox selected")
                return
            box = BOX.data[sel]
            if sub == "SEARCH":
                self.w("* SEARCH " + " ".join(map(str, sorted(box))))
                self.w(tag + " OK done")
                return
            t = tokens(rest2)
            uids = uidset(t[0], sorted(box))
            if sub == "FETCH":
                header_only = "HEADER" in rest2.upper()
                for seq, u in enumerate(uids, 1):
                    if u in box:
                        raw, fl = box[u]
                        body = raw.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n" if header_only else raw
                        flags = " ".join(sorted(fl))
                        what = "BODY[HEADER.FIELDS (FROM TO SUBJECT DATE)]" if header_only else "BODY[]"
                        self.wfile.write(f"* {seq} FETCH (UID {u} FLAGS ({flags}) RFC822.SIZE {len(raw)} {what} "
                                         f"{{{len(body)}}}\r\n".encode() + body + b")\r\n")
            elif sub in ("MOVE", "COPY"):
                if ro:
                    self.w(tag + " NO read-only")
                    return
                if sub == "MOVE" and "MOVE" not in BOX.caps:
                    self.w(tag + " BAD unknown command")
                    return
                dest = t[1]
                if dest not in BOX.data:
                    self.w(tag + " NO [TRYCREATE] no such mailbox")
                    return
                for u in uids:
                    if u in box:
                        BOX.add(dest, box[u][0], seen="\\Seen" in box[u][1])
                        if sub == "MOVE":
                            box.pop(u)
            elif sub == "STORE":
                if ro:
                    self.w(tag + " NO read-only")
                    return
                flags = re.findall(r"\\\w+", t[2]) if len(t) > 2 else []
                for u in uids:
                    if u in box:
                        if t[1].startswith("+"):
                            box[u][1].update(flags)
                        else:
                            box[u][1].difference_update(flags)
            elif sub == "EXPUNGE":
                if "UIDPLUS" not in BOX.caps:
                    self.w(tag + " BAD unknown command")
                    return
                for u in uids:
                    if u in box and "\\Deleted" in box[u][1]:
                        box.pop(u)
        self.w(tag + " OK done")


def start(caps=("MOVE", "UIDPLUS")):
    global BOX
    BOX = Box(caps)
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ------------------------------------------------------------ Test-SMTP ----
SENT = []          # [(mail_from, [rcpt], rohdaten)]


class SmtpH(socketserver.StreamRequestHandler):
    def w(self, s):
        self.wfile.write(s.encode() + b"\r\n")

    def handle(self):
        self.w("220 test-smtp bereit")
        frm, rcpt, authed = None, [], False
        while True:
            line = self.rfile.readline().decode("utf-8", "replace").rstrip("\r\n")
            if not line:
                return
            up = line.upper()
            if up.startswith("EHLO") or up.startswith("HELO"):
                self.w("250-test-smtp")
                self.w("250-AUTH PLAIN LOGIN")
                self.w("250 8BITMIME")
            elif up.startswith("AUTH PLAIN"):
                authed = True
                self.w("235 ok")
            elif up.startswith("AUTH LOGIN"):
                self.w("334 VXNlcm5hbWU6"); self.rfile.readline()
                self.w("334 UGFzc3dvcmQ6"); self.rfile.readline()
                authed = True
                self.w("235 ok")
            elif up.startswith("MAIL FROM:"):
                if not authed:
                    self.w("530 auth required"); continue
                frm, rcpt = line[10:].strip().split()[0].strip("<>"), []
                self.w("250 ok")
            elif up.startswith("RCPT TO:"):
                rcpt.append(line[8:].strip().strip("<>"))
                self.w("250 ok")
            elif up == "DATA":
                self.w("354 los")
                buf = []
                while True:
                    l = self.rfile.readline()
                    if l in (b".\r\n", b".\n"):
                        break
                    buf.append(l[1:] if l.startswith(b"..") else l)
                SENT.append((frm, rcpt, b"".join(buf)))
                self.w("250 angenommen")
            elif up == "QUIT":
                self.w("221 tschuess"); return
            elif up in ("RSET", "NOOP"):
                self.w("250 ok")
            else:
                self.w("502 unbekannt")


def start_smtp():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), SmtpH)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

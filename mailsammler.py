"""Digitale Müllabfuhr (früher Mailsammler) – mehrere E-Mail-Konten (IMAP) in einem gemeinsamen Posteingang.

Läuft unter Windows und Linux, nur Python-Standardbibliothek (ab Python 3.10).
Passwörter: Windows-DPAPI (nur unter dem eigenen Windows-Benutzer entschlüsselbar),
unter Linux im Schlüsselbund (libsecret, Programm secret-tool).
Konfiguration: daten/konten.json im Programmordner.
Die alte Tkinter-Oberfläche liegt in mailsammler_tk.py.
"""

import base64
import ctypes
import secrets
import shutil
import subprocess
import email
import email.header
import email.policy
import email.utils
import html
import imaplib
import json
import mimetypes
import smtplib
import time
import urllib.parse
from email.message import EmailMessage
import os
import re
import ssl
import sys
import threading
from datetime import datetime, timezone
from html.parser import HTMLParser

APP_NAME = "Digitale Müllabfuhr"
APP_VERSION = "1.3"
CONFIG_DIR = os.environ.get("MAILSAMMLER_DATEN") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "daten")
CONFIG_FILE = os.path.join(CONFIG_DIR, "konten.json")

# Anbieter-Voreinstellungen: (Server, Port, Verbindungsart)
PRESETS = {
    "WEB.DE": ("imap.web.de", 993, "SSL"),
    "GMX": ("imap.gmx.net", 993, "SSL"),
    "Gmail": ("imap.gmail.com", 993, "SSL"),
    "T-Online": ("secureimap.t-online.de", 993, "SSL"),
    "Freenet": ("mx.freenet.de", 993, "SSL"),
    "Yahoo": ("imap.mail.yahoo.com", 993, "SSL"),
    "iCloud": ("imap.mail.me.com", 993, "SSL"),
    "IONOS (1&1)": ("imap.ionos.de", 993, "SSL"),
    "Strato": ("imap.strato.de", 993, "SSL"),
    "Posteo": ("posteo.de", 993, "SSL"),
    "mailbox.org": ("imap.mailbox.org", 993, "SSL"),
    "Proton (Bridge)": ("127.0.0.1", 1143, "STARTTLS"),
    "Eigener Server": ("", 993, "SSL"),
}

# Postausgang (SMTP) je Anbieter: (Server, Port, Verbindungsart)
SMTP_PRESETS = {
    "WEB.DE": ("smtp.web.de", 587, "STARTTLS"),
    "GMX": ("mail.gmx.net", 587, "STARTTLS"),
    "Gmail": ("smtp.gmail.com", 587, "STARTTLS"),
    "T-Online": ("securesmtp.t-online.de", 465, "SSL"),
    "Freenet": ("mx.freenet.de", 587, "STARTTLS"),
    "Yahoo": ("smtp.mail.yahoo.com", 465, "SSL"),
    "iCloud": ("smtp.mail.me.com", 587, "STARTTLS"),
    "IONOS (1&1)": ("smtp.ionos.de", 587, "STARTTLS"),
    "Strato": ("smtp.strato.de", 465, "SSL"),
    "Posteo": ("posteo.de", 587, "STARTTLS"),
    "mailbox.org": ("smtp.mailbox.org", 587, "STARTTLS"),
    "Proton (Bridge)": ("127.0.0.1", 1025, "STARTTLS"),
    "Eigener Server": ("", 587, "STARTTLS"),
}
# Diese Anbieter legen per SMTP versandte Mails selbst in "Gesendet" ab; sonst legt die App eine Kopie ab.
SENT_COPY_BY_SERVER = {"Gmail", "Proton (Bridge)"}
MAX_SEND_BYTES = 20 * 1024 * 1024        # WEB.DE/GMX erlauben etwa 20 MB je Mail

PRESET_HINTS = {
    "WEB.DE": "IMAP muss im WEB.DE-Postfach unter Einstellungen → POP3/IMAP aktiviert sein. Bei aktiver "
              "Zwei-Faktor-Anmeldung ein App-Passwort anlegen (Kundencenter → Login & Sicherheit → "
              "App-Passwörter verwalten → Neues App-Passwort erstellen) und hier eintragen.",
    "GMX": "IMAP muss im GMX-Postfach unter Einstellungen → POP3/IMAP aktiviert sein. Bei aktiver "
           "Zwei-Faktor-Anmeldung ein anwendungsspezifisches Passwort anlegen und hier eintragen.",
    "Gmail": "Gmail verlangt ein App-Passwort (Google-Konto → Sicherheit → 2-Faktor → App-Passwörter).",
    "T-Online": "T-Online verlangt ein eigenes E-Mail-Passwort (im Kundencenter festlegen).",
    "Yahoo": "Yahoo verlangt ein App-Passwort.",
    "iCloud": "iCloud verlangt ein app-spezifisches Passwort.",
    "Proton (Bridge)": "Proton geht nur über die Proton Mail Bridge (nur in bezahlten Proton-Tarifen). Die Bridge "
                       "muss auf diesem Gerät installiert sein und laufen. Benutzername und Passwort aus der Bridge "
                       "übernehmen (nicht das Proton-Login). Zertifikat der Bridge wird lokal akzeptiert.",
    "Eigener Server": "Server und Ports stehen in der Hilfe des Anbieters unter „IMAP“ und „SMTP“. Outlook.com, "
                      "Hotmail und Live lassen seit 2024 keine Anmeldung mit Passwort mehr zu und gehen deshalb "
                      "mit diesem Programm nicht.",
}


IS_WIN = sys.platform == "win32"


# ------------------------------------------------- Passwortspeicher ----
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    blob = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob._buf = buf  # Puffer am Leben halten
    return blob


def _secret_tool(*args, data: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["secret-tool", *args], input=data, capture_output=True, timeout=30)


def password_store() -> str:
    """Wo neue Passwörter landen: dpapi, secret (Linux-Schlüsselbund) oder plain."""
    if IS_WIN:
        return "dpapi"
    return "secret" if shutil.which("secret-tool") else "plain"


def protect(text: str) -> str:
    store = password_store()
    if store == "dpapi":
        out = _Blob()
        if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(_blob(text.encode("utf-8"))), None, None,
                                                      None, None, 0, ctypes.byref(out)):
            raise OSError("Verschlüsselung fehlgeschlagen")
        data = ctypes.string_at(out.pbData, out.cbData)
        ctypes.windll.kernel32.LocalFree(out.pbData)
        return "dpapi:" + base64.b64encode(data).decode()
    if store == "secret":
        key = secrets.token_hex(12)
        r = _secret_tool("store", "--label=Mailsammler", "application", "mailsammler", "key", key,
                         data=text.encode("utf-8"))
        if r.returncode == 0:
            return "secret:" + key
    # Rückfall ohne Schlüsselbund: nur verschleiert, Schutz allein über Dateirechte (0600)
    return "plain:" + base64.b64encode(text.encode("utf-8")).decode()


def unprotect(value: str) -> str:
    kind, _, payload = value.partition(":")
    if kind == "plain":
        return base64.b64decode(payload).decode("utf-8")
    if kind == "secret":
        if not shutil.which("secret-tool"):
            raise OSError("Schlüsselbund (secret-tool) nicht verfügbar – Passwort im Postfach neu eingeben")
        r = _secret_tool("lookup", "application", "mailsammler", "key", payload)
        if r.returncode != 0 or not r.stdout:
            raise OSError("Passwort nicht im Schlüsselbund gefunden – Passwort im Postfach neu eingeben")
        return r.stdout.decode("utf-8").rstrip("\n")
    if kind == "dpapi":
        if not IS_WIN:
            raise OSError("Passwort stammt von Windows – unter Linux im Postfach neu eingeben")
        raw = base64.b64decode(payload)
        out = _Blob()
        if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(_blob(raw)), None, None, None, None, 0,
                                                        ctypes.byref(out)):
            raise OSError("Passwort konnte nicht entschlüsselt werden")
        data = ctypes.string_at(out.pbData, out.cbData)
        ctypes.windll.kernel32.LocalFree(out.pbData)
        return data.decode("utf-8")
    raise OSError("Unbekanntes Passwortformat")


def forget(value: str | None) -> None:
    """Gespeichertes Passwort aus dem Schlüsselbund entfernen (nur Linux nötig)."""
    kind, _, payload = (value or "").partition(":")
    if kind == "secret" and shutil.which("secret-tool"):
        try:
            _secret_tool("clear", "application", "mailsammler", "key", payload)
        except Exception:
            pass


# --------------------------------------------------------------- Config ----
def load_config() -> dict:
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        cfg = {}
    cfg.setdefault("accounts", [])
    cfg.setdefault("limit", 50)
    cfg.setdefault("interval_min", 10)
    return cfg


def save_config(cfg: dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    if not IS_WIN:
        os.chmod(tmp, 0o600)          # Konten nur für den eigenen Benutzer lesbar
    os.replace(tmp, CONFIG_FILE)


# ----------------------------------------------------------------- IMAP ----
def decode_header(value) -> str:
    if not value:
        return ""
    parts = []
    for text, charset in email.header.decode_header(str(value)):
        if isinstance(text, bytes):
            try:
                text = text.decode(charset or "utf-8", errors="replace")
            except LookupError:
                text = text.decode("latin-1", errors="replace")
        parts.append(text)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def connect(acc: dict) -> imaplib.IMAP4:
    host, port, mode = acc["host"], int(acc["port"]), acc.get("security", "SSL")
    ctx = ssl.create_default_context()
    if host in ("127.0.0.1", "localhost"):
        # Lokale Bridge (z. B. Proton) nutzt ein selbstsigniertes Zertifikat.
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    if mode == "SSL":
        conn = imaplib.IMAP4_SSL(host, port, ssl_context=ctx, timeout=30)
    else:
        conn = imaplib.IMAP4(host, port, timeout=30)
    try:
        if mode == "STARTTLS":
            conn.starttls(ssl_context=ctx)
        conn.login(acc["user"], unprotect(acc["password"]))
    except BaseException:
        try:                                   # Verbindung nicht offen liegen lassen
            conn.shutdown()
        except Exception:
            pass
        raise
    return conn


def _folder(acc: dict, folder: str | None) -> str:
    """Ordner wie vom Server benannt; Standard ist der eingestellte Posteingang des Kontos."""
    return folder or acc.get("folder") or "INBOX"


def _select(conn, folder: str, readonly: bool = False) -> None:
    typ, data = conn.select(_quote(folder), readonly=readonly)
    if typ != "OK":
        raise RuntimeError(f"Ordner {_utf7_decode(folder)} nicht auswählbar")


def _first_addr(value) -> tuple[str, str]:
    """Erste Adresse eines Kopfzeilenwerts als (Name, Adresse).

    Erst zerlegen, dann den Namen dekodieren: ein kodierter Name wie
    =?utf-8?q?M=C3=BCller=2C_J=C3=BCrgen?= enthält nach dem Dekodieren ein Komma.
    """
    found = [x for x in email.utils.getaddresses([str(value or "")]) if x[1]]
    name, addr = found[0] if found else ("", "")
    return decode_header(name).strip().strip('"'), addr


def fetch_headers(acc: dict, limit: int, folder: str | None = None) -> list[dict]:
    folder = _folder(acc, folder)
    conn = connect(acc)
    try:
        _select(conn, folder, readonly=True)
        typ, data = conn.uid("SEARCH", None, "ALL")
        uids = data[0].split()[-limit:] if data and data[0] else []
        if not uids:
            return []
        typ, data = conn.uid("FETCH", b",".join(uids),
                             "(FLAGS RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE)])")
        mails = []
        for item in data:
            if not isinstance(item, tuple):
                continue
            meta = item[0].decode(errors="replace")
            uid = re.search(r"UID (\d+)", meta)
            if not uid:
                continue
            msg = email.message_from_bytes(item[1])
            try:
                dt = email.utils.parsedate_to_datetime(msg.get("Date"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
            name, addr = _first_addr(msg.get("From"))
            to_name, to_addr = _first_addr(msg.get("To"))
            mails.append({
                "account": acc["name"],
                "folder": folder,
                "uid": uid.group(1),
                "to": to_name or to_addr,
                "from": name or addr,
                "from_addr": addr,
                "subject": decode_header(msg.get("Subject")) or "(kein Betreff)",
                "date": dt,
                "unread": "\\Seen" not in meta,
            })
        return mails
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def fetch_raw(acc: dict, uid: str, folder: str | None = None) -> bytes:
    """Rohdaten einer Nachricht (unverändert, für .eml-Ablage)."""
    if not str(uid).isdigit():
        raise ValueError("Ungültige Nachrichtennummer")
    conn = connect(acc)
    try:
        _select(conn, _folder(acc, folder), readonly=True)
        typ, data = conn.uid("FETCH", uid, "(BODY.PEEK[])")
        for item in data or []:
            if isinstance(item, tuple):
                return item[1]
        raise RuntimeError("Nachricht nicht gefunden (evtl. schon auf dem Server gelöscht)")
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def fetch_message(acc: dict, uid: str, folder: str | None = None) -> email.message.Message:
    return email.message_from_bytes(fetch_raw(acc, uid, folder))


# ------------------------------------------------- Löschen auf dem Server ----
class NoTrashError(RuntimeError):
    """Postfach hat keinen erkennbaren Papierkorb."""


TRASH_NAMES = ("papierkorb", "gelöscht", "geloescht", "trash", "deleted items", "deleted messages",
               "deleted", "bin", "inbox.trash", "inbox.papierkorb")
_LIST_RE = re.compile(r'\((?P<flags>[^)]*)\)\s+(?P<delim>"(?:[^"\\]|\\.)*"|NIL)\s+(?P<name>.+)$')


def _utf7_decode(name: str) -> str:
    """IMAP-modified-UTF-7 (RFC 3501) in Klartext, z. B. Gel&APY-scht → Gelöscht."""
    def repl(m):
        chunk = m.group(1)
        if not chunk:
            return "&"
        b64 = chunk.replace(",", "/")
        b64 += "=" * (-len(b64) % 4)
        try:
            return base64.b64decode(b64).decode("utf-16-be")
        except Exception:
            return m.group(0)
    return re.sub(r"&([^-]*)-", repl, name)


def _utf7_encode(text: str) -> str:
    """Klartext in IMAP-modified-UTF-7, z. B. Gelöscht → Gel&APY-scht."""
    out, buf = [], []

    def flush():
        if buf:
            b64 = base64.b64encode("".join(buf).encode("utf-16-be")).decode().rstrip("=").replace("/", ",")
            out.append("&" + b64 + "-")
            buf.clear()
    for ch in text:
        if 0x20 <= ord(ch) <= 0x7E:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            buf.append(ch)
    flush()
    return "".join(out)


def _unquote_delim(d: str) -> str:
    if d.upper() == "NIL":
        return ""
    return d[1:-1].replace('\\"', '"').replace("\\\\", "\\")


def _list_raw(conn) -> list[tuple[str, str, str]]:
    """[(Flags, Trennzeichen, Ordnername wie vom Server)]"""
    typ, data = conn.list()
    out = []
    for item in data or []:
        if isinstance(item, tuple):          # Name als Literal
            line = item[0].decode(errors="replace")
            m = _LIST_RE.match(line.rsplit("{", 1)[0] + '""')
            if m:
                out.append((m.group("flags"), _unquote_delim(m.group("delim")), item[1].decode(errors="replace")))
            continue
        if not item:
            continue
        line = item.decode(errors="replace")
        m = _LIST_RE.match(line)
        if not m:
            continue
        name = m.group("name").strip()
        if name.startswith('"') and name.endswith('"'):
            name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        out.append((m.group("flags"), _unquote_delim(m.group("delim")), name))
    return out


def _list_folders(conn) -> list[tuple[str, str]]:
    """[(Flags, Ordnername wie vom Server)]"""
    return [(f, n) for f, d, n in _list_raw(conn)]


def find_trash(conn) -> str | None:
    folders = _list_folders(conn)
    for flags, name in folders:                      # RFC 6154: Attribut \Trash
        if "\\trash" in flags.lower():
            return name
    by_name = {_utf7_decode(n).lower(): n for f, n in folders if "\\noselect" not in f.lower()}
    for cand in TRASH_NAMES:
        if cand in by_name:
            return by_name[cand]
    for low, n in by_name.items():                   # z. B. "INBOX/Papierkorb"
        if re.split(r"[./]", low)[-1] in TRASH_NAMES:
            return n
    return None


def _quote(mailbox: str) -> str:
    return '"' + mailbox.replace("\\", "\\\\").replace('"', '\\"') + '"'


def delete_messages(acc: dict, uids: list[str], permanent: bool = False, folder: str | None = None) -> str:
    """Löscht Nachrichten auf dem Server.

    Standard: in den Papierkorb des Postfachs verschieben (wiederherstellbar).
    permanent=True: als gelöscht markieren und endgültig entfernen (EXPUNGE).
    Gibt zurück, was passiert ist: "trash:<Ordner>" oder "expunged".
    """
    uids = [str(u) for u in uids if str(u).isdigit()]
    if not uids:
        raise ValueError("Keine gültige Nachricht angegeben")
    uidset = ",".join(uids)
    folder = _folder(acc, folder)
    conn = connect(acc)
    try:
        _select(conn, folder)
        caps = {c.upper() for c in conn.capabilities}
        if not permanent:
            trash = find_trash(conn)
            if not trash:
                raise NoTrashError("Kein Papierkorb auf dem Server gefunden")
            if _utf7_decode(trash).lower() == _utf7_decode(folder).lower():
                permanent = True                     # Mail liegt schon im Papierkorb
            else:
                if "MOVE" in caps:
                    typ, data = conn.uid("MOVE", uidset, _quote(trash))
                    if typ != "OK":
                        raise RuntimeError(f"Verschieben fehlgeschlagen: {data}")
                    return "trash:" + _utf7_decode(trash)
                typ, data = conn.uid("COPY", uidset, _quote(trash))
                if typ != "OK":
                    raise RuntimeError(f"Kopieren in den Papierkorb fehlgeschlagen: {data}")
                result = "trash:" + _utf7_decode(trash)
        if permanent:
            result = "expunged"
        typ, data = conn.uid("STORE", uidset, "+FLAGS.SILENT", "(\\Deleted)")
        if typ != "OK":
            raise RuntimeError(f"Markieren fehlgeschlagen: {data}")
        if "UIDPLUS" in caps:
            conn.uid("EXPUNGE", uidset)
        else:
            conn.expunge()
        return result
    finally:
        try:
            conn.logout()
        except Exception:
            pass


# ------------------------------------------------ Ordner und Verschieben ----
SPECIAL_ATTRS = {"\\sent": "sent", "\\drafts": "drafts", "\\junk": "junk", "\\trash": "trash",
                 "\\archive": "archive", "\\all": "all", "\\flagged": "flagged"}
SPECIAL_NAMES = {
    "sent": ("gesendet", "gesendete objekte", "gesendete elemente", "sent", "sent items", "sent messages",
             "sent mail"),
    "drafts": ("entwürfe", "entwurf", "drafts", "draft"),
    "junk": ("spam", "junk", "junk e-mail", "junk-e-mail", "spamverdacht", "unerwünscht"),
    "trash": TRASH_NAMES,
    "archive": ("archiv", "archive", "archives"),
}
SPECIAL_RANK = {"inbox": 0, "drafts": 1, "sent": 2, "junk": 3, "trash": 4, "archive": 5, "all": 6, "flagged": 7}


def _special(flags: str, name: str, leaf: str) -> str | None:
    if name.upper() == "INBOX":
        return "inbox"
    low = flags.lower()
    for attr, kind in SPECIAL_ATTRS.items():
        if attr in low.split():
            return kind
    leaf = leaf.lower()
    for kind, names in SPECIAL_NAMES.items():
        if leaf in names:
            return kind
    return None


def list_folders(acc: dict, counts: bool = True) -> list[dict]:
    """Ordnerbaum des Postfachs, fertig sortiert (Eltern vor Kindern, Sonderordner oben).

    Jeder Eintrag: name (wie vom Server, für weitere Befehle), label (Klartext), path (Klartext mit /),
    depth, special, selectable, unseen, total.
    """
    conn = connect(acc)
    try:
        raw = [(f, d, n) for f, d, n in _list_raw(conn) if "\\nonexistent" not in f.lower()]
        names = {n for _, _, n in raw}
        nodes = {}
        for flags, delim, name in raw:
            parts = name.split(delim) if delim else [name]
            parent = None
            for i in range(len(parts) - 1, 0, -1):   # nächster vorhandener Vorfahr
                cand = delim.join(parts[:i])
                if cand in names:
                    parent = cand
                    break
            leaf = name[len(parent) + len(delim):] if parent else name
            label = "Posteingang" if name.upper() == "INBOX" else _utf7_decode(leaf)
            nodes[name] = {
                "name": name, "label": label, "parent": parent, "delim": delim,
                "special": _special(flags, name, _utf7_decode(parts[-1])),
                "selectable": "\\noselect" not in flags.lower(),
                "unseen": None, "total": None,
            }
        if counts:
            for node in nodes.values():
                if not node["selectable"]:
                    continue
                try:
                    typ, data = conn.status(_quote(node["name"]), "(MESSAGES UNSEEN)")
                except Exception:
                    continue
                text = b" ".join(x if isinstance(x, bytes) else b" ".join(x) for x in (data or []) if x).decode(
                    errors="replace")
                m1, m2 = re.search(r"MESSAGES (\d+)", text), re.search(r"UNSEEN (\d+)", text)
                node["total"] = int(m1.group(1)) if m1 else None
                node["unseen"] = int(m2.group(1)) if m2 else None
    finally:
        try:
            conn.logout()
        except Exception:
            pass

    kids = {}
    for node in nodes.values():
        kids.setdefault(node["parent"], []).append(node)
    key = lambda n: (SPECIAL_RANK.get(n["special"], 9), n["label"].lower())
    out = []

    def walk(parent, depth, path):
        for node in sorted(kids.get(parent, []), key=key):
            node = dict(node, depth=depth, path=(path + "/" if path else "") + node["label"])
            out.append(node)
            walk(node["name"], depth + 1, node["path"])
    walk(None, 0, "")
    return out


def move_messages(acc: dict, uids: list[str], target: str, folder: str | None = None) -> str:
    """Verschiebt Nachrichten innerhalb desselben Postfachs in einen anderen Ordner.

    Mit UID MOVE, sonst UID COPY + \\Deleted + (UID) EXPUNGE. Gibt den Zielordner im Klartext zurück.
    """
    uids = [str(u) for u in uids if str(u).isdigit()]
    if not uids:
        raise ValueError("Keine gültige Nachricht angegeben")
    folder = _folder(acc, folder)
    if not target:
        raise ValueError("Kein Zielordner angegeben")
    if target == folder:
        raise ValueError("Die Mails liegen schon in diesem Ordner")
    uidset = ",".join(uids)
    conn = connect(acc)
    try:
        known = {n: f for f, n in _list_folders(conn)}
        if target not in known:
            raise ValueError(f"Ordner {_utf7_decode(target)} gibt es in diesem Postfach nicht")
        if "\\noselect" in known[target].lower():
            raise ValueError(f"In {_utf7_decode(target)} können keine Mails liegen")
        _select(conn, folder)
        caps = {c.upper() for c in conn.capabilities}
        if "MOVE" in caps:
            typ, data = conn.uid("MOVE", uidset, _quote(target))
            if typ != "OK":
                raise RuntimeError(f"Verschieben fehlgeschlagen: {data}")
            return _utf7_decode(target)
        typ, data = conn.uid("COPY", uidset, _quote(target))
        if typ != "OK":
            raise RuntimeError(f"Kopieren fehlgeschlagen: {data}")
        typ, data = conn.uid("STORE", uidset, "+FLAGS.SILENT", "(\\Deleted)")
        if typ != "OK":
            raise RuntimeError(f"Kopiert, aber Original nicht entfernt: {data}")
        if "UIDPLUS" in caps:
            conn.uid("EXPUNGE", uidset)
        else:
            conn.expunge()
        return _utf7_decode(target)
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _uid_ranges(uids) -> str:
    """UIDs als kurze Bereichsliste, z. B. 1:5,7,9:12 (hält die Befehlszeile auch bei Tausenden Mails kurz)."""
    nums = sorted({int(u) for u in uids})
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}:{nums[j]}")
        i = j + 1
    return ",".join(out)


def empty_folder(acc: dict, folder: str) -> tuple[int, str]:
    """Leert Papierkorb oder Spam-Ordner auf einmal (alle Mails im Ordner, nicht nur die geladenen).

    Papierkorb: endgültig löschen. Spam: alles in den Papierkorb verschieben.
    Gibt (Anzahl, "expunged" | "trash:<Ordner>" | "empty") zurück. Andere Ordner werden abgelehnt.
    """
    conn = connect(acc)
    try:
        raw = _list_raw(conn)
        info = {n: (f, d) for f, d, n in raw}
        if folder not in info:
            raise ValueError(f"Ordner {_utf7_decode(folder)} gibt es in diesem Postfach nicht")
        flags, delim = info[folder]
        kind = _special(flags, folder, _utf7_decode(folder.split(delim)[-1] if delim else folder))
        if kind not in ("trash", "junk"):
            raise ValueError("Auf einmal leeren lassen sich nur Papierkorb und Spam-Ordner")
        trash = None
        if kind == "junk":
            trash = find_trash(conn)
            if not trash:
                raise NoTrashError("Kein Papierkorb auf dem Server gefunden")
        _select(conn, folder)
        typ, data = conn.uid("SEARCH", None, "ALL")
        uids = data[0].split() if data and data[0] else []
        if not uids:
            return 0, "empty"
        uidset = _uid_ranges(uids)
        caps = {c.upper() for c in conn.capabilities}
        if trash:
            if "MOVE" in caps:
                typ, data = conn.uid("MOVE", uidset, _quote(trash))
                if typ != "OK":
                    raise RuntimeError(f"Verschieben fehlgeschlagen: {data}")
                return len(uids), "trash:" + _utf7_decode(trash)
            typ, data = conn.uid("COPY", uidset, _quote(trash))
            if typ != "OK":
                raise RuntimeError(f"Kopieren in den Papierkorb fehlgeschlagen: {data}")
        typ, data = conn.uid("STORE", uidset, "+FLAGS.SILENT", "(\\Deleted)")
        if typ != "OK":
            raise RuntimeError(f"Markieren fehlgeschlagen: {data}")
        if "UIDPLUS" in caps:
            conn.uid("EXPUNGE", uidset)
        else:
            conn.expunge()
        return len(uids), ("trash:" + _utf7_decode(trash)) if trash else "expunged"
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def create_folder(acc: dict, label: str, parent: str | None = None) -> str:
    """Legt einen Ordner an (optional als Unterordner) und abonniert ihn. Gibt den Servernamen zurück."""
    label = (label or "").strip()
    if not label:
        raise ValueError("Ordnernamen angeben")
    if any(c in label for c in "\r\n\x00*%"):
        raise ValueError("Ungültige Zeichen im Ordnernamen")
    conn = connect(acc)
    try:
        raw = _list_raw(conn)
        delim = next((d for f, d, n in raw if d), "/")
        if delim in label:
            raise ValueError(f"Das Zeichen {delim} ist in Ordnernamen hier nicht erlaubt")
        if parent and parent not in {n for f, d, n in raw}:
            raise ValueError("Übergeordneter Ordner nicht gefunden")
        name = (parent + delim if parent else "") + _utf7_encode(label)
        if name.lower() in {n.lower() for f, d, n in raw}:
            raise ValueError(f"Ordner {label} gibt es schon")
        typ, data = conn.create(_quote(name))
        if typ != "OK":
            raise RuntimeError(f"Ordner anlegen fehlgeschlagen: {data}")
        try:
            conn.subscribe(_quote(name))           # damit die Webmail ihn auch zeigt
        except Exception:
            pass
        return name
    finally:
        try:
            conn.logout()
        except Exception:
            pass


# ---------------------------------------------------------------- Ablage ----
ARCHIVE_DIR = os.environ.get("MAILSAMMLER_ABLAGE") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ablage")


def _safe_name(text: str, maxlen: int = 80) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text or "")
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:maxlen].rstrip(" .") or "ohne Titel"


def save_message(acc: dict, uid: str, raw: bytes | None = None, folder: str | None = None) -> str:
    """Speichert die Mail unverändert als .eml unter ablage\\<Konto>\\. Gibt den Pfad zurück."""
    if raw is None:
        raw = fetch_raw(acc, uid, folder)
    msg = email.message_from_bytes(raw)
    try:
        dt = email.utils.parsedate_to_datetime(msg.get("Date"))
        day = dt.strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        day = datetime.now().strftime("%Y-%m-%d")
    name, addr = _first_addr(msg.get("From"))
    subject = decode_header(msg.get("Subject")) or "kein Betreff"
    folder = os.path.join(ARCHIVE_DIR, _safe_name(acc["name"], 60))
    os.makedirs(folder, exist_ok=True)
    base = f"{day} {_safe_name(name or addr, 40)} – {_safe_name(subject)}"
    path = os.path.join(folder, base + ".eml")
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({n}).eml")
        n += 1
    with open(path, "wb") as f:
        f.write(raw)
    return path


def mark_seen(acc: dict, uid: str, folder: str | None = None) -> None:
    if not str(uid).isdigit():
        raise ValueError("Ungültige Nachrichtennummer")
    conn = connect(acc)
    try:
        _select(conn, _folder(acc, folder))
        conn.uid("STORE", uid, "+FLAGS", "(\\Seen)")
    finally:
        try:
            conn.logout()
        except Exception:
            pass


# ------------------------------------------------------------- Antworten ----
def smtp_settings(acc: dict) -> tuple[str, int, str]:
    """Postausgang des Kontos; fehlt er, die Voreinstellung des Anbieters."""
    host = (acc.get("smtp_host") or "").strip()
    if host:
        return host, int(acc.get("smtp_port") or 587), acc.get("smtp_security") or "STARTTLS"
    preset = SMTP_PRESETS.get(acc.get("preset") or "")
    if preset and preset[0]:
        return preset
    raise ValueError("Für dieses Postfach ist kein Postausgangsserver (SMTP) eingetragen. "
                     "Im Postfach bearbeiten (✎) nachtragen.")


def own_address(acc: dict) -> str:
    addr = (acc.get("from_addr") or acc.get("user") or "").strip()
    if "@" not in addr:
        raise ValueError("Absenderadresse fehlt – im Postfach (✎) eintragen.")
    return addr


def _addr_list(*values) -> list[tuple[str, str]]:
    # erst Adressen trennen, dann Namen dekodieren (sonst zerfällt „Müller, Jürgen“ am Komma)
    return [(decode_header(n), a) for n, a in email.utils.getaddresses([str(v) for v in values if v]) if "@" in a]


def reply_info(acc: dict, msg) -> dict:
    """Vorschlag für Empfänger und Betreff einer Antwort."""
    me = own_address(acc).lower()
    to = _addr_list(msg.get("Reply-To")) or _addr_list(msg.get("From"))
    if to and all(x[1].lower() == me for x in to):  # eigene Mail (z. B. aus Gesendet): an deren Empfänger
        to = [x for x in _addr_list(msg.get("To")) if x[1].lower() != me] or to
    others = [x for x in _addr_list(msg.get("To"), msg.get("Cc"))
              if x[1].lower() != me and x[1].lower() not in {t[1].lower() for t in to}]
    subj = decode_header(msg.get("Subject"))
    if not re.match(r"^\s*(re|aw|antw)\s*:", subj, re.I):
        subj = "Re: " + subj
    def fmt(xs):                                  # lesbar fürs Eingabefeld, Umlaute nicht kodiert
        out = []
        for n, a in xs:
            if n and re.search(r'[,;<>@"()\[\]:\\]', n):
                n = '"' + n.replace("\\", "\\\\").replace('"', '\\"') + '"'
            out.append(f"{n} <{a}>" if n else a)
        return out
    return {"to": fmt(to), "cc_all": fmt(others), "subject": subj}


def _clean_recipients(text: str) -> list[str]:
    out = []
    for name, addr in email.utils.getaddresses([text or ""]):
        addr = addr.strip()
        if not addr:
            continue
        if not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", addr):
            raise ValueError(f"Ungültige Adresse: {addr}")
        out.append(email.utils.formataddr((name, addr)) if name else addr)
    return out


def forward_subject(msg) -> str:
    subj = decode_header(msg.get("Subject"))
    return subj if re.match(r"^\s*(wg|fwd?)\s*:", subj, re.I) else "WG: " + subj


def build_reply(acc: dict, original, to: str, cc: str, subject: str, text: str,
                attachments: list[tuple[str, bytes]] | None = None) -> EmailMessage:
    """Fertige Mail: Text und Anhänge; mit original=Antwort (In-Reply-To, References), ohne = neue Mail
    oder Weiterleitung."""
    to_l, cc_l = _clean_recipients(to), _clean_recipients(cc)
    if not to_l:
        raise ValueError("Mindestens einen Empfänger angeben.")
    if any(c in (subject or "") for c in "\r\n"):
        raise ValueError("Ungültiger Betreff")
    msg = EmailMessage()
    sender = own_address(acc)
    name = (acc.get("from_name") or "").strip()
    msg["From"] = email.utils.formataddr((name, sender)) if name else sender
    msg["To"] = ", ".join(to_l)
    if cc_l:
        msg["Cc"] = ", ".join(cc_l)
    msg["Subject"] = subject or "(kein Betreff)"
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain=sender.split("@", 1)[1])
    if original is not None:
        mid = (original.get("Message-ID") or "").strip()
        if mid:
            msg["In-Reply-To"] = mid
            refs = (original.get("References") or "").split()
            msg["References"] = " ".join((refs + [mid])[-20:])
    msg.set_content(text or "", charset="utf-8")
    total = 0
    for fname, data in attachments or []:
        total += len(data)
        ctype = mimetypes.guess_type(fname)[0] or "application/octet-stream"
        main, sub = ctype.split("/", 1)
        msg.add_attachment(data, maintype=main, subtype=sub, filename=_safe_name(fname, 120))
    if total > MAX_SEND_BYTES:
        raise ValueError(f"Anhänge zusammen {total / 1048576:.1f} MB – erlaubt sind höchstens "
                         f"{MAX_SEND_BYTES // 1048576} MB.")
    return msg


def _smtp_connect(acc: dict) -> smtplib.SMTP:
    host, port, mode = smtp_settings(acc)
    ctx = ssl.create_default_context()
    if host in ("127.0.0.1", "localhost"):
        ctx.check_hostname = False               # lokale Bridge mit eigenem Zertifikat
        ctx.verify_mode = ssl.CERT_NONE
    if mode == "SSL":
        conn = smtplib.SMTP_SSL(host, port, context=ctx, timeout=60)
    else:
        conn = smtplib.SMTP(host, port, timeout=60)
    try:
        if mode != "SSL":
            conn.ehlo()
            if mode == "STARTTLS":
                conn.starttls(context=ctx)
                conn.ehlo()
        conn.login(acc["user"], unprotect(acc["password"]))
    except BaseException:
        conn.close()
        raise
    return conn


def find_sent(conn) -> str | None:
    folders = _list_folders(conn)
    for flags, name in folders:
        if "\\sent" in flags.lower().split():
            return name
    for flags, name in folders:
        leaf = re.split(r"[./]", _utf7_decode(name))[-1].lower()
        if leaf in SPECIAL_NAMES["sent"] and "\\noselect" not in flags.lower():
            return name
    return None


def send_reply(acc: dict, msg: EmailMessage, reply_to_uid: str | None = None,
               folder: str | None = None) -> dict:
    """Verschickt die Mail per SMTP, legt eine Kopie in "Gesendet" ab und markiert das Original als beantwortet.

    Gibt {"sent": True, "copy": Ordner|None, "warning": Text|None} zurück. Scheitert nur die Ablage der
    Kopie, gilt die Mail trotzdem als verschickt.
    """
    conn = _smtp_connect(acc)
    try:
        conn.send_message(msg)
    finally:
        try:
            conn.quit()
        except Exception:
            pass
    out = {"sent": True, "copy": None, "warning": None}
    try:
        imap = connect(acc)
        try:
            if acc.get("preset") not in SENT_COPY_BY_SERVER:
                sent = find_sent(imap)
                if sent:
                    raw = msg.as_bytes(policy=email.policy.SMTP)
                    typ, data = imap.append(_quote(sent), "(\\Seen)", imaplib.Time2Internaldate(time.time()), raw)
                    if typ == "OK":
                        out["copy"] = _utf7_decode(sent)
                    else:
                        out["warning"] = f"Kopie in Gesendet nicht abgelegt: {data}"
                else:
                    out["warning"] = "Kein Ordner „Gesendet“ gefunden – keine Kopie abgelegt."
            if reply_to_uid and str(reply_to_uid).isdigit():
                _select(imap, _folder(acc, folder))
                imap.uid("STORE", str(reply_to_uid), "+FLAGS", "(\\Answered)")
        finally:
            try:
                imap.logout()
            except Exception:
                pass
    except Exception as e:
        out["warning"] = f"Verschickt, aber Nacharbeit im Postfach fehlgeschlagen: {e}"
    return out


LINK_SCHEMES = ("http", "https", "mailto")
_BAD_URL_CHARS = re.compile(r'[\x00-\x20\x7f"<>\\]')


def safe_web_url(url: str) -> str:
    """Prüft einen Link aus einer Mail, bevor er im Browser geöffnet wird. Nur http/https mit Servernamen;
    alles andere (javascript:, file:, Windows-Protokolle, Netzwerkpfade) wird abgelehnt."""
    url = (url or "").strip()
    if not url or len(url) > 4096 or _BAD_URL_CHARS.search(url):
        raise ValueError("Ungültiger Link")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError("Nur Links auf Webseiten (http/https) werden geöffnet")
    if parts.username or parts.password:
        raise ValueError("Link mit eingebetteten Anmeldedaten – aus Sicherheitsgründen nicht geöffnet")
    return url


def _link_target(href: str | None) -> str | None:
    href = (href or "").strip()
    if not href or len(href) > 4096 or _BAD_URL_CHARS.search(href):
        return None
    scheme = urllib.parse.urlsplit(href).scheme.lower()
    return href if scheme in LINK_SCHEMES else None


class _HtmlToText(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.links = [], 0, []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag == "a":
            # Linkziel merken; der Text des Links wird wie bisher ausgegeben
            self.links.append((_link_target(dict(attrs).get("href")), len(self.out)))
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self.skip:
            self.skip -= 1
        elif tag == "a" and self.links:
            href, start = self.links.pop()
            if href and not self.skip:
                text = "".join(self.out[start:])
                bare = href[7:] if href.lower().startswith("mailto:") else href
                # Ziel immer sichtbar machen, außer der Linktext ist schon genau die Adresse
                if bare not in text:
                    self.out.append(f" <{href}>")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(src: str) -> str:
    p = _HtmlToText()
    p.feed(src)
    text = html.unescape("".join(p.out))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def _part_text(part) -> str:
    payload = part.get_payload(decode=True) or b""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("latin-1", errors="replace")


def body_and_attachments(msg) -> tuple[str, list]:
    plain, htm, attachments = None, None, []
    for part in msg.walk():
        if part.is_multipart():
            continue
        fname = part.get_filename()
        disp = (part.get("Content-Disposition") or "").lower()
        if fname or disp.startswith("attachment"):
            attachments.append((decode_header(fname) or "anhang.bin", part))
            continue
        ctype = part.get_content_type()
        if ctype == "text/plain" and plain is None:
            plain = _part_text(part)
        elif ctype == "text/html" and htm is None:
            htm = _part_text(part)
    if plain and plain.strip():
        return plain, attachments
    if htm:
        return html_to_text(htm), attachments
    return "(kein Textinhalt)", attachments


# ------------------------------------------------------------- Autostart ----
def _python_gui() -> str:
    """Python ohne Konsolenfenster (Windows: pythonw.exe)."""
    if IS_WIN:
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        return pyw if os.path.exists(pyw) else sys.executable
    return sys.executable


STARTER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Mailsammler starten.pyw")
if IS_WIN:
    _STARTUP_DIR = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
    STARTUP_LINK = os.path.join(_STARTUP_DIR, "Digitale Müllabfuhr.cmd")
    OLD_STARTUP_LINK = os.path.join(_STARTUP_DIR, "Mailsammler.cmd")
else:
    _STARTUP_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")
    STARTUP_LINK = os.path.join(_STARTUP_DIR, "digitale-muellabfuhr.desktop")
    OLD_STARTUP_LINK = os.path.join(_STARTUP_DIR, "mailsammler.desktop")


def autostart_enabled() -> bool:
    return os.path.exists(STARTUP_LINK) or os.path.exists(OLD_STARTUP_LINK)


def migrate_autostart() -> None:
    """Alten Autostart-Eintrag „Mailsammler“ durch den neuen Namen ersetzen."""
    if os.path.exists(OLD_STARTUP_LINK):
        set_autostart(True)


def set_autostart(on: bool) -> None:
    if os.path.exists(OLD_STARTUP_LINK):
        os.remove(OLD_STARTUP_LINK)
    if not on:
        if os.path.exists(STARTUP_LINK):
            os.remove(STARTUP_LINK)
        return
    os.makedirs(os.path.dirname(STARTUP_LINK), exist_ok=True)
    if IS_WIN:
        with open(STARTUP_LINK, "w", encoding="utf-8") as f:
            f.write(f'@start "" "{_python_gui()}" "{STARTER}"\r\n')
    else:
        with open(STARTUP_LINK, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Digitale Müllabfuhr\n"
                    f'Exec="{_python_gui()}" "{STARTER}"\n'
                    "X-GNOME-Autostart-enabled=true\nNoDisplay=true\n")


def open_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    if IS_WIN:
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)


def main():
    import mailsammler_tk
    mailsammler_tk.main()


if __name__ == "__main__":
    main()

"""Digitale Müllabfuhr – Dashboard-Oberfläche.

Startet einen lokalen Server (nur 127.0.0.1, Zugriff nur mit Zufallsschlüssel)
und öffnet die Oberfläche als App-Fenster in Edge, Chrome, Chromium oder Brave
(Windows und Linux); sonst im Standardbrowser.
Der Abruf der Postfächer läuft weiterhin über mailsammler.py.
"""

import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import mailsammler as core

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "web")
RUN_FILE = os.path.join(core.CONFIG_DIR, "laufend.json")
IDLE_EXIT_SECONDS = 150  # Fenster zu → Server beendet sich nach dieser Zeit


class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.cfg = core.load_config()
        self.mails: list[dict] = []
        self.status: dict[str, dict] = {}
        self.loading = False
        self.last_refresh = None
        self.msg_cache: dict[tuple, object] = {}
        self.last_ping = time.time()
        self.next_auto = None

    # -- Konten --
    def account(self, name):
        return next((a for a in self.cfg["accounts"] if a["name"] == name), None)

    def public_accounts(self):
        out = []
        for i, a in enumerate(self.cfg["accounts"]):
            st = self.status.get(a["name"], {})
            out.append({
                "name": a["name"], "user": a["user"], "host": a["host"], "port": a["port"],
                "security": a.get("security", "SSL"), "folder": a.get("folder", "INBOX"),
                "preset": a.get("preset", "Eigener Server"), "color": i,
                "smtp_host": a.get("smtp_host") or core.SMTP_PRESETS.get(a.get("preset") or "", ("",))[0],
                "smtp_port": a.get("smtp_port") or core.SMTP_PRESETS.get(a.get("preset") or "", ("", 587))[1],
                "smtp_security": a.get("smtp_security") or core.SMTP_PRESETS.get(a.get("preset") or "",
                                                                                ("", 0, "STARTTLS"))[2],
                "from_name": a.get("from_name", ""),
                "state": st.get("state", "idle"), "error": st.get("error"),
            })
        return out

    # -- Abruf --
    def refresh(self):
        with self.lock:
            if self.loading or not self.cfg["accounts"]:
                return False
            self.loading = True
            accs = [dict(a) for a in self.cfg["accounts"]]
            limit = self.cfg["limit"]
            for a in accs:
                self.status[a["name"]] = {"state": "loading"}
        threading.Thread(target=self._refresh_worker, args=(accs, limit), daemon=True).start()
        return True

    def _refresh_worker(self, accs, limit):
        results, threads = {}, []

        def one(acc):
            try:
                results[acc["name"]] = (core.fetch_headers(acc, limit), None)
            except Exception as e:
                results[acc["name"]] = (None, str(e))

        for a in accs:
            t = threading.Thread(target=one, args=(a,), daemon=True)
            t.start()
            threads.append(t)
        for t in threads:
            t.join(timeout=120)
        with self.lock:
            mails = []
            for a in accs:
                res, err = results.get(a["name"], (None, "Zeitüberschreitung"))
                if err:
                    self.status[a["name"]] = {"state": "error", "error": err}
                    # alte Mails dieses Kontos behalten
                    mails.extend(m for m in self.mails if m["account"] == a["name"])
                else:
                    self.status[a["name"]] = {"state": "ok"}
                    mails.extend(res)
            self.mails = mails
            self.loading = False
            self.last_refresh = datetime.now().astimezone()
            self._plan_next()

    def _plan_next(self):
        iv = self.cfg.get("interval_min", 0)
        self.next_auto = time.time() + iv * 60 if iv > 0 else None

    def snapshot(self):
        with self.lock:
            mails = sorted(self.mails, key=lambda m: m["date"], reverse=True)
            return {
                "accounts": self.public_accounts(),
                "mails": [mail_json(m) for m in mails],
                "loading": self.loading,
                "last_refresh": self.last_refresh.isoformat() if self.last_refresh else None,
                "settings": {
                    "limit": self.cfg["limit"], "interval_min": self.cfg["interval_min"],
                    "autostart": core.autostart_enabled(),
                },
            }

    def folder_of(self, name, folder=None):
        acc = self.account(name)
        if not acc:
            raise ValueError("Konto unbekannt")
        return acc, folder or acc.get("folder") or "INBOX"

    def message(self, name, uid, folder=None):
        acc, folder = self.folder_of(name, folder)
        key = (name, folder, uid)
        with self.lock:
            msg = self.msg_cache.get(key)
        if msg is None:
            msg = core.fetch_message(acc, uid, folder)
            with self.lock:
                self.msg_cache[key] = msg
                while len(self.msg_cache) > 40:
                    self.msg_cache.pop(next(iter(self.msg_cache)))
        return msg


def mail_json(m):
    return {"account": m["account"], "folder": m["folder"], "uid": m["uid"], "from": m["from"],
            "from_addr": m["from_addr"], "to": m.get("to", ""), "subject": m["subject"],
            "date": m["date"].isoformat(), "unread": m["unread"]}


# Links aus Mails im Standardbrowser des Systems öffnen (in Tests ersetzbar)
open_external = webbrowser.open

STATE = State()
TOKEN = secrets.token_urlsafe(24)


def account_from_payload(p: dict, existing: dict | None) -> dict:
    user = (p.get("user") or "").strip()
    host = (p.get("host") or "").strip()
    if not user or not host:
        raise ValueError("Benutzer und Server angeben.")
    try:
        port = int(p.get("port") or 993)
    except ValueError:
        raise ValueError("Port muss eine Zahl sein.")
    pw = p.get("password") or ""
    if pw:
        enc = core.protect(pw)
    elif existing and existing.get("password"):
        enc = existing["password"]
    else:
        raise ValueError("Passwort angeben.")
    try:
        smtp_port = int(p.get("smtp_port") or 587)
    except ValueError:
        raise ValueError("SMTP-Port muss eine Zahl sein.")
    return {
        "smtp_host": (p.get("smtp_host") or "").strip(), "smtp_port": smtp_port,
        "smtp_security": p.get("smtp_security") if p.get("smtp_security") in ("SSL", "STARTTLS") else "STARTTLS",
        "from_name": (p.get("from_name") or "").strip(),
        "preset": p.get("preset") or "Eigener Server",
        "name": (p.get("name") or "").strip() or user,
        "user": user, "password": enc, "host": host, "port": port,
        "security": p.get("security") if p.get("security") in ("SSL", "STARTTLS") else "SSL",
        "folder": (p.get("folder") or "").strip() or "INBOX",
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "DigitaleMuellabfuhr"

    def log_message(self, *a):
        pass

    # -- Hilfen --
    def _host_ok(self):
        host = self.headers.get("Host", "")
        return host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

    def _token_ok(self, query):
        t = self.headers.get("X-Token") or query.get("t", [""])[0]
        return secrets.compare_digest(t, TOKEN)

    def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 40 * 1024 * 1024:
            raise ValueError("Zu groß: höchstens etwa 20 MB Anhänge je Mail.")
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _guard(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if not self._host_ok() or not self._token_ok(q):
            self._send(403, b"Kein Zugriff", "text/plain; charset=utf-8")
            return None, None
        return url.path, q

    # -- GET --
    def do_GET(self):
        path, q = self._guard()
        if path is None:
            return
        STATE.last_ping = time.time()
        try:
            if path == "/":
                with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                    csp = ("default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                           "img-src data:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'")
                    self._send(200, f.read(), "text/html; charset=utf-8", {"Content-Security-Policy": csp})
            elif path == "/api/state":
                self._json(STATE.snapshot())
            elif path == "/api/presets":
                self._json({"presets": {k: {"host": v[0], "port": v[1], "security": v[2],
                                            "smtp_host": core.SMTP_PRESETS.get(k, ("", 587, "STARTTLS"))[0],
                                            "smtp_port": core.SMTP_PRESETS.get(k, ("", 587, "STARTTLS"))[1],
                                            "smtp_security": core.SMTP_PRESETS.get(k, ("", 587, "STARTTLS"))[2]}
                                        for k, v in core.PRESETS.items()},
                            "hints": core.PRESET_HINTS})
            elif path == "/api/folders":
                acc, _ = STATE.folder_of(q["account"][0])
                self._json({"account": acc["name"], "inbox": acc.get("folder") or "INBOX",
                            "folders": core.list_folders(acc)})
            elif path == "/api/folder":
                acc, folder = STATE.folder_of(q["account"][0], q.get("folder", [None])[0])
                mails = core.fetch_headers(acc, STATE.cfg["limit"], folder)
                mails.sort(key=lambda m: m["date"], reverse=True)
                self._json({"account": acc["name"], "folder": folder, "mails": [mail_json(m) for m in mails]})
            elif path == "/api/message":
                name, uid = q["account"][0], q["uid"][0]
                msg = STATE.message(name, uid, q.get("folder", [None])[0])
                body, atts = core.body_and_attachments(msg)
                try:
                    reply = core.reply_info(STATE.account(name), msg)
                except ValueError:
                    reply = None
                self._json({
                    "reply": reply, "forward_subject": core.forward_subject(msg),
                    "from": core.decode_header(msg.get("From")), "to": core.decode_header(msg.get("To")),
                    "cc": core.decode_header(msg.get("Cc")), "subject": core.decode_header(msg.get("Subject")),
                    "date": msg.get("Date", ""), "body": body,
                    "attachments": [{"name": n, "size": len(p.get_payload(decode=True) or b"")} for n, p in atts],
                })
            elif path == "/api/attachment":
                name, uid, i = q["account"][0], q["uid"][0], int(q["i"][0])
                _, atts = core.body_and_attachments(STATE.message(name, uid, q.get("folder", [None])[0]))
                fname, part = atts[i]
                data = part.get_payload(decode=True) or b""
                safe = re.sub(r'[\\/:*?"<>|\r\n]', "_", fname)
                self._send(200, data, "application/octet-stream", {
                    "Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(safe)})
            else:
                self._send(404, b"{}")
        except Exception as e:
            self._json({"error": str(e)}, 500)

    # -- POST --
    def do_POST(self):
        path, q = self._guard()
        if path is None:
            return
        STATE.last_ping = time.time()
        try:
            p = self._body()
            if path == "/api/ping":
                self._json({"ok": True})
            elif path == "/api/refresh":
                self._json({"started": STATE.refresh()})
            elif path == "/api/seen":
                acc, folder = STATE.folder_of(p["account"], p.get("folder"))
                core.mark_seen(acc, p["uid"], folder)
                with STATE.lock:
                    for m in STATE.mails:
                        if m["account"] == p["account"] and m["folder"] == folder and m["uid"] == p["uid"]:
                            m["unread"] = False
                self._json({"ok": True})
            elif path in ("/api/delete", "/api/archive", "/api/move"):
                name = p.get("account") or ""
                acc, folder = STATE.folder_of(name, p.get("folder"))
                uids = [str(u) for u in (p.get("uids") or [p.get("uid")]) if u]
                if not uids:
                    raise ValueError("Keine Nachricht angegeben")
                saved, result = [], None
                if path == "/api/move":
                    if p.get("target_account") and p["target_account"] != name:
                        raise ValueError("Verschieben geht nur innerhalb desselben Postfachs. Mails in ein anderes "
                                         "Postfach zu bringen hieße, sie dort neu hochzuladen – das macht die App "
                                         "nicht.")
                    result = core.move_messages(acc, uids, p.get("target") or "", folder)
                else:
                    if path == "/api/archive":
                        for uid in uids:
                            saved.append(core.save_message(acc, uid, folder=folder))
                    if path == "/api/delete" or p.get("delete"):
                        try:
                            result = core.delete_messages(acc, uids, permanent=bool(p.get("permanent")), folder=folder)
                        except core.NoTrashError as e:
                            self._json({"error": str(e), "code": "no_trash", "saved": saved}, 409)
                            return
                if result is not None:
                    with STATE.lock:
                        gone = set(uids)
                        STATE.mails = [m for m in STATE.mails
                                       if not (m["account"] == name and m["folder"] == folder and m["uid"] in gone)]
                        for uid in uids:
                            STATE.msg_cache.pop((name, folder, uid), None)
                    if path == "/api/move" and p.get("target") == (acc.get("folder") or "INBOX"):
                        STATE.refresh()          # zurück in den Posteingang: dort neu einlesen (neue UIDs)
                self._json({"ok": True, "result": result, "saved": saved})
            elif path == "/api/folder/empty":
                acc, folder = STATE.folder_of(p.get("account") or "", p.get("folder") or "")
                if folder == (acc.get("folder") or "INBOX"):
                    raise ValueError("Der Posteingang lässt sich nicht auf einmal leeren")
                try:
                    count, result = core.empty_folder(acc, folder)
                except core.NoTrashError as e:
                    self._json({"error": str(e), "code": "no_trash"}, 409)
                    return
                with STATE.lock:
                    for k in [k for k in STATE.msg_cache if k[0] == acc["name"] and k[1] == folder]:
                        STATE.msg_cache.pop(k, None)
                self._json({"ok": True, "count": count, "result": result})
            elif path == "/api/send":
                acc, folder = STATE.folder_of(p.get("account") or "", p.get("folder"))
                mode = p.get("mode") or "reply"           # reply | forward | new
                if mode not in ("reply", "forward", "new"):
                    raise ValueError("Unbekannte Versandart")
                uid = str(p.get("uid") or "")
                if mode != "new" and not uid.isdigit():
                    raise ValueError("Bezugsmail fehlt")
                original = STATE.message(acc["name"], uid, folder) if mode != "new" else None
                files = []
                if mode == "forward":                     # gewählte Anhänge des Originals mitschicken
                    _, orig_atts = core.body_and_attachments(original)
                    for i in p.get("forward_attachments") or []:
                        if not isinstance(i, int) or not 0 <= i < len(orig_atts):
                            raise ValueError("Anhang des Originals nicht gefunden")
                        files.append((orig_atts[i][0], orig_atts[i][1].get_payload(decode=True) or b""))
                for a in p.get("attachments") or []:
                    try:
                        files.append((str(a.get("name") or "anhang.bin"), base64.b64decode(a.get("data") or "",
                                                                                           validate=True)))
                    except ValueError:
                        raise ValueError(f"Anhang {a.get('name')} ist beschädigt")
                msg = core.build_reply(acc, original if mode == "reply" else None, p.get("to") or "",
                                       p.get("cc") or "", p.get("subject") or "", p.get("text") or "", files)
                res = core.send_reply(acc, msg, uid if mode == "reply" else None, folder)
                self._json({"ok": True, **res})
            elif path == "/api/folder/create":
                acc, _ = STATE.folder_of(p.get("account") or "")
                name = core.create_folder(acc, p.get("name") or "", p.get("parent") or None)
                self._json({"ok": True, "name": name})
            elif path == "/api/open-url":
                url = core.safe_web_url(p.get("url") or "")
                if not open_external(url):
                    raise RuntimeError("Kein Browser gefunden, der den Link öffnen kann")
                self._json({"ok": True})
            elif path == "/api/open-archive":
                core.open_folder(core.ARCHIVE_DIR)
                self._json({"ok": True, "path": core.ARCHIVE_DIR})
            elif path == "/api/account/test":
                acc = account_from_payload(p, STATE.account(p.get("original") or ""))
                try:
                    conn = core.connect(acc)
                    typ, data = conn.select(core._quote(acc["folder"]), readonly=True)
                    conn.logout()
                    smtp_ok = None
                    try:                         # Postausgang: nur anmelden, nichts senden
                        core.smtp_settings(acc)
                        s = core._smtp_connect(acc)
                        s.quit()
                        smtp_ok = True
                    except Exception as e:
                        smtp_ok = str(e)
                finally:
                    if p.get("password"):
                        core.forget(acc["password"])   # Testpasswort nicht im Schlüsselbund lassen
                if typ != "OK":
                    raise RuntimeError(f"Ordner {acc['folder']} nicht gefunden")
                self._json({"ok": True, "count": int(data[0]), "smtp": smtp_ok})
            elif path == "/api/account/save":
                with STATE.lock:
                    orig = p.get("original")
                    accs = STATE.cfg["accounts"]
                    idx = next((i for i, a in enumerate(accs) if a["name"] == orig), None) if orig else None
                    acc = account_from_payload(p, accs[idx] if idx is not None else None)
                    names = {a["name"] for i, a in enumerate(accs) if i != idx}
                    base, n = acc["name"], 2
                    while acc["name"] in names:
                        acc["name"] = f"{base} ({n})"
                        n += 1
                    if idx is None:
                        accs.append(acc)
                    else:
                        if accs[idx].get("password") != acc["password"]:
                            core.forget(accs[idx].get("password"))
                        accs[idx] = acc
                        if orig != acc["name"]:
                            for m in STATE.mails:
                                if m["account"] == orig:
                                    m["account"] = acc["name"]
                            STATE.status.pop(orig, None)
                    STATE.msg_cache.clear()
                    core.save_config(STATE.cfg)
                STATE.refresh()
                self._json({"ok": True, "name": acc["name"]})
            elif path == "/api/account/delete":
                with STATE.lock:
                    for a in STATE.cfg["accounts"]:
                        if a["name"] == p["name"]:
                            core.forget(a.get("password"))
                    STATE.cfg["accounts"] = [a for a in STATE.cfg["accounts"] if a["name"] != p["name"]]
                    STATE.mails = [m for m in STATE.mails if m["account"] != p["name"]]
                    STATE.status.pop(p["name"], None)
                    core.save_config(STATE.cfg)
                self._json({"ok": True})
            elif path == "/api/account/move":
                with STATE.lock:
                    accs = STATE.cfg["accounts"]
                    i = next(i for i, a in enumerate(accs) if a["name"] == p["name"])
                    j = i + (1 if p.get("dir", 1) > 0 else -1)
                    if 0 <= j < len(accs):
                        accs[i], accs[j] = accs[j], accs[i]
                        core.save_config(STATE.cfg)
                self._json({"ok": True})
            elif path == "/api/settings":
                with STATE.lock:
                    if "limit" in p:
                        STATE.cfg["limit"] = max(1, min(1000, int(p["limit"])))
                    if "interval_min" in p:
                        STATE.cfg["interval_min"] = max(0, min(240, int(p["interval_min"])))
                    core.save_config(STATE.cfg)
                    STATE._plan_next()
                if "autostart" in p:
                    core.set_autostart(bool(p["autostart"]))
                self._json({"ok": True})
            else:
                self._send(404, b"{}")
        except ValueError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:
            self._json({"error": str(e)}, 500)


# ------------------------------------------------------------ Fenster ----
def find_browser():
    """Chromium-basierter Browser für ein eigenes App-Fenster (--app)."""
    if core.IS_WIN:
        pf = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        rels = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Vivaldi\Application\vivaldi.exe"]
        for rel in rels:
            for base in pf:
                p = os.path.join(base, rel)
                if base and os.path.exists(p):
                    return p
        names = ("msedge", "chrome", "brave")
    else:
        names = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "brave-browser",
                 "brave", "microsoft-edge", "microsoft-edge-stable", "vivaldi", "vivaldi-stable")
    for exe in names:
        p = shutil.which(exe)
        if p:
            return p
    return None


def open_window(url):
    browser = find_browser()
    if not browser:
        webbrowser.open(url)
        return
    args = [browser, f"--app={url}", "--window-size=1440,900"]
    if core.IS_WIN:
        subprocess.Popen(args, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def existing_instance():
    """Läuft die App schon? Dann nur deren Fenster öffnen."""
    try:
        with open(RUN_FILE, encoding="utf-8") as f:
            info = json.load(f)
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/ping", data=b"{}", method="POST",
                                     headers={"X-Token": info["token"], "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=2).read()
        return f"http://127.0.0.1:{info['port']}/?t={info['token']}"
    except Exception:
        return None


def main():
    try:
        core.migrate_autostart()
    except OSError:
        pass
    url = existing_instance()
    if url:
        open_window(url)
        return
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_port
    os.makedirs(core.CONFIG_DIR, exist_ok=True)
    with open(RUN_FILE, "w", encoding="utf-8") as f:
        json.dump({"port": port, "token": TOKEN, "pid": os.getpid()}, f)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/?t={TOKEN}"
    STATE.refresh()
    if "--kein-fenster" not in sys.argv:
        open_window(url)
    STATE.last_ping = time.time()
    try:
        while time.time() - STATE.last_ping < IDLE_EXIT_SECONDS:
            if STATE.next_auto and time.time() >= STATE.next_auto:
                STATE.next_auto = None
                STATE.refresh()
            time.sleep(1)
    finally:
        server.shutdown()
        try:
            os.remove(RUN_FILE)
        except OSError:
            pass


if __name__ == "__main__":
    main()

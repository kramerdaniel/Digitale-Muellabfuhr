"""Neue Mail und Weiterleiten über die HTTP-Schnittstelle gegen Test-IMAP/SMTP (nichts geht ins Internet)."""
import base64, email, email.policy, json, os, sys, tempfile, threading, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
def _tmpdir():
    """Testdaten unter tests/_tmp (wird nicht eingecheckt)."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp")
    os.makedirs(d, exist_ok=True)
    return d


TMP = tempfile.mkdtemp(dir=_tmpdir(), prefix="neu-")
os.environ["MAILSAMMLER_DATEN"] = os.path.join(TMP, "daten")
os.environ["MAILSAMMLER_ABLAGE"] = os.path.join(TMP, "ablage")
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import mailsammler as core
import testserver as ts
imap, smtp = ts.start(), ts.start_smtp()
os.makedirs(core.CONFIG_DIR, exist_ok=True)
ACC = {"name": "GMX: Test", "preset": "GMX", "host": "127.0.0.1", "port": imap.server_address[1], "security": "PLAIN",
       "user": "erika@example.org", "password": core.protect("p"), "folder": "INBOX",
       "smtp_host": "127.0.0.1", "smtp_port": smtp.server_address[1], "smtp_security": "PLAIN", "from_name": "Erika"}
core.save_config({"accounts": [ACC], "limit": 50, "interval_min": 0})
import dashboard
srv = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler); port = srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()

def call(path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Token": dashboard.TOKEN, "Content-Type": "application/json", "Host": f"127.0.0.1:{port}"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as e:
        return {"status": e.code, **json.load(e)}

pdf = b"%PDF-1.4 " + bytes(range(256)) * 10
orig = email.message.EmailMessage()
orig["From"] = "Amt <amt@example.org>"; orig["To"] = "erika@example.org"; orig["Subject"] = "Bescheid März"
orig["Message-ID"] = "<orig1@example.org>"; orig["Date"] = "Tue, 01 Dec 2026 09:00:00 +0100"
orig.set_content("Sehr geehrter Frau M.,\nanbei der Bescheid.")
orig.add_attachment(pdf, maintype="application", subtype="pdf", filename="Bescheid März.pdf")
orig.add_attachment(b"zwei", maintype="text", subtype="plain", filename="b.txt")
uid = ts.BOX.add("INBOX", orig.as_bytes())
n_gesendet = len(ts.BOX.data["Gesendet"])

# 1) Vorschlag beim Lesen
d = call(f"/api/message?account=GMX%3A%20Test&folder=INBOX&uid={uid}")
assert d["forward_subject"] == "WG: Bescheid März" and len(d["attachments"]) == 2, d

# 2) Weiterleiten mit erstem Anhang des Originals + eigener Datei
r = call("/api/send", {"mode": "forward", "account": ACC["name"], "folder": "INBOX", "uid": str(uid), "to": "anna@example.org",
                       "cc": "", "subject": d["forward_subject"], "text": "Zur Info.\n\n-------- Weitergeleitete Nachricht --------",
                       "attachments": [{"name": "Notiz.txt", "data": base64.b64encode("Grüße".encode()).decode()}],
                       "forward_attachments": [0]})
assert r.get("ok") and r["copy"] == "Gesendet", r
frm, rcpt, raw = ts.SENT[-1]
got = email.message_from_bytes(raw, policy=email.policy.default)
atts = {p.get_filename(): p.get_payload(decode=True) for p in got.iter_attachments()}
assert rcpt == ["anna@example.org"] and got["Subject"] == "WG: Bescheid März", (rcpt, got["Subject"])
assert atts == {"Bescheid März.pdf": pdf, "Notiz.txt": "Grüße".encode()}, atts.keys()
assert "In-Reply-To" not in got
assert r"\Answered" not in ts.BOX.data["INBOX"][uid][1], "Weiterleiten darf nicht als beantwortet markieren"
print("Weiterleiten ok:", list(atts))

# 3) Neue Mail ohne Bezug
r = call("/api/send", {"mode": "new", "account": ACC["name"], "to": "Bert <bert@example.org>", "cc": "c@example.org",
                       "subject": "Termin", "text": "Hallo Bert", "attachments": []})
assert r.get("ok"), r
frm, rcpt, raw = ts.SENT[-1]
got = email.message_from_bytes(raw, policy=email.policy.default)
assert set(rcpt) == {"bert@example.org", "c@example.org"} and got["Subject"] == "Termin" and "In-Reply-To" not in got
assert str(got["From"]) == "Erika <erika@example.org>" and not list(got.iter_attachments())
assert len(ts.BOX.data["Gesendet"]) == n_gesendet + 2
print("Neue Mail ok")

# 4) Fehlerfälle
for body, why in (({"mode": "forward", "account": ACC["name"], "uid": str(uid), "to": "a@b.de", "forward_attachments": [5]}, "Anhang"),
                  ({"mode": "forward", "account": ACC["name"], "to": "a@b.de"}, "Bezugsmail"),
                  ({"mode": "quatsch", "account": ACC["name"], "to": "a@b.de"}, "Versandart"),
                  ({"mode": "new", "account": "Gibtsnicht", "to": "a@b.de"}, "Konto")):
    r = call("/api/send", body)
    assert r.get("status") == 400 and why in r["error"], r
    print("  abgelehnt:", r["error"])
# 5) Antworten weiterhin ok (ohne mode = reply)
r = call("/api/send", {"account": ACC["name"], "folder": "INBOX", "uid": str(uid), "to": "amt@example.org", "subject": "Re: x", "text": "t"})
assert r.get("ok") and r"\Answered" in ts.BOX.data["INBOX"][uid][1]
assert email.message_from_bytes(ts.SENT[-1][2])["In-Reply-To"] == "<orig1@example.org>"
print("ALLE NEU/WEITER-TESTS OK")
srv.shutdown()

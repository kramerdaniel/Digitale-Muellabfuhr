"""Links in Mails: Linkziele aus HTML behalten, nur sichere Links im Browser öffnen (nichts wird wirklich geöffnet)."""
import json, os, sys, tempfile, threading, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))


def _tmpdir():
    d = os.path.join(HERE, "_tmp")
    os.makedirs(d, exist_ok=True)
    return d


TMP = tempfile.mkdtemp(dir=_tmpdir(), prefix="links-")
os.environ["MAILSAMMLER_DATEN"] = os.path.join(TMP, "daten")
os.environ["MAILSAMMLER_ABLAGE"] = os.path.join(TMP, "ablage")
sys.path.insert(0, os.path.dirname(HERE))
import mailsammler as core  # noqa: E402

# 1) HTML -> Text: Linkziel bleibt sichtbar, gefährliche Schemata fallen weg
t = core.html_to_text('<p>Konto prüfen: <a href="https://evil.example/login?a=1&amp;b=2">www.sparkasse.de</a></p>'
                      '<p><a href="https://a.de/x">https://a.de/x</a> <a href="mailto:info@a.de">info@a.de</a> '
                      '<a href="mailto:post@b.de">Schreiben Sie uns</a> <a href="javascript:alert(1)">klick</a> '
                      '<a href="file:///C:/Windows/x.exe">Datei</a> <a>ohne</a></p>')
assert "www.sparkasse.de <https://evil.example/login?a=1&b=2>" in t, t
assert t.count("https://a.de/x") == 1 and "<mailto:info@a.de>" not in t, t
assert "Schreiben Sie uns <mailto:post@b.de>" in t, t
assert "javascript" not in t and "file:" not in t and "klick" in t and "ohne" in t, t
print("HTML-Links ok:", t.replace("\n", " | "))

# 2) Prüfung vor dem Öffnen
good = ["https://www.example.org/pfad?x=1&y=2#z", "http://example.org", "https://bücher.example/ä"]
bad = ["", "javascript:alert(1)", "file:///C:/Windows/system32/calc.exe", "ms-msdt:/id PCWDiagnostic",
       "\\\\server\\share\\x.exe", "data:text/html,<b>x</b>", "https://exa mple.org", 'https://example.org/"x',
       "https://", "https:///nur-pfad", "https://user:pw@example.org/", "mailto:a@b.de", "ftp://example.org/x",
       "https://example.org/" + "a" * 5000, "https://example.org/\nx", "search-ms:query=x", "C:\\Windows\\notepad.exe"]
for u in good:
    assert core.safe_web_url(u) == u, u
for u in bad:
    try:
        core.safe_web_url(u)
        raise SystemExit("hätte abgelehnt werden müssen: " + repr(u))
    except ValueError:
        pass
print(f"Prüfung ok: {len(good)} erlaubt, {len(bad)} abgelehnt")

# 3) Schnittstelle /api/open-url mit Attrappe statt Browser
os.makedirs(core.CONFIG_DIR, exist_ok=True)
core.save_config({"accounts": [], "limit": 50, "interval_min": 0})
import dashboard  # noqa: E402
opened = []
dashboard.open_external = lambda u: opened.append(u) or True
srv = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_port


def call(body, token=dashboard.TOKEN, host=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/open-url", data=json.dumps(body).encode(),
                                 headers={"X-Token": token, "Content-Type": "application/json",
                                          "Host": host or f"127.0.0.1:{port}"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=10))
    except urllib.error.HTTPError as e:
        return {"status": e.code}


assert call({"url": "https://example.org/a?b=1"}) == {"ok": True} and opened == ["https://example.org/a?b=1"]
for u in ("javascript:alert(1)", "file:///C:/x.exe", "ms-msdt:/id x", "\\\\srv\\s"):
    assert call({"url": u}).get("status") == 400, u
assert call({"url": "https://example.org"}, token="falsch").get("status") == 403
assert call({"url": "https://example.org"}, host="evil.example").get("status") == 403
assert opened == ["https://example.org/a?b=1"], opened
srv.shutdown()
print("ALLE LINK-TESTS OK")

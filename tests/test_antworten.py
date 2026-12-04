"""Antworten mit Anhängen gegen Test-IMAP und Test-SMTP (nichts geht ins Internet)."""
import email
import email.policy
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _tmpdir():
    """Testdaten unter tests/_tmp (wird nicht eingecheckt)."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp")
    os.makedirs(d, exist_ok=True)
    return d


TMP = tempfile.mkdtemp(dir=_tmpdir(), prefix="antw-")
os.environ["MAILSAMMLER_DATEN"] = os.path.join(TMP, "daten")
os.environ["MAILSAMMLER_ABLAGE"] = os.path.join(TMP, "ablage")
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import mailsammler as core  # noqa: E402
import testserver as ts  # noqa: E402

imap, smtp = ts.start(), ts.start_smtp()
ACC = {"name": "WEB.DE: Test", "preset": "WEB.DE", "host": "127.0.0.1", "port": imap.server_address[1],
       "security": "PLAIN", "user": "erika@example.org", "password": core.protect("p"), "folder": "INBOX",
       "smtp_host": "127.0.0.1", "smtp_port": smtp.server_address[1], "smtp_security": "PLAIN",
       "from_name": "Erika Mustermann"}

# Original mit Reply-To, Cc und Message-ID ins Postfach legen
orig_raw = ("From: =?utf-8?q?J=C3=BCrgen?= <jm@example.org>\r\nReply-To: Antwort <antwort@example.org>\r\n"
            "To: erika@example.org, Anna <anna@example.org>\r\nCc: bert@example.org\r\n"
            "Subject: Frage zur Satzung\r\nMessage-ID: <abc123@example.org>\r\nReferences: <vorher@example.org>\r\n"
            "Date: Mon, 30 Nov 2026 10:00:00 +0100\r\n\r\nZeile eins\r\nZeile zwei\r\n").encode()
uid = ts.BOX.add("INBOX", orig_raw)
orig = core.fetch_message(ACC, str(uid))

info = core.reply_info(ACC, orig)
print("Vorschlag:", info)
assert info["to"] == ["Antwort <antwort@example.org>"] and info["subject"] == "Re: Frage zur Satzung"
assert set(info["cc_all"]) == {"Anna <anna@example.org>", "bert@example.org"}, info   # wie Thunderbird: bei Reply-To kein From
NO_RT = orig_raw.replace(b"Reply-To: Antwort <antwort@example.org>" + bytes([13, 10]), b"")
no_rt = core.reply_info(ACC, email.message_from_bytes(NO_RT))
assert no_rt["to"] == ["Jürgen <jm@example.org>"], no_rt
odd_raw = NO_RT.replace(b"From: =?utf-8?q?J=C3=BCrgen?=", b"From: =?utf-8?q?M=C3=BCller=2C_J=C3=BCrgen?=")
odd = core.reply_info(ACC, email.message_from_bytes(odd_raw))
assert odd['to'] == ['"Müller, Jürgen" <jm@example.org>'], odd
assert len(core._clean_recipients(odd["to"][0])) == 1, core._clean_recipients(odd["to"][0])
assert core.reply_info(ACC, email.message_from_bytes(orig_raw.replace(b"Subject: Frage", b"Subject: AW: Frage")))["subject"].startswith("AW:")

# Ungültige Eingaben
for to, subj in (("", "x"), ("kein-at", "x"), ("a@b.de", "Böse\r\nBcc: x@y.de")):
    try:
        core.build_reply(ACC, orig, to, "", subj, "t")
        raise SystemExit("Fehler erwartet: " + repr((to, subj)))
    except ValueError as e:
        print("  abgelehnt:", repr(to), "-", e)
try:
    core.build_reply(ACC, orig, "a@b.de", "", "x", "t", [("gross.bin", b"0" * (core.MAX_SEND_BYTES + 1))])
    raise SystemExit("Größenfehler erwartet")
except ValueError as e:
    print("  abgelehnt: zu groß -", e)

# Antwort mit zwei Anhängen (Umlaut im Namen, PDF-artig) verschicken
pdf = b"%PDF-1.4\n" + bytes(range(256)) * 40
msg = core.build_reply(ACC, orig, info["to"][0], ", ".join(info["cc_all"]), info["subject"],
                       "Hallo Jürgen,\n\ndanke!\n\n> Zeile eins", [("Übersicht März.pdf", pdf), ("notiz.txt", "Grüße".encode())])
res = core.send_reply(ACC, msg, str(uid), "INBOX")
print("Ergebnis:", res)
assert res == {"sent": True, "copy": "Gesendet", "warning": None}

frm, rcpt, raw = ts.SENT[-1]
assert frm == "erika@example.org" and set(rcpt) == {"antwort@example.org", "anna@example.org", "bert@example.org"}, rcpt
got = email.message_from_bytes(raw, policy=email.policy.default)
assert got["In-Reply-To"] == "<abc123@example.org>" and got["References"] == "<vorher@example.org> <abc123@example.org>"
assert str(got["From"]) == "Erika Mustermann <erika@example.org>" and "Bcc" not in got
body = got.get_body(("plain",)).get_content()
assert "Hallo Jürgen" in body, body
atts = {p.get_filename(): p.get_payload(decode=True) for p in got.iter_attachments()}
assert atts["Übersicht März.pdf"] == pdf and atts["notiz.txt"] == "Grüße".encode(), atts.keys()
print("SMTP empfangen:", frm, "->", rcpt, "| Anhänge:", list(atts))

# Kopie in Gesendet, Original als beantwortet markiert, sonst nichts verändert
folder, copy = ts.BOX.appended[-1]
assert folder == "Gesendet" and email.message_from_bytes(copy)["Message-ID"] == got["Message-ID"]
assert "\\Answered" in ts.BOX.data["INBOX"][uid][1] and "\\Seen" not in ts.BOX.data["INBOX"][uid][1]
sent_hdrs = core.fetch_headers(ACC, 50, "Gesendet")
assert any(m["subject"] == "Re: Frage zur Satzung" for m in sent_hdrs)
print("Kopie in Gesendet und \\Answered ok")

# Ohne SMTP-Eintrag: Voreinstellung (WEB.DE) bzw. klare Fehlermeldung
assert core.smtp_settings({"preset": "WEB.DE"}) == ("smtp.web.de", 587, "STARTTLS")
try:
    core.smtp_settings({"preset": "Eigener Server"})
    raise SystemExit("Fehler erwartet")
except ValueError as e:
    print("  ohne SMTP:", e)
print("ALLE ANTWORT-TESTS OK")

"""Oberfläche zum Ausprobieren gegen lokale Test-Mailserver starten (nichts geht ins Internet).

    python tests/vorschau.py

Gibt die Adresse aus; Daten liegen unter tests/_tmp. Links aus Mails werden nicht geöffnet, sondern nur
protokolliert ("LINK …"). Beenden mit Strg+C.
"""
import email.message
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(HERE, "_tmp"), exist_ok=True)
TMP = tempfile.mkdtemp(dir=os.path.join(HERE, "_tmp"), prefix="vorschau-")
os.environ["MAILSAMMLER_DATEN"] = os.path.join(TMP, "daten")
os.environ["MAILSAMMLER_ABLAGE"] = os.path.join(TMP, "ablage")
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import mailsammler as core  # noqa: E402
import testserver as ts  # noqa: E402

srv, smtp = ts.start(("MOVE", "UIDPLUS")), ts.start_smtp()

# Beispielmails mit Links
plain = email.message.EmailMessage()
plain["From"] = "Verein <info@verein.example>"; plain["To"] = "erika@example.org"
plain["Subject"] = "Einladung mit Link"; plain["Date"] = "Sat, 12 Dec 2026 10:00:00 +0100"
plain.set_content("Hallo Erika,\n\ndie Unterlagen liegen unter https://www.example.org/unterlagen?jahr=2026.\n"
                  "Anmeldung (https://example.org/anmeldung) bitte bis Freitag.\nFragen an mailto:vorstand@verein.example\n")
ts.BOX.add("INBOX", plain.as_bytes())
htm = email.message.EmailMessage()
htm["From"] = "Bank <service@bank.example>"; htm["To"] = "erika@example.org"
htm["Subject"] = "Bitte Konto bestätigen"; htm["Date"] = "Sat, 12 Dec 2026 11:00:00 +0100"
htm.set_content('<html><body><p>Sehr geehrte Kundin,</p><p>bitte bestätigen Sie Ihr Konto unter '
                '<a href="https://login.boese.example/sparkasse">www.sparkasse.de</a>.</p>'
                '<p><a href="https://www.example.org/newsletter">Newsletter abbestellen</a> · '
                '<a href="javascript:alert(1)">Gefährlich</a></p></body></html>', subtype="html")
htm.add_attachment(b"MZ", maintype="application", subtype="octet-stream", filename="Rechnung.pdf.exe")
htm.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf", filename="Info.pdf")
ts.BOX.add("INBOX", htm.as_bytes())

os.makedirs(core.CONFIG_DIR, exist_ok=True)
core.save_config({"accounts": [{
    "preset": "Eigener Server", "name": "Test", "host": "127.0.0.1", "port": srv.server_address[1], "security": "PLAIN",
    "user": "erika@example.org", "password": core.protect("p"), "folder": "INBOX",
    "smtp_host": "127.0.0.1", "smtp_port": smtp.server_address[1], "smtp_security": "PLAIN", "from_name": "Erika"}],
    "limit": 50, "interval_min": 0})

import dashboard  # noqa: E402

dashboard.IDLE_EXIT_SECONDS = 3600
dashboard.open_external = lambda u: print("LINK", u, flush=True) or True
core.migrate_autostart = lambda: None          # echten Autostart nicht anfassen
dashboard.RUN_FILE = os.path.join(core.CONFIG_DIR, "laufend.json")
sys.argv.append("--kein-fenster")
print("DATEN", TMP, flush=True)
dashboard.main()

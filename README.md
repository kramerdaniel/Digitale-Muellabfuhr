# Digitale Müllabfuhr

Ein schlichtes Mailprogramm für mehrere Postfächer: abrufen, lesen, antworten, neue Mails schreiben, weiterleiten,
Dateien anhängen, Mails als `.eml` ablegen, in Ordner verschieben, Spam und Papierkorb leeren. Alle Postfächer
(IMAP/SMTP) erscheinen in einem gemeinsamen Posteingang, jedes mit seinen eigenen Ordnern.

Läuft unter **Windows 10/11** und **Linux**. Braucht nur **Python ab 3.10**, keine weiteren Pakete; für Windows gibt
es auch ein Paket mit eingebettetem Python. Die Oberfläche öffnet sich als eigenes App-Fenster (Edge, Chrome,
Chromium oder Brave), sonst im Standardbrowser.

**Datenschutz:** Das Programm läuft nur auf dem eigenen Rechner. Es spricht ausschließlich mit den Mailservern der
eingetragenen Postfächer, sendet keine Nutzungsdaten und lädt nichts aus dem Internet nach. Passwörter liegen
verschlüsselt vor (Windows: DPAPI im Ordner `daten/`, Linux: im Schlüsselbund über `secret-tool`; ohne
`secret-tool` nur verschleiert in `daten/`, geschützt allein durch die Dateirechte). Die Oberfläche ist nur
von diesem Rechner aus erreichbar (127.0.0.1, zufälliger Zugangsschlüssel je Start).

Interne Dateinamen heißen noch `mailsammler…` (früherer Name des Programms).

## Einrichten

**Windows, Paket mit Python** (`Digitale-Muellabfuhr-<Version>-windows.zip`): entpacken, wohin der Ordner dauerhaft soll, und `Installieren (Windows).cmd` doppelklicken. Python muss nicht installiert sein.

**Windows mit eigenem Python:** Python von python.org installieren (Haken „Add python.exe to PATH“). Ordner entpacken, wohin er dauerhaft
soll, z. B. `D:\Programme\Digitale-Muellabfuhr`. Dann `Installieren (Windows).cmd` doppelklicken. Es entstehen
Verknüpfungen „Digitale Müllabfuhr“ im Startmenü und auf dem Desktop. Alte Verknüpfungen „Mailsammler“ entfernt der
Installer dabei, ein vorhandener Autostart wird auf den neuen Namen umgestellt.

**Linux:** Ordner entpacken, z. B. nach `~/Programme/Digitale-Muellabfuhr`, im Terminal:

    sh installieren-linux.sh

Es entsteht ein Eintrag im Anwendungsmenü und ein Desktop-Symbol. Für sichere Passwortablage vorher
`secret-tool` installieren (Debian/Ubuntu: `sudo apt install libsecret-tools`).

Entfernen: `Installieren (Windows).cmd -Entfernen` bzw. `sh installieren-linux.sh --entfernen`.
Daten und Ablage bleiben dabei erhalten.

## Postfächer

Im Programm „+ Postfach hinzufügen“. Bei Zwei-Faktor-Anmeldung ein **App-Passwort** des Anbieters verwenden
(WEB.DE, GMX: im Kundencenter IMAP aktivieren und App-Passwort anlegen). Voreingestellt sind WEB.DE, GMX, Gmail,
T-Online, Freenet, Yahoo, iCloud, IONOS (1&1), Strato, Posteo, mailbox.org und die Proton Bridge; jeder andere
Anbieter mit IMAP und SMTP geht über „Eigener Server“.

- **Proton** nur über die Proton Mail Bridge. Die gibt es nur in bezahlten Proton-Tarifen, und sie muss auf jedem
  Gerät installiert sein und laufen, auf dem das Programm Proton abrufen soll.
- **Outlook.com, Hotmail, Live** gehen nicht: Microsoft lässt dort seit 2024 keine Anmeldung mit Passwort mehr zu
  (nur noch über ein Microsoft-Anmeldefenster, das dieses Programm nicht hat).

## Bedienung

- **Ordner:** Klick auf ein Postfach links zeigt dessen Posteingang und klappt darunter die Ordner auf
  (Posteingang, Entwürfe, Gesendet, Spam, Papierkorb, Archiv, eigene Ordner, Unterordner eingerückt). Die Zahl
  rechts sind ungelesene Mails, in grau die Gesamtzahl. Erneuter Klick klappt zu. Das kleine Dreieck klappt nur
  auf oder zu. Klick auf einen Ordner zeigt dessen Mails. „+ Neuer Ordner“ legt einen Ordner auf oberster Ebene an.
- **Auswählen:** auf das runde Symbol links neben einer Mail klicken oder Strg+Klick; Umschalt+Klick wählt einen
  Bereich, Strg+A oder der Knopf „Alle auswählen“ alle. Die Knopfleiste erscheint oben in der Kopfzeile der Liste
  (sie bleibt beim Scrollen stehen) mit „Ablegen“, „Ablegen & löschen“, „Verschieben …“ und „Löschen“.
- **Spam und Papierkorb leeren:** Im Spam-Ordner verschiebt „Spam leeren“ alle Mails auf einmal in den Papierkorb
  (dort noch wiederherstellbar). Im Papierkorb löscht „Papierkorb leeren“ alle Mails endgültig. Beide fragen vorher
  nach und erfassen alle Mails im Ordner, auch die nicht angezeigten. Für einzelne Fehlgriffe im Spam gibt es bei
  ausgewählten Mails „Kein Spam“ (zurück in den Posteingang).
- **Verschieben:** „Verschieben …“ (Taste V) oder Mails mit der Maus auf einen Ordner links ziehen. Verschoben
  wird auf dem Server, die Webmail zeigt die Mails danach im neuen Ordner. Nur innerhalb desselben Postfachs; bei
  einer Auswahl aus mehreren Postfächern wählt man je Postfach einen Zielordner.
- **Antworten:** Im Lesebereich „↩ Antworten“ (Taste A) oder „↩ Allen antworten“. Empfänger, Cc und Betreff
  („Re: …“) sind vorausgefüllt, der Originaltext steht zitiert darunter. Anhänge über „📎 Datei anhängen“ oder
  Dateien ins Fenster ziehen, zusammen höchstens 20 MB. Senden mit dem Knopf oder Strg+Enter. Verschickt wird über
  den Postausgangsserver (SMTP) des Postfachs; eine Kopie landet in „Gesendet“, das Original wird als beantwortet
  markiert. SMTP-Server, Port und Absendername stehen im Postfach-Dialog (✎); für WEB.DE, GMX, Gmail, T-Online,
  Freenet, Yahoo, iCloud und die Proton Bridge sind sie voreingestellt. „Verbindung testen“ prüft auch die
  SMTP-Anmeldung, ohne etwas zu senden.
- **Neue Mail und Weiterleiten:** „✎ Neue Mail“ oben (Taste N) öffnet ein leeres Schreibfenster; bei mehreren
  Postfächern wählt man unter „Von“, aus welchem gesendet wird (vorgeschlagen ist das gerade angezeigte).
  „➦ Weiterleiten“ im Lesebereich (Taste W) übernimmt Text und Anhänge der Mail; einzelne Anhänge lassen sich mit ✕
  herausnehmen, eigene Dateien dazulegen. Betreff „WG: …“. Eine Kopie landet wie bei Antworten in „Gesendet“.
- **Löschen** verschiebt die Mails auf dem Server in den Papierkorb des Postfachs (Taste Entf). Gibt es keinen,
  fragt das Programm vor dem endgültigen Löschen nach. Im Papierkorb selbst löscht „Endgültig löschen“ nach
  Rückfrage dauerhaft.
- **Links** im Mailtext sind anklickbar und öffnen sich im Standardbrowser, `mailto:`-Links als neue Mail. Bei
  HTML-Mails steht hinter dem Linktext ein Kästchen mit dem echten Ziel (z. B. „↗ login.boese.example“ hinter
  „www.sparkasse.de“), so fallen gefälschte Links auf. Geöffnet werden nur Webadressen (http/https); `javascript:`,
  Dateipfade, Netzwerkpfade und Windows-Sonderprotokolle lehnt das Programm ab. Mails werden nur als Text angezeigt,
  Bilder und Skripte aus Mails werden nie geladen.
- **Gefährliche Anhänge** (Programme, Skripte, Verknüpfungen, Office-Dateien mit Makros, auch versteckt wie
  `Rechnung.pdf.exe`) sind orange mit ⚠ markiert und werden erst nach Rückfrage gespeichert.
- **Ablegen** speichert die Mail unverändert als `.eml` unter `ablage/<Postfach>/`. Der Ordner-Knopf unten links
  öffnet die Ablage.
- Abruf mit Taste R, Suche mit /.

## Wo liegt was

| Was | Ort |
| --- | --- |
| Konten | `daten/konten.json` (Passwörter: Windows-DPAPI bzw. Linux-Schlüsselbund) |
| Ablage | `ablage/` |
| Autostart | Einstellungen im Programm (Windows-Autostartordner „Digitale Müllabfuhr.cmd“ bzw. `~/.config/autostart`) |

Andere Orte per Umgebungsvariable `MAILSAMMLER_DATEN` und `MAILSAMMLER_ABLAGE`.
Passwörter lassen sich nicht zwischen Rechnern oder Betriebssystemen übertragen; nach einem Umzug in jedem
Postfach neu eingeben.

## Auf einem anderen Rechner

Die Zip-Datei aus `dist/` auf den anderen Rechner kopieren, entpacken, Python installieren (Windows) und
`Installieren (Windows).cmd` bzw. `installieren-linux.sh` ausführen. Postfächer dort neu anlegen; `daten/` und
`ablage/` nicht mitkopieren, die Passwörter darin sind an Rechner und Benutzer gebunden. Handy und Tablet werden
nicht unterstützt.

## Entwicklung

Alle Tests laufen gegen kleine IMAP- und SMTP-Testserver auf dem eigenen Rechner; nichts geht ins Internet:

    python tests/alle_tests.py

Pakete bauen (`dist/`):

    python werkzeuge/paket_bauen.py                 # Zip für Windows und Linux, Python nötig
    python werkzeuge/paket_bauen.py --mit-python    # zusätzlich Windows-Zip mit eingebettetem Python

Für `--mit-python` vorher das „Windows embeddable package (64-bit)“ von
<https://www.python.org/downloads/windows/> nach `werkzeuge/_cache/` legen. Das Skript lädt nichts selbst.

Aufbau: `mailsammler.py` (IMAP, SMTP, Ablage, Passwörter), `dashboard.py` (lokaler HTTP-Server),
`web/index.html` (Oberfläche, ohne externe Abhängigkeiten), `mailsammler_tk.py` (ältere Tk-Oberfläche).


## Lizenz

MIT, siehe `LICENSE`. Ohne Gewähr.

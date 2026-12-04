"""Digitale Müllabfuhr – klassische Tkinter-Oberfläche (Ersatz, falls kein Browser verfügbar ist).

Start: python mailsammler_tk.py   (unter Linux wird dafür das Paket python3-tk benötigt)
"""

import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from mailsammler import *  # noqa: F401,F403  (Kernfunktionen und Module)
import ctypes

# ------------------------------------------------------------------- GUI ----
class AccountDialog(tk.Toplevel):
    def __init__(self, master, acc=None):
        super().__init__(master)
        self.title("Konto bearbeiten" if acc else "Konto hinzufügen")
        self.resizable(False, False)
        self.transient(master)
        self.result = None
        self._had_password = bool(acc and acc.get("password"))
        acc = acc or {}

        self.v_preset = tk.StringVar(value=acc.get("preset", "WEB.DE"))
        self.v_name = tk.StringVar(value=acc.get("name", ""))
        self.v_user = tk.StringVar(value=acc.get("user", ""))
        self.v_pw = tk.StringVar()
        self.v_host = tk.StringVar(value=acc.get("host", PRESETS["WEB.DE"][0]))
        self.v_port = tk.StringVar(value=str(acc.get("port", 993)))
        self.v_sec = tk.StringVar(value=acc.get("security", "SSL"))
        self.v_folder = tk.StringVar(value=acc.get("folder", "INBOX"))

        f = ttk.Frame(self, padding=12)
        f.grid(sticky="nsew")
        rows = [
            ("Anbieter", ttk.Combobox(f, textvariable=self.v_preset, values=list(PRESETS), state="readonly", width=32)),
            ("Anzeigename", ttk.Entry(f, textvariable=self.v_name, width=35)),
            ("E-Mail / Benutzer", ttk.Entry(f, textvariable=self.v_user, width=35)),
            ("Passwort", ttk.Entry(f, textvariable=self.v_pw, show="•", width=35)),
            ("IMAP-Server", ttk.Entry(f, textvariable=self.v_host, width=35)),
            ("Port", ttk.Entry(f, textvariable=self.v_port, width=8)),
            ("Verbindung", ttk.Combobox(f, textvariable=self.v_sec, values=["SSL", "STARTTLS"], state="readonly", width=12)),
            ("Ordner", ttk.Entry(f, textvariable=self.v_folder, width=20)),
        ]
        for i, (label, w) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=3, padx=(0, 10))
            w.grid(row=i, column=1, sticky="w", pady=3)
        if self._had_password:
            ttk.Label(f, text="Leer lassen = gespeichertes Passwort behalten", foreground="gray").grid(
                row=3, column=2, sticky="w", padx=6)
        self.hint = ttk.Label(f, text="", foreground="#555", wraplength=380, justify="left")
        self.hint.grid(row=len(rows), column=0, columnspan=3, sticky="w", pady=(8, 4))

        btns = ttk.Frame(f)
        btns.grid(row=len(rows) + 1, column=0, columnspan=3, sticky="e", pady=(8, 0))
        ttk.Button(btns, text="Verbindung testen", command=self._test).pack(side="left", padx=4)
        ttk.Button(btns, text="Speichern", command=self._ok).pack(side="left", padx=4)
        ttk.Button(btns, text="Abbrechen", command=self.destroy).pack(side="left", padx=4)

        rows[0][1].bind("<<ComboboxSelected>>", lambda e: self._apply_preset())
        self._existing_pw = acc.get("password")
        self._update_hint()
        self.grab_set()
        rows[1][1].focus_set()

    def _apply_preset(self):
        host, port, sec = PRESETS[self.v_preset.get()]
        self.v_host.set(host)
        self.v_port.set(str(port))
        self.v_sec.set(sec)
        self._update_hint()

    def _update_hint(self):
        self.hint.config(text=PRESET_HINTS.get(self.v_preset.get(), ""))

    def _collect(self):
        if not self.v_user.get().strip() or not self.v_host.get().strip():
            messagebox.showwarning(APP_NAME, "Benutzer und Server angeben.", parent=self)
            return None
        try:
            port = int(self.v_port.get())
        except ValueError:
            messagebox.showwarning(APP_NAME, "Port muss eine Zahl sein.", parent=self)
            return None
        pw = self.v_pw.get()
        if pw:
            enc = protect(pw)
        elif self._existing_pw:
            enc = self._existing_pw
        else:
            messagebox.showwarning(APP_NAME, "Passwort angeben.", parent=self)
            return None
        return {
            "preset": self.v_preset.get(),
            "name": self.v_name.get().strip() or self.v_user.get().strip(),
            "user": self.v_user.get().strip(),
            "password": enc,
            "host": self.v_host.get().strip(),
            "port": port,
            "security": self.v_sec.get(),
            "folder": self.v_folder.get().strip() or "INBOX",
        }

    def _test(self):
        acc = self._collect()
        if not acc:
            return
        self.config(cursor="watch")
        self.update()
        try:
            conn = connect(acc)
            typ, data = conn.select(acc["folder"], readonly=True)
            conn.logout()
            if typ != "OK":
                raise RuntimeError(f"Ordner {acc['folder']} nicht gefunden")
            messagebox.showinfo(APP_NAME, f"Verbindung erfolgreich.\n{int(data[0])} Nachrichten im Ordner.", parent=self)
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Verbindung fehlgeschlagen:\n{e}", parent=self)
        finally:
            self.config(cursor="")

    def _ok(self):
        acc = self._collect()
        if acc:
            self.result = acc
            self.destroy()


class AccountsWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Konten verwalten")
        self.transient(app.root)
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        self.lb = tk.Listbox(f, width=55, height=10)
        self.lb.pack(side="left", fill="both", expand=True)
        self.lb.bind("<Double-1>", lambda e: self._edit())
        b = ttk.Frame(f)
        b.pack(side="left", fill="y", padx=(10, 0))
        for text, cmd in [("Hinzufügen", self._add), ("Bearbeiten", self._edit), ("Entfernen", self._remove),
                          ("Nach oben", lambda: self._move(-1)), ("Nach unten", lambda: self._move(1)),
                          ("Schließen", self.destroy)]:
            ttk.Button(b, text=text, command=cmd, width=14).pack(pady=2)
        self._refresh()
        self.grab_set()

    def _refresh(self):
        self.lb.delete(0, "end")
        for a in self.app.cfg["accounts"]:
            self.lb.insert("end", f"{a['name']}  –  {a['user']}  ({a['host']})")

    def _sel(self):
        s = self.lb.curselection()
        return s[0] if s else None

    def _unique(self, acc, skip=None):
        names = {a["name"] for i, a in enumerate(self.app.cfg["accounts"]) if i != skip}
        base, n = acc["name"], 2
        while acc["name"] in names:
            acc["name"] = f"{base} ({n})"
            n += 1

    def _add(self):
        d = AccountDialog(self)
        self.wait_window(d)
        if d.result:
            self._unique(d.result)
            self.app.cfg["accounts"].append(d.result)
            self._save()

    def _edit(self):
        i = self._sel()
        if i is None:
            return
        d = AccountDialog(self, self.app.cfg["accounts"][i])
        self.wait_window(d)
        if d.result:
            self._unique(d.result, skip=i)
            self.app.cfg["accounts"][i] = d.result
            self._save()

    def _remove(self):
        i = self._sel()
        if i is None:
            return
        a = self.app.cfg["accounts"][i]
        if messagebox.askyesno(APP_NAME, f"Konto „{a['name']}“ aus der Digitalen Müllabfuhr entfernen?\n"
                                         "(Das Postfach selbst bleibt unverändert.)", parent=self):
            del self.app.cfg["accounts"][i]
            self._save()

    def _move(self, d):
        i = self._sel()
        accs = self.app.cfg["accounts"]
        if i is None or not 0 <= i + d < len(accs):
            return
        accs[i], accs[i + d] = accs[i + d], accs[i]
        self._save()
        self.lb.selection_set(i + d)

    def _save(self):
        save_config(self.app.cfg)
        self._refresh()
        self.app.update_account_filter()


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.mails: list[dict] = []
        self.errors: dict[str, str] = {}
        self.q: queue.Queue = queue.Queue()
        self.loading = 0
        self.current = None
        self.current_msg = None
        self.timer = None

        root.title(APP_NAME)
        root.geometry("1150x720")
        root.minsize(800, 500)
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Treeview", rowheight=24)

        # Werkzeugleiste
        bar = ttk.Frame(root, padding=(8, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="⟳ Abrufen", command=self.refresh).pack(side="left")
        ttk.Button(bar, text="Konten…", command=lambda: AccountsWindow(self)).pack(side="left", padx=6)
        ttk.Label(bar, text="Konto:").pack(side="left", padx=(12, 4))
        self.v_filter = tk.StringVar(value="Alle Konten")
        self.cb_filter = ttk.Combobox(bar, textvariable=self.v_filter, state="readonly", width=22)
        self.cb_filter.pack(side="left")
        self.cb_filter.bind("<<ComboboxSelected>>", lambda e: self.render())
        self.v_unread = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Nur ungelesene", variable=self.v_unread, command=self.render).pack(side="left", padx=10)
        ttk.Label(bar, text="Suche:").pack(side="left", padx=(6, 4))
        self.v_search = tk.StringVar()
        self.v_search.trace_add("write", lambda *a: self.render())
        ttk.Entry(bar, textvariable=self.v_search, width=24).pack(side="left")

        self.v_autostart = tk.BooleanVar(value=autostart_enabled())
        ttk.Checkbutton(bar, text="Mit Windows starten", variable=self.v_autostart,
                        command=lambda: set_autostart(self.v_autostart.get())).pack(side="right", padx=(12, 0))
        ttk.Label(bar, text="min").pack(side="right")
        self.v_interval = tk.StringVar(value=str(self.cfg["interval_min"]))
        sp = ttk.Spinbox(bar, from_=0, to=120, width=4, textvariable=self.v_interval, command=self._settings_changed)
        sp.pack(side="right", padx=2)
        sp.bind("<FocusOut>", lambda e: self._settings_changed())
        ttk.Label(bar, text="Auto-Abruf alle").pack(side="right")
        self.v_limit = tk.StringVar(value=str(self.cfg["limit"]))
        sp2 = ttk.Spinbox(bar, from_=10, to=1000, increment=10, width=5, textvariable=self.v_limit,
                          command=self._settings_changed)
        sp2.pack(side="right", padx=(2, 14))
        sp2.bind("<FocusOut>", lambda e: self._settings_changed())
        ttk.Label(bar, text="Mails je Konto").pack(side="right")

        # Liste + Lesebereich
        pan = ttk.PanedWindow(root, orient="vertical")
        pan.pack(fill="both", expand=True, padx=8)
        top = ttk.Frame(pan)
        cols = ("account", "from", "subject", "date")
        self.tree = ttk.Treeview(top, columns=cols, show="headings", selectmode="browse")
        for c, t, w in [("account", "Konto", 140), ("from", "Von", 220), ("subject", "Betreff", 520), ("date", "Datum", 130)]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w", stretch=(c == "subject"))
        self.tree.tag_configure("unread", font=("Segoe UI", 9, "bold"))
        vs = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.open_selected())
        pan.add(top, weight=3)

        bottom = ttk.Frame(pan)
        hdr = ttk.Frame(bottom)
        hdr.pack(fill="x", pady=(6, 2))
        self.lbl_head = ttk.Label(hdr, text="", justify="left", font=("Segoe UI", 9))
        self.lbl_head.pack(side="left", fill="x", expand=True)
        self.btn_seen = ttk.Button(hdr, text="Als gelesen markieren", command=self.mark_current_seen, state="disabled")
        self.btn_seen.pack(side="right")
        self.btn_att = ttk.Button(hdr, text="Anhänge speichern…", command=self.save_attachments, state="disabled")
        self.btn_att.pack(side="right", padx=6)
        self.txt = tk.Text(bottom, wrap="word", font=("Segoe UI", 10), padx=8, pady=6, state="disabled")
        ts = ttk.Scrollbar(bottom, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=ts.set)
        self.txt.pack(side="left", fill="both", expand=True)
        ts.pack(side="left", fill="y")
        pan.add(bottom, weight=2)

        self.status = ttk.Label(root, text="", padding=(8, 3), relief="sunken", anchor="w")
        self.status.pack(fill="x", side="bottom")

        self.update_account_filter()
        root.after(100, self._poll_queue)
        if self.cfg["accounts"]:
            root.after(300, self.refresh)
        else:
            self.set_status("Noch kein Konto eingerichtet – über „Konten…“ hinzufügen.")
            root.after(400, lambda: AccountsWindow(self))

    # -- Hilfen --
    def account(self, name):
        return next((a for a in self.cfg["accounts"] if a["name"] == name), None)

    def set_status(self, text):
        self.status.config(text=text)

    def update_account_filter(self):
        names = ["Alle Konten"] + [a["name"] for a in self.cfg["accounts"]]
        self.cb_filter.config(values=names)
        if self.v_filter.get() not in names:
            self.v_filter.set("Alle Konten")

    def _settings_changed(self):
        try:
            self.cfg["limit"] = max(1, int(self.v_limit.get()))
            self.cfg["interval_min"] = max(0, int(self.v_interval.get()))
        except ValueError:
            return
        save_config(self.cfg)
        self._schedule()

    def _schedule(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.cfg["interval_min"] > 0:
            self.timer = self.root.after(self.cfg["interval_min"] * 60_000, self.refresh)

    def _bg(self, func, done):
        def run():
            try:
                res = func()
                self.q.put((done, res, None))
            except Exception as e:
                self.q.put((done, None, e))
        threading.Thread(target=run, daemon=True).start()

    def _poll_queue(self):
        try:
            while True:
                done, res, err = self.q.get_nowait()
                done(res, err)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    # -- Abruf --
    def refresh(self):
        self._schedule()
        if self.loading:
            return
        accs = list(self.cfg["accounts"])
        if not accs:
            return
        self.loading = len(accs)
        self.new_mails, self.errors = [], {}
        self.set_status(f"Rufe {len(accs)} Konto/Konten ab …")
        limit = self.cfg["limit"]
        for acc in accs:
            self._bg(lambda a=acc: fetch_headers(a, limit),
                     lambda res, err, a=acc: self._account_done(a, res, err))

    def _account_done(self, acc, res, err):
        if err:
            self.errors[acc["name"]] = str(err)
        else:
            self.new_mails.extend(res)
        self.loading -= 1
        if self.loading == 0:
            self.mails = self.new_mails
            self.render()
            unread = sum(m["unread"] for m in self.mails)
            msg = f"{len(self.mails)} Nachrichten, {unread} ungelesen – abgerufen {datetime.now():%H:%M}"
            if self.errors:
                msg += "   |   Fehler: " + "; ".join(f"{k}: {v}" for k, v in self.errors.items())
            self.set_status(msg)
            self.root.title(f"{APP_NAME} ({unread} ungelesen)" if unread else APP_NAME)

    def render(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        flt = self.v_filter.get()
        q = self.v_search.get().strip().lower()
        for i, m in enumerate(sorted(self.mails, key=lambda m: m["date"], reverse=True)):
            if flt != "Alle Konten" and m["account"] != flt:
                continue
            if self.v_unread.get() and not m["unread"]:
                continue
            if q and q not in (m["subject"] + " " + m["from"] + " " + m["from_addr"]).lower():
                continue
            iid = f"{m['account']}\x1f{m['uid']}"
            self.tree.insert("", "end", iid=iid, tags=("unread",) if m["unread"] else (),
                             values=(m["account"], m["from"], m["subject"],
                                     m["date"].astimezone().strftime("%d.%m.%Y %H:%M")))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])

    # -- Lesen --
    def open_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        name, uid = sel[0].split("\x1f")
        if self.current == (name, uid):
            return
        acc = self.account(name)
        if not acc:
            return
        self.current = (name, uid)
        self.current_msg = None
        self._show_text("Lade Nachricht …")
        self.btn_att.config(state="disabled")
        self.btn_seen.config(state="disabled")
        self._bg(lambda: fetch_message(acc, uid), lambda res, err, key=(name, uid): self._msg_loaded(key, res, err))

    def _msg_loaded(self, key, msg, err):
        if key != self.current:
            return
        if err:
            self._show_text(f"Fehler beim Laden:\n{err}")
            return
        self.current_msg = msg
        body, atts = body_and_attachments(msg)
        self.current_atts = atts
        head = (f"Von: {decode_header(msg.get('From'))}\n"
                f"An: {decode_header(msg.get('To'))}\n"
                f"Betreff: {decode_header(msg.get('Subject'))}\n"
                f"Datum: {msg.get('Date', '')}")
        if atts:
            head += f"\nAnhänge: {', '.join(n for n, _ in atts)}"
        self.lbl_head.config(text=head)
        self._show_text(body)
        self.btn_att.config(state="normal" if atts else "disabled")
        m = self._mail(key)
        self.btn_seen.config(state="normal" if m and m["unread"] else "disabled")

    def _mail(self, key):
        return next((m for m in self.mails if (m["account"], m["uid"]) == key), None)

    def _show_text(self, text):
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", text)
        self.txt.config(state="disabled")
        if text.startswith(("Lade", "Fehler")):
            self.lbl_head.config(text="")

    def mark_current_seen(self):
        if not self.current:
            return
        key = self.current
        acc = self.account(key[0])
        self.btn_seen.config(state="disabled")

        def done(res, err):
            if err:
                messagebox.showerror(APP_NAME, f"Markieren fehlgeschlagen:\n{err}")
                return
            m = self._mail(key)
            if m:
                m["unread"] = False
            self.render()
        self._bg(lambda: mark_seen(acc, key[1]), done)

    def save_attachments(self):
        if not getattr(self, "current_atts", None):
            return
        target = filedialog.askdirectory(title="Ordner für Anhänge wählen")
        if not target:
            return
        saved = []
        for name, part in self.current_atts:
            safe = re.sub(r'[\\/:*?"<>|]', "_", name)
            path = os.path.join(target, safe)
            base, ext = os.path.splitext(path)
            n = 2
            while os.path.exists(path):
                path = f"{base} ({n}){ext}"
                n += 1
            with open(path, "wb") as f:
                f.write(part.get_payload(decode=True) or b"")
            saved.append(os.path.basename(path))
        messagebox.showinfo(APP_NAME, "Gespeichert:\n" + "\n".join(saved))


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

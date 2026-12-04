# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, You can
# obtain one at https://mozilla.org/MPL/2.0/.
# Copyright (c) 2026 Alessio Spachtholz

"""
SimpleDeskDial - click-to-dial dal PC per telefoni IP da scrivania, con rubrica Google.
Oggi supporta i telefoni Snom (testato sullo Snom 710).

Il PC invia il comando HTTP  /command.htm?number=...  al telefono,
che compone il numero in vivavoce (si risponde alzando la cornetta).
"""

import json
import os
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from urllib.parse import quote

import requests
from requests.auth import HTTPBasicAuth, HTTPDigestAuth

try:
    import keyring
except Exception:  # keyring non disponibile: password nel file di config
    keyring = None

__version__ = "0.1.0"
APP_NAME = "SimpleDeskDial"
KEYRING_SERVICE = "SimpleDeskDial-telefono"
SCOPES = ["https://www.googleapis.com/auth/contacts.readonly"]


def app_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    d = os.path.join(base, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


CONFIG_PATH = os.path.join(app_dir(), "config.json")
TOKEN_PATH = os.path.join(app_dir(), "google_token.json")
CACHE_PATH = os.path.join(app_dir(), "contatti_cache.json")
CLIENT_SECRET_PATH = os.path.join(app_dir(), "client_secret.json")

DEFAULT_CONFIG = {
    "snom_ip": "",
    "snom_user": "admin",
    "snom_https": False,
    "outgoing_uri": "",          # es. 201@192.168.1.10 (vuoto = identità predefinita)
    "rimuovi_prefisso": "+39",   # tolto dall'inizio del numero
    "plus_in_00": True,          # altri + diventano 00
    "prefisso_linea": "",        # es. "0" se il centralino lo richiede
}


# ---------------------------------------------------------------- config

def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8-sig") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg


def save_config(cfg):
    data = {k: v for k, v in cfg.items() if k != "snom_password"}
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_password(cfg):
    if keyring:
        try:
            pw = keyring.get_password(KEYRING_SERVICE, cfg.get("snom_user", ""))
            if pw is not None:
                return pw
        except Exception:
            pass
    return cfg.get("snom_password_plain", "")


def set_password(cfg, pw):
    if keyring:
        try:
            keyring.set_password(KEYRING_SERVICE, cfg.get("snom_user", ""), pw)
            cfg.pop("snom_password_plain", None)
            return
        except Exception:
            pass
    cfg["snom_password_plain"] = pw


# ---------------------------------------------------------------- numeri

def normalizza_numero(raw, cfg):
    """Pulisce il numero per la composizione sul centralino."""
    s = raw.strip()
    s = re.sub(r"[^\d+*#]", "", s)
    if s.startswith("00"):
        s = "+" + s[2:]
    pref = (cfg.get("rimuovi_prefisso") or "").strip()
    if pref:
        pref_n = pref if pref.startswith("+") else "+" + pref.lstrip("0")
        if s.startswith(pref_n):
            s = s[len(pref_n):]
    if s.startswith("+") and cfg.get("plus_in_00", True):
        s = "00" + s[1:]
    if s and cfg.get("prefisso_linea"):
        s = cfg["prefisso_linea"] + s
    return s


# ---------------------------------------------------------------- Snom

class SnomError(Exception):
    pass


def snom_request(cfg, query):
    ip = (cfg.get("snom_ip") or "").strip()
    if not ip:
        raise SnomError("IP del telefono non impostato (Impostazioni).")
    scheme = "https" if cfg.get("snom_https") else "http"
    url = f"{scheme}://{ip}/command.htm?{query}"
    user = cfg.get("snom_user", "")
    pw = get_password(cfg)
    last = None
    for auth in (HTTPDigestAuth(user, pw), HTTPBasicAuth(user, pw)):
        try:
            r = requests.get(url, auth=auth, timeout=5, verify=False)
        except requests.RequestException as e:
            raise SnomError(f"Telefono non raggiungibile: {e}")
        if r.status_code == 200:
            return r
        last = r.status_code
        if r.status_code not in (401, 403):
            break
    if last in (401, 403):
        raise SnomError(
            f"Accesso negato dal telefono (HTTP {last}). "
            "Controlla utente/password web dello Snom."
        )
    raise SnomError(f"Risposta inattesa dal telefono: HTTP {last}")


def snom_chiama(cfg, numero):
    q = "number=" + quote(numero, safe="")
    if cfg.get("outgoing_uri"):
        q += "&outgoing_uri=" + quote(cfg["outgoing_uri"], safe="@.:")
    snom_request(cfg, q)


def snom_riaggancia(cfg):
    snom_request(cfg, "key=CANCEL")


# ---------------------------------------------------------------- Google

# OAuth "app desktop" fatto a mano con requests (loopback + PKCE):
# niente librerie Google, niente cryptography/DLL.

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


def _client():
    if not os.path.exists(CLIENT_SECRET_PATH):
        raise FileNotFoundError(
            "Manca client_secret.json.\nCopialo in:\n" + CLIENT_SECRET_PATH)
    with open(CLIENT_SECRET_PATH, encoding="utf-8-sig") as f:
        data = json.load(f)
    c = data.get("installed") or data.get("web") or {}
    if not c.get("client_id"):
        raise ValueError("client_secret.json non valido (serve un ID client 'App desktop').")
    return c["client_id"], c.get("client_secret", "")


def _salva_token(tok):
    with open(TOKEN_PATH, "w", encoding="utf-8") as f:
        json.dump(tok, f)


def _carica_token():
    if os.path.exists(TOKEN_PATH):
        try:
            with open(TOKEN_PATH, encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def _scambia(params):
    r = requests.post(TOKEN_URL, data=params, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"Google ha rifiutato il token: {r.text[:300]}")
    return r.json()


def _refresh(tok):
    cid, csec = _client()
    d = _scambia({"client_id": cid, "client_secret": csec,
                  "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
    tok["access_token"] = d["access_token"]
    tok["expiry"] = time.time() + int(d.get("expires_in", 3600)) - 60
    _salva_token(tok)
    return tok


def _login_browser():
    import base64, hashlib, secrets, webbrowser
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import urlencode, urlparse, parse_qs

    cid, csec = _client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    risultato = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if "code" in q or "error" in q:
                risultato.update({k: v[0] for k, v in q.items()})
                msg = "Accesso completato, puoi chiudere questa scheda." \
                    if "code" in q else "Accesso annullato."
            else:
                msg = ""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<h3>SimpleDeskDial</h3><p>{msg}</p>".encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    srv.timeout = 1
    redirect = f"http://127.0.0.1:{srv.server_port}"
    url = AUTH_URL + "?" + urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
    })
    webbrowser.open(url)
    limite = time.time() + 300
    try:
        while not risultato and time.time() < limite:
            srv.handle_request()
    finally:
        srv.server_close()
    if not risultato:
        raise TimeoutError("Accesso a Google non completato entro 5 minuti.")
    if "error" in risultato:
        raise RuntimeError("Accesso a Google negato: " + risultato["error"])
    if risultato.get("state") != state:
        raise RuntimeError("Risposta di Google non valida (state).")
    d = _scambia({"client_id": cid, "client_secret": csec, "code": risultato["code"],
                  "code_verifier": verifier, "redirect_uri": redirect,
                  "grant_type": "authorization_code"})
    tok = {"access_token": d["access_token"],
           "refresh_token": d.get("refresh_token", ""),
           "expiry": time.time() + int(d.get("expires_in", 3600)) - 60}
    _salva_token(tok)
    return tok


def google_access_token(forza_refresh=False):
    tok = _carica_token()
    if tok.get("access_token") and not forza_refresh and time.time() < tok.get("expiry", 0):
        return tok["access_token"]
    if tok.get("refresh_token"):
        try:
            return _refresh(tok)["access_token"]
        except Exception:
            pass  # refresh scaduto/revocato: rifaccio il login
    return _login_browser()["access_token"]


def parse_people(people):
    """Converte le persone della People API in righe (nome, azienda, tipo, numero)."""
    righe = []
    for p in people:
        nomi = p.get("names") or []
        nome = nomi[0].get("displayName", "") if nomi else ""
        orgs = p.get("organizations") or []
        azienda = orgs[0].get("name", "") if orgs else ""
        if not nome:
            nome = azienda or "(senza nome)"
        for tel in p.get("phoneNumbers") or []:
            numero = tel.get("value", "").strip()
            if not numero:
                continue
            tipo = tel.get("formattedType") or tel.get("type") or ""
            righe.append({"nome": nome, "azienda": azienda, "tipo": tipo, "numero": numero})
    righe.sort(key=lambda r: (r["nome"].lower(), r["tipo"]))
    return righe


def scarica_contatti():
    access = google_access_token()
    people, token = [], None
    while True:
        params = {
            "personFields": "names,phoneNumbers,organizations",
            "pageSize": 1000,
        }
        if token:
            params["pageToken"] = token
        url = "https://people.googleapis.com/v1/people/me/connections"
        r = requests.get(url, params=params, timeout=20,
                         headers={"Authorization": "Bearer " + access})
        if r.status_code == 401:
            access = google_access_token(forza_refresh=True)
            r = requests.get(url, params=params, timeout=20,
                             headers={"Authorization": "Bearer " + access})
        if r.status_code == 403 and "SERVICE_DISABLED" in r.text:
            raise RuntimeError("People API non abilitata nel progetto Google Cloud.")
        r.raise_for_status()
        data = r.json()
        people.extend(data.get("connections", []))
        token = data.get("nextPageToken")
        if not token:
            break
    righe = parse_people(people)
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(righe, f, ensure_ascii=False)
    return righe


def carica_cache():
    if os.path.exists(CACHE_PATH):
        try:
            with open(CACHE_PATH, encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception:
            pass
    return []


def filtra(righe, testo):
    t = testo.strip().lower()
    if not t:
        return righe
    cifre = re.sub(r"\D", "", t)
    out = []
    for r in righe:
        if t in r["nome"].lower() or t in r["azienda"].lower():
            out.append(r)
        elif len(cifre) >= 3 and cifre in re.sub(r"\D", "", r["numero"]):
            out.append(r)
    return out


# ---------------------------------------------------------------- GUI

class Impostazioni(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Impostazioni")
        self.resizable(False, False)
        self.transient(app.root)
        cfg = app.cfg
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)

        self.v = {
            "snom_ip": tk.StringVar(value=cfg["snom_ip"]),
            "snom_user": tk.StringVar(value=cfg["snom_user"]),
            "snom_password": tk.StringVar(value=get_password(cfg)),
            "outgoing_uri": tk.StringVar(value=cfg["outgoing_uri"]),
            "rimuovi_prefisso": tk.StringVar(value=cfg["rimuovi_prefisso"]),
            "prefisso_linea": tk.StringVar(value=cfg["prefisso_linea"]),
        }
        self.https = tk.BooleanVar(value=cfg["snom_https"])
        self.plus = tk.BooleanVar(value=cfg["plus_in_00"])

        campi = [
            ("IP telefono Snom", "snom_ip", ""),
            ("Utente web Snom", "snom_user", ""),
            ("Password web Snom", "snom_password", "*"),
            ("Identità in uscita (opz.)", "outgoing_uri", ""),
            ("Prefisso da togliere", "rimuovi_prefisso", ""),
            ("Prefisso linea (opz.)", "prefisso_linea", ""),
        ]
        for i, (lab, key, show) in enumerate(campi):
            ttk.Label(frm, text=lab).grid(row=i, column=0, sticky="w", pady=3)
            ttk.Entry(frm, textvariable=self.v[key], width=32, show=show).grid(
                row=i, column=1, sticky="ew", pady=3)
        r = len(campi)
        ttk.Checkbutton(frm, text="Usa HTTPS verso il telefono",
                        variable=self.https).grid(row=r, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(frm, text="Converti + internazionale in 00",
                        variable=self.plus).grid(row=r + 1, column=0, columnspan=2, sticky="w")
        ttk.Label(frm, text=f"SimpleDeskDial {__version__}  ·  File Google client_secret.json in:\n" + CLIENT_SECRET_PATH,
                  foreground="#666").grid(row=r + 2, column=0, columnspan=2, sticky="w", pady=(8, 4))

        bts = ttk.Frame(frm)
        bts.grid(row=r + 3, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(bts, text="Apri cartella", command=self.apri_cartella).pack(side="left", padx=4)
        ttk.Button(bts, text="Prova telefono", command=self.prova).pack(side="left", padx=4)
        ttk.Button(bts, text="Salva", command=self.salva).pack(side="left", padx=4)

    def _applica(self):
        cfg = self.app.cfg
        for k in ("snom_ip", "snom_user", "outgoing_uri", "rimuovi_prefisso", "prefisso_linea"):
            cfg[k] = self.v[k].get().strip()
        cfg["snom_https"] = self.https.get()
        cfg["plus_in_00"] = self.plus.get()
        set_password(cfg, self.v["snom_password"].get())
        save_config(cfg)

    def salva(self):
        self._applica()
        self.destroy()

    def prova(self):
        self._applica()
        try:
            snom_request(self.app.cfg, "")
            messagebox.showinfo("Snom", "Telefono raggiungibile, credenziali OK.", parent=self)
        except SnomError as e:
            messagebox.showerror("Snom", str(e), parent=self)

    def apri_cartella(self):
        try:
            os.startfile(app_dir())  # solo Windows
        except Exception:
            messagebox.showinfo("Cartella", app_dir(), parent=self)


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.righe = carica_cache()
        self.visibili = []

        root.title("SimpleDeskDial")
        root.geometry("620x520")
        root.minsize(480, 360)

        top = ttk.Frame(root, padding=(10, 10, 10, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Cerca o digita un numero:").pack(anchor="w")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *a: self.aggiorna_lista())
        self.entry = ttk.Entry(top, textvariable=self.q, font=("Segoe UI", 12))
        self.entry.pack(fill="x", pady=(2, 0))
        self.entry.bind("<Return>", lambda e: self.chiama())
        self.entry.bind("<Down>", self._focus_lista)
        self.entry.bind("<Escape>", lambda e: self.q.set(""))

        mid = ttk.Frame(root, padding=(10, 4))
        mid.pack(fill="both", expand=True)
        cols = ("nome", "azienda", "tipo", "numero")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="browse")
        for c, w, t in (("nome", 180, "Nome"), ("azienda", 140, "Azienda"),
                        ("tipo", 70, "Tipo"), ("numero", 140, "Numero")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.chiama())
        self.tree.bind("<Return>", lambda e: self.chiama())
        self.tree.bind("<<TreeviewSelect>>", self._scelta)
        self._sel_auto = False

        bot = ttk.Frame(root, padding=(10, 4, 10, 10))
        bot.pack(fill="x")
        ttk.Button(bot, text="📞 Chiama", command=self.chiama).pack(side="left")
        ttk.Button(bot, text="Riaggancia", command=self.riaggancia).pack(side="left", padx=6)
        ttk.Button(bot, text="Impostazioni", command=lambda: Impostazioni(self)).pack(side="right")
        ttk.Button(bot, text="Aggiorna contatti", command=self.sync).pack(side="right", padx=6)

        self.stato = tk.StringVar()
        ttk.Label(root, textvariable=self.stato, relief="sunken", anchor="w",
                  padding=(6, 2)).pack(fill="x", side="bottom")

        root.bind("<Control-f>", lambda e: self.entry.focus_set())
        root.bind("<F5>", lambda e: self.sync())

        self.aggiorna_lista()
        self.set_stato(f"{len(self.righe)} numeri in rubrica")
        self.entry.focus_set()
        if not self.cfg.get("snom_ip"):
            root.after(300, lambda: Impostazioni(self))

    # -- util
    def set_stato(self, msg):
        self.stato.set(msg)

    def in_thread(self, fn, ok=None, err_title="Errore"):
        def run():
            try:
                res = fn()
                if ok:
                    self.root.after(0, lambda: ok(res))
            except Exception as e:
                msg = str(e)
                self.root.after(0, lambda: (self.set_stato("Errore"),
                                            messagebox.showerror(err_title, msg)))
        threading.Thread(target=run, daemon=True).start()

    def _scelta(self, _e):
        if self._sel_auto:
            self._sel_auto = False
        else:
            self.scelta_manuale = True

    def _focus_lista(self, _e):
        kids = self.tree.get_children()
        if kids:
            self.tree.focus_set()
            self.tree.selection_set(kids[0])
            self.tree.focus(kids[0])
            self.scelta_manuale = True

    # -- lista
    def aggiorna_lista(self):
        self.scelta_manuale = False
        self.tree.delete(*self.tree.get_children())
        self.visibili = filtra(self.righe, self.q.get())[:500]
        for i, r in enumerate(self.visibili):
            self.tree.insert("", "end", iid=str(i),
                             values=(r["nome"], r["azienda"], r["tipo"], r["numero"]))
        if self.visibili:
            self._sel_auto = True
            self.tree.selection_set("0")

    # -- azioni
    def numero_da_chiamare(self):
        sel = self.tree.selection()
        testo = self.q.get().strip()
        digitato = bool(re.fullmatch(r"[\d\s+/().*#-]{3,}", testo))
        # un numero digitato vince, a meno che l'utente abbia scelto una riga
        if digitato and not self.scelta_manuale:
            return testo, testo
        if sel:
            r = self.visibili[int(sel[0])]
            return r["numero"], f'{r["nome"]} ({r["numero"]})'
        if digitato:
            return testo, testo
        return None, None

    def chiama(self):
        raw, etichetta = self.numero_da_chiamare()
        if not raw:
            self.set_stato("Seleziona un contatto o digita un numero")
            return
        num = normalizza_numero(raw, self.cfg)
        self.set_stato(f"Chiamo {etichetta} → {num} …")
        self.in_thread(lambda: snom_chiama(self.cfg, num),
                       ok=lambda _: self.set_stato(f"In chiamata: {etichetta}"),
                       err_title="Chiamata non riuscita")

    def riaggancia(self):
        self.in_thread(lambda: snom_riaggancia(self.cfg),
                       ok=lambda _: self.set_stato("Riagganciato"),
                       err_title="Snom")

    def sync(self):
        self.set_stato("Sincronizzo i contatti Google … (al primo avvio si apre il browser)")

        def fatto(righe):
            self.righe = righe
            self.aggiorna_lista()
            self.set_stato(f"Contatti aggiornati: {len(righe)} numeri")
        self.in_thread(scarica_contatti, ok=fatto, err_title="Contatti Google")


def main():
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista" if sys.platform == "win32" else "clam")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

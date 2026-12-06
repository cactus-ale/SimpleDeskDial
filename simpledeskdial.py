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
import locale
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
    "lingua": "auto",            # auto, it, en
    "tastierino": False,         # tastierino visibile all'avvio
}


# ---------------------------------------------------------------- lingua

LINGUE = ("it", "en")

# chiave: (italiano, inglese)
TESTI = {
    # telefono
    "err_ip": ("IP del telefono non impostato (Impostazioni).",
               "Phone IP address not set (Settings)."),
    "err_raggiungibile": ("Telefono non raggiungibile: {e}", "Phone not reachable: {e}"),
    "err_accesso": ("Accesso negato dal telefono (HTTP {c}). Controlla utente/password web dello Snom.",
                    "Access denied by the phone (HTTP {c}). Check the Snom web user/password."),
    "err_risposta": ("Risposta inattesa dal telefono: HTTP {c}", "Unexpected answer from the phone: HTTP {c}"),
    # Google
    "err_secret": ("Manca client_secret.json.\nCopialo in:\n{p}", "client_secret.json is missing.\nCopy it to:\n{p}"),
    "err_secret_valido": ("client_secret.json non valido (serve un ID client 'App desktop').",
                          "Invalid client_secret.json (a 'Desktop app' client ID is needed)."),
    "err_token": ("Google ha rifiutato il token: {t}", "Google rejected the token: {t}"),
    "web_ok": ("Accesso completato, puoi chiudere questa scheda.", "Sign-in complete, you can close this tab."),
    "web_annullato": ("Accesso annullato.", "Sign-in cancelled."),
    "err_timeout": ("Accesso a Google non completato entro 5 minuti.",
                    "Google sign-in not completed within 5 minutes."),
    "err_negato": ("Accesso a Google negato: {e}", "Google sign-in denied: {e}"),
    "err_state": ("Risposta di Google non valida (state).", "Invalid answer from Google (state)."),
    "err_people": ("People API non abilitata nel progetto Google Cloud.",
                   "People API is not enabled in the Google Cloud project."),
    "senza_nome": ("(senza nome)", "(no name)"),
    # finestra principale
    "aggiorna": ("Aggiorna contatti (F5)", "Refresh contacts (F5)"),
    "impostazioni": ("Impostazioni", "Settings"),
    "tastierino": ("Tastierino", "Keypad"),
    "cerca": ("Cerca nome, azienda o digita un numero…", "Search name, company or type a number…"),
    "suggerimenti": ("Invio chiama   ·   ↓ scegli dalla lista   ·   Esc svuota   ·   Ctrl+V incolla un numero",
                     "Enter calls   ·   ↓ pick from the list   ·   Esc clears   ·   Ctrl+V pastes a number"),
    "col_nome": ("Nome", "Name"),
    "col_azienda": ("Azienda", "Company"),
    "col_tipo": ("Tipo", "Type"),
    "col_numero": ("Numero", "Number"),
    "chiama": ("Chiama", "Call"),
    "riaggancia": ("Riaggancia", "Hang up"),
    "incolla": ("Incolla", "Paste"),
    "pronto": ("Pronto", "Ready"),
    "n_rubrica": ("{n} numeri in rubrica", "{n} numbers in the phone book"),
    "n_filtrati": ("{f} di {n} numeri", "{f} of {n} numbers"),
    "vuota": ("La rubrica è vuota.\n\nPremi F5 o \"Aggiorna contatti\" per scaricare i contatti Google.\n"
              "Puoi anche digitare o incollare un numero e premere Invio.",
              "The phone book is empty.\n\nPress F5 or \"Refresh contacts\" to download your Google contacts.\n"
              "You can also type or paste a number and press Enter."),
    "nessuno_numero": ("Nessun contatto con questo numero.\nPremi Invio per chiamarlo.",
                       "No contact with this number.\nPress Enter to call it."),
    "nessuno": ("Nessun contatto trovato.", "No contacts found."),
    "nessuna_sel": ("Nessun numero selezionato", "No number selected"),
    "scegli": ("Scegli un contatto o digita un numero", "Pick a contact or type a number"),
    "digitato": ("Numero digitato  ·  il telefono compone {num}", "Typed number  ·  the phone dials {num}"),
    "compone": ("{raw}  ·  il telefono compone {num}", "{raw}  ·  the phone dials {num}"),
    "chiamo": ("Chiamo {nome} ({num})…", "Calling {nome} ({num})…"),
    "in_chiamata": ("In chiamata: {nome}  —  alza la cornetta", "Calling {nome}  —  pick up the handset"),
    "err_chiamata": ("Chiamata non riuscita: {m}", "Call failed: {m}"),
    "riagganciato": ("Riagganciato", "Hung up"),
    "err_riaggancio": ("Riaggancio non riuscito: {m}", "Hang up failed: {m}"),
    "sync": ("Sincronizzo i contatti Google… (al primo avvio si apre il browser)",
             "Syncing Google contacts… (the browser opens the first time)"),
    "sync_ok": ("Contatti aggiornati: {n} numeri", "Contacts updated: {n} numbers"),
    "sync_err": ("Sincronizzazione non riuscita", "Sync failed"),
    "contatti_google": ("Contatti Google", "Google Contacts"),
    "incollato": ("Incollato: {num}", "Pasted: {num}"),
    "appunti_vuoti": ("Negli appunti non c'è un numero", "There is no number on the clipboard"),
    # impostazioni
    "sez_generale": ("Generale", "General"),
    "lingua": ("Lingua", "Language"),
    "lingua_auto": ("Automatica (Windows)", "Automatic (Windows)"),
    "sez_telefono": ("Telefono Snom", "Snom phone"),
    "ip": ("Indirizzo IP", "IP address"),
    "utente": ("Utente web", "Web user"),
    "password": ("Password web", "Web password"),
    "mostra": ("Mostra", "Show"),
    "https": ("Usa HTTPS verso il telefono", "Use HTTPS to reach the phone"),
    "prova": ("Prova telefono", "Test phone"),
    "provo": ("Provo…", "Testing…"),
    "prova_ok": ("✓ Telefono raggiungibile, credenziali OK", "✓ Phone reachable, credentials OK"),
    "sez_numeri": ("Composizione numeri", "Number dialing"),
    "pref_togli": ("Prefisso da togliere", "Prefix to remove"),
    "pref_linea": ("Prefisso linea", "Line prefix"),
    "identita": ("Identità in uscita", "Outgoing identity"),
    "facoltativo": ("facoltativo", "optional"),
    "facoltativo_es": ("facoltativo, es. 0", "optional, e.g. 0"),
    "es": ("es. {x}", "e.g. {x}"),
    "plus00": ("Converti + internazionale in 00", "Convert international + to 00"),
    "esempio": ("Esempio:", "Example:"),
    "file_secret": ("File client_secret.json: {stato}", "client_secret.json file: {stato}"),
    "trovato": ("trovato", "found"),
    "mancante": ("mancante", "missing"),
    "apri_cartella": ("Apri cartella", "Open folder"),
    "cartella": ("Cartella", "Folder"),
    "salva": ("Salva", "Save"),
    "annulla": ("Annulla", "Cancel"),
}

_lingua = "it"


def lingua_sistema():
    """'it' se Windows (o il sistema) è in italiano, altrimenti 'en'."""
    if sys.platform == "win32":
        try:
            import ctypes
            langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "it" if langid & 0x3FF == 0x10 else "en"
        except Exception:
            pass
    for v in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(v):
            return "it" if os.environ[v].lower().startswith("it") else "en"
    try:
        loc = locale.getlocale()[0] or ""
    except Exception:
        loc = ""
    return "it" if loc.lower().startswith("it") else "en"


def imposta_lingua(scelta):
    global _lingua
    _lingua = scelta if scelta in LINGUE else lingua_sistema()


def t(chiave, **kw):
    testo = TESTI[chiave][LINGUE.index(_lingua)]
    return testo.format(**kw) if kw else testo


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


# prefissi dove lo 0 iniziale fa parte del numero anche dall'estero
# (Italia, San Marino, Vaticano): "+39 (0)341" vuol dire +39 0341
_PREFISSI_CON_ZERO = ("+39", "+378", "+379")


def estrai_numero(testo):
    """Trova un numero di telefono in un testo copiato (sito web, email, firma).

    Restituisce il numero ripulito (cifre, + e spazi) oppure None.
    Esempi: "Tel. +49 (0)30 1234-567" -> "+49 30 1234 567",
            "tel:+390341123456" -> "+390341123456".
    """
    s = (testo or "").replace(" ", " ").strip()
    s = re.sub(r"^\s*(tel|callto|sip):", "", s, flags=re.I)
    m = re.search(r"\+?\d[\d \t().\-/]*\d", s)
    if not m:
        return None
    n = m.group(0)
    if n.startswith("+"):
        if n.startswith(_PREFISSI_CON_ZERO):
            n = n.replace("(0)", "0")
        else:
            n = n.replace("(0)", "")
    n = re.sub(r"[^\d+]+", " ", n).strip()
    if len(re.sub(r"\D", "", n)) < 3:
        return None
    return n


# ---------------------------------------------------------------- Snom

class SnomError(Exception):
    pass


def snom_request(cfg, query):
    ip = (cfg.get("snom_ip") or "").strip()
    if not ip:
        raise SnomError(t("err_ip"))
    scheme = "https" if cfg.get("snom_https") else "http"
    url = f"{scheme}://{ip}/command.htm?{query}"
    user = cfg.get("snom_user", "")
    pw = get_password(cfg)
    last = None
    for auth in (HTTPDigestAuth(user, pw), HTTPBasicAuth(user, pw)):
        try:
            r = requests.get(url, auth=auth, timeout=5, verify=False)
        except requests.RequestException as e:
            raise SnomError(t("err_raggiungibile", e=e))
        if r.status_code == 200:
            return r
        last = r.status_code
        if r.status_code not in (401, 403):
            break
    if last in (401, 403):
        raise SnomError(t("err_accesso", c=last))
    raise SnomError(t("err_risposta", c=last))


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
        raise FileNotFoundError(t("err_secret", p=CLIENT_SECRET_PATH))
    with open(CLIENT_SECRET_PATH, encoding="utf-8-sig") as f:
        data = json.load(f)
    c = data.get("installed") or data.get("web") or {}
    if not c.get("client_id"):
        raise ValueError(t("err_secret_valido"))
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
        raise RuntimeError(t("err_token", t=r.text[:300]))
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
                msg = t("web_ok") if "code" in q else t("web_annullato")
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
        raise TimeoutError(t("err_timeout"))
    if "error" in risultato:
        raise RuntimeError(t("err_negato", e=risultato["error"]))
    if risultato.get("state") != state:
        raise RuntimeError(t("err_state"))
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
            nome = azienda or t("senza_nome")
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
            raise RuntimeError(t("err_people"))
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

try:
    import sv_ttk  # tema "Sun Valley" in stile Windows 11 (facoltativo)
except Exception:
    sv_ttk = None


def tema_scuro_windows():
    """True se Windows usa il tema scuro per le app."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except Exception:
        return False


# colori che dipendono da chiaro/scuro. Il testo grigio va impostato sul
# widget (foreground=...) e non con uno stile: sv-ttk lo sovrascriverebbe.
PALETTE = {
    False: {"riga_alt": "#f4f6f8", "selezione": "#cce4f7", "muto": "#6b6b6b", "ok": "#107c10",
            "chiamata": "#0f6cbd", "errore": "#c42b1c", "info": "#6b6b6b"},
    True: {"riga_alt": "#262626", "selezione": "#1f4766", "muto": "#9d9d9d", "ok": "#6ccb5f",
           "chiamata": "#4cc2ff", "errore": "#ff99a4", "info": "#9d9d9d"},
}


def applica_tema(root, scuro=None):
    """Imposta il tema e restituisce la palette dei colori."""
    if scuro is None:
        scuro = tema_scuro_windows()
    style = ttk.Style(root)
    if sv_ttk:
        sv_ttk.set_theme("dark" if scuro else "light", root)
    else:
        scuro = False
        try:
            style.theme_use("vista" if sys.platform == "win32" else "clam")
        except tk.TclError:
            pass
    style.configure("Treeview", rowheight=28)
    style.map("Treeview", background=[("selected", PALETTE[scuro]["selezione"])],
              foreground=[("selected", "#ffffff" if scuro else "#000000")])
    style.configure("Titolo.TLabel", font=("Segoe UI Semibold", 13))
    style.configure("Grande.TLabel", font=("Segoe UI Semibold", 12))
    style.configure("Cerca.TEntry", padding=(8, 6))
    style.configure("Tasto.TButton", font=("Segoe UI", 14), padding=(4, 6))
    if not sv_ttk:
        style.configure("Accent.TButton", font=("Segoe UI Semibold", 9))
    return PALETTE[scuro]


class Impostazioni(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title(t("impostazioni"))
        self.resizable(False, False)
        self.transient(app.root)
        cfg = app.cfg
        muto = app.colori["muto"]
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(0, weight=1)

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
        self.mostra_pw = tk.BooleanVar(value=False)

        def sezione(titolo, riga):
            lf = ttk.LabelFrame(frm, text=titolo, padding=(12, 8))
            lf.grid(row=riga, column=0, sticky="ew", pady=(0, 10))
            lf.columnconfigure(1, weight=1)
            return lf

        def campo(lf, r, etichetta, key, show="", nota=None):
            ttk.Label(lf, text=etichetta).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 12))
            e = ttk.Entry(lf, textvariable=self.v[key], width=30, show=show)
            e.grid(row=r, column=1, sticky="ew", pady=3)
            if nota:
                ttk.Label(lf, text=nota, foreground=muto).grid(
                    row=r, column=2, sticky="w", padx=(8, 0))
            return e

        # -- generale: lingua (scritta in entrambe le lingue, così si ritrova sempre)
        gen = sezione(t("sez_generale"), 0)
        etichetta = "Lingua / Language" if _lingua == "it" else "Language / Lingua"
        ttk.Label(gen, text=etichetta).grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.scelte_lingua = {"auto": t("lingua_auto"), "it": "Italiano", "en": "English"}
        self.lingua = tk.StringVar(value=self.scelte_lingua.get(cfg.get("lingua"), t("lingua_auto")))
        ttk.Combobox(gen, textvariable=self.lingua, state="readonly", width=24,
                     values=list(self.scelte_lingua.values())).grid(row=0, column=1, sticky="w")

        # -- telefono
        tel = sezione(t("sez_telefono"), 1)
        campo(tel, 0, t("ip"), "snom_ip", nota=t("es", x="192.168.1.50"))
        campo(tel, 1, t("utente"), "snom_user")
        self.e_pw = campo(tel, 2, t("password"), "snom_password", show="•")
        ttk.Checkbutton(tel, text=t("mostra"), variable=self.mostra_pw,
                        command=self._mostra_pw).grid(row=2, column=2, sticky="w", padx=(8, 0))
        ttk.Checkbutton(tel, text=t("https"),
                        variable=self.https).grid(row=3, column=1, columnspan=2, sticky="w", pady=(4, 0))
        prova = ttk.Frame(tel)
        prova.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        ttk.Button(prova, text=t("prova"), command=self.prova).pack(side="left")
        self.esito = ttk.Label(prova, text="", wraplength=300)
        self.esito.pack(side="left", padx=10)

        # -- composizione
        num = sezione(t("sez_numeri"), 2)
        campo(num, 0, t("pref_togli"), "rimuovi_prefisso", nota=t("es", x="+39"))
        campo(num, 1, t("pref_linea"), "prefisso_linea", nota=t("facoltativo_es"))
        campo(num, 2, t("identita"), "outgoing_uri", nota=t("facoltativo"))
        ttk.Checkbutton(num, text=t("plus00"), variable=self.plus,
                        command=self._anteprima).grid(row=3, column=1, columnspan=2, sticky="w", pady=(4, 0))
        self.anteprima = ttk.Label(num, text="", foreground=muto)
        self.anteprima.grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))
        for k in ("rimuovi_prefisso", "prefisso_linea"):
            self.v[k].trace_add("write", lambda *a: self._anteprima())
        self._anteprima()

        # -- Google
        goo = sezione(t("contatti_google"), 3)
        stato = t("trovato") if os.path.exists(CLIENT_SECRET_PATH) else t("mancante")
        ttk.Label(goo, text=t("file_secret", stato=stato)).grid(row=0, column=0, sticky="w")
        ttk.Button(goo, text=t("apri_cartella"), command=self.apri_cartella).grid(
            row=0, column=1, sticky="e")
        ttk.Label(goo, text=app_dir(), foreground=muto).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # -- pulsanti
        bts = ttk.Frame(frm)
        bts.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        ttk.Label(bts, text=f"SimpleDeskDial {__version__}", foreground=muto).pack(side="left")
        ttk.Button(bts, text=t("salva"), style="Accent.TButton", command=self.salva).pack(side="right")
        ttk.Button(bts, text=t("annulla"), command=self.destroy).pack(side="right", padx=8)

        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self.salva())
        self.after(50, self._modale)

    def _modale(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _mostra_pw(self):
        self.e_pw.configure(show="" if self.mostra_pw.get() else "•")

    def _anteprima(self):
        prova = {"rimuovi_prefisso": self.v["rimuovi_prefisso"].get(),
                 "prefisso_linea": self.v["prefisso_linea"].get(),
                 "plus_in_00": self.plus.get()}
        a = normalizza_numero("+39 333 1234567", prova)
        b = normalizza_numero("+49 30 1234567", prova)
        self.anteprima.configure(
            text=f"{t('esempio')}  +39 333 1234567 → {a}    +49 30 1234567 → {b}")

    def _applica(self):
        cfg = self.app.cfg
        for k in ("snom_ip", "snom_user", "outgoing_uri", "rimuovi_prefisso", "prefisso_linea"):
            cfg[k] = self.v[k].get().strip()
        cfg["snom_https"] = self.https.get()
        cfg["plus_in_00"] = self.plus.get()
        scelta = self.lingua.get()
        cfg["lingua"] = next((k for k, v in self.scelte_lingua.items() if v == scelta), "auto")
        set_password(cfg, self.v["snom_password"].get())
        save_config(cfg)

    def salva(self):
        prima = _lingua
        self._applica()
        imposta_lingua(self.app.cfg["lingua"])
        self.destroy()
        if _lingua != prima:
            self.app.ricostruisci()
        else:
            self.app.aggiorna_barra()

    def prova(self):
        self._applica()
        col = self.app.colori
        self.esito.configure(text=t("provo"), foreground=col["info"])

        def run():
            try:
                snom_request(self.app.cfg, "")
                testo, c = t("prova_ok"), col["ok"]
            except SnomError as e:
                testo, c = "✗ " + str(e), col["errore"]

            def mostra():
                if self.winfo_exists():
                    self.esito.configure(text=testo, foreground=c)
            self.app.root.after(0, mostra)
        threading.Thread(target=run, daemon=True).start()

    def apri_cartella(self):
        try:
            os.startfile(app_dir())  # solo Windows
        except Exception:
            messagebox.showinfo(t("cartella"), app_dir(), parent=self)


class App:
    def __init__(self, root, colori=None):
        self.root = root
        self.colori = colori or PALETTE[False]
        self.cfg = load_config()
        imposta_lingua(self.cfg.get("lingua"))
        self.righe = carica_cache()
        self.visibili = []
        self.ordine = (None, False)  # colonna, decrescente
        self._costruisci()
        if not self.cfg.get("snom_ip"):
            root.after(300, lambda: Impostazioni(self))

    def _costruisci(self):
        root = self.root
        muto = self.colori["muto"]
        root.title("SimpleDeskDial")
        root.minsize(520, 420)
        if not root.winfo_ismapped():
            root.geometry("860x600" if self.cfg.get("tastierino") else "680x600")

        # -- intestazione: titolo e azioni secondarie
        head = ttk.Frame(root, padding=(16, 12, 16, 0))
        head.pack(fill="x")
        ttk.Label(head, text="SimpleDeskDial", style="Titolo.TLabel").pack(side="left")
        ttk.Button(head, text=t("impostazioni"),
                   command=lambda: Impostazioni(self)).pack(side="right")
        ttk.Button(head, text=t("aggiorna"), command=self.sync).pack(side="right", padx=8)
        self.tast_vis = tk.BooleanVar(value=bool(self.cfg.get("tastierino")))
        ttk.Checkbutton(head, text=t("tastierino") + " (F2)",
                        style="Toggle.TButton" if sv_ttk else "TCheckbutton",
                        variable=self.tast_vis, command=self.mostra_tastierino).pack(side="right")

        # -- ricerca con testo di esempio
        top = ttk.Frame(root, padding=(16, 10, 16, 0))
        top.pack(fill="x")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *a: self.aggiorna_lista())
        self.entry = ttk.Entry(top, textvariable=self.q, font=("Segoe UI", 13), style="Cerca.TEntry")
        self.entry.pack(fill="x")
        self.placeholder = ttk.Label(self.entry, text=t("cerca"), foreground=muto,
                                     font=("Segoe UI", 12), cursor="xterm")
        self.placeholder.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.entry.bind("<Return>", lambda e: self.chiama())
        self.entry.bind("<Down>", self._focus_lista)
        self.entry.bind("<Escape>", lambda e: self.q.set(""))
        self.entry.bind("<<Paste>>", self._incolla_evento)
        ttk.Label(top, text=t("suggerimenti"), foreground=muto).pack(anchor="w", pady=(4, 0))

        # -- lista e tastierino
        mid = ttk.Frame(root, padding=(16, 8, 16, 0))
        mid.pack(fill="both", expand=True)
        self.pad = self._crea_tastierino(mid)
        lista = ttk.Frame(mid)
        lista.pack(side="left", fill="both", expand=True)
        cols = ("nome", "azienda", "tipo", "numero")
        self.tree = ttk.Treeview(lista, columns=cols, show="headings", selectmode="browse")
        self.titoli = {"nome": t("col_nome"), "azienda": t("col_azienda"),
                       "tipo": t("col_tipo"), "numero": t("col_numero")}
        for c, w in (("nome", 180), ("azienda", 170), ("tipo", 80), ("numero", 150)):
            self.tree.heading(c, text=self.titoli[c], anchor="w",
                              command=lambda c=c: self.ordina(c))
            self.tree.column(c, width=w, minwidth=60, anchor="w")
        self.tree.tag_configure("alt", background=self.colori["riga_alt"])
        sb = ttk.Scrollbar(lista, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.chiama())
        self.tree.bind("<Return>", lambda e: self.chiama())
        self.tree.bind("<Escape>", lambda e: (self.q.set(""), self.entry.focus_set()))
        self.tree.bind("<<TreeviewSelect>>", self._scelta)
        self._sel_auto = False
        self.vuoto = ttk.Label(self.tree, text="", foreground=muto, justify="center",
                               anchor="center", font=("Segoe UI", 11))

        # -- barra chiamata: chi chiamo e quale numero compone il telefono
        bar = ttk.Frame(root, padding=(16, 12, 16, 12))
        bar.pack(fill="x")
        info = ttk.Frame(bar)
        info.pack(side="left", fill="x", expand=True)
        self.b_chi = ttk.Label(info, text="", style="Grande.TLabel")
        self.b_chi.pack(anchor="w")
        self.b_num = ttk.Label(info, text="", foreground=muto)
        self.b_num.pack(anchor="w")
        ttk.Button(bar, text=t("riaggancia"), command=self.riaggancia, width=12).pack(side="right")
        self.btn_chiama = ttk.Button(bar, text=t("chiama"), style="Accent.TButton",
                                     command=self.chiama, width=12)
        self.btn_chiama.pack(side="right", padx=8)

        # -- stato
        ttk.Separator(root).pack(fill="x")
        st = ttk.Frame(root, padding=(16, 4, 16, 6))
        st.pack(fill="x")
        self.pallino = ttk.Label(st, text="●")
        self.pallino.pack(side="left")
        self.stato = tk.StringVar()
        ttk.Label(st, textvariable=self.stato).pack(side="left", padx=(6, 0))
        self.conteggio = ttk.Label(st, text="", foreground=muto)
        self.conteggio.pack(side="right")

        root.bind("<Control-f>", lambda e: self.entry.focus_set())
        root.bind("<F5>", lambda e: self.sync())
        root.bind("<F2>", lambda e: (self.tast_vis.set(not self.tast_vis.get()),
                                     self.mostra_tastierino()))

        self.mostra_tastierino(salva=False)
        self.aggiorna_lista()
        self.set_stato(t("pronto"), "info")
        self.entry.focus_set()

    def ricostruisci(self):
        """Ridisegna la finestra (per esempio dopo il cambio di lingua)."""
        testo = self.q.get()
        for w in self.root.winfo_children():
            w.destroy()
        self._costruisci()
        self.q.set(testo)

    # -- tastierino
    def _crea_tastierino(self, parent):
        pad = ttk.Frame(parent, padding=(12, 0, 0, 0))
        tasti = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#", "+", "⌫"]
        for i, k in enumerate(tasti):
            cmd = self._cancella_cifra if k == "⌫" else (lambda k=k: self._digita(k))
            ttk.Button(pad, text=k, style="Tasto.TButton", width=3, command=cmd).grid(
                row=i // 3, column=i % 3, sticky="nsew", padx=2, pady=2)
        ttk.Button(pad, text=t("incolla"), command=self.incolla).grid(
            row=4, column=2, sticky="nsew", padx=2, pady=2)
        for c in range(3):
            pad.columnconfigure(c, weight=1, uniform="tasti")
        return pad

    def mostra_tastierino(self, salva=True):
        vis = self.tast_vis.get()
        if vis:
            self.pad.pack(side="right", fill="y")
            if self.root.winfo_ismapped() and self.root.winfo_width() < 820:
                self.root.geometry(f"860x{self.root.winfo_height()}")
        else:
            self.pad.pack_forget()
        if salva and self.cfg.get("tastierino") != vis:
            self.cfg["tastierino"] = vis
            save_config(self.cfg)
        self.entry.focus_set()

    def _digita(self, testo):
        e = self.entry
        if e.selection_present():
            e.delete("sel.first", "sel.last")
        e.insert("insert", testo)
        e.focus_set()

    def _cancella_cifra(self):
        e = self.entry
        if e.selection_present():
            e.delete("sel.first", "sel.last")
        else:
            i = e.index("insert")
            if i > 0:
                e.delete(i - 1)
        e.focus_set()

    def _incolla_evento(self, _e):
        """Ctrl+V nel campo: se negli appunti c'è un numero lo incolla ripulito."""
        try:
            testo = self.root.clipboard_get()
        except tk.TclError:
            return None
        if len(re.sub(r"\D", "", testo)) < 6:
            return None  # testo normale (un nome): incolla come sempre
        return self.incolla(testo)

    def incolla(self, testo=None):
        """Incolla dagli appunti solo il numero di telefono, senza testo e simboli."""
        if testo is None:
            try:
                testo = self.root.clipboard_get()
            except tk.TclError:
                testo = ""
        num = estrai_numero(testo)
        if not num:
            self.set_stato(t("appunti_vuoti"), "errore")
            return "break"
        e = self.entry
        # se il campo contiene una ricerca per nome, la sostituisco con il numero
        if self.q.get() and not self._digitato() and not e.selection_present():
            self.q.set("")
        self._digita(num)
        self.set_stato(t("incollato", num=num), "info")
        return "break"

    # -- util
    def set_stato(self, msg, tipo="info"):
        self.stato.set(msg)
        self.pallino.configure(foreground=self.colori.get(tipo, self.colori["info"]))

    def in_thread(self, fn, ok=None, err=None):
        def run():
            try:
                res = fn()
                if ok:
                    self.root.after(0, lambda: ok(res))
            except Exception as e:
                msg = str(e)
                self.root.after(0, lambda: err(msg) if err else self.set_stato(msg, "errore"))
        threading.Thread(target=run, daemon=True).start()

    def _scelta(self, _e):
        if self._sel_auto:
            self._sel_auto = False
        else:
            self.scelta_manuale = True
        self.aggiorna_barra()

    def _focus_lista(self, _e):
        kids = self.tree.get_children()
        if kids:
            self.tree.focus_set()
            self.tree.selection_set(kids[0])
            self.tree.focus(kids[0])
            self.scelta_manuale = True

    # -- lista
    def ordina(self, col):
        prec, disc = self.ordine
        self.ordine = (col, not disc if prec == col else False)
        for c, tit in self.titoli.items():
            freccia = (" ▼" if self.ordine[1] else " ▲") if c == col else ""
            self.tree.heading(c, text=tit + freccia)
        self.aggiorna_lista()

    def aggiorna_lista(self):
        self.scelta_manuale = False
        self.tree.delete(*self.tree.get_children())
        vis = filtra(self.righe, self.q.get())
        col, disc = self.ordine
        if col:
            vis = sorted(vis, key=lambda r: (r[col].lower(), r["nome"].lower()), reverse=disc)
        self.visibili = vis[:500]
        prec = None
        gruppo = -1
        for i, r in enumerate(self.visibili):
            chiave = (r["nome"], r["azienda"])
            stesso = chiave == prec and col in (None, "nome", "azienda")
            if not stesso:
                gruppo += 1
            nome, az = ("", "") if stesso else chiave
            self.tree.insert("", "end", iid=str(i), tags=("alt",) if gruppo % 2 else (),
                             values=(nome, az, r["tipo"], r["numero"]))
            prec = chiave
        if self.visibili:
            self._sel_auto = True
            self.tree.selection_set("0")
        self._stato_vuoto()
        n = len(self.righe)
        filtrati = len(self.visibili)
        self.conteggio.configure(
            text=t("n_rubrica", n=n) if filtrati == n else t("n_filtrati", f=filtrati, n=n))
        if self.q.get():
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=10, rely=0.5, anchor="w")
        self.aggiorna_barra()

    def _stato_vuoto(self):
        if self.visibili:
            self.vuoto.place_forget()
            return
        if not self.righe:
            testo = t("vuota")
        elif self._digitato():
            testo = t("nessuno_numero")
        else:
            testo = t("nessuno")
        sfondo = ttk.Style(self.root).lookup("Treeview", "background") or "white"
        self.vuoto.configure(text=testo, background=sfondo)
        self.vuoto.place(relx=0.5, rely=0.45, anchor="center")

    # -- azioni
    def _digitato(self):
        return bool(re.fullmatch(r"[\d\s+/().*#-]{3,}", self.q.get().strip()))

    def numero_da_chiamare(self):
        """Restituisce (numero, etichetta, tipo)."""
        sel = self.tree.selection()
        testo = self.q.get().strip()
        digitato = self._digitato()
        # un numero digitato vince, a meno che l'utente abbia scelto una riga
        if digitato and not self.scelta_manuale:
            return testo, testo, ""
        if sel:
            r = self.visibili[int(sel[0])]
            return r["numero"], r["nome"], r["tipo"]
        if digitato:
            return testo, testo, ""
        return None, None, None

    def aggiorna_barra(self):
        raw, nome, tipo = self.numero_da_chiamare()
        if not raw:
            self.b_chi.configure(text=t("nessuna_sel"))
            self.b_num.configure(text=t("scegli"))
            self.btn_chiama.state(["disabled"])
            return
        self.btn_chiama.state(["!disabled"])
        num = normalizza_numero(raw, self.cfg)
        if nome == raw:
            self.b_chi.configure(text=raw)
            self.b_num.configure(text=t("digitato", num=num))
        else:
            self.b_chi.configure(text=nome + (f"  ·  {tipo}" if tipo else ""))
            self.b_num.configure(text=t("compone", raw=raw, num=num))

    def chiama(self):
        raw, nome, _tipo = self.numero_da_chiamare()
        if not raw:
            self.set_stato(t("scegli"), "errore")
            return
        num = normalizza_numero(raw, self.cfg)
        self.set_stato(t("chiamo", nome=nome, num=num), "chiamata")
        self.in_thread(lambda: snom_chiama(self.cfg, num),
                       ok=lambda _: self.set_stato(t("in_chiamata", nome=nome), "chiamata"),
                       err=lambda m: self.set_stato(t("err_chiamata", m=m), "errore"))

    def riaggancia(self):
        self.in_thread(lambda: snom_riaggancia(self.cfg),
                       ok=lambda _: self.set_stato(t("riagganciato"), "info"),
                       err=lambda m: self.set_stato(t("err_riaggancio", m=m), "errore"))

    def sync(self):
        self.set_stato(t("sync"), "chiamata")

        def fatto(righe):
            self.righe = righe
            self.aggiorna_lista()
            self.set_stato(t("sync_ok", n=len(righe)), "ok")

        def errore(msg):
            self.set_stato(t("sync_err"), "errore")
            messagebox.showerror(t("contatti_google"), msg, parent=self.root)
        self.in_thread(scarica_contatti, ok=fatto, err=errore)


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
    colori = applica_tema(root)
    App(root, colori)
    root.mainloop()


if __name__ == "__main__":
    main()

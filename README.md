# SimpleDeskDial

**English** · [Italiano](README.it.md)

A small Windows app to place calls from your PC through the IP phone on your desk, using your Google Contacts as the phone book.
Type a name, a company or a number and press Enter (or double-click): the phone dials in speakerphone mode and you pick up the handset.

<p>
  <img src="docs/rubrica.png" alt="Phone book with Google Contacts" width="45%">
  <img src="docs/ricerca.png" alt="Searching for a contact" width="45%">
</p>
<sub>Screenshots with sample contacts. The user interface is currently in Italian.</sub>

**Supported phones:** Snom, through its HTTP `command.htm` interface. Tested on a Snom 710 with FreePBX; other Snom models with the same interface should work but have not been tested.

## 1. Install

**Easiest:** download `SimpleDeskDial.exe` from the [Releases](https://github.com/cactus-ale/SimpleDeskDial/releases) page and run it. Nothing to install. Windows SmartScreen may warn that the app is unsigned: click **More info → Run anyway**.

**Or build from source:**

1. Install Python 3.10 or later from python.org, ticking **Add python.exe to PATH**.
2. Double-click `build.bat`.
3. The executable is in `dist\SimpleDeskDial.exe`. Copy it anywhere and pin it to Start or the taskbar.

To run it without building: `pip install -r requirements.txt`, then `python simpledeskdial.py`.

## 2. Set up the phone

On first start the **Impostazioni** (Settings) window opens:

| Field | Meaning |
|---|---|
| IP telefono Snom | the phone's IP address, e.g. `192.168.1.50` |
| Utente / Password web Snom | the phone's web interface login. The password is stored in Windows Credential Manager, not in plain text |
| Identità in uscita (optional) | outgoing identity if the phone has several SIP accounts, e.g. `201@192.168.1.10` |
| Prefisso da togliere | country prefix stripped from numbers, default `+39` (Italy). Set your own, e.g. `+44`, or leave empty. Other `+` prefixes become `00` |
| Prefisso linea (optional) | a prefix your PBX needs to get an outside line, e.g. `0` |

Click **Prova telefono** to test. "Accesso negato" means wrong credentials; "non raggiungibile" means wrong IP or the phone does not accept HTTP/HTTPS.

## 3. Connect Google Contacts (once, about 10 minutes)

1. Go to https://console.cloud.google.com and create a project, e.g. "SimpleDeskDial".
2. **APIs & Services → Library**: find **People API** and click **Enable**.
3. **APIs & Services → OAuth consent screen** (or "Google Auth Platform"):
   - user type **External**, app name "SimpleDeskDial", your email;
   - under **Test users** add your Gmail address.
4. **Credentials → Create credentials → OAuth client ID**, type **Desktop app**, then download the JSON.
5. Rename it to `client_secret.json` and put it in `%APPDATA%\SimpleDeskDial\`. The **Apri cartella** button in Settings opens that folder.
6. In the app press **Aggiorna contatti** (or F5). A browser opens: sign in and allow read-only access to your contacts. Google will show an "unverified app" warning; that is expected, because the app is your own. Click **Advanced → Go to SimpleDeskDial**.

Contacts are cached locally, so search works offline. Press F5 after adding contacts in Google.

While the OAuth app is in "Testing" mode Google may ask you to sign in again every 7 days. To avoid that, click **Publish app** on the consent screen. For personal use with only the contacts scope no verification is needed.

The app talks only to your phone and to Google. Your Google client secret, token, contacts and settings stay on your PC.

## Usage

| Key | Action |
|---|---|
| Type in the box | filter by name, company or digits of the number |
| Enter | call the first result, or the number you typed |
| ↓ | move into the list to pick a contact |
| Double-click | call the contact |
| Esc | clear the search |
| Ctrl+F | back to the search box |
| Ctrl+V | paste a number copied from a website or an email: the app keeps only the number (drops "Tel.", dashes, "(0)" and so on) |
| F2 | show or hide the keypad (with a Paste button) |
| F5 | refresh Google Contacts |
| Hang up | end the call on the phone |

Above the buttons the app always shows who you are about to call and the exact number the phone will dial.
The app speaks English and Italian: by default it follows the Windows language, and you can change it in **Settings → Language**. The light or dark theme follows Windows.

## Files

Everything is in `%APPDATA%\SimpleDeskDial\`: `config.json`, `client_secret.json`, `google_token.json` and `contatti_cache.json`.

## License

Released under the [Mozilla Public License 2.0](LICENSE).
You may use it, modify it and include it in closed-source projects, but changes to SimpleDeskDial's own files must be shared under the same license.

Snom is a trademark of Snom Technology GmbH. This project is independent and not affiliated with or endorsed by Snom.

# SimpleDeskDial

[English](README.md) · **Italiano**

App Windows per chiamare dal PC con il telefono IP della scrivania, usando la rubrica dei contatti Google.
Scrivi un nome, un'azienda o un numero e premi Invio (o fai doppio clic): il telefono compone in vivavoce, e tu alzi la cornetta.

<p>
  <img src="docs/it-rubrica.png" alt="Rubrica con i contatti Google" width="45%">
  <img src="docs/it-ricerca.png" alt="Ricerca di un contatto con il tastierino aperto" width="53%">
</p>
<sub>Screenshot con contatti di esempio.</sub>

**Telefoni supportati:** Snom, tramite il comando HTTP `command.htm`. Testata sullo Snom 710 con FreePBX; gli altri modelli Snom con la stessa interfaccia dovrebbero funzionare, ma non sono stati provati.

## 1. Installare

**Il modo più semplice:** scarica `SimpleDeskDial.exe` dalla pagina [Releases](https://github.com/cactus-ale/SimpleDeskDial/releases) e avvialo. Non serve installare nulla. Windows SmartScreen potrebbe avvisare che l'app non è firmata: clicca **Ulteriori informazioni → Esegui comunque**.

**Oppure compila da sorgente:**

1. Installa Python 3.10 o successivo da python.org, spuntando **Add python.exe to PATH**.
2. Fai doppio clic su `build.bat`.
3. L'eseguibile si trova in `dist\SimpleDeskDial.exe`. Puoi copiarlo dove vuoi e aggiungere un collegamento al menu Start o alla barra.

Se vuoi solo provarla senza compilare: `pip install -r requirements.txt` e poi `python simpledeskdial.py`.

## 2. Impostare il telefono

Al primo avvio si apre **Impostazioni**:

- **Indirizzo IP**: per esempio `192.168.1.50`.
- **Utente web / Password web**: quelli dell'interfaccia web del telefono. La password viene salvata nel Gestore credenziali di Windows, non in chiaro.
- **Identità in uscita** (facoltativo): serve se il telefono ha più account SIP, per esempio `201@192.168.1.10`. Se lo lasci vuoto, il telefono usa l'identità predefinita.
- **Prefisso da togliere**: `+39`. I numeri italiani della rubrica arrivano al centralino senza prefisso, gli altri `+` diventano `00`.
- **Prefisso linea**: solo se FreePBX richiede uno `0` per uscire.

Premi **Prova telefono**. Se compare "accesso negato", controlla le credenziali. Se compare "non raggiungibile", controlla l'IP o se il telefono accetta HTTP/HTTPS.

## 3. Collegare i contatti Google (una volta sola, circa 10 minuti)

1. Vai su https://console.cloud.google.com e crea un progetto, per esempio "SimpleDeskDial".
2. Apri **API e servizi → Libreria**, cerca **People API** e premi **Abilita**.
3. Apri **API e servizi → Schermata consenso OAuth** (oppure "Google Auth Platform"):
   - tipo **Esterno**, nome app "SimpleDeskDial", inserisci la tua email;
   - in **Utenti di test** aggiungi il tuo indirizzo Gmail.
4. Apri **Credenziali → Crea credenziali → ID client OAuth**, scegli il tipo **App desktop** e premi **Crea**. Poi scarica il JSON.
5. Rinomina il file in `client_secret.json` e copialo in `%APPDATA%\SimpleDeskDial\`. Il pulsante **Apri cartella** nelle Impostazioni ti porta direttamente lì.
6. Nell'app premi **Aggiorna contatti** (o F5). Si apre il browser: accedi e concedi l'accesso in sola lettura ai contatti. Google mostrerà l'avviso "app non verificata": è normale, perché l'app è tua. Clicca **Avanzate → Vai a SimpleDeskDial**.

I contatti vengono salvati in locale, così l'app funziona anche offline. Premi F5 quando aggiungi nuovi contatti su Google.

Nota: finché l'app OAuth resta in modalità "Test", Google può chiederti di riaccedere ogni 7 giorni. Per evitarlo, nella schermata di consenso premi **Pubblica app**. Per l'uso personale con il solo scope dei contatti non serve la verifica.

## Uso

| Tasto | Azione |
|---|---|
| Scrivi nel campo | filtra per nome, azienda o cifre del numero |
| Invio | chiama il primo risultato, oppure il numero digitato |
| ↓ | entra nella lista per scegliere un contatto |
| Doppio clic | chiama il contatto |
| Esc | svuota la ricerca |
| Ctrl+F | torna alla ricerca |
| Ctrl+V | incolla un numero copiato da un sito o da una email: l'app tiene solo il numero (toglie "Tel.", trattini, "(0)" ecc.) |
| F2 | mostra o nasconde il tastierino numerico (con il pulsante Incolla) |
| F5 | aggiorna i contatti Google |
| Riaggancia | chiude la chiamata sul telefono |

Sotto i pulsanti l'app mostra sempre chi stai per chiamare e il numero esatto che comporrà il telefono.
L'app è in italiano e in inglese: di base segue la lingua di Windows, e puoi cambiarla in **Impostazioni → Lingua**. Il tema chiaro o scuro segue quello di Windows.

## File

Tutto si trova in `%APPDATA%\SimpleDeskDial\`: `config.json`, `client_secret.json`, `google_token.json` e `contatti_cache.json`.

## Licenza

Distribuito con licenza [Mozilla Public License 2.0](LICENSE).
Puoi usarlo, modificarlo e includerlo anche in progetti chiusi. Le modifiche ai file di SimpleDeskDial vanno però ridistribuite con la stessa licenza.

Snom è un marchio di Snom Technology GmbH. Questo progetto è indipendente e non è affiliato né approvato da Snom.

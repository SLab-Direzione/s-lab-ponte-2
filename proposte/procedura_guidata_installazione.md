# Procedura guidata — da eseguire personalmente da Sergio, un passo alla volta

Versione 2 (22/12), dopo la revisione indipendente di ChatGPT (GO a
proseguire, NO-GO all'installazione della versione precedente). Corretta
soprattutto nel punto sul perimetro reale della credenziale (vedi
`proposte/automazione_verdetti_host.md`, sezione "Punto 6 corretto").

Questa procedura è pensata per essere seguita da Sergio stesso, davanti al
proprio computer, un passo singolo alla volta. **Nessun passo è obbligato a
continuare al successivo**: ci si può fermare dopo ogni singolo passo senza
alcuna conseguenza negativa — il sistema resta nello stato di oggi (relay
umano) finché non si arriva, volontariamente, in fondo.

Questa sessione (questo fork, questa IA) **non esegue nulla** di quanto
descritto qui: non crea account, non crea token, non li salva, non
installa il workflow, non crea il ruleset, non lo attiva.

**Prima di cominciare**: `tools/inoltro_verdetti_host.py`,
`tools/consuma_stato_fork.py` e `tools/riprendi_dopo_verdetto.py` sono già
scritti e collaudati (33 prove, tutte verdi, con dati sintetici — vedi
`proposte/automazione_verdetti_host.md`). Questa procedura installa solo
l'innesco sull'host e le credenziali/regole che lo rendono sicuro: non c'è
altro codice da scrivere prima di cominciare, salvo le piccole parti
segnate "da completare" nel workflow di esempio.

---

## Passo 1 — Creare un account macchina DEDICATO per l'inoltro (terzo, distinto)

**Perché un account a parte, non il PAT personale di Sergio**: un
fine-grained PAT **non può essere limitato a un singolo ramo** (verificato
sulla documentazione ufficiale GitHub: la creazione di un token sceglie
repository e permesso, mai un ramo). L'unico modo per limitare DAVVERO cosa
può scrivere è una regola di protezione dei rami (passo 5) che tenga FUORI
dalla lista di eccezioni l'identità che esegue l'inoltro. Se quell'identità
fosse Sergio stesso (anche solo "tramite un token"), un'eccezione che
esenta gli amministratori esenterebbe anche lui — e quindi anche il token.
Serve un account macchina separato, che non sia mai amministratore di
nulla.

**(a) Cosa fare.** Creare un nuovo account GitHub personale (es.
`slab-inoltro-verdetti` o simile), con una email dedicata, posseduto da
Sergio ma DISTINTO sia dal suo account principale sia dall'account macchina
già usato per l'autore. Invitarlo come collaboratore del solo repository
fork `SLab-Direzione/s-lab-ponte-2`, con ruolo **Write** (non Admin, non
Maintain).

**(b) Come verificare.** Nella pagina "Collaborators and teams" del fork,
il nuovo account compare con ruolo "Write". Verificare anche che NON
compaia in nessun elenco di amministratori del repository o
dell'organizzazione.

**(c) Come annullare.** Rimuovere il collaboratore dalla stessa pagina;
eliminare l'account GitHub se non serve più. Nessun effetto su altro.

---

## Passo 2 — Creare il token a permesso minimo, su QUEL nuovo account

**(a) Cosa fare.** Da loggato come il nuovo account macchina: Settings →
Developer settings → Fine-grained tokens → "Generate new token".
- Resource owner: `SLab-Direzione`.
- Repository access: "Only select repositories" → solo `s-lab-ponte-2`.
- Permissions → Repository permissions → "Contents": **Read and write**.
  Tutto il resto: "No access".
- Scadenza: la più breve comoda (es. 90 giorni).
- Copiare subito il valore del token.

**(b) Come verificare.** La pagina mostra il token con accesso limitato a
`SLab-Direzione/s-lab-ponte-2` e solo "Contents: Read and write".

**(c) Come annullare.** "Delete" sullo stesso token: nessun danno, non è
ancora usato da nessuna parte.

---

## Passo 3 — Salvare il token e la chiave di firma come segreti sull'HOST

**(a) Cosa fare.** Sul repository **host** (`Slab-Proprietario/s-lab-ponte-2`):
Settings → Secrets and variables → Actions → "New repository secret".
- `INOLTRO_FORK_TOKEN`: il token del passo 2.
- La chiave `REVISORE_FIRMA_CHIAVE` esiste già (usata da `revisore-gemini.yml`):
  il nuovo workflow la rilegge dallo stesso segreto, non ne serve una nuova.

**(b) Come verificare.** `INOLTRO_FORK_TOKEN` compare nell'elenco dei
segreti del repository host, con la data odierna.

**(c) Come annullare.** "Remove" sul segreto: senza di esso il workflow del
passo 4, se già installato, fallirà in modo visibile (non in modo
silenzioso), senza conseguenze.

---

## Passo 4 — Installare il workflow sull'HOST

**(a) Cosa fare.** Creare `.github/workflows/inoltro-verdetti-al-fork.yml`
sull'host con il contenuto di esempio in
`proposte/automazione_verdetti_host.md` (completando l'estrazione di
`PR_NUMBER`/testa dall'evento `workflow_run`, riusando la stessa logica già
presente in `revisore-gemini.yml`). La logica vera (verifica HMAC,
scrittura CAS) è già scritta e collaudata in `tools/inoltro_verdetti_host.py`
nel fork: il workflow la scarica e la richiama, non la riscrive.

**(b) Come verificare.** Scheda "Actions" dell'host: compare
"inoltro-verdetti-al-fork", non ancora eseguito.

**(c) Come annullare.** Rimuovere il file (un commit) o disattivare il
workflow da "Actions" → "..." → "Disable workflow".

---

## Passo 5 — Creare il ruleset sul FORK che limita DAVVERO l'account macchina di inoltro

Questo è il passo che rende reale la restrizione (il token da solo, per
quanto a permesso minimo sui "Contents", può scrivere su qualunque ramo:
vedi la spiegazione in cima a questo documento).

**(a) Cosa fare.** Sul repository **fork** (`SLab-Direzione/s-lab-ponte-2`):
Settings → Rules → Rulesets → "New branch ruleset".
- Nome: es. "protezione-rami-da-inoltro".
- Enforcement status: Active.
- Target branches: Include `~ALL` (tutti i rami), poi aggiungere
  un'esclusione (Exclude) per `stato-verdetti-host`.
- Branch rules da attivare: "Restrict creations", "Restrict updates".
- Bypass list: aggiungere il ruolo "Repository admin" (così Sergio e
  l'account macchina dell'autore, se amministratori, continuano a
  lavorare come oggi). **Non aggiungere l'account macchina di inoltro
  creato al passo 1**: deve restare fuori da questa lista.

**(b) Come verificare.** Da un terminale (o chiedendo a questa sessione di
verificarlo in sola lettura sul fork, che già vi ha accesso): un tentativo
di push sul ramo `main` o su un ramo `claude/*` usando il token
dell'account di inoltro deve essere RESPINTO da GitHub con un errore di
regola violata; lo stesso tentativo su `stato-verdetti-host` deve
riuscire.

**(c) Come annullare.** Disattivare il ruleset (Enforcement status:
Disabled) o cancellarlo dalla stessa pagina. Nessun effetto sui rami
stessi, solo sulla regola che li protegge.

---

## Passo 6 — UNA prova, con un verdetto reale o simulato

**(a) Cosa fare.** Aspettare un verdetto vero di `revisore-gemini` sulla
prossima PR, oppure far girare manualmente "inoltro-verdetti-al-fork" da
"Actions" → "Run workflow" per una prova controllata.

**(b) Come verificare.**
   1. L'esecuzione di "inoltro-verdetti-al-fork" si conclude in verde.
   2. Sul fork, ramo `stato-verdetti-host`: compare una nuova riga in
      `verdetti_inoltrati.jsonl`. Si può verificare l'integrità della
      catena con `python3 -I tools/slab_registro.py verifica <file>` (lo
      stesso comando usato dalle prove).

**(c) Come annullare.** Nessuna conseguenza irreversibile: si corregge il
workflow e si riprova, o si disattiva (passo 4c) tornando al solo relay
umano, che continua a funzionare indipendentemente da tutto questo.

---

## Passo 7 — SEPARATO e dichiaratamente OPZIONALE: attivare `tools/consuma_stato_fork.py`

Non fa parte dell'installazione sopra. `tools/consuma_stato_fork.py` è già
scritto e collaudato (6 prove verdi), pronto a leggere da solo il ramo di
stato e riprendere il lavoro — ma non è mai stato attivato da questa
sessione, né lo sarà senza una decisione esplicita.

**Un punto da valutare prima di dire di sì**: così com'è,
`tools/consuma_stato_fork.py` applica correzioni al livello di fiducia
"dichiarato" (lo stesso del relay umano di oggi), perché il ramo di stato
porta un riassunto strutturato del verdetto, non il commento HMAC originale
per intero. Volendo una ri-verifica crittografica anche a questo livello,
servirebbe un'estensione separata (inoltrare anche il testo grezzo) e
decidere chi, in quel caso, fornirebbe la chiave di firma al consumatore —
MAI questa sessione, per non ampliarne i permessi.

**(a) Cosa fare, se e quando si decide di sì.** Comunicarlo esplicitamente
in un nuovo incarico, specificando la frequenza del controllo e la
decisione sul punto sopra.

**(b) Come verificare.** La nuova attività pianificata comparirebbe
nell'elenco delle attività pianificate della sessione/ambiente che la
crea.

**(c) Come annullare.** Cancellare l'attività pianificata: nessun effetto
sul resto (workflow sull'host, token, ruleset, relay umano restano
invariati).

# Procedura guidata — da eseguire personalmente da Sergio, un passo alla volta

Questa procedura è pensata per essere seguita da Sergio stesso, davanti al
proprio computer, un passo singolo alla volta. **Nessun passo è obbligato a
continuare al successivo**: ci si può fermare dopo ogni singolo passo senza
alcuna conseguenza negativa — il sistema resta nello stato di oggi (relay
umano) finché non si arriva, volontariamente, in fondo.

Questa sessione (questo fork, questa IA) **non esegue nulla** di quanto
descritto qui: non crea il token, non lo salva, non installa il workflow,
non lo attiva. È Sergio, sull'host (`Slab-Proprietario/s-lab-ponte-2`), con
il proprio account e le proprie credenziali.

**Prima di cominciare**: leggere anche `proposte/verifica_componenti_esistenti.md`
(la revisione indipendente di ChatGPT dovrebbe correggere, prima
dell'installazione, almeno i due punti lì segnalati come reali: l'autenticazione
del verdetto con il marcatore HMAC già esistente, e il passaggio da "file
sovrascritto" ad append-only per lo stato sul fork). Questa procedura
installa la bozza così com'è solo a scopo di una PRIMA prova controllata;
per un uso permanente, installare la versione corretta dopo la revisione.

---

## Passo 1 — Creare il token a permesso minimo (fine-grained PAT)

**(a) Cosa fare.** Su github.com, da loggato come Sergio: Settings (del
proprio account, non del repository) → Developer settings → Personal
access tokens → Fine-grained tokens → "Generate new token". Impostare:
- Resource owner: `SLab-Direzione` (il fork, NON `Slab-Proprietario`).
- Repository access: "Only select repositories" → selezionare solo
  `s-lab-ponte-2`.
- Permissions → Repository permissions → "Contents": **Read and write**.
  Tutti gli altri permessi: "No access" (lasciarli al valore predefinito,
  non toccarli).
- Scadenza: la più breve che si ritiene comoda (es. 90 giorni), non "no
  expiration".
- Generare e **copiare subito il valore del token** (non sarà più
  visibile dopo aver lasciato la pagina).

**(b) Come verificare che sia andato bene.** Nella pagina "Fine-grained
tokens" deve comparire il nuovo token, con "Repository access" che elenca
**solo** `SLab-Direzione/s-lab-ponte-2` e "Contents: Read and write" fra i
permessi mostrati, nessun altro permesso con accesso diverso da "No
access".

**(c) Come annullare.** Se qualcosa non torna (es. ci si accorge di aver
selezionato il repository sbagliato, o troppi permessi): tornare sulla
stessa pagina e cliccare "Delete" sul token appena creato. Nessun danno:
il token non è stato ancora usato da nessuna parte.

---

## Passo 2 — Salvare il token come segreto sul repository HOST

**(a) Cosa fare.** Sul repository **host**, `Slab-Proprietario/s-lab-ponte-2`
(non sul fork): Settings del repository → Secrets and variables → Actions →
"New repository secret". Nome: `INOLTRO_FORK_TOKEN`. Valore: il token
copiato al passo 1. Salvare.

**(b) Come verificare.** Nella lista dei secret del repository deve
comparire `INOLTRO_FORK_TOKEN`, con la data odierna come "Updated". GitHub
non mostra mai più il valore: è normale e atteso.

**(c) Come annullare.** Dalla stessa pagina, "Remove" sul secret appena
creato. Questo non intacca nulla: finché non esiste un workflow che lo usa
(passo 3), il secret salvato da solo non fa nulla.

---

## Passo 3 — Installare il workflow sull'HOST

**(a) Cosa fare.** Sempre sul repository host: creare il file
`.github/workflows/inoltro-verdetti-al-fork.yml` con il contenuto della
bozza in `proposte/automazione_verdetti_host.md` (dopo averla fatta
correggere nei punti indicati dalla revisione di ChatGPT — in particolare
l'estrazione autenticata del verdetto e l'append-only sul fork). Può essere
fatto direttamente sul sito (Add file → Create new file) o da terminale con
un normale commit su quel repository, con le proprie credenziali.

**(b) Come verificare.** Andare sulla scheda "Actions" del repository host:
deve comparire un nuovo workflow elencato, "inoltro-verdetti-al-fork", nello
stato "non ancora eseguito" (nessuna esecuzione finché non arriva un
verdetto nuovo di `revisore-gemini`).

**(c) Come annullare.** Cancellare il file appena aggiunto (un commit che lo
rimuove) oppure disattivare il workflow dalla scheda Actions ("..." → "Disable
workflow"): resta installato ma non si attiva più. Nessun effetto su
`revisore-gemini` né su alcun'altra parte del repository.

---

## Passo 4 — UNA prova, con un verdetto reale o simulato

**(a) Cosa fare.** Aspettare che `revisore-gemini` pubblichi un verdetto
vero sulla prossima PR (oppure, per non aspettare, far girare manualmente
il nuovo workflow da "Actions" → "inoltro-verdetti-al-fork" → "Run workflow",
se lo si è scritto in modo da permetterlo anche manualmente per una singola
prova controllata).

**(b) Come verificare che sia andato bene.** Due controlli, nell'ordine:
   1. Sulla scheda "Actions" dell'host, l'esecuzione di
      "inoltro-verdetti-al-fork" deve concludersi in verde (nessun errore).
   2. Sul **fork** (`SLab-Direzione/s-lab-ponte-2`), ramo
      `stato-verdetti-host`: deve comparire (o essere aggiornato) il file
      di stato, con il verdetto appena pubblicato (PR, esito, riferimento
      alla testa/commit). Questa sessione può leggerlo liberamente, senza
      bisogno di permessi nuovi, perché è già nel fork.

**(c) Come annullare.** Se il file di stato non è quello atteso, o
l'esecuzione fallisce: nessuna conseguenza irreversibile. Si può correggere
il workflow (passo 3) e riprovare, oppure disattivarlo di nuovo (passo 3c)
e tornare al solo relay umano, che continua a funzionare indipendentemente
da tutto questo.

---

## Passo 5 — SEPARATO e dichiaratamente OPZIONALE: attività pianificata lato fork

Questo passo **non fa parte** dell'installazione sopra e **va deciso a
parte**, anche molto più avanti nel tempo o mai. Serve solo se si vuole che
anche il lato di questa sessione diventi automatico (non solo "pronto,
quando qualcuno guarda il fork"): un'attività pianificata che controlli
periodicamente il ramo `stato-verdetti-host` per nuovi verdetti e, se ce
n'è uno non ancora elaborato, lanci `tools/riprendi_dopo_verdetto.py` da
solo.

**(a) Cosa fare, se e quando si decide di sì.** Comunicarlo esplicitamente
in un nuovo incarico a questa sessione (o alla sessione che in quel momento
segue S-LAB), specificando la frequenza desiderata del controllo. Questa
sessione non la crea mai di propria iniziativa.

**(b) Come verificare.** La nuova attività pianificata comparirebbe
nell'elenco delle attività pianificate della sessione/ambiente che la
crea, con la frequenza dichiarata.

**(c) Come annullare.** Cancellare l'attività pianificata dalla stessa
lista: nessun effetto sul resto (workflow sull'host, token, relay umano
restano tutti invariati e continuano a funzionare come prima).

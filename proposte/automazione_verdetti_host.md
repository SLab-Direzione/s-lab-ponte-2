# PROPOSTA CONSOLIDATA — da valutare e installare da Sergio stesso, non eseguita da questa sessione

Versione 2 (22/12), dopo la revisione indipendente di ChatGPT sulla prima
bozza: **GO a proseguire lo sviluppo, NO-GO all'installazione della bozza
di allora così com'era**. Questa versione non è più una bozza YAML con
parti lasciate "DA-ESTRARRE": è codice Python **vero, riusato dai moduli
già maturi del progetto, e collaudato con dati sintetici e repository git
locali** (nessuna rete reale, nessuna credenziale reale). Nessun file è
stato installato sull'host; nessuna credenziale è stata creata, richiesta o
vista da questa sessione; nessuna attività pianificata è stata creata.

## Cosa è cambiato dalla prima versione (punto per punto, come richiesto dalla revisione)

| # | Lacuna segnalata il 22/12 | Come è stata chiusa ora |
|---|---|---|
| 1 | Marcatore/firma HMAC lasciato "DA-ESTRARRE" | `tools/inoltro_verdetti_host.py` chiama **direttamente** `tools/revisore_esterno.commenti_autentici` (stessa funzione, stessa firma HMAC, stesso controllo "nessun testo accodato dopo il marcatore"): nessuna reimplementazione. |
| 2 | STOP assente | `tools/slab_stop.py` **portato invariato** da `/home/claude/s-lab-prova`; `tools/riprendi_dopo_verdetto.py` lo controlla PRIMA di qualunque azione, nemmeno la registrazione. |
| 3 | Nessuna quota esplicita | `tools/slab_budget.py` **portato invariato**; un tetto autonomo (finestre ora/giorno/settimana), indipendente dal `MAX_REVISIONI` di Gemini, consumato solo quando si applica davvero una correzione. |
| 4 | Verifica di autenticità solo abbozzata | Vedi punto 1: ora reale, con firma HMAC verificata **e** repo/PR/testa/base controllati esattamente (mai "assomiglia"). |
| 5 | Stato sovrascritto, nessun CAS | `tools/inoltro_verdetti_host.py` usa un registro **append-only a catena SHA-256** (`tools/slab_registro.py`, portato invariato) **e** lo stesso principio compare-and-swap via ref git di `tools/slab_prenotazione.py` (portato invariato): fetch della punta, commit con quel genitore esatto, push che fallisce da solo in caso di concorrenza, nuovo tentativo (mai una scrittura forzata, mai un verdetto perso). **Collaudato con 6 scritture realmente concorrenti** (thread paralleli veri, non solo sequenziali) sullo stesso repository bare: tutti e 6 i verdetti sono arrivati, nessuno perso, catena integra (`prove/test_inoltro_verdetti_host.py::test_06_scritture_concorrenti_non_perdono_nessun_verdetto`). |
| 6 | Perimetro della credenziale assunto più ristretto di quanto sia | Corretto sotto: un fine-grained PAT **non si può limitare a un singolo ramo** (verificato sulla documentazione ufficiale GitHub). La procedura ora usa un **account macchina dedicato** + una regola di protezione dei rami (ruleset) sul fork, non l'assunzione che il token da solo basti. |
| 7 | Nessuna prova di interruzione a metà | `prove/test_riprendi_dopo_verdetto.py::test_18_interruzione_fra_commit_e_marcatore_...`: simula un processo interrotto DOPO il commit ma PRIMA della registrazione finale; la ripresa non rifà il commit né duplica la voce di registro. Idem per la rielaborazione ripetuta per errore della STESSA commessa (`test_19_...`, 3 esecuzioni identiche, un solo commit). |
| 8 | Nessuna continuità automatica lato autore | `tools/consuma_stato_fork.py`: **pronto, collaudato, MAI attivato** (nessuna attività pianificata creata). Legge il ramo di stato del fork (già leggibile/scrivibile da questa sessione, nessun permesso nuovo) e richiama `tools/riprendi_dopo_verdetto.py` per ogni voce nuova. |
| 9 | Nessuna prova permanente anti-recidiva per le lacune sopra | 33 prove nuove/riscritte, tutte verdi: vedi `prove/test_riprendi_dopo_verdetto.py` (19), `prove/test_inoltro_verdetti_host.py` (8), `prove/test_consuma_stato_fork.py` (6). |

## Architettura (tre pezzi, tre fiducie diverse, mai confuse)

```
HOST (Slab-Proprietario/s-lab-ponte-2)         FORK (SLab-Direzione/s-lab-ponte-2)
┌─────────────────────────────┐                ┌──────────────────────────────────┐
│ revisore-gemini.yml          │                │ ramo "stato-verdetti-host"        │
│  pubblica il commento        │                │  verdetti_inoltrati.jsonl          │
│  (gia' esistente, invariato) │                │  (catena SHA-256, append-only,    │
│           │                  │                │   scritto in CAS da inoltro_*)    │
│           v                  │                │           │                       │
│ inoltro-verdetti-al-fork.yml │  push (token    │           v                       │
│  (NUOVO, da installare)      │  a permesso     │ consuma_stato_fork.py             │
│  chiama, come comando Python │  minimo, mai    │  (NUOVO, pronto, NON attivato)    │
│  non come bash inline:       │  visto da       │  legge il ramo, richiama          │
│  tools/inoltro_verdetti_host │  questa         │  tools/riprendi_dopo_verdetto.py  │
│  .py (verifica HMAC vera,    │  sessione) ───> │  (STOP, quota, idempotenza,       │
│  poi scrittura CAS)          │                │   marcatore per-identificativo)   │
└─────────────────────────────┘                └──────────────────────────────────┘
```

Questa sessione **non ha mai accesso all'host**: legge e scrive solo sul
fork, come sempre. Il workflow sull'host è installato ed eseguito con le
credenziali di Sergio, mai di questa sessione.

## Il workflow da installare sull'host (ora un passo thin, la logica è in Python testato)

```yaml
# PROPOSTA — NON INSTALLATO. Da mettere in .github/workflows/ dell'HOST
# (Slab-Proprietario/s-lab-ponte-2), installato da Sergio. La logica vera è
# in tools/inoltro_verdetti_host.py (già nel fork, letta qui in sola lettura
# da main, come fa gia' revisore-gemini.yml per i propri script).
name: inoltro-verdetti-al-fork
on:
  workflow_run:
    workflows: [revisore-gemini]
    types: [completed]
permissions:
  contents: read
  actions: read
concurrency:
  group: inoltro-verdetti-al-fork
  cancel-in-progress: false
jobs:
  inoltro:
    if: github.event.workflow_run.conclusion == 'success'
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Leggi lo script di inoltro dal FORK (sola lettura, codice pubblico e rivedibile)
        run: |
          set -euo pipefail
          curl -fsSL -o inoltro_verdetti_host.py \
            "https://raw.githubusercontent.com/SLab-Direzione/s-lab-ponte-2/main/tools/inoltro_verdetti_host.py"
          curl -fsSL -o revisore_esterno.py \
            "https://raw.githubusercontent.com/SLab-Direzione/s-lab-ponte-2/main/tools/revisore_esterno.py"
          curl -fsSL -o slab_registro.py \
            "https://raw.githubusercontent.com/SLab-Direzione/s-lab-ponte-2/main/tools/slab_registro.py"
      - name: Leggi (sola lettura) i commenti della PR e la chiave di firma
        env:
          GH_TOKEN: ${{ github.token }}
          REPO: ${{ github.repository }}
        run: |
          set -euo pipefail
          # Numero PR e testa: dallo stesso evento workflow_run (vedi revisore-gemini.yml
          # per come recupera gia' questi dati in modo analogo).
          gh api "repos/${REPO}/issues/${PR_NUMBER}/comments" > commenti.json
          printf '%s' "${{ secrets.REVISORE_FIRMA_CHIAVE }}" > chiave_firma.txt
      - name: Inoltra (verifica HMAC vera, poi scrittura CAS sul fork)
        env:
          TOKEN_FORK: ${{ secrets.INOLTRO_FORK_TOKEN }}
        run: |
          set -euo pipefail
          printf '%s' "$TOKEN_FORK" > token_fork.txt
          python3 -I inoltro_verdetti_host.py \
            --commenti-file commenti.json --repo "${REPO}" --pr "${PR_NUMBER}" \
            --chiave-firma-file chiave_firma.txt \
            --repo-fork "https://github.com/SLab-Direzione/s-lab-ponte-2" \
            --ramo-stato stato-verdetti-host --token-file token_fork.txt
          shred -u chiave_firma.txt token_fork.txt 2>/dev/null || rm -f chiave_firma.txt token_fork.txt
```

Questo workflow è volutamente un guscio sottile: la logica che decide,
verifica e scrive sta tutta in `tools/inoltro_verdetti_host.py`, già
collaudato. Resta da completare solo l'estrazione di `PR_NUMBER`/testa
dall'evento `workflow_run` (la stessa logica già presente in
`revisore-gemini.yml`, da riusare identica, non reinventare).

## Punto 6 corretto: il perimetro reale di un fine-grained PAT

**Non dare per scontato che un fine-grained PAT sia limitato a un singolo
ramo: non lo è.** Verificato sulla documentazione ufficiale GitHub
([gestione dei PAT](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens),
[permessi richiesti](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens)):
la creazione di un fine-grained PAT permette di scegliere **repository**
(non rami) e un livello di permesso per "Contents" (lettura o
lettura+scrittura); non esiste alcun selettore di ramo. Un PAT con
"Contents: write" su un repository può scrivere su **qualsiasi ramo** di
quel repository, `main` incluso, a meno che non esistano regole che lo
impediscano.

Le regole che possono restringere questo sono i **ruleset** (protezione
dei rami): una regola "Restrict updates" su un pattern di rami (es.
`main`, `claude/**`) impedisce il push diretto a chi non è nella lista di
**bypass** della regola. Ma la lista di bypass è per **attore** (ruolo,
team, GitHub App), non per **credenziale**: se il PAT di inoltro fosse
creato sull'account personale di Sergio, le sue azioni risulterebbero
comunque "di Sergio" agli occhi del ruleset — se Sergio ha un bypass come
amministratore del repository, **lo avrebbe anche il token**, vanificando
la restrizione.

**Correzione concreta**: il token di inoltro non va creato sull'account
personale di Sergio. Va usato un **account macchina dedicato e separato**
(coerente con la convenzione già in uso in questo progetto: l'autore ha un
"utente GitHub macchina dedicato, non l'identità del proprietario" — qui
serve un TERZO account macchina, distinto sia da quello del proprietario
sia da quello dell'autore, per la sola funzione di inoltro). Con questo:

1. Un ruleset sul **fork** (SLab-Direzione/s-lab-ponte-2) che include
   "Restrict updates" (e "Restrict creations") sul pattern `**` (tutti i
   rami) TRANNE `stato-verdetti-host` (i ruleset supportano pattern di
   esclusione oltre che di inclusione: verificarlo nell'editor del
   ruleset al momento di crearlo).
2. Nella lista di bypass: il ruolo "Repository admin" (così Sergio e
   l'autore macchina, se amministratori, restano liberi di lavorare come
   oggi) — **senza includere l'account macchina dell'inoltro**, che resta
   un collaboratore con permesso di scrittura ma SENZA bypass.
3. Risultato: l'account macchina dell'inoltro può scrivere SOLO su
   `stato-verdetti-host` (o su un ramo nuovo, bloccato anch'esso dalla
   regola "Restrict creations"); ogni tentativo su un altro ramo è
   respinto da GitHub stesso, indipendentemente da cosa il codice del
   workflow proverebbe a fare.

Questo è descritto in dettaglio, passo per passo, in
`proposte/procedura_guidata_installazione.md`.

## Cosa resta da decidere SOLO da Sergio (invariato dalla prima versione)

1. Installare il workflow sull'host (questa sessione non ha e non deve
   avere scrittura lì).
2. Creare l'account macchina dedicato e il suo token, e salvarlo come
   segreto sull'host — mai generato o visto da questa sessione.
3. Creare il ruleset sul fork che limita davvero quell'account (anche
   questo: un'azione di amministrazione del repository, non di questa
   sessione).
4. Decidere se e quando attivare `tools/consuma_stato_fork.py` con
   un'attività pianificata (pronto, mai creato da questa sessione).

## File di questa proposta

- `tools/inoltro_verdetti_host.py` — logica di inoltro (host), collaudata.
- `tools/consuma_stato_fork.py` — consumo automatico (fork), pronto, non attivato.
- `tools/riprendi_dopo_verdetto.py` — rinforzato con STOP/quota/HMAC/idempotenza.
- `tools/slab_stop.py`, `tools/slab_budget.py`, `tools/slab_registro.py`,
  `tools/slab_prenotazione.py` — portati invariati da `/home/claude/s-lab-prova`.
- `prove/test_inoltro_verdetti_host.py`, `prove/test_consuma_stato_fork.py`,
  `prove/test_riprendi_dopo_verdetto.py` — 33 prove, tutte verdi.

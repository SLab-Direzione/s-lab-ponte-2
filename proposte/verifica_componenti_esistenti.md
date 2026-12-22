# Verifica indipendente: riuso dei componenti esistenti, STOP, quote, sicurezza, tracciabilità

Documento di analisi, non di azione: nessuna modifica è stata applicata né a
`tools/riprendi_dopo_verdetto.py` né alla bozza di workflow in
`proposte/automazione_verdetti_host.md`. Scritto per la revisione
indipendente di ChatGPT, senza addolcimenti.

Componenti di riferimento letti (sola lettura, nessuna modifica) dal
repository `/home/claude/s-lab-prova`, ramo `claude/70-consolidamento-ondata-due`
(il più completo e recente fra quelli che contengono tutti i moduli citati):
`tools/slab_stop.py`, `tools/slab_budget.py`, `tools/slab_coordinatore.py`,
`tools/slab_broker.py`, `tools/slab_prenotazione.py`, `tools/slab_registro.py`,
`tools/slab_custode_registro.py`. Nota: nel ramo attualmente in uso di
`s-lab-prova` (`claude/64-...`) questi file non sono tutti presenti nella
stessa cartella `tools/`: esistono maturi su altri rami dello stesso
repository (il progetto ha una storia con molte linee di lavoro parallele).

## 1. Riutilizzo dei componenti esistenti — **parzialmente, con lacune reali**

- **Marcatore/HMAC già in `tools/revisore_esterno.py` (questo stesso repo
  ponte)**: **non è riusato**, solo menzionato. La bozza YAML lascia
  esplicitamente `DA-ESTRARRE` al posto dell'estrazione autenticata del
  verdetto, con una nota che rimanda alla logica di `commenti_autentici`/
  `firma_di` già esistente — ma non la richiama né la reimplementa. Questo
  è dichiarato nel documento stesso come bozza concettuale incompleta, ma
  va detto senza giri di parole: così com'è, il workflow proposto
  **non verifica l'autenticità del commento che inoltra**. Prima di
  qualunque installazione andrebbe portata dentro, non lasciata come nota a
  margine.
- **`fcntl.flock`/idempotenza di `slab_budget.py`**: `slab_budget.py` usa
  davvero un lock di file (`fcntl.flock(lk, fcntl.LOCK_EX)`) più una chiave
  di intento per non contare due volte lo stesso tentativo. **Il nuovo
  `tools/riprendi_dopo_verdetto.py` non usa alcun lock**: l'append a
  `memoria/verdetti_relayed.jsonl` è un semplice `open(..., "a")` senza
  `fcntl.flock`. Per un comando pensato per essere lanciato a mano da
  Sergio, uno alla volta, il rischio pratico è basso oggi; ma è una lacuna
  reale rispetto allo standard già maturo nel progetto, e questo stesso
  ambiente ospita di fatto moltissime sessioni/worktree paralleli (decine
  visti durante questa verifica): se in futuro più sessioni elaborassero
  relay per lo stesso repository ponte, due scritture concorrenti sullo
  stesso file JSONL potrebbero intrecciarsi senza che nulla se ne accorga.
- **Catena hash append-only di `slab_registro.py`**: anche questo modulo
  maturo, in realtà, **non usa un lock di sistema operativo** (nessun
  `fcntl` al suo interno): si affida solo alla verifica della catena
  SHA-256 PRIMA di ogni aggiunta, che rileva un'alterazione o un
  inserimento concorrente rotto *dopo* il fatto, non lo previene. Il
  registro del nuovo comando (`memoria/verdetti_relayed.jsonl`) è più debole
  ancora: non ha nessuna catena di impronte, quindi una riga alterata o
  persa non verrebbe nemmeno rilevata in un secondo momento. **Raccomandazione
  onesta**: se questo registro deve diventare permanente (non solo di
  servizio per il collaudo di oggi), andrebbe fatto evolvere verso lo
  stesso schema a catena di `slab_registro.py` invece di restare un JSONL
  semplice.
- **Marcatore idempotente di `slab_custode_registro.py`** (un file separato
  che attesta "già registrato", per non duplicare mai una scrittura): il
  nuovo comando ha un equivalente concettuale ma più debole — il controllo
  `gia_risolto()` rilegge il contenuto del file sorgente invece di un
  marcatore dedicato. Funziona per il singolo difetto catalogato oggi, ma
  non generalizza: con più voci nel catalogo servirebbe un marcatore per
  identificativo, come fa `slab_custode_registro.py` con
  `registrato_<id>.json`.
- **Compare-and-swap via ref git di `slab_prenotazione.py`** (fetch della
  punta attuale, nuovo commit con quel genitore esatto, push che git/GitHub
  respingono da soli se qualcuno ha already spostato la punta): **non è
  usato da nessuna parte**, né nel comando nuovo né — soprattutto — nella
  bozza di workflow per il ramo di stato sul fork. Vedi punto 5: è
  esattamente il pattern che manca lì dove servirebbe di più.

**In sintesi**: alcuni pattern maturi del progetto principale sono citati o
imitati in modo approssimativo, ma i due più rilevanti per la sicurezza di
questo specifico scenario — l'autenticazione HMAC del verdetto e il
compare-and-swap sul ref di stato — **non sono stati effettivamente
riusati**, solo nominati.

## 2. STOP — **assente oggi in questo repository ponte, lacuna dichiarata**

Non esiste, oggi, alcun concetto di STOP in `s-lab-ponte-2` (né nel fork né,
per quanto leggibile, nell'host): non in `tools/revisore_esterno.py`, non
nel nuovo `tools/riprendi_dopo_verdetto.py`, non nella bozza di workflow.
Se fosse attivo un arresto equivalente a quello del progetto principale
(`tools/slab_stop.py`, "nel dubbio, fermo"), **nessuno dei componenti qui
lo rispetterebbe**, perché nessuno lo controlla: non è un caso limite
gestito e scartato consapevolmente, è una lacuna strutturale non ancora
affrontata in questo repository. Non va dato per scontato che "tanto non
serve perché è tutto manuale": il comando nuovo esegue commit e push veri;
un'automazione installata sull'host (se mai realizzata) lo farebbe senza
alcun controllo di arresto. Prima di automatizzare ulteriormente (in
particolare prima del punto 3 dell'autorizzazione di Sergio, l'eventuale
attività pianificata), andrebbe deciso se e come portare qui lo stesso
principio di `slab_stop.py`.

## 3. Quote — **nessun limite esplicito nel nuovo materiale, parzialmente coperto a monte**

- Il tetto già esistente sulle chiamate reali a Gemini (`MAX_REVISIONI = 2`
  in `tools/revisore_esterno.py`, per PR) resta intatto e non è toccato da
  nulla di quanto proposto qui.
- `tools/riprendi_dopo_verdetto.py` non ha alcun limite proprio su quante
  volte può essere invocato, né un tracciamento in stile `slab_budget.py`
  (finestre ora/giorno/settimana). Per uno strumento pensato per essere
  lanciato a mano da Sergio, con un relay umano reale ogni volta, questo è
  proporzionato: non è un processo autonomo che potrebbe impazzire in
  ciclo. Ma **non c'è nulla che lo impedirebbe**, se in futuro venisse
  richiamato da un'automazione.
- La bozza di workflow proposta è innescata da `workflow_run` su
  `revisore-gemini` **dopo** che quel workflow è già concluso: eredita
  quindi, indirettamente, lo stesso tetto di `MAX_REVISIONI` chiamate per
  PR (non può girare più spesso di quanto giri il revisore). Non ha però
  un proprio limite esplicito indipendente (es. un tetto ai push sul ramo
  di stato del fork in una finestra di tempo), che sarebbe più robusto se
  un giorno smettesse di dipendere da quell'innesco.
- **Conclusione onesta**: nessuna delle due parti nuove introduce un
  consumo di azioni GitHub fuori controllo nello scenario descritto oggi
  (relay manuale, workflow innescato solo dopo una revisione già limitata),
  ma nessuna delle due ha un proprio limite esplicito e autonomo: se questo
  meccanismo dovesse mai girare in automatico e ripetutamente (il punto 3
  dell'autorizzazione separata di Sergio), andrebbe aggiunto un tetto
  esplicito, non dedotto per caso dal limite di un altro componente.

## 4. Sicurezza — **il token come descritto è a permesso minimo e mai visto da questa sessione; la verifica di autenticità è solo abbozzata; un rischio minore di esposizione è presente nel draft**

- **Permesso del token (`INOLTRO_FORK_TOKEN`)**: la proposta descrive
  correttamente un token a permesso minimo (scrittura solo sul fork, non
  sull'host), creato e custodito da Sergio, mai generato né visto da
  questa sessione. Questo è rispettato nel testo della proposta attuale;
  resta da verificare, al momento dell'installazione reale, che il token
  che Sergio crea sia DAVVERO limitato a quel singolo repository
  (fine-grained PAT, non un token classico con accesso a tutti i repository
  dell'account) — il documento lo raccomanda ma non può imporlo.
- **Verifica di autenticità del verdetto**: **solo abbozzata, non reale**
  (vedi punto 1). Senza riusare il marcatore HMAC già esistente in
  `tools/revisore_esterno.py`, il workflow proposto rischierebbe di
  inoltrare come "verdetto" qualunque testo che somigli a uno, se mai un
  passo intermedio diverso da `revisore-gemini` potesse scrivere un
  commento sulla stessa PR. Da correggere prima dell'installazione, non da
  installare "per ora così".
- **Esposizione di segreti nei log**: GitHub maschera automaticamente il
  valore letterale di un secret nei log delle Action, quindi il rischio
  diretto di stampa in chiaro è basso. C'è però un'abitudine meno sicura
  nel draft: l'URL di clone incorpora il token direttamente
  (`https://x-access-token:${TOKEN_FORK}@github.com/...`), che finisce
  scritto nel file `.git/config` della cartella di lavoro del job
  (`fork/.git/config`). Non è stampato nei log, ma è un pattern meno
  prudente di un header di autenticazione passato a parte o di un
  credential helper: se quella cartella di lavoro venisse mai caricata
  come artifact del job per errore, il token ci sarebbe dentro in chiaro.
  Raccomandazione per la revisione: usare un header `Authorization`
  separato (es. `-c http.extraHeader=...`) invece di incorporare il token
  nell'URL del remote.

## 5. Tracciabilità e continuità operativa — **problema reale confermato nella bozza, da correggere prima di installare**

- La bozza YAML fa `git clone --depth=1 --branch stato-verdetti-host ...`
  (storia troncata a un solo commit) e poi, in caso di fallimento del
  clone del branch, un secondo clone pulito seguito da
  `git checkout -B stato-verdetti-host`: questo **ricrea il ramo locale da
  zero** a ogni esecuzione invece di partire dalla punta vera già esistente
  sul fork. Il file `stato/ultimo_verdetto.json` viene **sovrascritto**, non
  accodato: non c'è nessuno storico dei verdetti precedenti, a differenza
  del principio append-only/hash-chain già maturo in `slab_registro.py`.
  Questo è un problema reale, non solo stilistico: perde informazione
  (quale fosse il verdetto precedente, quando, su quale testa) che oggi,
  con il relay umano, Sergio comunque conserva nella propria memoria/testo
  originale.
- **Concorrenza**: il push finale (`git push origin stato-verdetti-host`)
  non verifica in alcun modo che la punta del ramo remoto sia ancora quella
  attesa (nessun fetch-e-confronto, nessun pattern fast-forward/CAS come
  in `slab_prenotazione.py`). Se due esecuzioni del workflow host (due
  verdetti ravvicinati, o una ripetizione dopo un errore) girassero quasi
  in parallelo, il secondo push potrebbe fallire semplicemente (lo script
  ha `set -euo pipefail`, quindi il job fallirebbe in modo visibile, non
  silenzioso) — ma non c'è alcun meccanismo di recupero o retry, e soprattutto
  nessuna garanzia che l'ORDINE dei verdetti nel tempo resti ricostruibile.
  **Verdetto**: sì, è un problema reale, va corretto prima
  dell'installazione (passare a un append JSONL, mai un file sovrascritto,
  e idealmente riusare il pattern fast-forward di `slab_prenotazione.py`
  per lo scrittura sul ramo di stato). Non l'ho risolto qui di mia
  iniziativa: resta materiale per la revisione di ChatGPT/Sergio, come
  richiesto.
- **Continuità se il ramo di stato non viene mai consumato** (nessuna
  attività pianificata, per scelta attuale di Sergio): è accettabile come
  transitorio, **a una condizione esplicita**: l'automazione proposta sposta
  solo il punto in cui serve ancora un essere umano (da "Sergio legge il
  commento su GitHub e lo trascrive" a "Sergio, o una sessione quando
  qualcuno la fa girare, legge un file JSON già pronto sul fork"). Non
  elimina il bisogno di un innesco finché il punto 3 dell'autorizzazione
  separata (l'eventuale attività pianificata) non viene deciso. Va detto
  chiaramente a Sergio per evitare l'impressione di un'automazione "quasi
  completa" quando, senza quella decisione, il ciclo si ferma esattamente
  dove si ferma oggi — solo con un passaggio in meno da fare a mano.

## Non eseguito

Nessuna correzione è stata applicata a `tools/riprendi_dopo_verdetto.py` né
alla bozza di workflow per via di questa analisi: sono osservazioni per la
revisione indipendente di ChatGPT e la decisione di Sergio, non un nuovo
giro di lavoro autonomo.

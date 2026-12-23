# Automazione della filiera delle revisioni (Codex / Gemini / Fable / ChatGPT)

Versione collegata a: commit `1c1421e` del ramo `claude/p10-continuita-revisore-autore`
(PR [SLab-Direzione/s-lab-ponte-2#2](https://github.com/SLab-Direzione/s-lab-ponte-2/pull/2)).
Questo documento descrive lo stato *in quel momento*: una correzione successiva del materiale
richiede una nuova verifica delle parti qui descritte, non un aggiornamento per sottrazione.

## Metodologia della quadrupla revisione (vincolo per qualunque dimostrazione futura)

Ogni revisore (Codex, Gemini, Fable, ChatGPT) deve:
1. Valutare per primo il materiale originale a uno SHA preciso, **senza** aver visto riassunti
   scritti dall'agente autore ne' i verdetti degli altri revisori.
2. Solo dopo la propria prima valutazione indipendente, confrontare le proprie conclusioni con
   quelle gia' emesse dagli altri.

Tutti e quattro i verdetti vanno conservati per intero, comprese le divergenze fra revisori e gli
eventuali errori di un revisore: nessuna sintesi che appiattisce un disaccordo. Una correzione del
materiale dopo un verdetto impone una nuova valutazione delle parti toccate e delle loro
dipendenze (lo stesso principio gia' applicato in `tools/riprendi_dopo_verdetto.py` per l'idempotenza
e l'HMAC per-commessa).

### Tre precisazioni di Sergio, integrate qui (22-23/12), vincolanti per qualunque meccanismo futuro

1. **Nessuna decisione a maggioranza.** Contano le evidenze, non il numero di revisori concordi.
   Un solo rilievo di sicurezza fondato, anche da un solo revisore su quattro, puo' bloccare
   l'approvazione indipendentemente da cosa dicono gli altri tre. Nessun meccanismo di
   raccolta/certificazione dei verdetti deve mai risolvere un disaccordo "contando i voti": deve
   segnalare il disaccordo per intero e, se un rilievo e' di sicurezza, trattarlo come bloccante di
   default finche' qualcuno — in ultima istanza il proprietario — non lo giudica esplicitamente
   infondato, con le proprie motivazioni registrate.
2. **Indipendenza di giudizio, non ignoranza del contesto.** Tutti i revisori devono ricevere lo
   stesso materiale, gli stessi obiettivi, requisiti e vincoli: questo e' esplicitamente diverso da
   "cieco al compito". Cio' che resta nascosto nella prima valutazione sono solo i giudizi altrui,
   mai la specifica di cosa si sta chiedendo di valutare.
3. **Revisione del revisore.** Anche il meccanismo che coordina, raccoglie e certifica le revisioni
   deve essere esso stesso collaudato e sottoposto a controllo indipendente: non ha un'esenzione
   per il fatto di esistere per garantire rigore sugli altri. Implicazione per l'autocrescita: se in
   futuro un verdetto di un revisore (compreso questo stesso meccanismo) risultasse sbagliato,
   quel fatto dovrebbe poter diventare a sua volta una lezione registrata nel registro a catena
   (`tools/slab_registro.py`, tipo `lezione`), non solo i difetti di codice trovati dai revisori.
   Non costruisco questo oggi: resta un'implicazione da tenere presente per un incarico futuro.

Correzione rispetto a un'affermazione mia precedente nella discussione con Sergio: l'approvazione
finale del proprietario resta l'ultima parola per autorita' e tracciabilita', ma **non azzera** di
per se' il rischio di sicurezza — un'approvazione puo' basarsi su evidenze incomplete o sbagliate
anche quando la da' il proprietario stesso. Per questo il punto 1 (nessun voto a maggioranza, un
rilievo di sicurezza fondato blocca di default) e il punto 3 (anche il coordinatore va revisionato)
sono vincoli strutturali, non solo buone pratiche.

Questa PR dimostra solo DUE delle quattro gambe come collegamenti reali (Codex, parzialmente
Gemini); le altre due restano, ad oggi, non dimostrabili end-to-end con gli strumenti disponibili
in questa sessione (vedi sotto). Non ho simulato nessun collegamento assente come se fosse reale.

## 1. Codex — REALE E FUNZIONANTE OGGI

App GitHub ufficiale di OpenAI (`chatgpt-codex-connector[bot]`), gia' in uso con successo su questo
stesso progetto: risponde a un commento `@codex review` su una PR aperta. In questo incarico l'ho
usata di nuovo, nel corpo della PR fin dalla sua apertura (non aggiunta dopo con un PATCH), su
[PR#2](https://github.com/SLab-Direzione/s-lab-ponte-2/pull/2), che include anche la specifica
(`SPECIFICA.md`) nello stesso repository: il materiale che Codex legge non e' mai un riassunto mio.

## 2. Gemini — PARZIALMENTE REALE: meccanismo configurato e gia' collaudato, dimostrazione end-to-end non eseguita in questo incarico

**Correzione rispetto alla conclusione precedente** ("serve Gemini Code Assist + Google Cloud"):
quella conclusione riguardava un prodotto diverso (l'app GitHub "Gemini Code Assist"). Il
meccanismo *gia' esistente e gia' configurato* in questo stesso repository, lato proprietario
(`Slab-Proprietario/s-lab-ponte-2`, remote `proprietario`), e' un altro: una chiamata HTTP diretta
all'API pubblica di Gemini (`generativelanguage.googleapis.com/v1beta/models/{modello}:generateContent`,
vedi `tools/revisore_esterno.py`), autenticata con un segreto `GEMINI_API_KEY` gia' presente
nell'ambiente GitHub Actions protetto `revisore` (limitato al ramo `main` del repository
proprietario, non visibile dai rami). Questa e' una chiave "Google AI Studio" da account Google
normale, non un abbonamento Gemini Code Assist enterprise via Google Cloud: molto piu' semplice di
quanto concluso in precedenza, e **gia' autorizzata e configurata da Sergio**, non creata da me.
Il materiale che riceve non e' un riassunto: lo script legge `SPECIFICA.md` e il diff reale
base...head della richiesta di modifica.

Evidenza concreta che il meccanismo e' reale (non solo documentato):
- Il flusso (`.github/workflows/revisore-gemini.yml`) esiste sul ramo `main` del repository
  proprietario (confermato leggendo l'albero di `proprietario/main` in sola lettura) e si attiva
  via `workflow_run` dopo il completamento del workflow `prove`.
- Un primo collaudo reale (PR#1, chiusa il 20/12) e' stato tentato e si e' fermato per un motivo
  documentato e indipendente dalla chiave Gemini: a quella data il ramo `main` del repository
  proprietario conteneva solo `README.md`, quindi `tools/revisore_esterno.py` e `SPECIFICA.md`
  risultavano assenti dal ramo di default. Oggi quel ramo contiene l'intero codice (verificato con
  `git ls-tree -r proprietario/main`): quella causa di blocco non sussiste piu'.

**Cosa NON ho fatto, e perche' resta una decisione/azione successiva, non una mia scelta presa al
posto di Sergio**: il trigger `workflow_run` ascolta il completamento di `prove` *nello stesso
repository* in cui vive `revisore-gemini.yml`, cioe' il repository proprietario. Una dimostrazione
end-to-end reale (vedere un verdetto Gemini autentico comparire su una PR) richiederebbe una PR
aperta DAL fork dell'autore (`SLab-Direzione/s-lab-ponte-2`, quello su cui lavoro) VERSO il
repository proprietario (`Slab-Proprietario/s-lab-ponte-2`) — un'azione che attraversa il confine
fra i due repository e il controllo del proprietario, diversa e piu' ampia di quanto mi e' stato
chiesto in questo incarico (aprire una PR *su* `SLab-Direzione/s-lab-ponte-2`). Non l'ho tentata:
e' la prossima decisione/azione operativa che resta a Sergio (o a un incarico futuro che la
autorizzi esplicitamente).

## 3. Fable — NON DIMOSTRATO IN QUESTA SESSIONE (limite tecnico reale, dichiarato esplicitamente)

Ho cercato lo strumento per lanciare un sotto-incarico annidato con `model: "fable"` (lo stesso
meccanismo `Agent`/`Task` descritto come disponibile "in questa stessa sessione"). Nell'ambiente in
cui sono stato eseguito io (un agente gia' annidato, lanciato da un coordinatore) **questo strumento
non e' presente**: l'ho cercato esplicitamente fra gli strumenti disponibili e non e' stato
trovato. Per rispettare la regola "se la chiamata annidata non fosse disponibile, dillo
esplicitamente invece di inventare un risultato": **non ho simulato nessun verdetto di Fable**.
Nessun testo che segue va interpretato come un verdetto di Fable.

Punto di metodo per quando lo strumento sara' disponibile (in una sessione che lo espone davvero,
verosimilmente non annidata), aggiornato con le precisazioni di Sergio: a Fable va dato lo STESSO
materiale completo che riceverebbero gli altri tre revisori — il contenuto originale a uno SHA
preciso (es. il diff reale di una PR) **insieme alla specifica/obiettivo del compito**
(es. `SPECIFICA.md` o l'equivalente in `s-lab-prova`), perche' "indipendenza di giudizio" non vuol
dire "cieco al compito". Cio' che va tenuto nascosto nella sua prima valutazione sono solo i
giudizi gia' espressi da altri (per esempio un eventuale verdetto Codex gia' pubblicato sulla
stessa PR) — mai l'obiettivo del compito.

## 4. ChatGPT (come quarto revisore, distinto da Codex) — aggiornamento dopo approfondimento

**Correzione parziale rispetto alla conclusione precedente** ("serve per forza una chiave API a
pagamento"): esiste un canale ufficiale OpenAI diverso da un'azione GitHub di terze parti, il
"GitHub connector" di ChatGPT, lanciato nel 2025 per lo strumento Deep Research. Per quanto ho
potuto verificare con una ricerca web mirata (nessun accesso diretto a un account ChatGPT da questa
sessione, quindi nessuna prova di funzionamento in prima persona):
- E' disponibile per i piani ChatGPT Plus, Pro e Team (Enterprise/Edu erano segnalati "in arrivo"
  al lancio); non richiede una nuova chiave API OpenAI.
- Rispetta i permessi GitHub gia' esistenti dell'utente: mostra solo cio' a cui l'utente ha gia'
  accesso.
- E' uno strumento che l'utente avvia lui stesso dentro una conversazione ChatGPT (letture/analisi
  su richiesta), **non** un meccanismo automatico scatenato dagli eventi di una PR come Codex: non
  l'ho trovato descritto da nessuna fonte come un webhook o un'azione automatica.

Conclusione onesta, aggiornata: **ChatGPT come QUARTO revisore automatico** (alla pari di Codex,
scatenato dall'apertura/aggiornamento di una PR) **resta non realizzabile oggi senza una nuova
credenziale/azione di terze parti**; ma **ChatGPT come revisore "in successione"** (Sergio porta lui
stesso, dentro una sua conversazione ChatGPT con il connettore GitHub attivo, il materiale — diff
PIU' specifica, non un riassunto — di una PR gia' aperta) sembra realizzabile SENZA nuova spesa
oltre il suo abbonamento ChatGPT gia' esistente, SE il suo piano e' fra quelli supportati —
verifica che spetta a lui (non posso vedere il suo account). Questo e' distinto, e piu' limitato,
dalla revisione tecnica automatica di Codex.
Fonte: [TechCrunch, 8/5/2025](https://techcrunch.com/2025/05/08/chatgpts-deep-research-tool-gets-a-github-connector-to-answer-questions-about-code).

## Decisioni che restano riservate a Sergio

1. **Gemini end-to-end**: autorizzare (o no) l'apertura di una PR dal fork `SLab-Direzione/s-lab-ponte-2`
   verso il repository proprietario `Slab-Proprietario/s-lab-ponte-2`, per vedere comparire un
   primo verdetto Gemini autentico reale — azione che attraversa il confine dei due repository, non
   presa da me.
2. **ChatGPT in successione**: verificare se il suo piano ChatGPT attuale include il connettore
   GitHub (Plus/Pro/Team secondo le fonti consultate) prima di affidarsi a questo canale.
3. **ChatGPT come quarto revisore automatico**: decidere se autorizzare in futuro una nuova
   credenziale (chiave API OpenAI) e un costo per chiamata, oppure accettare che resti un passo
   manuale lato Sergio.
4. **Fable**: nessuna decisione necessaria ora: e' gia' utilizzabile senza costi aggiuntivi quando
   eseguito da una sessione che espone lo strumento di sotto-incarico con `model: "fable"` — qui
   non era disponibile.
5. **Chi certifica il coordinatore**: decidere, in un incarico futuro, chi/cosa collauda e
   revisiona indipendentemente il meccanismo che raccoglie e certifica i quattro verdetti (vedi
   sezione successiva) — non e' una decisione che un agente puo' prendere su se stesso.

## Come verrebbe collaudato/revisionato il meccanismo stesso che raccoglie i verdetti (proposta, non costruita ora)

Il principio "revisione del revisore" si applica anzitutto a `tools/inoltro_verdetti_host.py` e
`tools/riprendi_dopo_verdetto.py`, gia' esistenti: oggi sono collaudati da prove scritte dallo
stesso agente che li ha costruiti (65/65, vedi sotto), il che e' un primo livello ma non una
revisione indipendente del coordinatore in se'. Proposta per un incarico futuro, non costruita qui:
- Le prove che collaudano il coordinatore (idempotenza, HMAC, STOP, quota, CAS) dovrebbero essere
  lette e giudicate da almeno uno dei quattro revisori esterni (non dall'agente autore che le ha
  scritte), con lo stesso principio di indipendenza di giudizio gia' descritto sopra.
  Un disaccordo su di esse,per il punto 1, blocca l'attivazione del coordinatore fino a
  chiarimento del proprietario esattamente come per un difetto di codice qualunque.
- Ogni volta che un verdetto certificato dal coordinatore risultasse, a posteriori, sbagliato
  (falso negativo o falso positivo rispetto a un difetto reale), quel fatto andrebbe registrato
  come lezione nel registro a catena (`tipo: lezione`), con riferimento alla commessa e al
  revisore coinvolto — lo stesso meccanismo gia' usato in questo incarico per registrare il P1
  trovato nel collaudo CI (vedi sotto): l'autocrescita di S-LAB deve poter imparare anche dagli
  errori dei revisori e del coordinatore, non solo dai propri difetti di codice.

## Stato delle 4 criticita' Gemini sollevate da ChatGPT (round 5, commit `bfcc987`, verificato indipendentemente qui)

Ho rieseguito l'intera suite in un worktree isolato (`/tmp/wt/claude-p10-collaudo-p1-continuita`) e
rilanciato singolarmente le prove dedicate a ciascuna criticita', non solo letto il messaggio di
commit:

| Criticita' | Prova mirata | Esito |
|---|---|---|
| Perdita di verdetti concorrenti (nessun CAS) | `test_06_scritture_concorrenti_non_perdono_nessun_verdetto` (6 thread reali, bare repo locale) | PASSED |
| Autenticita' del verdetto solo abbozzata | `test_13`..`test_16` (firma HMAC valida / manomessa / commessa sbagliata / chiave sbagliata) | PASSED |
| Mancata ripresa di STOP | `test_10_stop_attivo_impedisce_ogni_azione_anche_la_registrazione` | PASSED |
| Mancata ripresa del tetto di quota | `test_11`/`test_12` (quota esplicita blocca, quota assente usa il predefinito non illimitato) | PASSED |

Suite completa: **65/65** (`pytest prove/ -q`), sia in locale sia simulando l'assenza di un git
config globale (`HOME` vuoto, come un runner CI reale).

### Difetto reale trovato e corretto in questa verifica (non dichiarato nel commit originale)

Dopo l'apertura della PR, il workflow CI reale su GitHub Actions ha fallito 64/65:
`test_04_catena_di_stato_rotta_non_viene_consumata` falliva con `Author identity unknown`, perche'
un clone git temporaneo usato dal test non riceveva mai un'identita' locale prima di un commit —
funzionava solo in locale grazie a un git config globale presente nell'ambiente di sviluppo, mai
verificato in sua assenza. Corretto aggiungendo `git config user.email`/`user.name` espliciti sul
clone in questione (commit `1c1421e`). Risultato dopo la correzione: 65/65 anche sul runner CI reale
(verificato attendendo il completamento della run, non solo lanciata).

## Percorsi protetti

Nessuna modifica a `.github/` ne' a `tools/slab_registro.py` come file preesistente (e' stato
aggiunto per la prima volta in questo repository dal commit `bfcc987`, riuso invariato da
`s-lab-prova`, non modifica di un file gia' protetto qui). Nessuna attivita' pianificata creata o
modificata. Nessuna credenziale nuova, nessuna installazione sull'host.

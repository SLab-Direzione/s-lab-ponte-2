# Lezione: continuità fra revisore (Gemini) e autore (Claude) — 22/12

Questo repository non ha, al momento di scrivere questo documento, un
meccanismo di registro delle decisioni come `memoria/registro_decisioni.jsonl`
di `s-lab-prova`. Questo documento ne fa le veci per l'episodio qui descritto.

## Il fatto

Collaudo reale sulla PR #7 del repository ospite (`Slab-Proprietario/s-lab-ponte-2`,
branch `claude/p10-collaudo-p1-sperimentale-2` di questo fork): Gemini si è
attivato automaticamente, ha individuato il difetto P1 sperimentale in
`sperimentale/scadenza.py` (confronto invertito: `<` invece di `>`) e ha
pubblicato **VERDETTO: CORREZIONI**. Questa sessione (Claude, autore) non ha
pubblicato autonomamente la correzione; il proprietario (Sergio) ha dovuto
riferire il verdetto a voce/per testo perché il lavoro riprendesse.

## Due cose distinte, da non confondere

1. **Difetto sperimentale risolto** (fatto concreto, di questo episodio):
   `sperimentale/scadenza.py` correggeva ora `giorni_trascorsi > limite`
   (era `<`), con prova dedicata (`prove/test_scadenza.py`) sui due esempi
   vincolanti del docstring (`scaduto(31,30)` vero, `scaduto(30,30)` falso).
   Applicato e verificato tramite il nuovo comando
   `tools/riprendi_dopo_verdetto.py` (vedi sotto), non a mano: commit
   `sperimentale: correzione applicata dopo verdetto CORREZIONI riferito da
   Sergio (proprietario) (scadenza-confronto-invertito-22-12)`, pushato sullo
   stesso ramo `claude/p10-collaudo-p1-sperimentale-2`.

2. **Limite architetturale di continuità** (non un errore da correggere, il
   disegno voluto del progetto): questa sessione non ha e non deve avere un
   modo per leggere da sola i verdetti pubblicati sulla PR ospite.
   - Il job che chiama Gemini e pubblica il verdetto (`revisore-gemini.yml`)
     gira **solo su `main` dell'host**, con un ambiente (`revisore`) e dei
     segreti che l'autore (questo fork, questa sessione) non ha e non deve
     avere: è così che il revisore resta indipendente dall'autore.
   - L'accesso di questa sessione verso `Slab-Proprietario/s-lab-ponte-2`
     (l'host) è in sola lettura anonima via git (clone/fetch); le chiamate
     `gh api`/REST verso quel repository restituiscono `403` a livello di
     sessione, confermato sia con `gh api` sia con `curl` diretto a
     `api.github.com`. Non è un problema di autenticazione: è un confine
     deliberato fra chi *revisiona* (ha le chiavi, legge l'host) e chi
     *scrive il codice* (ha accesso in scrittura solo al proprio fork,
     `origin` = `SLab-Direzione/s-lab-ponte-2`).
   - Verificato con cura che non esista da nessuna parte un meccanismo
     dimenticato che avrebbe dovuto notificare questa sessione: confrontato
     `proprietario/main` (host) con `origin/main` (questo fork) — nessuna
     differenza nei flussi (`.github/workflows/`); nessun webhook, nessuna
     attività pianificata, nessun secondo canale previsto in
     `SPECIFICA.md` o in `tools/revisore_esterno.py`. L'unico canale che ha
     sempre funzionato per questo episodio, e per quelli analoghi in
     `s-lab-prova`, è il **relay umano**: il proprietario riferisce il
     verdetto già pubblicato, questa sessione lo elabora. Non è un ripiego
     temporaneo: è la conseguenza diretta e corretta di tenere il revisore
     indipendente dall'autore.

## Cosa cambia da oggi: `tools/riprendi_dopo_verdetto.py`

Prima di questo episodio, la ripresa dopo un verdetto riferito era
un'indicazione ad-hoc, data di volta in volta. Ora esiste un unico comando
che prende in input il verdetto già riferito da un umano (file JSON o testo)
e, in un solo posto formalizzato:

1. **Registra** il verdetto (chi l'ha riferito, quando, repo, PR, testo
   integrale, azione decisa) in `memoria/verdetti_relayed.jsonl`, append-only.
2. **Decide** se serve una correzione, leggendo solo l'ESITO dichiarato
   (`VERDETTO: GO/CORREZIONI` formale, o una menzione informale equivalente
   nel relay umano): il testo riferito resta sempre un dato da registrare,
   mai un'istruzione da eseguire.
3. Se serve una correzione **nota e catalogata** (oggi: una sola voce, il
   difetto sperimentale di questo episodio), la applica, fa girare la prova
   dedicata per autoverificarsi, e solo allora fa il commit (e, se
   esplicitamente richiesto con `--push`, il push — **mai** su `main`,
   **mai** verso il remote `proprietario`, solo verso `origin` e sul ramo
   indicato).

Il comando **non interroga mai l'host da solo**: non importa alcun client
HTTP, non contiene riferimenti a `api.github.com`. Questo è verificato da una
prova permanente (`prove/test_riprendi_dopo_verdetto.py::test_08_...`) che
legge il sorgente dello script e fallisce se mai comparisse un'importazione
di rete: è la prova di non regressione contro l'idea di "risolvere" questo
limite con un polling automatico dell'host, che qui è esplicitamente
**non previsto per disegno**, non un'omissione.

La stessa prova (`test_01_...`) verifica l'intero percorso — verdetto
CORREZIONI riferito → correzione applicata → commit → push sul ramo
giusto — usando un repository Git locale (bare) come finto `origin`, mai una
rete reale.

## Non confondere un risultato con una validazione definitiva

Nessuno degli esiti sopra (test locali verdi, push riuscito) costituisce da
solo una "validazione definitiva": restano distinti il difetto individuato
(da Gemini), la correzione eseguita (da questa sessione), il collaudo
superato (le prove locali), la revisione indipendente (quella, nuova, che
Gemini farà sulla PR aggiornata) e l'eventuale integrazione approvata (solo
il proprietario, con un merge che questa sessione non esegue mai). Questo
documento registra solo i primi due passi più il limite architetturale;
gli ultimi due restano fuori dal perimetro di questa sessione per disegno.

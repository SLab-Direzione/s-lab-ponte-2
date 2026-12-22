# PROPOSTA — da valutare e installare da Sergio stesso, non eseguita da questa sessione

Questo documento è una **proposta**, non un'azione già eseguita. Nessun file
qui descritto è stato installato sull'host (`Slab-Proprietario/s-lab-ponte-2`);
nessuna credenziale è stata creata, richiesta o vista da questa sessione;
nessuna attività pianificata è stata creata. Il file YAML più sotto è un
blocco di testo in questo documento, non un workflow attivo: se Sergio
decide di adottarlo, è lui a copiarlo e installarlo sul proprio repository.

## Perché serve (e perché non lo faccio io)

Il relay umano (Sergio che riferisce il verdetto a voce/per testo) ha
funzionato oggi come prova che il canale esiste, ma non scala: richiede che
Sergio stia a guardare e trascriva ogni volta. Una vera automazione
end-to-end, però, non può passare da questa sessione che legge l'host: per
disegno (vedi `docs/lezione_continuita_revisore_autore.md`) questa sessione
ha solo lettura anonima verso l'host e nessuna chiave verso di esso, ed è
corretto che resti così — un autore che potesse leggersi da solo i verdetti
sul proprio lavoro, con le credenziali per farlo, indebolirebbe proprio la
separazione fra revisore e autore che questo progetto collauda.

Serve quindi un **terzo soggetto**, né revisore né autore: un'automazione
che gira **sotto il controllo diretto di Sergio, sull'host**, con una
credenziale che **lui stesso crea e custodisce** (mai generata o vista da
questa sessione), il cui unico compito è: quando un verdetto viene
pubblicato sull'host, inoltrarne una copia strutturata in un posto che
questa sessione può **già** leggere senza alcun permesso nuovo — il fork
`SLab-Direzione/s-lab-ponte-2`, dove questa sessione legge e scrive
liberamente da sempre.

## I tre punti che solo Sergio può decidere/eseguire

Questa proposta richiede tre azioni che **nessuna sessione di questo fork
può fare al posto di Sergio**, elencate qui esplicitamente perché lui le
valuti una per una:

1. **Installare l'automazione sull'host.** Il file YAML sotto va copiato in
   `.github/workflows/` del repository **host**
   (`Slab-Proprietario/s-lab-ponte-2`), da Sergio o da chi amministra quel
   repository. Questa sessione non ha e non deve ottenere accesso in
   scrittura all'host: non tenterà di installarlo.
2. **Creare e custodire la credenziale.** Serve un token con permessi
   **minimi** — scrittura solo su contenuti/branch del **fork**
   `SLab-Direzione/s-lab-ponte-2` (idealmente un fine-grained PAT limitato a
   quel singolo repository, permesso "Contents: write" soltanto), creato da
   Sergio sul proprio account e salvato come segreto **sull'host**
   (es. `INOLTRO_FORK_TOKEN`). Questa sessione non deve mai generarlo,
   vederlo, o riceverlo in chiaro.
3. **Decidere se anche il lato fork diventa automatico.** Il workflow sotto
   risolve solo metà del percorso: pubblica lo stato sul fork. Perché questa
   sessione reagisca da sola (non solo "quando qualcuno la fa girare"),
   servirebbe un'attività pianificata che controlli periodicamente il ramo
   di stato sul fork. Questa sessione non ne crea mai una da sola: è una
   decisione esplicita, separata, di Sergio — che può dirla di sì, di no, o
   rimandarla, indipendentemente dai punti 1 e 2.

Finché questi tre punti non sono decisi ed eseguiti da Sergio, il relay
umano resta il canale in uso: funziona, è già testato (vedi
`tools/riprendi_dopo_verdetto.py` e la sua prova), e non comporta nessuno
dei rischi sopra.

## Bozza di workflow (da installare sull'host, se e quando Sergio decide)

```yaml
# PROPOSTA — NON INSTALLATO. File illustrativo: se adottato, va messo in
# .github/workflows/ del repository OSPITE (Slab-Proprietario/s-lab-ponte-2),
# da Sergio stesso. Scopo: dopo che "revisore-gemini" pubblica un verdetto,
# inoltrarne una copia strutturata (MAI il contenuto come codice, solo come
# dato JSON) su un ramo dedicato del fork dell'autore (SLab-Direzione), dove
# l'autore legge gia' liberamente. Nessuna scrittura diretta su rami di
# lavoro dell'autore: solo sul ramo di stato dedicato indicato sotto.
name: inoltro-verdetti-al-fork
on:
  workflow_run:  # si attiva DOPO che il verdetto e' gia' stato pubblicato
    workflows: [revisore-gemini]
    types: [completed]
permissions:
  contents: read        # leggere il commento gia' pubblicato (via API host)
  actions: read         # leggere l'esito del workflow_run collegato
concurrency:
  group: inoltro-verdetti-al-fork
  cancel-in-progress: false
jobs:
  inoltro:
    if: github.event.workflow_run.conclusion == 'success'
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Leggi l'ultimo verdetto pubblicato su questa PR (solo lettura, host)
        id: verdetto
        env:
          GH_TOKEN: ${{ github.token }}  # token dell'host, mai condiviso con l'autore
          REPO: ${{ github.repository }}
        run: |
          set -euo pipefail
          # Individua la PR associata a questo workflow_run e l'ultimo
          # commento con il marcatore "slab-revisore" (lo stesso pubblicato
          # da tools/revisore_esterno.py). Qui solo un esempio concettuale:
          # Sergio adatterebbe i dettagli esatti (numero PR, filtro per
          # marcatore, campo esito) allo script gia' esistente.
          echo "Vedi tools/revisore_esterno.py per il formato del marcatore"
          echo "esito=DA-ESTRARRE" >> "$GITHUB_OUTPUT"
          echo "pr=DA-ESTRARRE" >> "$GITHUB_OUTPUT"
          echo "head=DA-ESTRARRE" >> "$GITHUB_OUTPUT"
      - name: Inoltra lo stato sul ramo dedicato del fork (scrittura minima, solo li')
        env:
          # Segreto creato e custodito da Sergio sull'HOST; MAI visto da
          # questa sessione. Permesso minimo: scrittura sul solo fork
          # SLab-Direzione/s-lab-ponte-2, idealmente un solo branch.
          TOKEN_FORK: ${{ secrets.INOLTRO_FORK_TOKEN }}
          ESITO: ${{ steps.verdetto.outputs.esito }}
          PR: ${{ steps.verdetto.outputs.pr }}
          HEAD: ${{ steps.verdetto.outputs.head }}
        run: |
          set -euo pipefail
          git clone --depth=1 --branch stato-verdetti-host \
            "https://x-access-token:${TOKEN_FORK}@github.com/SLab-Direzione/s-lab-ponte-2" fork \
            || git clone --depth=1 "https://x-access-token:${TOKEN_FORK}@github.com/SLab-Direzione/s-lab-ponte-2" fork
          cd fork
          git checkout -B stato-verdetti-host
          mkdir -p stato
          cat > stato/ultimo_verdetto.json <<JSON
          {
            "pr": "${PR}",
            "head": "${HEAD}",
            "esito": "${ESITO}",
            "ricevuto_il": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
          }
          JSON
          git -c user.email="inoltro@host" -c user.name="inoltro-verdetti-host" \
            add stato/ultimo_verdetto.json
          git -c user.email="inoltro@host" -c user.name="inoltro-verdetti-host" \
            commit -m "stato: verdetto PR #${PR} (${ESITO})" --allow-empty
          git push origin stato-verdetti-host
```

Note volutamente lasciate incomplete (`DA-ESTRARRE`): i dettagli esatti di
estrazione del verdetto andrebbero scritti riusando la stessa logica di
autenticazione del marcatore già in `tools/revisore_esterno.py`
(`commenti_autentici`, firma HMAC), per evitare che un commento falso possa
spacciarsi per un verdetto reale anche in questo inoltro. Questa parte
andrebbe rifinita **da chi installa ed esegue** il workflow sull'host, non
qui: questo documento resta una bozza concettuale, non pronta a un copia-incolla
diretto senza revisione.

## Cosa NON fa questa proposta

- Non dà a questa sessione alcun accesso nuovo verso l'host.
- Non crea un'attività pianificata (il punto 3 sopra resta una decisione
  separata di Sergio).
- Non genera, non richiede e non vede alcuna credenziale.
- Non apre né tenta alcun merge.

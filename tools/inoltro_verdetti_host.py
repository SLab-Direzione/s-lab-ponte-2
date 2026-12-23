#!/usr/bin/env python3
"""S-LAB ponte: inoltro di un verdetto autentico dall'HOST al ramo di stato
del FORK — PROPOSTA, pensata per essere installata ed eseguita da Sergio
sull'host (Slab-Proprietario/s-lab-ponte-2), MAI da questa sessione.

Vedi proposte/automazione_verdetti_host.md per il quadro completo
(autorizzazioni richieste, perimetro della credenziale, procedura).

Riusa, non reinventa (correzioni della revisione indipendente di ChatGPT
del 22/12 sulla prima bozza):
  - `tools/revisore_esterno.py` (gia' qui, stessa identica funzione
    `commenti_autentici`): verifica DAVVERO la firma HMAC del commento prima
    di inoltrarlo, non un placeholder "DA-ESTRARRE".
  - `tools/slab_prenotazione.py` (portato da s-lab-prova): stesso principio
    compare-and-swap via ref git (fetch della punta attuale, nuovo commit
    con quel genitore esatto, push che fallisce da solo se qualcuno ha gia'
    spostato la punta) — adattato qui a un ramo che porta un FILE leggibile
    (non solo uno stato nel messaggio di commit, come fa slab_prenotazione:
    qui serve una cronologia di verdetti, non solo "attivo/libero").
  - `tools/slab_registro.py` (portato da s-lab-prova): il file sul ramo di
    stato e' un registro a catena SHA-256, mai sovrascritto: ogni verdetto
    inoltrato e' una nuova voce, la storia precedente resta sempre leggibile
    e verificabile (`slab_registro.py verifica`).

Dove gira DAVVERO questa logica, se installata: in un passo di un workflow
GitHub Actions sull'host, con un token che SOLO Sergio crea (vedi
proposte/procedura_guidata_installazione.md). Qui e' codice Python puro,
testabile in isolamento con dati sintetici e un repository git locale
(bare) al posto di una rete reale (prove/test_inoltro_verdetti_host.py):
cosi' la logica e' collaudata PRIMA di essere installata, non solo
"corretta a parole".

Questo script NON legge mai l'host per conto di questa sessione: prende i
commenti gia' letti (da chi lo esegue, con le proprie credenziali) come un
file JSON in input (--commenti-file), non li scarica lui stesso. Non importa
client HTTP: la parte di rete (leggere i commenti dall'host, scrivere sul
fork) e' delegata a `git`/`gh`, non reimplementata qui.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QUI)
import revisore_esterno as _revisore  # noqa: E402  (riuso diretto: commenti_autentici)
import slab_registro  # noqa: E402  (riuso diretto: registro a catena)

NOME_FILE_STATO = "verdetti_inoltrati.jsonl"


class ErroreInoltro(Exception):
    pass


def trova_verdetto_da_inoltrare(chiave_firma, repo, pr, commenti, head=None, base=None, stampa=print):
    """Riusa DIRETTAMENTE tools/revisore_esterno.commenti_autentici: stessa
    firma HMAC, stesso controllo 'nessun testo accodato dopo il marcatore',
    stessa esclusione dei commenti di repo/PR diversi. Ritorna il PIU'
    RECENTE commento autentico e finalizzato (non 'in-corso') per questa PR,
    opzionalmente filtrato per head/base esatti; None se non c'e' nulla da
    inoltrare (nessuna revisione ancora pubblicata, o nessuna autentica)."""
    autentici = _revisore.commenti_autentici(chiave_firma, repo, int(pr), commenti, stampa)
    finalizzati = [c for c in autentici if c["esito"] != "in-corso"]
    if head:
        finalizzati = [c for c in finalizzati if c["head"] == head]
    if base:
        finalizzati = [c for c in finalizzati if c["base"] == base]
    if not finalizzati:
        return None
    return finalizzati[-1]


def _git(area, *args, env=None):
    try:
        return subprocess.run(["git", *args], cwd=area, capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ErroreInoltro(f"errore eseguendo git {' '.join(args)}: {e}") from e


def _header_autenticazione(token):
    """Un header HTTP esplicito, mai il token incorporato nell'URL del
    remote (correzione della revisione indipendente, punto 4: un URL con il
    token dentro finisce scritto in chiaro in .git/config della cartella di
    lavoro del job; un header passato a parte no)."""
    import base64
    cred = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return f"Authorization: basic {cred}"


def scrivi_stato_cas(repo_fork, ramo_stato, record, *, token=None, max_tentativi=5, stampa=print):
    """Compare-and-swap (stesso principio di tools/slab_prenotazione.py
    `_avanza_ref`): fetch della punta attuale del ramo di stato (se esiste),
    APPEND (mai sovrascrittura) di una voce nel registro a catena
    (tools/slab_registro.py), commit con quella punta come genitore esatto,
    push. Se il push viene respinto (un'altra esecuzione ha gia' spostato la
    punta nel frattempo), si rilegge la nuova punta e si riprova, fino a
    'max_tentativi': MAI un `checkout -B` che ricrea il ramo da zero, MAI una
    sovrascrittura del file. Ritorna la voce scritta nel registro."""
    extra_args = ["-c", f"http.extraHeader={_header_autenticazione(token)}"] if token else []
    with tempfile.TemporaryDirectory(prefix="inoltro_verdetti_") as area:
        _git(area, "init", "-q")
        _git(area, "config", "user.email", "inoltro-verdetti-host@localhost")
        _git(area, "config", "user.name", "inoltro-verdetti-host")
        for tentativo in range(1, max_tentativi + 1):
            rl = _git(area, *extra_args, "ls-remote", repo_fork, f"refs/heads/{ramo_stato}")
            if rl.returncode != 0:
                raise ErroreInoltro(f"ls-remote fallito: {rl.stderr.strip()}")
            riga = rl.stdout.strip()
            esiste_gia = bool(riga)
            if esiste_gia:
                rf = _git(area, *extra_args, "fetch", "-q", "--depth=1", repo_fork,
                          f"refs/heads/{ramo_stato}")
                if rf.returncode != 0:
                    raise ErroreInoltro(f"fetch del ramo di stato fallito: {rf.stderr.strip()}")
                rco = _git(area, "checkout", "-q", "-B", "_lavoro_inoltro", "FETCH_HEAD")
                if rco.returncode != 0:
                    raise ErroreInoltro(f"checkout del ramo di stato fallito: {rco.stderr.strip()}")
            else:
                _git(area, "checkout", "-q", "--orphan", "_lavoro_inoltro")
                _git(area, "commit", "-q", "--allow-empty", "-m", "inizializzazione ramo di stato")

            percorso = Path(area) / NOME_FILE_STATO
            ns = types.SimpleNamespace(
                tipo="evidenza",
                titolo=f"Verdetto inoltrato dall'host: {record['repo']}#{record['pr']} ({record['esito'].upper()})",
                testo=(f"Testa {record['head']}, base {record['base']}, tentativo {record.get('tentativi', '?')}. "
                       f"Inoltrato dal workflow host dopo verifica HMAC autentica (non un commento non verificato)."),
                autore="inoltro-verdetti-host", evidenza="documentato",
                rif=[f"commento-github-{record.get('id_commento', '?')}"], chiude=None,
            )
            try:
                voce = slab_registro.aggiungi(percorso, ns)
            except SystemExit as e:
                raise ErroreInoltro(f"registro di stato gia' alterato, non si scrive sopra: {e}") from None

            _git(area, "add", NOME_FILE_STATO)
            rc = _git(area, "commit", "-q", "-m",
                      f"stato: verdetto {record['repo']}#{record['pr']} ({record['esito']}) [{voce['id']}]")
            if rc.returncode != 0:
                raise ErroreInoltro(f"commit locale fallito: {rc.stderr.strip()}")
            rp = _git(area, *extra_args, "push", repo_fork, f"_lavoro_inoltro:refs/heads/{ramo_stato}")
            if rp.returncode == 0:
                stampa(f"inoltrato: {voce['id']} su {ramo_stato} (tentativo {tentativo}/{max_tentativi})")
                return voce
            stampa(f"push respinto al tentativo {tentativo}/{max_tentativi} (probabile scrittura concorrente "
                   f"nel frattempo): rileggo la punta e riprovo — {rp.stderr.strip()[:200]}")
        raise ErroreInoltro(f"push CAS fallito dopo {max_tentativi} tentativi: troppa concorrenza, "
                            "nessuna scrittura forzata, nessun verdetto perso (semplicemente non ancora inoltrato)")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--commenti-file", required=True, help="JSON con i commenti della PR, gia' letti da chi esegue (mai scaricati qui)")
    p.add_argument("--repo", required=True)
    p.add_argument("--pr", required=True, type=int)
    p.add_argument("--chiave-firma-file", required=True)
    p.add_argument("--head", default=None)
    p.add_argument("--base", default=None)
    p.add_argument("--repo-fork", required=True, help="URL o percorso del fork su cui scrivere il ramo di stato")
    p.add_argument("--ramo-stato", default="stato-verdetti-host")
    p.add_argument("--token-file", default=None, help="file col token del fork; se assente, nessuna autenticazione (solo per collaudi locali)")
    a = p.parse_args(argv)

    with open(a.commenti_file, encoding="utf-8") as f:
        commenti = json.load(f)
    with open(a.chiave_firma_file, encoding="utf-8") as f:
        chiave_firma = f.read().strip()
    token = None
    if a.token_file:
        with open(a.token_file, encoding="utf-8") as f:
            token = f.read().strip()

    verdetto = trova_verdetto_da_inoltrare(chiave_firma, a.repo, a.pr, commenti, head=a.head, base=a.base)
    if verdetto is None:
        print("niente da inoltrare: nessun verdetto autentico e finalizzato trovato per questa PR/testa")
        return 0

    record = {"repo": a.repo, "pr": a.pr, "head": verdetto["head"], "base": verdetto["base"],
              "esito": verdetto["esito"], "tentativi": verdetto["tentativi"], "id_commento": verdetto["id"]}
    try:
        scrivi_stato_cas(a.repo_fork, a.ramo_stato, record, token=token)
    except ErroreInoltro as e:
        print(f"ERRORE: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

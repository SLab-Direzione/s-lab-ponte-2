#!/usr/bin/env python3
"""S-LAB ponte: consuma da solo il ramo di stato sul FORK e riprende il
lavoro — PRONTO, ma NON ATTIVATO (nessuna attivita' pianificata creata da
questa sessione). La sua eventuale schedulazione resta una decisione
esplicita e separata del proprietario (vedi
proposte/procedura_guidata_installazione.md, passo 5).

Compito 8 della revisione del 22/12: predisporre la continuita' automatica
anche lato autore, senza attivarla. Questo comando:
  - legge (fetch) il ramo di stato del FORK (--ramo-stato, di default
    'stato-verdetti-host'): questa sessione ha gia' accesso in lettura/
    scrittura pieno al fork, nessun permesso nuovo;
  - NON legge mai l'host: il ramo di stato e' scritto li' da
    tools/inoltro_verdetti_host.py (installato ed eseguito da Sergio
    sull'host, con le sue credenziali, mai da questa sessione);
  - per ogni voce nuova del registro a catena (tools/slab_registro.py,
    verificato con `verifica()` prima di fidarsene: una catena rotta
    interrompe tutto, non si procede su dati sospetti), richiama
    tools/riprendi_dopo_verdetto.elabora() con gli stessi identificativi
    (repo/pr/testa/base): la correzione viene applicata SOLO se nota,
    catalogata, entro i limiti di STOP e quota, con lo stesso marcatore
    idempotente per-identificativo — elaborare due volte la STESSA voce non
    ha mai un doppio effetto (lo garantisce tools/riprendi_dopo_verdetto.py,
    non questo comando).

LIVELLO DI FIDUCIA, dichiarato esplicitamente (mai millantato piu' alto):
le voci sul ramo di stato sono trattate come un relay 'dichiarato', LO
STESSO livello di fiducia del relay umano di oggi (il testo del verdetto e'
dato, mai eseguito; l'autenticazione HMAC vera e' gia' avvenuta una volta,
sull'host, dentro tools/inoltro_verdetti_host.py, prima di scrivere sul
ramo). Questo comando non richiede e non usa la chiave di firma
REVISORE_FIRMA_CHIAVE: se in futuro si volesse una ri-verifica
crittografica anche qui (richiederebbe di inoltrare anche il testo grezzo
originale, non solo il riassunto strutturato), e' un'estensione SEPARATA e
NON decisa qui, non implicita in questo comando.

Uso:
  consuma_stato_fork.py --repo-fork <url-o-percorso> --repo-dir <lavoro>
                         [--ramo-stato stato-verdetti-host] [--posizione FILE]
                         [--applica-correzione] [--push --ramo RAMO]
Uscite: 0 tutto elaborato (anche 'nessuna voce nuova'); 1 errore; 4 STOP attivo
(stesso codice di tools/slab_stop.py, propagato da riprendi_dopo_verdetto).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QUI)
import riprendi_dopo_verdetto as RV  # noqa: E402
import slab_registro  # noqa: E402

NOME_FILE_STATO = "verdetti_inoltrati.jsonl"


class ErroreConsumo(Exception):
    pass


def _git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=60)


def leggi_voci_stato(repo_fork, ramo_stato):
    """Fetch (sola lettura) del ramo di stato dal fork e lettura del
    registro a catena. Solleva ErroreConsumo se la catena non e' integra:
    non si procede MAI su un registro di stato sospetto."""
    with tempfile.TemporaryDirectory(prefix="consuma_stato_fork_") as area:
        ri = _git("init", "-q", cwd=area)
        if ri.returncode != 0:
            raise ErroreConsumo(f"init fallito: {ri.stderr}")
        rf = _git("fetch", "-q", "--depth=1", repo_fork, f"refs/heads/{ramo_stato}", cwd=area)
        if rf.returncode != 0:
            # Ramo di stato non ancora creato (nessun verdetto mai inoltrato finora):
            # non e' un errore, e' "nessuna voce".
            return []
        rs = _git("show", f"FETCH_HEAD:{NOME_FILE_STATO}", cwd=area)
        if rs.returncode != 0:
            return []
        righe = [l for l in rs.stdout.splitlines() if l.strip()]
        voci = [json.loads(l) for l in righe]
        errori = slab_registro.verifica(voci)
        if errori:
            raise ErroreConsumo("ramo di stato con catena ROTTA, nessuna elaborazione: " + "; ".join(errori))
        return voci


def _posizione_leggi(percorso):
    p = Path(percorso)
    if not p.is_file():
        return set()
    return set(json.loads(p.read_text(encoding="utf-8")))


def _posizione_scrivi(percorso, elaborati):
    p = Path(percorso)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(sorted(elaborati)), encoding="utf-8")


def consuma(repo_fork, ramo_stato, repo_dir, posizione_file, *, rilascia_correzione=False,
            esegui_push=False, remote="origin", ramo="", stampa=print):
    voci = leggi_voci_stato(repo_fork, ramo_stato)
    gia_viste = _posizione_leggi(posizione_file)
    risultati = []
    for voce in voci:
        if voce["id"] in gia_viste:
            continue
        verdetto = _costruisci_verdetto_da_voce(voce)
        try:
            record = RV.elabora(verdetto, repo_dir, rilascia_correzione=rilascia_correzione,
                                 esegui_push=esegui_push, remote=remote, ramo=ramo, stampa=stampa)
            risultati.append((voce["id"], record["azione"]))
        except RV.ErroreArresto:
            stampa(f"STOP attivo: interrompo il consumo, {voce['id']} e le successive restano da elaborare")
            _posizione_scrivi(posizione_file, gia_viste)
            raise
        gia_viste.add(voce["id"])
    _posizione_scrivi(posizione_file, gia_viste)
    return risultati


def _estrai_campo(testo, nome):
    import re
    m = re.search(rf"{nome}\s+([0-9a-f]{{40}})", testo or "")
    return m.group(1) if m else None


def _costruisci_verdetto_da_voce(voce):
    """Il 'rif' di tools/inoltro_verdetti_host.py e' 'commento-github-<id>';
    repo/PR/esito sono nel titolo ('Verdetto inoltrato dall'host: REPO#PR
    (ESITO)'); testa/base sono nel testo libero ('Testa HEAD, base BASE,
    ...'). Estratti qui con pattern fissi, mai eseguiti come istruzioni."""
    import re
    titolo = voce.get("titolo", "")
    m = re.search(r"dall'host:\s*(.+?)#(\d+)\s*\(([A-Z]+)\)", titolo)
    repo = pr = esito = None
    if m:
        repo, pr, esito = m.group(1), m.group(2), m.group(3).lower()
    testo = voce.get("testo", "")
    head = _estrai_campo(testo, "Testa")
    base = _estrai_campo(testo, "base")
    return {"testo": titolo, "repo": repo or "", "pr": pr or "", "head": head or "",
            "base": base, "esito": esito, "riferito_da": "inoltro-verdetti-host (automatico, non un umano)"}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo-fork", required=True)
    p.add_argument("--ramo-stato", default="stato-verdetti-host")
    p.add_argument("--repo-dir", required=True)
    p.add_argument("--posizione", default="stato/posizione_consumo_fork.json")
    p.add_argument("--applica-correzione", action="store_true")
    p.add_argument("--push", action="store_true")
    p.add_argument("--remote", default="origin")
    p.add_argument("--ramo", default="")
    a = p.parse_args(argv)
    try:
        risultati = consuma(a.repo_fork, a.ramo_stato, a.repo_dir, a.posizione,
                             rilascia_correzione=a.applica_correzione, esegui_push=a.push,
                             remote=a.remote, ramo=a.ramo)
    except RV.ErroreArresto:
        return RV.slab_stop.USCITA_ARRESTO
    except (ErroreConsumo, RV.ErroreVerdetto) as e:
        print(f"ERRORE: {e}")
        return 1
    if not risultati:
        print("nessuna voce nuova da elaborare")
    for id_voce, azione in risultati:
        print(f"{id_voce}: {azione}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""slab_stop - arresto di emergenza (file STOP): UNA sola regola per tutti i moduli autonomi (incarico #46).

Portato invariato da /home/claude/s-lab-prova, tools/slab_stop.py (ramo
claude/70-consolidamento-ondata-due), per riuso in s-lab-ponte-2 (lacuna
#2 della verifica indipendente del 22/12: questo repository ponte non
aveva alcun concetto di STOP). Logica identica, nessuna reinvenzione.

Perche' esiste. La prova dal vivo dell'incarico #46 ha mostrato che ogni modulo riconosceva lo STOP a
modo suo: il broker con exists()+is_symlink(), il coordinatore e la console con is_file(). Lo stesso
gesto umano (per esempio una cartella o un collegamento rotto chiamati STOP) fermava il broker ma NON
il coordinatore. Qui la regola e' una sola, ed e' sempre "nel dubbio, fermo" (fallisce in chiuso):

  - e' fermo se nella cartella di stato esiste QUALUNQUE voce chiamata STOP: file (anche vuoto, come lo
    crea `touch STOP`), cartella, collegamento simbolico anche rotto, o altro;
  - valgono anche le varianti che un umano produce davvero sotto pressione: maiuscole/minuscole diverse
    ("stop", "Stop") e l'estensione .txt che il Blocco note di Windows aggiunge da solo ("STOP.txt");
  - se la presenza dello STOP non si riesce a stabilire (permessi negati, errore di lettura, la
    "cartella" di stato non e' una cartella) il modulo si considera FERMO. Solo una cartella di stato
    che non esiste ancora (primo avvio) conta come "nessun arresto";
  - non esiste alcuna funzione per togliere l'arresto: si toglie cancellando il file a mano, perche' la
    ripresa resta una decisione del proprietario (decisione gia' registrata per il coordinatore, #37).

Non usa variabili d'ambiente, rete o credenziali. Solo libreria standard.

Uso da riga di comando (un solo gesto per fermare piu' moduli, ognuno con la propria cartella di stato):
  slab_stop.py arresta --stato DIR [--stato DIR2 ...] --motivo TESTO
  slab_stop.py stato   --stato DIR [--stato DIR2 ...]
Uscite: 'arresta' 0 se OGNI cartella risulta ferma al termine, 1 se anche una sola non lo e';
        'stato'   4 se almeno una cartella e' ferma, 0 se nessuna lo e'.
"""
from __future__ import annotations

import argparse
import json
import os
import stat as _stat
import sys
import time
from pathlib import Path

NOME = "STOP"
NOMI_RICONOSCIUTI = frozenset({"stop", "stop.txt"})   # confronto senza distinzione maiuscole/minuscole
USCITA_ARRESTO = 4


def trova(stato) -> Path | None:
    """Percorso della voce che attiva l'arresto, o None se non c'e' alcun arresto.

    Fallisce in chiuso: se non si riesce a stabilire l'assenza dello STOP, restituisce comunque il
    percorso canonico '<stato>/STOP' (cioe' "fermo"). Non segue mai i collegamenti simbolici: basta che
    il NOME esista."""
    stato = Path(stato)
    canonico = stato / NOME
    try:
        os.lstat(canonico)
        return canonico
    except FileNotFoundError:
        pass
    except OSError:
        return canonico            # permessi negati, 'stato' non e' una cartella, errore di lettura...
    try:
        with os.scandir(stato) as voci:
            for v in voci:
                if v.name.casefold() in NOMI_RICONOSCIUTI:
                    return stato / v.name
    except FileNotFoundError:
        return None                # la cartella di stato non esiste ancora: nessun arresto
    except OSError:
        return canonico
    return None


def attivo(stato) -> bool:
    """True se l'arresto di emergenza e' attivo per questa cartella di stato. Nessun effetto collaterale."""
    return trova(stato) is not None


def leggi(stato) -> dict | None:
    """None se non c'e' arresto; altrimenti {"percorso", "motivo", "quando", "regolare"}.

    'motivo' e 'quando' sono None se lo STOP non e' un file JSON scritto da 'scrivi' (per esempio un
    file vuoto creato a mano, una cartella, un collegamento): l'arresto vale lo stesso."""
    p = trova(stato)
    if p is None:
        return None
    motivo = quando = None
    regolare = False
    try:
        regolare = _stat.S_ISREG(os.lstat(p).st_mode)
        if regolare:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                motivo = d.get("motivo") if isinstance(d.get("motivo"), str) else None
                quando = d.get("quando") if isinstance(d.get("quando"), str) else None
    except (OSError, ValueError):
        pass
    return {"percorso": str(p), "motivo": motivo, "quando": quando, "regolare": regolare}


def scrivi(stato, motivo: str) -> tuple[Path, bool]:
    """Attiva l'arresto. Ritorna (percorso, nuovo): nuovo=False se era gia' attivo (idempotente: il
    motivo e l'ora del primo arresto non vengono mai sovrascritti, nemmeno da due 'arresta' simultanei).

    Scrittura atomica e senza sovrascrittura: il contenuto va prima su un file temporaneo con nome
    unico (portato su disco con fsync), poi viene collegato al nome definitivo con os.link, che fallisce
    se il nome esiste gia'. Chi legge non vede mai un file STOP scritto a meta'."""
    stato = Path(stato)
    stato.mkdir(parents=True, exist_ok=True)
    esistente = trova(stato)
    if esistente is not None:
        return esistente, False
    p = stato / NOME
    quando = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    corpo = json.dumps({"motivo": motivo, "quando": quando}, ensure_ascii=False).encode("utf-8")
    tmp = stato / f".arresto-{os.getpid()}-{time.time_ns()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        try:
            os.write(fd, corpo)
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(tmp, p)
            nuovo = True
        except FileExistsError:
            nuovo = False                      # un altro 'arresta' ha vinto la corsa: resta il suo motivo
        except OSError:
            # file system senza collegamenti fisici: creazione esclusiva diretta (resta senza sovrascrittura)
            try:
                fd2 = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                nuovo = False
            else:
                try:
                    os.write(fd2, corpo)
                    os.fsync(fd2)
                finally:
                    os.close(fd2)
                nuovo = True
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    try:                                       # la voce di cartella deve sopravvivere a uno spegnimento
        dfd = os.open(stato, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass
    return p, nuovo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("arresta", help="attiva l'arresto in ogni cartella di stato indicata")
    s.add_argument("--stato", action="append", required=True)
    s.add_argument("--motivo", required=True)
    s = sp.add_parser("stato", help="dice quali cartelle di stato sono ferme")
    s.add_argument("--stato", action="append", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "arresta":
        falliti = 0
        for d in a.stato:      # si prova SEMPRE ogni cartella: un errore su una non salta le altre
            try:
                p, nuovo = scrivi(d, a.motivo)
                print(f"{'ARRESTATO' if nuovo else 'gia fermo'}: {p}")
            except OSError as e:
                print(f"ERRORE: arresto NON scritto in {d}: {type(e).__name__}: {e}", file=sys.stderr)
            if not attivo(d):
                falliti += 1
        return 1 if falliti else 0
    fermi = 0
    for d in a.stato:
        i = leggi(d)
        if i is None:
            print(f"non fermo: {d}")
        else:
            fermi += 1
            print(f"FERMO: {i['percorso']}" + (f" (dal {i['quando']}: {i['motivo']})" if i["motivo"] else " (motivo non leggibile)"))
    return USCITA_ARRESTO if fermi else 0


if __name__ == "__main__":
    sys.exit(main())

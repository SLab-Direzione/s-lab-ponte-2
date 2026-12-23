#!/usr/bin/env python3
"""slab_budget - tetto preventivo agli avvii degli agenti reali, indipendente dai fornitori.

Portato invariato da /home/claude/s-lab-prova, tools/slab_budget.py (ramo
claude/70-consolidamento-ondata-due), per riuso in s-lab-ponte-2 (lacuna #4
della verifica indipendente del 22/12: nessun tetto esplicito e autonomo
sulle correzioni applicate da tools/riprendi_dopo_verdetto.py, che oggi lo
usa con agente="riprendi_dopo_verdetto" e un file di limiti dedicato in
configurazione/limiti_continuita.json). Logica identica, nessuna reinvenzione.

Origine: slab-node 0.4.1, tools/slab_budget.py (sha256 5ac39447efbce2e111fb7b6a53ac0d2ecac5a85c5318577bbcd9a86c1ff61b71),
riusato dal coordinatore P9. Modifiche (il nodo 0.4.1 resta invariato):
  - registro letto con split("\n"), non splitlines() (LEZ-009, trovato da slab_antirecidiva R02);
  - una riga malformata o senza 'ts' conta come avvio in ogni finestra invece di essere ignorata:
    ignorarla abbasserebbe il conteggio, cioe' il tetto fallirebbe in aperto (LEZ-014).

Chiamato dagli involucri deploy/bin/claude e deploy/bin/codex PRIMA di avviare la CLI e
PRIMA del confinamento. Conta gli avvii in modalita' agente (claude -p, codex exec/review)
in finestre mobili (ora, giorno, settimana) e rifiuta l'avvio oltre i limiti fissati dal
proprietario in un file in sola lettura. Se il file dei limiti manca o e' illeggibile,
rifiuta (fallisce chiuso).

Non sostituisce i limiti dei fornitori ne' la disattivazione dei crediti a pagamento:
impedisce che un errore di programma o un ciclo consumi la quota, e rende il consumo
prevedibile. Il registro degli avvii sta in ~/.slab, che i profili di confinamento degli
agenti non possono leggere ne' scrivere.

Uso: slab_budget.py prenota <agente> --limiti F.json --registro F.jsonl [--chiave-intento CHIAVE]
     esiti: 0 ammesso, 75 tetto raggiunto (attesa), 78 configurazione assente o errata (serve il proprietario),
            79 prenotazione preesistente per CHIAVE (mai una nuova autorizzazione di avvio)
     slab_budget.py stato   --limiti F.json --registro F.jsonl
Formato limiti: {"claude": {"ora": 6, "giorno": 30, "settimana": 120}, "codex": {...}}

--chiave-intento (rilievo di ChatGPT, 21/12, sulla #24): chiave stabile del tentativo del chiamante
(es. "I1#2"), scritta insieme alla riga quando la prenotazione viene concessa. Se una ripetizione dello
stesso tentativo richiama 'prenota' con la stessa chiave (il chiamante e' stato rieseguito dopo un arresto
fra la prenotazione e la propria registrazione), il controllo riconosce che la riga esiste gia' e
restituisce 79: MAI una seconda prenotazione per lo stesso tentativo. Una chiave gia' presente per un
agente diverso, duplicata, o un registro che non si riesce a leggere per intero rifiuta con 78 (non si
puo' escludere l'esistenza della chiave: fallisce chiuso). Un limite non positivo nella configurazione e'
una revoca, non un tetto raggiunto: 78, non 75.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import time
from pathlib import Path

FINESTRE = {"ora": 3600, "giorno": 86400, "settimana": 7 * 86400}


def conteggi(reg: Path, agente: str, now: float) -> dict:
    c = {k: 0 for k in FINESTRE}
    if reg.exists():
        for line in reg.read_text(encoding="utf-8", errors="replace").split("\n"):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                ts = float(r["ts"]) if isinstance(r, dict) else None
                chi = r.get("agente") if isinstance(r, dict) else None
            except (ValueError, KeyError, TypeError):
                ts, chi = None, agente
            if chi != agente:
                continue
            for k, s in FINESTRE.items():
                if ts is None or now - ts < s:   # illeggibile = conteggiato (fallisce in chiuso)
                    c[k] += 1
    return c


def cerca_chiave(reg: Path, chiave: str) -> tuple[list[dict], bool]:
    """Righe del registro la cui 'chiave' corrisponde esattamente, e se almeno una riga era illeggibile
    (in tal caso non si puo' escludere che fosse proprio questa chiave: il chiamante deve fallire chiuso)."""
    trovate, illeggibile = [], False
    if reg.exists():
        for line in reg.read_text(encoding="utf-8", errors="replace").split("\n"):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError:
                illeggibile = True
                continue
            if not isinstance(r, dict):
                illeggibile = True
                continue
            if r.get("chiave") == chiave:
                trovate.append(r)
    return trovate, illeggibile


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("azione", choices=["prenota", "stato"])
    p.add_argument("agente", nargs="?")
    p.add_argument("--limiti", required=True)
    p.add_argument("--registro", required=True)
    p.add_argument("--chiave-intento", dest="chiave_intento", default=None)
    a = p.parse_args()
    try:
        limiti = json.loads(Path(a.limiti).read_text())
    except (OSError, ValueError) as e:
        print(f"slab_budget: limiti non leggibili ({e}): avvio rifiutato", file=sys.stderr)
        return 78
    reg = Path(a.registro)
    reg.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = time.time()
    if a.azione == "stato":
        print(json.dumps({ag: {"usati": conteggi(reg, ag, now), "limiti": lim} for ag, lim in limiti.items()}))
        return 0
    lim = limiti.get(a.agente)
    if not isinstance(lim, dict):
        print(f"slab_budget: nessun limite per '{a.agente}': avvio rifiutato", file=sys.stderr)
        return 78
    # rilievo D10/D11 (revisione indipendente aggiuntiva, PR #27, commento #7921608989, 21/12,
    # sulla #24), prima difesa: una chiave di limite non riconosciuta (es. "ore" invece di "ora",
    # un refuso) veniva ignorata in silenzio da `k in FINESTRE` sotto, applicando ZERO tetto su
    # quella finestra invece di rifiutare l'avvio - esattamente il contrario del "fallisce chiuso"
    # dichiarato in cima al file. Un valore non intero (es. una stringa) alzava invece un
    # ValueError non gestito da int(lim[k]) piu' sotto: traceback grezzo ed exit code 1, non il 78
    # documentato. Entrambe corrette qui, PRIMA di qualunque controllo che dipenda da `lim`: una
    # configurazione che non si riesce a interpretare per intero (chiave sconosciuta o valore non
    # intero) e' trattata come assente (fallisce chiuso), mai come "nessun tetto su questa voce".
    non_riconosciute = [k for k in lim if k not in FINESTRE]
    if non_riconosciute:
        print(f"slab_budget: chiave di limite non riconosciuta per '{a.agente}': {non_riconosciute} "
              "(nessuna di 'ora'/'giorno'/'settimana': avvio rifiutato, non un tetto assente su quella voce)",
              file=sys.stderr)
        return 78
    try:
        valori = {k: int(lim[k]) for k in FINESTRE if k in lim}
    except (TypeError, ValueError) as e:
        print(f"slab_budget: limite non numerico per '{a.agente}' ({e}): avvio rifiutato", file=sys.stderr)
        return 78
    with open(reg.with_suffix(".lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        trovate = []
        if a.chiave_intento:
            trovate, illeggibile = cerca_chiave(reg, a.chiave_intento)
            if illeggibile and not trovate:
                # una riga non si e' potuta leggere per intero: non si puo' escludere che fosse questa
                # chiave, quindi non si puo' dire con certezza se sia nuova. Fallisce chiuso (LEZ-014).
                print(f"slab_budget: registro illeggibile, chiave '{a.chiave_intento}' non verificabile: avvio rifiutato",
                      file=sys.stderr)
                return 78
            if len(trovate) > 1 or (len(trovate) == 1 and trovate[0].get("agente") != a.agente):
                print(f"slab_budget: chiave '{a.chiave_intento}' duplicata o di un altro agente: avvio rifiutato",
                      file=sys.stderr)
                return 78
        # rilievo D11, seconda difesa: la revoca (limite non positivo) va verificata SEMPRE, non
        # solo quando non esiste ancora una prenotazione per questa chiave. Prima, una chiave gia'
        # concessa (riuso per una ripetizione dello stesso tentativo) restituiva 79 anche dopo che
        # il proprietario aveva revocato il tetto nel frattempo: la revoca e' una decisione del
        # proprietario che deve valere subito per OGNI chiamata successiva, concessione preesistente
        # inclusa, non solo per una prenotazione nuova. Controllata anche quando --chiave-intento
        # non e' passato affatto (i vecchi chiamanti deploy/bin/claude e deploy/bin/codex, che non
        # la usano): prima di questa correzione, per loro una revoca appariva come "quota raggiunta"
        # (75, un ritardo) invece che come "revocato" (78, decisione del proprietario), perche' il
        # controllo esisteva solo dentro il ramo `if a.chiave_intento`.
        if any(v <= 0 for v in valori.values()):
            print(f"slab_budget: limite non positivo per '{a.agente}' (revocato): avvio rifiutato", file=sys.stderr)
            return 78
        if a.chiave_intento and len(trovate) == 1:
            # stesso agente, stessa chiave: prenotazione preesistente. Il chiamante la riusa per
            # ricostruire il proprio stato, MAI una nuova autorizzazione di avvio.
            return 79
        c = conteggi(reg, a.agente, now)
        superati = [k for k in valori if c[k] >= valori[k]]
        if superati:
            print(f"slab_budget: limite di avvii raggiunto per {a.agente} ({', '.join(superati)}): {c}", file=sys.stderr)
            return 75
        riga = {"ts": now, "agente": a.agente, "pid": os.getppid()}
        if a.chiave_intento:
            riga["chiave"] = a.chiave_intento
        with open(reg, "a") as f:
            f.write(json.dumps(riga) + "\n")
            f.flush(); os.fsync(f.fileno())
    return 0


if __name__ == "__main__":
    sys.exit(main())

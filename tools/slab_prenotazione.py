#!/usr/bin/env python3
"""slab_prenotazione - prenotazione di un incarico su GitHub, perche' due sessioni non lavorino
mai in parallelo sullo stesso incarico senza accorgersene (incarico #45).

Portato invariato da /home/claude/s-lab-prova, tools/slab_prenotazione.py
(ramo claude/70-consolidamento-ondata-due), per riuso in s-lab-ponte-2
(lacuna #5 della verifica indipendente del 22/12: il pattern compare-and-
swap via ref git qui sotto e' esattamente quello che mancava nella bozza
di inoltro host->fork, dove tools/inoltro_verdetti_host.py lo riusa per
scrivere lo stato senza mai sovrascrivere o perdere un verdetto arrivato in
concorrenza). Logica identica, nessuna reinvenzione; solo il default di
'--repo' sotto e' cambiato (era s-lab-prova, qui s-lab-ponte-2) perche' e'
un parametro di configurazione, non logica.

Origine: durante l'incarico sulla PR #24, due sessioni (questa e un'altra, in parallelo) hanno
corretto gli stessi difetti (D10/D11) sullo stesso branch nello stesso momento, scoperto solo al
momento del 'git push' (respinto, non fast-forward). Nessun danno in quel caso, ma solo perche'
le due sessioni avevano toccato righe diverse abbastanza da far fallire il push invece di un merge
automatico silenzioso: con file diversi dello stesso incarico, una collisione simile potrebbe non
dare alcun segnale a nessuna delle due sessioni (vedi LEZ-032, registrato su questo stesso
incidente). Questo modulo chiude quella falla con un meccanismo esplicito, non con una convenzione
scritta soltanto in CLAUDE.md (che nessuna sessione e' obbligata a controllare prima di cominciare).

Principio: un "ref" di git dedicato per incarico (slab-lock/incarico-<id>), mai un ramo di lavoro.
Ogni commit su quel ref e' uno stato ("attivo" o "libero"): prenotare e rilasciare sono entrambi
un'aggiunta in avanti (fast-forward), mai una riscrittura o una cancellazione del ref. Questo e'
voluto, non solo per prudenza: in questo ambiente la cancellazione di un ref remoto e' bloccata dal
proxy di rete per cui gira questa sessione (verificato: sia 'git push --delete' sia l'API REST
rispondono 403, "Write access ... is not permitted"), coerente con la regola gia' in CLAUDE.md di
non cancellare mai rami. Un disegno basato sulla cancellazione del ref sarebbe quindi per forza
rotto in questo ambiente; questo invece funziona comunque, e in piu' lascia una traccia leggibile
(git log sul ref) di chi ha tenuto l'incarico e quando, utile di suo.

Una spinta per CREARE un ref che non esiste ancora, o per farlo avanzare in modo veloce (il
genitore del nuovo commit e' esattamente la punta attuale del ref), e' un'operazione che git/GitHub
serializzano da soli: due spinte concorrenti che partono dalla STESSA punta non possono avere
successo entrambe (la seconda viene sempre respinta, perche' la punta e' gia' avanzata nel
frattempo) - lo stesso principio che ha gia' fermato, in modo utile, un push diretto di questa
sessione sulla PR #24. Verificato con una corsa reale a 10 sessioni concorrenti sullo stesso
incarico, su un repository locale: sempre esattamente una vincitrice.

Uso:
  slab_prenotazione.py prenota <incarico> --sessione <id> [--motivo TESTO] [--repo URL]
      0 prenotato; 2 gia' prenotato da un'altra sessione (dettagli su stderr); 3 errore di rete/git
  slab_prenotazione.py rilascia <incarico> --sessione <id> [--forza] [--repo URL]
      0 rilasciato (o gia' libero: idempotente); 2 e' di un'altra sessione e --forza non e' stato
      dato; 3 errore di rete/git
  slab_prenotazione.py stato [--incarico <incarico>] [--repo URL]
      elenca le prenotazioni ATTIVE (una, o tutte se --incarico non e' dato), in JSON su stdout

--forza (solo per 'rilascia'): rompe la prenotazione di un'ALTRA sessione. Va usata solo dopo aver
gia' controllato con il proprietario che quella sessione sia davvero abbandonata (un lavoro in
sospeso da ore puo' ancora essere legittimo, non solo bloccato): questo modulo stampa l'eta' della
prenotazione per aiutare quella decisione, ma non la prende al posto di chi lo chiama.

LIMITE DICHIARATO: questo e' un meccanismo di CORTESIA fra sessioni che lo rispettano, non un
blocco imposto da GitHub stesso (nessun permesso di scrittura viene tolto a chi ignora questo
comando ed entra comunque su un incarico prenotato - non e' questo lo scopo: lo scopo e' che chi
SEGUE il protocollo descritto qui sotto non cominci mai a lavorare senza prima controllare). Perche'
serva, ogni sessione deve chiamare 'prenota' prima di aprire un worktree/ramo per un incarico, e
'rilascia' quando la richiesta di modifica e' aperta o il lavoro e' abbandonato. Questo modulo non
puo' imporlo da solo: l'aggiunta di questo passo al protocollo descritto in CLAUDE.md resta una
proposta separata per il proprietario (CLAUDE.md e' un percorso protetto, PROPRIETARIO.md punto 5),
non applicata da questa sessione.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager

PREFISSO_REF = "refs/heads/slab-lock/incarico-"
PATTERN_INCARICO = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


class ErroreUso(Exception):
    pass


class ErroreRete(Exception):
    pass


def _nome_valido(incarico: str) -> None:
    if not PATTERN_INCARICO.match(incarico):
        raise ErroreUso(
            f"id incarico non valido: {incarico!r} (solo lettere, cifre, '_', '.', '-', 1-80 caratteri; "
            "e' il nome che finisce nel ref di prenotazione, deve restare uno shell/git token innocuo)"
        )


def _ref(incarico: str) -> str:
    return PREFISSO_REF + incarico


@contextmanager
def _area_di_lavoro():
    """Un repository git usa-e-getta in cui eseguire ogni comando: questo modulo deve poter
    funzionare da QUALUNQUE cartella di chi chiama (anche prima che esista un worktree per
    l'incarico: e' proprio il punto, prenotare prima di cominciare), senza dipendere dallo stato
    del repository di chi chiama ne' lasciarci alcuna traccia."""
    with tempfile.TemporaryDirectory(prefix="slab_prenotazione_") as tmp:
        r = subprocess.run(["git", "init", "-q"], cwd=tmp, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise ErroreRete(f"init del repository usa-e-getta fallito: {r.stderr.strip()}")
        for chiave, valore in (("user.email", "slab-prenotazione@localhost"), ("user.name", "slab-prenotazione")):
            subprocess.run(["git", "config", chiave, valore], cwd=tmp, capture_output=True, text=True, timeout=30)
        yield tmp


def _git(area: str, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, timeout=30, cwd=area)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ErroreRete(f"errore eseguendo git {' '.join(args)}: {e}") from e


def _leggi_ref(area: str, repo: str, incarico: str) -> dict | None:
    """None se il ref non esiste ancora (incarico mai prenotato in passato). Altrimenti il
    contenuto JSON del messaggio dell'ULTIMO commit sul ref (lo stato attuale: attivo o libero),
    con in piu' 'eta_secondi', lo sha del commit e, per un push successivo, il suo sha come
    genitore atteso (fast-forward)."""
    ref = _ref(incarico)
    r = _git(area, "ls-remote", repo, ref)
    if r.returncode != 0:
        raise ErroreRete(f"ls-remote fallito ({r.returncode}): {r.stderr.strip()}")
    riga = r.stdout.strip()
    if not riga:
        return None
    sha = riga.split()[0]
    r2 = _git(area, "fetch", "-q", repo, ref)
    if r2.returncode != 0:
        raise ErroreRete(f"fetch della prenotazione fallito: {r2.stderr.strip()}")
    r3 = _git(area, "log", "-1", "--format=%B", "FETCH_HEAD")
    if r3.returncode != 0:
        raise ErroreRete(f"lettura del messaggio di prenotazione fallita: {r3.stderr.strip()}")
    try:
        d = json.loads(r3.stdout.strip())
    except ValueError:
        # uno stato scritto da uno strumento diverso, o corrotto: trattato come attivo (di
        # un'identita' sconosciuta) e illeggibile - fallisce chiuso, non si puo' dire che sia libero.
        d = {"stato": "attivo", "sessione": None, "motivo": None, "quando": None}
    d["sha"] = sha
    if d.get("quando"):
        try:
            quando = datetime.datetime.fromisoformat(d["quando"])
            d["eta_secondi"] = (datetime.datetime.now(datetime.timezone.utc) - quando).total_seconds()
        except ValueError:
            d["eta_secondi"] = None
    else:
        d["eta_secondi"] = None
    return d


def _avanza_ref(area: str, repo: str, incarico: str, genitore: str | None, corpo: dict) -> subprocess.CompletedProcess:
    """Aggiunge un nuovo stato in fast-forward: 'genitore' e' lo sha gia' letto come punta attuale
    del ref (None se il ref non esiste ancora, primo commit). Il nuovo commit deve avere DAVVERO
    'genitore' come proprio genitore (non un commit orfano): solo cosi' la spinta che segue e' un
    vero avanzamento in fast-forward del ref esistente, e git/GitHub la respingono da soli se
    qualcun altro ha gia' spostato la punta nel frattempo (compare-and-swap reale, non solo un
    controllo-poi-agisci con una finestra aperta)."""
    if genitore is not None:
        rf = _git(area, "fetch", "-q", repo, genitore)
        if rf.returncode != 0:
            raise ErroreRete(f"fetch del genitore fallito: {rf.stderr.strip()}")
        rco = _git(area, "checkout", "-q", "FETCH_HEAD")
        if rco.returncode != 0:
            raise ErroreRete(f"checkout del genitore fallito: {rco.stderr.strip()}")
    rc = _git(area, "commit", "--allow-empty", "-q", "-m", json.dumps(corpo, ensure_ascii=False))
    if rc.returncode != 0:
        raise ErroreRete(f"creazione del commit fallita: {rc.stderr.strip()}")
    r = _git(area, "rev-parse", "HEAD")
    if r.returncode != 0:
        raise ErroreRete(f"lettura dello sha fallita: {r.stderr.strip()}")
    sha = r.stdout.strip()
    if genitore is not None:
        rv = _git(area, "merge-base", "--is-ancestor", genitore, sha)
        if rv.returncode != 0:
            raise ErroreRete(f"verifica interna fallita: il nuovo commit non discende dal genitore atteso {genitore}")
    return _git(area, "push", repo, f"{sha}:{_ref(incarico)}")


def cmd_prenota(a, area: str) -> int:
    _nome_valido(a.incarico)
    esistente = _leggi_ref(area, a.repo, a.incarico)
    if esistente is not None and esistente.get("stato") == "attivo":
        if esistente.get("sessione") == a.sessione:
            print(f"gia' prenotato da QUESTA sessione ({a.sessione}): nessuna nuova prenotazione necessaria")
            return 0
        eta = f"{esistente['eta_secondi']/3600:.1f}h fa" if esistente.get("eta_secondi") is not None else "eta' sconosciuta"
        print(f"incarico '{a.incarico}' gia' prenotato da un'altra sessione: "
              f"sessione={esistente.get('sessione')!r} motivo={esistente.get('motivo')!r} "
              f"quando={esistente.get('quando')!r} ({eta})", file=sys.stderr)
        return 2
    corpo = {
        "incarico": a.incarico, "stato": "attivo", "sessione": a.sessione, "motivo": a.motivo,
        "quando": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    genitore = esistente["sha"] if esistente is not None else None
    # Creare il ref, o farlo avanzare dalla punta appena letta: se un'altra sessione lo crea o lo fa
    # avanzare nello stesso istante, questa spinta viene respinta da git/GitHub (vedi _avanza_ref).
    rp = _avanza_ref(area, a.repo, a.incarico, genitore, corpo)
    if rp.returncode != 0:
        # Non ci si affida al testo esatto dell'errore di git (varia per versione/trasporto). Si
        # ricontrolla invece lo stato reale del ref: se ora e' 'attivo' per qualcun altro, la corsa
        # e' stata persa, qualunque fosse il messaggio esatto di git.
        ricontrollo = _leggi_ref(area, a.repo, a.incarico)
        if ricontrollo is not None and ricontrollo.get("stato") == "attivo" and ricontrollo.get("sessione") != a.sessione:
            print(f"incarico '{a.incarico}': un'altra sessione lo ha prenotato nello stesso istante "
                  f"(persa la corsa, ora tenuto da {ricontrollo.get('sessione')!r}): riprovare 'stato' "
                  "per vedere chi lo tiene ora", file=sys.stderr)
            return 2
        raise ErroreRete(f"push della prenotazione fallito: {rp.stderr.strip()}")
    print(f"prenotato: incarico '{a.incarico}' per la sessione {a.sessione!r}")
    return 0


def cmd_rilascia(a, area: str) -> int:
    _nome_valido(a.incarico)
    esistente = _leggi_ref(area, a.repo, a.incarico)
    if esistente is None or esistente.get("stato") != "attivo":
        print(f"incarico '{a.incarico}' gia' libero: nulla da rilasciare")
        return 0
    if esistente.get("sessione") != a.sessione and not a.forza:
        eta = f"{esistente['eta_secondi']/3600:.1f}h fa" if esistente.get("eta_secondi") is not None else "eta' sconosciuta"
        print(f"la prenotazione di '{a.incarico}' e' di un'altra sessione "
              f"(sessione={esistente.get('sessione')!r}, da {eta}): non rilasciata. "
              "Usare --forza solo dopo aver controllato con il proprietario che sia davvero abbandonata.",
              file=sys.stderr)
        return 2
    if esistente.get("sessione") != a.sessione:
        print(f"ATTENZIONE: si sta rilasciando con --forza una prenotazione di un'altra sessione "
              f"(sessione={esistente.get('sessione')!r})", file=sys.stderr)
    corpo = {
        "incarico": a.incarico, "stato": "libero", "sessione": None,
        "motivo": f"rilasciato da {a.sessione!r}" + (" (--forza)" if esistente.get("sessione") != a.sessione else ""),
        "quando": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    rd = _avanza_ref(area, a.repo, a.incarico, esistente["sha"], corpo)
    if rd.returncode != 0:
        raise ErroreRete(f"rilascio fallito (forse un'altra spinta e' arrivata nello stesso istante, riprovare "
                          f"dopo un nuovo controllo con 'stato'): {rd.stderr.strip()}")
    print(f"rilasciato: incarico '{a.incarico}'")
    return 0


def cmd_stato(a, area: str) -> int:
    r = _git(area, "ls-remote", a.repo, f"{PREFISSO_REF}*")
    if r.returncode != 0:
        raise ErroreRete(f"ls-remote fallito: {r.stderr.strip()}")
    incarichi = []
    for riga in r.stdout.splitlines():
        if not riga.strip():
            continue
        _, ref = riga.split(None, 1)
        incarichi.append(ref[len(PREFISSO_REF):])
    if a.incarico:
        incarichi = [i for i in incarichi if i == a.incarico]
    risultato = {}
    for i in incarichi:
        stato = _leggi_ref(area, a.repo, i)
        if stato is not None and stato.get("stato") == "attivo":
            risultato[i] = stato
    print(json.dumps(risultato, ensure_ascii=False, indent=1))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--repo", default="https://github.com/SLab-Direzione/s-lab-ponte-2",
                    help="URL o percorso del repository remoto (default: s-lab-ponte-2)")
    sp = p.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("prenota"); s.add_argument("incarico"); s.add_argument("--sessione", required=True)
    s.add_argument("--motivo", default=None); s.set_defaults(f=cmd_prenota)
    s = sp.add_parser("rilascia"); s.add_argument("incarico"); s.add_argument("--sessione", required=True)
    s.add_argument("--forza", action="store_true"); s.set_defaults(f=cmd_rilascia)
    s = sp.add_parser("stato"); s.add_argument("--incarico", default=None); s.set_defaults(f=cmd_stato)
    a = p.parse_args(argv)
    try:
        with _area_di_lavoro() as area:
            return a.f(a, area)
    except ErroreUso as e:
        print(f"ERRORE: {e}", file=sys.stderr)
        return 2
    except ErroreRete as e:
        print(f"ERRORE DI RETE: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())

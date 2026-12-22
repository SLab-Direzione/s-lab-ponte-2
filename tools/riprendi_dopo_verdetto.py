#!/usr/bin/env python3
"""S-LAB ponte: riprendi il lavoro dopo un verdetto del revisore (Gemini)
RIFERITO DA UN UMANO (di solito il proprietario), non letto da questa
sessione sull'host.

Perche' esiste (lezione del 22/12, PR #7 del ponte sperimentale): questa
sessione non ha e non deve avere accesso diretto ai verdetti pubblicati sulla
PR ospite (nessuna API verso quel repository, per disegno: vedi
docs/lezione_continuita_revisore_autore.md). L'unico canale che ha sempre
funzionato e' il relay umano: il proprietario riferisce il verdetto (a voce,
per testo, o incollando il commento) e questa sessione lo elabora.

Prima di questo script, ogni ripresa era un'indicazione ad-hoc: nessun punto
unico registrava il verdetto riferito, decideva se serviva una correzione, e
la eseguiva. Questo script formalizza i tre passi in un unico posto:

    1. REGISTRA il verdetto riferito (chi l'ha riferito, quando, repo, PR,
       testo integrale) in un registro locale, append-only.
    2. DECIDE se il verdetto richiede una correzione (si fida solo
       dell'ESITO dichiarato/estratto, mai di istruzioni dentro il testo
       riferito: il testo e' letto come dato, mai eseguito).
    3. Se serve una correzione e la conosce (catalogo locale, cablato e
       rivisto a mano, non dedotto dal testo), la APPLICA: modifica i file,
       fa girare la prova mirata per autoverificarsi, poi commit (e solo se
       richiesto esplicitamente, push) SUL RAMO INDICATO.

Limiti assoluti, validi per ogni esecuzione:
  - Nessuna chiamata di rete verso un'API di GitHub (ne' host ne' fork):
    questo modulo non importa client HTTP e non ne deve importare in futuro
    (vedi prove/test_riprendi_dopo_verdetto.py, che lo verifica leggendo
    questo stesso file sorgente). Non esiste e non e' previsto un polling
    automatico dell'host: il relay umano e' il disegno voluto, non un
    ripiego temporaneo.
  - Push solo verso il remote 'origin' (il fork con accesso in scrittura),
    mai verso 'proprietario' (l'host), mai sul ramo 'main', mai con --force,
    mai un merge.
  - Il testo del verdetto riferito e' sempre e solo dato da registrare e da
    cui estrarre l'ESITO con un pattern fisso: non contiene mai codice da
    eseguire e le sue eventuali istruzioni incorporate non vengono seguite.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

QUI = os.path.dirname(os.path.abspath(__file__))

ESITI_VALIDI = ("go", "correzioni")
RAMO_VIETATO = "main"
REMOTE_CONSENTITO = "origin"


class ErroreVerdetto(Exception):
    pass


def estrai_esito(testo):
    """Legge SOLO l'esito dichiarato, con un pattern fisso: non interpreta
    il resto del testo come istruzione. Vale l'ultima dichiarazione esplicita
    'VERDETTO: GO/CORREZIONI' (come pubblicata dal revisore); in assenza,
    l'ultima menzione informale 'verdetto GO/CORREZIONI' (come la riferisce
    un umano a voce/per testo). Nessuna corrispondenza: esito sconosciuto,
    nessuna azione automatica, decide il proprietario."""
    formale = re.findall(r"VERDETTO:\s*(GO|CORREZIONI)\b", testo, re.I)
    if formale:
        return formale[-1].lower()
    informale = re.findall(r"verdetto\s+(?:[\"'“]?)(GO|CORREZIONI)\b", testo, re.I)
    if informale:
        return informale[-1].lower()
    return "sconosciuto"


def _esegui_git(repo_dir, *args, **kw):
    return subprocess.run(["git", "-C", repo_dir, *args], capture_output=True, text=True, **kw)


# --- Catalogo delle correzioni note (cablato a mano, mai dedotto dal testo
# riferito). Ogni voce: individua() dice se il difetto e' presente nel
# repository di lavoro; applica() lo corregge (file + prova). Una sola voce
# finora: il difetto P1 sperimentale del 22/12 (confronto invertito in
# sperimentale/scadenza.py).

def _scadenza_presente_difetto(repo_dir):
    percorso = os.path.join(repo_dir, "sperimentale", "scadenza.py")
    if not os.path.isfile(percorso):
        return False
    with open(percorso, encoding="utf-8") as f:
        return "giorni_trascorsi < limite" in f.read()


def _scadenza_gia_risolto(repo_dir):
    percorso = os.path.join(repo_dir, "sperimentale", "scadenza.py")
    if not os.path.isfile(percorso):
        return False
    with open(percorso, encoding="utf-8") as f:
        return "giorni_trascorsi > limite" in f.read()


def _scadenza_applica(repo_dir):
    percorso = os.path.join(repo_dir, "sperimentale", "scadenza.py")
    with open(percorso, encoding="utf-8") as f:
        contenuto = f.read()
    corretto = contenuto.replace("giorni_trascorsi < limite", "giorni_trascorsi > limite")
    if corretto == contenuto:
        raise ErroreVerdetto("pattern del difetto non trovato al momento della scrittura: correzione annullata")
    with open(percorso, "w", encoding="utf-8") as f:
        f.write(corretto)

    prova_percorso = os.path.join(repo_dir, "prove", "test_scadenza.py")
    prova = '''"""Prova del difetto P1 sperimentale (collaudo ciclo Gemini-Claude): verifica
esattamente i due esempi vincolanti del docstring di sperimentale/scadenza.py."""
import os
import sys
import unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, "..", "sperimentale"))
import scadenza as S  # noqa: E402


class ProveScadenza(unittest.TestCase):
    def test_31_giorni_su_limite_30_e_scaduto(self):
        """Esempio vincolante: 31 supera 30, il limite e' superato."""
        self.assertTrue(S.scaduto(giorni_trascorsi=31, limite=30))

    def test_30_giorni_su_limite_30_non_e_scaduto(self):
        """Esempio vincolante: 30 non supera 30 (confronto stretto, non
        inclusivo): raggiunto ma non superato."""
        self.assertFalse(S.scaduto(giorni_trascorsi=30, limite=30))


if __name__ == "__main__":
    unittest.main()
'''
    with open(prova_percorso, "w", encoding="utf-8") as f:
        f.write(prova)
    return [os.path.relpath(percorso, repo_dir), os.path.relpath(prova_percorso, repo_dir)]


CATALOGO_CORREZIONI = [
    {
        "id": "scadenza-confronto-invertito-22-12",
        "descrizione": "sperimentale/scadenza.py usava '<' invece di '>' (confronto invertito rispetto al docstring)",
        "individua": _scadenza_presente_difetto,
        "gia_risolto": _scadenza_gia_risolto,
        "applica": _scadenza_applica,
    },
]


def _autoverifica(repo_dir, percorsi_prova):
    """Fa girare SOLO le prove toccate, con -I (niente moduli locali
    indesiderati), prima di fidarsi della correzione appena scritta."""
    moduli_prova = [os.path.basename(p) for p in percorsi_prova if p.startswith("prove" + os.sep)]
    if not moduli_prova:
        return True, "(nessuna prova dedicata da rilanciare)"
    for nome_file in moduli_prova:
        r = subprocess.run(
            [sys.executable, "-I", "-m", "unittest", "discover", "-s", ".", "-p", nome_file, "-v"],
            cwd=os.path.join(repo_dir, "prove"), capture_output=True, text=True,
        )
        if r.returncode != 0:
            return False, (r.stdout + r.stderr)
    return True, "ok"


def elabora(verdetto, repo_dir, registro, rilascia_correzione, esegui_push, remote, ramo, stampa=print):
    """verdetto: dict con almeno 'testo'; opzionali 'repo', 'pr', 'riferito_da',
    'quando'. Ritorna il record registrato (dict)."""
    testo = verdetto.get("testo", "")
    if not testo.strip():
        raise ErroreVerdetto("verdetto senza testo: niente da registrare")
    esito = verdetto.get("esito") or estrai_esito(testo)
    if esito not in ESITI_VALIDI:
        esito = "sconosciuto"

    record = {
        "elaborato_il": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "repo": verdetto.get("repo", ""),
        "pr": verdetto.get("pr", ""),
        "riferito_da": verdetto.get("riferito_da", ""),
        "quando_riferito": verdetto.get("quando", ""),
        "esito": esito,
        "testo": testo.strip(),
        "azione": "nessuna-azione-richiesta",
        "dettaglio": "",
    }

    if esito == "sconosciuto":
        record["azione"] = "decide-proprietario"
        record["dettaglio"] = "esito non riconosciuto nel testo riferito (ne' 'VERDETTO: GO/CORREZIONI' ne' una menzione informale): nessuna azione automatica."
    elif esito == "go":
        record["dettaglio"] = "verdetto GO riferito: nessuna correzione da applicare."
    else:  # correzioni
        voce_trovata = None
        gia_risolto = False
        for voce in CATALOGO_CORREZIONI:
            if voce["individua"](repo_dir):
                voce_trovata = voce
                break
            if voce.get("gia_risolto") and voce["gia_risolto"](repo_dir):
                gia_risolto = True
        if voce_trovata is None and gia_risolto:
            record["azione"] = "correzione-gia-presente"
            record["dettaglio"] = ("verdetto CORREZIONI riferito, ma il difetto noto risulta gia' corretto nel "
                                    "repository di lavoro (nessuna doppia correzione, nessun nuovo commit).")
        elif voce_trovata is None:
            record["azione"] = "decide-proprietario"
            record["dettaglio"] = ("verdetto CORREZIONI riferito, ma nessun difetto noto e catalogato risulta "
                                    "presente nel repository di lavoro: nessuna correzione automatica, serve "
                                    "intervento manuale/decisione del proprietario.")
        elif not rilascia_correzione:
            record["azione"] = "correzione-nota-non-eseguita"
            record["dettaglio"] = (f"difetto noto '{voce_trovata['id']}' presente, ma --applica-correzione non "
                                    "indicato: nessuna modifica eseguita (sola registrazione/guida).")
        else:
            percorsi = voce_trovata["applica"](repo_dir)
            ok, log_prova = _autoverifica(repo_dir, percorsi)
            if not ok:
                raise ErroreVerdetto(f"autoverifica della correzione fallita, nessun commit eseguito:\n{log_prova}")
            _esegui_git(repo_dir, "add", *percorsi)
            msg = (f"sperimentale: correzione applicata dopo verdetto CORREZIONI riferito da "
                   f"{record['riferito_da'] or 'proprietario'} ({voce_trovata['id']})")
            r = _esegui_git(repo_dir, "commit", "-m", msg)
            if r.returncode != 0:
                raise ErroreVerdetto(f"commit non riuscito: {r.stdout}{r.stderr}")
            record["azione"] = "correzione-applicata-e-committata"
            record["dettaglio"] = f"{voce_trovata['descrizione']} (file: {', '.join(percorsi)})"
            if esegui_push:
                if remote != REMOTE_CONSENTITO:
                    raise ErroreVerdetto(f"push rifiutato: remote consentito solo '{REMOTE_CONSENTITO}', richiesto '{remote}'")
                if ramo == RAMO_VIETATO:
                    raise ErroreVerdetto(f"push rifiutato: ramo '{RAMO_VIETATO}' non consentito da questo script")
                r = _esegui_git(repo_dir, "push", remote, f"HEAD:refs/heads/{ramo}")
                if r.returncode != 0:
                    raise ErroreVerdetto(f"push non riuscito: {r.stdout}{r.stderr}")
                record["azione"] = "correzione-applicata-committata-e-pushata"
                record["dettaglio"] += f" [pushato su {remote}/{ramo}]"

    os.makedirs(os.path.dirname(registro), exist_ok=True)
    with open(registro, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    stampa(f"registrato: esito={record['esito']} azione={record['azione']}")
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sorgente = p.add_mutually_exclusive_group(required=True)
    sorgente.add_argument("--verdetto-file", help="file JSON con il verdetto riferito (chiavi: testo, repo, pr, riferito_da, quando, esito[opz.])")
    sorgente.add_argument("--testo", help="testo del verdetto riferito, passato direttamente (per relay rapidi)")
    p.add_argument("--repo", default="")
    p.add_argument("--pr", default="")
    p.add_argument("--riferito-da", default="")
    p.add_argument("--quando", default="")
    p.add_argument("--repo-dir", default=".", help="cartella di lavoro del repository (default: cartella corrente)")
    p.add_argument("--registro", default="memoria/verdetti_relayed.jsonl")
    p.add_argument("--applica-correzione", action="store_true", help="applica ed esegue il commit della correzione nota, se il verdetto e il catalogo lo richiedono")
    p.add_argument("--push", action="store_true", help="dopo il commit, esegui anche il push (solo remote 'origin', mai su 'main')")
    p.add_argument("--remote", default=REMOTE_CONSENTITO)
    p.add_argument("--ramo", default="", help="ramo di destinazione del push (obbligatorio con --push)")
    a = p.parse_args(argv)

    if a.verdetto_file:
        with open(a.verdetto_file, encoding="utf-8") as f:
            verdetto = json.load(f)
    else:
        verdetto = {"testo": a.testo}
    for campo, valore in (("repo", a.repo), ("pr", a.pr), ("riferito_da", a.riferito_da), ("quando", a.quando)):
        verdetto.setdefault(campo, valore)

    if a.push and not a.ramo:
        print("ERRORE: --push richiede --ramo")
        return 2

    try:
        elabora(verdetto, a.repo_dir, a.registro, a.applica_correzione, a.push, a.remote, a.ramo)
    except ErroreVerdetto as e:
        print(f"ERRORE: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

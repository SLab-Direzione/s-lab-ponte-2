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

RINFORZATO il 22/12 dopo la revisione indipendente di ChatGPT sulla prima
versione (GO a proseguire, NO-GO all'installazione cosi' com'era): questa
versione RIUSA, non reinventa, i meccanismi gia' maturi di
`/home/claude/s-lab-prova` (letti in sola lettura, mai modificati) e quello
gia' presente in questo stesso repository:

  - `tools/slab_stop.py` (portato invariato): arresto di emergenza, "nel
    dubbio, fermo", controllato PRIMA di qualunque azione.
  - `tools/slab_budget.py` (portato invariato): tetto esplicito e autonomo
    sulle correzioni applicate (finestre ora/giorno/settimana), indipendente
    dal limite di Gemini (MAX_REVISIONI in tools/revisore_esterno.py).
  - `tools/slab_registro.py` (portato invariato): registro a catena SHA-256,
    append-only, al posto di un JSONL semplice.
  - `tools/revisore_esterno.py` (gia' qui, non duplicato): il marcatore/firma
    HMAC usato per verificare DAVVERO un verdetto riferito, quando il
    proprietario fornisce anche il testo grezzo del commento e (solo lui,
    dalla propria macchina) la chiave di firma — mai questa sessione.
  - Il pattern "marcatore per identificativo" di `tools/slab_custode_registro.py`
    (NON portato per intero: dipende da tools/slab_continuita.py, che non
    esiste in questo repository; il pattern — un file che attesta "gia'
    fatto", mai una rilettura del solo contenuto — e' adattato qui sotto in
    `_percorso_marcatore`/`_gia_registrato`).
  - Un lock di file (`fcntl.flock`, stesso principio di slab_budget.py) che
    serializza l'intera sequenza decidi/applica/commit/push/registra contro
    esecuzioni concorrenti sulla stessa cartella di stato.

Tre passi, in un unico posto formalizzato:

    1. REGISTRA il verdetto riferito nel registro a catena di
       tools/slab_registro.py (mai un JSONL semplice).
    2. DECIDE se il verdetto richiede una correzione, leggendo SOLO l'esito
       dichiarato/estratto (mai istruzioni dentro il testo riferito), e SOLO
       se repo/PR/testa sono quelli dichiarati esplicitamente (mai dedotti
       dal solo testo libero).
    3. Se serve una correzione nota e catalogata, e lo STOP non e' attivo, e
       la quota lo consente, e non e' gia' stata fatta (marcatore
       per-identificativo, non una rilettura del contenuto): la APPLICA,
       autoverifica, commit, e solo su richiesta esplicita push.

Limiti assoluti, validi per ogni esecuzione:
  - Nessuna chiamata di rete verso un'API di GitHub (ne' host ne' fork):
    questo modulo non importa client HTTP (vedi
    prove/test_riprendi_dopo_verdetto.py, che lo verifica leggendo il
    sorgente). Non esiste e non e' previsto un polling automatico
    dell'host: il relay umano resta il disegno voluto.
  - La chiave di firma HMAC (se usata per verificare un testo grezzo) viene
    letta SOLO da un file locale che il chiamante fornisce; questo script
    non la genera, non la richiede a nessun servizio, non la scrive mai nel
    registro ne' nei log.
  - Push solo verso il remote 'origin', mai verso 'proprietario' (l'host),
    mai sul ramo 'main', mai con --force, mai un merge.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import types
from pathlib import Path

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QUI)
import revisore_esterno as _revisore  # noqa: E402  (solo per riusare il marcatore/firma HMAC)
import slab_budget  # noqa: E402  (portato da s-lab-prova: tetto esplicito)
import slab_registro  # noqa: E402  (portato da s-lab-prova: registro a catena)
import slab_stop  # noqa: E402  (portato da s-lab-prova: arresto di emergenza)

ESITI_VALIDI = ("go", "correzioni")
RAMO_VIETATO = "main"
REMOTE_CONSENTITO = "origin"
AGENTE_BUDGET = "riprendi_dopo_verdetto"
LIMITI_PREDEFINITI = {AGENTE_BUDGET: {"ora": 6, "giorno": 20, "settimana": 60}}


class ErroreVerdetto(Exception):
    pass


class ErroreArresto(Exception):
    """STOP attivo (tools/slab_stop.py): nessuna azione, nemmeno la registrazione."""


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


# --- Verifica crittografica opzionale del testo grezzo (riuso DIRETTO del
# marcatore/firma di tools/revisore_esterno.py: nessuna reimplementazione).
# Distinzione esplicita REALE/DICHIARATO, stesso principio di
# tools/slab_custode_registro.py (attestazione_reale vs simulato): non si
# finge mai una verifica crittografica che non e' stata fatta davvero.

def verifica_hmac_testo_grezzo(testo_grezzo, chiave_firma, repo, pr, head, base=None):
    """None se non c'e' nulla da verificare (nessun marcatore nel testo grezzo:
    resta un relay dichiarato, non un errore). Altrimenti (ok: bool, nota: str,
    esito_dal_marcatore: str|None): ok=True SOLO se la firma HMAC combacia E
    repo/PR/testa (e base, se dato) corrispondono ESATTAMENTE a quanto
    dichiarato per questa commessa; mai una corrispondenza parziale o un
    'assomiglia'. 'esito_dal_marcatore' e' quello scritto nel marcatore
    FIRMATO (go/correzioni/...), autorevole quando ok=True: prevale su
    qualunque parafrasi libera fornita in 'testo'."""
    m = _revisore._MARCATORE_RE.search(testo_grezzo or "")
    if not m:
        return None
    if m.end() < len(testo_grezzo) and testo_grezzo[m.end():].strip():
        return False, "testo dopo il marcatore firmato (accodato dopo la pubblicazione): non autentico", None
    repo_c, n_c, base_c, head_c, esito_c, tent_c, cont_c, firma_c = m.groups()
    prefisso = testo_grezzo[: m.start()]
    atteso_contenuto = hashlib.sha256(prefisso.encode()).hexdigest()
    if cont_c != atteso_contenuto:
        return False, "testo alterato dopo la pubblicazione (impronta del contenuto non corrisponde)", None
    attesa_firma = _revisore.firma_di(chiave_firma, repo_c, n_c, base_c, head_c, esito_c, tent_c, cont_c)
    if not _revisore.hmac.compare_digest(firma_c, attesa_firma):
        return False, "firma HMAC non corrisponde (chiave sbagliata o commento non autentico)", None
    if repo_c != repo or str(int(n_c)) != str(pr) or head_c != head or (base is not None and base_c != base):
        return False, (f"il marcatore firmato si riferisce a {repo_c}#{n_c} base={base_c[:10]} head={head_c[:10]}, "
                        f"non alla commessa dichiarata qui ({repo}#{pr} head={head[:10] if head else '?'})"), None
    return True, f"firma HMAC verificata: {repo_c}#{n_c} base={base_c[:10]} head={head_c[:10]} esito={esito_c}", esito_c


# --- Catalogo delle correzioni note (cablato a mano, mai dedotto dal testo
# riferito). Una sola voce finora: il difetto P1 sperimentale del 22/12.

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
    """Fa girare SOLO le prove toccate, con -I, prima di fidarsi della
    correzione appena scritta."""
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


def _chiave_commessa(repo, pr, head):
    grezza = f"{repo}__{pr}__{head}"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", grezza)


def _percorso_marcatore(stato_dir, repo, pr, head):
    """Pattern di tools/slab_custode_registro.py (`_marcatore_registrato`),
    adattato qui: un file dedicato che attesta 'gia' fatto', mai una
    rilettura del solo contenuto per decidere l'idempotenza."""
    return Path(stato_dir) / "markers" / f"registrato_{_chiave_commessa(repo, pr, head)}.json"


def _gia_registrato(stato_dir, repo, pr, head):
    p = _percorso_marcatore(stato_dir, repo, pr, head)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # marcatore illeggibile: trattato come assente, si ripete in sicurezza (idempotente)


def _scrivi_marcatore(stato_dir, repo, pr, head, dati):
    p = _percorso_marcatore(stato_dir, repo, pr, head)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")


def _verifica_quota(stato_dir, limiti_file, stampa):
    """Tetto esplicito e autonomo (tools/slab_budget.py, riusato
    direttamente): indipendente dal MAX_REVISIONI di Gemini. Consuma uno
    'slot' SOLO quando si sta per applicare davvero una correzione."""
    limiti_path = Path(limiti_file)
    if limiti_path.is_file():
        limiti = json.loads(limiti_path.read_text(encoding="utf-8"))
    else:
        limiti = LIMITI_PREDEFINITI
    lim = limiti.get(AGENTE_BUDGET)
    if not isinstance(lim, dict):
        raise ErroreVerdetto(f"nessun limite di quota configurato per '{AGENTE_BUDGET}': correzione rifiutata (fallisce chiuso)")
    if any(int(v) <= 0 for v in lim.values()):
        raise ErroreVerdetto(f"quota per '{AGENTE_BUDGET}' revocata (limite non positivo): correzione rifiutata")
    reg = Path(stato_dir) / "avvii_correzioni.jsonl"
    now = time.time()
    c = slab_budget.conteggi(reg, AGENTE_BUDGET, now)
    superati = [k for k, v in lim.items() if k in slab_budget.FINESTRE and c.get(k, 0) >= int(v)]
    if superati:
        raise ErroreVerdetto(f"quota di correzioni raggiunta per '{AGENTE_BUDGET}' ({', '.join(superati)}): {c}")
    reg.parent.mkdir(parents=True, exist_ok=True)
    with open(reg, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now, "agente": AGENTE_BUDGET, "pid": os.getpid()}) + "\n")
    stampa(f"quota: slot consumato per '{AGENTE_BUDGET}' ({c})")


def _registra(registro, *, tipo, titolo, testo, autore, evidenza, rif):
    """Scrive nel registro a catena di tools/slab_registro.py (riusato
    direttamente, mai un JSONL semplice)."""
    registro_path = Path(registro)
    registro_path.parent.mkdir(parents=True, exist_ok=True)
    ns = types.SimpleNamespace(tipo=tipo, titolo=titolo, testo=testo, autore=autore,
                                evidenza=evidenza, rif=[rif] if rif else None, chiude=None)
    return slab_registro.aggiungi(registro_path, ns)


def elabora(verdetto, repo_dir, *, registro="memoria/verdetti_relayed.jsonl", stato_dir="stato",
            limiti_file="configurazione/limiti_continuita.json", rilascia_correzione=False,
            esegui_push=False, remote=REMOTE_CONSENTITO, ramo="", chiave_firma=None, stampa=print):
    """verdetto: dict con 'testo' (obbligatorio), 'repo'/'pr'/'head' (obbligatori
    se si vuole applicare una correzione: e' cosi' che il verdetto resta
    associato alla commessa CORRETTA, mai dedotto dal solo testo libero),
    'base' (opzionale), 'testo_grezzo' (il commento integrale, marcatore
    incluso, se disponibile: abilita la verifica HMAC reale), 'riferito_da',
    'quando'. Ritorna il record elaborato (dict, non necessariamente scritto
    nel registro se lo STOP e' attivo).

    'registro'/'stato_dir'/'limiti_file' relativi sono risolti rispetto a
    'repo_dir' (MAI rispetto alla cartella corrente di chi chiama): un
    consumatore automatico (tools/consuma_stato_fork.py) puo' girare da
    qualunque cartella senza scrivere per sbaglio nel posto sbagliato."""
    def _risolvi(percorso):
        return percorso if os.path.isabs(percorso) else os.path.join(repo_dir, percorso)
    registro, stato_dir, limiti_file = _risolvi(registro), _risolvi(stato_dir), _risolvi(limiti_file)

    if slab_stop.attivo(stato_dir):
        i = slab_stop.leggi(stato_dir) or {}
        raise ErroreArresto(f"STOP attivo in '{stato_dir}' (motivo: {i.get('motivo') or 'non leggibile'}): "
                             "nessuna azione, nemmeno la registrazione")

    testo = verdetto.get("testo", "")
    if not testo.strip():
        raise ErroreVerdetto("verdetto senza testo: niente da registrare")
    repo, pr, head = verdetto.get("repo", ""), verdetto.get("pr", ""), verdetto.get("head", "")
    base = verdetto.get("base")
    esito = verdetto.get("esito") or estrai_esito(testo)
    if esito not in ESITI_VALIDI:
        esito = "sconosciuto"

    verificato, nota_verifica = "dichiarato", "nessuna verifica crittografica richiesta/possibile per questo relay"
    if chiave_firma and verdetto.get("testo_grezzo") and repo and pr and head:
        esito_hmac = verifica_hmac_testo_grezzo(verdetto["testo_grezzo"], chiave_firma, repo, pr, head, base)
        if esito_hmac is not None:
            ok, nota_verifica, esito_dal_marcatore = esito_hmac
            if not ok:
                raise ErroreVerdetto(f"verdetto RIFIUTATO, firma/identificativi non validi: {nota_verifica}")
            verificato = "reale-hmac"
            if esito_dal_marcatore in ESITI_VALIDI:
                esito = esito_dal_marcatore  # autorevole (crittograficamente verificato): prevale sulla parafrasi

    record = {
        "elaborato_il": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "repo": repo, "pr": pr, "head": head, "base": base,
        "riferito_da": verdetto.get("riferito_da", ""), "quando_riferito": verdetto.get("quando", ""),
        "esito": esito, "verificato": verificato, "nota_verifica": nota_verifica,
        "testo": testo.strip(), "azione": "nessuna-azione-richiesta", "dettaglio": "",
    }

    stato_path = Path(stato_dir)
    stato_path.mkdir(parents=True, exist_ok=True)
    lock_path = stato_path / ".lock"
    with open(lock_path, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)  # stesso principio di tools/slab_budget.py: serializza l'intera decisione
        _elabora_sotto_lock(record, verdetto, repo_dir, registro, stato_dir, limiti_file,
                             rilascia_correzione, (esegui_push, remote, ramo), stampa)
    stampa(f"registrato: esito={record['esito']} verificato={record['verificato']} azione={record['azione']}")
    return record


def _elabora_sotto_lock(record, verdetto, repo_dir, registro, stato_dir, limiti_file,
                         rilascia_correzione, push_info, stampa):
    esegui_push, remote, ramo = push_info
    esito, repo, pr, head = record["esito"], record["repo"], record["pr"], record["head"]

    if esito == "sconosciuto":
        record["azione"] = "decide-proprietario"
        record["dettaglio"] = "esito non riconosciuto nel testo riferito: nessuna azione automatica."
    elif esito == "go":
        record["dettaglio"] = "verdetto GO riferito: nessuna correzione da applicare."
    else:  # correzioni
        if not (repo and pr and head):
            record["azione"] = "decide-proprietario"
            record["dettaglio"] = ("verdetto CORREZIONI riferito, ma repo/PR/testa non sono dichiarati tutti e tre "
                                    "esplicitamente: nessuna correzione automatica senza sapere a quale commessa "
                                    "esatta si riferisce.")
        else:
            gia = _gia_registrato(stato_dir, repo, pr, head)
            if gia is not None:
                record["azione"] = "gia-elaborato-marcatore"
                record["dettaglio"] = f"gia' registrato in precedenza come {gia.get('id_registro')}: nessun doppione."
            else:
                _decidi_e_applica_correzione(record, repo_dir, stato_dir, limiti_file,
                                              rilascia_correzione, esegui_push, remote, ramo, stampa)

    _finalizza_registro(record, registro, stato_dir)


def _decidi_e_applica_correzione(record, repo_dir, stato_dir, limiti_file,
                                  rilascia_correzione, esegui_push, remote, ramo, stampa):
    repo, pr, head = record["repo"], record["pr"], record["head"]
    voce_trovata, gia_risolto = None, False
    for voce in CATALOGO_CORREZIONI:
        if voce["individua"](repo_dir):
            voce_trovata = voce
            break
        if voce.get("gia_risolto") and voce["gia_risolto"](repo_dir):
            gia_risolto = True

    if voce_trovata is None and gia_risolto:
        record["azione"] = "correzione-gia-presente"
        record["dettaglio"] = "il difetto noto risulta gia' corretto nel repository di lavoro: nessun nuovo commit."
        return
    if voce_trovata is None:
        record["azione"] = "decide-proprietario"
        record["dettaglio"] = "nessun difetto noto e catalogato risulta presente: serve intervento manuale."
        return
    if not rilascia_correzione:
        record["azione"] = "correzione-nota-non-eseguita"
        record["dettaglio"] = f"difetto noto '{voce_trovata['id']}' presente, ma --applica-correzione non indicato."
        return

    _verifica_quota(stato_dir, limiti_file, stampa)  # solleva ErroreVerdetto se la quota e' esaurita

    percorsi = voce_trovata["applica"](repo_dir)
    ok, log_prova = _autoverifica(repo_dir, percorsi)
    if not ok:
        raise ErroreVerdetto(f"autoverifica della correzione fallita, nessun commit eseguito:\n{log_prova}")

    _esegui_git(repo_dir, "add", *percorsi)
    diff_vuoto = _esegui_git(repo_dir, "diff", "--cached", "--quiet").returncode == 0
    if diff_vuoto:
        # Interruzione pregressa fra "file scritto" e "marcatore registrato" (il contenuto
        # era gia' quello corretto e gia' nell'ultimo commit): non si rifa un commit vuoto,
        # si prosegue idempotentemente verso l'eventuale push e la registrazione.
        stampa("nulla da aggiungere al commit (gia' committato in un'esecuzione precedente interrotta): riprendo da li'")
    else:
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
        # Un push che riporta "Everything up-to-date" (nessun cambiamento, gia' spinto in
        # un'esecuzione precedente interrotta dopo il push ma prima della registrazione) e'
        # un successo idempotente, non un errore: non si ripete mai un commit/push diverso.
        if r.returncode != 0:
            raise ErroreVerdetto(f"push non riuscito: {r.stdout}{r.stderr}")
        record["azione"] = "correzione-applicata-committata-e-pushata"
        record["dettaglio"] += f" [pushato su {remote}/{ramo}]"


def _finalizza_registro(record, registro, stato_dir):
    """Scrive nel registro a catena SOLO se non era gia' stato scritto (il
    marcatore per-identificativo e' l'ultimo passo, apposta: se tutto il
    resto e' gia' avvenuto ma SOLO la registrazione finale manca per
    un'interruzione, una ripresa la completa senza rifare nient'altro)."""
    repo, pr, head = record["repo"], record["pr"], record["head"]
    azioni_da_registrare_una_sola_volta = {
        "correzione-applicata-e-committata", "correzione-applicata-committata-e-pushata",
        "correzione-gia-presente",
    }
    if repo and pr and head and record["azione"] in azioni_da_registrare_una_sola_volta:
        evidenza = "documentato" if record["verificato"] == "reale-hmac" else "dichiarato"
        titolo = f"Verdetto relayed {repo}#{pr}: {record['esito'].upper()} ({record['azione']})"
        testo_registro = (f"Riferito da: {record['riferito_da'] or '(non dichiarato)'}. "
                           f"Verifica: {record['nota_verifica']}. Azione: {record['azione']}. "
                           f"Dettaglio: {record['dettaglio']}. Testo originale: {record['testo']}")
        voce = _registra(registro, tipo="evidenza", titolo=titolo, testo=testo_registro,
                          autore=record["riferito_da"] or "proprietario", evidenza=evidenza,
                          rif=f"verdetto-relayed-{_chiave_commessa(repo, pr, head)}")
        _scrivi_marcatore(stato_dir, repo, pr, head,
                           {"id_registro": voce["id"], "azione": record["azione"], "quando": record["elaborato_il"]})
        record["id_registro"] = voce["id"]
    elif repo and pr and head and record["azione"] not in ("gia-elaborato-marcatore",):
        # Esiti che non toccano il repository (go / sconosciuto / correzione non nota /
        # non eseguita): registrati comunque per tracciabilita', ma senza marcatore
        # "gia' elaborato" (si puo' rielaborare la stessa commessa se arriva un nuovo
        # relay, es. prima GO poi, per correggere un errore umano, CORREZIONI).
        voce = _registra(registro, tipo="evidenza",
                          titolo=f"Verdetto relayed {repo}#{pr}: {record['esito'].upper()} ({record['azione']})",
                          testo=f"Riferito da: {record['riferito_da'] or '(non dichiarato)'}. "
                                f"Azione: {record['azione']}. Dettaglio: {record['dettaglio']}. "
                                f"Testo originale: {record['testo']}",
                          autore=record["riferito_da"] or "proprietario",
                          evidenza="documentato" if record["verificato"] == "reale-hmac" else "dichiarato",
                          rif=f"verdetto-relayed-{_chiave_commessa(repo, pr, head)}-{record['elaborato_il']}")
        record["id_registro"] = voce["id"]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sorgente = p.add_mutually_exclusive_group(required=True)
    sorgente.add_argument("--verdetto-file", help="file JSON con il verdetto riferito")
    sorgente.add_argument("--testo", help="testo del verdetto riferito, passato direttamente (per relay rapidi)")
    p.add_argument("--testo-grezzo-file", help="file col commento integrale (marcatore incluso), per la verifica HMAC")
    p.add_argument("--chiave-firma-file", help="file con REVISORE_FIRMA_CHIAVE; SOLO il proprietario lo fornisce, mai generato qui")
    p.add_argument("--repo", default="")
    p.add_argument("--pr", default="")
    p.add_argument("--head", default="")
    p.add_argument("--base", default=None)
    p.add_argument("--riferito-da", default="")
    p.add_argument("--quando", default="")
    p.add_argument("--repo-dir", default=".")
    p.add_argument("--registro", default="memoria/verdetti_relayed.jsonl")
    p.add_argument("--stato", default="stato")
    p.add_argument("--limiti", default="configurazione/limiti_continuita.json")
    p.add_argument("--applica-correzione", action="store_true")
    p.add_argument("--push", action="store_true")
    p.add_argument("--remote", default=REMOTE_CONSENTITO)
    p.add_argument("--ramo", default="")
    a = p.parse_args(argv)

    if a.verdetto_file:
        with open(a.verdetto_file, encoding="utf-8") as f:
            verdetto = json.load(f)
    else:
        verdetto = {"testo": a.testo}
    for campo, valore in (("repo", a.repo), ("pr", a.pr), ("head", a.head),
                          ("riferito_da", a.riferito_da), ("quando", a.quando)):
        if valore:
            verdetto[campo] = valore
    if a.base:
        verdetto["base"] = a.base
    if a.testo_grezzo_file:
        with open(a.testo_grezzo_file, encoding="utf-8") as f:
            verdetto["testo_grezzo"] = f.read()

    chiave_firma = None
    if a.chiave_firma_file:
        with open(a.chiave_firma_file, encoding="utf-8") as f:
            chiave_firma = f.read().strip()

    if a.push and not a.ramo:
        print("ERRORE: --push richiede --ramo")
        return 2

    try:
        elabora(verdetto, a.repo_dir, registro=a.registro, stato_dir=a.stato, limiti_file=a.limiti,
                rilascia_correzione=a.applica_correzione, esegui_push=a.push, remote=a.remote, ramo=a.ramo,
                chiave_firma=chiave_firma)
    except ErroreArresto as e:
        print(f"ARRESTATO: {e}")
        return slab_stop.USCITA_ARRESTO
    except ErroreVerdetto as e:
        print(f"ERRORE: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

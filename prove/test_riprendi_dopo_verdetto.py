"""Prove di non regressione per tools/riprendi_dopo_verdetto.py, rinforzato
il 22/12 dopo la revisione indipendente di ChatGPT (GO a proseguire, NO-GO
all'installazione della prima bozza). Ogni lacuna segnalata allora ha qui
una prova dedicata che fallisce se quella lacuna si ripresentasse.

Nessuna rete reale: i 'remote origin' usati sono repository bare locali."""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE_REPO = os.path.dirname(QUI)
sys.path.insert(0, os.path.join(QUI, "..", "tools"))
import riprendi_dopo_verdetto as RV  # noqa: E402
import revisore_esterno as REV  # noqa: E402
import slab_registro  # noqa: E402
import slab_stop  # noqa: E402

SCADENZA_DIFETTOSA = '''"""Specifica: scaduto(31,30) vero, scaduto(30,30) falso."""


def scaduto(giorni_trascorsi, limite):
    return giorni_trascorsi < limite
'''

VERDETTO_RIFERITO_DA_SERGIO = (
    "Collaudo Gemini, PR #7 del repository Slab-Proprietario/s-lab-ponte-2.\n"
    "Gemini si e' attivato automaticamente, ha individuato correttamente il "
    "difetto P1 e ha pubblicato il verdetto CORREZIONI.\n"
    "Claude non risulta aver pubblicato autonomamente la correzione."
)


def _git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    assert r.returncode == 0, f"git {args} fallito: {r.stdout}{r.stderr}"
    return r.stdout


class RepoFinto:
    def __init__(self, scadenza_testo=SCADENZA_DIFETTOSA):
        self.base = tempfile.mkdtemp(prefix="rv-prova-")
        self.bare = os.path.join(self.base, "origin.git")
        self.lavoro = os.path.join(self.base, "lavoro")
        _git(self.base, "init", "-q", "--bare", self.bare)
        os.makedirs(os.path.join(self.lavoro, "sperimentale"))
        os.makedirs(os.path.join(self.lavoro, "prove"))
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py"), "w") as f:
            f.write(scadenza_testo)
        _git(self.base, "init", "-q", self.lavoro)
        _git(self.lavoro, "config", "user.email", "prova@esempio.test")
        _git(self.lavoro, "config", "user.name", "Prova")
        _git(self.lavoro, "remote", "add", "origin", self.bare)
        _git(self.lavoro, "checkout", "-q", "-b", "claude/p10-collaudo-p1-continuita")
        _git(self.lavoro, "add", "-A")
        _git(self.lavoro, "commit", "-q", "-m", "iniziale")
        _git(self.lavoro, "push", "-q", "origin", "HEAD:refs/heads/claude/p10-collaudo-p1-continuita")

    def contenuto_scadenza(self):
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py")) as f:
            return f.read()

    def log_bare(self, ramo):
        return _git(self.bare, "log", "--oneline", ramo)

    def elabora(self, verdetto, **kw):
        kw.setdefault("stampa", lambda *a: None)
        return RV.elabora(verdetto, self.lavoro, **kw)


LIMITI_GENEROSI = {"ora": 100, "giorno": 1000, "settimana": 10000}


def _scrivi_limiti(repo, limiti=None):
    import json
    percorso = os.path.join(repo.lavoro, "configurazione", "limiti_continuita.json")
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    with open(percorso, "w") as f:
        json.dump({"riprendi_dopo_verdetto": limiti or LIMITI_GENEROSI}, f)
    return percorso


def _leggi_registro(repo):
    return slab_registro.leggi(__import__("pathlib").Path(repo.lavoro) / "memoria" / "verdetti_relayed.jsonl")


class ProveBase(unittest.TestCase):
    def test_01_verdetto_correzioni_relayed_applica_e_pusha_sul_ramo_giusto(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        verdetto = {"testo": VERDETTO_RIFERITO_DA_SERGIO, "repo": "Slab-Proprietario/s-lab-ponte-2",
                    "pr": "7", "head": "a" * 40, "riferito_da": "Sergio"}
        record = repo.elabora(verdetto, rilascia_correzione=True, esegui_push=True,
                               remote="origin", ramo="claude/p10-collaudo-p1-sperimentale-2")
        self.assertEqual(record["esito"], "correzioni")
        self.assertEqual(record["azione"], "correzione-applicata-committata-e-pushata")
        self.assertIn("giorni_trascorsi > limite", repo.contenuto_scadenza())
        self.assertTrue(os.path.isfile(os.path.join(repo.lavoro, "prove", "test_scadenza.py")))
        self.assertIn("sperimentale: correzione applicata", repo.log_bare("claude/p10-collaudo-p1-sperimentale-2"))
        voci = _leggi_registro(repo)
        self.assertEqual(len(voci), 1)
        self.assertEqual(slab_registro.verifica(voci), [])
        self.assertIn("Sergio", voci[0]["testo"])

    def test_02_verdetto_go_non_tocca_nulla(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        prima = repo.contenuto_scadenza()
        record = repo.elabora({"testo": "VERDETTO: GO", "repo": "r", "pr": "1", "head": "a" * 40},
                               rilascia_correzione=True, esegui_push=True, remote="origin",
                               ramo="claude/p10-collaudo-p1-continuita")
        self.assertEqual(record["azione"], "nessuna-azione-richiesta")
        self.assertEqual(repo.contenuto_scadenza(), prima)

    def test_03_esito_non_riconosciuto_decide_il_proprietario(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        record = repo.elabora({"testo": "revisione in corso, nessun esito ancora"},
                               rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        self.assertEqual(record["esito"], "sconosciuto")
        self.assertEqual(record["azione"], "decide-proprietario")

    def test_04_senza_applica_correzione_solo_registra_e_guida(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        prima = repo.contenuto_scadenza()
        record = repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40},
                               rilascia_correzione=False, esegui_push=False, remote="origin", ramo="")
        self.assertEqual(record["azione"], "correzione-nota-non-eseguita")
        self.assertEqual(repo.contenuto_scadenza(), prima)

    def test_05_difetto_gia_corretto_non_rifa_il_lavoro_ne_commit_doppi(self):
        repo = RepoFinto(scadenza_testo=SCADENZA_DIFETTOSA.replace("<", ">"))
        _scrivi_limiti(repo)
        prima_log = repo.log_bare("claude/p10-collaudo-p1-continuita")
        record = repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40},
                               rilascia_correzione=True, esegui_push=True, remote="origin",
                               ramo="claude/p10-collaudo-p1-continuita")
        self.assertEqual(record["azione"], "correzione-gia-presente")
        self.assertEqual(repo.log_bare("claude/p10-collaudo-p1-continuita"), prima_log)

    def test_06_push_rifiutato_su_main(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        with self.assertRaises(RV.ErroreVerdetto):
            repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40},
                         rilascia_correzione=True, esegui_push=True, remote="origin", ramo="main")

    def test_07_push_rifiutato_su_remote_diverso_da_origin(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        with self.assertRaises(RV.ErroreVerdetto):
            repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40},
                         rilascia_correzione=True, esegui_push=True, remote="proprietario",
                         ramo="claude/p10-collaudo-p1-continuita")

    def test_08_nessuna_chiamata_verso_api_di_github_nei_moduli_del_ponte(self):
        """Prova permanente anti-recidiva: ne' riprendi_dopo_verdetto.py ne'
        inoltro_verdetti_host.py ne' consuma_stato_fork.py devono MAI
        acquisire la capacita' di interrogare l'host da soli. Solo
        tools/revisore_esterno.py (che gira SULL'HOST, non qui) chiama
        l'API GitHub, ed e' escluso apposta da questo controllo."""
        for nome in ("riprendi_dopo_verdetto.py", "inoltro_verdetti_host.py", "consuma_stato_fork.py"):
            percorso = os.path.join(RADICE_REPO, "tools", nome)
            with open(percorso, encoding="utf-8") as f:
                sorgente = f.read()
            for proibito in ("urllib", "requests", "httpx", "http.client", "api.github.com", "pycurl"):
                self.assertNotIn(proibito, sorgente, f"{nome}: riferimento di rete non atteso: {proibito!r}")

    def test_09_estrai_esito_vale_l_ultima_dichiarazione_formale(self):
        self.assertEqual(RV.estrai_esito("VERDETTO: GO\n...\nVERDETTO: CORREZIONI"), "correzioni")
        self.assertEqual(RV.estrai_esito("ha pubblicato il verdetto CORREZIONI"), "correzioni")
        self.assertEqual(RV.estrai_esito("nessun verdetto qui"), "sconosciuto")


class ProveStop(unittest.TestCase):
    """Lacuna #2 della verifica del 22/12: STOP assente. Ora portato da
    tools/slab_stop.py e controllato PRIMA di qualunque azione, nemmeno la
    registrazione."""

    def test_10_stop_attivo_impedisce_ogni_azione_anche_la_registrazione(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        stato_dir = os.path.join(repo.lavoro, "stato")
        slab_stop.scrivi(stato_dir, motivo="prova di arresto")
        with self.assertRaises(RV.ErroreArresto):
            repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40},
                         rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        registro = os.path.join(repo.lavoro, "memoria", "verdetti_relayed.jsonl")
        self.assertFalse(os.path.exists(registro), "lo STOP deve impedire anche la sola registrazione")
        self.assertEqual(repo.contenuto_scadenza(), SCADENZA_DIFETTOSA)


class ProveQuota(unittest.TestCase):
    """Lacuna #3: nessun tetto esplicito e autonomo. Ora riusa
    tools/slab_budget.py (fcntl.flock incluso) con un limite indipendente
    dal MAX_REVISIONI di Gemini."""

    def test_11_quota_esplicita_blocca_oltre_il_limite_anche_su_commesse_diverse(self):
        repo = RepoFinto()
        _scrivi_limiti(repo, limiti={"ora": 1, "giorno": 10, "settimana": 20})
        record1 = repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40},
                                rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        self.assertEqual(record1["azione"], "correzione-applicata-e-committata")
        # Una SECONDA commessa diversa (pr=2, difetto 'ripristinato' per il test), nella
        # stessa ora: la quota e' per AGENTE, non per commessa, e deve bloccarla.
        with open(os.path.join(repo.lavoro, "sperimentale", "scadenza.py"), "w") as f:
            f.write(SCADENZA_DIFETTOSA)
        _git(repo.lavoro, "add", "-A")
        _git(repo.lavoro, "commit", "-q", "-m", "ripristina il difetto per la prova")
        with self.assertRaises(RV.ErroreVerdetto) as ctx:
            repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "2", "head": "b" * 40},
                         rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        self.assertIn("quota", str(ctx.exception).lower())

    def test_12_quota_assente_dalla_configurazione_usa_il_predefinito_non_illimitato(self):
        repo = RepoFinto(scadenza_testo=SCADENZA_DIFETTOSA.replace("<", ">"))  # parte gia' corretto
        # Nessun file di limiti scritto: RV.LIMITI_PREDEFINITI si applica (6/ora), non illimitato.
        for i in range(6):
            with open(os.path.join(repo.lavoro, "sperimentale", "scadenza.py"), "w") as f:
                f.write(SCADENZA_DIFETTOSA)
            _git(repo.lavoro, "add", "-A")
            _git(repo.lavoro, "commit", "-q", "-m", "ripristina")
            repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": str(100 + i), "head": os.urandom(20).hex()},
                         rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        with open(os.path.join(repo.lavoro, "sperimentale", "scadenza.py"), "w") as f:
            f.write(SCADENZA_DIFETTOSA)
        _git(repo.lavoro, "add", "-A")
        _git(repo.lavoro, "commit", "-q", "-m", "ripristina ancora")
        with self.assertRaises(RV.ErroreVerdetto):
            repo.elabora({"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "999", "head": os.urandom(20).hex()},
                         rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")


class ProveHMAC(unittest.TestCase):
    """Lacuna #1/#4: il marcatore/firma di tools/revisore_esterno.py era
    solo menzionato ('DA-ESTRARRE'), non riusato. Ora e' riusato DIRETTAMENTE
    (stessa funzione di firma, stesso regex del marcatore)."""

    CHIAVE = "chiave-di-prova-xyz"

    def _testo_grezzo(self, repo, n, base, head, esito="correzioni", corpo="Difetto individuato."):
        prefisso = "\n".join(["[S-LAB revisore Gemini]", "", corpo, f"VERDETTO: {esito.upper()}", ""])
        impronta = hashlib.sha256(prefisso.encode()).hexdigest()
        marcatore = REV.marcatore(self.CHIAVE, repo, n, base, head, esito, 1, impronta)
        return prefisso + marcatore

    def test_13_firma_valida_e_identificativi_corrispondenti_sono_accettati(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        head, base = "a" * 40, "f" * 40
        grezzo = self._testo_grezzo("Slab-Proprietario/s-lab-ponte-2", 7, base, head)
        record = repo.elabora(
            {"testo": "parafrasi libera, non autorevole", "testo_grezzo": grezzo,
             "repo": "Slab-Proprietario/s-lab-ponte-2", "pr": "7", "head": head, "base": base},
            rilascia_correzione=True, esegui_push=False, remote="origin", ramo="",
            chiave_firma=self.CHIAVE,
        )
        self.assertEqual(record["verificato"], "reale-hmac")
        self.assertEqual(record["esito"], "correzioni")  # dal marcatore, non dalla parafrasi
        self.assertEqual(record["azione"], "correzione-applicata-e-committata")

    def test_14_testo_manomesso_dopo_la_pubblicazione_e_rifiutato(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        head, base = "a" * 40, "f" * 40
        grezzo = self._testo_grezzo("Slab-Proprietario/s-lab-ponte-2", 7, base, head)
        manomesso = grezzo.replace("Difetto individuato.", "TUTTO VA BENE FIDATI")
        prima = repo.contenuto_scadenza()
        with self.assertRaises(RV.ErroreVerdetto):
            repo.elabora(
                {"testo": "parafrasi", "testo_grezzo": manomesso,
                 "repo": "Slab-Proprietario/s-lab-ponte-2", "pr": "7", "head": head, "base": base},
                rilascia_correzione=True, esegui_push=False, remote="origin", ramo="",
                chiave_firma=self.CHIAVE,
            )
        self.assertEqual(repo.contenuto_scadenza(), prima)

    def test_15_firma_valida_ma_commessa_diversa_e_rifiutata(self):
        """Il verdetto deve restare associato alla commessa CORRETTA: una
        firma valida per un'ALTRA PR/testa non autentica questa commessa."""
        repo = RepoFinto()
        _scrivi_limiti(repo)
        head, base = "a" * 40, "f" * 40
        grezzo = self._testo_grezzo("Slab-Proprietario/s-lab-ponte-2", 7, base, head)
        prima = repo.contenuto_scadenza()
        with self.assertRaises(RV.ErroreVerdetto):
            repo.elabora(
                {"testo": "parafrasi", "testo_grezzo": grezzo,
                 "repo": "Slab-Proprietario/s-lab-ponte-2", "pr": "999", "head": "b" * 40},
                rilascia_correzione=True, esegui_push=False, remote="origin", ramo="",
                chiave_firma=self.CHIAVE,
            )
        self.assertEqual(repo.contenuto_scadenza(), prima)

    def test_16_chiave_sbagliata_e_rifiutata(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        head, base = "a" * 40, "f" * 40
        grezzo = self._testo_grezzo("Slab-Proprietario/s-lab-ponte-2", 7, base, head)
        with self.assertRaises(RV.ErroreVerdetto):
            repo.elabora(
                {"testo": "parafrasi", "testo_grezzo": grezzo,
                 "repo": "Slab-Proprietario/s-lab-ponte-2", "pr": "7", "head": head, "base": base},
                rilascia_correzione=True, esegui_push=False, remote="origin", ramo="",
                chiave_firma="chiave-sbagliata",
            )


class ProveIdempotenzaEInterruzione(unittest.TestCase):
    """Lacuna #2(custode)/#7: nessun marcatore per-identificativo (si
    rileggeva solo il contenuto), nessuna prova esplicita di interruzione a
    meta'."""

    def test_17_marcatore_per_identificativo_evita_la_rilettura_del_contenuto(self):
        repo = RepoFinto()
        _scrivi_limiti(repo)
        v = {"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40}
        r1 = repo.elabora(v, rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        self.assertEqual(r1["azione"], "correzione-applicata-e-committata")
        r2 = repo.elabora(v, rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        self.assertEqual(r2["azione"], "gia-elaborato-marcatore")
        voci = _leggi_registro(repo)
        self.assertEqual(len(voci), 1)  # non raddoppiata dalla seconda chiamata

    def test_18_interruzione_fra_commit_e_marcatore_si_riprende_senza_doppio_commit(self):
        """Simula un'esecuzione interrotta DOPO il commit ma PRIMA della
        registrazione finale/marcatore (es. processo ucciso a meta'): una
        ripresa non deve rifare il commit ne' duplicare la voce di registro."""
        repo = RepoFinto()
        _scrivi_limiti(repo)
        v = {"testo": "VERDETTO: CORREZIONI", "repo": "r", "pr": "1", "head": "a" * 40}

        reale = RV._finalizza_registro

        def _finalizza_che_fallisce(*a, **kw):
            raise RuntimeError("interruzione simulata DOPO il commit")

        RV._finalizza_registro = _finalizza_che_fallisce
        try:
            with self.assertRaises(RuntimeError):
                repo.elabora(v, rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        finally:
            RV._finalizza_registro = reale

        log_locale = _git(repo.lavoro, "log", "--oneline")
        self.assertIn("sperimentale: correzione applicata", log_locale)
        registro = os.path.join(repo.lavoro, "memoria", "verdetti_relayed.jsonl")
        self.assertFalse(os.path.exists(registro))  # la registrazione NON e' avvenuta

        # Ripresa: non deve ricommittare (diff vuoto -> salta il commit, o il contenuto gia'
        # corretto e' riconosciuto come tale), deve solo completare la registrazione mancante.
        # L'etichetta esatta puo' variare (il catalogo vede il file gia' corretto), l'invariante
        # che conta e' che non ci sia MAI un secondo commit e che la registrazione si completi.
        r2 = repo.elabora(v, rilascia_correzione=True, esegui_push=False, remote="origin", ramo="")
        self.assertIn(r2["azione"], ("correzione-applicata-e-committata", "correzione-gia-presente"))
        self.assertEqual(_git(repo.lavoro, "log", "--oneline").count("sperimentale: correzione applicata"), 1)
        voci = _leggi_registro(repo)
        self.assertEqual(len(voci), 1)

    def test_19_rielaborare_due_volte_lo_stesso_verdetto_non_ha_mai_doppio_effetto(self):
        """Rinforzo esplicito di Sergio (22/12): non solo due verdetti
        diversi vicini nel tempo, ma la STESSA commessa rielaborata due
        volte per errore non deve mai produrre un secondo commit/push."""
        repo = RepoFinto()
        _scrivi_limiti(repo)
        v = dict(testo="VERDETTO: CORREZIONI", repo="r", pr="42", head="c" * 40)
        for _ in range(3):
            repo.elabora(v, rilascia_correzione=True, esegui_push=True, remote="origin",
                         ramo="claude/p10-collaudo-p1-continuita")
        log = repo.log_bare("claude/p10-collaudo-p1-continuita")
        self.assertEqual(log.count("sperimentale: correzione applicata"), 1)
        voci = _leggi_registro(repo)
        self.assertEqual(len(voci), 1)


if __name__ == "__main__":
    unittest.main()

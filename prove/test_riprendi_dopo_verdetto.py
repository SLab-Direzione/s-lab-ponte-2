"""Prova di non regressione: elaborazione di un verdetto CORREZIONI riferito
da un umano (relay), fino al commit e al push SUL RAMO GIUSTO, senza mai
chiamare un'API verso l'host. Vedi anche docs/lezione_continuita_revisore_autore.md.

Nessuna rete reale: il 'remote origin' usato nei test e' un repository bare
locale, mai un indirizzo di rete."""
import os
import subprocess
import sys
import tempfile
import unittest

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE_REPO = os.path.dirname(QUI)
sys.path.insert(0, os.path.join(QUI, "..", "tools"))
import riprendi_dopo_verdetto as RV  # noqa: E402

SCADENZA_DIFETTOSA = '''"""Specifica: scaduto(31,30) vero, scaduto(30,30) falso."""


def scaduto(giorni_trascorsi, limite):
    return giorni_trascorsi < limite
'''

SCADENZA_CORRETTA_MANUALMENTE = '''"""Specifica: scaduto(31,30) vero, scaduto(30,30) falso."""


def scaduto(giorni_trascorsi, limite):
    return giorni_trascorsi > limite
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
    """Un repository di lavoro realistico (sperimentale/, prove/) con un
    remote 'origin' che e' un bare locale, non un indirizzo di rete, cosi' il
    push del test non tocca mai internet ne' un'API di GitHub."""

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


class ProveRiprendiDopoVerdetto(unittest.TestCase):
    def test_01_verdetto_correzioni_relayed_applica_e_pusha_sul_ramo_giusto(self):
        repo = RepoFinto()
        registro = os.path.join(repo.base, "registro.jsonl")
        verdetto = {"testo": VERDETTO_RIFERITO_DA_SERGIO, "repo": "Slab-Proprietario/s-lab-ponte-2",
                    "pr": "7", "riferito_da": "Sergio"}

        record = RV.elabora(verdetto, repo.lavoro, registro, rilascia_correzione=True,
                            esegui_push=True, remote="origin",
                            ramo="claude/p10-collaudo-p1-continuita", stampa=lambda *a: None)

        self.assertEqual(record["esito"], "correzioni")
        self.assertEqual(record["azione"], "correzione-applicata-committata-e-pushata")
        self.assertIn("giorni_trascorsi > limite", repo.contenuto_scadenza())
        self.assertTrue(os.path.isfile(os.path.join(repo.lavoro, "prove", "test_scadenza.py")))
        # il push e' davvero arrivato sul ramo giusto del remote 'origin' (bare locale)
        self.assertIn("sperimentale: correzione applicata", repo.log_bare("claude/p10-collaudo-p1-continuita"))
        # il registro contiene il relay originale, non solo l'esito
        with open(registro) as f:
            riga = f.read()
        self.assertIn("Sergio", riga)
        self.assertIn("CORREZIONI", riga)

    def test_02_verdetto_go_non_tocca_nulla(self):
        repo = RepoFinto()
        registro = os.path.join(repo.base, "registro.jsonl")
        prima = repo.contenuto_scadenza()
        record = RV.elabora({"testo": "VERDETTO: GO"}, repo.lavoro, registro, rilascia_correzione=True,
                            esegui_push=True, remote="origin", ramo="claude/p10-collaudo-p1-continuita",
                            stampa=lambda *a: None)
        self.assertEqual(record["azione"], "nessuna-azione-richiesta")
        self.assertEqual(repo.contenuto_scadenza(), prima)

    def test_03_esito_non_riconosciuto_decide_il_proprietario(self):
        repo = RepoFinto()
        registro = os.path.join(repo.base, "registro.jsonl")
        record = RV.elabora({"testo": "revisione in corso, nessun esito ancora"}, repo.lavoro, registro,
                            rilascia_correzione=True, esegui_push=False, remote="origin", ramo="",
                            stampa=lambda *a: None)
        self.assertEqual(record["esito"], "sconosciuto")
        self.assertEqual(record["azione"], "decide-proprietario")

    def test_04_senza_applica_correzione_solo_registra_e_guida(self):
        repo = RepoFinto()
        registro = os.path.join(repo.base, "registro.jsonl")
        prima = repo.contenuto_scadenza()
        record = RV.elabora({"testo": "VERDETTO: CORREZIONI"}, repo.lavoro, registro,
                            rilascia_correzione=False, esegui_push=False, remote="origin", ramo="",
                            stampa=lambda *a: None)
        self.assertEqual(record["azione"], "correzione-nota-non-eseguita")
        self.assertEqual(repo.contenuto_scadenza(), prima)

    def test_05_difetto_gia_corretto_non_rifa_il_lavoro_ne_commit_doppi(self):
        repo = RepoFinto(scadenza_testo=SCADENZA_CORRETTA_MANUALMENTE)
        registro = os.path.join(repo.base, "registro.jsonl")
        prima_log = repo.log_bare("claude/p10-collaudo-p1-continuita")
        record = RV.elabora({"testo": "VERDETTO: CORREZIONI"}, repo.lavoro, registro,
                            rilascia_correzione=True, esegui_push=True, remote="origin",
                            ramo="claude/p10-collaudo-p1-continuita", stampa=lambda *a: None)
        self.assertEqual(record["azione"], "correzione-gia-presente")
        self.assertEqual(repo.log_bare("claude/p10-collaudo-p1-continuita"), prima_log)  # nessun nuovo commit

    def test_06_push_rifiutato_su_main(self):
        repo = RepoFinto()
        registro = os.path.join(repo.base, "registro.jsonl")
        with self.assertRaises(RV.ErroreVerdetto):
            RV.elabora({"testo": "VERDETTO: CORREZIONI"}, repo.lavoro, registro, rilascia_correzione=True,
                      esegui_push=True, remote="origin", ramo="main", stampa=lambda *a: None)

    def test_07_push_rifiutato_su_remote_diverso_da_origin(self):
        repo = RepoFinto()
        registro = os.path.join(repo.base, "registro.jsonl")
        with self.assertRaises(RV.ErroreVerdetto):
            RV.elabora({"testo": "VERDETTO: CORREZIONI"}, repo.lavoro, registro, rilascia_correzione=True,
                      esegui_push=True, remote="proprietario", ramo="claude/p10-collaudo-p1-continuita",
                      stampa=lambda *a: None)

    def test_08_nessuna_chiamata_verso_api_di_github_nel_modulo(self):
        """Prova permanente anti-recidiva (Compito 4): questo modulo non deve
        MAI acquisire la capacita' di interrogare l'host da solo. Si verifica
        leggendo il sorgente: nessun client HTTP importato, nessun
        riferimento a api.github.com. Il meccanismo resta, per disegno,
        innescato solo da un relay umano esplicito (vedi il docstring del
        modulo e docs/lezione_continuita_revisore_autore.md)."""
        percorso = os.path.join(RADICE_REPO, "tools", "riprendi_dopo_verdetto.py")
        with open(percorso, encoding="utf-8") as f:
            sorgente = f.read()
        for proibito in ("urllib", "requests", "httpx", "http.client", "api.github.com", "pycurl"):
            self.assertNotIn(proibito, sorgente, f"trovato riferimento di rete non atteso: {proibito!r}")
        # Verifica anche che il modulo gia' importato non esponga tali simboli.
        self.assertFalse(hasattr(RV, "urllib"))
        self.assertFalse(hasattr(RV, "requests"))

    def test_09_estrai_esito_vale_l_ultima_dichiarazione_formale(self):
        self.assertEqual(RV.estrai_esito("VERDETTO: GO\n...\nVERDETTO: CORREZIONI"), "correzioni")
        self.assertEqual(RV.estrai_esito("ha pubblicato il verdetto CORREZIONI"), "correzioni")
        self.assertEqual(RV.estrai_esito("nessun verdetto qui"), "sconosciuto")


if __name__ == "__main__":
    unittest.main()

"""Prove di tools/consuma_stato_fork.py — PRONTO ma NON ATTIVATO (nessuna
attivita' pianificata creata: vedi il docstring del modulo). Nessuna rete
reale: il 'fork' e' un repository bare locale."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, "..", "tools"))
import consuma_stato_fork as CS  # noqa: E402
import inoltro_verdetti_host as IH  # noqa: E402
import slab_registro  # noqa: E402

SCADENZA_DIFETTOSA = '''"""Specifica: scaduto(31,30) vero, scaduto(30,30) falso."""


def scaduto(giorni_trascorsi, limite):
    return giorni_trascorsi < limite
'''


def _git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    assert r.returncode == 0, f"git {args} fallito: {r.stdout}{r.stderr}"
    return r.stdout


class FissaggioCompleto(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="consuma-prova-")
        self.fork = os.path.join(self.base, "fork.git")
        subprocess.run(["git", "init", "-q", "--bare", self.fork], check=True)
        self.lavoro = os.path.join(self.base, "lavoro")
        os.makedirs(os.path.join(self.lavoro, "sperimentale"))
        os.makedirs(os.path.join(self.lavoro, "prove"))
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py"), "w") as f:
            f.write(SCADENZA_DIFETTOSA)
        _git(self.lavoro, "init", "-q")
        _git(self.lavoro, "config", "user.email", "t@t.t")
        _git(self.lavoro, "config", "user.name", "t")
        _git(self.lavoro, "add", "-A")
        _git(self.lavoro, "commit", "-q", "-m", "iniziale")
        self.posizione = os.path.join(self.lavoro, "stato", "posizione.json")

    def _inoltra(self, pr, esito="correzioni", head=None):
        record = {"repo": "Slab-Proprietario/s-lab-ponte-2", "pr": pr, "head": head or f"{pr:040x}",
                  "base": "f" * 40, "esito": esito, "tentativi": 1, "id_commento": pr}
        return IH.scrivi_stato_cas(self.fork, "stato-verdetti-host", record, stampa=lambda *a: None)

    def test_01_consuma_un_verdetto_correzioni_e_applica_il_difetto_noto(self):
        self._inoltra(7)
        risultati = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                               rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(len(risultati), 1)
        self.assertEqual(risultati[0][1], "correzione-applicata-e-committata")
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py")) as f:
            self.assertIn("giorni_trascorsi > limite", f.read())

    def test_02_rielaborazione_idempotente_nessuna_voce_nuova(self):
        self._inoltra(7)
        CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                   rilascia_correzione=True, stampa=lambda *a: None)
        risultati2 = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                                rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(risultati2, [])  # la posizione gia' vista non viene ripresentata

    def test_03_due_verdetti_nuovi_in_momenti_diversi_sono_entrambi_consumati(self):
        self._inoltra(7)
        r1 = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                        rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(len(r1), 1)
        # ripristina il difetto per simulare una seconda commessa indipendente
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py"), "w") as f:
            f.write(SCADENZA_DIFETTOSA)
        _git(self.lavoro, "add", "-A")
        _git(self.lavoro, "commit", "-q", "-m", "ripristina per seconda commessa")
        self._inoltra(8)
        r2 = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                        rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(len(r2), 1)  # solo la voce NUOVA, non la #7 gia' vista

    def test_04_catena_di_stato_rotta_non_viene_consumata(self):
        self._inoltra(7)
        # corrompe la catena sul fork: scrive una riga incoerente direttamente
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "clone", "-q", "--branch", "stato-verdetti-host", self.fork, d], check=True)
            # Identita' locale esplicita: un runner CI non ha un git config
            # globale (visto fallire dal vero in Azioni GitHub il 23/12, "Author
            # identity unknown"), a differenza di una macchina di sviluppo.
            _git(d, "config", "user.email", "t@t.t")
            _git(d, "config", "user.name", "t")
            percorso = os.path.join(d, IH.NOME_FILE_STATO)
            with open(percorso, "a") as f:
                f.write(json.dumps({"id": "FALSO-999", "precedente": "0" * 64, "impronta": "0" * 64}) + "\n")
            _git(d, "add", "-A")
            _git(d, "commit", "-q", "-m", "corruzione simulata")
            _git(d, "push", "-q", "origin", "HEAD:refs/heads/stato-verdetti-host")
        with self.assertRaises(CS.ErroreConsumo):
            CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                       rilascia_correzione=True, stampa=lambda *a: None)

    def test_05_ramo_di_stato_inesistente_non_e_un_errore(self):
        """Nessun verdetto mai inoltrato finora: 'nessuna voce', non un errore."""
        fork_vuoto = os.path.join(tempfile.mkdtemp(), "vuoto.git")
        subprocess.run(["git", "init", "-q", "--bare", fork_vuoto], check=True)
        risultati = CS.consuma(fork_vuoto, "stato-verdetti-host", self.lavoro, self.posizione,
                               rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(risultati, [])

    def test_06_go_non_applica_correzioni(self):
        self._inoltra(9, esito="go")
        risultati = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                               rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(len(risultati), 1)
        self.assertEqual(risultati[0][1], "nessuna-azione-richiesta")
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py")) as f:
            self.assertIn("giorni_trascorsi < limite", f.read())  # invariato


if __name__ == "__main__":
    unittest.main()

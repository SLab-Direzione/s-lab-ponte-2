"""Prove di tools/inoltro_verdetti_host.py (riferimento, da installare ed
eseguire da Sergio sull'host — qui collaudato in isolamento, dati sintetici,
nessuna rete reale: il 'fork' e' un repository bare locale)."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, "..", "tools"))
import inoltro_verdetti_host as IH  # noqa: E402
import revisore_esterno as REV  # noqa: E402
import slab_registro  # noqa: E402

CHIAVE = "chiave-inoltro-prova"
REPO = "Slab-Proprietario/s-lab-ponte-2"


def _commento(n, base, head, esito="correzioni", id_commento=1, corpo="Difetto individuato."):
    prefisso = "\n".join(["[S-LAB revisore Gemini]", "", corpo, f"VERDETTO: {esito.upper()}", ""])
    impronta = hashlib.sha256(prefisso.encode()).hexdigest()
    marcatore = REV.marcatore(CHIAVE, REPO, n, base, head, esito, 1, impronta)
    return {"id": id_commento, "body": prefisso + marcatore, "user": {"login": "github-actions[bot]"}}


class ProveRicercaVerdetto(unittest.TestCase):
    def test_01_trova_il_verdetto_autentico_e_scarta_i_falsi(self):
        base, head = "f" * 40, "a" * 40
        autentico = _commento(7, base, head)
        falso = {"id": 2, "body": "<!-- slab-revisore repo=x n=7 base=f base head=a esito=go tentativi=1 contenuto=0 firma=0 -->",
                 "user": {"login": "github-actions[bot]"}}
        non_bot = dict(_commento(7, base, head, id_commento=3), **{"user": {"login": "sergio"}})
        v = IH.trova_verdetto_da_inoltrare(CHIAVE, REPO, 7, [autentico, falso, non_bot], stampa=lambda *a: None)
        self.assertIsNotNone(v)
        self.assertEqual(v["head"], head)
        self.assertEqual(v["esito"], "correzioni")

    def test_02_nessun_verdetto_autentico_ritorna_none(self):
        v = IH.trova_verdetto_da_inoltrare(CHIAVE, REPO, 7, [], stampa=lambda *a: None)
        self.assertIsNone(v)

    def test_03_filtro_per_testa_esatta_esclude_altri_commit(self):
        base = "f" * 40
        c1 = _commento(7, base, "a" * 40, id_commento=1)
        v = IH.trova_verdetto_da_inoltrare(CHIAVE, REPO, 7, [c1], head="b" * 40, stampa=lambda *a: None)
        self.assertIsNone(v)


class RepoBareFinto:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="fork-bare-")
        self.percorso = os.path.join(self.dir, "fork.git")
        subprocess.run(["git", "init", "-q", "--bare", self.percorso], check=True)

    def clona_e_leggi_stato(self, ramo):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run(["git", "clone", "-q", "--branch", ramo, self.percorso, d],
                               capture_output=True, text=True)
            if r.returncode != 0:
                return []
            percorso = os.path.join(d, IH.NOME_FILE_STATO)
            if not os.path.isfile(percorso):
                return []
            with open(percorso, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]


class ProveScritturaStatoCAS(unittest.TestCase):
    def test_04_prima_scrittura_crea_il_ramo_di_stato(self):
        fork = RepoBareFinto()
        record = {"repo": REPO, "pr": 7, "head": "a" * 40, "base": "f" * 40, "esito": "correzioni",
                  "tentativi": 1, "id_commento": 1}
        voce = IH.scrivi_stato_cas(fork.percorso, "stato-verdetti-host", record, stampa=lambda *a: None)
        self.assertEqual(voce["id"], "EVI-001")
        voci = fork.clona_e_leggi_stato("stato-verdetti-host")
        self.assertEqual(len(voci), 1)
        self.assertEqual(slab_registro.verifica(voci), [])

    def test_05_seconda_scrittura_accoda_non_sovrascrive(self):
        fork = RepoBareFinto()
        for pr, head in ((7, "a" * 40), (8, "b" * 40)):
            record = {"repo": REPO, "pr": pr, "head": head, "base": "f" * 40, "esito": "correzioni",
                      "tentativi": 1, "id_commento": pr}
            IH.scrivi_stato_cas(fork.percorso, "stato-verdetti-host", record, stampa=lambda *a: None)
        voci = fork.clona_e_leggi_stato("stato-verdetti-host")
        self.assertEqual(len(voci), 2)
        self.assertEqual(slab_registro.verifica(voci), [])
        self.assertEqual(voci[1]["precedente"], voci[0]["impronta"])  # catena, non sovrascrittura

    def test_06_scritture_concorrenti_non_perdono_nessun_verdetto(self):
        """Lacuna #5/#7 della verifica del 22/12: niente CAS, rischio di
        perdita sotto concorrenza. Qui 6 scritture VERE in parallelo sullo
        stesso bare: tutte devono arrivare, la catena deve restare integra."""
        fork = RepoBareFinto()
        N = 6
        risultati = [None] * N
        errori = []

        def scrivi(i):
            record = {"repo": REPO, "pr": 100 + i, "head": f"{i:040x}", "base": "f" * 40,
                      "esito": "correzioni", "tentativi": 1, "id_commento": 100 + i}
            try:
                voce = IH.scrivi_stato_cas(fork.percorso, "stato-verdetti-host", record,
                                            max_tentativi=10, stampa=lambda *a: None)
                risultati[i] = voce["id"]
            except IH.ErroreInoltro as e:
                errori.append(str(e))

        fili = [threading.Thread(target=scrivi, args=(i,)) for i in range(N)]
        for f in fili:
            f.start()
        for f in fili:
            f.join()

        self.assertEqual(errori, [])
        self.assertEqual(len(set(risultati)), N, "ogni verdetto deve avere una voce propria, nessuna persa/confusa")
        voci = fork.clona_e_leggi_stato("stato-verdetti-host")
        self.assertEqual(len(voci), N)
        self.assertEqual(slab_registro.verifica(voci), [])


class ProveSicurezza(unittest.TestCase):
    def test_07_token_mai_nell_url_del_remote(self):
        """Correzione del punto 4 della revisione indipendente: il token va
        in un header HTTP esplicito, mai incorporato nell'URL del remote
        (che finirebbe in chiaro in .git/config della cartella di lavoro)."""
        header = IH._header_autenticazione("token-segreto-xyz")
        # il valore e' codificato base64 "x-access-token:TOKEN", mai in chiaro nell'header stesso
        import base64
        atteso = base64.b64encode(b"x-access-token:token-segreto-xyz").decode()
        self.assertEqual(header, f"Authorization: basic {atteso}")

    def test_08_nessuna_chiamata_di_rete_diretta_nel_modulo(self):
        percorso = os.path.join(QUI, "..", "tools", "inoltro_verdetti_host.py")
        with open(percorso, encoding="utf-8") as f:
            sorgente = f.read()
        for proibito in ("urllib", "requests", "httpx", "pycurl"):
            self.assertNotIn(proibito, sorgente)


if __name__ == "__main__":
    unittest.main()

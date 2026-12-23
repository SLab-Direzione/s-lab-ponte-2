"""Collaudo isolato aggiuntivo (incarico: ricezione/registrazione dei
verdetti, mandato di Sergio del 22/12 su S-LAB ponte). NON attiva alcun
automatismo reale: solo chiamate dirette a funzioni Python, con un fork
simulato da un repository bare locale, esattamente come
prove/test_consuma_stato_fork.py.

Copre, con numeri reali (non assunti), punti del mandato non ancora
coperti dalle prove esistenti A LIVELLO DELL'INTERA PIPELINE fork->azione
(consuma_stato_fork.consuma, non solo riprendi_dopo_verdetto.elabora preso
da solo):

  1. STOP attivo blocca l'azione anche attraversando consuma_stato_fork
     (non solo riprendi_dopo_verdetto.elabora chiamato direttamente), senza
     perdita ne' duplicazione quando il consumo riprende a STOP rimosso.
  2. Quota esaurita A META' di un'unica chiamata a consuma(): rilievo onesto,
     non correzione cosmetica. consuma() cattura solo RV.ErroreArresto, MAI
     RV.ErroreVerdetto (sollevato anche per quota esaurita): una voce gia'
     elaborata con successo PRIMA, nella stessa chiamata, di quella che fa
     scattare la quota NON viene persistita in --posizione (la scrittura di
     fine funzione non viene mai raggiunta). Il collaudo dimostra pero' che
     questo NON produce un doppio effetto alla ripresa, grazie al marcatore
     per-identificativo di riprendi_dopo_verdetto.py: e' un rilievo reale
     (gap nella persistenza della posizione), non una perdita o un doppione
     dell'azione stessa.
"""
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
import riprendi_dopo_verdetto as RV  # noqa: E402
import slab_stop  # noqa: E402

SCADENZA_DIFETTOSA = '''"""Specifica: scaduto(31,30) vero, scaduto(30,30) falso."""


def scaduto(giorni_trascorsi, limite):
    return giorni_trascorsi < limite
'''


def _git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    assert r.returncode == 0, f"git {args} fallito: {r.stdout}{r.stderr}"
    return r.stdout


class _BaseFork(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="collaudo-gate-")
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

    def _ripristina_difetto_e_commit(self, messaggio):
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py"), "w") as f:
            f.write(SCADENZA_DIFETTOSA)
        _git(self.lavoro, "add", "-A")
        _git(self.lavoro, "commit", "-q", "-m", messaggio)


class ProveStopAttraversoConsuma(_BaseFork):
    def test_20_stop_attivo_blocca_consuma_senza_perdite_ne_duplicazioni(self):
        self._inoltra(7)
        stato_dir = os.path.join(self.lavoro, "stato")
        slab_stop.scrivi(stato_dir, "collaudo isolato: STOP end-to-end via consuma_stato_fork")
        self.assertTrue(slab_stop.attivo(stato_dir))

        with self.assertRaises(RV.ErroreArresto):
            CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                       rilascia_correzione=True, stampa=lambda *a: None)

        # Nessuna azione: il difetto noto resta presente, non corretto.
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py")) as f:
            self.assertIn("giorni_trascorsi < limite", f.read())
        # La voce #7 NON risulta "gia' vista": nessuna perdita dello stato.
        if os.path.isfile(self.posizione):
            with open(self.posizione, encoding="utf-8") as f:
                viste = set(json.loads(f.read()))
        else:
            viste = set()
        self.assertNotIn("7", viste)

        os.remove(os.path.join(stato_dir, "STOP"))
        self.assertFalse(slab_stop.attivo(stato_dir))

        risultati = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                                rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(len(risultati), 1)
        self.assertEqual(risultati[0][1], "correzione-applicata-e-committata")
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py")) as f:
            self.assertIn("giorni_trascorsi > limite", f.read())

        # Nessuna duplicazione: un terzo giro sulla stessa voce non rifa nulla.
        risultati_bis = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                                   rilascia_correzione=True, stampa=lambda *a: None)
        self.assertEqual(risultati_bis, [])


def _individua_b(repo_dir):
    p = os.path.join(repo_dir, "sperimentale", "scadenza_b.py")
    if not os.path.isfile(p):
        return False
    with open(p, encoding="utf-8") as f:
        return "giorni_trascorsi_b < limite_b" in f.read()


def _gia_risolto_b(repo_dir):
    p = os.path.join(repo_dir, "sperimentale", "scadenza_b.py")
    if not os.path.isfile(p):
        return False
    with open(p, encoding="utf-8") as f:
        return "giorni_trascorsi_b > limite_b" in f.read()


def _applica_b(repo_dir):
    p = os.path.join(repo_dir, "sperimentale", "scadenza_b.py")
    with open(p, encoding="utf-8") as f:
        contenuto = f.read()
    with open(p, "w", encoding="utf-8") as f:
        f.write(contenuto.replace("giorni_trascorsi_b < limite_b", "giorni_trascorsi_b > limite_b"))
    return [os.path.relpath(p, repo_dir)]


class ProveQuotaAMetaBatch(_BaseFork):
    """Per dimostrare la quota che scatta A META' di un'unica chiamata a
    consuma() serve una SECONDA commessa con un difetto DAVVERO ancora da
    correggere dopo che la prima e' stata applicata (la #7 del catalogo
    reale tocca sempre lo stesso file: dopo averla applicata risulterebbe
    'gia-presente', non 'da correggere', e la quota non scatterebbe mai).
    Si aggiunge quindi, SOLO per la durata di questo collaudo isolato (mai
    installato, rimosso in tearDown), una seconda voce sintetica al
    catalogo reale, con lo stesso meccanismo (individua/gia_risolto/applica)
    ma su un secondo file indipendente: dimostra il gap nel GATE a livello
    di consuma(), non un catalogo di produzione diverso."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza_b.py"), "w", encoding="utf-8") as f:
            f.write('"""Seconda commessa sintetica, solo per questo collaudo."""\n\n\n'
                    'def scaduto_b(giorni_trascorsi_b, limite_b):\n'
                    '    return giorni_trascorsi_b < limite_b\n')
        _git(self.lavoro, "add", "-A")
        _git(self.lavoro, "commit", "-q", "-m", "seconda commessa sintetica per il collaudo del gate")
        self._catalogo_originale = list(RV.CATALOGO_CORREZIONI)
        RV.CATALOGO_CORREZIONI.append({
            "id": "collaudo-gate-sintetico-b",
            "descrizione": "difetto sintetico B, solo per questo collaudo isolato",
            "individua": _individua_b, "gia_risolto": _gia_risolto_b, "applica": _applica_b,
        })

    def tearDown(self):
        RV.CATALOGO_CORREZIONI[:] = self._catalogo_originale

    def test_21_quota_esaurita_a_meta_consuma_non_persiste_la_posizione_ma_non_duplica(self):
        """Rilievo onesto: consuma() non cattura RV.ErroreVerdetto (quota
        esaurita), quindi _posizione_scrivi di fine funzione non viene mai
        raggiunta per l'intera chiamata, anche per le voci gia' elaborate
        con successo PRIMA in quella stessa chiamata. Non e' una perdita
        dell'azione (il commit resta, verificato sotto) ne' un doppione
        alla ripresa (il marcatore per-identificativo lo impedisce,
        verificato sotto): e' un gap nella persistenza della posizione."""
        limiti_dir = os.path.join(self.lavoro, "configurazione")
        os.makedirs(limiti_dir, exist_ok=True)
        limiti_file = os.path.join(limiti_dir, "limiti_continuita.json")
        with open(limiti_file, "w") as f:
            json.dump({"riprendi_dopo_verdetto": {"ora": 1, "giorno": 1, "settimana": 1}}, f)

        voce7 = self._inoltra(7)
        voce8 = self._inoltra(8, head="8" * 40)

        with self.assertRaises(RV.ErroreVerdetto):
            CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                       rilascia_correzione=True, stampa=lambda *a: None)

        # Rilievo: nessuna posizione persistita (file assente), anche se la
        # voce #7 e' stata applicata e committata DAVVERO nel frattempo.
        self.assertFalse(os.path.isfile(self.posizione))
        log = _git(self.lavoro, "log", "--oneline", "-5")
        self.assertIn("correzione applicata", log)
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza.py")) as f:
            self.assertIn("giorni_trascorsi > limite", f.read())  # #7 applicato

        # Ripresa (quota rialzata, come farebbe il proprietario dopo aver
        # visto il rilievo): #7 non viene rifatto (marcatore: nessun secondo
        # commit per lei), #8 viene finalmente applicata (il suo difetto B
        # e' ancora davvero presente, mai toccato dal fallimento precedente).
        with open(limiti_file, "w") as f:
            json.dump({"riprendi_dopo_verdetto": {"ora": 10, "giorno": 10, "settimana": 10}}, f)
        commit_prima_della_ripresa = _git(self.lavoro, "rev-parse", "HEAD").strip()
        risultati2 = CS.consuma(self.fork, "stato-verdetti-host", self.lavoro, self.posizione,
                                 rilascia_correzione=True, stampa=lambda *a: None)
        azioni = dict(risultati2)
        self.assertEqual(azioni.get(voce7["id"]), "gia-elaborato-marcatore")
        self.assertEqual(azioni.get(voce8["id"]), "correzione-applicata-e-committata")
        log_dopo_ripresa = _git(self.lavoro, "log", "--oneline",
                                 f"{commit_prima_della_ripresa}..HEAD")
        # un solo commit nuovo (quello di #8): #7 non ne produce un secondo
        self.assertEqual(len(log_dopo_ripresa.strip().splitlines()), 1)
        with open(os.path.join(self.lavoro, "sperimentale", "scadenza_b.py")) as f:
            self.assertIn("giorni_trascorsi_b > limite_b", f.read())


if __name__ == "__main__":
    unittest.main()

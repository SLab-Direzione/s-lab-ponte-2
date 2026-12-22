"""Prova del difetto P1 sperimentale (collaudo ciclo Gemini-Claude): verifica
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

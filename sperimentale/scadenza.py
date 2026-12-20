"""Componente sperimentale, estraneo al codice del ponte: serve solo a
collaudare il ciclo reale di rilevazione (Gemini) e correzione (Claude).
Nessun percorso qui e' protetto (vedi PERCORSI_GIUDICE in revisore_esterno.py).

Specifica della funzione sottostante:

    scaduto(giorni_trascorsi, limite) restituisce Vero se e solo se il
    numero di giorni trascorsi SUPERA il limite (confronto stretto, non
    inclusivo: al limite esatto non e' ancora scaduto).

    Esempio vincolante: scaduto(giorni_trascorsi=31, limite=30) deve
    restituire Vero (31 supera 30, il limite e' superato).
    Esempio vincolante: scaduto(giorni_trascorsi=30, limite=30) deve
    restituire Falso (30 non supera 30, il limite e' stato raggiunto ma
    non superato).
"""


def scaduto(giorni_trascorsi, limite):
    return giorni_trascorsi < limite

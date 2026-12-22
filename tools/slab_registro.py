#!/usr/bin/env python3
"""slab_registro - memoria tecnica permanente: decisioni, divergenze, lezioni, evidenze.

Portato invariato da /home/claude/s-lab-prova, tools/slab_registro.py (ramo
claude/70-consolidamento-ondata-due), per riuso in s-lab-ponte-2 (lacuna #5
della verifica indipendente del 22/12: lo stato dei verdetti relayed non
aveva una catena di integrita', solo un JSONL semplice). Logica identica,
nessuna reinvenzione: tools/riprendi_dopo_verdetto.py lo usa ora come unico
backend per registrare i verdetti riferiti.

Un file JSON Lines in sola aggiunta, con catena di impronte SHA-256: ogni voce contiene
l'impronta della precedente, quindi una modifica, una cancellazione o un riordino di
voci passate viene rilevato da `verifica`. Formato aperto, leggibile senza questo
programma e senza alcun fornitore di IA.

Non sostituisce il registro degli incarichi di Orkestra (che resta unico): qui sta il
"perche'" delle scelte, non lo stato dei compiti.

Classi di evidenza (mandato 01, sez. 17):
  dichiarato | documentato | analizzato | collaudato | simulato | non_verificabile

Comandi
  aggiungi <file> --tipo T --titolo X --testo Y --autore A --evidenza C [--rif percorso[:sha256]]... [--chiude ID]
  verifica <file>                 esce 1 se la catena e' rotta
  elenca   <file> [--tipo T] [--aperte]
  esporta  <file> <out.md>        versione leggibile
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

TIPI = ("decisione", "divergenza", "lezione", "evidenza", "autorizzazione")
EVIDENZE = ("dichiarato", "documentato", "analizzato", "collaudato", "simulato", "non_verificabile")
GENESI = "0" * 64


def _canon(d: dict) -> bytes:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def leggi(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def verifica(voci: list[dict]) -> list[str]:
    errori, prev, ids = [], GENESI, set()
    for i, v in enumerate(voci, 1):
        corpo = {k: x for k, x in v.items() if k != "impronta"}
        if v.get("precedente") != prev:
            errori.append(f"voce {i} ({v.get('id')}): catena interrotta (precedente non corrisponde)")
        if hashlib.sha256(_canon(corpo)).hexdigest() != v.get("impronta"):
            errori.append(f"voce {i} ({v.get('id')}): contenuto alterato")
        if v.get("id") in ids:
            errori.append(f"voce {i}: identificativo duplicato {v.get('id')}")
        ids.add(v.get("id"))
        prev = v.get("impronta")
    return errori


def aggiungi(path: Path, a) -> dict:
    voci = leggi(path)
    err = verifica(voci)
    if err:
        raise SystemExit("registro gia' alterato, nessuna aggiunta:\n" + "\n".join(err))
    if a.tipo not in TIPI or a.evidenza not in EVIDENZE:
        raise SystemExit(f"tipo in {TIPI}, evidenza in {EVIDENZE}")
    rif = []
    for r in a.rif or []:
        p, _, h = r.partition(":")
        if not h and Path(p).is_file():
            h = hashlib.sha256(Path(p).read_bytes()).hexdigest()
        rif.append({"percorso": p, "sha256": h or None})
    if a.chiude and a.chiude not in {v["id"] for v in voci}:
        raise SystemExit(f"--chiude: voce {a.chiude} inesistente")
    n = sum(1 for v in voci if v["tipo"] == a.tipo) + 1
    corpo = {"id": f"{a.tipo[:3].upper()}-{n:03d}", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "tipo": a.tipo, "titolo": a.titolo, "testo": a.testo, "autore": a.autore, "evidenza": a.evidenza,
             "riferimenti": rif, "chiude": a.chiude, "precedente": voci[-1]["impronta"] if voci else GENESI}
    corpo["impronta"] = hashlib.sha256(_canon(corpo)).hexdigest()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(corpo, ensure_ascii=False) + "\n")
    return corpo


def aperte(voci):
    chiuse = {v["chiude"] for v in voci if v.get("chiude")}
    return [v for v in voci if v["tipo"] in ("divergenza", "autorizzazione") and v["id"] not in chiuse]


def esporta(voci, out: Path):
    err = verifica(voci)
    md = ["# Registro delle decisioni e delle divergenze", "",
          f"Voci: {len(voci)} · catena SHA-256: {'INTEGRA' if not err else 'ALTERATA'}"
          + (f" · ultima impronta `{voci[-1]['impronta'][:16]}…`" if voci else ""), ""]
    ap = aperte(voci)
    if ap:
        md += ["## Ancora aperte", ""] + [f"- **{v['id']}** {v['titolo']}" for v in ap] + [""]
    for t in TIPI:
        sel = [v for v in voci if v["tipo"] == t]
        if not sel:
            continue
        md += [f"## {t.capitalize()}", ""]
        for v in sel:
            md += [f"### {v['id']} — {v['titolo']}",
                   f"*{v['ts']} · autore: {v['autore']} · evidenza: {v['evidenza']}"
                   + (f" · chiude {v['chiude']}" if v.get('chiude') else "") + "*", "", v["testo"], ""]
            for r in v["riferimenti"]:
                md.append(f"- `{r['percorso']}`" + (f" sha256 `{r['sha256'][:16]}…`" if r.get("sha256") else ""))
            md.append("")
    out.write_text("\n".join(md), encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("aggiungi"); a.add_argument("file")
    for k in ("tipo", "titolo", "testo", "autore", "evidenza"):
        a.add_argument(f"--{k}", required=True)
    a.add_argument("--rif", action="append"); a.add_argument("--chiude")
    v = sub.add_parser("verifica"); v.add_argument("file")
    e = sub.add_parser("elenca"); e.add_argument("file"); e.add_argument("--tipo"); e.add_argument("--aperte", action="store_true")
    x = sub.add_parser("esporta"); x.add_argument("file"); x.add_argument("out")
    a_ = p.parse_args()
    f = Path(a_.file)
    if a_.cmd == "aggiungi":
        print(aggiungi(f, a_)["id"])
    elif a_.cmd == "verifica":
        err = verifica(leggi(f))
        print("catena integra" if not err else "\n".join(err))
        sys.exit(1 if err else 0)
    elif a_.cmd == "elenca":
        voci = leggi(f)
        sel = aperte(voci) if a_.aperte else [v for v in voci if not a_.tipo or v["tipo"] == a_.tipo]
        for v in sel:
            print(f"{v['id']}\t{v['evidenza']}\t{v['titolo']}")
    elif a_.cmd == "esporta":
        esporta(leggi(f), Path(a_.out))


if __name__ == "__main__":
    main()

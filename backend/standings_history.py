#!/usr/bin/env python3
"""Storico delle classifiche: una istantanea al giorno, per calcolare i
movimenti VERI di settimana in settimana.

Perche' esiste (11/12/2026). La pagina `/classifica-atp` mostrava una colonna
"Tend." col titolo "Variazione rispetto alla settimana scorsa" costruita sul
campo `movement` della fonte: su 300 righe, 299 dicevano "same" e una "new".
Cioe' una colonna che prometteva un'informazione e non ne dava nessuna.
Nel frattempo Search Console classificava `/classifica-atp` e `/classifica-wta`
fra le "scansionate, ma attualmente non indicizzate" (5 dicembre) e Bing le
marcava "Excluded": due motori diversi che leggono la stessa cosa, cioe' una
copia della classifica ufficiale senza niente che la fonte non abbia gia'.

I movimenti calcolati da noi sono l'unica parte di quella pagina che non si
trova altrove in italiano. Il file tiene solo {nome: posizione}, niente punti
e niente paesi: serve a fare una differenza, non a duplicare la classifica.

Uso:
  python3 standings_history.py                 aggiorna con i file correnti
  python3 standings_history.py --da-git        ricostruisce dallo storico git
"""
import json
import re
import subprocess
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'src' / 'data'
STORICO = DATA / 'standings-history.json'
GIORNI_TENUTI = 14


def chiave(nome: str) -> str:
    """Nome normalizzato per agganciare la stessa persona fra due istantanee.

    Serve perche' la fonte cambia la forma del nome fra uno scaricamento e
    l'altro: accenti, secondo cognome, ordine dei token. Misurato l'11/12/2026
    sulle due istantanee del 4 e dell'11 dicembre: con il confronto grezzo si
    agganciavano 244 nomi su 300, normalizzando 288. I dodici che restano fuori
    sono ancora forme diverse dello stesso nome, NON ingressi o uscite: per
    questo chi non si aggancia non viene mai presentato come nuovo o uscito.
    """
    s = unicodedata.normalize('NFKD', nome or '').encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\(.*?\)', ' ', s)          # "Darja Vidmanova (Darja Vidmanova)"
    s = re.sub(r'[^a-z ]', ' ', s)
    return ' '.join(sorted(t for t in s.split() if len(t) > 1))


def _leggi() -> dict:
    if STORICO.exists():
        try:
            return json.loads(STORICO.read_text())
        except Exception as e:
            print(f'[storico] file illeggibile ({e}), riparto da zero')
    return {}


def aggiungi(storico: dict, tour: str, righe: list, giorno: str) -> dict:
    """Mette (o sostituisce) l'istantanea di un giorno e pota le piu' vecchie."""
    posizioni = {r['player']: r['place'] for r in righe
                 if r.get('player') and isinstance(r.get('place'), int)}
    if not posizioni:
        return storico
    voci = [v for v in storico.get(tour, []) if v.get('data') != giorno]
    voci.append({'data': giorno, 'posizioni': posizioni})
    voci.sort(key=lambda v: v['data'])
    storico[tour] = voci[-GIORNI_TENUTI:]
    return storico


def salva(storico: dict) -> None:
    STORICO.write_text(json.dumps(storico, ensure_ascii=False, indent=1))
    righe = {t: len(v) for t, v in storico.items()}
    print(f'[storico] scritto {STORICO.name}: istantanee per tour {righe}')


def da_file_correnti() -> None:
    storico = _leggi()
    for tour, lab in (('ATP', 'atp'), ('WTA', 'wta')):
        f = DATA / f'standings-{lab}-ext.json'
        if not f.exists():
            continue
        d = json.loads(f.read_text())
        giorno = str(d.get('aggiornato_il') or '')[:10] or date.today().isoformat()
        storico = aggiungi(storico, tour, d.get('righe') or [], giorno)
    salva(storico)


def da_git() -> None:
    """Ricostruisce lo storico dai commit passati dei file di classifica.

    Una istantanea per giorno, l'ULTIMA di quel giorno: durante il giorno la
    classifica puo' essere riscaricata piu' volte, e quella che conta e' la
    versione con cui il sito e' rimasto.
    """
    storico = _leggi()
    for tour, lab in (('ATP', 'atp'), ('WTA', 'wta')):
        rel = f'src/data/standings-{lab}-ext.json'
        log = subprocess.run(['git', 'log', '--format=%H %ad', '--date=format:%Y-%m-%d',
                              f'-{GIORNI_TENUTI * 4}', '--', rel],
                             capture_output=True, text=True, cwd=ROOT)
        per_giorno = {}
        for riga in log.stdout.splitlines():
            sha, giorno = riga.split()[0], riga.split()[1]
            per_giorno.setdefault(giorno, sha)   # il primo = il piu' recente del giorno
        for giorno, sha in sorted(per_giorno.items()):
            out = subprocess.run(['git', 'show', f'{sha}:{rel}'],
                                 capture_output=True, text=True, cwd=ROOT)
            if out.returncode:
                continue
            try:
                righe = json.loads(out.stdout).get('righe') or []
            except Exception:
                continue
            storico = aggiungi(storico, tour, righe, giorno)
            print(f'[storico] {tour} {giorno}: {len(righe)} posizioni da {sha[:7]}')
    salva(storico)


if __name__ == '__main__':
    if '--da-git' in sys.argv:
        da_git()
    else:
        da_file_correnti()

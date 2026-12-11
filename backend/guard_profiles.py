#!/usr/bin/env python3
"""Guardia pre-commit sui profili (giocatori + tornei).

Un SINGOLO profilo malformato (prima riga != '---', tipicamente il JSON grezzo
del modello dentro un fence ```json invece della frontmatter YAML) fa fallire
`astro build` sull'intera collezione -> Cloudflare non pubblica nulla di nuovo
-> deploy bloccato in silenzio (successo il 14/11: roman-andres-burruchaga.md,
residuo di un backfill glitchato, trascinato nel commit dalla pipeline).

Questa guardia gira PRIMA del `git add` in daily.sh:
- se il file contiene un oggetto JSON completo, lo riconverte in frontmatter
  valida (stessa logica del generatore, `_write_frontmatter`);
- se non e' riparabile, lo rimuove dal commit (git rm) cosi' non raggiunge main.

Non blocca mai la pipeline: exit 0 sempre. Idempotente (sui profili gia' validi
non fa nulla).

Uso:
  python3 guard_profiles.py            # scansiona entrambe le collezioni
  python3 guard_profiles.py --dry-run  # segnala soltanto, non tocca niente
"""
from __future__ import annotations
import json, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import generate_profiles as gp

ROOT = Path(__file__).resolve().parent.parent
DIRS = [ROOT / 'src/content/giocatori-profilo', ROOT / 'src/content/tornei-profilo']
# Campi minimi richiesti dallo schema di ENTRAMBE le collezioni (content/config.ts)
REQUIRED = ('nome', 'slug_profilo', 'intro', 'descrizione')


def _first_line(path: Path) -> str:
    try:
        txt = path.read_text()
    except Exception:
        return ''
    for line in txt.splitlines():
        if line.strip():
            return line.strip()
    return ''


def repair(path: Path) -> bool:
    """Prova a riconvertire un JSON grezzo in frontmatter valida. True se riuscito."""
    try:
        raw = path.read_text()
    except Exception:
        return False
    m = re.search(r'\{.*\}', raw, re.S)  # dal primo { all'ultimo }
    if not m:
        return False
    try:
        data = json.loads(m.group(0))
    except Exception:
        return False
    if not isinstance(data, dict):
        return False
    body = data.get('corpo_markdown') or ''
    fm = {k: v for k, v in data.items() if k != 'corpo_markdown'}
    fm.setdefault('slug_profilo', path.stem)
    fm.setdefault('pubblicato', True)
    if not all(str(fm.get(k) or '').strip() for k in REQUIRED):
        return False
    gp._write_frontmatter(path, fm, body)
    return _first_line(path) == '---'


# ============================================================
# NAZIONALITA' COERENTE (aggiunto l'11/12/2026)
# ============================================================
# Il campo `nazionalita` e' un'ETICHETTA: compare nella riga di testata del
# profilo, nei dati strutturati e in tutto cio' che raggruppa i giocatori per
# paese. Il modello pero' lo riempiva in modi diversi, e misurando i 516
# profili sono venute fuori quattro etichette per i britannici ("Regno Unito",
# "Gran Bretagna", "Regno Unito (Gran Bretagna)", "Regno Unito (britannica)"),
# quattro per gli statunitensi, tre per Taipei e due per la Repubblica Ceca,
# piu' etichette che erano frasi intere: "Stati Uniti (nata in Moldavia; ha
# gareggiato per la Moldavia fino a ottobre 2022, poi per gli USA)".
# Conseguenze reali: un blocco "Altri giocatori" che non trovava connazionali
# (Sebastian Korda, unico "Statunitense" fra 47 "Stati Uniti", non ne aveva
# nessuno) e una riga di testata che diventava un paragrafo.
# La sfumatura non si perde: in tutti i casi col parentetico il corpo del
# profilo la racconta per esteso, con le date. Qui si tocca solo l'etichetta.
# Conservativo: se il risultato non e' un paese riconosciuto, non cambia
# niente e lo segnala.

PAESI = {
    'Andorra', 'Argentina', 'Armenia', 'Australia', 'Austria', 'Belgio',
    'Bielorussia', 'Bolivia', 'Bosnia ed Erzegovina', 'Brasile', 'Bulgaria',
    'Canada', 'Cile', 'Cina', 'Cipro', 'Colombia', "Costa d'Avorio",
    'Croazia', 'Danimarca', 'Egitto', 'Filippine', 'Finlandia', 'Francia',
    'Georgia', 'Germania', 'Giappone', 'Giordania', 'Gran Bretagna', 'Grecia',
    'Hong Kong', 'India', 'Indonesia', 'Italia', 'Kazakistan', 'Lettonia',
    'Lituania', 'Macedonia del Nord', 'Marocco', 'Messico', 'Monaco',
    'Norvegia', 'Paesi Bassi', 'Paraguay', 'Perù', 'Polonia', 'Portogallo',
    'Repubblica Ceca', 'Romania', 'Russia', 'Serbia', 'Siria', 'Slovacchia',
    'Slovenia', 'Spagna', 'Stati Uniti', 'Sudafrica', 'Svezia', 'Svizzera',
    'Taipei Cinese', 'Thailandia', 'Tunisia', 'Turchia', 'Ucraina',
    'Ungheria', 'Uruguay', 'Uzbekistan',
}

# Varianti viste davvero nei dati. "Gran Bretagna" e' la forma scelta perche'
# e' la nazione sportiva (GBR) ed e' quella che la tavola delle classifiche
# mostra accanto ai link ai profili: due etichette diverse per lo stesso
# giocatore sulla stessa schermata erano il caso peggiore.
ALIAS_PAESE = {
    'statunitense': 'Stati Uniti',
    'usa': 'Stati Uniti',
    'stati uniti d\'america': 'Stati Uniti',
    'regno unito': 'Gran Bretagna',
    'britannica': 'Gran Bretagna',
    'britannico': 'Gran Bretagna',
    'ceca': 'Repubblica Ceca',
    'taipei cinese': 'Taipei Cinese',
    'taiwan': 'Taipei Cinese',
    'hong kong, cina': 'Hong Kong',
    'cechia': 'Repubblica Ceca',
}


def _paese_canonico(valore: str):
    """Etichetta canonica per questo valore, o None se non riconosciuta."""
    v = (valore or '').strip().strip('"').strip()
    if not v:
        return None
    if v in PAESI:
        return v
    if v.lower() in ALIAS_PAESE:
        return ALIAS_PAESE[v.lower()]
    # "Stati Uniti (indo-americana)" -> prova la parte prima della parentesi,
    # poi, se non basta, la prima parte prima di una virgola.
    for pezzo in (v.split('(')[0], v.split('(')[0].split(',')[0]):
        pezzo = pezzo.strip().rstrip(';').strip()
        if pezzo in PAESI:
            return pezzo
        if pezzo.lower() in ALIAS_PAESE:
            return ALIAS_PAESE[pezzo.lower()]
    return None


def normalizza_nazionalita(dry: bool = False) -> tuple[int, int]:
    """Riscrive il campo nazionalita' dove non e' l'etichetta canonica."""
    cambiati = ignorati = 0
    for d in DIRS:
        if not d.exists():
            continue
        for path in sorted(d.glob('*.md')):
            try:
                txt = path.read_text()
            except Exception:
                continue
            m = re.search(r'^nazionalita:[ \t]*"?(.*?)"?[ \t]*$', txt, re.M)
            if not m:
                continue
            attuale = m.group(1).strip()
            giusto = _paese_canonico(attuale)
            if giusto is None:
                print(f'[guard] nazionalita non riconosciuta, lasciata stare: '
                      f'{path.name}: "{attuale}"', flush=True)
                ignorati += 1
                continue
            if giusto == attuale:
                continue
            print(f'[guard] nazionalita {path.name}: "{attuale}" -> "{giusto}"', flush=True)
            cambiati += 1
            if dry:
                continue
            nuovo = txt[:m.start()] + f'nazionalita: "{giusto}"' + txt[m.end():]
            path.write_text(nuovo)
    if cambiati == 0 and ignorati == 0:
        print('[guard] nazionalita: tutte coerenti.', flush=True)
    return cambiati, ignorati


def main():
    dry = '--dry-run' in sys.argv[1:]
    fixed = removed = bad = 0
    for d in DIRS:
        if not d.exists():
            continue
        for path in sorted(d.glob('*.md')):
            if _first_line(path) == '---':
                continue
            bad += 1
            print(f'[guard] profilo malformato: {path.relative_to(ROOT)}', flush=True)
            if dry:
                continue
            if repair(path):
                print('[guard]   -> RIPARATO (JSON -> frontmatter)', flush=True)
                fixed += 1
            else:
                subprocess.run(['git', 'rm', '-f', '--ignore-unmatch', str(path)],
                               cwd=ROOT, capture_output=True)
                if path.exists():
                    try:
                        path.unlink()
                    except Exception:
                        pass
                print('[guard]   -> NON riparabile: RIMOSSO dal commit', flush=True)
                removed += 1
    normalizza_nazionalita(dry)
    if bad == 0:
        print('[guard] profili OK: nessun malformato.', flush=True)
    else:
        print(f'[guard] profili malformati: {bad} ({fixed} riparati, {removed} rimossi)', flush=True)
    sys.exit(0)


if __name__ == '__main__':
    main()

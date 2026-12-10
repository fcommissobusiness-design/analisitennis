"""Classifiche ATP/WTA da fonte web, come alternativa all'API.

Perche' esiste: fino al 10/12/2026 l'unica fonte delle classifiche era
api-tennis.com. Quando quell'abbonamento si e' fermato (cod 1006), la
pagina /classifica-atp, che e' la singola pagina con piu' impressioni del
sito (11.083 in 90 giorni su GSC), e' rimasta congelata. Una sola fonte
per un dato pubblico e' una fragilita' inutile.

Fonte usata: tennisexplorer.com. Scelta cosi':
  - atptour.com risponde con una sfida anti-bot di Cloudflare anche su
    robots.txt. NON si aggira: e' fuori discussione.
  - live-tennis.eu: stesso blocco (403).
  - tennisexplorer.com: robots.txt consente /ranking/ (vieta solo
    /redirect/, /terms-of-use/, /contact/) e risponde regolarmente.

ATTENZIONE, scadenza nota: il sito annuncia che dal 16/12/2026 migra su
Flashscore. Quando smettera' di rispondere, qui va messa un'altra fonte:
la funzione scarica() e' l'unico punto da cambiare.

I movimenti (salito/sceso) non sono nella pagina: si ricavano
confrontando con la classifica precedente gia' salvata, che e' anche piu'
affidabile perche' il confronto e' nostro.

Uso:
    python3 fetch_standings_web.py          # scrive atp e wta
    python3 fetch_standings_web.py atp      # solo atp
"""
import json
import re
import html
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    def _adesso():
        return datetime.now(ZoneInfo('Europe/Rome'))
except Exception:
    def _adesso():
        return datetime.now()

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'src' / 'data'
BASE = 'https://www.tennisexplorer.com/ranking/'
PERCORSO = {'atp': 'atp-men', 'wta': 'wta-women'}
UA = 'Mozilla/5.0 (compatible; AnalisiTennisBot/1.0; +https://analisitennis.it)'

RIGA = re.compile(
    r'<td class="rank first">(\d+)\.</td>\s*'
    r'<td class="prevrank">.*?</td>\s*'
    r'<td class="t-name"><a[^>]*>(.*?)</a></td>\s*'
    r'<td class="tl">.*?</span>(.*?)</a>.*?'
    r'<td class="long-point">(\d+)</td>',
    re.S)

# La fonte scrive "Cognome Nome", il sito usa "Nome Cognome". Girare la
# prima parola in fondo funziona su "Sinner Jannik" ma DISTRUGGE i cognomi
# composti: "De Minaur Alex" diventava "Minaur Alex De", "Davidovich Fokina
# Alejandro" diventava "Fokina Alejandro Davidovich". Con quel metodo 16
# giocatori su 100 entravano in classifica con un nome inventato, e
# sembravano nuovi ingressi.
#
# Metodo vero: non si indovina, si riconosce. Lo stesso giocatore scritto
# nei due ordini ha le STESSE parole, quindi si confronta l'insieme delle
# parole con i nomi che gia' conosciamo (classifiche precedenti + profili).
# Solo se nessuno corrisponde si ripiega sull'inversione semplice.
import unicodedata


# Lettere che NFKD non scompone perche' non sono "base + diacritico" ma
# lettere a se': senza questa tabella "Møller" diventava il token "ller" e
# "Kjær" diventava "kj", quindi i nomi scandinavi si spezzavano in frammenti
# e l'aggancio giocatore-profilo (classifiche, articoli, cover, scontri
# diretti) poteva fallire. Traslitterazione standard dei rispettivi alfabeti.
_TRASLITTERA = str.maketrans({
    'æ': 'ae', 'Æ': 'ae', 'ø': 'oe', 'Ø': 'oe', 'å': 'aa', 'Å': 'aa',
    'œ': 'oe', 'Œ': 'oe', 'ß': 'ss', 'đ': 'd', 'Đ': 'd', 'ð': 'd',
    'Ð': 'd', 'ł': 'l', 'Ł': 'l', 'þ': 'th', 'Þ': 'th', 'ı': 'i',
    'ħ': 'h', 'ŧ': 't', 'ơ': 'o', 'ư': 'u', 'ĸ': 'k',
})


def _chiave(nome):
    # Vedi _TRASLITTERA in generate_profiles: senza questo passaggio "Kjær"
    # diventa il token "kj" e il giocatore non si aggancia al suo profilo.
    s = unicodedata.normalize('NFKD', (nome or '').translate(_TRASLITTERA))
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z ]", ' ', s.lower().replace('-', ' '))
    return frozenset(p for p in s.split() if p)


def _nomi_noti():
    """Chiave per token -> grafia canonica del nome.

    ORDINE IMPORTANTE (corretto l'11/12/2026): PRIMA i profili, poi gli
    standings. I nomi dei profili li ha verificati il documentalista su fonti
    ufficiali; quelli degli standings portano la grafia della fonte web, che
    scrive senza diacritici ("Jiri Lehecka", "Federico Cina") e a volte
    inverte nome e cognome ("Martin Etcheverry Tomas"). Con setdefault e gli
    standings letti per primi vinceva la grafia sbagliata, che veniva
    riscritta nel file e quindi vinceva di nuovo al giro dopo: un errore che
    si autoconfermava. Erano 75 nomi su 600 righe di classifica.
    """
    da_profili, da_standings = {}, {}
    prof = ROOT / 'src' / 'content' / 'giocatori-profilo'
    for f in prof.glob('*.md'):
        m = re.search(r'^nome:\s*"(.*?)"', f.read_text(errors='ignore'), re.M)
        if m:
            da_profili.setdefault(_chiave(m.group(1)), m.group(1))
    for f in list(DATA.glob('standings-*.json')):
        try:
            for r in json.loads(f.read_text()).get('righe') or []:
                n = r.get('player')
                if n:
                    da_standings.setdefault(_chiave(n), n)
        except Exception:
            pass
    return da_profili, da_standings


def _nome_profilo_tollerante(grezzo):
    """Grafia canonica quando il token set non combacia esattamente, cioe'
    sulle varianti di traslitterazione: la classifica dice "Georgia Pedone",
    il profilo verificato dice "Giorgia Pedone". Riusa _stessa_persona di
    generate_profiles, che ha soglie strette e un test di regressione sui
    515 profili (0 fusioni indebite: "Xinyu Wang" e "Wang Xiyu" restano due
    giocatrici distinte). Se il modulo non e' importabile, si rinuncia e
    resta il match esatto."""
    global _GP, _PROF_CACHE
    if _GP is None:
        try:
            import generate_profiles as _gp
            _GP = _gp
            # In cache: _profili_esistenti() rilegge i 515 file a ogni
            # chiamata, e qui si chiama una volta per nome non agganciato.
            _PROF_CACHE = [n for _s, n in _gp._profili_esistenti()]
        except Exception:
            _GP = False
            _PROF_CACHE = []
    if not _GP:
        return None
    for nome in _PROF_CACHE:
        if _GP._stessa_persona(grezzo, nome):
            return nome
    return None


_NOTI = None
_GP = None
_PROF_CACHE = []


def _nome_italiano(raw):
    global _NOTI
    if _NOTI is None:
        _NOTI = _nomi_noti()
    da_profili, da_standings = _NOTI
    grezzo = html.unescape(raw).strip()
    # Ordine di precedenza, e conta: la grafia dei profili vince sempre su
    # quella degli standings, anche quando gli standings hanno un match
    # esatto. Altrimenti "Yulia Starodubtseva" (fonte web) trovava se stessa
    # negli standings del giorno prima e il confronto tollerante contro il
    # profilo "Yuliia Starodubtseva" non veniva mai raggiunto: la grafia
    # sbagliata continuava a riscriversi da sola.
    noto = da_profili.get(_chiave(grezzo))
    if noto:
        return noto
    noto = _nome_profilo_tollerante(grezzo)
    if noto:
        return noto
    noto = da_standings.get(_chiave(grezzo))
    if noto:
        return noto
    parti = grezzo.split()
    if len(parti) < 2:
        return grezzo
    return ' '.join(parti[1:] + parti[:1])


def scarica(tour, pagine=6):
    """Le righe della classifica, in ordine di posizione. 50 per pagina."""
    righe = []
    for n in range(1, pagine + 1):
        url = BASE + PERCORSO[tour] + ('/' if n == 1 else f'/?page={n}')
        r = requests.get(url, headers={'User-Agent': UA}, timeout=30)
        r.raise_for_status()
        trovate = 0
        for m in RIGA.finditer(r.text):
            pos, nome, paese, punti = m.groups()
            righe.append({
                'place': int(pos),
                'player': _nome_italiano(nome),
                'points': punti,
                'country': html.unescape(paese).strip(),
                'movement': 'same',
            })
            trovate += 1
        if trovate == 0:
            print(f'[web] {tour} pagina {n}: nessuna riga, mi fermo', flush=True)
            break
        if n < pagine:
            time.sleep(1.2)   # garbo verso la fonte
    # dedup per posizione, tenendo la prima
    viste, out = set(), []
    for r in righe:
        if r['place'] in viste:
            continue
        viste.add(r['place'])
        out.append(r)
    return sorted(out, key=lambda r: r['place'])


def _movimenti(righe, tour):
    """Salito/sceso/nuovo rispetto alla classifica precedente su disco."""
    vecchio = {}
    for nome_file in (f'standings-{tour}-ext.json', f'standings-{tour}.json'):
        f = DATA / nome_file
        if f.exists():
            try:
                for r in json.loads(f.read_text()).get('righe') or []:
                    vecchio.setdefault(r.get('player'), r.get('place'))
            except Exception:
                pass
    for r in righe:
        prima = vecchio.get(r['player'])
        if prima is None:
            r['movement'] = 'new'
        elif r['place'] < prima:
            r['movement'] = 'up'
        elif r['place'] > prima:
            r['movement'] = 'down'
        else:
            r['movement'] = 'same'
    return righe


def aggiorna(tour):
    righe = scarica(tour)
    if len(righe) < 100:
        print(f'[web] {tour}: solo {len(righe)} righe, troppo poche: '
              f'NON sovrascrivo i dati esistenti', file=sys.stderr)
        return False
    righe = _movimenti(righe, tour)
    quando = _adesso().strftime('%Y-%m-%dT%H:%M')
    circuito = tour.upper()
    for nome_file, quante in ((f'standings-{tour}.json', 100),
                              (f'standings-{tour}-ext.json', 300)):
        (DATA / nome_file).write_text(json.dumps({
            'circuito': circuito,
            'aggiornato_il': quando,
            # La pagina dichiara la fonte vera: scriveva "API Tennis" anche
            # quando il dato arrivava da qui, ed era un'attribuzione falsa.
            'fonte': 'Tennis Explorer',
            'righe': righe[:quante],
        }, ensure_ascii=False, indent=2))
    n1 = righe[0]
    print(f'[web] {circuito}: {len(righe)} giocatori, n.1 {n1["player"]} '
          f'({n1["points"]} punti). Scritti {tour} e {tour}-ext.', flush=True)
    return True


if __name__ == '__main__':
    tours = sys.argv[1:] or ['atp', 'wta']
    ok = True
    for t in tours:
        if t not in PERCORSO:
            print(f'tour sconosciuto: {t}', file=sys.stderr)
            ok = False
            continue
        try:
            ok = aggiorna(t) and ok
        except Exception as e:
            print(f'[web] {t} fallito: {e}', file=sys.stderr)
            ok = False
    sys.exit(0 if ok else 1)

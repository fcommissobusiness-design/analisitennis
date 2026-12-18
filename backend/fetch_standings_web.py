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


# --- ripiego ESPN -----------------------------------------------------
# Il 13/12/2026 tennisexplorer.com annuncia in home: "On 16 December,
# TennisExplorer will move to Flashscore". Flashscore non e' utilizzabile
# con una richiesta semplice (costruisce la tabella in JavaScript: l'HTML
# servito non contiene un solo nome di giocatore, verificato). ESPN invece
# serve la tabella gia' nell'HTML, e il suo robots.txt non vieta la
# sezione tennis.
#
# E' un ripiego, non un pari: ESPN arriva a 150 posizioni invece di 300 e
# NON espone la nazionalita'. Quella la recuperiamo dal nostro stesso dato
# precedente; per chi entra in classifica da zero resta vuota, che e'
# meglio di una bandiera inventata.
ESPN = {'atp': 'https://www.espn.com/tennis/rankings',
        'wta': 'https://www.espn.com/tennis/rankings/_/type/wta'}

_RIGA_ESPN = re.compile(r'<tr[^>]*>(.*?)</tr>', re.S)
_CELLA_ESPN = re.compile(r'<t[dh][^>]*>(.*?)</t[dh]>', re.S)


def _paesi_noti(tour):
    """player -> country dal dato gia' sul disco, prima di sovrascriverlo."""
    mappa = {}
    for nome_file in (f'standings-{tour}-ext.json', f'standings-{tour}.json'):
        f = DATA / nome_file
        if not f.exists():
            continue
        try:
            for r in json.loads(f.read_text()).get('righe', []):
                if r.get('player') and r.get('country'):
                    mappa.setdefault(r['player'], r['country'])
        except Exception:
            continue
    return mappa


def _aggancia_noto(nome, noti):
    """ESPN scrive certi nomi in un'altra forma: 'McNally Catherine' per
    'Caty McNally', 'Kwon SoonWoo' per 'Soon Woo Kwon', 'Aleksandr' per
    'Alexander'. Invece di una lista di eccezioni che invecchia, aggancio
    per cognome, ma SOLO se il candidato e' uno solo: altrimenti due
    fratelli con lo stesso cognome (Cerundolo) si scambierebbero di posto.
    Se il candidato non e' unico tengo il nome di ESPN cosi' com'e'."""
    if nome in noti:
        return nome
    pezzi = [t for t in re.split(r'[\s.]+', nome) if len(t) >= 4]
    for t in sorted(pezzi, key=len, reverse=True):
        cand = [n for n in noti
                if t.lower() in [x.lower() for x in re.split(r'[\s.]+', n)]]
        if len(cand) == 1:
            return cand[0]
    return nome


def scarica_espn(tour):
    """Stessa forma di riga di scarica(), da ESPN. Fino a 150 posizioni."""
    paesi = _paesi_noti(tour)
    noti = set(paesi)
    r = requests.get(ESPN[tour], headers={'User-Agent': UA}, timeout=30)
    r.raise_for_status()
    righe = []
    for blocco in _RIGA_ESPN.findall(r.text):
        celle = [html.unescape(re.sub(r'<[^>]+>', '', c)).strip()
                 for c in _CELLA_ESPN.findall(blocco)]
        # rk | movimento | nome | punti | eta
        if len(celle) < 5 or not celle[0].isdigit():
            continue
        nome = _aggancia_noto(_nome_italiano(celle[2]), noti)
        punti = celle[3].replace(',', '').replace('.', '').strip()
        if not punti.isdigit():
            continue
        righe.append({
            'place': int(celle[0]),
            'player': nome,
            'points': punti,
            'country': paesi.get(nome, ''),
            'movement': 'same',
        })
    viste, out = set(), []
    for riga in righe:
        if riga['place'] in viste:
            continue
        viste.add(riga['place'])
        out.append(riga)
    senza_paese = sum(1 for x in out if not x['country'])
    print(f'[espn] {tour}: {len(out)} righe, {senza_paese} senza nazionalita\'',
          flush=True)
    return sorted(out, key=lambda x: x['place'])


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


def _aggiorna(tour):
    """Scrive la classifica scegliendo la fonte PIU' PROFONDA disponibile.

    Prima si sceglieva su una soglia fissa: si usava la primaria se dava
    almeno 100 righe, e solo sotto quella si provava il ripiego. Bastava
    quindi che Tennis Explorer servisse una pagina parziale da 120 righe
    perche' scrivessimo 120 posizioni dichiarando "Tennis Explorer",
    perdendone 180 IN SILENZIO e senza nemmeno provare ESPN, che ne da'
    150. Il 16/12/2026 la primaria chiude: una degradazione parziale e'
    piu' probabile di una morte netta, ed e' il caso che la soglia non
    vedeva. Ora si guarda la profondita', non una soglia.

    I 103 profili pubblicati che stanno fra la 151 e la 300 perdono la
    posizione nel titolo se il dato si ferma a 150: non si rattoppa
    unendo righe vecchie a righe nuove, perche' sarebbe dato stantio
    spacciato per fresco. Si prende il meglio disponibile e lo si dice.
    """
    PIENA = 300
    candidati = []

    def prova(nome, fn):
        try:
            righe = fn(tour)
        except Exception as e:
            print(f'[web] {tour}: {nome} KO ({e})', file=sys.stderr)
            return
        if righe:
            candidati.append((nome, righe))
            print(f'[web] {tour}: {nome} -> {len(righe)} righe', file=sys.stderr)

    prova('Tennis Explorer', scarica)
    # Il ripiego si prova ogni volta che la primaria non arriva in fondo,
    # non solo quando crolla sotto le 100.
    if not candidati or max(len(r) for _, r in candidati) < PIENA:
        prova('ESPN', scarica_espn)

    if not candidati:
        print(f'[web] {tour}: nessuna fonte ha risposto: NON sovrascrivo',
              file=sys.stderr)
        return False

    fonte, righe = max(candidati, key=lambda c: len(c[1]))
    if len(candidati) > 1:
        print(f'[web] {tour}: scelta {fonte} ({len(righe)} righe), la piu\' '
              f'profonda fra ' + ', '.join(f'{n} {len(r)}' for n, r in candidati),
              file=sys.stderr)

    if len(righe) < 100:
        print(f'[web] {tour}: solo {len(righe)} righe, troppo poche: '
              f'NON sovrascrivo i dati esistenti', file=sys.stderr)
        return False

    # Se la fonte scelta e' meno profonda di quello che abbiamo gia' in
    # casa, la domanda giusta non e' "quante righe mi da'" ma "e' una
    # classifica NUOVA". ATP e WTA aggiornano il lunedi': fra un lunedi' e
    # l'altro le posizioni non si muovono.
    #
    # Il 16/12/2026 Tennis Explorer ha chiuso davvero (301 su flashscore.com,
    # zero righe) ed ESPN dava 150 righe IDENTICHE alle prime 150 delle
    # nostre 300 del 14/12: stessi giocatori, stessi punti, 150 su 150 su
    # entrambi i circuiti. Riscrivere avrebbe buttato 150 posizioni corrette,
    # e con loro il ranking nel titolo di 103 profili pubblicati, in cambio
    # di niente. La scelta per profondita' introdotta il 15/12 guardava solo
    # le fonti fra loro, non quello che gia' pubblichiamo: questo e' il buco.
    #
    # Regola: se il nuovo e' piu' corto del vecchio e i due vanno d'accordo
    # su TUTTA la sovrapposizione (giocatore e punti), il vecchio e' la
    # stessa classifica, solo piu' completa, e si tiene. Se non vanno
    # d'accordo la classifica si e' mossa, il vecchio e' stantio, e si
    # scrive il nuovo anche se corto, gridandolo nel log.
    f_ext = DATA / f'standings-{tour}-ext.json'
    esistenti = []
    if f_ext.exists():
        try:
            esistenti = json.loads(f_ext.read_text()).get('righe', [])
        except Exception:
            esistenti = []
    if len(esistenti) > len(righe):
        n = len(righe)
        def _stessa(a, b):
            return ((a.get('player') or '').strip().lower()
                    == (b.get('player') or '').strip().lower()
                    and a.get('points') == b.get('points'))
        if all(_stessa(esistenti[i], righe[i]) for i in range(n)):
            print(f'[web] {tour}: {fonte} da\' {n} righe, ne abbiamo gia\' '
                  f'{len(esistenti)} e combaciano tutte e {n}: e\' la stessa '
                  f'classifica, tengo le nostre. Nessuna posizione persa.',
                  file=sys.stderr)
            return True
        print(f'[web] {tour}: ATTENZIONE, si passa da {len(esistenti)} a {n} '
              f'posizioni. La classifica e\' cambiata, quindi le nostre '
              f'{len(esistenti)} sono stantie e scrivo le {n} nuove: i '
              f'profili oltre la {n} perdono il ranking nel titolo.',
              file=sys.stderr)

    righe = _movimenti(righe, tour)
    quando = _adesso().strftime('%Y-%m-%dT%H:%M')
    circuito = tour.upper()
    for nome_file, quante in ((f'standings-{tour}.json', 100),
                              (f'standings-{tour}-ext.json', PIENA)):
        (DATA / nome_file).write_text(json.dumps({
            'circuito': circuito,
            'aggiornato_il': quando,
            # La pagina dichiara la fonte vera: scriveva "API Tennis" anche
            # quando il dato arrivava da qui, ed era un'attribuzione falsa.
            'fonte': fonte,
            'righe': righe[:quante],
        }, ensure_ascii=False, indent=2))
    n1 = righe[0]
    print(f'[web] {circuito}: {len(righe)} giocatori da {fonte}, '
          f'n.1 {n1["player"]} ({n1["points"]} punti). '
          f'Scritti {tour} e {tour}-ext.', flush=True)
    return True

def archivia_storico():
    """Archivia un'istantanea delle classifiche appena scritte.

    Sta qui, e non sotto __main__, per una ragione trovata il 18/12/2026:
    la pipeline non esegue questo file, lo IMPORTA. daily_evergreen.sh chiama
    fetch_standings.py, che fa `import fetch_standings_web as _web` e poi
    `_web.aggiorna(tour)`. Il blocco sotto `if __name__ == "__main__"` non
    veniva percio' mai eseguito dal run quotidiano: funzionava solo quando lo
    lanciavo a mano per provarlo, ed e' esattamente cosi' che era stato
    verificato il 17/12. L'archivio e' rimasto fermo al 14 dicembre senza che
    niente lo dicesse.

    Archivia per EDIZIONE di classifica (chiave `aggiornato_il`), non per
    giorno in cui guardiamo: rieseguirlo e' innocuo. Non puo' far fallire
    l'aggiornamento: al massimo si perde un'istantanea.
    """
    try:
        import standings_history
        standings_history.da_file_correnti()
    except Exception as e:
        print(f'[web] storico non aggiornato ({e})', file=sys.stderr)


def aggiorna(tour):
    """Scrive la classifica e archivia l'istantanea. Vedi _aggiorna()."""
    esito = _aggiorna(tour)
    if esito:
        archivia_storico()
    return esito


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

    # ISTANTANEA NELLO STORICO (16/12/2026)
    #
    # Lo storico delle posizioni lo scriveva SOLO fetch_standings.py, cioe' la
    # strada che passa dall'API. L'API non e' pagata dal 06/12 e da allora gira
    # sempre questo ripiego, che l'archivio non lo toccava: l'ultima istantanea
    # era dell'11/12, messa a mano il giorno in cui la funzione e' nata.
    #
    # Perche' conta. I movimenti calcolati da noi sono l'unica parte della
    # pagina /classifica-atp che non si trova altrove in italiano, e quella
    # pagina e' la piu' vista del sito (11.083 impressioni in 3 mesi) ma
    # Google la tiene fuori dall'indice proprio perche' la legge come una
    # copia della fonte. Senza archivio il confronto si congela e invecchia
    # da solo, in silenzio, finche' non resta niente da confrontare.
    #
    # da_file_correnti() legge le classifiche appena scritte e archivia una
    # istantanea per EDIZIONE di classifica, non per giorno in cui guardiamo:
    # la chiave e' `aggiornato_il`, quindi cinque giorni di seguito sulla
    # stessa classifica non diventano cinque istantanee uguali. Rieseguirlo
    # e' innocuo: aggiungi() sostituisce la voce dello stesso giorno.
    # Non puo' far fallire l'aggiornamento: al massimo si perde un'istantanea.
    sys.exit(0 if ok else 1)

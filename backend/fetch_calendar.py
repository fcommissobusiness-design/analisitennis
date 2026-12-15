#!/usr/bin/env python3
"""Calendario della stagione successiva, da Wikipedia (ATP + WTA).

Perche' esiste: /calendario mostrava SOLO l'archivio dei tornei di cui
abbiamo scritto, mentre il title prometteva "Calendario tornei di tennis
<anno>". A stagione finita (15/12/2026) la pagina diceva 2026 con zero
occorrenze del 2027, e dal 1 gennaio il title sarebbe diventato da solo
"Calendario 2027" sopra l'elenco dei tornei 2026: una bugia su una pagina
indicizzata. Google Suggest intanto mette gia' "australian open 2027"
davanti a "australian open 2026".

Fonte: en.wikipedia "YYYY ATP Tour" / "YYYY WTA Tour", sezione Schedule,
via l'API REST (HTML stabile, niente scraping della skin).

ATTENZIONE: il calendario della stagione che deve ancora iniziare e'
PROVVISORIO. Lo script scrive fonte e data di prelievo nel JSON, e la
pagina lo dichiara al lettore. Non inventare date: se una tabella non si
legge, si scrive meno, non si indovina.
"""
import json, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from html import unescape

ROOT = Path(__file__).resolve().parent.parent
API = 'https://en.wikipedia.org/api/rest_v1/page/html/{}'
MESI_EN = {'jan':1,'feb':2,'mar':3,'apr':4,'may':5,'jun':6,'jul':7,'aug':8,'sep':9,'oct':10,'nov':11,'dec':12}
MESI_IT = ['gennaio','febbraio','marzo','aprile','maggio','giugno','luglio',
           'agosto','settembre','ottobre','novembre','dicembre']


def _scarica(pagina):
    req = urllib.request.Request(API.format(pagina), headers={'User-Agent': 'AnalisiTennis-calendar/1.0'})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode('utf-8', 'replace')


def _testo(frammento):
    return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', ' ', frammento))).strip()


def _settimane(cella):
    """Tutte le date dentro UNA cella settimana, in ordine.

    Un torneo di due settimane (gli Slam) non ha due celle: ha una cella
    sola con dentro '18 Jan' e un <p>25 Jan</p>. Letta come una data sola,
    l'Australian Open risultava di una settimana. Accetta sia '4 Jan' sia
    'Jan 4' perche' ATP e WTA scrivono la colonna al contrario.
    """
    t = re.sub(r'\[\s*\d+\s*\]', ' ', _testo(cella))
    date = []
    for m in re.finditer(r'(?:(\d{1,2})\s+([A-Za-z]{3,})|([A-Za-z]{3,})\s+(\d{1,2}))', t):
        if m.group(1):
            g, mese = int(m.group(1)), m.group(2)[:3].lower()
        else:
            g, mese = int(m.group(4)), m.group(3)[:3].lower()
        if mese in MESI_EN and 1 <= g <= 31:
            date.append((MESI_EN[mese], g))
    return date


def _torneo(cella):
    """Dalla cella del torneo: nome, luogo, categoria, superficie.

    Le righe NON si leggono per posizione. Le Next Gen ATP Finals 2027 non
    hanno la citta' (sede non ancora annunciata) e il blocco diventa
    [categoria, superficie, tabellone]: letto per indice, la categoria
    finiva "Hard (i) - - 8S" e la superficie "Singles". Si riconosce quindi
    la superficie dal suo vocabolario e la categoria dalla sua forma, e
    quello che resta davanti e' il luogo.
    """
    a = re.search(r'<a\b[^>]*>(.*?)</a>', cella, re.S)
    if not a:
        return None
    nome = _testo(a.group(1))
    if not nome or nome.isdigit():
        return None
    p = re.search(r'<p\b[^>]*>(.*?)</p>', cella, re.S)
    luogo = categoria = superficie = ''
    if p:
        grezzo = unescape(re.sub(r'<[^>]+>', '', p.group(1)))
        righe = [re.sub(r'\s+', ' ', x).strip() for x in grezzo.split('\n')]
        righe = [re.sub(r'\[\s*\d+\s*\]', '', x).strip() for x in righe if x.strip()]
        re_sup = re.compile(r'^(hard|clay|grass|carpet)\b', re.I)
        re_cat = re.compile(r'(grand slam|masters 1000|atp \d{3}|wta \d{3,4}|'
                            r'finals|cup|challenger|championships)', re.I)
        resto = []
        for riga in righe:
            if not superficie and re_sup.match(riga):
                superficie = riga.split('\u2013')[0].split('-')[0].strip()
            elif not categoria and re_cat.search(riga) and not re_sup.match(riga):
                categoria = riga
            else:
                resto.append(riga)
        # Il luogo nella fonte e' SEMPRE "Citta, Paese": pretendo la virgola.
        # Senza questo controllo le Next Gen ATP Finals, che non hanno la
        # citta', si prendevano come luogo la riga del tabellone ("Singles"),
        # e le qualificazioni di Coppa Davis, che si giocano in sedi diverse,
        # avrebbero preso la prima riga capitata. Meglio vuoto che inventato.
        for riga in resto:
            if ',' in riga and riga.lower() != nome.lower():
                luogo = riga
                break
    return dict(nome=nome, luogo=luogo, categoria=categoria, superficie=superficie)


def _schedule(htm):
    i = htm.find('id="Schedule"')
    if i < 0:
        raise RuntimeError('sezione Schedule assente')
    fine = len(htm)
    for marcatore in ('id="Statistical_information"', 'id="Points_distribution"',
                      'id="Point_distribution"', 'id="Statistics"', 'id="Retirements"'):
        j = htm.find(marcatore)
        if i < j < fine:
            fine = j
    return htm[i:fine]


def estrai(anno, tour):
    pagina = f'{anno}_{tour.upper()}_Tour'
    sched = _schedule(_scarica(pagina))
    out = []
    for tab in re.findall(r'<table.*?</table>', sched, re.S):
        righe = re.findall(r'<tr.*?</tr>', tab, re.S)
        if len(righe) < 2:
            continue
        corrente = None
        restano = 0
        for r in righe:
            celle = re.findall(r'<t[dh][^>]*>.*?</t[dh]>', r, re.S)
            if not celle:
                continue
            idx = 0
            if restano <= 0:
                date = []
                while idx < len(celle):
                    trovate = _settimane(celle[idx])
                    if not trovate:
                        break
                    sp = re.search(r'rowspan="(\d+)"', celle[idx])
                    date += trovate
                    restano = max(restano, int(sp.group(1)) if sp else 1)
                    idx += 1
                if date:
                    corrente = date
            if corrente is None:
                continue
            restano -= 1
            for c in celle[idx:]:
                t = _torneo(c)
                if t and t['categoria']:
                    mese, giorno = corrente[0]
                    t.update(tour=tour.upper(), mese=mese, giorno=giorno,
                             settimane=len(corrente), anno=anno)
                    out.append(t)
    return out


def main():
    # Senza argomento: la stagione in corso, che da dicembre e' gia' quella
    # dopo (a stagione finita nessuno cerca piu' il calendario di quest'anno).
    oggi = datetime.now()
    anno = int(sys.argv[1]) if len(sys.argv) > 1 else (oggi.year + 1 if oggi.month == 12 else oggi.year)
    tutti = []
    for tour in ('atp', 'wta'):
        try:
            righe = estrai(anno, tour)
        except Exception as e:
            print(f'[calendario] {tour.upper()} {anno}: KO ({e})', file=sys.stderr)
            righe = []
        print(f'[calendario] {tour.upper()} {anno}: {len(righe)} tornei', file=sys.stderr)
        tutti += righe
    if len(tutti) < 60:
        print(f'[calendario] solo {len(tutti)} tornei in tutto: NON scrivo il file', file=sys.stderr)
        return 1
    # dedup: stesso nome + stessa settimana su due tour = evento condiviso
    visti, puliti = set(), []
    for t in sorted(tutti, key=lambda x: (x['mese'], x['giorno'], x['nome'])):
        k = (t['nome'], t['mese'], t['giorno'], t['tour'])
        if k in visti:
            continue
        visti.add(k)
        puliti.append(t)
    dati = {
        'stagione': anno,
        'aggiornato_il': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M'),
        'fonte': f'Wikipedia ({anno} ATP Tour / {anno} WTA Tour)',
        'provvisorio': True,
        'mesi_it': MESI_IT,
        'tornei': puliti,
    }
    # Nome STABILE, non 'calendario-2027.json': con l'anno nel nome la pagina
    # avrebbe importato un file fisso e il 1 gennaio 2028 si sarebbe ripresentato
    # identico il guasto di oggi (title con l'anno nuovo, contenuto vecchio).
    # La stagione sta DENTRO il file, e la pagina legge quella.
    f = ROOT / 'src' / 'data' / 'calendario-stagione.json'
    f.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'[calendario] scritti {len(puliti)} tornei in {f.name}', file=sys.stderr)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

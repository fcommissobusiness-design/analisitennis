"""Scrive l'articolo markdown finale in src/content/articoli/ con frontmatter corretto."""
import hashlib
import json
import os
import random
import re
import sys
import unicodedata
from pathlib import Path
from datetime import datetime, timedelta

try:
    from attach_covers import (
        NAME_MAP, VENUE_MAP, COVERS_DIR, detect_winner,
        pick_image, pick_venue, download, strip_html, clean_author,
        used_covers_for_player, resolve_full, build_credit, all_used_cover_files,
        entity_photo, cover_file_counts
    )
    HAS_COVER = True
except Exception:
    HAS_COVER = False

try:
    from pool_cover import pick_from_pool, gender_from_categoria
    HAS_POOL = True
except Exception:
    HAS_POOL = False
    def gender_from_categoria(_cat):
        return ''

try:
    from generate_profiles import ensure_profiles_for_match
    HAS_PROFILES = True
except Exception:
    HAS_PROFILES = False

try:
    from noindex_policy import should_noindex
    HAS_NOINDEX = True
except Exception:
    HAS_NOINDEX = False


def slugify(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
    s = re.sub(r'[^\w\s-]', '', s.lower())
    s = re.sub(r'[\s_-]+', '-', s).strip('-')
    return s[:80]


# --- Normalizzazione tipografica (regole di stile della testata) ---
# Il modello, quando lascia cadere l'accento, scrive le troncature accentate
# con un apostrofo ASCII ("piu'", "capacita'", "puo'") e ogni tanto usa il
# trattino lungo (em dash), entrambi vietati dallo stile. Qui si normalizza a
# monte, una volta per tutte, cosi' non vanno piu' corretti a mano a ogni run.
_ACUTE_E = {
    'perche': 'perché', 'poiche': 'poiché', 'finche': 'finché',
    'affinche': 'affinché', 'benche': 'benché', 'nonche': 'nonché',
    'giacche': 'giacché', 'sicche': 'sicché', 'cosicche': 'cosicché',
    'allorche': 'allorché', 'anziche': 'anziché', 'fuorche': 'fuorché',
    'habitue': 'habitué',  # prestito francese, e acuta
}
# Troncature che MANTENGONO l'apostrofo (non sono accenti caduti).
_PROTECT_APOS = {"po'", "mo'", "be'", "to'"}
_VOW_GRAVE = {'a': 'à', 'o': 'ò', 'i': 'ì', 'u': 'ù'}


def _va_accentata(tok_low):
    """True solo per parole italiane che l'accento ce l'hanno davvero.
    Riceve il token CON l'apostrofo finale (es. "qualita'").

    Serve perche' la regola "vocale + apostrofo" da sola e' troppo larga e
    colpisce testo legittimo: il possessivo inglese ("Georgia's Rome Tennis
    Open" diventava "Georgiàs") e la virgoletta di chiusura ("punti da
    difendere'?" diventava "difenderè?"). Fuori da questa lista non si tocca.
    """
    base = tok_low[:-1] if tok_low.endswith("'") else tok_low
    if base in _ACUTE_E or base in _SENZA_ACCENTO or base == 'e':
        return True
    # nomi astratti in -ita'/-eta' (qualita', eta', solidita') e futuri in
    # -ra'/-ro' (sara', faro'): famiglie chiuse, non ambigue.
    return len(base) > 3 and bool(re.search(r'(ita|eta|ra|ro)$', base))


def _accenta_parola(tok):
    """'piu' -> 'più', 'perche' -> 'perché', protegge 'po''."""
    low = tok.lower()
    if low in _PROTECT_APOS or not _va_accentata(low):
        return tok
    lastv = tok[-2].lower()
    stem = tok[:-2]
    if lastv == 'e':
        rep = _ACUTE_E.get(low[:-1], stem + 'è')
    elif lastv in _VOW_GRAVE:
        rep = stem + _VOW_GRAVE[lastv]
    else:
        return tok
    if tok[0].isupper():
        rep = rep[0].upper() + rep[1:]
    return rep


# Parole che la generazione ogni tanto scrive senza alcun accento (non con
# l'apostrofo: proprio nude). Solo forme NON ambigue: fuori "meta", "si" e
# "ne", che hanno un omografo senza accento, e fuori i nomi propri come
# "Sara", "Dara", "Fara", trattati a parte o lasciati stare.
_SENZA_ACCENTO = {
    'puo': 'può', 'piu': 'più', 'perche': 'perché', 'poiche': 'poiché',
    'benche': 'benché', 'finche': 'finché', 'gia': 'già', 'cosi': 'così',
    'pero': 'però', 'citta': 'città', 'qualita': 'qualità',
    'solidita': 'solidità', 'continuita': 'continuità',
    'inattivita': 'inattività', 'regolarita': 'regolarità',
    'intensita': 'intensità', 'velocita': 'velocità', 'liberta': 'libertà',
    'difficolta': 'difficoltà', 'possibilita': 'possibilità',
    'realta': 'realtà', 'habitue': 'habitué',
    'lunedi': 'lunedì', 'martedi': 'martedì', 'mercoledi': 'mercoledì',
    'giovedi': 'giovedì', 'venerdi': 'venerdì',
    'riuscira': 'riuscirà', 'trovera': 'troverà', 'avra': 'avrà',
    'potra': 'potrà', 'dovra': 'dovrà', 'restera': 'resterà', 'verra': 'verrà',
}
_RE_SENZA_ACCENTO = re.compile(r'\b(' + '|'.join(_SENZA_ACCENTO) + r')\b',
                               re.IGNORECASE)


def normalizza_tipografia(text):
    """Converte troncature con apostrofo ASCII in accenti veri e i trattini
    lunghi in virgole. Non tocca le elisioni (l', d', un', dell': finiscono in
    consonante) ne' le troncature legittime (po', mo')."""
    if not text:
        return text
    # parola che finisce in vocale + apostrofo ASCII. Il lookahead esclude il
    # possessivo e le contrazioni inglesi ("Georgia's", "it's"): li' l'apostrofo
    # e' seguito da una lettera e non va toccato.
    text = re.sub(r"[A-Za-zàèéìòùÀÈÉÌÒÙ]*[aeiouAEIOU]'(?![a-zA-Z])",
                  lambda m: _accenta_parola(m.group(0)), text)

    # parola nuda senza accento: l'apostrofo non c'e' proprio, quindi la regola
    # qui sopra non la vede. Capitava su interi articoli (es. 26/11 Kuzmova,
    # 24/11 Vlasselaer), accento perso in blocco anche in verdetto e
    # descrizione, cioe' dentro H1, meta e JSON-LD.
    def _parola(m):
        trovata = m.group(0)
        giusta = _SENZA_ACCENTO[trovata.lower()]
        return giusta[0].upper() + giusta[1:] if trovata[0].isupper() else giusta
    text = _RE_SENZA_ACCENTO.sub(_parola, text)

    # "sara" e' anche un nome proprio (Sara Sorribes Tormo): accento solo se
    # NON e' seguito da una parola con l'iniziale maiuscola, cioe' quando non
    # puo' essere un nome seguito dal cognome.
    text = re.sub(r'\b([Ss])ara\b(\s+(?![A-Z]))',
                  lambda m: ('S' if m.group(1).isupper() else 's') + 'arà' + m.group(2),
                  text)

    # refusi di accento ricorrenti
    text = text.replace('nè', 'né').replace('sè', 'sé')

    # firma in coda: la generazione ogni tanto chiude il pezzo con il nome
    # della redazione, che sta gia' nel frontmatter (autore). Nel corpo e' un
    # refuso visibile al lettore (visto il 29 e il 30/11).
    text = re.sub(r"[,\s]*Redazione\s+AnalisiTennis\.?\s*$", "", text)
    # trattino medio (en dash U+2013) -> trattino corto (punteggi, nomi, intervalli)
    text = text.replace('–', '-')
    # trattino lungo (em dash U+2014) -> virgola, preservando la spaziatura
    text = (text.replace(' — ', ', ').replace(' —', ',')
                .replace('— ', ', ').replace('—', ', '))
    text = re.sub(r',\s*,', ',', text)
    return text


def categoria(tipo, torneo=''):
    # I tornei ITF (World Tennis Tour) hanno nomi tipo "W15 Antalya 8",
    # "W50 Ortisei", "M25 ...": NON sono WTA/ATP Tour anche se l'API li marca
    # come women/men. Il nome del torneo e' il discriminante affidabile, quindi
    # va controllato PRIMA delle parole chiave del tipo evento.
    if re.match(r'^[WM]\d{2,3}\b', (torneo or '').strip()):
        return 'ITF'
    t = (tipo or '').lower()
    if 'grand slam' in t: return 'Slam'
    if 'masters' in t: return 'Masters'
    # 'women' PRIMA di 'challenger': API Tennis per i WTA 125 scrive
    # "Challenger Women Singles" (visto per Colina, 17/11/2026) -> cattura
    # 'challenger' per primo e il torneo femminile finisce etichettato come
    # Challenger maschile. Idem 'wta' PRIMA di 'challenger'.
    if 'women' in t: return 'WTA'
    if 'wta' in t: return 'WTA'
    if 'challenger' in t: return 'Challenger'
    if 'itf' in t: return 'ITF'
    return 'ATP'


def superficie(torneo_name, tipo, anno=None):
    # PRIMA FONTE: l'archivio dei tornei verificati (fact_store). I profili
    # torneo sono stati controllati uno per uno su fonti ufficiali, quindi la
    # superficie che leggiamo li' e' un dato, non una supposizione.
    #
    # Prima qui c'era solo l'euristica a parole chiave qui sotto, con default
    # 'cemento': e' cosi' che il Challenger di Cali, che si gioca sulla terra
    # rossa, e' stato pubblicato per giorni come torneo su cemento, con
    # l'articolo che si contraddiceva da solo (il testo diceva terra).
    try:
        from fact_store import superficie_torneo
        verificata = superficie_torneo(torneo_name, anno)
        if verificata:
            return verificata
    except Exception as e:
        print(f'[superficie] archivio non disponibile ({e}), uso l\'euristica')

    # RIPIEGO: euristica a parole chiave, per i tornei che non hanno ancora un
    # profilo verificato. Resta una supposizione: ogni articolo che finisce
    # qui va considerato da controllare.
    n = (torneo_name or '').lower()
    # Erba
    if 'wimbledon' in n or 'halle' in n or 'queen' in n or 'eastbourne' in n \
       or "'s-hertogenbosch" in n or 'stuttgart' in n and 'wta' in n or 'newport' in n:
        return 'erba'
    # Terra rossa: Slam/Masters/500 europei + swing sudamericano (terra battuta)
    terra_tornei = (
        'roland', 'rome', 'roma', 'madrid', 'barcelon', 'monte', 'monaco',
        'hamburg', 'amburgo', 'munich', 'monaco di baviera', 'estoril', 'gstaad',
        'kitzbuhel', 'umag', 'bastad', 'geneva', 'ginevra', 'lyon', 'parma',
        # Swing sudamericano e altri tornei su terra
        'guayaquil', 'quito', 'lima', 'santa cruz', 'buenos aires', 'rio',
        'santiago', 'cordoba', 'bogota', 'medellin', 'campinas', 'florianopolis',
        'sao paulo', 'san paolo', 'concepcion', 'asuncion', 'montevideo',
        'marrakech', 'marrakesh', 'houston', 'casablanca',
    )
    if any(t in n for t in terra_tornei):
        return 'terra'
    if 'indoor' in n or ('paris' in n and 'bercy' in n):
        return 'indoor'
    return 'cemento'


def write(match, analysis, out_dir):
    # "analysis" arriva da un modello: i campi obbligatori vanno controllati
    # prima di usarli. Senza questo, un campo omesso (succede dopo la
    # correzione web, che puo' restituire un JSON incompleto) solleva KeyError,
    # il chiamante lo ingoia con "|| true" e il match finisce classificato
    # "md not found", cioe' con un motivo di scarto che non dice niente.
    _obbligatori = ('titolo', 'sottotitolo', 'descrizione', 'corpo_markdown', 'verdetto')
    _mancanti = [k for k in _obbligatori if not analysis.get(k)]
    if _mancanti:
        raise ValueError(f'analisi incompleta, campi mancanti o vuoti: {_mancanti}')

    titolo = normalizza_tipografia(analysis['titolo'])
    sottotitolo = normalizza_tipografia(analysis['sottotitolo'])
    descrizione = normalizza_tipografia(analysis['descrizione'])
    corpo = normalizza_tipografia(analysis['corpo_markdown'])
    verdetto = normalizza_tipografia(analysis['verdetto'])
    tag = [normalizza_tipografia(t) for t in analysis.get('tag', [])]

    p1 = match.get('event_first_player', '').strip()
    p2 = match.get('event_second_player', '').strip()
    data = match.get('event_date')
    torneo = match.get('tournament_name', '')
    cat = categoria(match.get('event_type_type'), torneo)
    anno_match = None
    try:
        anno_match = int(str(data)[:4])
    except (TypeError, ValueError):
        pass
    sup = superficie(torneo, match.get('event_type_type'), anno_match)

    slug_base = slugify(f"{p1}-vs-{p2}-{torneo}-pronostico-analisi")
    slug = f"{data}-{slug_base}"

    cover_image = None
    cover_credit = None
    cover_file = None
    if HAS_COVER:
        try:
            fav, conf = detect_winner(verdetto, p1, p2)
            pick = None
            tried = set()
            # Dedup GLOBALE: nessuna foto gia' usata in un altro articolo.
            used_global = all_used_cover_files(skip_slug=slug)
            # 1. foto del favorito (se il match non e' dato in equilibrio).
            #    exclude = foto gia' usate per lui + dedup globale: variazione.
            if fav and conf != 'equilibrio':
                full = resolve_full(fav)
                if full:
                    tried.add(fav)
                    excl = used_covers_for_player(full.split()[-1], skip_slug=slug) | used_global
                    pick = pick_image(full, slug_hint=slug, exclude=excl)
            # 2. foto dell'altro protagonista del match (o di uno dei due se
            #    equilibrio): un vero giocatore della partita e' sempre piu'
            #    pertinente di un venue generico, ed evita cover duplicate.
            if not pick:
                for cand in (p1, p2):
                    if cand in tried:
                        continue
                    full = resolve_full(cand)
                    if full:
                        excl = used_covers_for_player(full.split()[-1], skip_slug=slug) | used_global
                        pick = pick_image(full, slug_hint=slug, exclude=excl)
                        if pick:
                            break
            # 2-bis. Rete di sicurezza Wikidata: se la ricerca testuale non ha
            #    trovato un vero giocatore (nome non risolto, pochissime foto),
            #    usa la foto canonica P18 di uno dei due PRIMA del venue. Evita
            #    le cover non pertinenti (edifici, omonimi) per i giocatori
            #    agganciati al knowledge graph.
            if not pick:
                for cand in (fav, p1, p2):
                    if not cand:
                        continue
                    pick = entity_photo(cand, exclude=used_global)
                    if pick:
                        break
            # 3. POOL d'azione locale: foto di tennis giocato (giocatori in
            #    campo, anonimi) da un pool curato locale. Per i match ITF
            #    minori senza foto dei protagonisti e' meglio una foto d'azione
            #    variata che uno stadio vuoto ripetuto. Dedup globale rispettato
            #    (exclude = foto gia' usate), variazione per slug.
            from_pool = False
            if not pick and HAS_POOL:
                # usage_counts: quando il pool e' saturo, spalma sul meno usato
                pick = pick_from_pool(slug_hint=slug, exclude=used_global,
                                      gender=gender_from_categoria(cat),
                                      usage_counts=cover_file_counts(skip_slug=slug))
                from_pool = bool(pick)
            # 4. ultima spiaggia: venue del torneo. slug_hint diversifica gli
            #    articoli dello stesso torneo; dedup globale evita venue ripetuti.
            if not pick:
                pick = pick_venue(torneo, slug_hint=slug, exclude=used_global)
            if pick:
                dest = COVERS_DIR / f'{slug}.jpg'
                try:
                    if from_pool and pick.get('pool_src'):
                        # Copia locale: la foto e' gia' scaricata e ridimensionata
                        # nel pool, non serve rete.
                        import shutil
                        shutil.copyfile(pick['pool_src'], dest)
                    else:
                        download(pick['url'], dest)
                    cover_image = f'/covers/{slug}.jpg'
                    cover_credit = pick.get('credit') if from_pool else build_credit(pick)
                    cover_file = pick['title']  # per il dedup globale (non mostrato)
                except Exception as e:
                    print(f'[cover] download fallito per {slug}: {e}')
        except Exception as e:
            print(f'[cover] errore per {slug}: {e}')

    fm = {
        'titolo': titolo,
        'sottotitolo': sottotitolo,
        'data': data,
        'autore': 'Redazione AnalisiTennis',
        'torneo': torneo,
        'categoria': cat,
        'superficie': sup,
        'giocatore1': p1,
        'giocatore2': p2,
        'tag': tag,
        'verdetto': verdetto,
        'descrizione': descrizione,
        'pubblicato': True
    }
    # Soglia qualita' (12/11/2026): i match minori (Challenger / tour tra
    # giocatori fuori dai top, nessuna stella) vanno in noindex. Restano
    # pubblicati per utenti e link interni, ma fuori dall'indice Google e dalla
    # sitemap, cosi' non appesantiscono la qualita' percepita del sito.
    # Conservativo: in caso di errore o dubbio l'articolo resta indicizzato.
    if HAS_NOINDEX:
        try:
            no, motivo = should_noindex(match)
            if no:
                fm['noindex'] = True
                print(f'[noindex] {slug}: {motivo}')
        except Exception as e:
            print(f'[noindex] skip {slug}: {e}')
    # Probabilita' di vittoria calcolata dal modello sui dati del match: numero
    # preciso e variabile (lo legge la griglia ProbabilitaVittoria in pagina).
    prob = analysis.get('probabilita') or {}
    fav = str(prob.get('favorito', '')).strip()
    try:
        pct = int(round(float(str(prob.get('percent_favorito', '')).strip().rstrip('%'))))
    except (ValueError, TypeError):
        pct = 0
    if fav and 50 <= pct <= 82:
        fm['probabilita_favorito'] = fav
        fm['probabilita_percent'] = pct
    if cover_image:
        fm['cover_image'] = cover_image
        fm['cover_credit'] = cover_credit
        if cover_file:
            fm['cover_file'] = cover_file

    # Timestamp fine analisi (Europe/Rome).
    # Mostrato nell'articolo come "24 ottobre 2026, 07:12".
    # Rappresenta l'istante in cui l'analisi e' stata completata e confezionata.
    try:
        from zoneinfo import ZoneInfo
        ora_it = datetime.now(ZoneInfo('Europe/Rome'))
    except Exception:
        ora_it = datetime.now()

    # EDIZIONE DEL MATTINO (cablato): generato_il e' SEMPRE un orario
    # mattiniero (~07:20), a prescindere da quando gira la pipeline. Ora che
    # il sistema parte a comando a qualsiasi ora, la testata deve comunque
    # uscire come edizione del mattino, senza doverlo correggere a mano ogni
    # volta. ARTICOLO_ORA_OVERRIDE="HH:MM" puo' comunque forzare un altro
    # orario; ARTICOLO_DATA_OVERRIDE="YYYY-MM-DD" forza la DATA (es. stasera
    # gli articoli di domani).
    ora_override = os.environ.get('ARTICOLO_ORA_OVERRIDE', '').strip() or '07:20'
    data_override = os.environ.get('ARTICOLO_DATA_OVERRIDE', '').strip()
    try:
        h, m = (int(x) for x in ora_override.split(':'))
        base = ora_it.replace(hour=h, minute=m, second=0, microsecond=0)
        if data_override:
            try:
                y, mo, d = (int(x) for x in data_override.split('-'))
                base = base.replace(year=y, month=mo, day=d)
            except Exception:
                pass
        # variazione deterministica per slug: -8 .. +37 minuti, cosi' gli
        # articoli non hanno tutti lo stesso minuto esatto (resta nel mattino).
        jitter = int(hashlib.md5(slug.encode()).hexdigest(), 16) % 46 - 8
        pub = base + timedelta(minutes=jitter)
        # isoformat tz-aware (es. "2026-11-09T07:20+01:00"): il browser lo
        # mostra all'ora di Roma corretta su QUALUNQUE macchina di build. Un
        # valore naive veniva invece interpretato come UTC e mostrato +1h.
        fm['generato_il'] = pub.isoformat(timespec='minutes')
    except Exception:
        fm['generato_il'] = ora_it.isoformat(timespec='minutes')

    frontmatter_lines = ['---']
    for k, v in fm.items():
        if isinstance(v, list):
            frontmatter_lines.append(f"{k}:")
            for item in v:
                # Stesso escape degli scalari qui sotto: un tag con una
                # virgoletta doppia produce YAML non valido e fa fallire
                # l'intero astro build, cioe' blocca la pubblicazione di tutto
                # il sito, non solo di questo articolo.
                frontmatter_lines.append(f'  - "{str(item).replace(chr(34), chr(39))}"')
        elif isinstance(v, bool):
            frontmatter_lines.append(f"{k}: {str(v).lower()}")
        elif isinstance(v, int) and not isinstance(v, bool):
            frontmatter_lines.append(f"{k}: {v}")
        else:
            vv = str(v).replace('"', "'")
            frontmatter_lines.append(f'{k}: "{vv}"')
    frontmatter_lines.append('---')
    frontmatter_lines.append('')
    frontmatter_lines.append(corpo)

    out = Path(out_dir) / f'{slug}.md'

    # Dedup: lo STESSO match non va pubblicato due volte sotto due date.
    # Succede quando un incontro slitta di un giorno e rientra nel palinsesto
    # del giorno dopo: la pipeline lo rigenerava e nascevano due URL con
    # titolo e descrizione identici, entrambi indicizzabili (visto il 3 e 4
    # dicembre 2026 su Peniston-Tsitsipas, e il 2 e 3 novembre su cinque match
    # di Chennai). E' esattamente il segnale di contenuto duplicato che
    # vogliamo evitare.
    # Finestra di 30 giorni: due giocatori non possono incontrarsi due volte
    # nello stesso torneo, ma possono rincontrarsi nella stessa sede l'anno
    # dopo, e quello e' un articolo legittimo.
    try:
        from datetime import date as _date, timedelta as _td
        _oggi = _date.fromisoformat(str(data)[:10])
        for _vecchio in Path(out_dir).glob(f'*-{slug_base}.md'):
            if _vecchio.name == out.name:
                continue
            try:
                _d = _date.fromisoformat(_vecchio.name[:10])
            except ValueError:
                continue
            if abs((_oggi - _d).days) <= 30:
                print(f'[dedup] {slug_base}: gia pubblicato come {_vecchio.name}, '
                      f'non riscrivo (match probabilmente rinviato)', flush=True)
                return _vecchio
    except Exception as _e:
        print(f'[dedup] controllo saltato: {_e}', flush=True)

    out.write_text('\n'.join(frontmatter_lines))

    # NOTE: la generazione dei profili editoriali per giocatori e torneo non
    # viene fatta qui (bloccherebbe la pipeline). daily.sh la lancia in
    # background dopo [5/5] commit+push, cosi' il sito e' live prima e i
    # profili mancanti si aggiungono con calma nelle ore successive.

    return out


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print('Uso: python write_article.py selected.json analyses_dir [out_dir]', file=sys.stderr)
        sys.exit(1)
    selected = json.loads(Path(sys.argv[1]).read_text())
    analyses_dir = Path(sys.argv[2])
    out_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).parent.parent / 'src' / 'content' / 'articoli'
    out_dir.mkdir(parents=True, exist_ok=True)
    for m in selected:
        mid = m.get('event_key')
        af = analyses_dir / f'analysis_{mid}.json'
        if not af.exists():
            print(f'Skip {mid}: analisi mancante')
            continue
        analysis = json.loads(af.read_text())
        out = write(m, analysis, out_dir)
        print(f'Scritto: {out}')

#!/usr/bin/env python3
"""Scarica cover Commons per gli articoli esistenti e aggiorna il frontmatter.

Regole:
- se il verdetto identifica un favorito -> cerca foto giocatore su Commons
- se il verdetto esprime equilibrio      -> cerca foto venue/torneo
- mai primi piani ravvicinati del volto (euristico: evita file "portrait|closeup|headshot|face")
"""
from __future__ import annotations
import os, re, sys, json, hashlib, shutil, time
from pathlib import Path
from urllib.parse import quote
import requests

ROOT = Path(__file__).resolve().parent.parent
ARTICOLI = ROOT / 'src' / 'content' / 'articoli'
COVERS_DIR = ROOT / 'public' / 'covers'
COVERS_DIR.mkdir(parents=True, exist_ok=True)

UA = 'AnalisiTennisBot/1.0 (https://analisitennis.it; redazione@analisitennis.it)'
S = requests.Session()
S.headers.update({'User-Agent': UA})

# Mappatura nome abbreviato -> nome completo per Commons (ampliabile)
NAME_MAP = {
    'A. Fils': 'Arthur Fils',
    'J-L. Struff': 'Jan-Lennard Struff',
    'A. Molcan': 'Alex Molcan',
    'H. Medjedovic': 'Hamad Medjedovic',
    'A. Zakharova': 'Anastasia Zakharova',
    'R. Zhang': 'Shuai Zhang',
    'C. Moutet': 'Corentin Moutet',
    'T. Machac': 'Tomas Machac',
    'C. Wong Hong Yi': 'Cody Wong',
    'E. Jones': 'Emerson Jones',
    'D. Medvedev': 'Daniil Medvedev',
    'A. Bublik': 'Alexander Bublik',
    'D. Vallejo': 'Daniel Vallejo',
    'L. Sonego': 'Lorenzo Sonego',
    'D. Yastremska': 'Dayana Yastremska',
    'X. You': 'Xiaodi You',
    'E. Rybakina': 'Elena Rybakina',
    'D. Shnaider': 'Diana Shnaider',
    'E. S. Liang': 'En Shuo Liang',
    'T. Valentova': 'Tereza Valentova',
    'F. Cerundolo': 'Francisco Cerundolo',
    'T. Griekspoor': 'Tallon Griekspoor',
    'F. Cobolli': 'Flavio Cobolli',
    'L. Musetti': 'Lorenzo Musetti',
    'F. Marozsan': 'Fabian Marozsan',
    'H. Dart': 'Harriet Dart',
    'Y. Putintseva': 'Yulia Putintseva',
    'J. Fearnley': 'Jacob Fearnley',
    'P. Carreno-Busta': 'Pablo Carreno Busta',
    'M. Inglis': 'Maddison Inglis',
    'K. Boulter': 'Katie Boulter',
    'S. Ishii': 'Saki Ishii',
    'K. Day': 'Kayla Day',
    'S. Zhang': 'Shuai Zhang',
    'L. Fruhvirtova': 'Linda Fruhvirtova',
    'K. Kawa': 'Katarzyna Kawa',
    'H. Kinoshita': 'Hina Kinoshita',
    'N. Basilashvili': 'Nikoloz Basilashvili',
    'S. Tsitsipas': 'Stefanos Tsitsipas',
    'T. A. Tirante': 'Thiago Agustin Tirante',
    'A. Mannarino': 'Adrian Mannarino',
    'V. Kopriva': 'Vit Kopriva',
    'L. Neumayer': 'Lukas Neumayer',
    'Xin. Wang': 'Xinyu Wang',
    'D. Kasatkina': 'Daria Kasatkina',
    # Aggiunti 26/10/2026
    'M. Berrettini': 'Matteo Berrettini',
    'T. M. Etcheverry': 'Tomas Martin Etcheverry',
    'A. Eala': 'Alexandra Eala',
    'M. Stojsavljevic': 'Mika Stojsavljevic',
    'N. Borges': 'Nuno Borges',
    'V. Vacherot': 'Valentin Vacherot',
    'M. Navone': 'Mariano Navone',
    'H. Rune': 'Holger Rune',
    'Q. Halys': 'Quentin Halys',
    'T. Prozorova': 'Tatiana Prozorova',
    'J. M. Cerundolo': 'Juan Manuel Cerundolo',
    'D. Altmaier': 'Daniel Altmaier',
    'T. Fritz': 'Taylor Fritz',
    'A. De Minaur': 'Alex de Minaur',
    'J. Mensik': 'Jakub Mensik',
    'C. Ruud': 'Casper Ruud',
    'D. Stricker': 'Dominic Stricker',
    'L. Darderi': 'Luciano Darderi',
    'M. Arnaldi': 'Matteo Arnaldi',
    'L. Tien': 'Learner Tien',
    'J. Fearnley': 'Jacob Fearnley',
    'P. Badosa': 'Paula Badosa',
    # Giocatori del 25/10 di cui ho certezza del nome completo
    'T. Droguet': 'Titouan Droguet',
    'R. Hijikata': 'Rinky Hijikata',
    'Y. Hanfmann': 'Yannick Hanfmann',
    'R. Bertola': 'Remy Bertola',
    'G. Mpetshi Perricard': 'Giovanni Mpetshi Perricard',
    'A. Kovacevic': 'Aleksandar Kovacevic',
    'J. Duckworth': 'James Duckworth',
    # Aggiunti 27/10/2026 - top ATP + WTA della giornata
    'A. Davidovich Fokina': 'Alejandro Davidovich Fokina',
    'Z. Bergs': 'Zizou Bergs',
    'H. Hurkacz': 'Hubert Hurkacz',
    'A. Fils': 'Arthur Fils',
    'V. Williams': 'Venus Williams',
    'T. Paul': 'Tommy Paul',
    'A. Rublev': 'Andrey Rublev',
    'A. Rinderknech': 'Arthur Rinderknech',
    'A. Tabilo': 'Alejandro Tabilo',
    'K. Khachanov': 'Karen Khachanov',
    'C. Alcaraz': 'Carlos Alcaraz',
    'A. Michelsen': 'Alex Michelsen',
    'B. Van De Zandschulp': 'Botic van de Zandschulp',
    'C. Norrie': 'Cameron Norrie',
    'A. Zverev': 'Alexander Zverev',
    'M. Landaluce': 'Martin Landaluce',
    # Aggiunti 28/10/2026 - top ATP/WTA della giornata
    'N. Djokovic': 'Novak Djokovic',
    'U. Humbert': 'Ugo Humbert',
    'F. Tiafoe': 'Frances Tiafoe',
    'B. Nakashima': 'Brandon Nakashima',
    'D. Shapovalov': 'Denis Shapovalov',
    'J. Rodionov': 'Jurij Rodionov',
    'B. Shelton': 'Ben Shelton',
    # Nomi non mappati (identita' incerta) -> fallback venue
    # 'S. Sorger', 'J. Garland', 'Y. Ma', 'Y. Qu', 'M. Yamaguchi', 'S. Y. Cheuk', 'T. Kostovic', 'X. You',
    # 'L. Tagger', 'X. Sun', 'M. Sawangkaew', 'J. Kym', 'R. Jodar', 'I. Buse', 'H. Bernet', 'M. Brunold'
}

# Mappatura torneo -> query venue su Commons (nome venue + "tennis")
VENUE_MAP = {
    'Vienna': 'Wiener Stadthalle',
    'Tokyo': 'Ariake Tennis Center',
    'Almaty': 'Almaty Arena',
    'Ningbo': 'Ningbo Yinzhou Tennis Center',
    'Basel': 'St. Jakobshalle',
    'Cali': 'Club Campestre Cali tennis',
    'Fort Worth (Usa)': 'Fort Worth tennis',
    'Fort Worth': 'Fort Worth tennis',
    'Florence (Italy) - Qualification': 'Palazzo Wanny Firenze',
    'Florence': 'Palazzo Wanny Firenze',
    'Firenze': 'Palazzo Wanny Firenze',
    'Cali (Colombia)': 'Nalbandian tennis Colombia',
    # --- Impianti VERI verificati 04/11/2026 ---------------------------
    # Questi otto tornei avevano una cover di un impianto di un altro
    # continente (tre condividevano la stessa foto di Rio de Janeiro).
    # La causa era qui: query di venue sbagliate o assenti. Sotto ci sono
    # i nomi degli impianti realmente usati dai tornei, cosi' la prossima
    # generazione parte dal posto giusto.
    'Brest': 'Open Brest Arena tennis',            # Brest Arena, cemento indoor
    'Brussels': 'Palais 12 Brussels ING Arena',    # ING Arena, Brussels Expo
    'Courmayeur (Italy) - Qualification': 'Courmayeur Valle d Aosta',
    'Courmayeur': 'Courmayeur Valle d Aosta',      # Courmayeur Sport Center
    # NB: "Shameen Tennis Ground" su Commons e' in realta' una foto di
    # strada di Shamian Island, non un campo. Il torneo si gioca al
    # Nansha International Tennis Center (su Commons non c'e', 04/11/2026).
    'Guangzhou': 'Nansha International Tennis Center Guangzhou',
    'Guayaquil': 'Guayaquil Tennis Club',          # terra, Ecuador
    'Lisbon': 'Clube Internacional de Foot-ball Lisboa',   # terra, CIF
    'Lisboa': 'Clube Internacional de Foot-ball Lisboa',
    'Lyon (France) - Qualification': 'LDLC Arena Decines-Charpieu',
    'Lyon': 'LDLC Arena Decines-Charpieu',         # cemento indoor
    'Queretaro': 'Club Campestre de Queretaro',    # terra, Messico
}

# File specifici di Commons noti come NON pertinenti ma che superano le
# euristiche title-based (es. contengono "tennis ground" ma ritraggono una
# strada). Match su sottostringa del titolo, minuscolo. Ampliabile a mano
# quando l'audit visivo scopre un falso positivo ricorrente.
BAD_FILE_SUBSTR = (
    'shameen tennis ground',   # strada di Shamian Island, non un campo
    'shamian',
    'organisateurs',           # Open Brest 2016: foto dei dirigenti, non match
    'finale moutet',           # Open Brest 2017: cerimonia premiazione juniores
    'tereza valentova fo',     # premiazione juniores, non foto d'azione
    'president marcos',        # cerimonia politica (Eala premiata dal governo)
    'hails alex eala',         # stessa cerimonia politica
    'tianhe stadium',          # stadio di CALCIO di Guangzhou, non tennis
)

BLOCK_WORDS = (
    'portrait', 'closeup', 'close_up', 'close-up', 'headshot', 'face', 'passport',
    # scene allargate dove il giocatore e' un puntino o la foto e' cerimoniale
    'court central', 'aerial', 'trophy', 'podium', 'ceremony', 'medal',
    'press conference', 'awards', 'presentation', 'olympic torch',
    'slazenger balls', 'slazenger ball', 'tennis balls', 'tennis ball',
    'crowd', 'grandstand', 'empty court', 'draw ceremony',
    'olympic rings', 'opening ceremony',
    # Strette di mano / doppio / piu' persone insieme: soggetto non singolo
    'handshake', 'hand shake', 'doubles', 'mixed doubles',
    # Esclusioni per falsi positivi "venue"
    'table tennis', 'ping pong', 'pingpong', 'street tennis',
    'tennis racket icon', 'logo tennis',
    # Traduzioni ping pong / tennis tavolo
    'tennis de table', 'tenis de mesa', 'tenis mesa', 'tavolo da tennis',
    'tennistavolo', 'tischtennis',
    # Conferenze, summit, premi - non sono match
    'web summit', 'conference', 'conférence', 'panel', 'speech',
    'press ceremony', 'red carpet', 'gala', 'festival',
    'school match', 'junior academy', 'tennis school',
)

# Parole che indicano foto d'AZIONE pura (preferite): un giocatore in gioco.
ACTION_WORDS = (
    'forehand', 'backhand', 'serve', 'serving', 'volley', 'return',
    'smash', 'hitting', 'swing', 'practicing', 'warmup', 'warm-up',
)

# Parole che indicano foto di SCENA ALLARGATA (giocatore piccolo, campo intero,
# o posa cerimoniale con sponsor sullo sfondo). Da deprioritizzare.
WIDE_SCENE_WORDS = (
    'ceremony', 'medal', 'podium', 'trophy', 'trophy ceremony',
    'press conference', 'olimpic rings', 'olympic rings',
    'court central', 'stadium wide', 'from stands', 'aerial',
    'awards', 'presentation', 'olympic torch',
)


def parse_frontmatter(path: Path):
    text = path.read_text()
    m = re.match(r'^---\n(.*?)\n---\n(.*)', text, re.S)
    if not m:
        return None, text
    body = m.group(2)
    fm_raw = m.group(1)
    fm = {}
    for line in fm_raw.splitlines():
        mm = re.match(r'^([a-zA-Z_0-9]+):\s*(.*)$', line)
        if mm:
            k, v = mm.group(1), mm.group(2).strip()
            if v.startswith('"') and v.endswith('"'):
                v = v[1:-1]
            fm[k] = v
    return fm, text


def detect_winner(verdetto: str, g1: str, g2: str):
    """Ritorna (nome_abbreviato_favorito, confidence) o (None, 'equilibrio')."""
    if not g1 or not g2 or not verdetto:
        return None, 'equilibrio'
    v = verdetto.lower()
    if 'equilibrat' in v and 'puo spuntare' not in v and 'può spuntare' not in v and 'nettamente' not in v:
        return None, 'equilibrio'
    # pattern "oggi la può spuntare X" / "oggi nettamente X" / "oggi la puo spuntare X"
    for pat in [
        r"oggi (?:la )?(?:può|puo')?\s*(?:spuntare|puo spuntare|puó spuntare)\s+([a-zàèéìòùA-ZÀ-Ÿ.\-' ]{2,40})",
        r"oggi nettamente\s+([a-zàèéìòùA-ZÀ-Ÿ.\-' ]{2,40})",
    ]:
        mm = re.search(pat, verdetto, re.I)
        if mm:
            candidate = mm.group(1).strip().rstrip(':.,;')
            # Taglia dopo prima parola/duo per pulire
            for name in (g1, g2):
                last_token = name.split()[-1].lower().replace('-', '').replace("'", '')
                if last_token in candidate.lower().replace('-', '').replace("'", ''):
                    return name, 'netto' if 'nettamente' in v else 'misura'
    # Fallback: cerca il cognome di uno dei due nel verdetto
    for name in (g1, g2):
        last = name.split()[-1]
        if re.search(r'\b' + re.escape(last) + r'\b', verdetto, re.I):
            return name, 'misura'
    return None, 'equilibrio'


def commons_search(query: str, limit=15):
    url = 'https://commons.wikimedia.org/w/api.php'
    params = {
        'action': 'query', 'format': 'json',
        'generator': 'search', 'gsrsearch': f'{query}',
        'gsrnamespace': '6', 'gsrlimit': str(limit),
        'prop': 'imageinfo', 'iiprop': 'url|size|extmetadata|mime',
    }
    # Retry con backoff: Commons chiude la connessione sotto carico
    # (RemoteDisconnected). Senza retry l'intera audit --fix si schianta
    # alla prima connessione persa.
    import time
    last_err = None
    for attempt in range(4):
        try:
            r = S.get(url, params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
            last_err = None
            break
        except Exception as e:
            last_err = e
            if attempt < 3:
                time.sleep(2 ** attempt)  # 1s, 2s, 4s
    if last_err:
        # Dopo 4 tentativi falliti: non blocchiamo tutto, ritorniamo
        # lista vuota cosi' il chiamante prova altre query o fallback.
        print(f'  [warn] commons_search "{query}" fallita dopo 4 tentativi: {last_err}', flush=True)
        return []
    pages = (data.get('query') or {}).get('pages') or {}
    out = []
    for p in pages.values():
        info = (p.get('imageinfo') or [{}])[0]
        if info.get('mime') not in ('image/jpeg', 'image/png'):
            continue
        title = p.get('title', '').lower()
        if any(w in title for w in BLOCK_WORDS):
            continue
        if any(w in title for w in BAD_FILE_SUBSTR):
            continue
        if info.get('width', 0) < 600:
            continue
        em = info.get('extmetadata') or {}
        out.append({
            'title': p.get('title'),
            'url': info.get('url'),
            'w': info.get('width'), 'h': info.get('height'),
            'author': (em.get('Artist') or {}).get('value', ''),
            'license': (em.get('LicenseShortName') or {}).get('value', ''),
            'desc_url': info.get('descriptionurl'),
        })
    # Preferisci landscape, poi orizzontali grandi
    out.sort(key=lambda x: (-(x['w'] / max(x['h'], 1) >= 1.0), -x['w']))
    return out


def strip_html(s: str) -> str:
    s = re.sub(r'<[^>]+>', '', s or '')
    return re.sub(r'\s+', ' ', s).strip()


def clean_author(s: str) -> str:
    """Normalizza il campo autore di Commons per la credit sotto la cover.
    Alcuni autori (es. PlaneMad) incollano l'intera licenza nel campo: va
    ridotto a un'attribuzione breve, altrimenti la didascalia mostra un
    paragrafo intero. Regole: estrai lo username 'User:Nome' se presente,
    altrimenti tieni la prima frase e taglia a ~70 caratteri."""
    s = strip_html(s)
    if not s:
        return 'Autore sconosciuto'
    m = re.search(r'User:([A-Za-z0-9_\-]{2,40})', s)
    if m:
        return f'{m.group(1)}/Wikimedia'
    first = re.split(r'(?<=[.!?])\s', s)[0].strip()
    if len(first) > 70:
        first = first[:67].rstrip() + '...'
    return first


def build_credit(pick: dict) -> str:
    """Credito foto su UNA sola riga: autore, licenza, Wikimedia Commons.
    Niente nome-file lungo (prima causa di didascalie da 7-15 righe su mobile).
    L'attribuzione Commons richiede autore + licenza + fonte, non il filename."""
    author = clean_author(pick.get('author'))
    lic = strip_html(pick.get('license') or '').strip() or 'licenza Wikimedia'
    cred = f"{author} / {lic} / Wikimedia Commons"
    cred = re.sub(r'\s+', ' ', cred).strip()
    if len(cred) > 110:
        cred = cred[:107].rstrip(' ,;/') + '...'
    return cred


# --- Risoluzione nome abbreviato -> nome completo per la ricerca foto --------
# Oltre alla NAME_MAP hardcoded, pesca da src/data/name-map.json e dai nomi
# dei profili giocatore gia' scritti: cosi' MOLTI piu' match ricevono una foto
# del giocatore invece di ripiegare su un venue (meno "stadi che giocatori").
_EXTRA_NAMES = None
_PROFILE_NAMES = None


def _norm_tok(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize('NFD', s or '')
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z]', '', s.lower())


def _load_extra_names() -> dict:
    global _EXTRA_NAMES
    if _EXTRA_NAMES is not None:
        return _EXTRA_NAMES
    m = {}
    try:
        nm = json.loads((ROOT / 'src' / 'data' / 'name-map.json').read_text())
        if isinstance(nm, dict):
            m.update(nm)
    except Exception:
        pass
    _EXTRA_NAMES = m
    return m


def _profile_fullnames() -> list:
    global _PROFILE_NAMES
    if _PROFILE_NAMES is not None:
        return _PROFILE_NAMES
    names = []
    pdir = ROOT / 'src' / 'content' / 'giocatori-profilo'
    if pdir.exists():
        for f in pdir.glob('*.md'):
            try:
                t = f.read_text()
                mm = re.search(r'^nome:\s*"?(.*?)"?\s*$', t, re.M)
                if mm:
                    names.append(mm.group(1).strip())
            except Exception:
                pass
    _PROFILE_NAMES = names
    return names


def _match_profile_fullname(abbrev: str):
    """abbrev tipo 'L. Sonego' / 'J-L. Struff' -> nome completo di un profilo
    con stessa iniziale del nome e stesso cognome. None se nessun match certo."""
    parts = abbrev.replace('.', ' ').split()
    if len(parts) < 2:
        return None
    surname = _norm_tok(parts[-1])
    initial = _norm_tok(parts[0])[:1]
    if len(surname) < 4 or not initial:
        return None
    cand = []
    for full in _profile_fullnames():
        fp = full.split()
        if len(fp) < 2:
            continue
        if _norm_tok(fp[-1]) == surname and _norm_tok(fp[0])[:1] == initial:
            cand.append(full)
    # Solo se il match e' univoco (evita di confondere due omonimi di cognome).
    return cand[0] if len(cand) == 1 else None


def resolve_full(abbrev: str):
    """Nome completo da nome abbreviato, in ordine: NAME_MAP -> name-map.json
    -> profili esistenti (iniziale+cognome). None se davvero non risolvibile."""
    if not abbrev:
        return None
    if abbrev in NAME_MAP:
        return NAME_MAP[abbrev]
    extra = _load_extra_names()
    if abbrev in extra:
        return extra[abbrev]
    return _match_profile_fullname(abbrev)


def cover_file_is_player(cover_file: str, g1: str, g2: str) -> bool:
    """True se il filename della cover (campo `cover_file` del frontmatter, es.
    'File:Carlos Alcaraz (2026 US Open) - 04.jpg') contiene il cognome di uno
    dei due giocatori del match.

    Serve perche' il credit nuovo (build_credit) non contiene piu' il nome del
    file ("Autore / Licenza / Wikimedia Commons"): i gate che decidono "foto
    giocatore vs no" guardando il credit scambiano a torto una foto valida del
    giocatore per "non giocatore" e la fanno sostituire. Il campo cover_file,
    invece, conserva sempre il titolo Commons scelto da write_article. La
    normalizzazione accenti e' la stessa di _match_profile_fullname."""
    if not cover_file:
        return False
    name = re.sub(r'^File:', '', str(cover_file), flags=re.I)
    name = re.sub(r'\.[A-Za-z0-9]{2,4}$', '', name)       # togli estensione
    file_tokens = {_norm_tok(w) for w in re.split(r'[\s_\-]+', name)}
    file_tokens.discard('')
    file_norm = _norm_tok(name)
    for g in (g1, g2):
        if not g:
            continue
        parts = g.replace('.', ' ').split()
        if not parts:
            continue
        surname = _norm_tok(parts[-1])
        if len(surname) < 4:
            continue
        if surname in file_tokens:
            return True
        # Cognome lungo (composto/attaccato nel filename): substring solo da 6
        # lettere in su, per non generare falsi positivi su cognomi corti.
        if len(surname) >= 6 and surname in file_norm:
            return True
    return False


def all_used_cover_files(skip_slug: str = '') -> set:
    """Tutti i file Commons ('File:...') gia' usati come cover in QUALSIASI
    articolo. Serve al dedup GLOBALE: nessuna foto deve ripetersi tra articoli
    diversi (richiesta esplicita: basta con 'sempre le stesse immagini').
    Legge il campo cover_file se presente, altrimenti il primo segmento del
    vecchio cover_credit (filename)."""
    used = set()
    for art in ARTICOLI.glob('[0-9][0-9][0-9][0-9]-*.md'):
        if skip_slug and art.stem == skip_slug:
            continue
        try:
            fm, _ = parse_frontmatter(art)
        except Exception:
            continue
        if not fm:
            continue
        cf = (fm.get('cover_file') or '').strip()
        if not cf:
            cf = (fm.get('cover_credit') or '').split('|')[0].strip()
        if not cf:
            continue
        if not cf.startswith('File:'):
            cf = 'File:' + cf
        used.add(cf)
    return used


def cover_file_counts(skip_slug: str = '') -> dict:
    """Quante volte ogni file ('File:...') e' usato come cover in tutti gli
    articoli. Serve a scegliere dal pool la foto MENO usata quando sono tutte
    gia' in giro: il dedup a insieme (all_used_cover_files) non basta, perche'
    il pool e' piu' piccolo del numero di articoli e quindi risulta 'saturo'.
    Con i conteggi si spalma il carico invece di ripescare sempre la stessa."""
    from collections import Counter
    c: Counter = Counter()
    for art in ARTICOLI.glob('[0-9][0-9][0-9][0-9]-*.md'):
        if skip_slug and art.stem == skip_slug:
            continue
        try:
            fm, _ = parse_frontmatter(art)
        except Exception:
            continue
        if not fm:
            continue
        cf = (fm.get('cover_file') or '').strip()
        if not cf:
            cf = (fm.get('cover_credit') or '').split('|')[0].strip()
        if not cf:
            continue
        if not cf.startswith('File:'):
            cf = 'File:' + cf
        c[cf] += 1
    return dict(c)


def used_covers_for_player(last_name: str, skip_slug: str = '') -> set:
    """Titoli file ('File:...') gia' usati come cover negli articoli che
    riguardano un giocatore (match del cognome nella credit). Serve a NON
    ripetere la stessa foto in articoli diversi dello stesso giocatore.
    skip_slug: l'articolo corrente, da non contare."""
    last = (last_name or '').lower()
    if len(last) < 3:
        return set()
    used = set()
    for art in ARTICOLI.glob('[0-9][0-9][0-9][0-9]-*.md'):
        if skip_slug and art.stem == skip_slug:
            continue
        try:
            fm, _ = parse_frontmatter(art)
        except Exception:
            continue
        if not fm:
            continue
        credit = (fm.get('cover_credit') or '')
        titolo_file = credit.split('|')[0].strip()
        if not titolo_file:
            continue
        # La credit non ha il prefisso 'File:'; pick_image confronta con 'File:...'
        if last in titolo_file.lower():
            used.add('File:' + titolo_file)
    return used


TENNIS_CONTEXT = ('tennis', ' open', 'wimbledon', 'us open', 'french open', 'roland garros',
                  'australian open', 'atp', 'wta', 'itf', 'challenger', 'olympics', 'olimpiadi',
                  'wmq', 'eastbourne', 'practicing', 'match', 'court', 'arena', 'stadium',
                  'nottingham', 'miami open', 'cincinnati', 'indian wells', 'madrid open',
                  'rome open', 'rogers cup', 'queen', 'rolex', 'erste bank', 'swiss indoors')


def _looks_tennis(title: str) -> bool:
    t = title.lower()
    return any(w in t for w in TENNIS_CONTEXT)


def _anno_foto(title: str):
    """Estrae l'anno (4 cifre 19xx/20xx) piu' recente dal titolo del file,
    per preferire le foto piu' aggiornate. None se assente."""
    anni = [int(y) for y in re.findall(r'\b(19\d{2}|20\d{2})\b', title)]
    return max(anni) if anni else None


# Indizi di PRIMO PIANO del volto nel titolo: da evitare come cover.
# L'utente non vuole foto del solo viso/fronte. Il filtro titolo prende
# solo i casi espliciti; il vet visivo (vet_covers.py) prende il resto.
CLOSEUP_WORDS = ('portrait', 'headshot', 'closeup', 'close-up', 'close up',
                 'mugshot', 'face', 'visage', 'ritratto', 'posing', 'profile pic')


def _rank(result):
    """Punteggio: azione pura > tennis context > scena allargata < 0.
    Bonus alle foto piu' recenti, malus ai probabili primi piani/ritagli."""
    t = result['title'].lower()
    score = 0
    if any(w in t for w in ACTION_WORDS):
        score += 50
    if _looks_tennis(t):
        score += 15
    if any(w in t for w in WIDE_SCENE_WORDS):
        score -= 25
    # Malus ai probabili primi piani / foto ritagliate sul volto: l'utente
    # vuole azione o almeno mezza figura, non il solo viso.
    if any(w in t for w in CLOSEUP_WORDS):
        score -= 40
    if 'cropped' in t:
        score -= 12
    # Recency: una foto recente racconta il giocatore di OGGI. Pesata forte:
    # l'utente non vuole scatti di molti anni fa (giocatore piu' giovane, altra
    # immagine). Una foto <2016 viene scartata quasi sempre se ne esiste una
    # recente dello stesso giocatore.
    anno = _anno_foto(result['title'])
    if anno:
        if anno >= 2024: score += 30
        elif anno >= 2022: score += 18
        elif anno >= 2020: score += 8
        elif anno >= 2018: score += 0
        elif anno >= 2016: score -= 12
        else: score -= 30
    else:
        score -= 3  # anno ignoto: leggera sfiducia (spesso foto vecchie)
    # Depenalizza le foto che ritraggono DUE persone (es. "Djokovic vs
    # Alcaraz", "X and Y"): per una cover singola vogliamo il giocatore
    # da solo, non un duello a figura intera che confonde il soggetto.
    if _PERSON_HINTS.search(result['title']):
        score -= 30
    # Preferisci landscape (ratio >= 1.3) ma non estremo. Le foto VERTICALI
    # sono rischiose come hero: l'inquadratura e' object-position center ~20-38%
    # (CoverArticolo.astro), quindi un ritratto in piedi col soggetto in basso
    # viene tagliato SOPRA la testa. Malus deciso al portrait, piccolo bonus al
    # quadrato/orizzontale, cosi' a parita' di soggetto vince la foto che il
    # crop dell'hero non rovina.
    ratio = result['w'] / max(result['h'], 1)
    if 1.3 <= ratio <= 2.4:
        score += 5
    elif ratio >= 0.95:            # quadrata o leggermente orizzontale
        score += 2
    elif ratio < 0.8:             # verticale marcata: testa spesso tagliata
        score -= 18
    else:                        # 0.8 .. 0.95: verticale lieve
        score -= 6
    # Preferisci risoluzioni medie (schivi i grandi stock con panoramiche)
    if 900 <= result['w'] <= 3500:
        score += 3
    return score


# --- Foto canonica Wikidata (P18): soggetto verificato --------------------
# player_entities.json (slug_profilo -> {wikidata, sameAs, image}) e' prodotto
# da resolve_entities.py. Il campo image e' la foto P18, cioe' LA foto di QUEL
# giocatore su Commons. Usarla elimina alla radice il bug delle cover non
# pertinenti: la ricerca per cognome pescava omonimi non-tennisti (l'artista
# "Andre Gill", un dipinto "Maestrelli", il municipio di "Orleans"). Con P18 la
# persona e' garantita; la ricerca testuale resta solo per chi non e' agganciato.
_PLAYER_ENTITIES = None
_NAME2SLUG = None


def _load_player_entities() -> dict:
    global _PLAYER_ENTITIES
    if _PLAYER_ENTITIES is None:
        try:
            _PLAYER_ENTITIES = json.loads(
                (ROOT / 'src' / 'data' / 'player_entities.json').read_text(encoding='utf-8'))
        except Exception:
            _PLAYER_ENTITIES = {}
    return _PLAYER_ENTITIES


def _name2slug() -> dict:
    """nome completo normalizzato -> slug_profilo, dai profili giocatore."""
    global _NAME2SLUG
    if _NAME2SLUG is not None:
        return _NAME2SLUG
    m = {}
    pdir = ROOT / 'src' / 'content' / 'giocatori-profilo'
    if pdir.exists():
        for f in pdir.glob('*.md'):
            try:
                t = f.read_text()
                mn = re.search(r'^nome:\s*"?(.*?)"?\s*$', t, re.M)
                ms = re.search(r'^slug_profilo:\s*"?(.*?)"?\s*$', t, re.M)
                if mn and ms:
                    m[_norm_tok(mn.group(1))] = ms.group(1).strip()
            except Exception:
                pass
    _NAME2SLUG = m
    return m


def _resolve_slug(name: str):
    """slug_profilo da nome completo O abbreviato ('L. Sonego'). None se incerto."""
    if not name:
        return None
    s = _name2slug().get(_norm_tok(name))
    if s:
        return s
    full = resolve_full(name) or _match_profile_fullname(name)
    if full:
        return _name2slug().get(_norm_tok(full))
    return None


def commons_fileinfo(title: str):
    """imageinfo di UN file Commons per titolo esatto -> dict come commons_search,
    o None. Trasforma la foto P18 (solo nome file) in un pick completo (url,
    dimensioni, autore, licenza) pronto per download e credit."""
    if not title:
        return None
    url = 'https://commons.wikimedia.org/w/api.php'
    params = {
        'action': 'query', 'format': 'json', 'titles': title,
        'prop': 'imageinfo', 'iiprop': 'url|size|extmetadata|mime',
    }
    data = None
    for attempt in range(4):
        try:
            r = S.get(url, params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
            break
        except Exception:
            if attempt < 3:
                time.sleep(2 ** attempt)
    if not data:
        return None
    pages = (data.get('query') or {}).get('pages') or {}
    for p in pages.values():
        info = (p.get('imageinfo') or [{}])[0]
        if not info.get('url') or info.get('mime') not in ('image/jpeg', 'image/png'):
            continue
        em = info.get('extmetadata') or {}
        return {
            'title': p.get('title') or title,
            'url': info.get('url'),
            'w': info.get('width'), 'h': info.get('height'),
            'author': (em.get('Artist') or {}).get('value', ''),
            'license': (em.get('LicenseShortName') or {}).get('value', ''),
            'desc_url': info.get('descriptionurl'),
        }
    return None


def entity_photo(name: str, exclude=None):
    """Foto P18 del giocatore (persona verificata via Wikidata), da nome completo
    o abbreviato. None se il giocatore non e' agganciato, non ha P18, o la foto
    e' gia' usata altrove (lascia variare la ricerca testuale)."""
    excl = set(exclude or ())
    slug = _resolve_slug(name)
    if not slug:
        return None
    img = (_load_player_entities().get(slug) or {}).get('image')
    if not img or img in excl:
        return None
    return commons_fileinfo(img)


def pick_image(name_full: str, slug_hint: str = '', exclude=None):
    """Cerca su Commons. Ritorna una foto solo se contesto chiaro:
       - cognome + nome entrambi nel titolo, oppure
       - cognome + contesto tennis
       Ranking: foto d'azione pura > generiche, scena allargata depenalizzata.
    slug_hint: quando passato, varia la scelta tra i migliori candidati di
    pari qualita' in modo deterministico, cosi' due articoli sullo stesso
    giocatore (es. due match di Hurkacz nello stesso giorno) non ricevono
    la stessa identica foto.
    exclude: set/lista di titoli file ('File:...') gia' usati per questo
    giocatore in altri articoli: vengono scartati per non ripetere la stessa
    foto match dopo match (variazione richiesta esplicita).
    """
    excl = set(exclude or ())
    parts = name_full.split()
    last = parts[-1].lower()
    first = parts[0].lower() if len(parts) > 1 else ''
    if len(last) < 4:
        return None  # cognome troppo generico
    pool = []
    for q in [f'"{name_full}" tennis', f'{name_full} tennis', name_full]:
        results = commons_search(q)
        for r in results:
            t = r['title'].lower()
            if last not in t:
                continue
            if r['title'] in excl:
                continue  # gia' usata per questo giocatore altrove
            # Scarta foto che ritraggono DUE giocatori ("X vs Y",
            # "X against Y"): nel titolo non sappiamo quale sia il
            # soggetto in primo piano, col rischio di mostrare
            # l'avversario al posto del favorito (es. una foto
            # "De Minaur vs Rublev" che in realta' inquadra Rublev).
            if _PERSON_HINTS.search(r['title']) or _TWO_PERSON_DASH.search(r['title']):
                continue
            # Scarta loghi, cerimonie, premiazioni e pose celebrative
            # con trofeo: vogliamo il giocatore in campo, attuale, non
            # un'immagine datata col trofeo o un logo del circuito.
            if any(w in t for w in (
                    'logo', 'trophy', 'trophies', 'ceremony', 'award',
                    'champion', 'winner', 'celebrat', 'press conference',
                    'challenger tour', 'draw ')):
                continue
            # Deve stabilire che e' davvero il giocatore giusto:
            # nome+cognome insieme, oppure cognome+contesto tennis,
            # oppure titolo corto CON un codice-torneo tennis ("Cognome WMQ23").
            # NB: un titolo corto da solo non basta piu'. Prima bastava la
            # lunghezza, e cosi' "Andre Gill by Nadar" (ritratto '800) passava
            # come se fosse il tennista Gill. Ora serve sempre un segnale tennis.
            strong = first and first in t
            weak = _looks_tennis(t)
            tourn_code = bool(re.search(
                r'\b(WMQ?|RGQ?|USO|AOQ?|UTS|ITF|ATP|WTA)\b', r['title']))
            short_ok = len(r['title']) < 40 and tourn_code
            if not (strong or weak or short_ok):
                continue
            pool.append(r)
        if pool:
            break
    if not pool:
        # Se avevamo escluso delle foto (variazione) e non resta nulla, meglio
        # ripetere una foto gia' usata che ripiegare su un venue: riprova
        # ignorando l'esclusione (giocatore con pochissime foto su Commons).
        if excl:
            return pick_image(name_full, slug_hint=slug_hint, exclude=None)
        return None
    pool.sort(key=_rank, reverse=True)
    # Variazione deterministica tra i top candidati di pari rango, cosi'
    # articoli diversi sullo stesso giocatore prendono foto diverse.
    if slug_hint and len(pool) > 1:
        top_rank = _rank(pool[0])
        tied = [r for r in pool if _rank(r) >= top_rank - 12][:8]
        if len(tied) > 1:
            idx = int(hashlib.md5(slug_hint.encode()).hexdigest(), 16) % len(tied)
            return tied[idx]
    return pool[0]


# Parole che indicano venue/impianto (preferite dentro pick_venue).
VENUE_WORDS = ('stadium', 'arena', 'centre', 'center', 'court', 'hall',
               'park', 'complex', 'ground', 'club', 'halle', 'stadthalle',
               'palace', 'palais', 'palazzo', 'palasport', 'palasports',
               'convention', 'olimpico', 'olympiahalle', 'o2 arena')

# Pattern che indica che il risultato e' una foto di persona
# ("Ferrer against Troicki", "Nadal vs Djokovic", "Moretton et Noah",
# "Stefanos Tsitsipas, Swiss Indoors..." = inizio con Nome Cognome,).
import re as _re_person
_PERSON_HINTS = _re_person.compile(
    r'(\bagainst\b|\bvs\.?\b|\bv\.\s|\s(et|and)\s[A-Z])',
    _re_person.IGNORECASE,
)
# "Tabilo - Jesse Flores": trattino seguito da Nome Cognome (due parole
# Maiuscola+minuscole) = foto con due giocatori. Case-sensitive apposta,
# cosi' non scatta su "Player - monte carlo" o sigle.
_TWO_PERSON_DASH = _re_person.compile(
    r'\s[-–]\s[A-ZÁÉÍÓÚÀÈÌÒÙÄÖÜÑŠČĆŽ][a-zñáéíóúàèìòùäöüç]+'
    r'\s[A-ZÁÉÍÓÚÀÈÌÒÙÄÖÜÑŠČĆŽ][a-zñáéíóúàèìòùäöüç]+'
)
# Match pattern "File:Nome Cognome," o "Nome Cognome," all'inizio del
# titolo: molte foto di tennisti su Commons sono nominate cosi'.
_PERSON_NAME_PREFIX = _re_person.compile(
    r'^(File:)?([A-ZÁÉÍÓÚÀÈÌÒÙÄÖÜÑŠČĆŽ][a-zñáéíóúàèìòùäöüç\-]+)\s'
    r'([A-ZÁÉÍÓÚÀÈÌÒÙÄÖÜÑŠČĆŽ][a-zñáéíóúàèìòùäöüç\-]+),'
)

# Scene da scartare dentro i venue (cronaca, polizia, parate, concerti,
# cerimonie - non la cosa che vogliamo mostrare come cover). Match su
# parola intera per evitare falsi positivi tipo 'fire' dentro 'Firenze'.
BAD_SCENE_WORDS = ('police', 'protest', 'march', 'graffiti', 'incident',
                   'funeral', 'crash', 'accident', 'demolition', 'fire',
                   'construction', 'ruins', 'abandoned',
                   # Eventi non-tennis che possono svolgersi nello stesso venue
                   'eurovision', 'esc', 'song contest', 'concert',
                   'orchestra', 'opera', 'festival', 'rally', 'speech',
                   'presidential', 'inauguration', 'exposition',
                   'exhibition', 'ice hockey', 'basketball', 'handball',
                   'volleyball', 'wrestling', 'hallenmaster', 'fcsg',
                   'football', 'soccer', 'boxing', 'mma', 'gymnastics',
                   'curling', 'skating', 'figure skating',
                   # Loghi, cartelloni, grafiche: non sono foto di luogo
                   'logo', 'challenger tour', 'poster', 'banner',
                   'signage', 'trophy', 'ceremony')
_BAD_SCENE_RE = _re_person.compile(
    r'\b(' + '|'.join(BAD_SCENE_WORDS) + r')\b',
    _re_person.IGNORECASE,
)


# Edifici civici / luoghi NON sportivi che condividono una venue word con gli
# impianti ('hall' in "Town Hall", 'park' in un parco cittadino, 'palace'...).
# Erano la causa di cover assurde tipo "Orleans MA Town Hall" per il torneo di
# Orleans: il municipio del Massachusetts passava come "impianto" per via di
# 'hall'. Un titolo con queste parole e' un venue valido SOLO se dice anche
# esplicitamente tennis/court/ATP/WTA.
NON_TENNIS_BUILDING = (
    'town hall', 'city hall', 'village hall', 'guild hall', 'guildhall',
    'rathaus', 'hotel de ville', 'hôtel de ville', 'municipio', 'ayuntamiento',
    'courthouse', 'court house', 'parliament', 'capitol', 'embassy',
    'church', 'cathedral', 'chapel', 'basilica', 'mosque', 'temple', 'abbey',
    'museum', 'library', 'theatre', 'theater', 'opera house', 'concert hall',
    'railway', 'train station', 'bus station', 'airport', 'university hall',
    'national park', 'state park', 'car park', 'parking', 'memorial',
)
_NON_TENNIS_BUILDING_RE = _re_person.compile(
    r'\b(' + '|'.join(w.replace(' ', r'\s') for w in NON_TENNIS_BUILDING) + r')\b',
    _re_person.IGNORECASE,
)


def _is_venue_photo(title: str) -> bool:
    """True se il titolo del file sembra un venue/impianto reale (contiene
    una venue word: arena, hall, stadium, center, court, ...).
    Scarta i falsi positivi tipo 'Stefanos Tsitsipas, Swiss Indoors Basel
    2024.jpg' che _looks_tennis accetterebbe perche' contiene 'swiss
    indoors', ma NON ha venue word.
    Scarta anche 'X against Y' / 'X vs Y' che sono match tra persone."""
    t = title.lower()
    if _PERSON_HINTS.search(title):
        return False
    # Scarta i titoli che iniziano con un pattern Nome Cognome, (molte
    # foto di tennisti sono "Stefanos Tsitsipas, Swiss Indoors..." o
    # "Jacob Fearnley, 2026 US Open" e passerebbero perche' contengono
    # venue word nel resto).
    if _PERSON_NAME_PREFIX.match(title):
        return False
    if _BAD_SCENE_RE.search(title):
        return False
    # Edificio civico/non sportivo (municipio, chiesa, museo...): e' un venue
    # valido solo se il titolo dice anche esplicitamente tennis. Altrimenti e'
    # un falso positivo da 'hall'/'park'/'palace'.
    if _NON_TENNIS_BUILDING_RE.search(title) and not _looks_tennis(title):
        return False
    return any(w in t for w in VENUE_WORDS)


def _venue_rank(result):
    """Score venue: preferiamo foto di court/tennis puro, in landscape,
    risoluzione media."""
    t = result['title'].lower()
    score = 0
    if 'tennis' in t:
        score += 10
    if 'court' in t:
        score += 5
    if 'arena' in t or 'hall' in t or 'stadium' in t:
        score += 3
    # Preferisci landscape
    ratio = result['w'] / max(result['h'], 1)
    if 1.3 <= ratio <= 2.4:
        score += 3
    if 900 <= result['w'] <= 3500:
        score += 2
    return score


def pick_venue(torneo: str, slug_hint: str = '', exclude=None):
    """Sceglie una foto venue per il torneo.
    slug_hint: slug dell'articolo. Quando passato, varia la scelta tra i
    top candidati venue in modo deterministico, cosi' articoli diversi
    dello stesso torneo prendono foto DIVERSE del venue (evita cover
    identica su piu' articoli).
    exclude: file ('File:...') gia' usati come cover in ALTRI articoli: non
    vanno riproposti (dedup globale)."""
    import hashlib
    excl = set(exclude or ())
    q = VENUE_MAP.get(torneo) or torneo
    best_fallback = None
    for query in (q, f'{torneo} tennis', f'{torneo} tennis center', f'{torneo} tennis stadium'):
        results = commons_search(query)
        # Scarta loghi/cartelloni/cerimonie (BAD_SCENE) a monte: non devono
        # finire nemmeno nel best_fallback. Scarta anche i file gia' usati.
        results = [r for r in results
                   if (_looks_tennis(r['title']) or _is_venue_photo(r['title']))
                   and not _BAD_SCENE_RE.search(r['title'])
                   and r['title'] not in excl]
        if not results:
            continue
        venue_only = [r for r in results if _is_venue_photo(r['title'])]
        if venue_only:
            venue_only.sort(key=_venue_rank, reverse=True)
            # Variazione deterministica: con slug_hint scegliamo tra i top
            # 5 candidati di pari qualita' usando l'hash dello slug. Articoli
            # diversi dello stesso torneo → cover venue diverse.
            if slug_hint and len(venue_only) > 1:
                pool = venue_only[:5]
                idx = int(hashlib.md5(slug_hint.encode()).hexdigest(), 16) % len(pool)
                return pool[idx]
            return venue_only[0]
        # Se nessun venue puro ma c'e' qualche risultato tennis chiaro,
        # lo tengo come fallback (meglio di una foto generica)
        if best_fallback is None:
            best_fallback = results[0]
    # Fallback universale: foto generica di campo da tennis professionale
    # per garantire che ogni articolo abbia una cover coerente col tema.
    # Accumulo i risultati di PIU' query in un unico pool (deduplicato) cosi'
    # i candidati sono molti: tornei diversi senza venue proprio su Commons
    # prendono foto DIVERSE (l'hash dello slug varia su un pool ampio).
    pool, seen = [], set()
    for query in ('tennis stadium center court', 'tennis court outdoor professional',
                  'ATP tennis court professional', 'tennis arena indoor',
                  'WTA tennis stadium', 'tennis centre court match',
                  'hard court tennis stadium', 'clay court tennis stadium'):
        for r in commons_search(query):
            if r['title'] in seen or r['title'] in excl:
                continue
            if _looks_tennis(r['title']) and _is_venue_photo(r['title']):
                seen.add(r['title'])
                pool.append(r)
    if pool:
        if slug_hint and len(pool) > 1:
            idx = int(hashlib.md5(slug_hint.encode()).hexdigest(), 16) % len(pool)
            return pool[idx]
        return pool[0]
    return best_fallback


def download(url: str, dest: Path):
    r = S.get(url, timeout=60, stream=True)
    r.raise_for_status()
    with open(dest, 'wb') as f:
        for chunk in r.iter_content(1024 * 64):
            f.write(chunk)
    # Ridimensiona SUBITO a misura web: Commons serve file originali da
    # 9000+ px e 10-18 MB. Senza questo la cover sembra "rotta" (si scarica
    # in secondi e intanto la card mostra l'alt-text). Fonte unica della
    # regola: cover_image_utils.ensure_web_size.
    try:
        from cover_image_utils import ensure_web_size
        ensure_web_size(dest)
    except Exception as e:
        print(f'  [warn] resize cover fallito {dest.name}: {e}', flush=True)


def slug_of(path: Path) -> str:
    return path.stem


def _suggest_cover_focus(cover_rel: str):
    """Se la cover scaricata e' VERTICALE, suggerisce un cover_focus basso per
    inquadrare la testa invece di tagliarla. Il frame CoverArticolo e' landscape
    con default object-position: center 20% (va bene per foto landscape, male
    per verticali in cui la testa e' a y~10-15%). Ritorna un int 0-100 o None.
    Lezione dal classic check 15/11: Svitolina-Andreeva e Shelton-Fils con foto
    verticali avevano la testa tagliata al naso/mento."""
    try:
        from PIL import Image as _I
        p = (Path(__file__).resolve().parent.parent / 'public' / cover_rel.lstrip('/'))
        if not p.exists():
            return None
        with _I.open(p) as im:
            w, h = im.size
        if w <= 0:
            return None
        ratio = h / w
        if ratio >= 1.3:   # molto portrait (tipo 1180x1795 = 1.52)
            return 10
        if ratio >= 1.1:   # leggermente portrait
            return 15
        return None        # landscape: usa default (center 20%)
    except Exception:
        return None


def _title_from_credit(credit: str) -> str:
    """Titolo Commons dedotto dal credit, che comincia sempre col nome del
    file (es. "Foo.jpg | Autore | CC BY 2.0")."""
    first = (credit or '').split('|')[0].strip()
    if not re.search(r'\.(jpe?g|png|svg|webp|tiff?)$', first, re.I):
        return ''
    return first if first.lower().startswith('file:') else f'File:{first}'


def update_frontmatter(path: Path, cover_rel: str, credit: str,
                       cover_file: str = ''):
    fm, text = parse_frontmatter(path)
    if fm is None:
        return False
    # ricrea frontmatter preservando le righe originali
    raw = path.read_text()
    lines = raw.splitlines()
    # trova inizio/fine ---
    starts = [i for i, l in enumerate(lines) if l.strip() == '---']
    if len(starts) < 2:
        return False
    fm_lines = lines[starts[0] + 1:starts[1]]
    body = lines[starts[1] + 1:]
    # cover_focus esistente (manuale) va preservato se c'e'
    # Titolo Commons della nuova cover: se non viene passato lo deduco dal
    # credit. Senza questo `cover_file` resta quello della foto PRECEDENTE, e
    # chi lo legge (cover_file_is_player, all_used_cover_files, il gate) finisce
    # per ragionare su un'immagine che non c'e' piu'.
    nuovo_cover_file = (cover_file or '').strip() or _title_from_credit(credit)
    # rimuovi vecchi cover_image / cover_credit / cover_focus / cover_file
    # (verranno riscritti)
    fm_lines = [l for l in fm_lines
                if not l.startswith('cover_image:')
                and not l.startswith('cover_credit:')
                and not l.startswith('cover_file:')
                and not l.startswith('cover_focus:')]
    # Sanifica: alcuni titoli Commons contengono virgolette doppie (es.
    # Ice Palace "Almaty Arena".jpg) che romperebbero la stringa YAML.
    safe_credit = (credit or '').replace('"', "'")
    safe_rel = (cover_rel or '').replace('"', "'")
    fm_lines.append(f'cover_image: "{safe_rel}"')
    fm_lines.append(f'cover_credit: "{safe_credit}"')
    if nuovo_cover_file:
        fm_lines.append(f'cover_file: "{nuovo_cover_file.replace(chr(34), chr(39))}"')
    # cover_focus automatico sulle verticali. Si RICALCOLA sempre sulla foto
    # nuova: il valore vecchio era tarato su un'immagine che non c'e' piu'
    # (tipico: una verticale sostituita da un'orizzontale, dove un focus 10
    # inquadrerebbe la fascia sbagliata). Se la foto nuova non ne ha bisogno,
    # la riga sparisce.
    focus = _suggest_cover_focus(safe_rel)
    if focus is not None:
        fm_lines.append(f'cover_focus: {focus}')
    new = ['---'] + fm_lines + ['---'] + body
    path.write_text('\n'.join(new) + ('\n' if raw.endswith('\n') else ''))
    return True


def main():
    report = []
    for art in sorted(ARTICOLI.glob('2026-10-24-*.md')):
        slug = slug_of(art)
        fm, _ = parse_frontmatter(art)
        if not fm:
            print(f'skip {slug}: no frontmatter'); continue
        g1, g2 = fm.get('giocatore1', ''), fm.get('giocatore2', '')
        torneo = fm.get('torneo', '')
        verdetto = fm.get('verdetto', '')
        fav, conf = detect_winner(verdetto, g1, g2)
        reason = ''
        pick = None
        if fav and conf != 'equilibrio':
            full = NAME_MAP.get(fav)
            if full:
                print(f'{slug}: favorito -> {fav} ({full})')
                pick = pick_image(full)
                reason = f'favorito {fav} ({conf})'
            else:
                print(f'{slug}: favorito {fav} senza mappatura -> fallback venue')
                reason = f'favorito {fav} non mappato'
        if not pick:
            print(f'{slug}: fallback venue -> {torneo}')
            pick = pick_venue(torneo, slug_hint=slug)
            reason = f'equilibrio -> venue {torneo}' if not fav else f'{reason}; fallback venue {torneo}'
        if not pick:
            print(f'{slug}: NO IMAGE'); continue
        dest = COVERS_DIR / f'{slug}.jpg'
        try:
            download(pick['url'], dest)
        except Exception as e:
            print(f'{slug}: download fallito {e}'); continue
        credit = f"{pick['title'].replace('File:','')} | {clean_author(pick.get('author'))} | {pick.get('license') or 'Wikimedia Commons'}"
        rel = f"/covers/{slug}.jpg"
        update_frontmatter(art, rel, credit)
        report.append({'slug': slug, 'reason': reason, 'file': pick['title'], 'url': pick['desc_url']})
        time.sleep(0.4)
    print('\n=== REPORT ===')
    for r in report:
        print(f"- {r['slug']}: {r['reason']} -> {r['file']}")
    (ROOT / 'backend' / 'covers_report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()

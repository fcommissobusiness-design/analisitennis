"""Notifica istantanea dei nuovi URL a IndexNow (Bing, Yandex, Seznam, Naver...).

IndexNow spinge gli URL ai motori invece di aspettare la scoperta: utile per
velocizzare l'indicizzazione su Bing (che alimenta anche ChatGPT Search e
Copilot: leva GEO oltre che SEO). Google non partecipa a IndexNow, per Google
restano sitemap + richieste manuali in Search Console.

Uso:
  python3 indexnow_ping.py [YYYY-MM-DD]   pagine nuove del giorno (pipeline)
  python3 indexnow_ping.py --backfill     TUTTO il sitemap, una volta sola
  python3 indexnow_ping.py --urls A B     solo questi URL (path o assoluti)
  ... --dry-run                           mostra cosa farebbe, non invia

Senza data usa oggi.

COSA INVIA (corretto l'11/12/2026)
Fino al 10/12 inviava solo `src/content/articoli/{giorno}-*.md`, cioe' i
pronostici, che sono al 99% noindex: notificava a Bing proprio le pagine che
il sito dichiara di non voler indicizzare, e taceva su notizie, profili,
guide e tornei, cioe' sul core evergreen. Ora invia:

  1. le pagine toccate dall'ultimo commit (git), in tutte le collezioni;
  2. gli articoli del giorno che NON sono noindex (regole di src/lib/noindex.js);
  3. home e /oggi, che cambiano quando esce qualcosa di nuovo.

Esclude sempre `pubblicato: false` e i pronostici noindex: segnalare una
pagina che chiediamo di non indicizzare e' lavoro a vuoto nel migliore dei
casi e un segnale incoerente nel peggiore.

Idempotente e innocuo se rieseguito (reinviare lo stesso URL non penalizza).
"""
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import requests

HOST = 'analisitennis.it'
SITE = f'https://{HOST}'
KEY = '880da7f29e93a4c3f04e40585fc57242'
KEY_LOCATION = f'{SITE}/{KEY}.txt'
ENDPOINT = 'https://api.indexnow.org/indexnow'

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / 'src' / 'content'
ARTICOLI = CONTENT / 'articoli'

# Deve restare allineato a NOINDEX_AGE_DAYS in src/lib/noindex.js.
NOINDEX_AGE_DAYS = 14

# collezione -> segmento di URL. Lo slug e' `slug_profilo` dove la rotta Astro
# lo prende dal frontmatter (giocatori, tornei), altrimenti il nome del file.
ROTTE = {
    'articoli': ('articoli', None),
    'news': ('news', None),
    'guide': ('guide', None),
    'record': ('record', None),
    'giocatori-profilo': ('giocatori', 'slug_profilo'),
    'tornei-profilo': ('tornei', 'slug_profilo'),
    'tornei-hub': ('tornei', 'slug_profilo'),
}

# Un commit di massa (es. una correzione su tutti i profili) non deve
# trasformarsi in centinaia di segnalazioni in un colpo.
TETTO_URL = 100


def _frontmatter(testo: str) -> dict:
    """Lettura minima del frontmatter: basta per slug, flag e date."""
    m = re.match(r'^---\s*\n(.*?)\n---', testo, re.S)
    if not m:
        return {}
    out = {}
    for riga in m.group(1).splitlines():
        mm = re.match(r'^([A-Za-z_][\w]*)\s*:\s*(.*)$', riga)
        if mm:
            out[mm.group(1)] = mm.group(2).strip().strip('"').strip("'")
    return out


def _e_noindex(fm: dict, oggi: date) -> bool:
    """Replica di isNoindexArticle(): vale solo per i pronostici."""
    if str(fm.get('noindex', '')).lower() == 'true':
        return True
    raw = fm.get('data') or fm.get('generato_il') or ''
    m = re.match(r'(\d{4}-\d{2}-\d{2})', raw)
    if not m:
        return False
    try:
        pub = datetime.strptime(m.group(1), '%Y-%m-%d').date()
    except ValueError:
        return False
    return (oggi - pub).days > NOINDEX_AGE_DAYS


def _url_di(path: Path, oggi: date):
    """Da un file di contenuto all'URL pubblico, o None se non va segnalato."""
    try:
        rel = path.relative_to(CONTENT)
    except ValueError:
        return None
    if len(rel.parts) < 2 or path.suffix != '.md':
        return None
    coll = rel.parts[0]
    if coll not in ROTTE:
        return None
    segmento, campo_slug = ROTTE[coll]
    try:
        fm = _frontmatter(path.read_text(encoding='utf-8'))
    except OSError:
        return None
    if str(fm.get('pubblicato', '')).lower() == 'false':
        return None
    if coll == 'articoli' and _e_noindex(fm, oggi):
        return None
    slug = (fm.get(campo_slug) if campo_slug else None) or path.stem
    return f'{SITE}/{segmento}/{slug}'


def _file_ultimo_commit():
    """File di contenuto aggiunti o modificati dall'ultimo commit."""
    try:
        r = subprocess.run(
            ['git', 'diff', '--name-only', '--diff-filter=AM', 'HEAD~1', 'HEAD'],
            cwd=ROOT, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            print(f'[indexnow] git diff non disponibile: {r.stderr.strip()[:120]}')
            return []
        return [ROOT / riga for riga in r.stdout.split()
                if riga.startswith('src/content/')]
    except Exception as e:
        print(f'[indexnow] git diff fallito: {e}')
        return []


def raccogli_url(giorno: str):
    try:
        oggi = datetime.strptime(giorno, '%Y-%m-%d').date()
    except ValueError:
        oggi = date.today()

    urls = set()
    nuovi = 0
    for p in _file_ultimo_commit():
        u = _url_di(p, oggi)
        if u:
            urls.add(u)
            nuovi += 1
    # Rete di sicurezza: i pronostici del giorno indicizzabili, anche se il
    # commit non li contiene (es. script lanciato a mano piu' tardi).
    for p in sorted(ARTICOLI.glob(f'{giorno}-*.md')):
        u = _url_di(p, oggi)
        if u:
            urls.add(u)
    print(f'[indexnow] dal commit: {nuovi} pagine di contenuto segnalabili')
    urls.add(f'{SITE}/')
    urls.add(f'{SITE}/oggi')
    lista = sorted(urls)
    if len(lista) > TETTO_URL:
        print(f'[indexnow] ATTENZIONE: {len(lista)} URL, taglio a {TETTO_URL}. '
              'Un commit di massa non va segnalato tutto in una volta.')
        lista = lista[:TETTO_URL]
    return lista


SITEMAP = f'{SITE}/sitemap.xml'
LOTTO = 500          # URL per richiesta: IndexNow ne accetta 10.000, restiamo larghi
SCADENZA_SWEEP = 20  # secondi per la verifica HTTP di una singola pagina


def url_dal_sitemap():
    """Tutti gli URL che il sito dichiara indicizzabili, letti dalla sitemap live.

    PERCHE' ESISTE QUESTA MODALITA' (11/12/2026)
    Fino al 10/12 indexnow_ping.py inviava solo i pronostici del giorno, che
    sono al 99% noindex: Bing non ha MAI ricevuto una segnalazione per i
    profili giocatore, le guide, i record e le pagine torneo, cioe' per tutto
    il core evergreen, oltre 700 pagine accumulate da ottobre. Corretto il
    difetto, il flusso quotidiano copre solo le pagine nuove: il pregresso
    resta invisibile se non lo si manda una volta a mano. Bing alimenta
    ChatGPT Search e Copilot, quindi qui non si parla solo di SEO.

    La sitemap e' la lista giusta da cui pescare: e' generata dal build ed e'
    per definizione l'insieme di cio' che dichiariamo indicizzabile, quindi
    non c'e' modo di segnalare per sbaglio una pagina noindex.
    """
    r = requests.get(SITEMAP, timeout=60,
                     headers={'Cache-Control': 'no-cache'})
    r.raise_for_status()
    urls = re.findall(r'<loc>([^<]+)</loc>', r.text)
    return sorted(set(u.strip() for u in urls if u.strip().startswith(SITE)))


def solo_vive(urls, lavoratori=12):
    """Tiene solo gli URL che rispondono 200. Non si segnala cio' che non c'e'."""
    from concurrent.futures import ThreadPoolExecutor
    vive, morte = [], []

    def prova(u):
        try:
            r = requests.head(u, timeout=SCADENZA_SWEEP, allow_redirects=True)
            if r.status_code == 405:  # qualche host non ama HEAD
                r = requests.get(u, timeout=SCADENZA_SWEEP, stream=True)
            return u, r.status_code
        except Exception as e:
            return u, f'ERR {type(e).__name__}'

    with ThreadPoolExecutor(max_workers=lavoratori) as pool:
        for u, stato in pool.map(prova, urls):
            (vive if stato == 200 else morte).append((u, stato))
    if morte:
        print(f'[indexnow] {len(morte)} URL NON inviati perche\' non rispondono 200:')
        for u, stato in morte[:20]:
            print(f'   {stato}  {u}')
        if len(morte) > 20:
            print(f'   ... e altri {len(morte) - 20}')
    return [u for u, _ in vive]


def ping(urls):
    if not urls:
        print('[indexnow] nessun URL da inviare')
        return 0
    payload = {
        'host': HOST,
        'key': KEY,
        'keyLocation': KEY_LOCATION,
        'urlList': urls,
    }
    try:
        r = requests.post(ENDPOINT, json=payload, timeout=30,
                          headers={'Content-Type': 'application/json; charset=utf-8'})
        print(f'[indexnow] inviati {len(urls)} URL -> HTTP {r.status_code}')
        # 200 e 202 = accettato. 403 = chiave non valida/non trovata.
        if r.status_code not in (200, 202):
            print(f'[indexnow] risposta: {r.text[:300]}')
        return 0 if r.status_code in (200, 202) else 1
    except Exception as e:
        print(f'[indexnow] errore invio: {e}')
        return 1


if __name__ == '__main__':
    solo_prova = '--dry-run' in sys.argv

    if '--backfill' in sys.argv:
        # Una volta sola: tutto il core evergreen che Bing non ha mai ricevuto.
        tutti = url_dal_sitemap()
        print(f'[indexnow] sitemap: {len(tutti)} URL dichiarati indicizzabili')
        vivi = solo_vive(tutti)
        print(f'[indexnow] vivi (200): {len(vivi)}')
        if solo_prova:
            print('[indexnow] --dry-run: niente invio')
            sys.exit(0)
        esito = 0
        for i in range(0, len(vivi), LOTTO):
            lotto = vivi[i:i + LOTTO]
            print(f'[indexnow] lotto {i // LOTTO + 1}: {len(lotto)} URL')
            esito |= ping(lotto)
        sys.exit(esito)

    # --urls: segnala pagine indicate a mano. Serve perche' tutto il resto di
    # questo script parte dai file delle COLLEZIONI toccati dal commit, quindi
    # non vede mai una pagina che cambia perche' e' cambiato il suo template o
    # il JSON che legge. Il 12/12/2026 /classifica-atp e /classifica-wta sono
    # state riscritte (movimenti settimanali) e nessun contenuto era cambiato:
    # senza questo, le due pagine che Bing aveva marcato "Excluded" non
    # sarebbero mai state riproposte.
    if '--urls' in sys.argv:
        i = sys.argv.index('--urls')
        voluti = [u if u.startswith('http') else f"{SITE}/{u.lstrip('/')}"
                  for u in sys.argv[i + 1:] if not u.startswith('--')]
        if not voluti:
            print('[indexnow] --urls senza URL, niente da fare')
            sys.exit(0)
        vivi = solo_vive(voluti)
        morti = [u for u in voluti if u not in vivi]
        if morti:
            print(f'[indexnow] scartati perche\' non rispondono 200: {morti}')
        if not vivi:
            sys.exit(1)
        print(f'[indexnow] --urls: {len(vivi)} URL')
        for u in vivi:
            print('  ', u)
        if '--dry-run' in sys.argv:
            print('[indexnow] --dry-run: niente invio')
            sys.exit(0)
        sys.exit(ping(vivi))

    giorno = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    if len(sys.argv) > 1 and sys.argv[1].startswith('--'):
        giorno = date.today().isoformat()
    urls = raccogli_url(giorno)
    print(f'[indexnow] giorno {giorno}: {len(urls)} URL')
    for u in urls:
        print('  ', u)
    if solo_prova:
        print('[indexnow] --dry-run: niente invio')
        sys.exit(0)
    sys.exit(ping(urls))

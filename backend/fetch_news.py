"""Newsroom AnalisiTennis: scopre, VERIFICA e scrive le notizie di tennis.

Principio fondante: una notizia si SCOPRE da fonti reali e si VERIFICA, non si
genera. Ogni fatto deve venire da ricerca web con URL reali, essere confermato
da un secondo passaggio indipendente (>=2 fonti, o una ufficiale) e superare il
gate anti-allucinazione prima di essere pubblicato. Meglio nessuna notizia che
una falsa.

Flusso: scoperta -> (per ogni candidata) verifica -> scrittura ancorata al
fatto verificato -> gate -> salvataggio. Idempotente: non ripubblica notizie
gia' presenti (dedup per chiave categoria+entita+data).

Uso: python3 fetch_news.py [YYYY-MM-DD]
Disattivabile a monte: se ANALISITENNIS_NEWS=0 esce subito.
"""
from __future__ import annotations
import json
import os
import re
import sys
import shutil
import subprocess
import unicodedata
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEWS_DIR = ROOT / 'src' / 'content' / 'news'
NEWS_DIR.mkdir(parents=True, exist_ok=True)

CATEGORIE = [
    'cambio-allenatore', 'infortunio', 'forfait', 'ritiro-carriera',
    'titolo', 'traguardo', 'squalifica', 'wild-card', 'rientro', 'altro',
]


def _now_rome():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo('Europe/Rome'))
    except Exception:
        return datetime.now()


def _slugify(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode()
    s = re.sub(r'[^\w\s-]', '', s.lower())
    s = re.sub(r'[\s_-]+', '-', s).strip('-')
    return s[:70]


# --- Normalizzazione tipografica (stesse regole degli articoli) ---
_ACUTE_E = {'perche': 'perché', 'poiche': 'poiché', 'finche': 'finché',
            'affinche': 'affinché', 'benche': 'benché', 'nonche': 'nonché',
            'giacche': 'giacché', 'sicche': 'sicché', 'cosicche': 'cosicché',
            'anziche': 'anziché'}
_PROTECT_APOS = {"po'", "mo'", "be'", "to'"}
_VOW_GRAVE = {'a': 'à', 'o': 'ò', 'i': 'ì', 'u': 'ù'}


def _accenta(tok):
    low = tok.lower()
    if low in _PROTECT_APOS:
        return tok
    lastv = tok[-2].lower()
    stem = tok[:-2]
    if lastv == 'e':
        rep = _ACUTE_E.get(low[:-1], stem + 'è')
    elif lastv in _VOW_GRAVE:
        rep = stem + _VOW_GRAVE[lastv]
    else:
        return tok
    return rep[0].upper() + rep[1:] if tok[0].isupper() else rep


def normalizza(text):
    if not text:
        return text
    text = re.sub(r"[A-Za-zàèéìòùÀÈÉÌÒÙ]*[aeiouAEIOU]'", lambda m: _accenta(m.group(0)), text)
    # en dash (–) -> trattino corto (punteggi, nomi, intervalli)
    text = text.replace('–', '-')
    text = (text.replace(' — ', ', ').replace(' —', ',').replace('— ', ', ').replace('—', ', '))
    return re.sub(r',\s*,', ',', text)


def _claude_call(prompt, timeout=900, web=False):
    """CLI headless. web=True abilita la ricerca (scoperta + verifica)."""
    claude_bin = shutil.which('claude') or os.path.expanduser('~/.local/node/bin/claude')
    env = os.environ.copy()
    env['PATH'] = f"{os.path.expanduser('~/.local/node/bin')}:{env.get('PATH', '')}"
    cmd = [claude_bin, '-p', prompt, '--output-format', 'json']
    if web:
        cmd += ['--allowedTools', 'WebSearch', 'WebFetch']
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    out = r.stdout
    try:
        outer = json.loads(out)
        txt = outer.get('result', out)
    except Exception:
        txt = out
    return txt


def _estrai_json(txt, array=False):
    """Estrae il primo valore JSON completo, ignorando eventuale testo dopo
    (il modello a volte aggiunge una spiegazione in coda all'array/oggetto)."""
    open_ch = '[' if array else '{'
    i = txt.find(open_ch)
    if i < 0:
        raise ValueError('nessun JSON trovato nella risposta')
    try:
        obj, _ = json.JSONDecoder().raw_decode(txt[i:])
        return obj
    except ValueError as e:
        raise ValueError(f'JSON non interpretabile: {e}')


PROMPT_SCOPERTA = """Sei un cronista di tennis. Usa la ricerca web per trovare le notizie di tennis SIGNIFICATIVE di oggi {data} e delle ultime 48 ore, da fonti affidabili: siti ufficiali (ATP, WTA, ITF, Federtennis), grandi testate sportive, account ufficiali verificati.

Categorie che ci interessano: cambio allenatore, infortunio, forfait/ritiro da un torneo, annuncio di fine carriera, vittoria di un titolo, traguardo o record, squalifica, wild card o sorteggio di rilievo, rientro dopo uno stop.

REGOLE FERME:
- NON inventare nulla. Riporta SOLO notizie che compaiono davvero nei risultati di ricerca, con URL reali e verificabili.
- Niente rumor non confermati, niente indiscrezioni di social non ufficiali.
- Se oggi non c'e' nulla di davvero significativo, restituisci un array vuoto [].

Restituisci SOLO un array JSON (nient'altro), al massimo 6 notizie, le piu' rilevanti. Ogni elemento:
{{"headline":"titolo sintetico del fatto","summary":"1-2 frasi su cosa e' successo","category":"una fra: cambio-allenatore, infortunio, forfait, ritiro-carriera, titolo, traguardo, squalifica, wild-card, rientro, altro","entities":["giocatori o tornei coinvolti"],"sources":["url reale 1","url reale 2"],"date":"YYYY-MM-DD"}}"""

PROMPT_VERIFICA = """Sei un verificatore indipendente di notizie di tennis. Ti do una notizia candidata. Verificala sul web da fonti affidabili, in modo indipendente.

NOTIZIA CANDIDATA:
{item}

Compiti:
1. E' vera? E' confermata da almeno DUE fonti indipendenti affidabili, oppure da UNA fonte ufficiale (ATP/WTA/ITF, la federazione, il torneo, o l'interessato con comunicato ufficiale)?
2. I dettagli (nomi, numeri, date, torneo, ruoli) sono corretti? Correggi quelli sbagliati.
3. Raccogli anche il CONTESTO VERIFICATO: altri fatti REALI e confermati dalle fonti utili a inquadrare la notizia (antefatto, come si e' arrivati al fatto, numeri e date rilevanti, ruoli, dichiarazioni testuali con chi le ha dette, prossimi passi gia' annunciati). Ogni voce deve essere confermata dalle fonti, MAI ipotizzata o dedotta. Serve a scrivere una notizia piu' completa senza inventare: se non trovi contesto verificato, lascia la lista vuota.

Sii severo: se trovi solo una fonte non ufficiale, o fonti che si copiano a vicenda, o nessuna conferma, il verdetto e' NON_CONFERMATA.

Restituisci SOLO JSON:
{{"verdict":"CONFERMATA o NON_CONFERMATA","fatto_verificato":"il fatto principale, preciso e corretto come risulta dalle fonti, in una o due frasi","contesto_verificato":["0-6 fatti di contesto, ciascuno realmente confermato dalle fonti"],"fonti_conferma":[{{"nome":"nome fonte","url":"url"}}],"data_fatto":"YYYY-MM-DD","note":"eventuali precisazioni"}}"""

PROMPT_SCRITTURA = """Sei un redattore di AnalisiTennis, testata editoriale di tennis. Scrivi una notizia a partire ESCLUSIVAMENTE dal fatto verificato e dal contesto verificato qui sotto. Non aggiungere NESSUN dettaglio (numeri, cause, date, dichiarazioni, attributi) che non sia gia' presente in essi.

FATTO VERIFICATO: {fatto}
CONTESTO VERIFICATO (altri fatti confermati che PUOI usare): {contesto}
FONTI: {fonti}
CATEGORIA: {category}

Scrivi una notizia COMPLETA ma sobria, da 3 a 5 paragrafi brevi (circa 200-330 parole). Sviluppa in ordine: 1) cosa e' successo (il fatto, in apertura); 2) l'antefatto e i dettagli, usando SOLO il contesto verificato; 3) l'attribuzione chiara alla fonte (es. "secondo {fonte_principale}"). Puoi usare frasi di raccordo generiche che NON introducono fatti nuovi. Se il materiale e' scarno, la notizia resta breve: meglio corta che inventata.

Stile: cronaca professionale e piana, niente trattino lungo (usa la virgola), accenti corretti (è, più, città, perché), niente linguaggio da scommesse, niente pronostici o speculazioni.

TITOLO (fondamentale per Google e per il lettore): deve contenere il nome del protagonista e la parola chiave della notizia (esempi di forma: "Sinner cambia allenatore", "Berrettini salta la Coppa Davis", "Paolini si ferma per infortunio"), suonare naturale come una ricerca su Google, invogliare il clic senza esagerare, lunghezza 50-70 caratteri.
SOMMARIO: una frase da meta-description per Google, 140-160 caratteri, con le parole chiave della notizia, che fa capire il fatto e invoglia ad aprire.

Restituisci SOLO JSON:
{{"titolo":"...","sommario":"...","corpo_markdown":"il corpo in markdown, 3-5 paragrafi","tag":["3-6 tag: nomi dei protagonisti, tornei, tema"]}}"""

PROMPT_GATE = """Gate anti-allucinazione per una notizia di tennis. Verifica che la notizia non affermi FATTI SOSTANZIALI non supportati.

FATTO VERIFICATO (confermato dalle fonti): {fatto}
CONTESTO VERIFICATO (anch'esso confermato dalle fonti, materiale lecito): {contesto}
FONTI CONFERMANTI: {fonti}

NOTIZIA SCRITTA:
titolo: {titolo}
corpo: {corpo}

Metti ok=false SOLO se la notizia afferma un fatto sostanziale, cioe' un numero, un risultato, una data, una causa, una dichiarazione o un attributo (es. nazionalita', eta', titoli), che NON e' contenuto nel fatto verificato NE' nel contesto verificato, ne' deducibile da essi.

NON segnalare come problema: l'attribuzione a una delle fonti conferma (citare la fonte e' corretto e richiesto), la riformulazione del fatto verificato o del contesto verificato, le frasi di raccordo generiche che non introducono nuovi fatti.

Restituisci SOLO JSON: {{"ok":true o false,"problemi":["solo i fatti sostanziali non supportati, se ce ne sono"]}}"""


def _chiave_notizia(cat, entities, data_fatto):
    ent = _slugify('-'.join(sorted(e.lower() for e in (entities or []))[:2]))
    return f'{data_fatto}-{cat}-{ent}'


def _gia_pubblicata(chiave):
    for f in NEWS_DIR.glob('*.md'):
        m = re.search(r'^chiave:\s*"?(.*?)"?\s*$', f.read_text(), re.M)
        if m and m.group(1) == chiave:
            return True
    return False


# Dedup per EVENTO, non per chiave esatta. La chiave (categoria+entita+data) e'
# fragile: lo stesso fatto riscoperto in un altro giorno, con un titolo diverso o
# entita' estratte diverse, genera una chiave nuova e sfugge. Qui confronto le
# parole-SOGGETTO (nomi di giocatori/nazioni) dei titoli dello stesso giorno,
# scartando le parole di CONTESTO (torneo, fasi, verbi, sedi) che due notizie
# distinte dello stesso torneo condividono per forza.
_CTX_NEWS = set("""coppa davis cup atp wta finals nitto final finale finali semifinale
semifinali quarti ottavi girone torneo match partita batte sconfigge elimina vince perde
supera prima volta torino bologna malaga fila quarto quarta terzo terza suo posto dopo
contro per and the of 2026 2027""".split())
_STOP_NEWS = set("""a e o ad al un una uno che non si ne la il lo gli le dei del di da in
con su tra fra ed""".split())


def _soggetti(titolo):
    t = unicodedata.normalize('NFKD', (titolo or '').lower()).encode('ascii', 'ignore').decode()
    t = re.sub(r'[^a-z0-9 ]', ' ', t)
    return set(w for w in t.split()
               if len(w) > 2 and w not in _CTX_NEWS and w not in _STOP_NEWS)


def _evento_gia_coperto(titolo, data_fatto):
    """Stesso evento gia' pubblicato oggi? Due titoli che condividono >=2 parole
    soggetto (nomi) sono lo stesso fatto ridetto. Testato su 2 mesi di news reali:
    prende i doppioni veri (Davis Italia-Spagna, forfait Fokina/Shapovalov,
    Sinner-allenatore) con zero falsi positivi sui match distinti di uno stesso
    torneo (Pegula vs Svitolina alle Finals restano separate). Ritorna il nome
    del file che copre gia' l'evento, oppure None."""
    nuovi = _soggetti(titolo)
    if len(nuovi) < 2:
        return None  # troppe poche parole-soggetto per decidere: non blocco
    for f in NEWS_DIR.glob(f'{data_fatto}-*.md'):
        m = re.search(r'^titolo:\s*"?(.*?)"?\s*$', f.read_text(), re.M)
        if m and len(nuovi & _soggetti(m.group(1))) >= 2:
            return f.name

    # SECONDA RETE, trasversale ai giorni (16/12/2026).
    #
    # Il commento qui sopra diceva gia' che lo stesso fatto riscoperto in un
    # altro giorno sfugge alla chiave, ma la rete guardava SOLO i file dello
    # stesso giorno, quindi quel caso restava scoperto. Il 16/12 e' uscito:
    # "Cruz Hewitt riceve la wild card per l'Australian Open 2027" pubblicata
    # il 14/12 e di nuovo il 15/12, titolo identico, due pagine vive. In tutto
    # erano 4 coppie su 81 news pubblicate.
    #
    # NON si allarga la finestra della regola di sopra. Misurato sul corpus
    # vero: la soglia "2 parole-soggetto in comune" regge solo dentro la
    # giornata. Portata a 1 giorno bloccherebbe 12 notizie di cui 1 sola e' un
    # vero doppione; a 7 giorni ne bloccherebbe 28, cancellando tutta la
    # cronaca delle ATP Finals ("Zverev batte Shelton" contro "Zverev in
    # finale"). Il motivo: _soggetti tiene parole di torneo e di sede
    # (parigi, open, next, gen) che due notizie diverse condividono per forza.
    #
    # Fra giorni diversi serve quindi un'asta molto piu' alta: non "hanno due
    # parole in comune" ma "sono quasi lo stesso titolo". Soglia scelta
    # misurando sul corpus: Jaccard >= 0.6 blocca esattamente 1 notizia su 81,
    # il doppione vero, con zero falsi positivi. A 0.5 ne bloccherebbe 7, di
    # cui 6 legittime. Chi alza o abbassa questo numero rifaccia la prova.
    CROSS_GIORNI = 30
    CROSS_SOGLIA = 0.6
    try:
        d0 = date.fromisoformat(data_fatto)
    except Exception:
        return None
    for f in NEWS_DIR.glob('*.md'):
        m = re.match(r'(\d{4}-\d{2}-\d{2})-', f.name)
        if not m:
            continue
        try:
            giorni = (d0 - date.fromisoformat(m.group(1))).days
        except Exception:
            continue
        if giorni <= 0 or giorni > CROSS_GIORNI:
            continue
        testo = f.read_text()
        # una gia' scartata non deve bloccare la nuova
        if re.search(r'^pubblicato:\s*false', testo, re.M):
            continue
        mt = re.search(r'^titolo:\s*"?(.*?)"?\s*$', testo, re.M)
        if not mt:
            continue
        altri = _soggetti(mt.group(1))
        unione = nuovi | altri
        if unione and len(nuovi & altri) / len(unione) >= CROSS_SOGLIA:
            return f.name
    return None


def _scopri_una_volta(data_iso, tentativo):
    """Un singolo giro di scoperta. Logga SEMPRE la dimensione della risposta:
    senza quel dato uno zero e' indiagnosticabile a posteriori (una ricerca
    che non ha trovato nulla e una chiamata fallita scrivono la stessa riga)."""
    txt = _claude_call(PROMPT_SCOPERTA.format(data=data_iso), timeout=600, web=True)
    print(f'[news] scoperta tentativo {tentativo}: risposta {len(txt or "")} caratteri',
          flush=True)
    try:
        items = _estrai_json(txt, array=True)
    except Exception as e:
        print(f'[news] scoperta tentativo {tentativo}: nessun JSON valido ({e})',
              flush=True)
        return []
    return [i for i in items if i.get('headline') and i.get('sources')]


def scopri(data_iso):
    """Scoperta notizie, con un secondo tentativo se il primo torna a mani vuote.

    La scoperta e' una singola chiamata non deterministica: a parita' di
    prompt un giro puo' rispondere con una lista vuota mentre notizie vere
    esistono (visto il 09 e 10/12/2026: il report diceva "scoperte 0" e la
    stessa chiamata rifatta a mano trovava i forfait di Tsitsipas e Fonseca).
    Uno zero senza ritentativo era indistinguibile da "non e' successo nulla".
    Il secondo giro non abbassa l'asta: verifica, gate e dedup restano quelli.
    """
    out = _scopri_una_volta(data_iso, 1)
    if not out:
        print('[news] zero candidate al primo giro: ritento una volta '
              '(la scoperta non e\' deterministica)', flush=True)
        out = _scopri_una_volta(data_iso, 2)
        if not out:
            print('[news] zero candidate anche al secondo giro: '
                  'con due giri a vuoto lo zero e\' credibile', flush=True)
    print(f'[news] scoperte {len(out)} notizie candidate', flush=True)
    return out


def verifica(item):
    txt = _claude_call(PROMPT_VERIFICA.format(item=json.dumps(item, ensure_ascii=False)),
                       timeout=600, web=True)
    try:
        v = _estrai_json(txt)
    except Exception as e:
        print(f'[news]   verifica fallita (no JSON): {e}', flush=True)
        return None
    return v


def scrivi(fatto, fonti, category, contesto=None):
    fonte_principale = fonti[0]['nome'] if fonti else 'le fonti ufficiali'
    ctx = json.dumps(contesto or [], ensure_ascii=False)
    txt = _claude_call(PROMPT_SCRITTURA.format(
        fatto=fatto, contesto=ctx, fonti=json.dumps(fonti, ensure_ascii=False),
        category=category, fonte_principale=fonte_principale), timeout=600)
    return _estrai_json(txt)


def gate(fatto, fonti, art, contesto=None):
    txt = _claude_call(PROMPT_GATE.format(
        fatto=fatto, contesto=json.dumps(contesto or [], ensure_ascii=False),
        fonti=json.dumps(fonti, ensure_ascii=False),
        titolo=art.get('titolo', ''), corpo=art.get('corpo_markdown', '')), timeout=300)
    try:
        return _estrai_json(txt)
    except Exception:
        return {'ok': False, 'problemi': ['gate: risposta non interpretabile']}


def salva(art, v, item, data_iso):
    now = _now_rome()
    titolo = normalizza(art['titolo'])
    sommario = normalizza(art.get('sommario', ''))
    corpo = normalizza(art['corpo_markdown'])
    cat = item.get('category', 'altro')
    if cat not in CATEGORIE:
        cat = 'altro'
    fonti = v.get('fonti_conferma', [])
    fonte_url = fonti[0]['url'] if fonti else (item.get('sources') or [''])[0]
    fonte_nome = normalizza(fonti[0]['nome']) if fonti else ''
    data_fatto = v.get('data_fatto') or item.get('date') or data_iso
    chiave = _chiave_notizia(cat, item.get('entities'), data_fatto)
    # Il taglio secco a 90 caratteri spezzava a meta' parola e lasciava un
    # trattino appeso: il 13/12 due URL finivano in "...magnus-norman-" e
    # "...finals-2026-di-". Taglio all'ultimo trattino utile e poi ripulisco.
    slug = f"{data_fatto}-{_slugify(titolo)}"
    if len(slug) > 90:
        slug = slug[:90].rsplit('-', 1)[0]
    slug = slug.strip('-')
    tag = [normalizza(t) for t in (art.get('tag') or [])]

    fm = [
        '---',
        f'titolo: "{titolo.replace(chr(34), chr(39))}"',
        f'sommario: "{sommario.replace(chr(34), chr(39))}"',
        f'data: "{data_fatto}"',
        'autore: "Redazione AnalisiTennis"',
        f'categoria: "{cat}"',
        f'chiave: "{chiave}"',
        f'fonte_nome: "{fonte_nome.replace(chr(34), chr(39))}"',
        f'fonte_url: "{fonte_url}"',
        'tag:',
    ]
    for t in tag:
        fm.append(f'  - "{t.replace(chr(34), chr(39))}"')
    fm += [
        # Edizione del mattino (cablato): sempre un orario mattiniero ~07:xx
        # con fuso esplicito, a prescindere da quando gira la pipeline.
        f'generato_il: "{now.replace(hour=7, minute=5 + sum(ord(c) for c in slug) % 30, second=0, microsecond=0).isoformat(timespec="minutes")}"',
        'pubblicato: true',
        '---',
        '',
        corpo,
    ]
    dest = NEWS_DIR / f'{slug}.md'
    dest.write_text('\n'.join(fm))
    return dest


def run(data_iso):
    if os.environ.get('ANALISITENNIS_NEWS', '1') == '0':
        print('[news] disattivata (ANALISITENNIS_NEWS=0)')
        return
    candidate = scopri(data_iso)
    pubblicate = 0
    scartate = []
    for item in candidate:
        hd = item.get('headline', '?')
        print(f'[news] verifico: {hd[:70]}', flush=True)
        data_ev = item.get('date') or data_iso
        chiave_prelim = _chiave_notizia(item.get('category', 'altro'),
                                        item.get('entities'), data_ev)
        if _gia_pubblicata(chiave_prelim):
            print('[news]   gia pubblicata (chiave), skip', flush=True)
            continue
        dup = _evento_gia_coperto(hd, data_ev)
        if dup:
            print(f'[news]   stesso evento gia coperto da {dup}, skip', flush=True)
            continue
        v = verifica(item)
        if not v or v.get('verdict') != 'CONFERMATA':
            print(f'[news]   NON confermata, scarto', flush=True)
            scartate.append({'headline': hd, 'motivo': (v or {}).get('note', 'non confermata')})
            continue
        fatto = v.get('fatto_verificato', '')
        fonti = v.get('fonti_conferma', [])
        contesto = v.get('contesto_verificato', []) or []
        if not fatto or not fonti:
            print('[news]   confermata ma senza fatto/fonti, scarto', flush=True)
            continue
        try:
            art = scrivi(fatto, fonti, item.get('category', 'altro'), contesto=contesto)
        except Exception as e:
            print(f'[news]   scrittura fallita: {e}', flush=True)
            continue
        g = gate(fatto, fonti, art, contesto=contesto)
        if not g.get('ok'):
            print(f'[news]   gate FALLITO: {g.get("problemi")}', flush=True)
            scartate.append({'headline': hd, 'motivo': 'gate: ' + '; '.join(g.get('problemi', []))})
            continue
        dest = salva(art, v, item, data_iso)
        pubblicate += 1
        print(f'[news]   PUBBLICATA -> {dest.name}', flush=True)
    print(f'[news] fatto: {pubblicate} pubblicate, {len(scartate)} scartate', flush=True)
    if scartate:
        (ROOT / 'backend' / f'news_scartate_{data_iso}.json').write_text(
            json.dumps(scartate, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    d = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    run(d)

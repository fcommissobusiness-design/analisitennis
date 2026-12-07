"""Recupera il palinsesto tennis del giorno da API Tennis."""
import os
import sys
import json
import requests
from datetime import date, datetime
from pathlib import Path

K = os.environ.get('API_TENNIS_KEY')
if not K:
    env_file = Path(__file__).parent / '.env'
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith('API_TENNIS_KEY='):
                K = line.split('=', 1)[1].strip()
                break
if not K:
    print('API_TENNIS_KEY mancante. Metti la chiave in backend/.env', file=sys.stderr)
    sys.exit(1)

BASE = 'https://api.api-tennis.com/tennis/'

# Correzioni del nome torneo: API Tennis a volte riporta una sede superata.
# WTA Finals 2026: l'API etichetta ancora l'evento "Finals - Riyadh" (sede del
# triennio 2024-2026 inizialmente previsto), ma l'edizione 2026 si gioca
# all'Indian Wells Tennis Garden (California, 8-15 novembre 2026, annuncio
# ufficiale WTA). Correggiamo alla fonte: cosi' articoli, cover, profili e
# classifiche usano la sede giusta. ATTENZIONE: i precedenti giocati a Riyadh
# nel 2024/2025 (dati H2H) restano corretti, qui cambiamo solo il nome
# dell'evento di questa stagione (match su chiave torneo + stagione).
TOURNAMENT_NAME_CORRECTIONS = {
    ('Finals - Riyadh', '2026'): 'Finals - Indian Wells',
}


def _correggi_nome_torneo(m):
    key = (m.get('tournament_name'), str(m.get('tournament_season') or ''))
    fix = TOURNAMENT_NAME_CORRECTIONS.get(key)
    if fix:
        m['tournament_name'] = fix
    return m


class ApiTennisError(RuntimeError):
    """L'API ha risposto HTTP 200 ma con un errore nel corpo.

    API Tennis non usa i codici HTTP per gli errori di account: quando la
    chiave e' scaduta o non pagata risponde 200 con
    {"error":"1","result":[{"msg":"Please make the payment...","cod":1006}]}.
    Senza questo controllo l'oggetto di errore finiva salvato come se fosse un
    match, la pipeline usciva con codice 0 e il guasto appariva come
    "nessuna novita'" (visto il 06-07/12/2026, cod 1006).
    """


def fetch(method, **params):
    params.update(method=method, APIkey=K)
    r = requests.get(BASE, params=params, timeout=30)
    r.raise_for_status()
    data = r.json()
    # L'API segnala l'errore con error != "0" e un result che contiene 'cod'.
    if isinstance(data, dict) and str(data.get('error', '0')) not in ('0', ''):
        res = data.get('result')
        det = res[0] if isinstance(res, list) and res and isinstance(res[0], dict) else {}
        raise ApiTennisError(
            f"API Tennis ha rifiutato la richiesta '{method}': "
            f"{det.get('msg') or data.get('error')} (cod {det.get('cod')})"
        )
    return data


def fetch_fixtures(d=None):
    d = d or date.today().isoformat()
    data = fetch('get_fixtures', date_start=d, date_stop=d)
    out = data.get('result', [])
    return [_correggi_nome_torneo(m) for m in out
            if '/' not in (m.get('event_first_player') or '')
            and '/' not in (m.get('event_second_player') or '')]


if __name__ == '__main__':
    d = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    out = Path(__file__).parent / f'fixtures_{d}.json'
    try:
        matches = fetch_fixtures(d)
    except ApiTennisError as e:
        # Niente scrittura: meglio nessun file (o quello vecchio) che un file
        # con dentro l'errore, che a valle passa per un palinsesto vuoto.
        print(f'[API-KO] {e}', file=sys.stderr)
        print('[API-KO] palinsesto NON aggiornato: controllare l\'abbonamento '
              'su api-tennis.com. Pronostici e classifiche restano ai dati '
              'precedenti.', file=sys.stderr)
        sys.exit(1)
    out.write_text(json.dumps(matches, indent=2, ensure_ascii=False))
    print(f'Salvati {len(matches)} match in {out}')

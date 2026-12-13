#!/bin/bash
# FASE B v2 - Pronostici del giorno, STREAMING DEPLOY per-match.
#
# Differenza vs v1:
#   - Loop per-match: ogni articolo che passa il gate 3 pilastri + web
#     factcheck va LIVE immediatamente (commit+push+IndexNow singolo).
#     Primo articolo online in ~10 min invece di ~2h.
#   - Gate aggregati (check_round_claims, check_title_bias, audit_covers,
#     vet_covers) girano a fine loop come "safety net" e, se correggono
#     qualcosa, generano UN commit di patch.
#   - Fallimento di un match NON blocca gli altri: il report finale dice
#     cosa e' live e cosa e' saltato (no-data, factcheck fallito, altro).
#   - Health check SEO+GEO finale su un campione degli articoli pushati.

set -uo pipefail

cd "$(dirname "$0")"

# Data dell'edizione. ANALISITENNIS_OGGI=YYYY-MM-DD la forza: serve quando si
# generano la sera prima gli articoli del giorno dopo. Stessa convenzione che
# generate_analysis.py usa gia' per la data di riferimento dell'analisi, cosi'
# palinsesto, selezione, log, sentinel e commit parlano tutti della stessa
# giornata. Senza env: data di sistema, comportamento invariato.
OGGI=${ANALISITENNIS_OGGI:-$(date +%F)}
BACKEND="$HOME/analisitennis/backend"
REPO="$HOME/analisitennis"
LOG_DIR="$BACKEND/logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/pronostici_${OGGI}.log"
SENTINEL="$LOG_DIR/.ran-pronostici-${OGGI}"

log() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }
log_section() { echo "" | tee -a "$LOG"; echo "=== $* ===" | tee -a "$LOG"; }

log_section "AVVIO Fase B v2 pronostici - $(date)"

# Idempotenza
if [ -f "$SENTINEL" ]; then
    log "Fase B gia' completata oggi ($OGGI). Esco con 0."
    exit 0
fi

# Lock
LOCK="$LOG_DIR/.lock-pronostici"
if ! mkdir "$LOCK" 2>/dev/null; then
    if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +360 2>/dev/null)" ]; then
        log "Lock pronostici orfano (>6h): rimuovo e procedo."
        rm -rf "$LOCK"; mkdir "$LOCK" 2>/dev/null
    else
        log "Fase B gia' in corso (lock presente). Esco con 0."
        exit 0
    fi
fi
trap 'rm -rf "$LOCK"' EXIT

# Rete
if ! curl -s --max-time 5 -o /dev/null -w "%{http_code}" "https://1.1.1.1/" 2>/dev/null | grep -q "^[23]"; then
    log "ERRORE: nessuna rete. Rilancia quando sei online."
    exit 75
fi

# Nessuna dipendenza esterna oltre Python3: niente jq.

# ============================================================
# SETUP (zero deploy): palinsesto + selezione + verifica round
# ============================================================
log_section "[SETUP 0] Fetch palinsesto (se manca)"
cd "$BACKEND"
if [ ! -f "fixtures_${OGGI}.json" ]; then
    # Con la pipe il codice d'uscita e' quello di tee: leggere PIPESTATUS,
    # altrimenti un'API giu' sembra una giornata senza partite.
    python3 fetch_fixtures.py "$OGGI" 2>&1 | tee -a "$LOG"
    if [ "${PIPESTATUS[0]}" -ne 0 ]; then
        log "!! API TENNIS KO: nessun palinsesto per $OGGI."
        log "!! Non e' una giornata vuota: senza fixtures non si possono"
        log "!! generare pronostici. Controllare l'abbonamento su api-tennis.com."
        exit 75
    fi
else
    log "Palinsesto gia' presente: fixtures_${OGGI}.json"
fi

log_section "[SETUP 1] Selezione match top"
python3 select_matches.py "fixtures_${OGGI}.json" 2>&1 | tee -a "$LOG"

log_section "[SETUP 2] Verifica round via web"
python3 verify_rounds.py "selected_${OGGI}.json" 2>&1 | tee -a "$LOG" || true

SELECTED="$BACKEND/selected_${OGGI}.json"
if [ ! -f "$SELECTED" ]; then
    log "ERRORE: selected_${OGGI}.json non esiste. Esco."
    exit 75
fi

N_MATCH=$(python3 -c "import json,sys; print(len(json.load(open(sys.argv[1]))))" "$SELECTED")
log "Match in pipeline: $N_MATCH"

# Contatori riepilogo
PUBBLICATI=()
SKIPPATI_FACTCHECK=()
SKIPPATI_NODATA=()
SKIPPATI_ALTRO=()
# Slug bocciati da un gate per-match. Il loro .md resta su disco, quindi vanno
# tolti a mano dallo stage prima del commit batch, che fa "git add" di cartella.
SCARTATI_SLUG=()

# ============================================================
# LOOP PER-MATCH: gate -> scrittura -> sanity -> deploy singolo
# ============================================================
log_section "[LOOP] Pipeline per-match ($N_MATCH match)"

cd "$BACKEND"
mkdir -p analyses

# Slate vuota: senza questo controllo "seq 0 -1" su macOS stampa "0" e "-1",
# il loop gira due volte a vuoto e il report chiude con due scarti fantasma.
if [ "$N_MATCH" -le 0 ]; then
    log "Nessun match in slate per oggi: niente da pubblicare, esco."
    exit 0
fi

# Itero ogni match (idx 0..N-1). Estrazione via python3 inline (no jq).
for i in $(seq 0 $((N_MATCH - 1))); do
    # Un singolo python3 scrive il file single e stampa i campi tab-separated
    LINE=$(python3 - "$SELECTED" "$i" <<'PY'
import json, sys
sel = json.load(open(sys.argv[1]))
i = int(sys.argv[2])
m = sel[i]
mid = str(m.get('event_key', ''))
p1 = str(m.get('event_first_player', ''))
p2 = str(m.get('event_second_player', ''))
tor = str(m.get('tournament_name', ''))
# Scrive il single file accanto a selected
import os
single = os.path.join(os.path.dirname(sys.argv[1]), f'selected_single_{mid}.json')
json.dump([m], open(single, 'w'), ensure_ascii=False)
print(f'{mid}\t{p1}\t{p2}\t{tor}\t{single}')
PY
)
    MID=$(echo "$LINE" | cut -f1)
    P1=$(echo "$LINE" | cut -f2)
    P2=$(echo "$LINE" | cut -f3)
    TORNEO=$(echo "$LINE" | cut -f4)
    SINGLE=$(echo "$LINE" | cut -f5)

    log_section "[$((i+1))/$N_MATCH] $P1 vs $P2 - $TORNEO (match $MID)"

    # 1. Generazione analisi (gate 3 pilastri + web factcheck)
    log "  [1] generate_analysis (gate + web factcheck)..."
    # L'output va nel log (streaming, per seguire il run) e in una copia usa-e-getta
    # da cui ricaviamo il motivo di un eventuale skip: e' l'unica fonte sempre
    # presente, vedi il blocco di classificazione piu' sotto.
    GEN_OUT=$(mktemp -t analisi_gen)
    python3 generate_analysis.py "$SINGLE" 2>&1 | tee -a "$LOG" > "$GEN_OUT" || true

    ANALYSIS_FILE="$BACKEND/analyses/analysis_${MID}.json"
    if [ ! -f "$ANALYSIS_FILE" ]; then
        # L'analisi non esiste = match skippato (no-data o factcheck fail).
        #
        # Il motivo si legge PRIMA dall'output del generatore, che c'e' sempre.
        # I file di report non bastano: generate_analysis.py li nomina dal file
        # di INPUT, e qui l'input e' un file per singolo match, quindi escono
        # come skipped_no_data_<ID_MATCH>.json mentre prima (fase unica, input
        # selected_<data>.json) uscivano col nome della data. Cercare solo il
        # nome con la data faceva finire OGNI skip in "motivo sconosciuto".
        # In piu', quando il fact-check fallisce tutti i tentativi, il report
        # non viene scritto affatto: resta solo il messaggio a video.
        if grep -q "\[NO-DATA\]" "$GEN_OUT" 2>/dev/null; then
            SKIP_REASON=NO_DATA
        elif grep -qE "Impossibile generare articolo privo di problemi|Fact-check: FAIL" "$GEN_OUT" 2>/dev/null; then
            SKIP_REASON=FACTCHECK
        else
            # Ripiego sui file di report, provando entrambi gli schemi di nome.
            SKIP_REASON=$(python3 - "$BACKEND" "$OGGI" "$MID" <<'PY'
import json, os, sys
bk, oggi, mid = sys.argv[1:4]
for kind, label in (('skipped_no_data', 'NO_DATA'), ('skipped_factcheck', 'FACTCHECK')):
    for suffisso in (mid, oggi):
        p = os.path.join(bk, f'{kind}_{suffisso}.json')
        if not os.path.exists(p):
            continue
        try:
            data = json.load(open(p))
        except Exception:
            continue
        if any(str(x.get('event_key', '')) == mid for x in data):
            print(label); sys.exit(0)
print('UNKNOWN')
PY
)
        fi
        case "$SKIP_REASON" in
            NO_DATA)   log "  SKIP no-data: API Tennis senza dati su $P1 o $P2"; SKIPPATI_NODATA+=("$P1 vs $P2") ;;
            FACTCHECK) log "  SKIP factcheck: web-factcheck fallito";             SKIPPATI_FACTCHECK+=("$P1 vs $P2") ;;
            *)         log "  SKIP motivo sconosciuto";                           SKIPPATI_ALTRO+=("$P1 vs $P2") ;;
        esac
        rm -f "$SINGLE" "$GEN_OUT"
        continue
    fi
    rm -f "$GEN_OUT"

    # 2. Scrittura articolo markdown + cover.
    #    Catturo lo stdout per leggere il path "Scritto: ..." emesso da write_article.
    log "  [2] write_article..."
    WA_OUT=$(python3 write_article.py "$SINGLE" "$BACKEND/analyses" 2>&1 | tee -a "$LOG")
    MD_FILE=$(echo "$WA_OUT" | grep -oE '/[^ ]*\.md' | tail -1)
    if [ -z "$MD_FILE" ] || [ ! -f "$MD_FILE" ]; then
        log "  ATTENZIONE: MD non trovato dall'output di write_article (sara' ripreso dal batch finale)"
        SKIPPATI_ALTRO+=("$P1 vs $P2 [md not found]")
        rm -f "$SINGLE"
        continue
    fi
    MD_NAME=$(basename "$MD_FILE")
    SLUG=$(basename "$MD_FILE" .md)
    log "  MD creato: $MD_NAME"

    # 4. Sanity check pre-commit sul singolo MD
    log "  [3] sanity check articolo..."
    python3 "$BACKEND/sanity_check.py" articles --files "$MD_FILE" 2>&1 | tee -a "$LOG"
    RC_SANITY=${PIPESTATUS[0]}
    if [ "$RC_SANITY" = "2" ]; then
        log "  SANITY FAIL: articolo NON pushato (resta locale, batch finale potra' correggerlo)"
        SKIPPATI_ALTRO+=("$P1 vs $P2 [sanity FAIL]")
        SCARTATI_SLUG+=("$SLUG")
        rm -f "$SINGLE"
        continue
    fi

    # 4-bis. GATE IMMAGINE per-match (dimensione + pertinenza) PRIMA di pubblicare.
    # Richiesto da Filippo (24/11): ogni cover va controllata PRIMA del push del
    # suo pronostico, non solo nel batch finale (altrimenti una cover sbagliata
    # va live e si corregge solo dopo). audit_covers (--only) normalizza la
    # dimensione web e rigenera le cover problematiche; vet_covers (--only)
    # controlla la pertinenza visiva (claude vision) e auto-corregge a cascata
    # (rigenera -> foto giocatore -> foto Wikidata -> campo pulito). Se dopo le
    # correzioni la cover resta NON pertinente, l'articolo NON viene pushato:
    # resta locale, lo riprende il batch finale o la revisione manuale.
    log "  [3-img] gate immagine cover (dimensione + pertinenza visiva)..."
    cd "$BACKEND"
    python3 "$BACKEND/audit_covers.py" --fix --only="$SLUG" 2>&1 | tee -a "$LOG" || true
    python3 "$BACKEND/vet_covers.py" --only="$SLUG" 2>&1 | tee -a "$LOG" || true
    IMG_VERDICT=$(python3 - "$BACKEND" "$SLUG" <<'PY'
import json, os, sys
bk, slug = sys.argv[1], sys.argv[2]
try:
    data = json.load(open(os.path.join(bk, 'cover_vet.json')))
except Exception:
    print('UNKNOWN'); sys.exit(0)
for d in data.get('details', []):
    if d.get('slug') == slug:
        print('OK' if d.get('ok') else 'NO'); sys.exit(0)
print('UNKNOWN')
PY
)
    if [ "$IMG_VERDICT" = "NO" ]; then
        log "  IMMAGINE NON PERTINENTE dopo auto-correzione: $P1 vs $P2 NON pushato (revisione manuale)"
        SKIPPATI_ALTRO+=("$P1 vs $P2 [cover non pertinente]")
        SCARTATI_SLUG+=("$SLUG")
        rm -f "$SINGLE"
        continue
    fi

    # 5. Commit + push singolo articolo (+ eventuali cover associate)
    cd "$REPO"
    git add "src/content/articoli/${MD_NAME}" 2>&1 | tee -a "$LOG" || true
    git add "public/covers/${SLUG}"* 2>&1 | tee -a "$LOG" || true

    if git diff --cached --quiet; then
        log "  nessuna novita' da pushare per questo match"
    else
        git commit -m "Pronostico $OGGI: $P1 vs $P2

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>" 2>&1 | tee -a "$LOG"

        push_tries=0
        pushed=0
        until git push origin main 2>&1 | tee -a "$LOG"; do
            push_tries=$(( push_tries + 1 ))
            if (( push_tries >= 5 )); then
                log "  push fallito 5 volte, commit resta locale"
                break
            fi
            log "  push fallito, riprovo tra 30s (tentativo $push_tries/5)"
            sleep 30
        done
        if git log origin/main -1 --format=%H 2>/dev/null | grep -q "$(git rev-parse HEAD)"; then
            pushed=1
            log "  PUBBLICATO: https://analisitennis.it/articoli/$SLUG"
            PUBBLICATI+=("$SLUG")
            # 6. IndexNow ping per questo URL
            python3 "$BACKEND/indexnow_ping.py" "$OGGI" 2>&1 | tee -a "$LOG" || true
        fi
    fi

    cd "$BACKEND"
    rm -f "$SINGLE"
done


# ============================================================
# BATCH FINALE: safety net gates (round claims, title bias, cover)
# ============================================================
log_section "[BATCH] Safety net: round claims + title bias + cover"

cd "$BACKEND"
python3 check_round_claims.py --date="${OGGI}" --fix 2>&1 | tee -a "$LOG" || true
python3 check_title_bias.py --date="${OGGI}" 2>&1 | tee -a "$LOG" || true
python3 audit_covers.py --fix --date="${OGGI}" 2>&1 | tee -a "$LOG" || true
python3 vet_covers.py --date="${OGGI}" 2>&1 | tee -a "$LOG" || true

# Se i gate batch hanno modificato qualcosa, UN commit di patch
cd "$REPO"
git add src/content/articoli public/covers 2>&1 | tee -a "$LOG" || true

# Gli articoli bocciati da un gate per-match restano su disco: senza questo
# passaggio il "git add" di cartella qui sopra li pubblicherebbe comunque, e il
# gate servirebbe solo a rimandare la pubblicazione di qualche minuto.
# E' successo davvero il 26/11: tre cover dichiarate NON pertinenti sono andate
# live col commit 5679ca5 e sono poi state corrette a mano (126a5b3, e009c81).
for s in ${SCARTATI_SLUG[@]+"${SCARTATI_SLUG[@]}"}; do
    git reset -q -- "src/content/articoli/${s}.md" 2>/dev/null || true
    git reset -q -- "public/covers/${s}".* 2>/dev/null || true
    log "[BATCH] tenuto fuori dal commit (bocciato dai gate): $s"
done

if git diff --cached --quiet; then
    log "Nessuna correzione batch necessaria."
else
    git commit -m "Pronostici $OGGI: correzioni batch (round/title/cover)

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>" 2>&1 | tee -a "$LOG"
    push_tries=0
    until git push origin main 2>&1 | tee -a "$LOG"; do
        push_tries=$(( push_tries + 1 ))
        if (( push_tries >= 5 )); then
            log "Push correzioni batch fallito, commit resta locale."
            break
        fi
        log "Push fallito, riprovo tra 30s (tentativo $push_tries/5)"
        sleep 30
    done
    python3 "$BACKEND/indexnow_ping.py" "$OGGI" 2>&1 | tee -a "$LOG" || true
fi


# ============================================================
# HEALTH CHECK FINALE (SEO + GEO + raggiungibilita' articoli)
# ============================================================
log_section "[HEALTH] Check live SEO + GEO + sample articoli"

SAMPLE=()
for slug in "${PUBBLICATI[@]:0:3}"; do
    SAMPLE+=("https://analisitennis.it/articoli/$slug")
done

if [ ${#SAMPLE[@]} -gt 0 ]; then
    python3 "$BACKEND/health_check.py" --wait 420 --commit "$(git -C "$REPO" rev-parse HEAD)" --sample "${SAMPLE[@]}" 2>&1 | tee -a "$LOG" || true
else
    python3 "$BACKEND/health_check.py" --wait 60 2>&1 | tee -a "$LOG" || true
fi


# ============================================================
# REPORT FINALE
# ============================================================
log_section "REPORT Fase B v2 - $(date)"
log "Match in pipeline: $N_MATCH"
log "Pubblicati: ${#PUBBLICATI[@]}"
log "Skippati factcheck: ${#SKIPPATI_FACTCHECK[@]}"
log "Skippati no-data: ${#SKIPPATI_NODATA[@]}"
log "Skippati altro: ${#SKIPPATI_ALTRO[@]}"

if [ ${#PUBBLICATI[@]} -gt 0 ]; then
    log ""
    log "PUBBLICATI:"
    for s in "${PUBBLICATI[@]}"; do log "  - $s"; done
fi
if [ ${#SKIPPATI_FACTCHECK[@]} -gt 0 ]; then
    log ""
    log "SKIPPATI (factcheck fallito):"
    for s in "${SKIPPATI_FACTCHECK[@]}"; do log "  - $s"; done
fi
if [ ${#SKIPPATI_NODATA[@]} -gt 0 ]; then
    log ""
    log "SKIPPATI (no-data API):"
    for s in "${SKIPPATI_NODATA[@]}"; do log "  - $s"; done
fi
if [ ${#SKIPPATI_ALTRO[@]} -gt 0 ]; then
    log ""
    log "SKIPPATI (altro):"
    for s in "${SKIPPATI_ALTRO[@]}"; do log "  - $s"; done
fi

log ""
log "Fase B completata."
# Sentinel SOLO se almeno un articolo e' stato pubblicato. Se 0 pubblicati
# (es. claude CLI non loggata, API giu', tutti i match skippati), NON si
# marca "fatto": cosi' un retry successivo puo' davvero rigenerare, invece
# di uscire subito vedendo il sentinel di un run fallito.
if [ ${#PUBBLICATI[@]} -gt 0 ]; then
    touch "$SENTINEL"
else
    log "Zero articoli pubblicati: sentinel NON creato (il retry potra' rigenerare)."
fi

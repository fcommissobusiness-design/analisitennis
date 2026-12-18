# Regole operative - AnalisiTennis.it

Vale per ogni agente che lavora qui: Claude, Codex, o chi arriva dopo.
Chi decide è Filippo.

Magazine di analisi tennis in italiano. Dal 23 ottobre 2026 il progetto è
**editoriale**, non un servizio di pronostici: è un cambio di rotta, non una
sfumatura, e si riflette su cosa vale la pena scrivere.

---

## 1. La cosa più importante: il cuore sono i profili e le guide

**Non i pronostici.** Lo ha deciso Filippo il 10 dicembre 2026 guardando i
numeri, e va letto prima di scegliere cosa scrivere.

I pronostici si consumano in un giorno e non si posizionano. I profili dei
giocatori e le guide restano, e sono quello su cui si costruisce autorità.

## 2. Come si esegue la pipeline

**Due fasi separate, in quest'ordine. Mai `./daily.sh`.**

```bash
cd ~/analisitennis/backend
./daily_evergreen.sh
./pronostici.sh
```

Il cron è spento di proposito: si lancia a mano.

Il deploy avviene con **Cloudflare Workers Builds**, non con GitHub Actions:
un push su `main` va live in 2-3 minuti. Controlla `version.txt` per sapere
cosa è davvero online.

## 3. Il tetto: non è un problema tecnico

Il sito non cresce perché **manca autorità**, non perché c'è un errore da
trovare. I sintomi:

- 28 giorni: 1 clic, posizione media intorno a 43.
- Circa 478 pagine "scansionate ma non indicizzate": Google le legge e le
  rifiuta. Non è una penalizzazione, è un giudizio di valore.
- **1 dominio che ci linka, 2.600 link, 1 solo anchor.** È questo il collo di
  bottiglia, e lo dice anche Bing come unica raccomandazione.
- Google ci tiene sui giocatori sconosciuti e ci butta fuori sui campioni:
  dove c'è concorrenza non reggiamo.

Quindi: **non spendere tempo a limare la tecnica**. Le cose che spostano sono
i link in ingresso e i contenuti che qualcuno abbia motivo di citare.

## 4. I dati: da dove arrivano e cosa è rotto

- **API Tennis non è pagata dal 6 dicembre 2026** (codice 1006). Blocca i
  pronostici e le classifiche oltre la posizione 300. **Serve Filippo**: è un
  abbonamento da rinnovare, non un bug.
- **Tennis Explorer è chiuso.** ATP si ferma a 150 posizioni, live-tennis e
  tennisabstract stanno dietro Cloudflare, ESPN arriva a 150. Il risultato è
  che circa 60 profili non hanno un ranking.
- La pipeline delle classifiche **importa** i dati, non li calcola: se la
  fonte tace, la colonna resta vuota.
- **Attenzione ai dati che non si muovono mai.** Una colonna diceva "stesso
  piazzamento" 299 volte su 300: non era stabilità, era un dato fermo. Se un
  valore non cambia mai, è rotto finché non dimostri il contrario.

## 5. Regole di contenuto

- **Mai l'anno nel nome di un file.** Il calendario diceva "2027" su tornei
  del 2026 e serviva l'archivio al posto della stagione in corso.
- **Niente retrodatazione** degli articoli.
- Le copertine hanno regole loro: niente primi piani, niente teste tagliate,
  pertinenza al soggetto, immagini recenti. Le fonti filtrate sono Openverse,
  non Commons.
- Le notizie si controllano per i doppioni su una finestra stretta: allargarla
  a sette giorni fa perdere un torneo intero.

## 6. Quando chiedere una revisione indipendente a Codex

```bash
codex review --uncommitted
codex review --commit <sha>
```

Qui serve soprattutto per il **modello statistico** e per tutto ciò che tocca
numeri pubblicati: probabilità, calibrazione, backtest, classifiche.

Il contesto: su 404 pronostici il modello ha preso il 65,1%, e la classifica
secca ci batte con il 67,1%. Un modello che perde contro il ranking non va
difeso, va corretto o dichiarato. Una seconda lettura indipendente su questo
vale più che sul codice del sito.

Massimo due giri di confronto. Se resta un disaccordo, decide Filippo.

## 7. Cosa non si fa senza chiedere

Pubblicare numeri o probabilità nuove, cambiare il modello, attivare il cron,
toccare abbonamenti e costi, scrivere agli iscritti.

## 8. Dove stanno le cose

| | |
|---|---|
| `backend/daily_evergreen.sh` | prima fase: profili e guide |
| `backend/pronostici.sh` | seconda fase: i pronostici |
| `backend/generate_profiles.py` | la fabbrica dei profili |
| `src/` | il sito Astro |
| `backend/analyses/` | le analisi prodotte |

Le credenziali e le chiavi API non entrano mai nel repository, nei commit o
nei log. Nemmeno l'indirizzo email di Filippo.

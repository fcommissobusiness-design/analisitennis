// Movimenti VERI di classifica, calcolati da noi confrontando l'istantanea di
// oggi con quella di circa una settimana fa (src/data/standings-history.json,
// scritto da backend/standings_history.py a ogni scaricamento).
//
// Perche' (11/12/2026). La tabella mostrava una colonna "Tend." col titolo
// "Variazione rispetto alla settimana scorsa" costruita sul campo `movement`
// della fonte: 299 righe su 300 dicevano "same". Una colonna che prometteva
// un'informazione e non ne dava nessuna. Nello stesso giorno Search Console
// metteva /classifica-atp e /classifica-wta fra le "scansionate, ma non
// indicizzate" e Bing le marcava "Excluded": due motori che leggono la stessa
// cosa, cioe' una copia della classifica ufficiale. I movimenti calcolati da
// noi sono l'unica parte della pagina che non sta gia' nella fonte.
import storico from '../data/standings-history.json';

// Stessa normalizzazione di standings_history.chiave in Python: accenti via,
// parentesi via, token ordinati. Serve perche' la fonte cambia la forma del
// nome fra uno scaricamento e l'altro (accenti, secondo cognome, ordine).
export function chiave(nome) {
  const senzaAccenti = String(nome || '')
    .normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();
  return senzaAccenti
    .replace(/\(.*?\)/g, ' ')
    .replace(/[^a-z ]/g, ' ')
    .split(/\s+/)
    .filter(t => t.length > 1)
    .sort()
    .join(' ');
}

const GIORNO = 24 * 60 * 60 * 1000;

/** Istantanea piu' vicina a 7 giorni prima, accettata solo fra 4 e 11 giorni. */
function riferimento(tour, dataOggi) {
  const voci = (storico && storico[tour]) || [];
  const oggi = new Date(`${String(dataOggi).slice(0, 10)}T12:00:00Z`).valueOf();
  if (!voci.length || isNaN(oggi)) return null;
  let scelta = null;
  for (const v of voci) {
    const t = new Date(`${v.data}T12:00:00Z`).valueOf();
    const giorni = (oggi - t) / GIORNO;
    if (giorni < 4 || giorni > 11) continue;
    const scarto = Math.abs(giorni - 7);
    if (!scelta || scarto < scelta.scarto) scelta = { ...v, giorni, scarto };
  }
  return scelta;
}

/**
 * @returns null se non c'e' un termine di paragone utilizzabile, altrimenti
 * { data, giorni, variazioni: Map(chiave -> delta), salgono: [], scendono: [] }
 * delta positivo = ha guadagnato posizioni.
 *
 * ⚠ Chi non si aggancia in entrambe le istantanee NON compare: i nomi che
 * cambiano forma fra due scaricamenti sarebbero falsi ingressi e false uscite.
 * Per lo stesso motivo qui non si dichiarano mai ne' ingressi ne' uscite.
 */
export function movimentiSettimana(tour, righeOggi, dataOggi) {
  const rif = riferimento(tour, dataOggi);
  if (!rif) return null;
  const prima = new Map();
  for (const [nome, posto] of Object.entries(rif.posizioni || {})) {
    const k = chiave(nome);
    if (k && !prima.has(k)) prima.set(k, posto);
  }
  const variazioni = new Map();
  const mossi = [];
  for (const r of righeOggi || []) {
    const k = chiave(r.player);
    if (!k || !prima.has(k)) continue;
    const delta = prima.get(k) - r.place;
    // Chiave = il nome ESATTO come compare nella classifica di oggi, cioe'
    // quello che la tabella stampa: chi legge la mappa non deve normalizzare
    // niente e non puo' sbagliare normalizzazione in modo diverso da qui.
    variazioni.set(r.player, delta);
    if (delta !== 0) mossi.push({ ...r, delta, prima: prima.get(k) });
  }
  if (!variazioni.size) return null;
  // Divisi per segno e non per posizione nella lista ordinata: con pochi
  // movimenti (una settimana senza tornei) prendere "i primi 5" e "gli ultimi
  // 5" della stessa lista farebbe comparire lo stesso giocatore in salita e
  // in discesa.
  const salgono = mossi.filter(r => r.delta > 0).sort((a, b) => b.delta - a.delta).slice(0, 5);
  const scendono = mossi.filter(r => r.delta < 0).sort((a, b) => a.delta - b.delta).slice(0, 5);
  if (!salgono.length && !scendono.length) return null;
  return {
    data: rif.data,
    giorni: Math.round(rif.giorni),
    confrontati: variazioni.size,
    variazioni,
    salgono,
    scendono,
  };
}

/**
 * ANDAMENTO DI UN SINGOLO GIOCATORE nelle nostre istantanee.
 *
 * Perche' (12/12/2026). Le 476 pagine "scansionate, ma non indicizzate" di
 * Search Console includono profili giocatore, e il 11/12 la stessa diagnosi
 * sulle due pagine di classifica aveva una causa leggibile: erano una copia
 * della fonte. Un profilo dice chi e' il giocatore, come gioca e che posizione
 * occupa oggi: tutte cose che stanno su Wikipedia e sui siti ufficiali. La
 * traiettoria ricostruita dalle NOSTRE rilevazioni quotidiane non sta da
 * nessuna altra parte in italiano, e cresce di valore ogni giorno che passa.
 *
 * ⚠ Due onesta' obbligatorie, perche' le istantanee hanno dei buchi (il
 * 27/11 e il 5-9/12 non sono state scaricate):
 *  1. la data di una rilevazione e' il giorno in cui NOI abbiamo visto quel
 *     numero, non il giorno in cui la classifica e' cambiata. Dopo un buco di
 *     sei giorni il cambio puo' essere avvenuto in qualsiasi punto del buco,
 *     quindi la pagina dice "rilevato il", mai "e' salito il".
 *  2. chi non si aggancia (nome in forma diversa, o entrata nella top-300 a
 *     meta' finestra) non produce un falso punto di partenza: la finestra si
 *     accorcia alla prima rilevazione in cui il giocatore c'e' davvero.
 *
 * @returns null quando non c'e' una finestra utilizzabile, altrimenti
 * { giorni, prima: {data, place}, delta, migliore, peggiore, rilevazioni }
 * delta positivo = posizioni guadagnate.
 */
export function andamentoGiocatore(tour, nome, posizioneOggi, dataOggi) {
  const voci = (storico && storico[tour]) || [];
  const k = chiave(nome);
  const oggi = new Date(`${String(dataOggi).slice(0, 10)}T12:00:00Z`).valueOf();
  if (!k || !voci.length || !posizioneOggi || isNaN(oggi)) return null;

  // Serie delle rilevazioni in cui questo giocatore c'e', dalla piu' vecchia.
  const serie = [];
  for (const v of voci) {
    const t = new Date(`${v.data}T12:00:00Z`).valueOf();
    const giorni = (oggi - t) / GIORNO;
    if (isNaN(t) || giorni < 0 || giorni > 60) continue;
    let posto = null;
    for (const [n, p] of Object.entries(v.posizioni || {})) {
      if (chiave(n) === k) { posto = p; break; }
    }
    if (posto) serie.push({ data: v.data, place: posto, giorni });
  }
  serie.sort((a, b) => b.giorni - a.giorni);
  if (!serie.length) return null;

  // La finestra deve valere la pena: almeno dieci giorni fra la prima
  // rilevazione e oggi. Sotto, un profilo nuovo mostrerebbe "andamento"
  // basato su due giorni, cioe' niente.
  const prima = serie[0];
  if (prima.giorni < 10) return null;

  // Oggi entra come ultimo punto: il numero in pagina e quello della serie
  // devono essere lo stesso, altrimenti il blocco contraddice il banner.
  const punti = [...serie.filter(s => s.giorni >= 1), { data: String(dataOggi).slice(0, 10), place: posizioneOggi, giorni: 0 }];

  // Solo i passaggi in cui il numero cambia: quattordici righe con lo stesso
  // valore non sono un andamento, sono impaginazione.
  const rilevazioni = punti.filter((p, i) => i === 0 || p.place !== punti[i - 1].place);
  const places = punti.map(p => p.place);
  return {
    giorni: Math.round(prima.giorni),
    prima: { data: prima.data, place: prima.place },
    delta: prima.place - posizioneOggi,
    migliore: Math.min(...places),
    peggiore: Math.max(...places),
    rilevazioni: rilevazioni.length > 1 ? rilevazioni : [],
  };
}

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

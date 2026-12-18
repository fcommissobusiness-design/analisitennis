import { getCollection } from 'astro:content';
import { isAnalisiMatch } from './articoli.js';

// Voci di categoria del menu e del piede, in ordine di presentazione.
// Etichetta breve per il menu, estesa per il piede.
export const CATEGORIE = [
  { slug: 'atp',        menu: 'ATP',        piede: 'Analisi ATP' },
  { slug: 'wta',        menu: 'WTA',        piede: 'Analisi WTA' },
  { slug: 'slam',       menu: 'Slam',       piede: 'Grande Slam' },
  { slug: 'masters',    menu: 'Masters',    piede: 'Masters 1000' },
  { slug: 'challenger', menu: 'Challenger', piede: 'Challenger Tour' },
  { slug: 'itf',        menu: 'ITF',        piede: 'Circuito ITF' },
];

// Il menu e il piede elencavano le categorie a mano, e la lista si era
// staccata dai dati in tutte e due le direzioni: offrivano "Slam", che ha
// ZERO analisi ed e' percio' noindex e fuori dal sitemap (vedi categoriaVuota
// in pages/categoria/[categoria].astro), e tacevano "ITF", che ne ha 44 ed e'
// indicizzabile. Risultato su ognuna delle 838 pagine: un link del menu e uno
// del piede portavano a una pagina che dice "Nessuna analisi pubblicata al
// momento in questa categoria", mentre una sezione viva non era raggiungibile
// dalla navigazione.
//
// Qui la lista si calcola dai contenuti, quindi non puo' piu' divergere: a
// gennaio, quando gli Australian Open produrranno le prime analisi slam, la
// voce ricompare da sola; se una categoria si svuota, sparisce da sola. Non
// va ricordata e non va disfatta.
//
// La promessa e' memoizzata a livello di modulo perche' Header e Footer sono
// su tutte le pagine: senza, sarebbero 1.676 scansioni della collection in un
// build che gia' dura minuti.
let _promessa;

export function categorieAttive() {
  if (!_promessa) {
    _promessa = (async () => {
      const articoli = await getCollection(
        'articoli',
        ({ data }) => data.pubblicato !== false && isAnalisiMatch(data),
      );
      const conAnalisi = new Set(
        articoli.map(a => (a.data.categoria || '').toLowerCase()),
      );
      return CATEGORIE.filter(c => conAnalisi.has(c.slug));
    })();
  }
  return _promessa;
}

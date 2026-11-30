// Filtri condivisi sulla collection "articoli".
//
// Un editoriale della Redazione (es. "La settimana nel tennis", "Benvenuti")
// non e' l'analisi di un match: porta giocatore1 "Redazione", giocatore2
// "Lettori" e torneo "Editoriale" solo per soddisfare lo schema della
// collection, e la sua categoria/superficie sono segnaposto senza significato.
//
// Resta pubblicato e raggiungibile da news, tag, RSS e sitemap, dove e' una
// notizia tra le altre. Va pero' tenuto fuori dalle viste che CONTANO o
// ELENCANO i match (home, /oggi, hub di categoria): li' falserebbe i conteggi
// e si presenterebbe al lettore come una partita, con tanto di etichetta
// "ATP - CEMENTO" sotto il titolo.
//
// Tenere la regola in un punto solo evita che le tre viste divergano, come
// e' gia' successo tra la home (che filtrava) e /oggi (che non filtrava).
export function isAnalisiMatch(data) {
  return data.giocatore1 !== 'Redazione' && data.torneo !== 'Editoriale';
}

// Sitemap-index: aggrega sitemap.xml (contenuti permanenti), sitemap-news.xml
// (articoli ultime 48h) e sitemap-images.xml (cover). Google raccomanda un
// indice quando si hanno piu' sitemap, cosi' basta aggiungere una sola URL in
// Search Console.
//
// DATE ONESTE ANCHE QUI (corretto l'11/12/2026).
// Fino al 10/12 il lastmod delle tre sitemap era `new Date()`, cioe' il
// momento del BUILD: a ogni deploy l'indice dichiarava che tutte e tre erano
// cambiate, anche quando il contenuto era identico. E' lo stesso difetto
// corretto il giorno prima dentro sitemap.xml (152 URL su 791 dichiaravano
// "modificata oggi"), un livello piu' su: e il lastmod dell'indice e' il
// primo segnale che Google legge per decidere se vale la pena riscaricare le
// sitemap figlie. Dichiararlo sempre nuovo lo rende rumore.
// In piu' era sbagliato di un giorno: toISOString() e' UTC, quindi un build
// fra mezzanotte e l'una (ora italiana) datava tutto al giorno prima. E'
// successo davvero col deploy di c5991fb (00:38 CET = 23:38 UTC del 10/12).
// Regola: il lastmod di una sitemap figlia e' la data piu' recente DAVVERO
// presente dentro di lei. Se non c'e' nulla di datato, si OMETTE.
import { getCollection } from 'astro:content';
import { isNoindexArticle } from '../lib/noindex.js';
import h2hData from '../data/h2h.json';
import standingsAtp from '../data/standings-atp.json';
import standingsWta from '../data/standings-wta.json';

export async function GET(context) {
  const site = context.site?.toString().replace(/\/$/, '') || 'https://analisitennis.it';

  const articoli = await getCollection('articoli', ({ data }) => data.pubblicato !== false && !isNoindexArticle(data));
  const news = await getCollection('news', ({ data }) => data.pubblicato !== false);
  const guide = await getCollection('guide', ({ data }) => data.pubblicato !== false);
  const record = await getCollection('record', ({ data }) => data.pubblicato !== false);
  const profiliGiocatori = await getCollection('giocatori-profilo', ({ data }) => data.pubblicato !== false);
  const profiliTornei = await getCollection('tornei-profilo', ({ data }) => data.pubblicato !== false);
  const torneiHub = await getCollection('tornei-hub', ({ data }) => data.pubblicato !== false);

  // Stesse funzioni di sitemap.xml.js: una data valida o null, mai il build.
  const soloData = (v) => {
    if (!v) return null;
    if (v instanceof Date) return isNaN(v) ? null : v.toISOString().slice(0, 10);
    const s = String(v).slice(0, 10);
    return /^\d{4}-\d{2}-\d{2}$/.test(s) ? s : null;
  };
  const piuRecente = (...date) => {
    const valide = date.map(soloData).filter(Boolean).sort();
    return valide.length ? valide[valide.length - 1] : null;
  };

  // sitemap.xml: la data piu' recente fra tutte le famiglie che contiene.
  const lastSitemap = piuRecente(
    ...articoli.map(a => a.data.data),
    ...news.map(n => n.data.generato_il || n.data.data),
    ...guide.map(g => g.data.aggiornato),
    ...record.map(r => r.data.aggiornato),
    ...profiliGiocatori.map(p => p.data.generato_il),
    ...profiliTornei.map(t => t.data.generato_il),
    ...torneiHub.map(h => h.data.generato_il),
    ...Object.values(h2hData).flatMap(v => (v?.precedenti || []).map(x => x.data)),
    standingsAtp.aggiornato_il,
    standingsWta.aggiornato_il,
  );

  // sitemap-news.xml: solo cio' che sta nella finestra 48h, come la sitemap
  // stessa. Se la finestra e' vuota (pipeline pronostici ferma) la sitemap non
  // ha contenuti datati e il lastmod va omesso, non inventato.
  const now = Date.now();
  const windowMs = 48 * 60 * 60 * 1000;
  const tempo = (x) => (x.data.generato_il ? new Date(x.data.generato_il) : new Date(x.data.data)).valueOf();
  const inFinestra = [...articoli, ...news]
    .map(x => ({ t: tempo(x) }))
    .filter(e => Number.isFinite(e.t) && now - e.t <= windowMs)
    .map(e => new Date(e.t).toISOString().slice(0, 10));
  const lastNews = piuRecente(...inFinestra);

  // sitemap-images.xml: la data piu' recente fra le pagine che hanno una cover.
  const lastImages = piuRecente(
    ...articoli.filter(a => a.data.cover_image).map(a => a.data.data),
    ...profiliTornei.filter(t => t.data.cover_image).map(t => t.data.generato_il),
    ...profiliGiocatori.filter(p => p.data.cover_image).map(p => p.data.generato_il),
  );

  const figlie = [
    { loc: `${site}/sitemap.xml`, lastmod: lastSitemap },
    { loc: `${site}/sitemap-news.xml`, lastmod: lastNews },
    { loc: `${site}/sitemap-images.xml`, lastmod: lastImages },
  ];

  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${figlie.map(s => `  <sitemap>
    <loc>${s.loc}</loc>${s.lastmod ? `
    <lastmod>${s.lastmod}</lastmod>` : ''}
  </sitemap>`).join('\n')}
</sitemapindex>`;

  return new Response(xml, { headers: { 'Content-Type': 'application/xml' } });
}

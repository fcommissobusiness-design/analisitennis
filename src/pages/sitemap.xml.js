import { getCollection } from 'astro:content';
import { isNoindexArticle } from '../lib/noindex.js';
import { isAnalisiMatch } from '../lib/articoli.js';
import h2hData from '../data/h2h.json';
import profilesEn from '../data/profiles-en.json';
import standingsAtp from '../data/standings-atp.json';
import standingsWta from '../data/standings-wta.json';

export async function GET(context) {
  // noindex esclusi dalla sitemap: Google non deve ricevere un segnale "indicizza"
  // (sitemap) in contraddizione col meta robots noindex sulla pagina. isNoindexArticle
  // copre sia il noindex di qualita' (frontmatter) sia la regola eta' 30gg (pronostici).
  const articoli = await getCollection('articoli', ({ data }) => data.pubblicato !== false && !isNoindexArticle(data));
  const profiliGiocatori = await getCollection('giocatori-profilo', ({ data }) => data.pubblicato !== false);
  const profiliTornei = await getCollection('tornei-profilo', ({ data }) => data.pubblicato !== false);
  const torneiHub = await getCollection('tornei-hub', ({ data }) => data.pubblicato !== false);
  const guide = await getCollection('guide', ({ data }) => data.pubblicato !== false);
  const news = await getCollection('news', ({ data }) => data.pubblicato !== false);
  const record = await getCollection('record', ({ data }) => data.pubblicato !== false);

  const site = context.site?.toString().replace(/\/$/, '') || 'https://analisitennis.it';

  // DATE ONESTE NEL SITEMAP.
  // Fino al 10/12/2026 intere famiglie di pagine dichiaravano lastmod = data
  // del build: 94 scontri diretti, 23 guide, le pagine inglesi e tutte le
  // statiche, comprese privacy e cookie, risultavano "modificate oggi" a ogni
  // deploy. Non e' un dettaglio: un sitemap che dice "tutto cambia ogni
  // giorno" non informa, e Google impara a non fidarsene e passa piu' di rado.
  // E' coerente col fatto che sitemap.xml non venisse riletto dal 6 novembre.
  // Stesso difetto gia' visto e corretto su PickForMe.
  // Regola: lastmod e' la data in cui la pagina e' cambiata DAVVERO. Se non la
  // sappiamo, si OMETTE (il campo e' facoltativo): meglio tacere che mentire.
  const soloData = (v) => {
    if (!v) return null;
    if (v instanceof Date) return isNaN(v) ? null : v.toISOString().slice(0, 10);
    const s = String(v).slice(0, 10);
    return /^\d{4}-\d{2}-\d{2}$/.test(s) ? s : null;
  };
  const piuRecente = (...date) => {
    const valide = date.filter(Boolean).map(soloData).filter(Boolean).sort();
    return valide.length ? valide[valide.length - 1] : null;
  };

  // Ultima data reale per famiglia di contenuti, per le pagine indice.
  const ultimoArticolo = piuRecente(...articoli.map(a => a.data.data));
  const ultimaNews = piuRecente(...news.map(n => n.data.generato_il || n.data.data));
  const ultimoProfilo = piuRecente(...profiliGiocatori.map(p => p.data.generato_il));
  const ultimoTorneo = piuRecente(...profiliTornei.map(t => t.data.generato_il),
                                  ...torneiHub.map(h => h.data.generato_il));
  const ultimaGuida = piuRecente(...guide.map(g => g.data.aggiornato));
  const ultimoRecord = piuRecente(...record.map(r => r.data.aggiornato));
  const dataAtp = soloData(standingsAtp.aggiornato_il);
  const dataWta = soloData(standingsWta.aggiornato_il);

  // Pagina statica -> data onesta, oppure null per ometterla.
  const dataStatica = (p) => {
    if (p === '' || p === '/oggi' || p === '/pronostici' || p === '/calendario') return ultimoArticolo;
    if (p === '/news') return ultimaNews;
    if (p.startsWith('/categoria/')) return ultimoArticolo;
    if (p === '/giocatori' || p === '/italiani') return ultimoProfilo;
    if (p === '/tornei') return ultimoTorneo;
    if (p === '/scontri-diretti') return piuRecente(
      ...Object.values(h2hData).flatMap(x => (x?.precedenti || []).map(y => y.data)));
    if (p === '/guide') return ultimaGuida;
    if (p === '/record') return ultimoRecord;
    if (p === '/classifica-atp') return dataAtp;
    if (p === '/classifica-wta') return dataWta;
    // chi-siamo, contatti, privacy, cookie, metodo, tag: non cambiano a ogni
    // deploy e non sappiamo quando sono cambiate davvero. Niente lastmod.
    return null;
  };

  // Scontri diretti: la pagina cambia quando i due si rincontrano, quindi la
  // data e' quella dell'ultimo precedente, non quella del build.
  const dataH2H = (coppia) => {
    const prec = h2hData[coppia]?.precedenti || [];
    return piuRecente(...prec.map(x => x.data));
  };

  // Una categoria entra nel sitemap solo se ha davvero degli articoli.
  // masters e slam erano vuote e venivano dichiarate lo stesso: due soft 404
  // annunciati a Google di proposito. La pagina resta raggiungibile, non la si
  // annuncia e basta. Stesso filtro della pagina categoria, editoriali esclusi.
  const tuttiArticoli = await getCollection(
    'articoli', ({ data }) => data.pubblicato !== false && isAnalisiMatch(data));
  const categoriePiene = ['atp', 'wta', 'slam', 'challenger', 'masters', 'itf']
    .filter(c => tuttiArticoli.some(a => (a.data.categoria || '').toLowerCase() === c))
    .map(c => `/categoria/${c}`);

  const statiche = [
    '', '/oggi', '/pronostici', '/calendario', '/chi-siamo', '/contatti', '/privacy', '/cookie',
    ...categoriePiene,
    '/giocatori', '/italiani', '/news', '/tornei', '/guide', '/record', '/scontri-diretti',
    // '/tag' tolto il 13/12/2026: l'hub e' passato noindex come le sue
    // figlie, e proporlo in sitemap direbbe a Google due cose opposte.
    '/metodo',
    '/classifica-atp', '/classifica-wta',
  ];

  const urls = [
    ...statiche.map(p => ({
      loc: `${site}${p}`,
      changefreq: p === '' ? 'daily' : 'weekly',
      priority: p === '' ? '1.0' : '0.6',
      lastmod: dataStatica(p),
    })),
    ...guide.map(g => ({
      loc: `${site}/guide/${g.slug}`,
      lastmod: soloData(g.data.aggiornato),
      changefreq: 'monthly',
      priority: '0.6',
    })),
    ...news.map(nw => ({
      loc: `${site}/news/${nw.slug}`,
      lastmod: soloData(nw.data.generato_il || nw.data.data),
      changefreq: 'daily',
      priority: '0.7',
    })),
    ...Object.keys(h2hData).map(coppia => ({
      loc: `${site}/scontri-diretti/${coppia}`,
      lastmod: dataH2H(coppia),
      changefreq: 'weekly',
      priority: '0.6',
    })),
    {
      loc: `${site}/en`,
      lastmod: null,
      changefreq: 'weekly',
      priority: '0.6',
    },
    ...Object.keys(profilesEn).map(slug => ({
      loc: `${site}/en/players/${slug}`,
      lastmod: null,
      changefreq: 'weekly',
      priority: '0.7',
    })),
    ...profiliGiocatori.map(p => ({
      loc: `${site}/giocatori/${p.data.slug_profilo}`,
      lastmod: soloData(p.data.generato_il),
      changefreq: 'weekly',
      priority: '0.7',
    })),
    ...profiliTornei.map(t => ({
      loc: `${site}/tornei/${t.data.slug_profilo}`,
      lastmod: soloData(t.data.generato_il),
      changefreq: 'weekly',
      priority: '0.7',
    })),
    // Hub pluriennali (es. /tornei/wimbledon): pagine evergreen di alto
    // valore SEO, trattate come pilastri editoriali del canale "Tornei".
    ...torneiHub.map(h => ({
      loc: `${site}/tornei/${h.data.slug_profilo}`,
      lastmod: soloData(h.data.generato_il),
      changefreq: 'monthly',
      priority: '0.8',
    })),
    // Record e primati (/record/*): pagine pilastro evergreen, ad alto
    // valore GEO (query "chi ha vinto piu' Slam", "piu' giovane n.1"...).
    ...record.map(r => ({
      loc: `${site}/record/${r.slug}`,
      lastmod: soloData(r.data.aggiornato),
      changefreq: 'monthly',
      priority: '0.8',
    })),
    ...articoli.map(a => ({
      loc: `${site}/articoli/${a.slug}`,
      lastmod: new Date(a.data.data).toISOString().split('T')[0],
      changefreq: 'weekly',
      priority: '0.8',
    })),
  ];

  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map(u => `  <url>
    <loc>${u.loc}</loc>${u.lastmod ? `
    <lastmod>${u.lastmod}</lastmod>` : ''}
    <changefreq>${u.changefreq}</changefreq>
    <priority>${u.priority}</priority>
  </url>`).join('\n')}
</urlset>`;

  return new Response(xml, { headers: { 'Content-Type': 'application/xml' } });
}

// Rehype plugin: linka automaticamente la PRIMA menzione nel corpo di una
// pagina ai relativi hub. Giocatori (nome completo) -> /giocatori/<slug>,
// tornei (citta' italiana) -> /tornei/<slug>. Gira solo a build time.
//
// Scopo SEO: distribuire link-equity interna verso le pagine profilo, che
// sono il motore delle impression. Linka la PRIMA occorrenza di ogni entita'
// (una sola volta per pagina) per non appesantire ne' diluire.
//
// ⚠ 11/12/2026, perche' le collezioni sono cambiate. Prima il plugin girava
// SOLO su src/content/articoli/, cioe' sui pronostici, "per evitare i
// self-link" nei profili. Due conseguenze misurate: i profili (520 pagine, il
// 76% delle impression del sito) non passavano un solo link contestuale, e
// l'unica sorgente di link in-prosa verso di loro erano i pronostici, che
// diventano noindex dopo 14 giorni. Misurati 375 link possibili fra profili,
// verso 170 profili diversi. Ora gira su tutte le collezioni editoriali e il
// self-link si evita togliendo l'URL della pagina stessa dai bersagli, che e'
// la soluzione giusta al problema che aveva fatto escluderle.
//
// Nessuna dipendenza esterna: cammino manuale sull'albero HAST.
import fs from 'node:fs';
import path from 'node:path';

const SKIP_TAGS = new Set(['a', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'code', 'pre']);

function parseFrontmatter(txt) {
  const m = txt.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  return m ? m[1] : '';
}
function field(fm, name) {
  const m = fm.match(new RegExp(`^${name}:\\s*["']?(.+?)["']?\\s*$`, 'm'));
  return m ? m[1].trim() : '';
}

// Carica le entita' linkabili dai profili esistenti (= link che risolvono,
// niente 404). Cache globale per l'intera build.
function loadEntities() {
  const root = path.resolve('src/content');
  const entries = [];

  const pdir = path.join(root, 'giocatori-profilo');
  if (fs.existsSync(pdir)) {
    for (const f of fs.readdirSync(pdir)) {
      if (!f.endsWith('.md')) continue;
      const fm = parseFrontmatter(fs.readFileSync(path.join(pdir, f), 'utf8'));
      if (/^pubblicato:\s*false/m.test(fm)) continue;
      const nome = field(fm, 'nome');
      const slug = field(fm, 'slug_profilo');
      // Richiede nome completo (con spazio): evita match su parola singola.
      if (nome && slug && nome.includes(' ')) {
        entries.push({ text: nome, url: `/giocatori/${slug}`, tipo: 'giocatore' });
      }
    }
  }

  const tdir = path.join(root, 'tornei-profilo');
  const cityBest = new Map(); // citta' -> {anno, slug}: tiene l'anno piu' recente
  if (fs.existsSync(tdir)) {
    for (const f of fs.readdirSync(tdir)) {
      if (!f.endsWith('.md')) continue;
      const fm = parseFrontmatter(fs.readFileSync(path.join(tdir, f), 'utf8'));
      if (/^pubblicato:\s*false/m.test(fm)) continue;
      const citta = field(fm, 'citta');
      const slug = field(fm, 'slug_profilo');
      const anno = parseInt(field(fm, 'anno') || '0', 10);
      if (citta && slug) {
        const prev = cityBest.get(citta);
        if (!prev || anno > prev.anno) cityBest.set(citta, { anno, slug });
      }
    }
  }
  for (const [citta, v] of cityBest) entries.push({ text: citta, url: `/tornei/${v.slug}`, tipo: 'citta' });

  // Match piu' lunghi prima: "Linda Fruhvirtova" prima di qualunque sottostringa.
  entries.sort((a, b) => b.text.length - a.text.length);
  return entries;
}

let ENTITIES = null;
let NOME_TO_SLUG = null; // nome completo giocatore -> slug_profilo reale
let NAME_MAP = null;     // nome abbreviato API -> nome completo

function loadNameToSlug() {
  const root = path.resolve('src/content');
  const map = new Map();
  const pdir = path.join(root, 'giocatori-profilo');
  if (fs.existsSync(pdir)) {
    for (const f of fs.readdirSync(pdir)) {
      if (!f.endsWith('.md')) continue;
      const fm = parseFrontmatter(fs.readFileSync(path.join(pdir, f), 'utf8'));
      if (/^pubblicato:\s*false/m.test(fm)) continue;
      const nome = field(fm, 'nome');
      const slug = field(fm, 'slug_profilo');
      if (nome && slug) map.set(nome, slug);
    }
  }
  return map;
}
function loadNameMap() {
  try { return JSON.parse(fs.readFileSync(path.resolve('src/data/name-map.json'), 'utf8')); }
  catch { return {}; }
}

// Target extra per QUESTO articolo: i due protagonisti linkati per cognome,
// risolti dal frontmatter. Zero ambiguita' (sappiamo di chi parla il pezzo),
// quindi e' sicuro linkare anche cognomi che altrove sarebbero parole comuni.
function perFileTargets(srcPath) {
  const fm = parseFrontmatter(fs.readFileSync(srcPath, 'utf8'));
  const out = [];
  for (const key of ['giocatore1', 'giocatore2']) {
    const raw = field(fm, key);
    if (!raw || raw === 'Redazione' || raw === 'Lettori') continue;
    const display = NAME_MAP[raw] || raw;
    const slug = NOME_TO_SLUG.get(display);
    if (!slug) continue;
    const parts = display.split(/\s+/);
    if (parts.length >= 2) {
      out.push({ text: parts.slice(1).join(' '), url: `/giocatori/${slug}` });
    }
  }
  return out;
}

// Una RegExp per ogni testo da cercare, compilata una sola volta per build.
// Prima veniva costruita dentro il ciclo: 521 nomi x ogni nodo di testo x ogni
// chiamata ricorsiva. Con il plugin su soli pronostici si notava appena; esteso
// a tutte le collezioni (tre volte i file) il build ci restava dentro.
const RE_CACHE = new Map();
function regexDi(testo) {
  let re = RE_CACHE.get(testo);
  if (!re) {
    const esc = testo.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    re = new RegExp(`(^|[^\\p{L}\\p{N}])(${esc})(?![\\p{L}\\p{N}])`, 'u');
    RE_CACHE.set(testo, re);
  }
  return re;
}

// Cio' che NON va linkato in questa pagina, perche' e' la pagina stessa.
// Era il motivo per cui profili e guide erano esclusi in blocco: un profilo che
// nomina se stesso avrebbe un link a se stesso. Si risolve togliendo il proprio
// URL (e, per le pagine torneo, anche la propria citta': altrimenti la pagina
// di Lima 2026 linkerebbe "Lima" verso un'altra edizione di Lima).
function selfTargets(srcPath) {
  const urls = new Set();
  const testi = new Set();
  let fm = '';
  try { fm = parseFrontmatter(fs.readFileSync(srcPath, 'utf8')); } catch { return { urls, testi }; }
  const slug = field(fm, 'slug_profilo');
  const nome = field(fm, 'nome');
  if (srcPath.includes('/content/giocatori-profilo/')) {
    if (slug) urls.add(`/giocatori/${slug}`);
    if (nome) testi.add(nome);
  } else if (srcPath.includes('/content/tornei-profilo/') || srcPath.includes('/content/tornei-hub/')) {
    if (slug) urls.add(`/tornei/${slug}`);
    const citta = field(fm, 'citta');
    if (citta) testi.add(citta);
  }
  return { urls, testi };
}

export default function rehypeAutolink() {
  return (tree, file) => {
    const p = ((file && (file.path || (file.history && file.history[0]))) || '').replace(/\\/g, '/');
    const COLLEZIONI = [
      '/content/articoli/', '/content/giocatori-profilo/', '/content/guide/',
      '/content/record/', '/content/tornei-profilo/', '/content/tornei-hub/',
      '/content/news/',
    ];
    if (!COLLEZIONI.some(c => p.includes(c))) return;

    if (!ENTITIES) ENTITIES = loadEntities();
    if (!NOME_TO_SLUG) NOME_TO_SLUG = loadNameToSlug();
    if (!NAME_MAP) NAME_MAP = loadNameMap();
    if (!ENTITIES.length) return;

    // Lista di questo articolo: entita' globali + cognomi dei 2 protagonisti.
    // Match piu' lunghi prima (full name batte cognome).
    // Solo i pronostici hanno giocatore1/giocatore2 nel frontmatter, cioe' due
    // protagonisti noti: solo li' e' sicuro linkare anche il cognome secco.
    const eUnPronostico = p.includes('/content/articoli/');
    const perFile = eUnPronostico ? perFileTargets(p) : [];
    const mio = selfTargets(p);
    // Le CITTA' si linkano solo nei pronostici. In un pronostico "Roma" e'
    // sempre il torneo; in un profilo e' spesso il luogo di nascita, e un
    // link da "nato a Roma" alla pagina del torneo di Roma e' un link
    // sbagliato, non un link in piu'. I nomi di persona non hanno questa
    // ambiguita': si linkano in tutte le collezioni.
    const targets = [...ENTITIES, ...perFile]
      .filter(t => eUnPronostico || t.tipo !== 'citta')
      .filter(t => !mio.urls.has(t.url) && !mio.testi.has(t.text))
      .sort((a, b) => b.text.length - a.text.length);

    const used = new Set(); // una sola occorrenza per URL, per pagina

    function linkText(value) {
      // Trova il match piu' a sinistra tra tutte le entita' non ancora usate.
      let best = null;
      for (const ent of targets) {
        if (used.has(ent.url)) continue;
        const m = regexDi(ent.text).exec(value);
        if (m) {
          const at = m.index + m[1].length;
          if (!best || at < best.at) best = { at, len: ent.text.length, url: ent.url };
        }
      }
      if (!best) return null;
      used.add(best.url);
      const before = value.slice(0, best.at);
      const matched = value.slice(best.at, best.at + best.len);
      const after = value.slice(best.at + best.len);
      const nodes = [];
      if (before) nodes.push({ type: 'text', value: before });
      nodes.push({
        type: 'element',
        tagName: 'a',
        properties: { href: best.url, class: 'auto-link' },
        children: [{ type: 'text', value: matched }],
      });
      const rest = linkText(after);
      if (rest) nodes.push(...rest);
      else if (after) nodes.push({ type: 'text', value: after });
      return nodes;
    }

    function walk(node, insideSkip) {
      if (!node.children) return;
      for (let i = 0; i < node.children.length; i++) {
        const child = node.children[i];
        if (child.type === 'element') {
          walk(child, insideSkip || SKIP_TAGS.has(child.tagName));
        } else if (child.type === 'text' && !insideSkip) {
          const replaced = linkText(child.value);
          if (replaced) {
            node.children.splice(i, 1, ...replaced);
            i += replaced.length - 1;
          }
        }
      }
    }

    walk(tree, false);
  };
}

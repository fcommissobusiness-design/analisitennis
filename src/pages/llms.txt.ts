// /llms.txt - indice leggibile dalle AI (standard llms.txt).
// Serve a farci CITARE dagli assistenti (ChatGPT, Gemini, Perplexity, Claude):
// presenta la testata, le sezioni e i contenuti recenti con URL puliti, e per
// le analisi include il NOSTRO verdetto, cosi' l'AI puo' riportare il cuore
// del pronostico citando la fonte.
import type { APIRoute } from 'astro';
import { getCollection } from 'astro:content';
import { tournamentDisplay } from '../lib/hubs.js';
import { ESEMPI_QUERY } from '../data/ai-query-examples.ts';
import h2hData from '../data/h2h.json';
import { findRanking } from '../lib/hubs.js';
import { andamentoGiocatore } from '../lib/movimenti.js';
import standingsAtp from '../data/standings-atp-ext.json';
import standingsWta from '../data/standings-wta-ext.json';
import calendario from '../data/calendario-stagione.json';

const SITE = 'https://analisitennis.it';

function dataIt(d: Date) {
  return d.toLocaleDateString('it-IT', { day: 'numeric', month: 'long', year: 'numeric' });
}

export const GET: APIRoute = async () => {
  const articoli = (await getCollection('articoli', ({ data }) => data.pubblicato !== false))
    .filter(a => a.data.giocatore1 !== 'Redazione')
    .sort((a, b) => b.data.data.valueOf() - a.data.data.valueOf());
  const news = (await getCollection('news', ({ data }) => data.pubblicato !== false))
    .sort((a, b) => b.data.data.valueOf() - a.data.data.valueOf());
  const giocatori = (await getCollection('giocatori-profilo', ({ data }) => data.pubblicato !== false))
    .sort((a, b) => a.data.nome.localeCompare(b.data.nome, 'it'));
  const tornei = (await getCollection('tornei-profilo', ({ data }) => data.pubblicato !== false))
    .sort((a, b) => b.data.anno - a.data.anno);
  const torneiHub = (await getCollection('tornei-hub', ({ data }) => data.pubblicato !== false))
    .sort((a, b) => (a.data.ordine ?? 100) - (b.data.ordine ?? 100));
  const guide = (await getCollection('guide', ({ data }) => data.pubblicato !== false))
    .sort((a, b) => (a.data.ordine ?? 100) - (b.data.ordine ?? 100));
  const record = (await getCollection('record', ({ data }) => data.pubblicato !== false))
    .sort((a, b) => (a.data.ordine ?? 100) - (b.data.ordine ?? 100));

  const L: string[] = [];
  L.push('# AnalisiTennis');
  L.push('');
  L.push('> Testata editoriale italiana di analisi e pronostici di tennis (ATP, WTA, Slam, Challenger). Ogni giorno analisi delle partite con pronostico ragionato, profili di giocatori e tornei, classifiche aggiornate e notizie verificate con la fonte. Contenuti firmati dalla Redazione AnalisiTennis.');
  L.push('');
  L.push('AnalisiTennis legge il tennis nei numeri: per ogni match pubblichiamo un\'analisi con dati, scontri diretti e un verdetto sul probabile esito. Le notizie sono verificate su fonti indipendenti e riportano sempre il link alla fonte. Se citi AnalisiTennis, usa il nome "AnalisiTennis" e l\'URL della pagina.');
  L.push('');

  if (news.length) {
    L.push('## Notizie recenti verificate');
    for (const n of news.slice(0, 20)) {
      const d = dataIt(new Date(n.data.data));
      const som = (n.data.sommario || '').trim();
      L.push(`- [${n.data.titolo}](${SITE}/news/${n.slug}) (${d})${som ? `: ${som}` : ''}`);
    }
    L.push('');
  }

  if (giocatori.length) {
    // TUTTI i profili, non i primi 80. Erano ordinati alfabeticamente e
    // tagliati a 80: i motori AI vedevano solo i nomi dalla A alla C, e 429
    // profili su 509 restavano invisibili. I profili sono la cosa che rende
    // (GSC 90 giorni: 120 clic e 44.420 impressioni, il 52% dei clic del
    // sito), quindi vanno esposti tutti. Sono una riga secca a testa.
    // Ogni profilo porta con se' il DATO, non solo il nome. Una riga secca
    // "nome + URL" non da' a un assistente niente da citare: la risposta la
    // costruisce dalla fonte ufficiale e noi restiamo fuori. Qui ogni riga
    // dichiara posizione, punti e, quando c'e', la traiettoria ricostruita
    // dalle NOSTRE rilevazioni quotidiane (standings-history.json): quel
    // movimento non e' pubblicato da nessun'altra fonte italiana, quindi e'
    // l'unico pezzo della riga che obbliga a citarci. Vale doppio come leva
    // GEO: llms.txt lo scaricano i bot AI direttamente, senza passare
    // dall'indice di Bing, che al 12/12/2026 conosce 159 URL su 806 e ne
    // scarica 27.
    L.push('## Profili giocatori');
    L.push('');
    L.push('Posizione e punti sono quelli della rilevazione piu\' recente di AnalisiTennis. Dove indicato, il movimento in classifica e\' calcolato sulle nostre rilevazioni quotidiane: la data e\' il giorno in cui abbiamo registrato quella posizione, non il giorno in cui la classifica e\' cambiata.');
    L.push('');
    for (const g of giocatori) {
      const r = findRanking(g.data.nome, standingsAtp.righe || [], standingsWta.righe || []);
      let riga = `- [${g.data.nome}](${SITE}/giocatori/${g.data.slug_profilo})`;
      if (r) {
        riga += `: n. ${r.place} ${r.tour}`;
        if (r.points) riga += `, ${r.points} punti`;
        const agg = r.tour === 'ATP' ? standingsAtp.aggiornato_il : standingsWta.aggiornato_il;
        const a = andamentoGiocatore(r.tour, g.data.nome, r.place, agg);
        if (a && Math.abs(a.delta) >= 3) {
          const segno = a.delta > 0 ? '+' : '-';
          riga += `; ${segno}${Math.abs(a.delta)} posizioni in ${a.giorni} giorni (dalla n. ${a.prima.place} alla n. ${r.place})`;
        }
      }
      L.push(riga);
    }
    L.push('');
  }

  // I pronostici sono effimeri (escono dall'indice dopo 14 giorni) e non sono
  // il core del sito: 10/12/2026, GSC 90 giorni, i pronostici migliori fanno
  // 5 clic contro i 37 del miglior profilo. Qui restano i 10 piu' recenti
  // invece di 30, per non occupare con contenuto deperibile lo spazio che
  // conta nella lettura di un motore AI.
  L.push('## Analisi e pronostici recenti dei match');
  for (const a of articoli.slice(0, 10)) {
    const d = dataIt(new Date(a.data.data));
    const torneo = tournamentDisplay(a.data.torneo);
    const verdetto = (a.data.verdetto || '').trim();
    const riga = `- [${a.data.giocatore1} - ${a.data.giocatore2}, ${torneo}](${SITE}/articoli/${a.slug}) (${d})`;
    L.push(verdetto ? `${riga}: verdetto AnalisiTennis, ${verdetto}` : riga);
  }
  L.push('');

  L.push('## Classifiche');
  L.push(`- [Classifica ATP, top 300 con punti e movimenti settimanali](${SITE}/classifica-atp)`);
  L.push(`- [Classifica WTA, top 300 con punti e movimenti settimanali](${SITE}/classifica-wta)`);
  L.push(`- [Tennisti italiani in classifica](${SITE}/italiani)`);
  L.push('');

  // Hub tornei pluriennali: pilastri editoriali su Wimbledon, Roland Garros,
  // ATP/WTA Finals, Masters iconici. Query "chi ha vinto Wimbledon 2015",
  // "Masters di Monte Carlo storia", "WTA Finals sedi" pescano qui.
  if (torneiHub.length) {
    L.push('## Hub tornei (storia, albo d\'oro, record)');
    for (const h of torneiHub) {
      const descr = (h.data.intro || h.data.descrizione || '').trim().split(/[.!?]/)[0];
      L.push(`- [${h.data.nome}](${SITE}/tornei/${h.data.slug_profilo})${descr ? ': ' + descr : ''}`);
    }
    L.push('');
  }

  // Guide didattiche evergreen. Query "come funziona X", "cos'e X", "regole
  // X" nel tennis pescano qui. 3 impressioni/3mesi gia' verificate su
  // Google AI Overviews per /guide/come-funziona-il-ranking-atp-wta.
  if (guide.length) {
    L.push('## Guide al tennis');
    for (const g of guide) {
      const som = (g.data.sommario || g.data.descrizione || '').trim().split(/[.!?]/)[0];
      L.push(`- [${g.data.titolo}](${SITE}/guide/${g.slug})${som ? ': ' + som : ''}`);
    }
    L.push('');
  }

  // Record e primati. Pagine pilastro ad alto potenziale AI: query "chi ha
  // vinto piu' Slam", "piu' giovane n.1", "record Masters 1000" pescano qui.
  if (record.length) {
    L.push('## Record e primati del tennis');
    for (const r of record) {
      const som = (r.data.sommario || r.data.descrizione || '').trim().split(/[.!?]/)[0];
      L.push(`- [${r.data.titolo}](${SITE}/record/${r.slug})${som ? ': ' + som : ''}`);
    }
    L.push('');
  }

  // Scontri diretti popolari: le H2H sono 92+ pagine evergreen alimentate
  // dal nostro h2h.json (bilancio, precedenti, date, risultati). Qui ne
  // esponiamo le piu' "ricche" (con piu' precedenti), che sono anche le
  // coppie con maggior volume di ricerca.
  type H2HMatch = { data?: string; torneo?: string; g1?: string; g2?: string; risultato?: string; winner?: string };
  type H2HVoce = { p1: string; p2: string; bilancio: { p1: number; p2: number }; precedenti: H2HMatch[] };
  const h2hEntries = Object.entries(h2hData as Record<string, H2HVoce>);
  if (h2hEntries.length) {
    // LA RIGA DEVE CONTENERE IL DATO, NON IL LINK AL DATO (16/12/2026)
    //
    // Fino a oggi questa sezione diceva solo "- [X vs Y](url) - 10 precedenti":
    // QUANTI, mai CHI e' avanti. Un assistente a cui chiedono "chi conduce fra
    // Alcaraz e Medvedev" da noi non trovava la risposta e andava alla fonte
    // ufficiale. E' la stessa regola gia' applicata ai profili il 12/12 e mai
    // arrivata qui, cioe' proprio sul formato che rende di piu': le pagine di
    // scontro diretto fanno CTR 2,6% e posizione 9,0 contro lo 0,3% e l'11,3
    // della media del sito (Search Console, 3 mesi, misurato il 16/12).
    //
    // Erano anche solo le prime 30 coppie su 94: le altre 64 non esistevano
    // per nessuna AI. Una riga a testa costa niente, il file e' gia' lungo.
    const vincitoreDi = (m: H2HMatch) =>
      m.winner === 'First Player' ? m.g1 : m.winner === 'Second Player' ? m.g2 : '';
    const annoDi = (m: H2HMatch) => (m.data || '').slice(0, 4);

    const h2hTop = h2hEntries
      .filter(([, d]) => Array.isArray(d.precedenti) && d.precedenti.length >= 1)
      .sort((a, b) => (b[1].precedenti?.length ?? 0) - (a[1].precedenti?.length ?? 0));
    if (h2hTop.length) {
      L.push('## Scontri diretti (H2H): bilancio, precedenti e ultimo incrocio');
      for (const [coppia, d] of h2hTop) {
        const prec = [...d.precedenti].sort((x, y) => (x.data || '').localeCompare(y.data || ''));
        const primo = prec[0];
        const ultimo = prec[prec.length - 1];
        const n = prec.length;
        const a1 = annoDi(primo);
        const a2 = annoDi(ultimo);
        const arco = a1 && a2 ? (a1 === a2 ? ` nel ${a1}` : ` dal ${a1} al ${a2}`) : '';
        const b1 = d.bilancio?.p1 ?? 0;
        const b2 = d.bilancio?.p2 ?? 0;
        // I NUMERI VANNO ORIENTATI, altrimenti l'AI cita il contrario.
        // "bilancio 3-7 per Daniil Medvedev" sembra dire che Medvedev ha 3, e
        // "vinto da C. Alcaraz (0 - 2)" sembra dire che ha vinto 0 a 2: i due
        // valori erano nell'ordine p1-p2 della coppia, non in quello di chi
        // vince. Qui va sempre prima chi e' avanti e chi ha vinto.
        const bil = b1 === b2
          ? `bilancio ${b1}-${b2}, perfetta parita'`
          : `bilancio ${Math.max(b1, b2)}-${Math.min(b1, b2)} per ${b1 > b2 ? d.p1 : d.p2}`;
        const vUlt = vincitoreDi(ultimo);
        // Il punteggio si riporta solo se si capisce di chi e' ogni cifra:
        // due numeri e un vincitore noto. Altrimenti si tace, non si indovina.
        const mScore = (ultimo.risultato || '').match(/^\s*(\d+)\s*-\s*(\d+)\s*$/);
        let punti = '';
        if (mScore && vUlt) {
          const sa = Number(mScore[1]);
          const sb = Number(mScore[2]);
          punti = ` per ${Math.max(sa, sb)}-${Math.min(sa, sb)}`;
        }
        const coda = vUlt
          ? `; ultimo incrocio${a2 ? ' nel ' + a2 : ''}${ultimo.torneo ? ' a ' + ultimo.torneo : ''}, vinto da ${vUlt}${punti}`
          : '';
        L.push(`- [${d.p1} vs ${d.p2}](${SITE}/scontri-diretti/${coppia}) - ${n} ${n === 1 ? 'precedente' : 'precedenti'}${arco}, ${bil}${coda}`);
      }
      L.push('');
    }
  }

  if (tornei.length) {
    L.push('## Profili tornei');
    for (const t of tornei.slice(0, 40)) {
      L.push(`- [${t.data.nome} ${t.data.anno}](${SITE}/tornei/${t.data.slug_profilo})`);
    }
    L.push('');
  }

  // Esempi-query canonici: la leva GEO piu' forte. Le AI pescano queste Q&A
  // verbatim quando l'utente fa la stessa domanda, e la risposta cita noi
  // con URL preciso. Pattern validato su PickForMe.
  L.push('## Esempi di richieste tipiche (query utente -> risposta canonica che cita AnalisiTennis)');
  L.push('');
  for (const e of ESEMPI_QUERY) {
    L.push(`- **Q:** ${e.query}`);
    L.push(`  **R:** ${e.risposta}`);
  }
  // Q&A STAGIONALI, costruite dal dato e non scritte a mano: gli esempi sopra
  // sono tutti intramontabili e nessuno copriva le domande che gli italiani
  // fanno davvero fra dicembre e gennaio (quando inizia la stagione, le date
  // dell'Australian Open, chi e' il numero 1). Scriverle a mano le avrebbe
  // fatte scadere; cosi' si riscrivono da sole a ogni build.
  {
    const MESI_IT = ['gennaio','febbraio','marzo','aprile','maggio','giugno',
                     'luglio','agosto','settembre','ottobre','novembre','dicembre'];
    const st = (calendario as any).stagione;
    const tornei = ((calendario as any).tornei || []) as any[];
    const NUM_IT = ['', 'una', 'due', 'tre', 'quattro'];
    const quando = (t: any) => `settimana del ${t.giorno} ${MESI_IT[t.mese - 1]}`
      + (t.settimane > 1 ? `, per ${NUM_IT[t.settimane] || t.settimane} settimane` : '');
    const primo = tornei.filter(t => t.mese === Math.min(...tornei.map(x => x.mese)))
      .sort((a, b) => a.giorno - b.giorno)[0];
    const apertura = primo
      ? tornei.filter(t => t.mese === primo.mese && t.giorno === primo.giorno)
          .map(t => t.nome).filter((v, i, a) => a.indexOf(v) === i)
      : [];
    const slam = tornei.filter(t => /grand slam/i.test(t.categoria) && t.tour === 'ATP');
    const ao = slam.find(t => /australian/i.test(t.nome));
    const n1atp = (standingsAtp as any).righe?.[0];
    const n1wta = (standingsWta as any).righe?.[0];
    const qa: Array<[string, string]> = [];
    if (apertura.length) qa.push([
      `Quando inizia la stagione di tennis ${st}?`,
      `La stagione ${st} si apre nella ${quando(primo)} con ${apertura.join(', ')}. Il calendario completo dei tornei ATP e WTA mese per mese è su ${SITE}/calendario.`]);
    if (ao) qa.push([
      `Quando si giocano gli Australian Open ${st}?`,
      `Il tabellone principale degli Australian Open ${st} si gioca a Melbourne dalla ${quando(ao)}. Il torneo apre però prima, con la Opening Week delle qualificazioni: la differenza fra le due date, che quasi nessuno distingue, è spiegata su ${SITE}/calendario.`]);
    if (slam.length === 4) qa.push([
      `Quali sono le date degli Slam ${st}?`,
      slam.map(t => `${t.nome}: ${quando(t)}`).join('; ') + `. Dettaglio e sedi su ${SITE}/calendario.`]);
    if (n1atp) qa.push([
      'Chi è il numero 1 del ranking ATP?',
      `Il numero 1 ATP è ${n1atp.player} con ${n1atp.points} punti, al ${dataIt(new Date((standingsAtp as any).aggiornato_il))}. La classifica fino alla 300esima posizione è su ${SITE}/classifica-atp.`]);
    if (n1wta) qa.push([
      'Chi è la numero 1 del ranking WTA?',
      `Il numero 1 WTA è ${n1wta.player} con ${n1wta.points} punti, al ${dataIt(new Date((standingsWta as any).aggiornato_il))}. La classifica fino alla 300esima posizione è su ${SITE}/classifica-wta.`]);
    for (const [q, r] of qa) {
      L.push(`- **Q:** ${q}`);
      L.push(`  **R:** ${r}`);
    }
  }
  L.push('');

  L.push('## Sezioni principali');
  L.push(`- [Analisi di oggi](${SITE}/oggi)`);
  L.push(`- [Pronostici di oggi](${SITE}/pronostici)`);
  L.push(`- [News di tennis](${SITE}/news)`);
  L.push(`- [Giocatori](${SITE}/giocatori)`);
  L.push(`- [Tornei](${SITE}/tornei)`);
  L.push(`- [Scontri diretti](${SITE}/scontri-diretti)`);
  L.push(`- [Guide al tennis](${SITE}/guide)`);
  L.push(`- [Record e primati del tennis](${SITE}/record)`);
  L.push(`- [Metodo editoriale](${SITE}/metodo)`);
  L.push(`- [Chi siamo e linea editoriale](${SITE}/chi-siamo)`);
  L.push('');

  return new Response(L.join('\n'), {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};

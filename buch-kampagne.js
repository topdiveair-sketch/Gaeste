// Preserve explicit campaign tags on known book links only. No cookies or visitor IDs.
(() => {
  'use strict';
  const incoming = new URLSearchParams(location.search);
  const tags = new URLSearchParams();
  const keys = ['utm_source','utm_medium','utm_campaign','utm_content','utm_term'];
  for (const key of keys) {
    const value = incoming.get(key);
    if (value && /^[a-z0-9_-]{1,64}$/i.test(value)) tags.set(key, value);
  }
  if (!tags.has('utm_source')) return;
  const pages = new Set(["45-jahre-die-rechnung-kommt-zum-schluss.html","45-jahre-leseprobe.html","auswandern-budgetvergleich.html","auswandern-griechenland-rentner-2027.html","auswandern-laendervergleich.html","auswandern-ungarn-rentner-2027.html","auswandern-vergleich-ungarn-griechenland-2027.html","bali-digitalbuch.html","bali-leseprobe.html","buecher-gesamtverzeichnis.html","buecher-johann-prem.html","buecher.html","bulgarien-digitalbuch.html","bulgarien-leseprobe.html","die-ader-leseprobe.html","die-ader-zukunftsthriller.html","die-stadt-darunter-leseprobe.html","die-stadt-darunter.html","griechenland-2027-digitalbuch.html","griechenland-2027-leseprobe.html","griechenland-2027-werkzeuge.html","prem-digital-editionen.html","ufos-und-die-nukleare-welt-digitalbuch.html","ungarn-2027-budgetrechner.html","ungarn-2027-digitalbuch.html","ungarn-2027-krankenversicherung-s1-rentner.html","ungarn-2027-leseprobe.html","ungarn-2027-werkzeuge.html","unter-druck-digitalbuch.html","unter-uns-digitalbuch.html","unter-uns-leseprobe.html","under-pressure-us.html","ein-bayer-wandert-in-die-heimat-aus.html"]);
  const systemeCheckouts = new Set(['/a1773bd7','/156e93b0','/f98363fa','/b46ecfcf']);
  const stripeCheckouts = new Set(["/3cI4gA5ml2Xl1g32AG6c001","/9B64gA5mlapNe2Pdfk6c003","/28E9AU7utcxV4sf3EK6c000","/dRmcN67ut9lJf6T1wC6c002","/eVqaEY5ml55tgaX7V06c004","/fZufZi165apN9Mz0sy6c006","/aFa9AU2a955t8Ivdfk6c005","/4gM28s6qp9lJf6Tgrw6c007","/cNieVe4ihgOb7Erb7c6c009"]);
  function apply(link) {
    const href = link.getAttribute('href');
    if (!href || href.startsWith('#')) return;
    let url;
    try { url = new URL(link.href); } catch { return; }
    const local = url.origin === location.origin && url.pathname.startsWith('/Gaeste/') && pages.has(url.pathname.slice(8));
    const checkout = (url.origin === 'https://topdiveair.systeme.io' && systemeCheckouts.has(url.pathname))
      || (url.origin === 'https://buy.stripe.com' && stripeCheckouts.has(url.pathname));
    if (!local && !checkout) return;
    if (url.searchParams.get('utm_medium') === 'internal') {
      for (const key of keys) url.searchParams.delete(key);
    }
    tags.forEach((value,key) => url.searchParams.set(key,value));
    if (link.href !== url.href) link.href = url.href;
  }
  for (const link of document.links) apply(link);
  // Search results and catalog cards may be created after the script has run.
  if (typeof MutationObserver !== 'undefined' && document.body) {
    const observer = new MutationObserver(records => {
      for (const {addedNodes} of records) for (const node of addedNodes) {
        if (node.nodeType !== 1) continue;
        if (node.matches('a[href]')) apply(node);
        for (const link of node.querySelectorAll('a[href]')) apply(link);
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }
})();

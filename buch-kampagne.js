// Keep explicit campaign tags on book links only. No cookies or visitor IDs.
(() => {
  const incoming = new URLSearchParams(location.search);
  const tags = new URLSearchParams();
  for (const key of ['utm_source','utm_medium','utm_campaign','utm_content']) {
    const value = incoming.get(key);
    if (value && /^[a-z0-9_-]{1,64}$/i.test(value)) tags.set(key, value);
  }
  if (!tags.has('utm_source')) return;
  const pages = new Set(["prem-digital-editionen.html","buecher-johann-prem.html","ungarn-2027-leseprobe.html","griechenland-2027-leseprobe.html","ungarn-2027-digitalbuch.html","griechenland-2027-digitalbuch.html","45-jahre-leseprobe.html","45-jahre-die-rechnung-kommt-zum-schluss.html"]);
  const checkouts = new Set(['/a1773bd7','/156e93b0','/f98363fa','/b46ecfcf']);
  for (const link of document.links) {
    const href = link.getAttribute('href');
    if (!href || href.startsWith('#')) continue;
    const url = new URL(link.href);
    const local = url.origin === location.origin && url.pathname.startsWith('/Gaeste/') && pages.has(url.pathname.slice(8));
    const checkout = url.origin === 'https://topdiveair.systeme.io' && checkouts.has(url.pathname);
    if (!local && !checkout) continue;
    if (url.searchParams.get('utm_medium') === 'internal') {
      for (const key of ['utm_source','utm_medium','utm_campaign','utm_content']) url.searchParams.delete(key);
    }
    tags.forEach((value,key) => url.searchParams.set(key,value));
    link.href = url.href;
  }
})();

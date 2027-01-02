(() => {
  'use strict';

  const counterOrigin = 'https://abacus.jasoncameron.dev';
  const namespace = 'rainsoft-prem-katalog-2604-4dc902';
  const preferenceKey = 'rainsoft-statistik-v2';
  function sourceKey(raw){const v=(raw||"").toLowerCase();const normalized=({fb:"facebook",ig:"instagram"})[v]||v;return ["facebook","linkedin","instagram","tiktok","pinterest","youtube"].includes(normalized)?normalized:"unbekannt";}
  function eventKey(url,ownOrigin,ownPath,eligible){if(url.origin===ownOrigin&&url.pathname===ownPath)return "lesepost";if(!eligible||url.protocol!=="https:")return null;const host=url.hostname.toLowerCase();if(host==="buy.stripe.com")return "kaufklick";if(host==="play.google.com"&&url.pathname.startsWith("/store/books/"))return "kaufklick";if(["epubli.com","epubli.de","kobo.com","thalia.at","thalia.de","morawa.at","orellfuessli.ch","lesestoff.ch","kulturkaufhaus.de","amazon.de","amazon.at","amazon.com","amzn.to","buecher.de","hugendubel.de","weltbild.at","weltbild.de","buchhandel.de"].some(x=>host===x||host.endsWith("."+x)))return "kaufklick";return null;}
  const source = sourceKey(new URLSearchParams(location.search).get('utm_source'));
  const ownPath = new URL('lesepost.html', location.href).pathname;

  function counter(operation, key) {
    return fetch(`${counterOrigin}/${operation}/${namespace}/${key}`, {
      cache: 'no-store',
      credentials: 'omit',
      keepalive: operation === 'hit',
      referrerPolicy: 'no-referrer'
    });
  }

  const settings = document.getElementById('statistik-einstellungen');
  if (settings) {
    const settingsButton = document.getElementById('statistik-oeffnen');
    const status = document.getElementById('statistik-status');
    let preference = null;
    let pageCounted = false;
    try {
      preference = localStorage.getItem(preferenceKey);
      if (preference === null && localStorage.getItem('rainsoft-statistik-v1') === 'no') preference = 'no';
    } catch {
      // The preference remains usable for the current page.
    }

    function count(key) {
      void counter('hit', key).catch(() => {});
    }

    function countPage() {
      if (preference === 'yes' && !pageCounted) {
        pageCounted = true;
        count('seitenaufrufe');
        count('v2-aufruf-' + source);
      }
    }

    settings.hidden = preference === 'yes' || preference === 'no';
    settingsButton.hidden = false;
    settingsButton.setAttribute('aria-expanded', String(!settings.hidden));

    settingsButton.addEventListener('click', () => {
      settings.hidden = !settings.hidden;
      settingsButton.setAttribute('aria-expanded', String(!settings.hidden));
      if (!settings.hidden) {
        status.textContent = preference === 'yes' ? 'Messung erlaubt.'
          : preference === 'no' ? 'Messung ausgeschaltet.' : '';
        settings.focus();
      }
    });

    for (const button of settings.querySelectorAll('[data-statistik-consent]')) {
      button.addEventListener('click', () => {
        preference = button.dataset.statistikConsent;
        try {
          localStorage.setItem(preferenceKey, preference);
        } catch {
          // A storage restriction never blocks downloads or navigation.
        }
        countPage();
        settings.hidden = true;
        settingsButton.setAttribute('aria-expanded', 'false');
        settingsButton.focus({ preventScroll: true });
        status.textContent = preference === 'yes' ? 'Messung erlaubt.' : 'Messung ausgeschaltet.';
      });
    }

    for (const link of document.querySelectorAll('a[download][data-statistik-download]')) {
      link.addEventListener('click', () => {
        if (preference === 'yes') count(link.dataset.statistikDownload);
      });
    }
    document.addEventListener('click', event => {
      if (preference !== 'yes') return;
      const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
      if (!link || link.hasAttribute('download')) return;
      try {
        const kind = eventKey(new URL(link.href), location.origin, ownPath,
          link.matches('.buy, .book-action, .kaufwahl-actions a'));
        if (kind) count('v2-' + kind + '-' + source);
      } catch { /* No navigation is blocked. */ }
    });
    countPage();
  }

  for (const output of document.querySelectorAll('[data-statistik-count]')) {
    void counter('get', output.dataset.statistikCount).then(async response => {
      const result = await response.json();
      if (response.status === 404 && result.error === 'Key not found') {
        output.textContent = '0';
      } else if (response.ok && Number.isSafeInteger(result.value) && result.value >= 0) {
        output.textContent = result.value.toLocaleString('de-AT');
      } else {
        throw new Error('Zähler nicht verfügbar');
      }
    }).catch(() => {
      output.textContent = 'Nicht verfügbar';
    });
  }
})();

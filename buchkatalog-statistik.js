(() => {
  'use strict';

  const counterOrigin = 'https://abacus.jasoncameron.dev';
  const namespace = 'rainsoft-prem-katalog-2604-4dc902';
  const preferenceKey = 'rainsoft-statistik-v1';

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

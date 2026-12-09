const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname, '..');
const source = name => fs.readFileSync(path.join(root, name), 'utf8');

function app(options = {}) {
  const elements = new Map();
  const stored = new Map();
  const context = vm.createContext({
    URL, Intl, Date, Map, console, AbortController,
    setTimeout: () => 0, clearTimeout() {},
    localStorage: {
      getItem(key) { if (options.blockStorage) throw Error('Storage unavailable'); return stored.get(key) ?? null; },
      setItem(key, value) { if (options.blockStorage) throw Error('Storage unavailable'); stored.set(key, value); },
      removeItem(key) { if (options.blockStorage) throw Error('Storage unavailable'); stored.delete(key); }
    },
    window: { addEventListener() {} }, navigator: { onLine: true },
    location: { href: 'https://topdiveair-sketch.github.io/Gaeste/', hash: '' },
    document: {
      documentElement: { lang: 'de' }, addEventListener() {},
      getElementById: id => elements.get(id) ?? null,
      querySelectorAll: () => []
    },
    fetch: options.fetch
  });
  vm.runInContext(source('app.js'), context);
  return { context, stored, element(id, value = '') {
    const el = { value, textContent: '', innerHTML: '', href: '', hidden: false,
      classList: { add() {}, remove() {} }, setAttribute() {}, removeAttribute() {} };
    elements.set(id, el); return el;
  } };
}

test('all shipped JavaScript and inline handlers compile', () => {
  for (const file of fs.readdirSync(root).filter(file => file.endsWith('.js'))) new vm.Script(source(file), { filename: file });
  const { context } = app();
  for (const text of [source('index.html'), source('app.js')]) {
    for (const match of text.matchAll(/onclick=["']([\w.]+)\(/g)) {
      const name = match[1];
      if (name === 'window.print' || name === 'setLang') continue;
      assert.equal(typeof context[name], 'function', `missing click handler ${name}`);
    }
  }
  for (const file of ['windis_geheimtipps.html', 'windis_ausflugstipps.html']) {
    for (const match of source(file).matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)) new vm.Script(match[1], { filename: file });
  }
});

test('certificate accepts a name as text and retains the rank', () => {
  const a = app(); const box = a.element('challengeGrid');
  a.context.showWachauCertificate();
  assert.match(box.innerHTML, /Neues Rudelmitglied/);
  a.element('certName', ' <img src=x onerror=alert(1)> ');
  const preview = a.element('certPreview');
  a.context.updateCert();
  assert.equal(preview.textContent, '<img src=x onerror=alert(1)>');
  assert.equal(preview.innerHTML, '');
});

test('referrals retain the tracked direct booking destination', () => {
  const a = app(); const url = 'https://www.zuhauseambach-wachau.at/?utm_source=guest_referral';
  a.element('directRecommend').href = url;
  const wa = a.element('whatsappRecommend'), mail = a.element('mailRecommend');
  a.context.setupRecommendLinks();
  assert.ok(new URL(wa.href).searchParams.get('text').includes(url));
  assert.ok(decodeURIComponent(mail.href).includes(url));
});

test('arrival details and snack price agree with the visible offer', () => {
  const a = app(); a.element('arrivalTime', '16:30'); a.element('specialRequests', 'Glutenfrei & vegetarisch');
  const offer = source('index.html').match(/<select id="snackBoard">[\s\S]*?<option>(Ja[^<]+)<\/option>/);
  assert.ok(offer, 'missing snack offer');
  a.element('snackBoard', offer[1]);
  const mail = a.element('arrivalEmail');
  a.context.updateArrivalLinks();
  const arrival = new URL(mail.href);
  assert.equal(arrival.protocol, 'mailto:');
  assert.equal(arrival.pathname, 'zuhause.am.bach@outlook.com');
  const text = arrival.searchParams.get('body');
  assert.match(text, /16:30/); assert.match(text, /Glutenfrei & vegetarisch/); assert.match(text, /29,80 €/);
  a.element('foodDayNotice'); const snack = a.element('snackEmail'); a.context.setupFoodNotice();
  const snackOrder = new URL(snack.href);
  assert.equal(snackOrder.pathname, arrival.pathname);
  assert.match(snackOrder.searchParams.get('body'), /29,80 €/);
  assert.doesNotMatch(source('index.html'), /https:\/\/wa\.me\/\d/);
  assert.doesNotMatch(source('app.js'), /https:\/\/wa\.me\/\d/);
  assert.match(source('index.html'), /href="tel:112"/);
  assert.match(offer[1], /29,80 € je Jausenplatte/);
  assert.match(source('index.html'), /29,80 € je Jausenplatte für 2 Personen/);
});

test('Wachau dates use Austria across midnight, year changes and DST', () => {
  const { context } = app();
  assert.equal(context.wachauDate(0, new Date('2026-10-02T22:30:00Z')), '2026-10-03');
  assert.equal(context.wachauDate(1, new Date('2026-12-31T23:30:00Z')), '2027-01-02');
  assert.equal(context.wachauDate(1, new Date('2026-10-24T22:30:00Z')), '2026-10-26');
});

test('blocked or malformed local storage does not break preferences or challenge', () => {
  const blocked = app({ blockStorage: true });
  blocked.context.saveGuestPreference('zabLang', 'en');
  assert.equal(blocked.context.readGuestPreference('zabLang'), 'en');
  blocked.context.saveChallenge({ home: true });
  assert.equal(blocked.context.challengeScore(blocked.context.getChallenge()), 10);
  blocked.context.removeGuestPreference('zabLang');
  assert.equal(blocked.context.readGuestPreference('zabLang'), null);
  for (const value of ['null', '[]', 'invalid', '42']) {
    const a = app(); a.stored.set('zab_wachau_challenge_v46', value);
    assert.equal(a.context.challengeScore(a.context.getChallenge()), 0);
  }
});

test('yesterday weather is not presented as today when the network fails', async () => {
  const a = app({ fetch: async () => { throw Error('offline'); } });
  a.stored.set('zabWeatherCache', JSON.stringify({ saved: Date.now(), data: { daily: { time: ['2000-01-01'] } } }));
  const box = a.element('weatherBox'); a.element('weatherUpdated');
  await a.context.loadWeather();
  assert.match(box.innerHTML, /Wetter vorübergehend nicht verfügbar/);
});

function editionFor(date) {
  return { editionDate: date, important: [], outdoor: [], events: [], heurigen: [], openingSoon: [], goodToKnow: [] };
}

test('newspaper uses the newer public source when Pages still has yesterday', async () => {
  const requests = [];
  const a = app({ fetch: async url => {
    requests.push(url);
    return { ok: true, json: async () => editionFor(url.startsWith('https:') ? '2026-12-02' : '2026-12-01') };
  } });
  a.context.wachauDate = () => '2026-12-02';
  assert.equal((await a.context.fetchDailyEdition()).editionDate, '2026-12-02');
  assert.equal(requests.length, 2);
  assert.match(requests[1], /^https:\/\/raw\.githubusercontent\.com\/topdiveair-sketch\/Gaeste\/main\//);
});

test('newspaper keeps the stale warning when the public source fails or is dated in the future', async () => {
  for (const raw of ['offline', '2026-12-03']) {
    const a = app({ fetch: async url => {
      if (url.startsWith('https:') && raw === 'offline') throw Error('offline');
      return { ok: true, json: async () => editionFor(url.startsWith('https:') ? raw : '2026-12-01') };
    } });
    a.context.wachauDate = () => '2026-12-02';
    assert.equal((await a.context.fetchDailyEdition()).editionDate, '2026-12-01');
  }
});

test('newspaper recovers from a failed Pages request and rejects malformed data', async () => {
  const a = app({ fetch: async url => {
    if (!url.startsWith('https:')) throw Error('Pages offline');
    return { ok: true, json: async () => editionFor('2026-12-02') };
  } });
  a.context.wachauDate = () => '2026-12-02';
  assert.equal((await a.context.fetchDailyEdition()).editionDate, '2026-12-02');
  const broken = app({ fetch: async () => ({ ok: true, json: async () => ({ editionDate: '2026-12-02' }) }) });
  broken.context.wachauDate = () => '2026-12-02';
  await assert.rejects(broken.context.fetchDailyEdition(), /Ausgabe nicht erreichbar/);
});

test('chronicle escapes attribute content, rejects unsafe photos and handles failed reads', async () => {
  const a = app(); a.context.crypto = { randomUUID: () => 'test' };
  let code = source('chronicle.js').replace(/\}\)\(\);\s*$/, 'globalThis.chronicleTest = { entryHtml, loadPublished, openLinkedEntry };})();');
  const builder = { select() { return this; }, eq() { return this; }, async order() { throw Error('offline'); } };
  a.context.window.WINDI_CHRONICLE_CONFIG = { supabaseUrl: 'https://example.test', supabaseAnonKey: 'test-key' };
  a.context.window.supabase = { createClient: () => ({ from: () => builder }) };
  vm.runInContext(code, a.context);
  const html = a.context.chronicleTest.entryHtml({ id: 'test', title: '\" onerror=\"alert(1)', body: '<script>test</script>', category: 'windis', published_at: '2026-10-03', photo_urls: ['javascript:alert(1)', 'https://example.test/photo.jpg'] });
  assert.ok(html.includes('&quot; onerror=&quot;alert(1)')); assert.ok(html.includes('&lt;script&gt;'));
  assert.ok(!html.includes('src="javascript:')); assert.ok(html.includes('https://example.test/photo.jpg'));
  const status = a.element('chronicleStatus'); a.element('chronicleEntries');
  await a.context.chronicleTest.loadPublished(); assert.equal(status.textContent, 'Die Chronik konnte gerade nicht geladen werden.');
  a.context.location.hash = '#chronik-%invalid'; assert.doesNotThrow(() => a.context.chronicleTest.openLinkedEntry());
});

test('station navigation and VOR preserve route, language and coordinates', () => {
  const { navigationUrl, journeyUrl, viennaTime } = require('../transport.js');
  const coords = { latitude: 48.297161, longitude: 15.404391 };
  for (const mode of ['walking', 'bicycling']) {
    const u = new URL(navigationUrl({ station: 'Aggsbach Markt Erholungszentrum', coords, mode }));
    assert.equal(u.searchParams.get('travelmode'), mode); assert.equal(u.searchParams.get('origin'), '48.297161,15.404391');
  }
  assert.equal(new URL(navigationUrl({ station: 'Spitz Bahnhof', mode: 'walking' })).searchParams.has('origin'), false);
  const u = new URL(journeyUrl({ origin: 'My location', originCoords: coords, destination: 'Spitz an der Donau', date: '2026-10-03', time: '14:00', language: 'en' }));
  assert.equal(u.searchParams.get('language'), 'en_GB'); assert.equal(u.searchParams.get('Z'), 'Spitz an der Donau');
  assert.match(u.searchParams.get('SID'), /X=15404391@Y=48297161/);
  assert.equal(viennaTime(new Date('2026-10-02T22:30:00Z')).date, '2026-10-03');
  assert.throws(() => navigationUrl({ station: '', mode: 'walking' }));
});

'use strict';

const assert = require('node:assert/strict');

const origin = 'https://prem-catalog.test';
const catalogPath = '/prem-digital-editionen.html';
const directoryPath = '/buecher-gesamtverzeichnis.html';
const dataPath = '/prem-digital-katalog.json';
const ufoPath = '/ufos-und-die-nukleare-welt-digitalbuch.html';
const readerUrl = 'https://topdiveair.systeme.io/school/course/prem-digital-lesebibliothek';
const checkoutOrigins = new Set(['https://buy.stripe.com', 'https://topdiveair.systeme.io']);
const directSaleStatuses = new Set(['live_verified', 'direktkauf_aktiv_unvollstaendig_geprueft']);

async function requireVisibleLink(scope, url, label) {
  const anchors = await scope.getByRole('link').all();
  for (const anchor of anchors) {
    if (await anchor.getAttribute('href') === url && await anchor.isVisible()) {
      return;
    }
  }
  assert.fail(label + ': missing visible link with the expected destination');
}

async function checkPremDigitalLinks(browser, { catalogHtml, catalogJson, ufoHtml, directoryHtml, actionCss }, viewport = { width: 1280, height: 900 }) {
  const catalog = JSON.parse(catalogJson);
  const ufo = catalog.books.find(book => book.id === 'ufos-nukleare-welt');
  assert.ok(ufo, 'UFO digital book missing from the catalog');
  const offers = catalog.books.filter(book => directSaleStatuses.has(book.status));
  assert.ok(offers.length, 'No active direct-sale offers in the catalog');
  for (const book of [ufo, ...offers]) {
    const url = URL.parse(book.buy_url);
    assert.ok(url && checkoutOrigins.has(url.origin) && !url.username && !url.password &&
      url.pathname !== '/' && url.href !== readerUrl, book.title + ': invalid checkout URL');
  }

  const resources = new Map([
    [origin + catalogPath, { contentType: 'text/html; charset=utf-8', body: catalogHtml }],
    [origin + dataPath, { contentType: 'application/json; charset=utf-8', body: catalogJson }],
    [origin + directoryPath, { contentType: 'text/html; charset=utf-8', body: directoryHtml }],
    [origin + '/book-actions.css', { contentType: 'text/css; charset=utf-8', body: actionCss }],
    [origin + ufoPath, { contentType: 'text/html; charset=utf-8', body: ufoHtml }],
  ]);

  const context = await browser.newContext({ serviceWorkers: 'block', viewport });
  try {
    await context.route('**/*', route => {
      const resource = resources.get(route.request().url());
      return resource && route.request().method() === 'GET'
        ? route.fulfill(resource)
        : route.abort();
    });

    const page = await context.newPage();
    await page.goto(origin + catalogPath, { waitUntil: 'domcontentloaded' });
    const results = page.locator('#catalog');
    await results.locator('article h3').first().waitFor({ timeout: 5000 });

    const cardFor = book => results.locator('article').filter({
      has: page.getByRole('heading', { name: book.title, exact: true }),
    });

    // The dedicated purchase section contains all ten checkout links and the shared reader.
    const buySection = page.locator('#rainsoft-book-shop');
    await requireVisibleLink(buySection.locator('#kauf-ufo'), ufo.buy_url, 'Catalog UFO checkout');
    await requireVisibleLink(buySection, readerUrl, 'Catalog UFO reader');
    for (const book of offers) {
      await requireVisibleLink(buySection, book.buy_url, book.title + ' initial checkout');
    }
    const checkWidth = async () => {
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'Page exceeds viewport width');
    };
    await checkWidth();

    // The initial view omits some digital entries from the dynamic grid.
    // Searching by title exercises the cards generated from the JSON data for those offers.
    for (const book of offers) {
      await page.locator('#search').fill(book.title);
      await requireVisibleLink(cardFor(book), book.buy_url, book.title + ' catalog checkout');
    }

    await page.locator('#search-reset').click();
    assert.equal(await page.locator('#search').inputValue(), '');
    await page.locator('#search').fill('Windis');
    // 17 numbered German volumes plus the English Windis edition; the series overview is not a book entry.
    assert.match(await page.locator('#search-status').innerText(), /18 passende Bucheinträge/);
    await checkWidth();

    await page.goto(origin + directoryPath, { waitUntil: 'domcontentloaded' });
    assert.equal(await page.locator('article.book:visible').count(), 51);
    await page.locator('#buy-filter').selectOption('digital');
    assert.equal(await page.locator('article.book:visible').count(), offers.length);
    await checkWidth();
    await page.locator('#clear-filter').click();
    assert.equal(await page.locator('article.book:visible').count(), 51);
    await checkWidth();

    await page.goto(origin + ufoPath, { waitUntil: 'domcontentloaded' });
    await requireVisibleLink(page, ufo.buy_url, 'UFO detail page checkout');
    await requireVisibleLink(page, readerUrl, 'UFO detail page reader');
    return { directOffers: offers.length };
  } finally {
    await context.close();
  }
}

module.exports = { checkPremDigitalLinks };

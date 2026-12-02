'use strict';

const assert = require('node:assert/strict');

const origin = 'https://prem-catalog.test';
const catalogPath = '/prem-digital-editionen.html';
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

async function checkPremDigitalLinks(browser, { catalogHtml, catalogJson, ufoHtml }) {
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
    [origin + ufoPath, { contentType: 'text/html; charset=utf-8', body: ufoHtml }],
  ]);

  const context = await browser.newContext({ serviceWorkers: 'block' });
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

    // The UFO card exposes both actions on the initial catalog view.
    const ufoCard = cardFor(ufo);
    await requireVisibleLink(ufoCard, ufo.buy_url, 'Catalog UFO checkout');
    await requireVisibleLink(ufoCard, readerUrl, 'Catalog UFO reader');

    // The initial view omits some digital entries from the dynamic grid.
    // Searching by title exercises the cards generated from the JSON data for those offers.
    for (const book of offers) {
      await page.locator('#search').fill(book.title);
      await requireVisibleLink(cardFor(book), book.buy_url, book.title + ' catalog checkout');
    }

    await page.goto(origin + ufoPath, { waitUntil: 'domcontentloaded' });
    await requireVisibleLink(page, ufo.buy_url, 'UFO detail page checkout');
    await requireVisibleLink(page, readerUrl, 'UFO detail page reader');
    return { directOffers: offers.length };
  } finally {
    await context.close();
  }
}

module.exports = { checkPremDigitalLinks };

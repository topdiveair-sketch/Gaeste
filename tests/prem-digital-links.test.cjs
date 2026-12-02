'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { after, before, test } = require('node:test');
const { chromium } = require('playwright');
const { checkPremDigitalLinks } = require('../scripts/check-prem-digital-links.cjs');

const read = name => readFileSync(resolve(__dirname, '..', name), 'utf8');
const files = {
  catalogHtml: read('prem-digital-editionen.html'),
  catalogJson: read('prem-digital-katalog.json'),
  ufoHtml: read('ufos-und-die-nukleare-welt-digitalbuch.html'),
};
const ufo = JSON.parse(files.catalogJson).books.find(book => book.id === 'ufos-nukleare-welt');

let browser;

before(async () => {
  browser = await chromium.launch({ executablePath: process.env.PREM_SEO_CHROMIUM });
});

after(async () => {
  await browser?.close();
});

test('accepts rendered UFO links, static UFO links and active JSON-backed checkout links', async t => {
  const { directOffers } = await checkPremDigitalLinks(browser, files);
  t.diagnostic('Active JSON-backed checkout links verified: ' + directOffers);
});

test('rejects a checkout URL present in source but never attached to the UFO card', async () => {
  const catalogHtml = files.catalogHtml.replace('card.append(checkout);', '');
  assert.notEqual(catalogHtml, files.catalogHtml);
  await assert.rejects(checkPremDigitalLinks(browser, { ...files, catalogHtml }), /Catalog UFO checkout/);
});

test('rejects a hidden reader even when its address is still present', async () => {
  const catalogHtml = files.catalogHtml.replace('card.append(read);', 'read.style.display="none";card.append(read);');
  assert.notEqual(catalogHtml, files.catalogHtml);
  await assert.rejects(checkPremDigitalLinks(browser, { ...files, catalogHtml }), /Catalog UFO reader/);
});

test('rejects an active JSON offer when the catalog stops creating its purchase anchor', async () => {
  const catalogHtml = files.catalogHtml.replace('if(isSafeBuyLink(b)){', 'if(false){');
  assert.notEqual(catalogHtml, files.catalogHtml);
  await assert.rejects(checkPremDigitalLinks(browser, { ...files, catalogHtml }), /catalog checkout/);
});

test('rejects a missing static checkout even when the detail page still has its reader', async () => {
  const ufoHtml = files.ufoHtml.replace(ufo.buy_url, '#');
  assert.notEqual(ufoHtml, files.ufoHtml);
  await assert.rejects(checkPremDigitalLinks(browser, { ...files, ufoHtml }), /UFO detail page checkout/);
});

test('rejects a lookalike checkout host in the JSON catalog', async () => {
  const catalogJson = files.catalogJson.replace(ufo.buy_url, ufo.buy_url.replace('buy.stripe.com', 'buy.stripe.com.example'));
  assert.notEqual(catalogJson, files.catalogJson);
  await assert.rejects(checkPremDigitalLinks(browser, { ...files, catalogJson }), /invalid checkout URL/);
});

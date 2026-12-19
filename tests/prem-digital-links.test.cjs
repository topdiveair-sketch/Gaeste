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
  directoryHtml: read('buecher-gesamtverzeichnis.html'),
  actionCss: read('book-actions.css'),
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

test('checks both catalogs at smartphone viewport 390 x 844', async t => {
  const { directOffers } = await checkPremDigitalLinks(browser, files, { width: 390, height: 844 });
  t.diagnostic('Mobile checkout links verified: ' + directOffers);
});

test('rejects a checkout URL missing from the initial UFO card', async () => {
  const catalogHtml = files.catalogHtml.replace('href="' + ufo.buy_url + '"', 'href="#"');
  assert.notEqual(catalogHtml, files.catalogHtml);
  await assert.rejects(checkPremDigitalLinks(browser, { ...files, catalogHtml }), /Catalog UFO checkout/);
});

test('rejects a hidden reader even when its address is still present', async () => {
  const catalogHtml = files.catalogHtml.replaceAll('href="https://topdiveair.systeme.io/school/course/prem-digital-lesebibliothek"', 'style="display:none" href="https://topdiveair.systeme.io/school/course/prem-digital-lesebibliothek"');
  assert.notEqual(catalogHtml, files.catalogHtml);
  await assert.rejects(checkPremDigitalLinks(browser, { ...files, catalogHtml }), /Catalog UFO reader/);
});

test('rejects an active JSON offer when the catalog stops creating its purchase anchor', async () => {
  const catalogHtml = files.catalogHtml.replace('for(const o of verified)offer(card,o);', 'for(const o of verified)if(o.status!=="active_stripe")offer(card,o);');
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

import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { createBot } from '../src/bot.js';
import { chainById, parseQuery } from '../src/chains.js';
import { formatReport } from '../src/format.js';
import { assess } from '../src/rules.js';
import { createLookup } from '../src/sources.js';
import { Stats } from '../src/stats.js';
import { createTelegram } from '../src/telegram.js';

const ADDR = '0x' + 'ab'.repeat(20);
const ZERO = '0x' + '0'.repeat(40);
const base = chainById('8453');

const clean = {
  token_name: 'Good', token_symbol: 'GOOD', is_open_source: '1', is_proxy: '0', is_honeypot: '0',
  is_in_dex: '1', buy_tax: '0', sell_tax: '0', cannot_buy: '0', cannot_sell_all: '0',
  hidden_owner: '0', can_take_back_ownership: '0', owner_address: ZERO, owner_change_balance: '0',
  transfer_pausable: '0', is_mintable: '0', slippage_modifiable: '0', personal_slippage_modifiable: '0',
  is_blacklisted: '0', dex: [{ liquidity: '50000.5' }],
  lp_holders: [{ address: ZERO, percent: '0.95', is_locked: 1, is_contract: 0 }],
  holders: [{ address: ADDR, percent: '0.05', is_locked: 0, is_contract: 0 }],
};
const run = (changes = {}, simulation = null) => assess({ goplus: { ...clean, ...changes }, simulation });
const OWNER = { owner_address: ADDR };

test('a clean token has no warnings and no unknowns', () => {
  const r = run();
  assert.equal(r.verdict, 'clear');
  assert.deepEqual([r.high, r.warn, r.unknown], [[], [], []]);
});

test('an empty record is never reported as safe', () => {
  const r = assess({ goplus: { token_name: 'x' }, simulation: null });
  assert.equal(r.verdict, 'insufficient');
  assert.deepEqual(r.good, []);
});

test('unknown sell data blocks a green verdict', () => {
  assert.equal(run({ is_honeypot: undefined }).verdict, 'insufficient');
  assert.equal(run({ sell_tax: '' }).verdict, 'insufficient');
});

test('serious problems are high risk', () => {
  for (const c of [
    { is_honeypot: '1' }, { sell_tax: '0.5' }, { sell_tax: '1' }, { buy_tax: '0.9' }, { is_open_source: '0' },
    { hidden_owner: '1' }, { cannot_sell_all: '1' }, { is_true_token: '0' }, { fake_token: { value: 1 } },
    { is_airdrop_scam: '1' }, { honeypot_with_same_creator: '2' }, { ...OWNER, owner_change_balance: '1' },
  ]) assert.equal(run(c).verdict, 'high', JSON.stringify(c));
});

test('either source can report a honeypot', () => {
  const r = run({}, { isHoneypot: true });
  assert.equal(r.verdict, 'high');
  assert.match(r.high[0], /honeypot\.is/);
});

test('hidden code behind a proxy is high risk', () => {
  const r = run({ is_proxy: '1' }, { isHoneypot: false, openSource: false });
  assert.equal(r.verdict, 'high');
  assert.ok(!r.good.includes('Source code is public'));
});

test('the worse of two sell taxes is used', () => {
  assert.equal(run({ sell_tax: '0' }, { isHoneypot: false, sellTax: 0.3 }).verdict, 'caution');
});

test('100% tax from a blocked test trade is unknown, not proven', () => {
  const r = run({ cannot_buy: '1', buy_tax: '1', sell_tax: '1' });
  assert.equal(r.verdict, 'insufficient');
});

test('owner powers count only while someone can use them', () => {
  assert.equal(run({ is_mintable: '1' }).verdict, 'clear');
  assert.equal(run({ ...OWNER, is_mintable: '1' }).verdict, 'caution');
  assert.equal(run({ owner_address: undefined, is_mintable: '1' }).verdict, 'caution');
  assert.equal(run({ can_take_back_ownership: '1', is_mintable: '1' }).warn.length, 2);
});

test('market problems are warnings', () => {
  for (const c of [
    { dex: [{ liquidity: '900' }] },
    { lp_holders: [{ address: ADDR, percent: '1', is_locked: 0 }] },
    { holders: [{ address: ADDR, percent: '0.4', is_locked: 0, is_contract: 0 }] },
    { is_in_dex: '0', dex: [] },
    { creator_percent: '0.08' },
  ]) assert.equal(run(c).verdict, 'caution', JSON.stringify(c));
});

test('liquidity held by the token contract counts only when nobody owns it', () => {
  const lp = { lp_holders: [{ address: ADDR, percent: '0.99', is_locked: 0, is_contract: 1 }] };
  const verdict = (extra) => assess({ goplus: { ...clean, ...lp, ...extra }, simulation: null }, ADDR).verdict;
  assert.equal(verdict({}), 'clear');
  assert.equal(verdict({ owner_address: '0x' + 'cd'.repeat(20) }), 'caution');
});

test('parses addresses, networks and explorer links', () => {
  assert.deepEqual(parseQuery(`base ${ADDR.toUpperCase().replace('0X', '0x')}`), { address: ADDR, chain: base });
  assert.equal(parseQuery(`https://www.bscscan.com/token/${ADDR}`).chain.id, '56');
  assert.equal(parseQuery(`https://dexscreener.com/polygon/${ADDR}`).chain.id, '137');
  assert.equal(parseQuery(ADDR).chain, undefined);
  assert.equal(parseQuery(`${ADDR}ff`), null); // e.g. a transaction hash
  assert.equal(parseQuery('hello'), null);
});

test('hostile token names cannot inject markup or hidden characters', () => {
  const text = formatReport({
    token: { token_name: '<a href="x">\u202Eclick</a>\n', token_symbol: 'A&B' }, address: ADDR, chain: base, result: run(),
  });
  assert.ok(!text.includes('<a') && !text.includes('\u202E'));
  assert.match(text, /A&amp;B/);
});

test('the worst-case report fits in one Telegram message', () => {
  const bad = Object.fromEntries(Object.keys(clean).map((k) => [k, '1']));
  const result = assess({ goplus: { ...bad, dex: [{ liquidity: '1' }], holders: [], lp_holders: [], owner_address: ADDR }, simulation: null });
  const text = formatReport({ token: { token_name: '&'.repeat(99), token_symbol: '&'.repeat(99) }, address: ADDR, chain: base, result });
  assert.ok(text.length < 4096, String(text.length));
});

const json = (body, status = 200) => new Response(JSON.stringify(body), { status });

test('lookup caches results, survives a honeypot.is outage and retries failures', async () => {
  let goplusCalls = 0;
  let fail = true;
  const lookup = createLookup(async (url) => {
    if (url.includes('honeypot.is')) return json({}, 500);
    goplusCalls++;
    return fail ? json({ code: 4029 }) : json({ code: 1, result: { [ADDR]: clean } });
  });
  await assert.rejects(lookup(base, ADDR), /4029/);
  fail = false;
  const data = await lookup(base, ADDR);
  assert.equal(data.goplus.token_name, 'Good');
  assert.equal(data.simulation, null);
  await lookup(base, ADDR);
  assert.equal(goplusCalls, 2);
});

test('honeypot.is percentages become fractions', async () => {
  const lookup = createLookup(async (url) =>
    url.includes('honeypot.is')
      ? json({ simulationSuccess: true, honeypotResult: { isHoneypot: false }, simulationResult: { buyTax: 3, sellTax: 12.5 }, contractCode: { openSource: true } })
      : json({ code: 1, result: { [ADDR]: {} } }));
  const data = await lookup(base, ADDR);
  assert.deepEqual(data, { goplus: null, simulation: { isHoneypot: false, buyTax: 0.03, sellTax: 0.125, openSource: true } });
});

function setup(lookup = async () => ({ goplus: clean, simulation: null })) {
  const calls = [];
  const file = join(mkdtempSync(join(tmpdir(), 'bot-')), 'data/stats.json');
  const stats = new Stats(file, 'secret');
  const handle = createBot({ call: async (m, p) => { calls.push([m, p]); }, lookup, stats, adminId: '7' });
  const say = (text, { type = 'private', id = 42 } = {}) =>
    handle({ message: { text, chat: { id: 1, type }, from: { id } } });
  const sent = () => calls.filter(([m]) => m === 'sendMessage').map(([, p]) => p);
  return { handle, say, sent, stats, file };
}

test('address without a network asks, and the button runs the check', async () => {
  const { handle, say, sent, stats, file } = setup();
  await say(ADDR);
  const button = sent()[0].reply_markup.inline_keyboard.flat().find((b) => b.text === 'Base');
  assert.ok(Buffer.byteLength(button.callback_data) <= 64);
  await handle({ callback_query: { id: 'q', data: button.callback_data, from: { id: 424242 }, message: { chat: { id: 1 } } } });
  assert.match(sent()[1].text, /NO MAJOR RED FLAGS/);
  assert.equal(stats.summary().checks, 1);
  assert.ok(!readFileSync(file, 'utf8').includes('424242'));
  assert.equal(new Stats(file, 'secret').summary().total, 1);
});

test('failed and empty lookups say the token is not proven safe', async () => {
  for (const lookup of [async () => { throw new Error('down'); }, async () => ({ goplus: null })]) {
    const { say, sent, stats } = setup(lookup);
    await say(`base ${ADDR}`);
    assert.match(sent()[0].text, /does <b>not<\/b> mean/);
    assert.equal(stats.summary().checks, 0);
  }
});

test('groups, rate limit and admin-only stats', async () => {
  const { say, sent } = setup();
  await say(`base ${ADDR}`, { type: 'group' });
  await say('/stats');
  assert.equal(sent().length, 0);
  await say(`/check@MyBot base ${ADDR}`, { type: 'group' });
  assert.equal(sent().length, 1);
  await say('/stats', { id: 7 });
  assert.match(sent()[1].text, /Users: 1/);
  for (let i = 0; i < 6; i++) await say(`base ${ADDR}`);
  assert.match(sent().at(-1).text, /Too many checks/);
});

test('a damaged stats file stops startup instead of being erased', () => {
  const file = join(mkdtempSync(join(tmpdir(), 'bot-')), 's.json');
  writeFileSync(file, '{broken');
  assert.throws(() => new Stats(file, 's'));
});

test('Telegram errors do not reveal the bot token', async () => {
  const call = createTelegram('SECRET', async (url) => { throw new Error(url); });
  await assert.rejects(call('getMe'), (e) => !e.message.includes('SECRET'));
});

// Turns raw scan data into findings. The main rule: missing data means
// "unknown" and is reported as such. It is never counted as a pass.

const BURN = new Set([
  '0x0000000000000000000000000000000000000000',
  '0x000000000000000000000000000000000000dead',
]);

const flag = (v) => (v === undefined || v === null || v === '' ? undefined : String(v) === '1');
const num = (v) => {
  if (v === undefined || v === null || v === '') return undefined;
  const n = Number(v);
  return Number.isFinite(n) ? n : undefined;
};
const pct = (f) => `${(f * 100).toFixed(f >= 0.0005 && f < 0.1 ? 1 : 0)}%`;
const usd = (n) => `$${Math.round(n).toLocaleString('en-US')}`;
const isBurn = (a) => BURN.has(String(a).toLowerCase());

export function assess({ goplus: t, simulation }, address) {
  const high = [];
  const warn = [];
  const good = [];
  const unknown = [];

  const trusted = flag(t.trust_list) === true;
  const inDex = flag(t.is_in_dex);

  // --- Can it be sold? ---
  const goplusHoneypot = flag(t.is_honeypot);
  const sources = [goplusHoneypot && 'GoPlus', simulation?.isHoneypot && 'honeypot.is'].filter(Boolean);
  const honeypotKnown = goplusHoneypot !== undefined || simulation != null;
  if (sources.length) {
    high.push(`You may not be able to sell it. It was flagged as a honeypot by ${sources.join(' and ')}.`);
  } else if (honeypotKnown) {
    good.push('No honeypot behaviour detected');
  } else {
    unknown.push('whether it can be sold');
  }

  // GoPlus reports 100% tax when its own trade was blocked, for example by a
  // cooldown, so in those cases 100% does not prove the real tax.
  const blockedTest = flag(t.cannot_buy) || flag(t.trading_cooldown);
  const readTax = (v) => {
    const n = num(v);
    return n >= 1 && blockedTest ? undefined : n;
  };
  const worst = (...taxes) => {
    const known = taxes.filter((n) => n !== undefined);
    return known.length ? Math.max(...known) : undefined;
  };
  const sellTax = worst(readTax(t.sell_tax), simulation?.sellTax);
  const buyTax = worst(readTax(t.buy_tax), simulation?.buyTax);
  if (sellTax === undefined) unknown.push('the sell tax');
  else if (sellTax >= 0.5) high.push(`The sell tax is ${pct(sellTax)}. You would lose most of your money when selling.`);
  else if (sellTax > 0.1) warn.push(`The sell tax is high: ${pct(sellTax)}.`);
  else good.push(`Sell tax: ${pct(sellTax)}`);
  if (buyTax === undefined) unknown.push('the buy tax');
  else if (buyTax >= 0.5) high.push(`The buy tax is ${pct(buyTax)}. You would lose most of your money when buying.`);
  else if (buyTax > 0.1) warn.push(`The buy tax is high: ${pct(buyTax)}.`);

  if (flag(t.cannot_sell_all)) high.push('The contract can stop you from selling your whole balance.');
  if (flag(t.cannot_buy)) warn.push('A test purchase did not work. Trading may be closed or restricted.');

  // --- Identity ---
  if (flag(t.is_true_token) === false || num(t.fake_token?.value) === 1) {
    high.push('It copies the name of a well-known token.');
  }
  if (flag(t.is_airdrop_scam)) high.push('It is linked to an airdrop scam.');
  if (num(t.honeypot_with_same_creator) > 0) high.push('The same creator has made honeypot tokens before.');
  if (trusted) good.push('Listed by GoPlus as a well-known token');

  // --- What can the owner do? ---
  const openSource = flag(t.is_open_source);
  if (openSource === false) high.push('The source code is hidden, so the contract cannot be properly checked.');
  else if (simulation?.openSource === false) high.push('Part of the source code is hidden, so the contract cannot be properly checked.');
  else if (openSource) good.push('Source code is public');
  else unknown.push('whether the source code is public');

  if (flag(t.is_proxy)) warn.push('The contract can be upgraded, so its rules may change after you buy.');

  const hiddenOwner = flag(t.hidden_owner);
  const takeBack = flag(t.can_take_back_ownership);
  const owner = t.owner_address;
  const noOwner = owner !== undefined && owner !== null && (owner === '' || isBurn(owner));
  const renounced = noOwner && hiddenOwner === false && takeBack === false;
  if (hiddenOwner) high.push('The contract has a hidden owner.');
  if (takeBack) warn.push('Ownership can be taken back after it is given up.');
  if (renounced) good.push('No active owner found');

  const powers = [
    ['owner_change_balance', 'change anyone’s balance', !trusted],
    ['transfer_pausable', 'pause all transfers'],
    ['is_mintable', 'create new tokens'],
    ['slippage_modifiable', 'change the trading tax'],
    ['personal_slippage_modifiable', 'set a special tax for one wallet'],
    ['is_blacklisted', 'block individual wallets'],
  ];
  const active = [];
  const unknownPowers = [];
  for (const [field, text, severe] of powers) {
    const value = flag(t[field]);
    if (value === undefined) {
      if (openSource !== false) unknownPowers.push(text);
    } else if (value && !renounced) {
      if (severe) high.push(`The owner can ${text}.`);
      else active.push(text);
    }
  }
  if (unknownPowers.length) unknown.push(`whether the owner can ${unknownPowers.join(', ')}`);
  if (active.length) warn.push(`The owner can: ${active.join(', ')}.`);

  // --- Market ---
  if (inDex === false) {
    warn.push('No trading pool was found, so you may have nowhere to sell it.');
  } else if (inDex === undefined) {
    unknown.push('whether it trades on a DEX');
  } else {
    const pools = (t.dex ?? []).map((d) => num(d.liquidity)).filter((n) => n !== undefined);
    if (!pools.length) {
      unknown.push('the size of the liquidity');
    } else {
      const total = pools.reduce((a, b) => a + b, 0);
      if (total < 10_000) warn.push(`Liquidity is only ${usd(total)}. Even small sales can crash the price.`);
      else good.push(`Liquidity: ${usd(total)}`);
    }
    if (!t.lp_holders?.length) {
      unknown.push('whether the liquidity is locked');
    } else if (!trusted) {
      // Some tokens (PEPE, for example) hold their own pool shares. With no
      // owner left to move them, that is not the same as a wallet holding them.
      const stuck = (h) => renounced && address && String(h.address).toLowerCase() === address;
      const locked = Math.min(1, t.lp_holders
        .filter((h) => flag(h.is_locked) || isBurn(h.address) || stuck(h))
        .reduce((sum, h) => sum + (num(h.percent) ?? 0), 0));
      if (locked >= 0.8) {
        good.push(`${pct(locked)} of the liquidity is locked or burned${t.lp_holders.some(stuck) ? ', or held by the token contract, which has no owner' : ''}`);
      }
      else warn.push(`Only ${pct(locked)} of the liquidity is known to be locked. The rest could be withdrawn.`);
    }
  }

  if (!t.holders?.length) {
    unknown.push('who holds the supply');
  } else if (!trusted) {
    const wallets = t.holders
      .filter((h) => !flag(h.is_contract) && !flag(h.is_locked) && !isBurn(h.address))
      .map((h) => num(h.percent) ?? 0);
    const largest = Math.max(0, ...wallets);
    const sum = wallets.reduce((a, b) => a + b, 0);
    if (largest >= 0.2) warn.push(`One wallet holds ${pct(largest)} of the supply.`);
    else if (sum >= 0.5) warn.push(`The top ${wallets.length} wallets hold ${pct(sum)} of the supply.`);
  }

  const creatorShare = num(t.creator_percent);
  if (!trusted && creatorShare >= 0.05) warn.push(`The creator still holds ${pct(creatorShare)} of the supply.`);

  // Without these two answers we cannot say anything reassuring.
  const coreKnown = honeypotKnown && sellTax !== undefined;
  const verdict = high.length ? 'high' : !coreKnown ? 'insufficient' : warn.length ? 'caution' : 'clear';
  return { verdict, high, warn, good, unknown };
}

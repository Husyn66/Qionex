const TIMEOUT_MS = 15_000;
const CACHE_MS = 2 * 60_000;
const CACHE_MAX = 1000;

async function getJson(url, fetchImpl) {
  const res = await fetchImpl(url, { signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!res.ok) throw new Error(`HTTP ${res.status} from ${new URL(url).host}`);
  return res.json();
}

/** Returns the GoPlus record, or null when GoPlus does not know the token. */
export async function fetchGoPlus(chain, address, fetchImpl = fetch) {
  const body = await getJson(
    `https://api.gopluslabs.io/api/v1/token_security/${chain.id}?contract_addresses=${address}`,
    fetchImpl,
  );
  // 1 = complete data, 2 = partial data. Anything else is an error.
  if (body.code !== 1 && body.code !== 2) throw new Error(`GoPlus error code ${body.code}`);
  const record = body.result?.[address];
  return record && Object.keys(record).length ? record : null;
}

/** Simulates a buy and a sell. Returns null when there is no usable result. */
export async function fetchHoneypotIs(chain, address, fetchImpl = fetch) {
  if (!chain.honeypotIs) return null;
  const body = await getJson(
    `https://api.honeypot.is/v2/IsHoneypot?address=${address}&chainID=${chain.id}`,
    fetchImpl,
  );
  if (typeof body.honeypotResult?.isHoneypot !== 'boolean') return null;
  const result = body.simulationSuccess ? body.simulationResult : undefined;
  const fraction = (percent) => (typeof percent === 'number' ? percent / 100 : undefined);
  return {
    isHoneypot: body.honeypotResult.isHoneypot,
    buyTax: fraction(result?.buyTax),
    sellTax: fraction(result?.sellTax),
    // Covers the code behind a proxy too, which GoPlus does not check.
    openSource: body.contractCode?.openSource,
  };
}

export function createLookup(fetchImpl = fetch, now = Date.now) {
  const cache = new Map();
  return function lookup(chain, address) {
    const key = `${chain.id}:${address}`;
    const hit = cache.get(key);
    if (hit && now() - hit.at < CACHE_MS) return hit.promise;

    const promise = Promise.all([
      fetchGoPlus(chain, address, fetchImpl),
      // The second opinion is optional: the main report must survive its failure.
      fetchHoneypotIs(chain, address, fetchImpl).catch((e) => {
        console.warn('honeypot.is lookup failed:', e.message);
        return null;
      }),
    ]).then(([goplus, simulation]) => ({ goplus, simulation }));

    cache.delete(key);
    cache.set(key, { at: now(), promise });
    if (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value);
    promise.catch(() => {
      if (cache.get(key)?.promise === promise) cache.delete(key);
    });
    return promise;
  };
}

// honeypotIs: whether honeypot.is can simulate trades on this chain.
export const CHAINS = [
  { id: '1', name: 'Ethereum', aliases: ['eth', 'ethereum', 'etherscan.io'], honeypotIs: true },
  { id: '56', name: 'BNB Chain', aliases: ['bsc', 'bnb', 'bscscan.com'], honeypotIs: true },
  { id: '8453', name: 'Base', aliases: ['base', 'basescan.org'], honeypotIs: true },
  { id: '137', name: 'Polygon', aliases: ['polygon', 'matic', 'polygonscan.com'], honeypotIs: false },
  { id: '42161', name: 'Arbitrum', aliases: ['arb', 'arbitrum', 'arbiscan.io'], honeypotIs: false },
];

export const chainById = (id) => CHAINS.find((c) => c.id === String(id));

/** Finds a contract address, and the network if the text names one. */
export function parseQuery(text) {
  const address = text.match(/(?<![0-9a-z])0x[0-9a-f]{40}(?![0-9a-z])/i)?.[0].toLowerCase();
  if (!address) return null;
  const words = text.toLowerCase().split(/[^a-z0-9.]+/);
  const chain = CHAINS.find((c) => c.aliases.some((a) => words.includes(a) || words.includes(`www.${a}`)));
  return { address, chain };
}

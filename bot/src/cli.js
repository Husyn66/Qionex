// Runs one check in the terminal, without Telegram: npm run check -- base 0x…
import { parseQuery } from './chains.js';
import { formatReport } from './format.js';
import { assess } from './rules.js';
import { createLookup } from './sources.js';

const query = parseQuery(process.argv.slice(2).join(' '));
if (!query?.chain) {
  console.error('Usage: npm run check -- <network> <0x address>');
  process.exit(1);
}
const data = await createLookup()(query.chain, query.address);
if (!data.goplus) {
  console.log('No token data found. This does not mean the token is safe.');
} else {
  console.log(formatReport({ ...query, token: data.goplus, result: assess(data, query.address) }).replace(/<\/?(b|i|code)>/g, ''));
}

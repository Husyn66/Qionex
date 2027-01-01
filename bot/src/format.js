const HEADLINES = {
  high: '🔴 <b>HIGH RISK</b>',
  caution: '🟡 <b>CAUTION</b>',
  insufficient: '⚪ <b>NOT ENOUGH DATA</b>',
  clear: '🟢 <b>NO MAJOR RED FLAGS FOUND</b>',
};

export const escapeHtml = (s) =>
  String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

// Token names are written by strangers: drop control and text-direction
// characters, and cap the length.
const cleanName = (s, max) =>
  [...String(s ?? '').replace(/[\p{C}\p{Zl}\p{Zp}]/gu, '').trim()].slice(0, max).join('');

const section = (title, items) =>
  items.length ? `\n<b>${title}</b>\n${items.map((i) => `• ${escapeHtml(i)}`).join('\n')}\n` : '';

export function formatReport({ token, address, chain, result }) {
  const name = cleanName(token.token_name, 40) || 'Unnamed token';
  const symbol = cleanName(token.token_symbol, 15);
  // <code> stops Telegram from turning a name like "claim-now.com" into a link.
  return [
    HEADLINES[result.verdict],
    `\n<code>${escapeHtml(symbol ? `${name} (${symbol})` : name)}</code> on ${chain.name}`,
    `\n<code>${address}</code>\n`,
    section('Serious problems', result.high),
    section('Be careful', result.warn),
    section('Looks fine', result.good),
    result.unknown.length ? `\n<b>Could not check</b>\n${escapeHtml(result.unknown.join('; '))}\n` : '',
    '\n<i>Automated check, not financial advice. A token can pass and still be a scam or lose its value.</i>',
  ].join('');
}

import { CHAINS, chainById, parseQuery } from './chains.js';
import { assess } from './rules.js';
import { formatReport } from './format.js';

const LIMIT = 6; // checks per user per minute
const MINUTE = 60_000;

const HELP = `<b>Check a token before you buy it</b>

Send me a contract address and I will explain the risks in plain English: whether you can sell it, what the owner can do, and whether the liquidity is locked.

Example: <code>base 0x…</code>
Networks: ${CHAINS.map((c) => c.name).join(', ')}
In groups: <code>/check base 0x…</code>

I will never ask for your seed phrase, private key or a wallet connection.
/privacy – what is stored`;

const PRIVACY = `<b>Privacy</b>

Stored: a scrambled ID, the dates of your first and latest check, and how many checks you made. This is used to count users.

Not stored: your name, your messages or the tokens you check.

Token addresses are sent to GoPlus and honeypot.is to run the check, without any information about you.`;

export function createBot({ call, lookup, stats, adminId, now = Date.now }) {
  const recent = new Map();

  function allowed(userId) {
    const times = (recent.get(userId) ?? []).filter((t) => now() - t < MINUTE);
    const ok = times.length < LIMIT;
    if (ok) times.push(now());
    recent.set(userId, times);
    if (recent.size > 5000) {
      for (const [id, ts] of recent) if (now() - ts.at(-1) >= MINUTE) recent.delete(id);
    }
    return ok;
  }

  const send = (chatId, text, extra = {}) =>
    call('sendMessage', {
      chat_id: chatId,
      text,
      parse_mode: 'HTML',
      link_preview_options: { is_disabled: true },
      ...extra,
    });

  async function check(chatId, userId, chain, address) {
    if (!allowed(userId)) return send(chatId, 'Too many checks. Please wait a minute and try again.');
    // The typing indicator is cosmetic.
    call('sendChatAction', { chat_id: chatId, action: 'typing' }).catch(() => {});

    let data;
    try {
      data = await lookup(chain, address);
    } catch (e) {
      console.error('Lookup failed:', e.message);
      return send(chatId, '⚠️ The check failed because a data service is not responding. This does <b>not</b> mean the token is safe. Please try again in a minute.');
    }
    if (!data.goplus) {
      return send(chatId, `⚪ No token data found for this address on ${chain.name}. This does <b>not</b> mean it is safe. Check that the network is right.`);
    }
    const result = assess(data, address);
    await send(chatId, formatReport({ token: data.goplus, address, chain, result }));
    stats.recordCheck(userId);
  }

  async function onMessage(msg) {
    const { text, chat, from } = msg;
    if (!text || !from || from.is_bot) return;
    const command = text.match(/^\/([a-z]+)(?:@\w+)?(?:\s|$)/i)?.[1].toLowerCase();
    if (chat.type !== 'private' && !command) return; // stay quiet in group chats

    if (command === 'start' || command === 'help') return send(chat.id, HELP);
    if (command === 'privacy') return send(chat.id, PRIVACY);
    if (command === 'stats') {
      if (!adminId || String(from.id) !== adminId || chat.type !== 'private') return;
      const s = stats.summary();
      return send(chat.id, `Users: ${s.total}\nActive, 7 days: ${s.active7}\nActive, 30 days: ${s.active30}\nCame back after a day: ${s.returning}\nChecks: ${s.checks}`);
    }
    if (command && command !== 'check') return;

    const query = parseQuery(text);
    if (!query) return send(chat.id, 'Please send a contract address. It starts with <code>0x</code> and has 42 characters.\nExample: <code>/check base 0x…</code>');
    if (query.chain) return check(chat.id, from.id, query.chain, query.address);

    const buttons = CHAINS.map((c) => ({ text: c.name, callback_data: `c:${c.id}:${query.address}` }));
    return send(chat.id, 'Which network is this token on?', {
      reply_markup: { inline_keyboard: [buttons.slice(0, 3), buttons.slice(3)] },
    });
  }

  async function onCallback(cb) {
    // Stops the button's loading animation. It fails on old buttons, harmlessly.
    call('answerCallbackQuery', { callback_query_id: cb.id }).catch(() => {});
    const [, id, address] = cb.data?.match(/^c:(\d+):(0x[0-9a-f]{40})$/) ?? [];
    const chain = chainById(id);
    if (chain && cb.message) return check(cb.message.chat.id, cb.from.id, chain, address);
  }

  return async function handle(update) {
    try {
      if (update.message) await onMessage(update.message);
      else if (update.callback_query) await onCallback(update.callback_query);
    } catch (e) {
      console.error('Update failed:', e.message);
    }
  };
}

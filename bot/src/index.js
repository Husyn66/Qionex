import { createBot } from './bot.js';
import { createLookup } from './sources.js';
import { Stats } from './stats.js';
import { createTelegram } from './telegram.js';

const token = process.env.TELEGRAM_BOT_TOKEN;
if (!token) {
  console.error('TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and fill it in.');
  process.exit(1);
}

const call = createTelegram(token);
const handle = createBot({
  call,
  lookup: createLookup(),
  stats: new Stats(process.env.STATS_FILE || 'data/stats.json', token),
  adminId: process.env.ADMIN_ID,
});

for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => process.exit(0));

let offset = 0;
let started = false;
for (;;) {
  try {
    if (!started) {
      const me = await call('getMe');
      await call('setMyCommands', {
        commands: [
          { command: 'check', description: 'Check a token: /check base 0x…' },
          { command: 'help', description: 'How to use this bot' },
          { command: 'privacy', description: 'What is stored' },
        ],
      });
      console.log(`Running as @${me.username}`);
      started = true;
    }
    const updates = await call(
      'getUpdates',
      { offset, timeout: 50, allowed_updates: ['message', 'callback_query'] },
      65_000,
    );
    for (const update of updates) {
      offset = update.update_id + 1;
      handle(update); // handles its own errors; one slow check must not block others
    }
  } catch (e) {
    console.error(e.message);
    if (e.code === 401 || e.code === 404) {
      console.error('Telegram rejected the bot token.');
      process.exit(1);
    }
    await new Promise((r) => setTimeout(r, 5000));
  }
}

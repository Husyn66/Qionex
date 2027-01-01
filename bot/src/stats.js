import { createHmac } from 'node:crypto';
import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

const DAY = 86_400_000;

/** Counts users by keyed hash, so the file holds no Telegram IDs or addresses. */
export class Stats {
  constructor(file, secret, now = Date.now) {
    this.file = file;
    this.secret = secret;
    this.now = now;
    this.users = {};
    try {
      this.users = JSON.parse(readFileSync(file, 'utf8')).users ?? {};
    } catch (e) {
      // A damaged file must stop the bot, or the next save would erase it.
      if (e.code !== 'ENOENT') throw e;
    }
  }

  recordCheck(userId) {
    const key = createHmac('sha256', this.secret).update(String(userId)).digest('hex').slice(0, 24);
    const user = (this.users[key] ??= { first: this.now(), last: 0, checks: 0 });
    user.last = this.now();
    user.checks += 1;
    mkdirSync(dirname(this.file), { recursive: true });
    writeFileSync(`${this.file}.tmp`, JSON.stringify({ users: this.users }));
    renameSync(`${this.file}.tmp`, this.file);
  }

  summary() {
    const all = Object.values(this.users);
    const since = (days) => all.filter((u) => this.now() - u.last < days * DAY).length;
    return {
      total: all.length,
      active7: since(7),
      active30: since(30),
      returning: all.filter((u) => u.last - u.first > DAY).length,
      checks: all.reduce((n, u) => n + u.checks, 0),
    };
  }
}

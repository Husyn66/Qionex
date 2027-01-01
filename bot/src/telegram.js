const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export class TelegramError extends Error {
  constructor(method, code, description) {
    super(`${method}: ${code} ${description}`);
    this.code = code;
  }
}

/** Minimal Bot API client. Errors never include the URL, which holds the token. */
export function createTelegram(token, fetchImpl = fetch) {
  return async function call(method, params = {}, timeoutMs = 15_000) {
    for (let attempt = 0; ; attempt++) {
      let body;
      try {
        const res = await fetchImpl(`https://api.telegram.org/bot${token}/${method}`, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(params),
          signal: AbortSignal.timeout(timeoutMs),
        });
        body = await res.json();
      } catch (e) {
        throw new TelegramError(method, 0, e.name);
      }
      if (body.ok) return body.result;
      const wait = body.parameters?.retry_after;
      if (wait && wait <= 30 && attempt < 2) {
        await sleep(wait * 1000);
        continue;
      }
      throw new TelegramError(method, body.error_code, body.description);
    }
  };
}

import {
  backButton,
  hapticFeedback,
  init,
  initData,
  isTMA,
  mainButton,
  miniApp,
  mockTelegramEnv,
  openLink,
  openTelegramLink,
  retrieveLaunchParams,
  retrieveRawInitData,
  swipeBehavior,
  themeParams,
  viewport,
} from '@telegram-apps/sdk-react';

let rawInitData = '';
let startParam: string | null = null;
let insideTelegram = false;

/** Dev helper: lets the app run in a normal browser (`npm run dev`) with a fake Telegram env. */
function mockForBrowser(): void {
  const dark = window.matchMedia?.('(prefers-color-scheme: dark)').matches;
  type Hex = `#${string}`;
  const theme: Record<string, Hex> = dark
    ? { bg_color: '#17212b', secondary_bg_color: '#0e1621', section_bg_color: '#17212b', text_color: '#f5f5f5',
        hint_color: '#708499', link_color: '#5eb5f7', button_color: '#0f9d58', button_text_color: '#ffffff',
        destructive_text_color: '#ec3942', header_bg_color: '#17212b', section_separator_color: '#0e1621' }
    : { bg_color: '#ffffff', secondary_bg_color: '#f2f3f5', section_bg_color: '#ffffff', text_color: '#111827',
        hint_color: '#8a8f98', link_color: '#0f9d58', button_color: '#0f9d58', button_text_color: '#ffffff',
        destructive_text_color: '#e5484d', header_bg_color: '#f2f3f5', section_separator_color: '#e5e7eb' };
  const devUserId = Number(import.meta.env.VITE_DEV_USER_ID ?? 1);
  const user = { id: devUserId, first_name: 'Dev', last_name: 'User', username: 'dev_user', language_code: 'ru' };
  mockTelegramEnv({
    launchParams: {
      tgWebAppThemeParams: theme,
      tgWebAppData: new URLSearchParams([
        ['user', JSON.stringify(user)],
        ['auth_date', String(Math.floor(Date.now() / 1000))],
        ['hash', 'dev'],
        ['signature', 'dev'],
      ]),
      tgWebAppVersion: '8.0',
      tgWebAppPlatform: 'tdesktop',
      tgWebAppStartParam: new URLSearchParams(location.search).get('startapp') ?? undefined,
    },
  });
}

// Browser development mode: `VITE_DEV_USER_ID=1 npm run dev` (backend needs DEV_AUTH_BYPASS=true).
const devBrowser =
  import.meta.env.DEV && !!import.meta.env.VITE_DEV_USER_ID && !location.hash.includes('tgWebAppData');

export function initTelegram(): void {
  insideTelegram = !devBrowser && isTMA();
  if (devBrowser) mockForBrowser();
  try {
    init();
  } catch (e) {
    console.warn('Telegram SDK init failed (opened outside Telegram?)', e);
    return;
  }
  const safe = (fn: () => void) => {
    try {
      fn();
    } catch (e) {
      console.warn(e);
    }
  };
  safe(() => backButton.mount.isAvailable() && backButton.mount());
  safe(() => mainButton.mount.isAvailable() && mainButton.mount());
  safe(() => {
    if (themeParams.mountSync.isAvailable()) themeParams.mountSync();
    if (themeParams.bindCssVars.isAvailable()) themeParams.bindCssVars();
  });
  safe(() => {
    if (miniApp.mountSync.isAvailable()) miniApp.mountSync();
    if (miniApp.bindCssVars.isAvailable()) miniApp.bindCssVars();
    if (miniApp.setHeaderColor.isAvailable()) miniApp.setHeaderColor('secondary_bg_color');
  });
  safe(() => {
    if (viewport.mount.isAvailable()) {
      void viewport.mount().then(() => {
        if (viewport.bindCssVars.isAvailable()) viewport.bindCssVars();
        if (viewport.expand.isAvailable()) viewport.expand();
      });
    }
  });
  safe(() => {
    if (swipeBehavior.mount.isAvailable()) swipeBehavior.mount();
    if (swipeBehavior.disableVertical.isAvailable()) swipeBehavior.disableVertical();
  });
  safe(() => initData.restore());
  safe(() => {
    rawInitData = retrieveRawInitData() ?? '';
  });
  safe(() => {
    startParam = (retrieveLaunchParams().tgWebAppStartParam as string | undefined) ?? null;
  });
  safe(() => miniApp.ready.isAvailable() && miniApp.ready());
}

export function getAuthHeader(): string {
  if (devBrowser) return `dev ${import.meta.env.VITE_DEV_USER_ID}`;
  return `tma ${rawInitData}`;
}

export const getStartParam = () => startParam;
export const isInsideTelegram = () => insideTelegram;

export const haptic = {
  tap: () => hapticFeedback.impactOccurred.isAvailable() && hapticFeedback.impactOccurred('light'),
  medium: () => hapticFeedback.impactOccurred.isAvailable() && hapticFeedback.impactOccurred('medium'),
  select: () => hapticFeedback.selectionChanged.isAvailable() && hapticFeedback.selectionChanged(),
  success: () => hapticFeedback.notificationOccurred.isAvailable() && hapticFeedback.notificationOccurred('success'),
  error: () => hapticFeedback.notificationOccurred.isAvailable() && hapticFeedback.notificationOccurred('error'),
  warning: () => hapticFeedback.notificationOccurred.isAvailable() && hapticFeedback.notificationOccurred('warning'),
};

export function openTelegramChat(username: string): void {
  const url = `https://t.me/${username.replace(/^@/, '')}`;
  haptic.medium();
  if (openTelegramLink.isAvailable()) openTelegramLink(url);
  else window.open(url, '_blank');
}

export function openExternal(url: string): void {
  if (openLink.isAvailable()) openLink(url);
  else window.open(url, '_blank', 'noopener');
}

export { backButton, mainButton };

import { useEffect, useRef } from 'react';
import { isInsideTelegram, mainButton } from '@/lib/telegram';

interface Options {
  text: string;
  onClick: () => void;
  visible?: boolean;
  enabled?: boolean;
  loading?: boolean;
}

/** Binds Telegram's native MainButton. Falls back to `false` so callers can render an in-page button. */
export function useMainButton({ text, onClick, visible = true, enabled = true, loading = false }: Options): boolean {
  const handler = useRef(onClick);
  handler.current = onClick;
  const available = isInsideTelegram() && mainButton.isMounted();

  useEffect(() => {
    if (!available) return;
    const off = mainButton.onClick(() => handler.current());
    return () => {
      off();
      mainButton.setParams({ isVisible: false, isLoaderVisible: false });
    };
  }, [available]);

  useEffect(() => {
    if (!available) return;
    mainButton.setParams({
      text,
      isVisible: visible,
      isEnabled: enabled && !loading,
      isLoaderVisible: loading,
      hasShineEffect: false,
    });
  }, [available, text, visible, enabled, loading]);

  return available;
}

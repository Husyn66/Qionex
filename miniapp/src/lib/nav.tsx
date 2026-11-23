import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { backButton, haptic } from './telegram';

export type Tab = 'services' | 'board' | 'trips' | 'profile';

export type Screen =
  | { name: 'service'; id: number }
  | { name: 'listing'; id: number }
  | { name: 'trip'; id: number }
  | { name: 'service-form'; id?: number }
  | { name: 'listing-form'; id?: number; group?: 'job' | 'housing' }
  | { name: 'trip-form' }
  | { name: 'settings' }
  | { name: 'admin' };

interface Nav {
  tab: Tab;
  stack: Screen[];
  setTab: (tab: Tab) => void;
  push: (screen: Screen) => void;
  pop: () => void;
  reset: () => void;
}

const NavContext = createContext<Nav | null>(null);

export function NavProvider({ children, initial }: { children: ReactNode; initial?: { tab?: Tab; stack?: Screen[] } }) {
  const [tab, setTabState] = useState<Tab>(initial?.tab ?? 'services');
  const [stack, setStack] = useState<Screen[]>(initial?.stack ?? []);

  const push = useCallback((screen: Screen) => {
    haptic.tap();
    setStack((s) => [...s, screen]);
    window.scrollTo({ top: 0 });
  }, []);
  const pop = useCallback(() => setStack((s) => s.slice(0, -1)), []);
  const reset = useCallback(() => setStack([]), []);
  const setTab = useCallback((t: Tab) => {
    haptic.select();
    setStack([]);
    setTabState(t);
    window.scrollTo({ top: 0 });
  }, []);

  // Native Telegram BackButton mirrors the screen stack.
  useEffect(() => {
    if (!backButton.isMounted()) return;
    if (stack.length > 0) backButton.show();
    else backButton.hide();
    const off = backButton.onClick(() => setStack((s) => s.slice(0, -1)));
    return off;
  }, [stack.length]);

  const value = useMemo(() => ({ tab, stack, setTab, push, pop, reset }), [tab, stack, setTab, push, pop, reset]);
  return <NavContext.Provider value={value}>{children}</NavContext.Provider>;
}

export function useNav(): Nav {
  const ctx = useContext(NavContext);
  if (!ctx) throw new Error('useNav outside NavProvider');
  return ctx;
}

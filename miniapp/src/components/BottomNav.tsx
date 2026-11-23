import { Briefcase, Plane, Store, UserRound } from 'lucide-react';
import { type Tab, useNav } from '@/lib/nav';
import { cx } from './ui';

const TABS: { id: Tab; label: string; icon: typeof Store }[] = [
  { id: 'services', label: 'Услуги', icon: Store },
  { id: 'board', label: 'Объявления', icon: Briefcase },
  { id: 'trips', label: 'Попутчики', icon: Plane },
  { id: 'profile', label: 'Профиль', icon: UserRound },
];

export function BottomNav() {
  const { tab, setTab, stack } = useNav();
  if (stack.length > 0) return null;
  return (
    <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-sep bg-card/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl">
      <div className="mx-auto grid max-w-xl grid-cols-4">
        {TABS.map(({ id, label, icon: Icon }) => {
          const active = id === tab;
          return (
            <button key={id} type="button" onClick={() => setTab(id)}
              className={cx('flex flex-col items-center gap-0.5 pb-2 pt-2.5 text-[11px] font-medium transition-colors', active ? 'text-accent' : 'text-hint')}>
              <Icon size={23} strokeWidth={active ? 2.4 : 1.9} className={cx('transition-transform', active && 'scale-110')} />
              <span className="leading-tight">{label}</span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}

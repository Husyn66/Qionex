import { BadgeCheck, Inbox, Loader2, RefreshCw, Star } from 'lucide-react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { mediaUrl } from '@/lib/api';
import { displayName } from '@/lib/format';
import { MODERATION_STATUS } from '@/lib/labels';
import type { ModerationStatus, UserPublic } from '@/lib/types';

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ');
}

export function Card({ children, className, onClick }: { children: ReactNode; className?: string; onClick?: () => void }) {
  return (
    <div
      onClick={onClick}
      className={cx('rounded-2xl bg-card p-4 shadow-[0_1px_2px_rgba(0,0,0,0.04)]', onClick && 'tap cursor-pointer', className)}
    >
      {children}
    </div>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-2 mt-5 flex items-center justify-between px-1">
      <h2 className="text-[13px] font-semibold uppercase tracking-wide text-hint">{children}</h2>
      {action}
    </div>
  );
}

export function Chip({ active, children, onClick }: { active?: boolean; children: ReactNode; onClick?: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cx(
        'tap shrink-0 whitespace-nowrap rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors',
        active ? 'bg-accent text-accent-fg' : 'bg-card text-fg',
      )}
    >
      {children}
    </button>
  );
}

export function Pill({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium', className)}>{children}</span>;
}

export function StatusBadge({ status }: { status: ModerationStatus }) {
  const s = MODERATION_STATUS[status];
  return <Pill className={s.tone}>{s.label}</Pill>;
}

export function Stars({ value, size = 14 }: { value: number; size?: number }) {
  return (
    <span className="inline-flex items-center gap-0.5">
      {[1, 2, 3, 4, 5].map((i) => (
        <Star key={i} size={size} className={i <= Math.round(value) ? 'fill-amber-400 text-amber-400' : 'text-hint/40'} />
      ))}
    </span>
  );
}

export function Avatar({ user, size = 40 }: { user: Pick<UserPublic, 'first_name' | 'last_name' | 'username' | 'photo_url'>; size?: number }) {
  const name = displayName(user);
  const initials = name.split(' ').map((p) => p[0]).slice(0, 2).join('').toUpperCase();
  const hue = [...name].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
  if (user.photo_url) {
    return <img src={mediaUrl(user.photo_url)} alt="" className="shrink-0 rounded-full object-cover" style={{ width: size, height: size }} />;
  }
  return (
    <div
      className="flex shrink-0 items-center justify-center rounded-full font-semibold text-white"
      style={{ width: size, height: size, fontSize: size * 0.38, background: `linear-gradient(135deg, hsl(${hue} 65% 55%), hsl(${(hue + 40) % 360} 65% 45%))` }}
    >
      {initials || '🙂'}
    </div>
  );
}

export function Verified({ size = 16 }: { size?: number }) {
  return <BadgeCheck size={size} className="inline shrink-0 fill-accent text-card" aria-label="Проверенный" />;
}

export function Button({
  children, variant = 'primary', loading, className, ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'danger' | 'ghost'; loading?: boolean }) {
  const styles = {
    primary: 'bg-accent text-accent-fg',
    secondary: 'bg-accent/12 text-accent',
    danger: 'bg-danger/12 text-danger',
    ghost: 'bg-transparent text-link',
  }[variant];
  return (
    <button
      {...props}
      disabled={props.disabled || loading}
      className={cx('tap inline-flex h-12 items-center justify-center gap-2 rounded-xl px-4 text-[15px] font-semibold disabled:opacity-50', styles, className)}
    >
      {loading && <Loader2 size={18} className="animate-spin" />}
      {children}
    </button>
  );
}

export function EmptyState({ title, text, action }: { title: string; text?: string; action?: ReactNode }) {
  return (
    <div className="animate-fade-up flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-card text-hint">
        <Inbox size={26} />
      </div>
      <div className="text-[17px] font-semibold">{title}</div>
      {text && <div className="mt-1 text-sm text-hint">{text}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <div className="text-[17px] font-semibold">Не удалось загрузить</div>
      <div className="mt-1 text-sm text-hint">{error instanceof Error ? error.message : 'Проверьте соединение'}</div>
      {onRetry && (
        <Button variant="secondary" className="mt-4 h-10" onClick={onRetry}>
          <RefreshCw size={16} /> Повторить
        </Button>
      )}
    </div>
  );
}

export function Header({ title, subtitle, right }: { title: string; subtitle?: ReactNode; right?: ReactNode }) {
  return (
    <header className="flex items-end justify-between px-4 pb-2 pt-4">
      <div>
        <h1 className="text-[28px] font-bold leading-tight tracking-tight">{title}</h1>
        {subtitle && <div className="mt-0.5 text-sm text-hint">{subtitle}</div>}
      </div>
      {right}
    </header>
  );
}

export function Divider() {
  return <div className="my-3 h-px bg-sep" />;
}

export function InfoRow({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="flex items-start gap-3 py-2">
      <div className="mt-0.5 text-hint">{icon}</div>
      <div className="min-w-0 flex-1">
        <div className="text-xs text-hint">{label}</div>
        <div className="break-words text-[15px]">{children}</div>
      </div>
    </div>
  );
}

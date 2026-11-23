import type { InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from 'react';
import { haptic } from '@/lib/telegram';
import { cx } from './ui';

export function Label({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="mb-1.5 flex items-baseline justify-between px-1">
      <span className="text-[13px] font-medium text-hint">{children}</span>
      {hint && <span className="text-xs text-hint">{hint}</span>}
    </div>
  );
}

export function TextField({ label, hint, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: ReactNode }) {
  return (
    <label className="block">
      <Label hint={hint}>{label}</Label>
      <input {...props} className={cx('h-12 w-full rounded-xl bg-card px-3.5 text-[15px] outline-none placeholder:text-hint/70 focus:ring-2 focus:ring-accent/40', props.className)} />
    </label>
  );
}

export function TextArea({ label, hint, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; hint?: ReactNode }) {
  return (
    <label className="block">
      <Label hint={hint}>{label}</Label>
      <textarea {...props} className="min-h-28 w-full resize-none rounded-xl bg-card px-3.5 py-3 text-[15px] outline-none placeholder:text-hint/70 focus:ring-2 focus:ring-accent/40" />
    </label>
  );
}

export function Segmented<T extends string>({ value, options, onChange }: {
  value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="flex rounded-xl bg-card p-1">
      {options.map((o) => (
        <button key={o.value} type="button" onClick={() => { haptic.select(); onChange(o.value); }}
          className={cx('flex-1 rounded-lg py-2 text-sm font-semibold transition-colors', value === o.value ? 'bg-accent text-accent-fg shadow-sm' : 'text-hint')}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function ChoiceGrid<T extends string>({ value, options, onChange, multiple }: {
  value: T[]; options: { value: T; label: string; emoji?: string }[]; onChange: (v: T[]) => void; multiple?: boolean;
}) {
  const toggle = (v: T) => {
    haptic.select();
    if (!multiple) return onChange([v]);
    onChange(value.includes(v) ? value.filter((x) => x !== v) : [...value, v]);
  };
  return (
    <div className="grid grid-cols-2 gap-2">
      {options.map((o) => {
        const active = value.includes(o.value);
        return (
          <button key={o.value} type="button" onClick={() => toggle(o.value)}
            className={cx('tap flex h-12 items-center gap-2 rounded-xl px-3 text-left text-sm font-medium ring-2 transition-colors',
              active ? 'bg-accent/10 ring-accent' : 'bg-card ring-transparent')}>
            {o.emoji && <span className="text-lg">{o.emoji}</span>}
            <span className="truncate">{o.label}</span>
          </button>
        );
      })}
    </div>
  );
}

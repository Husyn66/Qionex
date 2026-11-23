import { PERIODS } from './labels';
import type { CityShort, CountryShort, UserPublic } from './types';

const nf = new Intl.NumberFormat('ru-RU');

export function price(min: number | null, max: number | null, currency: string, period = 'month'): string | null {
  if (min == null && max == null) return null;
  const suffix = `${currency}${PERIODS[period] ?? ''}`;
  if (min != null && max != null && min !== max) return `${nf.format(min)}–${nf.format(max)} ${suffix}`;
  if (min == null && max != null) return `до ${nf.format(max)} ${suffix}`;
  return `${nf.format((min ?? max) as number)} ${suffix}`;
}

export function place(country: CountryShort, city: CityShort | null): string {
  return city ? `${country.flag} ${city.name_ru}` : `${country.flag} ${country.name_ru}`;
}

export function displayName(user: Pick<UserPublic, 'first_name' | 'last_name' | 'username'>): string {
  return [user.first_name, user.last_name].filter(Boolean).join(' ') || (user.username ? `@${user.username}` : 'Земляк');
}

export function dateShort(iso: string): string {
  return new Date(iso).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' });
}

export function dateLong(iso: string): string {
  return new Date(iso).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', weekday: 'short' });
}

export function ago(iso: string): string {
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return 'только что';
  if (diff < 3600) return `${Math.floor(diff / 60)} мин назад`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} ч назад`;
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)} дн назад`;
  return dateShort(iso);
}

export function daysUntil(isoDate: string): number {
  const d = new Date(`${isoDate}T00:00:00`);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((d.getTime() - today.getTime()) / 86400000);
}

export function plural(n: number, one: string, few: string, many: string): string {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return few;
  return many;
}

export function storage<T>(key: string, fallback: T): { get: () => T; set: (v: T) => void } {
  return {
    get: () => {
      try {
        const raw = localStorage.getItem(key);
        return raw ? (JSON.parse(raw) as T) : fallback;
      } catch {
        return fallback;
      }
    },
    set: (v: T) => {
      try {
        localStorage.setItem(key, JSON.stringify(v));
      } catch {
        /* storage unavailable (private mode) — ignore */
      }
    },
  };
}

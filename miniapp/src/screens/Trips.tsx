import { useInfiniteQuery } from '@tanstack/react-query';
import { ArrowLeftRight, ArrowRight, CalendarDays, Plus } from 'lucide-react';
import { useState } from 'react';
import { GeoField } from '@/components/Geo';
import { ListSkeleton } from '@/components/Skeleton';
import { Button, Card, Chip, EmptyState, ErrorState, Header, Pill, Verified } from '@/components/ui';
import { api } from '@/lib/api';
import { dateLong, daysUntil, displayName, plural } from '@/lib/format';
import { CARRY, TRIP_STATUS } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import { haptic } from '@/lib/telegram';
import type { Trip, TripCarry } from '@/lib/types';
import { LoadMore } from './shared';

interface Route { fc: number | null; fci: number | null; tc: number | null; tci: number | null }

export function TripsScreen() {
  const { push } = useNav();
  const [route, setRoute] = useState<Route>({ fc: null, fci: null, tc: null, tci: null });
  const [both, setBoth] = useState(true);
  const [carry, setCarry] = useState<TripCarry | null>(null);
  const feed = useInfiniteQuery({
    queryKey: ['trips', route, both, carry],
    queryFn: ({ pageParam }) => api.trips({
      from_country_id: route.fc, from_city_id: route.fci, to_country_id: route.tc, to_city_id: route.tci,
      both_directions: both, carry, offset: pageParam, limit: 20,
    }),
    initialPageParam: 0,
    getNextPageParam: (last) => (last.offset + last.limit < last.total ? last.offset + last.limit : undefined),
  });
  const items = feed.data?.pages.flatMap((p) => p.items) ?? [];
  const swap = () => { haptic.select(); setRoute({ fc: route.tc, fci: route.tci, tc: route.fc, tci: route.fci }); };

  return (
    <div className="pb-safe">
      <Header title="Попутчики и посылки" subtitle="Кто летит — тот и поможет"
        right={<button type="button" onClick={() => push({ name: 'trip-form' })} className="tap mb-1 rounded-full bg-accent p-2 text-accent-fg" aria-label="Добавить"><Plus size={20} /></button>} />
      <div className="mx-4 mt-1 space-y-3 rounded-2xl bg-card/60 p-3">
        <GeoField label="Откуда" includeOrigin countryId={route.fc} cityId={route.fci} onChange={(c, ci) => setRoute({ ...route, fc: c, fci: ci })} />
        <div className="flex items-center justify-between">
          <button type="button" onClick={swap} className="tap inline-flex items-center gap-1.5 text-sm font-semibold text-link"><ArrowLeftRight size={16} /> Поменять</button>
          <label className="flex items-center gap-2 text-sm text-hint">
            <input type="checkbox" checked={both} onChange={(e) => setBoth(e.target.checked)} className="h-4 w-4 accent-[var(--app-accent)]" />
            в обе стороны
          </label>
        </div>
        <GeoField label="Куда" includeOrigin countryId={route.tc} cityId={route.tci} onChange={(c, ci) => setRoute({ ...route, tc: c, tci: ci })} />
      </div>
      <div className="no-scrollbar flex gap-2 overflow-x-auto px-4 py-3">
        <Chip active={carry == null} onClick={() => setCarry(null)}>Все</Chip>
        {(Object.keys(CARRY) as TripCarry[]).map((c) => <Chip key={c} active={carry === c} onClick={() => setCarry(c)}>{CARRY[c].emoji} {CARRY[c].label}</Chip>)}
      </div>
      <div className="space-y-2.5 px-4">
        {feed.isLoading ? <ListSkeleton count={4} /> : feed.isError ? <ErrorState error={feed.error} onRetry={() => feed.refetch()} /> : items.length === 0 ? (
          <EmptyState title="Пока никто не летит" text="Расскажите о своей поездке — земляки попросят взять документы или посылку"
            action={<Button className="h-10" onClick={() => push({ name: 'trip-form' })}>Я лечу</Button>} />
        ) : (
          <>
            {items.map((t) => <TripCard key={t.id} trip={t} onClick={() => push({ name: 'trip', id: t.id })} />)}
            <LoadMore query={feed} />
          </>
        )}
      </div>
    </div>
  );
}

export function TripCard({ trip: t, onClick }: { trip: Trip; onClick: () => void }) {
  const days = daysUntil(t.departure_date);
  const status = TRIP_STATUS[t.trip_status];
  return (
    <Card onClick={onClick} className="animate-fade-up">
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <div className="text-[12px] text-hint">{t.from_country.flag} {t.from_country.name_ru}</div>
          <div className="truncate text-[17px] font-bold">{t.from_city?.name_ru ?? t.from_country.name_ru}</div>
        </div>
        <div className="flex flex-col items-center text-accent"><ArrowRight size={22} /></div>
        <div className="min-w-0 flex-1 text-right">
          <div className="text-[12px] text-hint">{t.to_country.flag} {t.to_country.name_ru}</div>
          <div className="truncate text-[17px] font-bold">{t.to_city?.name_ru ?? t.to_country.name_ru}</div>
        </div>
      </div>
      <div className="mt-3 flex items-center gap-2 text-sm">
        <CalendarDays size={15} className="text-hint" />
        <span className="font-medium">{dateLong(t.departure_date)}</span>
        <span className="text-hint">{days === 0 ? '· сегодня' : days > 0 ? `· через ${days} ${plural(days, 'день', 'дня', 'дней')}` : ''}</span>
        <Pill className={`ml-auto ${status.tone}`}>{status.label}</Pill>
      </div>
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        {t.carry.map((c) => <Pill key={c} className="bg-bg text-fg">{CARRY[c].emoji} {CARRY[c].label}</Pill>)}
        {t.capacity_kg && <Pill className="bg-bg text-fg">⚖️ до {Number(t.capacity_kg)} кг</Pill>}
        <span className="ml-auto flex items-center gap-1 text-[12px] text-hint">{displayName(t.owner)} {t.owner.is_verified && <Verified size={13} />} · 🌟{t.owner.karma}</span>
      </div>
    </Card>
  );
}

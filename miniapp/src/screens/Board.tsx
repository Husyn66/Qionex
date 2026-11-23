import { useInfiniteQuery } from '@tanstack/react-query';
import { Plus, Search, SlidersHorizontal } from 'lucide-react';
import { useDeferredValue, useState } from 'react';
import { GeoBar } from '@/components/Geo';
import { Sheet } from '@/components/Sheet';
import { ListSkeleton } from '@/components/Skeleton';
import { Segmented, TextField } from '@/components/Field';
import { Button, Card, Chip, EmptyState, ErrorState, Header, Pill } from '@/components/ui';
import { api, mediaUrl } from '@/lib/api';
import { ago, place, price } from '@/lib/format';
import { useGeo } from '@/lib/geo';
import { CURRENCIES, LISTING_KINDS } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import type { Listing, ListingKind } from '@/lib/types';
import { LoadMore } from './shared';

type Group = 'job' | 'housing';
const KINDS: Record<Group, ListingKind[]> = { job: ['job_vacancy', 'job_resume'], housing: ['housing_offer', 'housing_request'] };

export function BoardScreen() {
  const { countryId, cityId } = useGeo();
  const { push } = useNav();
  const [group, setGroup] = useState<Group>('job');
  const [kind, setKind] = useState<ListingKind | null>(null);
  const [q, setQ] = useState('');
  const [filters, setFilters] = useState<{ min: string; max: string; currency: string }>({ min: '', max: '', currency: '' });
  const [filterOpen, setFilterOpen] = useState(false);
  const query = useDeferredValue(q.trim());
  const kinds = kind ? [kind] : KINDS[group];
  const feed = useInfiniteQuery({
    queryKey: ['listings', countryId, cityId, kinds, query, filters],
    queryFn: ({ pageParam }) => api.listings({
      kind: kinds, country_id: countryId, city_id: cityId, q: query || undefined, offset: pageParam, limit: 20,
      price_min: filters.min ? Number(filters.min) : undefined, price_max: filters.max ? Number(filters.max) : undefined,
      currency: filters.currency || undefined,
    }),
    initialPageParam: 0,
    getNextPageParam: (last) => (last.offset + last.limit < last.total ? last.offset + last.limit : undefined),
  });
  const items = feed.data?.pages.flatMap((p) => p.items) ?? [];
  const activeFilters = Number(!!filters.min) + Number(!!filters.max) + Number(!!filters.currency);

  return (
    <div className="pb-safe">
      <Header title="Работа и жильё" subtitle="Вакансии, резюме, аренда"
        right={<button type="button" onClick={() => push({ name: 'listing-form', group })} className="tap mb-1 rounded-full bg-accent p-2 text-accent-fg" aria-label="Добавить"><Plus size={20} /></button>} />
      <div className="px-4 pt-1">
        <Segmented value={group} onChange={(g) => { setGroup(g); setKind(null); }} options={[{ value: 'job', label: '💼 Работа' }, { value: 'housing', label: '🏠 Жильё' }]} />
      </div>
      <div className="flex gap-2 px-4 pt-3">
        <label className="flex h-11 flex-1 items-center gap-2 rounded-xl bg-card px-3 text-hint">
          <Search size={18} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={group === 'job' ? 'Повар, водитель, IT…' : 'Комната, студия…'} className="h-full flex-1 bg-transparent text-[15px] text-fg outline-none placeholder:text-hint/70" />
        </label>
        <button type="button" onClick={() => setFilterOpen(true)} className="tap relative flex h-11 w-11 items-center justify-center rounded-xl bg-card text-fg" aria-label="Фильтры">
          <SlidersHorizontal size={19} />
          {activeFilters > 0 && <span className="absolute -right-1 -top-1 flex h-5 w-5 items-center justify-center rounded-full bg-accent text-[11px] font-bold text-accent-fg">{activeFilters}</span>}
        </button>
      </div>
      <GeoBar />
      <div className="flex gap-2 px-4 pb-2">
        <Chip active={kind == null} onClick={() => setKind(null)}>Все</Chip>
        {KINDS[group].map((k) => <Chip key={k} active={kind === k} onClick={() => setKind(k)}>{LISTING_KINDS[k].emoji} {LISTING_KINDS[k].short}</Chip>)}
      </div>
      <div className="space-y-2.5 px-4 pt-1">
        {feed.isLoading ? <ListSkeleton /> : feed.isError ? <ErrorState error={feed.error} onRetry={() => feed.refetch()} /> : items.length === 0 ? (
          <EmptyState title="Объявлений не найдено" text="Измените фильтры или разместите своё"
            action={<Button className="h-10" onClick={() => push({ name: 'listing-form', group })}>Разместить</Button>} />
        ) : (
          <>
            {items.map((l) => <ListingCard key={l.id} listing={l} onClick={() => push({ name: 'listing', id: l.id })} />)}
            <LoadMore query={feed} />
          </>
        )}
      </div>
      <Sheet open={filterOpen} onClose={() => setFilterOpen(false)} title={group === 'job' ? 'Зарплата' : 'Бюджет'}>
        <FilterForm initial={filters} onApply={(v) => { setFilters(v); setFilterOpen(false); }} />
      </Sheet>
    </div>
  );
}

function FilterForm({ initial, onApply }: { initial: { min: string; max: string; currency: string }; onApply: (v: { min: string; max: string; currency: string }) => void }) {
  const [v, setV] = useState(initial);
  return (
    <div className="space-y-4 pb-2">
      <div className="grid grid-cols-2 gap-2">
        <TextField label="От" inputMode="numeric" value={v.min} onChange={(e) => setV({ ...v, min: e.target.value.replace(/\D/g, '') })} placeholder="0" />
        <TextField label="До" inputMode="numeric" value={v.max} onChange={(e) => setV({ ...v, max: e.target.value.replace(/\D/g, '') })} placeholder="∞" />
      </div>
      <div className="flex flex-wrap gap-2">
        <Chip active={!v.currency} onClick={() => setV({ ...v, currency: '' })}>Любая валюта</Chip>
        {CURRENCIES.map((c) => <Chip key={c} active={v.currency === c} onClick={() => setV({ ...v, currency: c })}>{c}</Chip>)}
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Button variant="secondary" onClick={() => onApply({ min: '', max: '', currency: '' })}>Сбросить</Button>
        <Button onClick={() => onApply(v)}>Показать</Button>
      </div>
    </div>
  );
}

export function ListingCard({ listing: l, onClick }: { listing: Listing; onClick: () => void }) {
  const k = LISTING_KINDS[l.kind];
  const p = price(l.price_min, l.price_max, l.currency, l.price_period);
  return (
    <Card onClick={onClick} className="animate-fade-up">
      <div className="flex gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 text-[12px] font-medium text-hint">
            <span>{k.emoji} {k.label}</span><span>·</span><span>{place(l.country, l.city)}</span>
          </div>
          <div className="mt-1 line-clamp-2 text-[16px] font-semibold leading-snug">{l.title}</div>
          {p && <div className="mt-1 text-[15px] font-bold text-accent">{p}</div>}
          <div className="mt-1.5 flex items-center gap-2 text-[12px] text-hint">
            <span>{ago(l.published_at ?? l.created_at)}</span>
            {l.owner.is_verified && <Pill className="bg-accent/10 text-accent">✓ Проверенный</Pill>}
          </div>
        </div>
        {l.photo_url && <img src={mediaUrl(l.photo_url)} alt="" className="h-20 w-20 shrink-0 rounded-xl object-cover" />}
      </div>
    </Card>
  );
}

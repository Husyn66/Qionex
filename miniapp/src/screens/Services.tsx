import { useInfiniteQuery } from '@tanstack/react-query';
import { Plus, Search } from 'lucide-react';
import { useDeferredValue, useState } from 'react';
import { GeoBar } from '@/components/Geo';
import { ListSkeleton } from '@/components/Skeleton';
import { Button, Card, Chip, EmptyState, ErrorState, Header, Pill, Stars, Verified } from '@/components/ui';
import { api, mediaUrl } from '@/lib/api';
import { place } from '@/lib/format';
import { useGeo } from '@/lib/geo';
import { SERVICE_CATEGORIES } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import type { Service } from '@/lib/types';
import { LoadMore } from './shared';

export function ServicesScreen() {
  const { countryId, cityId } = useGeo();
  const { push } = useNav();
  const [category, setCategory] = useState<string | null>(null);
  const [q, setQ] = useState('');
  const query = useDeferredValue(q.trim());
  const feed = useInfiniteQuery({
    queryKey: ['services', countryId, cityId, category, query],
    queryFn: ({ pageParam }) => api.services({ country_id: countryId, city_id: cityId, category, q: query || undefined, offset: pageParam, limit: 20 }),
    initialPageParam: 0,
    getNextPageParam: (last) => (last.offset + last.limit < last.total ? last.offset + last.limit : undefined),
  });
  const items = feed.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div className="pb-safe">
      <Header title="Услуги и бизнес" subtitle="Проверенные свои — по всему миру"
        right={<button type="button" onClick={() => push({ name: 'service-form' })} className="tap mb-1 rounded-full bg-accent p-2 text-accent-fg" aria-label="Добавить"><Plus size={20} /></button>} />
      <div className="px-4 pt-1">
        <label className="flex h-11 items-center gap-2 rounded-xl bg-card px-3 text-hint">
          <Search size={18} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Юрист, перевод, карго…" className="h-full flex-1 bg-transparent text-[15px] text-fg outline-none placeholder:text-hint/70" />
        </label>
      </div>
      <GeoBar />
      <div className="no-scrollbar flex gap-2 overflow-x-auto px-4 pb-2">
        <Chip active={category == null} onClick={() => setCategory(null)}>Все</Chip>
        {Object.entries(SERVICE_CATEGORIES).map(([key, c]) => (
          <Chip key={key} active={category === key} onClick={() => setCategory(key)}>{c.emoji} {c.label}</Chip>
        ))}
      </div>
      <div className="space-y-2.5 px-4 pt-1">
        {feed.isLoading ? <ListSkeleton /> : feed.isError ? <ErrorState error={feed.error} onRetry={() => feed.refetch()} /> : items.length === 0 ? (
          <EmptyState title="Пока никого нет" text="Станьте первым специалистом в этом городе"
            action={<Button className="h-10" onClick={() => push({ name: 'service-form' })}>Добавить карточку</Button>} />
        ) : (
          <>
            {items.map((s) => <ServiceCard key={s.id} service={s} onClick={() => push({ name: 'service', id: s.id })} />)}
            <LoadMore query={feed} />
          </>
        )}
      </div>
    </div>
  );
}

function ServiceCard({ service: s, onClick }: { service: Service; onClick: () => void }) {
  const cat = SERVICE_CATEGORIES[s.category] ?? SERVICE_CATEGORIES.other;
  const rating = Number(s.rating_avg);
  return (
    <Card onClick={onClick} className="animate-fade-up">
      <div className="flex gap-3">
        {s.photo_url ? (
          <img src={mediaUrl(s.photo_url)} alt="" className="h-14 w-14 shrink-0 rounded-xl object-cover" />
        ) : (
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-xl bg-accent/10 text-2xl">{cat.emoji}</div>
        )}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1">
            <div className="truncate text-[16px] font-semibold">{s.name}</div>
            {s.is_verified && <Verified />}
          </div>
          <div className="mt-0.5 text-[13px] text-hint">{cat.label} · {place(s.country, s.city)}</div>
          <div className="mt-1.5 flex items-center gap-2">
            {s.rating_count > 0 ? (
              <>
                <Stars value={rating} size={13} />
                <span className="text-[13px] font-semibold">{rating.toFixed(1)}</span>
                <span className="text-[13px] text-hint">({s.rating_count})</span>
              </>
            ) : <Pill className="bg-accent/10 text-accent">Новый</Pill>}
            <span className="ml-auto text-[12px] font-medium text-amber-500">🌟 {s.owner.karma}</span>
          </div>
        </div>
      </div>
    </Card>
  );
}

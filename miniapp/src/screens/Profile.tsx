import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Check, ChevronRight, MapPin, Settings, ShieldCheck, Sparkles, X } from 'lucide-react';
import { useState } from 'react';
import { Segmented } from '@/components/Field';
import { ListSkeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toast';
import { Avatar, Button, Card, EmptyState, ErrorState, Pill, SectionTitle, StatusBadge, Verified } from '@/components/ui';
import { useMe, useMeta, useMyContent } from '@/hooks/queries';
import { api } from '@/lib/api';
import { ago, dateShort, displayName, price } from '@/lib/format';
import { LISTING_KINDS, SERVICE_CATEGORIES } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import type { Deal } from '@/lib/types';

export function ProfileScreen() {
  const { data: me, isLoading, error, refetch } = useMe();
  const { data: meta } = useMeta();
  const { push } = useNav();
  const [tab, setTab] = useState<'content' | 'deals'>('content');
  if (isLoading) return <div className="p-4"><ListSkeleton count={3} /></div>;
  if (error || !me) return <ErrorState error={error} onRetry={() => refetch()} />;
  const threshold = meta?.verified_karma_threshold ?? 25;
  const progress = Math.min(100, Math.round((me.karma / threshold) * 100));

  return (
    <div className="pb-safe animate-fade-up space-y-3 p-4">
      <div className="flex items-center gap-4 pt-2">
        <Avatar user={me} size={68} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 truncate text-[22px] font-bold">{displayName(me)} {me.is_verified && <Verified size={20} />}</div>
          {me.username && <div className="text-sm text-hint">@{me.username}</div>}
          <button type="button" onClick={() => push({ name: 'settings' })} className="tap mt-1 inline-flex items-center gap-1 text-left text-sm font-medium text-link">
            <MapPin size={14} />{me.country ? `${me.country.flag} ${me.city?.name_ru ?? me.country.name_ru}` : 'Укажите страну пребывания'}
          </button>
        </div>
        <button type="button" onClick={() => push({ name: 'settings' })} className="tap rounded-full bg-card p-2.5 text-hint" aria-label="Настройки"><Settings size={20} /></button>
      </div>

      <div className="rounded-3xl bg-gradient-to-br from-amber-400 to-orange-500 p-5 text-white shadow-lg shadow-orange-500/20">
        <div className="flex items-center justify-between">
          <div className="text-sm font-medium opacity-90">Карма земляка</div>
          <Sparkles size={20} />
        </div>
        <div className="mt-1 text-[44px] font-extrabold leading-none tracking-tight">{me.karma}</div>
        {me.is_verified ? (
          <div className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-white/20 px-3 py-1 text-sm font-semibold"><ShieldCheck size={16} /> Проверенный участник</div>
        ) : (
          <>
            <div className="mt-3 h-2 overflow-hidden rounded-full bg-white/25"><div className="h-full rounded-full bg-white transition-all" style={{ width: `${progress}%` }} /></div>
            <div className="mt-1.5 text-xs opacity-90">Ещё {Math.max(0, threshold - me.karma)} до статуса «Проверенный участник»</div>
          </>
        )}
        <div className="mt-3 text-xs leading-relaxed opacity-90">Карма растёт, когда вас благодарят в чате («спасибо», «рахмат», «sag boluň» или 🙏) и за подтверждённые сделки.</div>
      </div>

      {me.sandbox && (
        <Card className="text-sm">
          🐣 <b>Режим новичка.</b> Первые {meta?.sandbox_hours ?? 24} ч и {meta?.sandbox_messages ?? 3} сообщения в чате нельзя отправлять ссылки, пересылки и медиа.
        </Card>
      )}
      {me.is_admin && (
        <Card onClick={() => push({ name: 'admin' })} className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent/12 text-accent"><ShieldCheck size={22} /></div>
          <div className="flex-1"><div className="font-semibold">Админ-панель</div><div className="text-xs text-hint">AI-фильтр, очередь, санкции, страны</div></div>
          <ChevronRight className="text-hint" size={20} />
        </Card>
      )}

      <div className="pt-2"><Segmented value={tab} onChange={setTab} options={[{ value: 'content', label: 'Мои объявления' }, { value: 'deals', label: 'Сделки' }]} /></div>
      {tab === 'content' ? <MyContentList /> : <DealsList meId={me.id} />}
    </div>
  );
}

function MyContentList() {
  const { data, isLoading, error, refetch } = useMyContent();
  const { push } = useNav();
  if (isLoading) return <ListSkeleton count={3} />;
  if (error || !data) return <ErrorState error={error} onRetry={() => refetch()} />;
  const empty = !data.listings.length && !data.trips.length && !data.services.length;
  if (empty) return <EmptyState title="У вас пока нет объявлений" text="Разместите вакансию, жильё, услугу или поездку — после AI-проверки их увидят земляки" />;
  return (
    <div className="space-y-2">
      {data.services.length > 0 && <SectionTitle>Услуги</SectionTitle>}
      {data.services.map((s) => (
        <Card key={`s${s.id}`} onClick={() => push({ name: 'service', id: s.id })}>
          <div className="flex items-center justify-between gap-2"><div className="truncate font-semibold">{SERVICE_CATEGORIES[s.category]?.emoji} {s.name}</div><StatusBadge status={s.status} /></div>
          <div className="mt-1 text-xs text-hint">{s.views} просмотров · ⭐️ {Number(s.rating_avg).toFixed(1)} ({s.rating_count})</div>
        </Card>
      ))}
      {data.listings.length > 0 && <SectionTitle>Работа и жильё</SectionTitle>}
      {data.listings.map((l) => (
        <Card key={`l${l.id}`} onClick={() => push({ name: 'listing', id: l.id })}>
          <div className="flex items-center justify-between gap-2"><div className="truncate font-semibold">{LISTING_KINDS[l.kind].emoji} {l.title}</div><StatusBadge status={l.status} /></div>
          <div className="mt-1 text-xs text-hint">{price(l.price_min, l.price_max, l.currency, l.price_period) ?? 'цена не указана'} · {l.views} просмотров · {ago(l.created_at)}</div>
        </Card>
      ))}
      {data.trips.length > 0 && <SectionTitle>Поездки</SectionTitle>}
      {data.trips.map((t) => (
        <Card key={`t${t.id}`} onClick={() => push({ name: 'trip', id: t.id })}>
          <div className="flex items-center justify-between gap-2">
            <div className="truncate font-semibold">✈️ {t.from_city?.name_ru ?? t.from_country.name_ru} → {t.to_city?.name_ru ?? t.to_country.name_ru}</div>
            <StatusBadge status={t.status} />
          </div>
          <div className="mt-1 text-xs text-hint">{dateShort(t.departure_date)} · {t.views} просмотров</div>
        </Card>
      ))}
    </div>
  );
}

function DealsList({ meId }: { meId: number }) {
  const { data, isLoading } = useMyContent();
  if (isLoading) return <ListSkeleton count={2} />;
  const deals = data?.deals ?? [];
  if (!deals.length) return <EmptyState title="Сделок пока нет" text="Нажмите «Сделка состоялась» в объявлении, и после подтверждения вы оба получите карму" />;
  return <div className="space-y-2">{deals.map((d) => <DealRow key={d.id} deal={d} meId={meId} />)}</div>;
}

function DealRow({ deal, meId }: { deal: Deal; meId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const incoming = deal.counterparty.id === meId;
  const other = incoming ? deal.initiator : deal.counterparty;
  const act = useMutation({
    mutationFn: (confirm: boolean) => (confirm ? api.confirmDeal(deal.id) : api.declineDeal(deal.id)),
    onSuccess: (_, confirm) => {
      toast(confirm ? 'Сделка подтверждена — карма начислена 🌟' : 'Сделка отклонена', confirm ? 'success' : 'info');
      void qc.invalidateQueries({ queryKey: ['my-content'] });
      void qc.invalidateQueries({ queryKey: ['me'] });
    },
    onError: (e) => toast(e.message, 'error'),
  });
  const statusTone = { pending: 'bg-sky-500/15 text-sky-600', confirmed: 'bg-emerald-500/15 text-emerald-600', declined: 'bg-hint/15 text-hint' }[deal.status];
  const statusLabel = { pending: 'Ожидает', confirmed: 'Подтверждена', declined: 'Отклонена' }[deal.status];
  return (
    <Card>
      <div className="flex items-center gap-3">
        <Avatar user={other} size={36} />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold">{displayName(other)}</div>
          <div className="text-xs text-hint">{incoming ? 'Отметил(а) сделку с вами' : 'Вы отметили сделку'} · {ago(deal.created_at)}</div>
        </div>
        <Pill className={statusTone}>{statusLabel}</Pill>
      </div>
      {incoming && deal.status === 'pending' && (
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Button variant="secondary" className="h-10" disabled={act.isPending} onClick={() => act.mutate(false)}><X size={16} /> Не было</Button>
          <Button className="h-10" loading={act.isPending} onClick={() => act.mutate(true)}><Check size={16} /> Подтвердить</Button>
        </div>
      )}
    </Card>
  );
}

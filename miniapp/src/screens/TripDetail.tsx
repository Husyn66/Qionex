import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, CalendarDays, Gift, Info, MessageCircle, Trash2 } from 'lucide-react';
import { AuthorCard, DealButton } from '@/components/Author';
import { ModerationNotice } from '@/components/ModerationNotice';
import { DetailSkeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toast';
import { Button, Card, Chip, ErrorState, InfoRow, Pill, SectionTitle } from '@/components/ui';
import { useMe } from '@/hooks/queries';
import { useMainButton } from '@/hooks/useMainButton';
import { api } from '@/lib/api';
import { dateLong } from '@/lib/format';
import { CARRY, TRIP_STATUS } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import { openTelegramChat } from '@/lib/telegram';
import type { TripStatus } from '@/lib/types';

export function TripDetailScreen({ id }: { id: number }) {
  const { data: me } = useMe();
  const { pop } = useNav();
  const toast = useToast();
  const qc = useQueryClient();
  const { data: t, isLoading, error, refetch } = useQuery({ queryKey: ['trip', id], queryFn: () => api.trip(id) });
  const isOwner = !!t && t.owner.id === me?.id;
  const contact = t?.owner.username ?? null;
  const setStatus = useMutation({
    mutationFn: (s: TripStatus) => api.setTripStatus(id, s),
    onSuccess: (trip) => { qc.setQueryData(['trip', id], trip); void qc.invalidateQueries({ queryKey: ['trips'] }); toast('Статус обновлён', 'success'); },
  });
  const remove = useMutation({
    mutationFn: () => api.deleteTrip(id),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['trips'] }); void qc.invalidateQueries({ queryKey: ['my-content'] }); pop(); },
  });
  const native = useMainButton({ text: 'Договориться в Telegram', visible: !!t && !isOwner && !!contact, onClick: () => contact && openTelegramChat(contact) });

  if (isLoading) return <DetailSkeleton />;
  if (error || !t) return <ErrorState error={error} onRetry={() => refetch()} />;
  const status = TRIP_STATUS[t.trip_status];
  return (
    <div className="animate-slide-in space-y-3 p-4 pb-28">
      {isOwner && <ModerationNotice status={t.status} reason={t.moderation_reason} categories={t.moderation_categories} />}
      <div className="rounded-3xl bg-gradient-to-br from-accent to-accent/70 p-5 text-accent-fg">
        <div className="flex items-center justify-between text-sm opacity-90">
          <span className="inline-flex items-center gap-1.5"><CalendarDays size={15} />{dateLong(t.departure_date)}{t.flexible_days ? ` ±${t.flexible_days} дн` : ''}</span>
          <Pill className="bg-white/20 text-white">{status.label}</Pill>
        </div>
        <div className="mt-4">
          <div className="text-sm opacity-80">{t.from_country.flag} {t.from_country.name_ru}</div>
          <div className="text-[26px] font-bold leading-tight">{t.from_city?.name_ru ?? t.from_country.name_ru}</div>
          <ArrowDown className="my-1 opacity-70" size={20} />
          <div className="text-sm opacity-80">{t.to_country.flag} {t.to_country.name_ru}</div>
          <div className="text-[26px] font-bold leading-tight">{t.to_city?.name_ru ?? t.to_country.name_ru}</div>
        </div>
      </div>
      <Card>
        <div className="text-[13px] font-medium text-hint">Может взять</div>
        <div className="mt-2 flex flex-wrap gap-2">
          {t.carry.length ? t.carry.map((c) => <Pill key={c} className="bg-accent/10 px-3 py-1 text-sm text-accent">{CARRY[c].emoji} {CARRY[c].label}</Pill>) : <span className="text-sm text-hint">Не указано</span>}
          {t.capacity_kg && <Pill className="bg-bg px-3 py-1 text-sm">⚖️ до {Number(t.capacity_kg)} кг</Pill>}
        </div>
        {t.reward_note && <InfoRow icon={<Gift size={18} />} label="Вознаграждение">{t.reward_note}</InfoRow>}
        {t.note && <InfoRow icon={<Info size={18} />} label="Комментарий">{t.note}</InfoRow>}
      </Card>
      <div className="rounded-2xl bg-amber-500/10 p-3.5 text-[13px] text-amber-700 dark:text-amber-400">
        ⚠️ Никогда не передавайте запрещённые вещества и чужие закрытые посылки. Договаривайтесь о содержимом заранее и проверяйте его.
      </div>
      {!native && contact && !isOwner && <Button className="w-full" onClick={() => openTelegramChat(contact)}><MessageCircle size={18} /> Договориться в Telegram</Button>}
      <AuthorCard user={t.owner} label="Путешественник" />
      <DealButton objectType="trip" objectId={t.id} ownerId={t.owner.id} meId={me?.id} />
      {isOwner && (
        <>
          <SectionTitle>Статус поездки</SectionTitle>
          <div className="flex flex-wrap gap-2">
            {(Object.keys(TRIP_STATUS) as TripStatus[]).map((s) => (
              <Chip key={s} active={t.trip_status === s} onClick={() => setStatus.mutate(s)}>{TRIP_STATUS[s].label}</Chip>
            ))}
          </div>
          <Button variant="danger" className="mt-2 w-full" loading={remove.isPending} onClick={() => remove.mutate()}><Trash2 size={18} /> Удалить поездку</Button>
        </>
      )}
    </div>
  );
}

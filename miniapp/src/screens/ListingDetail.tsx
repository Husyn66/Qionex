import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Eye, MapPin, MessageCircle, Trash2 } from 'lucide-react';
import { AuthorCard, DealButton } from '@/components/Author';
import { ModerationNotice } from '@/components/ModerationNotice';
import { DetailSkeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toast';
import { Button, Card, ErrorState, InfoRow, Pill } from '@/components/ui';
import { useMe } from '@/hooks/queries';
import { useMainButton } from '@/hooks/useMainButton';
import { api, mediaUrl } from '@/lib/api';
import { ago, place, price } from '@/lib/format';
import { LISTING_KINDS } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import { openTelegramChat } from '@/lib/telegram';

const ATTR_LABELS: Record<string, string> = {
  schedule: 'График', experience: 'Опыт', visa: 'Помощь с визой', remote: 'Удалённо', rooms: 'Комнаты', for: 'Для кого',
  from: 'Заезд', license: 'Права', housing: 'Жильё', deposit: 'Залог',
};

export function ListingDetailScreen({ id }: { id: number }) {
  const { data: me } = useMe();
  const { push, pop } = useNav();
  const toast = useToast();
  const qc = useQueryClient();
  const { data: l, isLoading, error, refetch } = useQuery({ queryKey: ['listing', id], queryFn: () => api.listing(id) });
  const isOwner = !!l && l.owner.id === me?.id;
  const contact = l?.contact ?? l?.owner.username ?? null;
  const remove = useMutation({
    mutationFn: () => api.deleteListing(id),
    onSuccess: () => { toast('Объявление снято с публикации', 'success'); void qc.invalidateQueries({ queryKey: ['listings'] }); void qc.invalidateQueries({ queryKey: ['my-content'] }); pop(); },
  });
  const native = useMainButton({
    text: isOwner ? 'Редактировать' : 'Написать в Telegram',
    visible: !!l && (isOwner || !!contact),
    onClick: () => (isOwner ? push({ name: 'listing-form', id }) : contact && openTelegramChat(contact)),
  });

  if (isLoading) return <DetailSkeleton />;
  if (error || !l) return <ErrorState error={error} onRetry={() => refetch()} />;
  const k = LISTING_KINDS[l.kind];
  const p = price(l.price_min, l.price_max, l.currency, l.price_period);
  const attrs = Object.entries(l.attributes).filter(([, v]) => v !== null && v !== '');

  return (
    <div className="animate-slide-in space-y-3 p-4 pb-28">
      {isOwner && <ModerationNotice status={l.status} reason={l.moderation_reason} categories={l.moderation_categories} />}
      {l.photo_url && <img src={mediaUrl(l.photo_url)} alt="" className="h-56 w-full rounded-3xl object-cover" />}
      <Card>
        <Pill className="bg-accent/10 text-accent">{k.emoji} {k.label}</Pill>
        <h1 className="mt-2 text-[22px] font-bold leading-tight">{l.title}</h1>
        {p && <div className="mt-1 text-[20px] font-bold text-accent">{p}</div>}
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-hint">
          <span className="inline-flex items-center gap-1"><MapPin size={14} />{place(l.country, l.city)}</span>
          <span className="inline-flex items-center gap-1"><Eye size={14} />{l.views}</span>
          <span>{ago(l.published_at ?? l.created_at)}</span>
        </div>
      </Card>
      <Card>
        <p className="whitespace-pre-line text-[15px] leading-relaxed">{l.description}</p>
        {attrs.length > 0 && (
          <div className="mt-3 grid grid-cols-2 gap-2">
            {attrs.map(([key, v]) => (
              <div key={key} className="rounded-xl bg-bg px-3 py-2">
                <div className="text-[11px] text-hint">{ATTR_LABELS[key] ?? key}</div>
                <div className="text-sm font-medium">{typeof v === 'boolean' ? (v ? 'да' : 'нет') : String(v)}</div>
              </div>
            ))}
          </div>
        )}
        {contact && <InfoRow icon={<MessageCircle size={18} />} label="Контакт">@{contact}</InfoRow>}
      </Card>
      {!native && contact && !isOwner && <Button className="w-full" onClick={() => openTelegramChat(contact)}><MessageCircle size={18} /> Написать в Telegram</Button>}
      <AuthorCard user={l.owner} />
      <DealButton objectType="listing" objectId={l.id} ownerId={l.owner.id} meId={me?.id} />
      {isOwner && l.status !== 'archived' && (
        <Button variant="danger" className="w-full" loading={remove.isPending} onClick={() => remove.mutate()}><Trash2 size={18} /> Снять с публикации</Button>
      )}
    </div>
  );
}

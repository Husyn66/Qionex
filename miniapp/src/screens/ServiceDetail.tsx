import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Globe, Languages, MapPin, MessageCircle, Phone, Star } from 'lucide-react';
import { useState } from 'react';
import { AuthorCard, DealButton } from '@/components/Author';
import { TextArea } from '@/components/Field';
import { ModerationNotice } from '@/components/ModerationNotice';
import { Sheet } from '@/components/Sheet';
import { DetailSkeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toast';
import { Avatar, Button, Card, ErrorState, InfoRow, SectionTitle, Stars, Verified } from '@/components/ui';
import { useMainButton } from '@/hooks/useMainButton';
import { useMe } from '@/hooks/queries';
import { api, mediaUrl } from '@/lib/api';
import { ago, displayName, place } from '@/lib/format';
import { LANGUAGES, SERVICE_CATEGORIES } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import { haptic, openExternal, openTelegramChat } from '@/lib/telegram';

export function ServiceDetailScreen({ id }: { id: number }) {
  const { data: me } = useMe();
  const { push } = useNav();
  const { data: s, isLoading, error, refetch } = useQuery({ queryKey: ['service', id], queryFn: () => api.service(id) });
  const [reviewOpen, setReviewOpen] = useState(false);
  const contact = s?.telegram_username ?? s?.owner.username ?? null;
  const isOwner = !!s && s.owner.id === me?.id;
  const native = useMainButton({
    text: isOwner ? 'Редактировать' : 'Написать в Telegram',
    visible: !!s && (isOwner || !!contact),
    onClick: () => (isOwner ? push({ name: 'service-form', id }) : contact && openTelegramChat(contact)),
  });

  if (isLoading) return <DetailSkeleton />;
  if (error || !s) return <ErrorState error={error} onRetry={() => refetch()} />;
  const cat = SERVICE_CATEGORIES[s.category] ?? SERVICE_CATEGORIES.other;
  const rating = Number(s.rating_avg);

  return (
    <div className="animate-slide-in space-y-3 p-4 pb-28">
      {isOwner && <ModerationNotice status={s.status} reason={s.moderation_reason} categories={s.moderation_categories} />}
      <div className="overflow-hidden rounded-3xl bg-card">
        {s.photo_url ? <img src={mediaUrl(s.photo_url)} alt="" className="h-48 w-full object-cover" /> : (
          <div className="flex h-32 items-center justify-center bg-gradient-to-br from-accent/25 to-accent/5 text-6xl">{cat.emoji}</div>
        )}
        <div className="p-4">
          <div className="text-[13px] font-medium text-accent">{cat.emoji} {cat.label} · {s.kind === 'company' ? 'Компания' : 'Специалист'}</div>
          <h1 className="mt-1 flex items-center gap-1.5 text-[22px] font-bold leading-tight">{s.name} {s.is_verified && <Verified size={20} />}</h1>
          <div className="mt-2 flex items-center gap-2">
            <Stars value={rating} />
            <span className="font-semibold">{s.rating_count ? rating.toFixed(1) : '—'}</span>
            <span className="text-sm text-hint">{s.rating_count} отзывов · {s.views} просмотров</span>
          </div>
        </div>
      </div>

      <Card>
        <p className="whitespace-pre-line text-[15px] leading-relaxed">{s.description}</p>
        <div className="mt-2">
          <InfoRow icon={<MapPin size={18} />} label="Где">{place(s.country, s.city)}{s.address ? `, ${s.address}` : ''}</InfoRow>
          {s.languages.length > 0 && <InfoRow icon={<Languages size={18} />} label="Языки">{s.languages.map((l) => LANGUAGES[l] ?? l).join('  ')}</InfoRow>}
          {s.phone && <InfoRow icon={<Phone size={18} />} label="Телефон"><a className="text-link" href={`tel:${s.phone}`}>{s.phone}</a></InfoRow>}
          {s.website && <InfoRow icon={<Globe size={18} />} label="Сайт"><button type="button" className="text-link" onClick={() => openExternal(s.website!.startsWith('http') ? s.website! : `https://${s.website}`)}>{s.website}</button></InfoRow>}
        </div>
      </Card>

      {!native && contact && !isOwner && (
        <Button className="w-full" onClick={() => openTelegramChat(contact)}><MessageCircle size={18} /> Написать в Telegram</Button>
      )}
      <AuthorCard user={s.owner} label="Владелец карточки" />
      <DealButton objectType="service" objectId={s.id} ownerId={s.owner.id} meId={me?.id} />

      <SectionTitle action={!isOwner && <button type="button" className="text-sm font-semibold text-link" onClick={() => setReviewOpen(true)}>{s.my_review ? 'Изменить отзыв' : 'Оставить отзыв'}</button>}>
        Отзывы
      </SectionTitle>
      {s.reviews.length === 0 ? <Card className="text-center text-sm text-hint">Отзывов пока нет — будьте первым</Card> : s.reviews.map((r) => (
        <Card key={r.id}>
          <div className="flex items-center gap-2.5">
            <Avatar user={r.author} size={32} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold">{displayName(r.author)}</div>
              <div className="text-xs text-hint">{ago(r.created_at)}</div>
            </div>
            <Stars value={r.rating} size={13} />
          </div>
          {r.text && <p className="mt-2 text-[15px] leading-relaxed">{r.text}</p>}
        </Card>
      ))}
      <ReviewSheet open={reviewOpen} onClose={() => setReviewOpen(false)} serviceId={s.id} initial={s.my_review} />
    </div>
  );
}

function ReviewSheet({ open, onClose, serviceId, initial }: { open: boolean; onClose: () => void; serviceId: number; initial: { rating: number; text: string } | null }) {
  const [rating, setRating] = useState(initial?.rating ?? 5);
  const [text, setText] = useState(initial?.text ?? '');
  const toast = useToast();
  const qc = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => api.review(serviceId, { rating, text }),
    onSuccess: (res) => {
      toast(res.status === 'approved' ? 'Спасибо за отзыв!' : res.status === 'rejected' ? `Отзыв отклонён: ${res.reason ?? ''}` : 'Отзыв отправлен на проверку',
        res.status === 'rejected' ? 'error' : 'success');
      void qc.invalidateQueries({ queryKey: ['service', serviceId] });
      onClose();
    },
    onError: (e) => toast(e.message, 'error'),
  });
  return (
    <Sheet open={open} onClose={onClose} title="Ваш отзыв">
      <div className="space-y-4 pb-2">
        <div className="flex justify-center gap-2 py-2">
          {[1, 2, 3, 4, 5].map((i) => (
            <button key={i} type="button" onClick={() => { haptic.select(); setRating(i); }} className="tap" aria-label={`${i}`}>
              <Star size={36} className={i <= rating ? 'fill-amber-400 text-amber-400' : 'text-hint/40'} />
            </button>
          ))}
        </div>
        <TextArea label="Комментарий" value={text} maxLength={1500} onChange={(e) => setText(e.target.value)} placeholder="Расскажите землякам о своём опыте" />
        <Button className="w-full" loading={mutation.isPending} onClick={() => mutation.mutate()}>Отправить</Button>
      </div>
    </Sheet>
  );
}

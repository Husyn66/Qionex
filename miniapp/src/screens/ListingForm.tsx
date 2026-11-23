import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { ChoiceGrid, Label, TextArea, TextField } from '@/components/Field';
import { GeoField } from '@/components/Geo';
import { PhotoPicker } from '@/components/PhotoPicker';
import { DetailSkeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toast';
import { Button, Chip } from '@/components/ui';
import { useMe } from '@/hooks/queries';
import { useMainButton } from '@/hooks/useMainButton';
import { api } from '@/lib/api';
import { CURRENCIES, LISTING_KINDS } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import type { ListingKind } from '@/lib/types';
import { submitMessage } from './submit';

const PRESET_ATTRS: Record<'job' | 'housing', { key: string; label: string }[]> = {
  job: [{ key: 'schedule', label: 'График' }, { key: 'experience', label: 'Опыт' }, { key: 'visa', label: 'Помощь с визой' }, { key: 'housing', label: 'Жильё' }],
  housing: [{ key: 'rooms', label: 'Комнаты' }, { key: 'for', label: 'Для кого' }, { key: 'from', label: 'Заезд' }, { key: 'deposit', label: 'Залог' }],
};
const PERIOD_OPTIONS = [{ v: 'month', l: 'в месяц' }, { v: 'hour', l: 'в час' }, { v: 'day', l: 'в день' }, { v: 'once', l: 'разово' }];

export function ListingFormScreen({ id, group = 'job' }: { id?: number; group?: 'job' | 'housing' }) {
  const { data: me } = useMe();
  const existing = useQuery({ queryKey: ['listing', id], queryFn: () => api.listing(id!), enabled: !!id });
  const [kind, setKind] = useState<ListingKind>(group === 'job' ? 'job_vacancy' : 'housing_offer');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [geo, setGeo] = useState<{ c: number | null; ci: number | null }>({ c: null, ci: null });
  const [min, setMin] = useState('');
  const [max, setMax] = useState('');
  const [currency, setCurrency] = useState('USD');
  const [period, setPeriod] = useState('month');
  const [attrs, setAttrs] = useState<Record<string, string>>({});
  const [contact, setContact] = useState('');
  const [photo, setPhoto] = useState<string | null>(null);
  const { pop } = useNav();
  const toast = useToast();
  const qc = useQueryClient();
  const kindGroup = LISTING_KINDS[kind].group;

  useEffect(() => {
    const l = existing.data;
    if (l) {
      setKind(l.kind); setTitle(l.title); setDescription(l.description); setGeo({ c: l.country.id, ci: l.city?.id ?? null });
      setMin(l.price_min?.toString() ?? ''); setMax(l.price_max?.toString() ?? ''); setCurrency(l.currency); setPeriod(l.price_period);
      setAttrs(Object.fromEntries(Object.entries(l.attributes).map(([k, v]) => [k, String(v ?? '')])));
      setContact(l.contact ?? ''); setPhoto(l.photo_url);
    } else if (!id && me) {
      setGeo((g) => (g.c ? g : { c: me.country_id, ci: me.city_id }));
      setContact((c) => c || (me.username ?? ''));
    }
  }, [existing.data, id, me]);

  const valid = title.trim().length >= 5 && description.trim().length >= 20 && !!geo.c;
  const mutation = useMutation({
    mutationFn: () => {
      const body = {
        kind, title, description, country_id: geo.c, city_id: geo.ci, currency, price_period: period,
        price_min: min ? Number(min) : null, price_max: max ? Number(max) : null,
        attributes: Object.fromEntries(Object.entries(attrs).filter(([, v]) => v.trim())), contact: contact || null, photo_url: photo,
      };
      return id ? api.updateListing(id, body) : api.createListing(body);
    },
    onSuccess: (res) => {
      const m = submitMessage(res);
      toast(m.text, m.tone);
      void qc.invalidateQueries({ queryKey: ['listings'] });
      void qc.invalidateQueries({ queryKey: ['my-content'] });
      void qc.invalidateQueries({ queryKey: ['listing', res.id] });
      if (res.status !== 'rejected') pop();
    },
    onError: (e) => toast(e.message, 'error'),
  });
  const native = useMainButton({ text: id ? 'Сохранить и проверить' : 'Опубликовать', enabled: valid, loading: mutation.isPending, onClick: () => mutation.mutate() });

  if (id && existing.isLoading) return <DetailSkeleton />;
  const priceLabel = kindGroup === 'job' ? (kind === 'job_resume' ? 'Желаемая зарплата' : 'Зарплата') : kind === 'housing_request' ? 'Бюджет' : 'Цена';
  return (
    <div className="animate-slide-in space-y-4 p-4 pb-28">
      <h1 className="text-[24px] font-bold">{id ? 'Редактирование' : 'Новое объявление'}</h1>
      <ChoiceGrid value={[kind]} onChange={(v) => setKind(v[0])}
        options={(Object.keys(LISTING_KINDS) as ListingKind[]).map((k) => ({ value: k, label: LISTING_KINDS[k].label, emoji: LISTING_KINDS[k].emoji }))} />
      <TextField label="Заголовок" value={title} maxLength={140} onChange={(e) => setTitle(e.target.value)}
        placeholder={kindGroup === 'job' ? 'Например: Требуется повар в ресторан' : 'Например: Комната рядом с метро'} />
      <TextArea label="Описание" hint={`${description.length}/4000`} value={description} maxLength={4000} onChange={(e) => setDescription(e.target.value)} placeholder="Подробности, условия, требования" />
      <GeoField countryId={geo.c} cityId={geo.ci} onChange={(c, ci) => setGeo({ c, ci })} />
      <div>
        <Label>{priceLabel}</Label>
        <div className="grid grid-cols-2 gap-2">
          <input inputMode="numeric" value={min} onChange={(e) => setMin(e.target.value.replace(/\D/g, ''))} placeholder="от" className="h-12 rounded-xl bg-card px-3.5 text-[15px] outline-none placeholder:text-hint/70" />
          <input inputMode="numeric" value={max} onChange={(e) => setMax(e.target.value.replace(/\D/g, ''))} placeholder="до" className="h-12 rounded-xl bg-card px-3.5 text-[15px] outline-none placeholder:text-hint/70" />
        </div>
        <div className="no-scrollbar mt-2 flex gap-2 overflow-x-auto">{CURRENCIES.map((c) => <Chip key={c} active={currency === c} onClick={() => setCurrency(c)}>{c}</Chip>)}</div>
        <div className="mt-2 flex gap-2">{PERIOD_OPTIONS.map((o) => <Chip key={o.v} active={period === o.v} onClick={() => setPeriod(o.v)}>{o.l}</Chip>)}</div>
      </div>
      <div>
        <Label>Детали</Label>
        <div className="space-y-2">
          {Object.entries(attrs).map(([key, value]) => (
            <div key={key} className="flex items-center gap-2">
              <span className="w-28 shrink-0 truncate text-sm text-hint">{PRESET_ATTRS[kindGroup].find((a) => a.key === key)?.label ?? key}</span>
              <input value={value} maxLength={200} onChange={(e) => setAttrs({ ...attrs, [key]: e.target.value })} className="h-10 flex-1 rounded-xl bg-card px-3 text-[15px] outline-none" />
              <button type="button" className="tap text-hint" onClick={() => { const next = { ...attrs }; delete next[key]; setAttrs(next); }} aria-label="Удалить"><X size={18} /></button>
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            {PRESET_ATTRS[kindGroup].filter((a) => !(a.key in attrs)).map((a) => (
              <Chip key={a.key} onClick={() => setAttrs({ ...attrs, [a.key]: '' })}><Plus size={13} className="inline" /> {a.label}</Chip>
            ))}
          </div>
        </div>
      </div>
      <TextField label="Telegram для связи" value={contact} onChange={(e) => setContact(e.target.value.replace(/\s/g, ''))} placeholder="@username" />
      <PhotoPicker value={photo} onChange={setPhoto} />
      <p className="px-1 text-xs text-hint">Объявление публикуется только после AI-модерации. Ссылки, политика, 18+ и «заработок без вложений» запрещены.</p>
      {!native && <Button className="w-full" disabled={!valid} loading={mutation.isPending} onClick={() => mutation.mutate()}>{id ? 'Сохранить' : 'Опубликовать'}</Button>}
    </div>
  );
}

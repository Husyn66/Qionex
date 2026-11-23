import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { ChoiceGrid, Label, Segmented, TextArea, TextField } from '@/components/Field';
import { GeoField } from '@/components/Geo';
import { PhotoPicker } from '@/components/PhotoPicker';
import { DetailSkeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toast';
import { Button, Chip } from '@/components/ui';
import { useMe } from '@/hooks/queries';
import { useMainButton } from '@/hooks/useMainButton';
import { api } from '@/lib/api';
import { LANGUAGES, SERVICE_CATEGORIES } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import { submitMessage } from './submit';

interface Form {
  kind: 'specialist' | 'company'; category: string; name: string; description: string; country_id: number | null;
  city_id: number | null; address: string; telegram_username: string; phone: string; website: string;
  languages: string[]; photo_url: string | null;
}

export function ServiceFormScreen({ id }: { id?: number }) {
  const { data: me } = useMe();
  const existing = useQuery({ queryKey: ['service', id], queryFn: () => api.service(id!), enabled: !!id });
  const [f, setF] = useState<Form>({
    kind: 'specialist', category: 'lawyer', name: '', description: '', country_id: null, city_id: null, address: '',
    telegram_username: '', phone: '', website: '', languages: ['tk', 'ru'], photo_url: null,
  });
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((s) => ({ ...s, [k]: v }));
  const { pop } = useNav();
  const toast = useToast();
  const qc = useQueryClient();

  useEffect(() => {
    const s = existing.data;
    if (s) {
      setF({ kind: s.kind, category: s.category, name: s.name, description: s.description, country_id: s.country.id,
        city_id: s.city?.id ?? null, address: s.address ?? '', telegram_username: s.telegram_username ?? '',
        phone: s.phone ?? '', website: s.website ?? '', languages: s.languages, photo_url: s.photo_url });
    } else if (!id && me) {
      setF((x) => ({ ...x, country_id: x.country_id ?? me.country_id, city_id: x.city_id ?? me.city_id, telegram_username: x.telegram_username || (me.username ?? '') }));
    }
  }, [existing.data, id, me]);

  const valid = f.name.trim().length >= 3 && f.description.trim().length >= 20 && !!f.country_id;
  const mutation = useMutation({
    mutationFn: () => {
      const body = { ...f, address: f.address || null, telegram_username: f.telegram_username || null, phone: f.phone || null, website: f.website || null };
      return id ? api.updateService(id, body) : api.createService(body);
    },
    onSuccess: (res) => {
      const m = submitMessage(res);
      toast(m.text, m.tone);
      void qc.invalidateQueries({ queryKey: ['services'] });
      void qc.invalidateQueries({ queryKey: ['my-content'] });
      void qc.invalidateQueries({ queryKey: ['service', res.id] });
      if (res.status !== 'rejected') pop();
    },
    onError: (e) => toast(e.message, 'error'),
  });
  const native = useMainButton({ text: id ? 'Сохранить и проверить' : 'Опубликовать', enabled: valid, loading: mutation.isPending, onClick: () => mutation.mutate() });

  if (id && existing.isLoading) return <DetailSkeleton />;
  return (
    <div className="animate-slide-in space-y-4 p-4 pb-28">
      <h1 className="text-[24px] font-bold">{id ? 'Редактирование' : 'Новая карточка'}</h1>
      <Segmented value={f.kind} onChange={(v) => set('kind', v)} options={[{ value: 'specialist', label: '👤 Специалист' }, { value: 'company', label: '🏢 Компания' }]} />
      <div>
        <Label>Категория</Label>
        <ChoiceGrid value={[f.category]} onChange={(v) => set('category', v[0])}
          options={Object.entries(SERVICE_CATEGORIES).map(([value, c]) => ({ value, label: c.label, emoji: c.emoji }))} />
      </div>
      <TextField label="Название" value={f.name} maxLength={120} onChange={(e) => set('name', e.target.value)} placeholder="Например: Айгуль — переводы документов" />
      <TextArea label="Описание" hint={`${f.description.length}/3000`} value={f.description} maxLength={3000} onChange={(e) => set('description', e.target.value)} placeholder="Чем занимаетесь, опыт, условия, цены" />
      <GeoField countryId={f.country_id} cityId={f.city_id} onChange={(c, ci) => setF((s) => ({ ...s, country_id: c, city_id: ci }))} />
      <TextField label="Адрес" value={f.address} onChange={(e) => set('address', e.target.value)} placeholder="Необязательно" />
      <TextField label="Telegram для связи" value={f.telegram_username} onChange={(e) => set('telegram_username', e.target.value.replace(/\s/g, ''))} placeholder="@username" />
      <div className="grid grid-cols-2 gap-2">
        <TextField label="Телефон" inputMode="tel" value={f.phone} onChange={(e) => set('phone', e.target.value)} placeholder="+90…" />
        <TextField label="Сайт" value={f.website} onChange={(e) => set('website', e.target.value)} placeholder="example.com" />
      </div>
      <div>
        <Label>Языки</Label>
        <div className="flex flex-wrap gap-2">
          {Object.entries(LANGUAGES).map(([code, label]) => (
            <Chip key={code} active={f.languages.includes(code)} onClick={() => set('languages', f.languages.includes(code) ? f.languages.filter((l) => l !== code) : [...f.languages, code].slice(0, 6))}>{label}</Chip>
          ))}
        </div>
      </div>
      <PhotoPicker value={f.photo_url} onChange={(v) => set('photo_url', v)} />
      <p className="px-1 text-xs text-hint">Перед публикацией карточка проходит AI-модерацию. Запрещены политика, 18+, мошенничество и реклама сторонних чатов.</p>
      {!native && <Button className="w-full" disabled={!valid} loading={mutation.isPending} onClick={() => mutation.mutate()}>{id ? 'Сохранить' : 'Опубликовать'}</Button>}
    </div>
  );
}

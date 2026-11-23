import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { ChoiceGrid, Label, TextArea, TextField } from '@/components/Field';
import { GeoField } from '@/components/Geo';
import { useToast } from '@/components/Toast';
import { Button, Chip } from '@/components/ui';
import { useMe } from '@/hooks/queries';
import { useMainButton } from '@/hooks/useMainButton';
import { api } from '@/lib/api';
import { CARRY } from '@/lib/labels';
import { useNav } from '@/lib/nav';
import type { TripCarry } from '@/lib/types';
import { submitMessage } from './submit';

const today = () => new Date().toISOString().slice(0, 10);

export function TripFormScreen() {
  const { data: me } = useMe();
  const [from, setFrom] = useState<{ c: number | null; ci: number | null }>({ c: null, ci: null });
  const [to, setTo] = useState<{ c: number | null; ci: number | null }>({ c: null, ci: null });
  const [date, setDate] = useState(today());
  const [flex, setFlex] = useState(0);
  const [carry, setCarry] = useState<TripCarry[]>(['documents']);
  const [kg, setKg] = useState('');
  const [reward, setReward] = useState('');
  const [note, setNote] = useState('');
  const { pop } = useNav();
  const toast = useToast();
  const qc = useQueryClient();

  useEffect(() => {
    if (me?.country_id) setFrom((f) => (f.c ? f : { c: me.country_id, ci: me.city_id }));
  }, [me]);

  const valid = !!from.c && !!to.c && !!date && date >= today() && !(from.c === to.c && from.ci === to.ci);
  const mutation = useMutation({
    mutationFn: () => api.createTrip({
      from_country_id: from.c, from_city_id: from.ci, to_country_id: to.c, to_city_id: to.ci, departure_date: date,
      flexible_days: flex, carry, capacity_kg: kg ? Number(kg) : null, reward_note: reward || null, note,
    }),
    onSuccess: (res) => {
      const m = submitMessage(res);
      toast(m.text, m.tone);
      void qc.invalidateQueries({ queryKey: ['trips'] });
      void qc.invalidateQueries({ queryKey: ['my-content'] });
      if (res.status !== 'rejected') pop();
    },
    onError: (e) => toast(e.message, 'error'),
  });
  const native = useMainButton({ text: 'Опубликовать поездку', enabled: valid, loading: mutation.isPending, onClick: () => mutation.mutate() });

  return (
    <div className="animate-slide-in space-y-4 p-4 pb-28">
      <h1 className="text-[24px] font-bold">Я лечу</h1>
      <GeoField label="Откуда" includeOrigin countryId={from.c} cityId={from.ci} onChange={(c, ci) => setFrom({ c, ci })} />
      <GeoField label="Куда" includeOrigin countryId={to.c} cityId={to.ci} onChange={(c, ci) => setTo({ c, ci })} />
      <TextField label="Дата вылета" type="date" min={today()} value={date} onChange={(e) => setDate(e.target.value)} />
      <div>
        <Label>Гибкость даты</Label>
        <div className="flex gap-2">{[0, 1, 2, 3, 7].map((d) => <Chip key={d} active={flex === d} onClick={() => setFlex(d)}>{d === 0 ? 'Точно' : `±${d} дн`}</Chip>)}</div>
      </div>
      <div>
        <Label>Что могу взять</Label>
        <ChoiceGrid multiple value={carry} onChange={setCarry}
          options={(Object.keys(CARRY) as TripCarry[]).map((c) => ({ value: c, label: CARRY[c].label, emoji: CARRY[c].emoji }))} />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <TextField label="Вес, кг" inputMode="decimal" value={kg} onChange={(e) => setKg(e.target.value.replace(/[^\d.]/g, ''))} placeholder="до 23" />
        <TextField label="Вознаграждение" value={reward} maxLength={120} onChange={(e) => setReward(e.target.value)} placeholder="договоримся" />
      </div>
      <TextArea label="Комментарий" value={note} maxLength={1500} onChange={(e) => setNote(e.target.value)} placeholder="Рейс, пересадки, где можно встретиться" />
      {!native && <Button className="w-full" disabled={!valid} loading={mutation.isPending} onClick={() => mutation.mutate()}>Опубликовать</Button>}
    </div>
  );
}

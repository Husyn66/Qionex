import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { TextArea } from '@/components/Field';
import { GeoField } from '@/components/Geo';
import { useToast } from '@/components/Toast';
import { Button } from '@/components/ui';
import { useMe } from '@/hooks/queries';
import { useMainButton } from '@/hooks/useMainButton';
import { api } from '@/lib/api';
import { useNav } from '@/lib/nav';

export function SettingsScreen() {
  const { data: me } = useMe();
  const [geo, setGeo] = useState<{ c: number | null; ci: number | null }>({ c: null, ci: null });
  const [bio, setBio] = useState('');
  const { pop } = useNav();
  const toast = useToast();
  const qc = useQueryClient();
  useEffect(() => {
    if (me) { setGeo({ c: me.country_id, ci: me.city_id }); setBio(me.bio ?? ''); }
  }, [me]);
  const save = useMutation({
    mutationFn: () => api.updateMe({ country_id: geo.c, city_id: geo.ci, bio: bio || null }),
    onSuccess: (data) => { qc.setQueryData(['me'], data); toast('Профиль сохранён', 'success'); pop(); },
    onError: (e) => toast(e.message, 'error'),
  });
  const native = useMainButton({ text: 'Сохранить', loading: save.isPending, enabled: !!geo.c, onClick: () => save.mutate() });
  return (
    <div className="animate-slide-in space-y-4 p-4 pb-28">
      <h1 className="text-[24px] font-bold">Профиль</h1>
      <GeoField label="Страна и город пребывания" requireCity countryId={geo.c} cityId={geo.ci} onChange={(c, ci) => setGeo({ c, ci })} />
      <TextArea label="О себе" value={bio} maxLength={500} onChange={(e) => setBio(e.target.value)} placeholder="Чем занимаетесь, чем можете помочь землякам" />
      {!native && <Button className="w-full" loading={save.isPending} onClick={() => save.mutate()}>Сохранить</Button>}
    </div>
  );
}

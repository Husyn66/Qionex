import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bot, Check, Eye, EyeOff, Plus, RotateCcw, Send, X } from 'lucide-react';
import { useState } from 'react';
import { Segmented, TextField } from '@/components/Field';
import { Sheet } from '@/components/Sheet';
import { ListSkeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toast';
import { Avatar, Button, Card, Chip, EmptyState, ErrorState, Pill, SectionTitle } from '@/components/ui';
import { api, mediaUrl } from '@/lib/api';
import { ago, displayName } from '@/lib/format';
import { CATEGORY_RU } from '@/lib/labels';
import type { AdminCountry, ModerationEvent } from '@/lib/types';

type Tab = 'overview' | 'queue' | 'events' | 'sanctions' | 'countries';
const OBJECT_RU: Record<string, string> = { listing: 'Объявление', trip: 'Поездка', service: 'Услуга', review: 'Отзыв', upload: 'Фото' };

export function AdminScreen() {
  const [tab, setTab] = useState<Tab>('overview');
  return (
    <div className="animate-slide-in pb-10">
      <h1 className="px-4 pt-4 text-[24px] font-bold">Админ-панель</h1>
      <div className="no-scrollbar flex gap-2 overflow-x-auto px-4 py-3">
        {([['overview', '📊 Обзор'], ['queue', '🕵️ Очередь'], ['events', '🛡 AI-фильтр'], ['sanctions', '🔨 Санкции'], ['countries', '🌍 Страны']] as [Tab, string][]).map(([id, label]) => (
          <Chip key={id} active={tab === id} onClick={() => setTab(id)}>{label}</Chip>
        ))}
      </div>
      <div className="px-4">
        {tab === 'overview' && <Overview />}
        {tab === 'queue' && <Queue />}
        {tab === 'events' && <Events />}
        {tab === 'sanctions' && <Sanctions />}
        {tab === 'countries' && <Countries />}
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number | string; tone?: string }) {
  return (
    <Card className="p-3.5">
      <div className="text-xs text-hint">{label}</div>
      <div className={`mt-0.5 text-[24px] font-bold ${tone ?? ''}`}>{value}</div>
    </Card>
  );
}

function Overview() {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['admin', 'stats'], queryFn: api.admin.stats });
  const [preview, setPreview] = useState<string[] | null>(null);
  const toast = useToast();
  const loadPreview = useMutation({ mutationFn: api.admin.digestPreview, onSuccess: (d) => setPreview(d.messages) });
  const publish = useMutation({
    mutationFn: api.admin.digestPublish,
    onSuccess: (d) => toast(d.sent ? `Дайджест опубликован (${d.sent})` : 'Не удалось опубликовать — проверьте DIGEST_CHAT_ID', d.sent ? 'success' : 'error'),
  });
  if (isLoading) return <ListSkeleton count={3} />;
  if (error || !data) return <ErrorState error={error} onRetry={() => refetch()} />;
  const cats = Object.entries(data.events_by_category_7d).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...cats.map(([, n]) => n));
  return (
    <div className="space-y-2.5">
      {!data.ai_enabled && <Card className="bg-amber-500/10 text-sm text-amber-700">⚠️ AI-модерация выключена: не задан OPENAI_API_KEY. Работает только пре-фильтр.</Card>}
      <div className="grid grid-cols-2 gap-2.5">
        <Stat label="Участников" value={data.users_total} />
        <Stat label="Новых за 7 дней" value={data.users_new_7d} />
        <Stat label="Срабатываний за 24ч" value={data.events_24h} tone="text-danger" />
        <Stat label="На ручной проверке" value={data.review_queue} tone="text-amber-500" />
        <Stat label="Активных санкций" value={data.active_sanctions} />
        <Stat label="Ждут повтора AI" value={data.retry_queue} />
      </div>
      <SectionTitle>Нарушения за 7 дней</SectionTitle>
      <Card className="space-y-2.5">
        {cats.length === 0 ? <div className="text-sm text-hint">Нарушений не было 🎉</div> : cats.map(([c, n]) => (
          <div key={c}>
            <div className="flex justify-between text-sm"><span>{CATEGORY_RU[c] ?? c}</span><span className="font-semibold">{n}</span></div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-bg"><div className="h-full rounded-full bg-danger" style={{ width: `${(n / max) * 100}%` }} /></div>
          </div>
        ))}
      </Card>
      <SectionTitle>Дайджест «Ярмарка недели»</SectionTitle>
      <div className="grid grid-cols-2 gap-2">
        <Button variant="secondary" loading={loadPreview.isPending} onClick={() => loadPreview.mutate()}><Eye size={17} /> Превью</Button>
        <Button loading={publish.isPending} onClick={() => publish.mutate()}><Send size={17} /> Опубликовать</Button>
      </div>
      <Sheet open={!!preview} onClose={() => setPreview(null)} title="Превью дайджеста">
        <div className="space-y-2 pb-2">
          {(preview ?? []).map((m, i) => <Card key={i} className="whitespace-pre-line text-sm" ><div dangerouslySetInnerHTML={{ __html: sanitizeTelegramHtml(m) }} /></Card>)}
          {preview?.length === 0 && <div className="text-sm text-hint">За неделю нет новых объявлений.</div>}
        </div>
      </Sheet>
    </div>
  );
}

/** The digest is Telegram HTML built by our backend; allow only its tags. */
function sanitizeTelegramHtml(html: string): string {
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html');
  const allowed = new Set(['B', 'I', 'A', 'BR', 'DIV', 'BLOCKQUOTE', 'CODE']);
  doc.body.querySelectorAll('*').forEach((el) => {
    if (!allowed.has(el.tagName)) el.replaceWith(...Array.from(el.childNodes));
    for (const attr of Array.from(el.attributes)) {
      if (!(el.tagName === 'A' && attr.name === 'href' && /^https:\/\//.test(attr.value))) el.removeAttribute(attr.name);
    }
    if (el.tagName === 'A') el.setAttribute('class', 'text-link');
  });
  return doc.body.innerHTML;
}

function Queue() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['admin', 'queue'], queryFn: api.admin.queue });
  const decide = useMutation({
    mutationFn: (v: { type: string; id: number; action: 'approve' | 'reject' }) => api.admin.decide(v.type, v.id, v.action),
    onSuccess: (_, v) => { toast(v.action === 'approve' ? 'Одобрено' : 'Отклонено', 'success'); void qc.invalidateQueries({ queryKey: ['admin'] }); },
    onError: (e) => toast(e.message, 'error'),
  });
  if (isLoading) return <ListSkeleton count={3} />;
  if (error || !data) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (!data.length) return <EmptyState title="Очередь пуста" text="Все объявления проверены ✨" />;
  return (
    <div className="space-y-2.5">
      {data.map((item) => (
        <Card key={`${item.object_type}-${item.object_id}`}>
          <div className="flex items-center gap-2">
            <Pill className="bg-accent/10 text-accent">{OBJECT_RU[item.object_type]} #{item.object_id}</Pill>
            <Pill className={item.status === 'pending' ? 'bg-sky-500/15 text-sky-600' : 'bg-amber-500/15 text-amber-600'}>{item.status === 'pending' ? 'ждёт AI' : 'спорное'}</Pill>
            <span className="ml-auto text-xs text-hint">{ago(item.created_at)}</span>
          </div>
          <div className="mt-2 font-semibold">{item.title}</div>
          <p className="mt-1 line-clamp-5 whitespace-pre-line text-sm text-hint">{item.text}</p>
          {item.photo_url && <img src={mediaUrl(item.photo_url)} alt="" className="mt-2 h-32 w-full rounded-xl object-cover" />}
          {(item.reason || item.categories.length > 0) && (
            <div className="mt-2 rounded-xl bg-amber-500/10 p-2 text-xs text-amber-700">{item.categories.map((c) => CATEGORY_RU[c] ?? c).join(', ')} {item.reason && `— ${item.reason}`}</div>
          )}
          <div className="mt-2 flex items-center gap-2 text-xs text-hint"><Avatar user={item.owner} size={20} />{displayName(item.owner)} · 🌟{item.owner.karma}</div>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Button variant="danger" className="h-10" disabled={decide.isPending} onClick={() => decide.mutate({ type: item.object_type, id: item.object_id, action: 'reject' })}><X size={16} /> Отклонить</Button>
            <Button className="h-10" disabled={decide.isPending} onClick={() => decide.mutate({ type: item.object_type, id: item.object_id, action: 'approve' })}><Check size={16} /> Одобрить</Button>
          </div>
        </Card>
      ))}
    </div>
  );
}

function Events() {
  const [filter, setFilter] = useState<'all' | 'block' | 'review'>('all');
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['admin', 'events', filter],
    queryFn: () => api.admin.events({ decision: filter === 'all' ? undefined : filter, limit: 50 }),
  });
  const resolve = useMutation({
    mutationFn: (v: { id: number; resolution: 'confirmed' | 'false_positive' }) => api.admin.resolve(v.id, v.resolution),
    onSuccess: (_, v) => { toast(v.resolution === 'false_positive' ? 'Отмечено как ложное, санкции сняты' : 'Подтверждено', 'success'); void qc.invalidateQueries({ queryKey: ['admin', 'events'] }); },
    onError: (e) => toast(e.message, 'error'),
  });
  return (
    <div className="space-y-2.5">
      <Segmented value={filter} onChange={setFilter} options={[{ value: 'all', label: 'Все' }, { value: 'block', label: 'Блок' }, { value: 'review', label: 'Спорные' }]} />
      {isLoading ? <ListSkeleton count={4} /> : error || !data ? <ErrorState error={error} onRetry={() => refetch()} /> : data.items.length === 0 ? (
        <EmptyState title="Срабатываний нет" />
      ) : data.items.map((e) => <EventCard key={e.id} event={e} busy={resolve.isPending} onResolve={(r) => resolve.mutate({ id: e.id, resolution: r })} />)}
    </div>
  );
}

function EventCard({ event: e, busy, onResolve }: { event: ModerationEvent; busy: boolean; onResolve: (r: 'confirmed' | 'false_positive') => void }) {
  const sourceIcon = { prefilter: '⚡️', ai: '🤖', sandbox: '🐣', antispam: '🌊', admin: '👮' }[e.source] ?? '🛡';
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-1.5">
        <Pill className="bg-bg">{sourceIcon} {e.source}</Pill>
        {e.categories.map((c) => <Pill key={c} className="bg-danger/12 text-danger">{CATEGORY_RU[c] ?? c}</Pill>)}
        <span className="ml-auto text-xs text-hint">{ago(e.created_at)}</span>
      </div>
      <div className="mt-2 flex items-center gap-2 text-sm">
        {e.user && <Avatar user={e.user} size={22} />}
        <span className="font-semibold">{e.user ? displayName(e.user) : '—'}</span>
        <span className="text-hint">· {e.action}{e.object_type ? ` · ${OBJECT_RU[e.object_type] ?? e.object_type}` : ''}</span>
      </div>
      {e.content_excerpt && <blockquote className="mt-2 line-clamp-4 border-l-2 border-sep pl-2.5 text-sm text-hint">{e.content_excerpt}</blockquote>}
      {e.reason && <div className="mt-1.5 text-xs"><Bot size={12} className="mr-1 inline" />{e.reason} · score {e.score.toFixed(2)}</div>}
      {e.resolution ? (
        <div className="mt-2 text-xs font-medium text-hint">Решение: {e.resolution === 'false_positive' ? 'ложное срабатывание' : e.resolution}</div>
      ) : (
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Button variant="secondary" className="h-9 text-sm" disabled={busy} onClick={() => onResolve('false_positive')}><RotateCcw size={15} /> Ложное</Button>
          <Button variant="secondary" className="h-9 text-sm" disabled={busy} onClick={() => onResolve('confirmed')}><Check size={15} /> Верно</Button>
        </div>
      )}
    </Card>
  );
}

function Sanctions() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['admin', 'sanctions'], queryFn: api.admin.sanctions });
  const unban = useMutation({
    mutationFn: (userId: number) => api.admin.unban(userId),
    onSuccess: () => { toast('Санкции сняты', 'success'); void qc.invalidateQueries({ queryKey: ['admin'] }); },
    onError: (e) => toast(e.message, 'error'),
  });
  if (isLoading) return <ListSkeleton count={3} />;
  if (error || !data) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (!data.length) return <EmptyState title="Активных санкций нет" />;
  return (
    <div className="space-y-2.5">
      {data.map((s) => (
        <Card key={s.id} className="flex items-center gap-3">
          <Avatar user={s.user} size={40} />
          <div className="min-w-0 flex-1">
            <div className="truncate font-semibold">{displayName(s.user)}</div>
            <div className="text-xs text-hint">{s.type === 'ban' ? '🔨 Бан' : '🔇 Мут'}{s.until ? ` до ${new Date(s.until).toLocaleString('ru-RU')}` : ' навсегда'}</div>
            <div className="line-clamp-2 text-xs text-hint">{s.reason}</div>
          </div>
          <Button variant="secondary" className="h-9 px-3 text-sm" disabled={unban.isPending} onClick={() => unban.mutate(s.user.id)}>Снять</Button>
        </Card>
      ))}
    </div>
  );
}

function Countries() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['admin', 'countries'], queryFn: api.admin.countries });
  const [adding, setAdding] = useState(false);
  const [cityFor, setCityFor] = useState<AdminCountry | null>(null);
  const toggle = useMutation({
    mutationFn: (c: AdminCountry) => api.admin.patchCountry(c.id, { is_active: !c.is_active }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['admin', 'countries'] }); void qc.invalidateQueries({ queryKey: ['countries'] }); },
  });
  if (isLoading) return <ListSkeleton count={4} />;
  if (error || !data) return <ErrorState error={error} onRetry={() => refetch()} />;
  return (
    <div className="space-y-2.5">
      <Button className="w-full" onClick={() => setAdding(true)}><Plus size={18} /> Добавить страну</Button>
      {data.map((c) => (
        <Card key={c.id} className={c.is_active ? '' : 'opacity-60'}>
          <div className="flex items-center gap-3">
            <div className="text-2xl">{c.flag}</div>
            <div className="min-w-0 flex-1">
              <div className="font-semibold">{c.name_ru} <span className="text-xs text-hint">{c.code}{c.is_origin ? ' · родина' : ''}</span></div>
              <div className="truncate text-xs text-hint">{c.cities.map((ci) => ci.name_ru).join(', ') || 'нет городов'}</div>
            </div>
            <button type="button" className="tap rounded-full bg-bg p-2 text-hint" onClick={() => setCityFor(c)} aria-label="Добавить город"><Plus size={16} /></button>
            <button type="button" className="tap rounded-full bg-bg p-2 text-hint" onClick={() => toggle.mutate(c)} aria-label="Вкл/выкл">{c.is_active ? <Eye size={16} /> : <EyeOff size={16} />}</button>
          </div>
        </Card>
      ))}
      <NameSheet open={adding} title="Новая страна" withCode onClose={() => setAdding(false)}
        onSubmit={async (v) => { await api.admin.addCountry(v); toast('Страна добавлена. В группе выполните /setup_topics', 'success'); void qc.invalidateQueries({ queryKey: ['admin', 'countries'] }); void qc.invalidateQueries({ queryKey: ['countries'] }); }} />
      <NameSheet open={!!cityFor} title={`Город · ${cityFor?.name_ru ?? ''}`} onClose={() => setCityFor(null)}
        onSubmit={async (v) => { await api.admin.addCity(cityFor!.id, v); toast('Город добавлен', 'success'); void qc.invalidateQueries({ queryKey: ['admin', 'countries'] }); void qc.invalidateQueries({ queryKey: ['countries'] }); }} />
    </div>
  );
}

function NameSheet({ open, title, withCode, onClose, onSubmit }: {
  open: boolean; title: string; withCode?: boolean; onClose: () => void; onSubmit: (v: Record<string, string>) => Promise<void>;
}) {
  const [v, setV] = useState({ code: '', flag: '', name_ru: '', name_en: '', name_tk: '' });
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const submit = async () => {
    setBusy(true);
    try {
      const body: Record<string, string> = { name_ru: v.name_ru, name_en: v.name_en, name_tk: v.name_tk };
      if (withCode) Object.assign(body, { code: v.code, flag: v.flag || '🏳' });
      await onSubmit(body);
      setV({ code: '', flag: '', name_ru: '', name_en: '', name_tk: '' });
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Ошибка', 'error');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet open={open} onClose={onClose} title={title}>
      <div className="space-y-3 pb-2">
        {withCode && (
          <div className="grid grid-cols-2 gap-2">
            <TextField label="Код ISO" maxLength={2} value={v.code} onChange={(e) => setV({ ...v, code: e.target.value.toUpperCase() })} placeholder="PL" />
            <TextField label="Флаг" value={v.flag} onChange={(e) => setV({ ...v, flag: e.target.value })} placeholder="🇵🇱" />
          </div>
        )}
        <TextField label="Название (рус)" value={v.name_ru} onChange={(e) => setV({ ...v, name_ru: e.target.value })} />
        <TextField label="Название (eng)" value={v.name_en} onChange={(e) => setV({ ...v, name_en: e.target.value })} />
        <TextField label="Название (türkmen)" value={v.name_tk} onChange={(e) => setV({ ...v, name_tk: e.target.value })} />
        <Button className="w-full" loading={busy} disabled={!v.name_ru || !v.name_en || !v.name_tk || (withCode && v.code.length !== 2)} onClick={() => void submit()}>Добавить</Button>
      </div>
    </Sheet>
  );
}

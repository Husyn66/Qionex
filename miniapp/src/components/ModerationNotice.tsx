import { ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react';
import { CATEGORY_RU } from '@/lib/labels';
import type { ModerationStatus } from '@/lib/types';

export function ModerationNotice({ status, reason, categories }: { status: ModerationStatus; reason: string | null; categories: string[] }) {
  if (status === 'approved' || status === 'archived') return null;
  const conf = {
    pending: { icon: ShieldQuestion, tone: 'bg-sky-500/10 text-sky-600', title: 'Проверяется AI-модератором', text: 'Обычно это занимает несколько секунд.' },
    needs_review: { icon: ShieldQuestion, tone: 'bg-amber-500/10 text-amber-600', title: 'На ручной проверке', text: reason ?? 'Модератор посмотрит в ближайшее время.' },
    rejected: { icon: ShieldAlert, tone: 'bg-danger/10 text-danger', title: 'Не прошло модерацию', text: reason ?? 'Нарушение правил сообщества.' },
  }[status] ?? { icon: ShieldCheck, tone: '', title: '', text: '' };
  const Icon = conf.icon;
  return (
    <div className={`flex gap-3 rounded-2xl p-3.5 ${conf.tone}`}>
      <Icon size={20} className="mt-0.5 shrink-0" />
      <div className="text-sm">
        <div className="font-semibold">{conf.title}</div>
        <div className="opacity-90">{conf.text}</div>
        {categories.length > 0 && <div className="mt-1 text-xs opacity-80">{categories.map((c) => CATEGORY_RU[c] ?? c).join(' · ')}</div>}
      </div>
    </div>
  );
}

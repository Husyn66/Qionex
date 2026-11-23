import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ShieldCheck } from 'lucide-react';
import { Button, Card } from '@/components/ui';
import { useMainButton } from '@/hooks/useMainButton';
import { api } from '@/lib/api';
import { haptic } from '@/lib/telegram';

const RULES = [
  ['🤝', 'Взаимопомощь', 'Работа, жильё, документы, бизнес, посылки, учёба и культура — всё, что помогает жить за границей.'],
  ['🚫', 'Без политики', 'Любые политические темы, призывы к митингам, протестам и забастовкам удаляются автоматически.'],
  ['🔞', 'Без 18+ и насилия', 'Порнография, интим-услуги, угрозы, шок-контент и разжигание розни — бан.'],
  ['🕵️', 'Без мошенничества', '«Заработок без вложений», казино, наркотики, поддельные документы — бан.'],
  ['🤖', 'AI-модерация', 'Каждое объявление и сообщение проверяет AI. Новички первые 24 часа не могут отправлять ссылки и медиа.'],
] as const;

export function RulesGate() {
  const qc = useQueryClient();
  const accept = useMutation({
    mutationFn: api.acceptRules,
    onSuccess: (me) => { haptic.success(); window.scrollTo({ top: 0 }); qc.setQueryData(['me'], me); },
  });
  const native = useMainButton({ text: 'Принимаю правила', loading: accept.isPending, onClick: () => accept.mutate() });
  return (
    <div className="animate-fade-up min-h-screen space-y-3 p-5 pb-28">
      <div className="flex flex-col items-center pt-6 text-center">
        <div className="flex h-16 w-16 items-center justify-center rounded-3xl bg-accent text-accent-fg shadow-lg shadow-black/10"><ShieldCheck size={34} /></div>
        <h1 className="mt-4 text-[26px] font-bold leading-tight">Salam, земляк! 👋</h1>
        <p className="mt-1 text-[15px] text-hint">Супер-апп туркменистанцев за рубежом. Пара правил, чтобы здесь было безопасно:</p>
      </div>
      {RULES.map(([emoji, title, text]) => (
        <Card key={title} className="flex gap-3">
          <div className="text-2xl">{emoji}</div>
          <div><div className="font-semibold">{title}</div><div className="text-sm text-hint">{text}</div></div>
        </Card>
      ))}
      {!native && <Button className="w-full" loading={accept.isPending} onClick={() => accept.mutate()}>Принимаю правила</Button>}
    </div>
  );
}

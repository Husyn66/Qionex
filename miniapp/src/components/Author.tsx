import { useMutation } from '@tanstack/react-query';
import { Handshake, Sparkles } from 'lucide-react';
import { api } from '@/lib/api';
import { displayName } from '@/lib/format';
import type { UserPublic } from '@/lib/types';
import { useToast } from './Toast';
import { Avatar, Button, Card, Verified } from './ui';

export function AuthorCard({ user, label = 'Автор' }: { user: UserPublic; label?: string }) {
  return (
    <Card className="flex items-center gap-3">
      <Avatar user={user} size={44} />
      <div className="min-w-0 flex-1">
        <div className="text-xs text-hint">{label}</div>
        <div className="flex items-center gap-1 truncate font-semibold">
          {displayName(user)} {user.is_verified && <Verified />}
        </div>
      </div>
      <div className="flex flex-col items-end">
        <div className="flex items-center gap-1 text-[15px] font-bold text-amber-500"><Sparkles size={15} />{user.karma}</div>
        <div className="text-[11px] text-hint">карма</div>
      </div>
    </Card>
  );
}

export function DealButton({ objectType, objectId, ownerId, meId }: { objectType: 'listing' | 'trip' | 'service'; objectId: number; ownerId: number; meId?: number }) {
  const toast = useToast();
  const mutation = useMutation({
    mutationFn: () => api.createDeal({ object_type: objectType, object_id: objectId }),
    onSuccess: () => toast('Отметили! Когда земляк подтвердит сделку, вы оба получите карму 🌟', 'success'),
    onError: (e) => toast(e.message, 'error'),
  });
  if (!meId || meId === ownerId) return null;
  return (
    <Button variant="secondary" className="w-full" loading={mutation.isPending} disabled={mutation.isSuccess} onClick={() => mutation.mutate()}>
      <Handshake size={18} /> {mutation.isSuccess ? 'Сделка отмечена' : 'Сделка состоялась'}
    </Button>
  );
}

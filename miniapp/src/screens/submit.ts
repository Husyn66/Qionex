import type { SubmitResult } from '@/lib/types';

export function submitMessage(res: SubmitResult): { text: string; tone: 'success' | 'error' | 'info' } {
  switch (res.status) {
    case 'approved':
      return { text: '✅ Прошло AI-модерацию и опубликовано', tone: 'success' };
    case 'rejected':
      return { text: `⛔️ Отклонено: ${res.reason ?? 'нарушение правил'}`, tone: 'error' };
    case 'needs_review':
      return { text: '🕵️ Отправлено модератору на ручную проверку', tone: 'info' };
    default:
      return { text: '⏳ AI-проверка займёт немного времени — мы пришлём уведомление', tone: 'info' };
  }
}

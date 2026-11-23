import { X } from 'lucide-react';
import { useEffect, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prev;
    };
  }, [open]);
  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-[2px]" onClick={onClose} />
      <div className="animate-sheet relative max-h-[85vh] w-full overflow-hidden rounded-t-3xl bg-bg">
        <div className="flex items-center justify-between px-4 pb-2 pt-3">
          <div className="text-[17px] font-semibold">{title}</div>
          <button type="button" onClick={onClose} className="tap rounded-full bg-card p-1.5 text-hint" aria-label="Закрыть">
            <X size={18} />
          </button>
        </div>
        <div className="max-h-[calc(85vh-56px)] overflow-y-auto px-4 pb-[max(env(safe-area-inset-bottom),16px)]">{children}</div>
      </div>
    </div>,
    document.body,
  );
}

import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { haptic } from '@/lib/telegram';

type Tone = 'success' | 'error' | 'info';
const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ id: number; text: string; tone: Tone } | null>(null);
  const show = useCallback((text: string, tone: Tone = 'info') => {
    if (tone === 'success') haptic.success();
    if (tone === 'error') haptic.error();
    const id = Date.now();
    setToast({ id, text, tone });
    setTimeout(() => setToast((t) => (t?.id === id ? null : t)), 3200);
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {children}
      {toast && createPortal(
        <div className="pointer-events-none fixed inset-x-0 top-3 z-[60] flex justify-center px-4">
          <div key={toast.id} className={`animate-fade-up max-w-md rounded-2xl px-4 py-3 text-sm font-medium text-white shadow-lg ${
            toast.tone === 'error' ? 'bg-red-500' : toast.tone === 'success' ? 'bg-emerald-600' : 'bg-neutral-800'}`}>
            {toast.text}
          </div>
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);

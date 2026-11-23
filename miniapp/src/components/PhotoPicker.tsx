import { ImagePlus, Loader2, X } from 'lucide-react';
import { useRef, useState } from 'react';
import { api, mediaUrl } from '@/lib/api';
import { Label } from './Field';
import { useToast } from './Toast';

export function PhotoPicker({ value, onChange }: { value: string | null; onChange: (url: string | null) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [loading, setLoading] = useState(false);
  const toast = useToast();

  async function pick(file: File | undefined) {
    if (!file) return;
    setLoading(true);
    try {
      const { url } = await api.uploadImage(file);
      onChange(url);
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Ошибка загрузки', 'error');
    } finally {
      setLoading(false);
      if (input.current) input.current.value = '';
    }
  }

  return (
    <div>
      <Label hint="проверяется AI">Фото</Label>
      {value ? (
        <div className="relative overflow-hidden rounded-2xl">
          <img src={mediaUrl(value)} alt="" className="h-44 w-full object-cover" />
          <button type="button" onClick={() => onChange(null)} className="tap absolute right-2 top-2 rounded-full bg-black/50 p-1.5 text-white" aria-label="Удалить фото">
            <X size={16} />
          </button>
        </div>
      ) : (
        <button type="button" onClick={() => input.current?.click()} disabled={loading}
          className="tap flex h-24 w-full items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-sep bg-card text-sm font-medium text-hint">
          {loading ? <Loader2 size={20} className="animate-spin" /> : <ImagePlus size={20} />}
          {loading ? 'Загружаем и проверяем…' : 'Добавить фото'}
        </button>
      )}
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => void pick(e.target.files?.[0])} />
    </div>
  );
}

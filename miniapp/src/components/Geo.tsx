import { Check, ChevronDown, MapPin } from 'lucide-react';
import { useState } from 'react';
import { useCountries } from '@/hooks/queries';
import { useGeo } from '@/lib/geo';
import { haptic } from '@/lib/telegram';
import type { Country } from '@/lib/types';
import { Sheet } from './Sheet';
import { Skeleton } from './Skeleton';
import { Chip, cx } from './ui';

/** Global country/city filter shown on top of feeds. */
export function GeoBar() {
  const { data: countries, isLoading } = useCountries();
  const { countryId, cityId, setGeo } = useGeo();
  const [citySheet, setCitySheet] = useState(false);
  const country = countries?.find((c) => c.id === countryId);
  const city = country?.cities.find((c) => c.id === cityId);
  const list = (countries ?? []).filter((c) => !c.is_origin);

  if (isLoading) {
    return (
      <div className="flex gap-2 overflow-hidden px-4 py-2">
        {[64, 88, 72, 96].map((w) => <Skeleton key={w} className="h-8 shrink-0 rounded-full" />)}
      </div>
    );
  }
  return (
    <>
      <div className="no-scrollbar flex gap-2 overflow-x-auto px-4 py-2">
        <Chip active={countryId == null} onClick={() => { haptic.select(); setGeo(null); }}>🌍 Все страны</Chip>
        {list.map((c) => (
          <Chip key={c.id} active={c.id === countryId} onClick={() => { haptic.select(); setGeo(c.id); }}>
            {c.flag} {c.name_ru}
          </Chip>
        ))}
      </div>
      {country && country.cities.length > 0 && (
        <div className="px-4 pb-1">
          <button type="button" onClick={() => setCitySheet(true)} className="tap inline-flex items-center gap-1.5 text-sm font-medium text-link">
            <MapPin size={15} /> {city ? city.name_ru : 'Все города'} <ChevronDown size={15} />
          </button>
        </div>
      )}
      {country && (
        <CitySheet
          open={citySheet}
          onClose={() => setCitySheet(false)}
          country={country}
          value={cityId}
          allowAll
          onSelect={(id) => { setGeo(country.id, id); setCitySheet(false); }}
        />
      )}
    </>
  );
}

function OptionRow({ active, label, onClick }: { active: boolean; label: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="tap flex w-full items-center justify-between border-b border-sep py-3.5 text-left text-[15px] last:border-0">
      <span>{label}</span>
      {active && <Check size={18} className="text-accent" />}
    </button>
  );
}

export function CitySheet({ open, onClose, country, value, onSelect, allowAll }: {
  open: boolean; onClose: () => void; country: Country; value: number | null; onSelect: (id: number | null) => void; allowAll?: boolean;
}) {
  return (
    <Sheet open={open} onClose={onClose} title={`${country.flag} Город`}>
      <div className="rounded-2xl bg-card px-4">
        {allowAll && <OptionRow active={value == null} label="Все города" onClick={() => onSelect(null)} />}
        {country.cities.map((c) => <OptionRow key={c.id} active={c.id === value} label={c.name_ru} onClick={() => onSelect(c.id)} />)}
      </div>
    </Sheet>
  );
}

export function CountrySheet({ open, onClose, value, onSelect, includeOrigin = false, allowAll = false }: {
  open: boolean; onClose: () => void; value: number | null; onSelect: (id: number | null) => void; includeOrigin?: boolean; allowAll?: boolean;
}) {
  const { data: countries } = useCountries();
  return (
    <Sheet open={open} onClose={onClose} title="Страна">
      <div className="rounded-2xl bg-card px-4">
        {allowAll && <OptionRow active={value == null} label="🌍 Любая страна" onClick={() => onSelect(null)} />}
        {(countries ?? []).filter((c) => includeOrigin || !c.is_origin).map((c) => (
          <OptionRow key={c.id} active={c.id === value} label={`${c.flag} ${c.name_ru}`} onClick={() => onSelect(c.id)} />
        ))}
      </div>
    </Sheet>
  );
}

/** Form control: country + optional city. */
export function GeoField({ countryId, cityId, onChange, label = 'Где', includeOrigin = false, requireCity = false }: {
  countryId: number | null; cityId: number | null; onChange: (countryId: number | null, cityId: number | null) => void;
  label?: string; includeOrigin?: boolean; requireCity?: boolean;
}) {
  const { data: countries } = useCountries();
  const [sheet, setSheet] = useState<'country' | 'city' | null>(null);
  const country = countries?.find((c) => c.id === countryId) ?? null;
  const city = country?.cities.find((c) => c.id === cityId) ?? null;
  return (
    <div>
      <div className="mb-1.5 px-1 text-[13px] font-medium text-hint">{label}</div>
      <div className="grid grid-cols-2 gap-2">
        <button type="button" onClick={() => setSheet('country')} className={cx('tap flex h-12 items-center justify-between rounded-xl bg-card px-3.5 text-left text-[15px]', !country && 'text-hint')}>
          <span className="truncate">{country ? `${country.flag} ${country.name_ru}` : 'Страна'}</span><ChevronDown size={16} className="shrink-0 text-hint" />
        </button>
        <button type="button" disabled={!country} onClick={() => setSheet('city')} className={cx('tap flex h-12 items-center justify-between rounded-xl bg-card px-3.5 text-left text-[15px] disabled:opacity-50', !city && 'text-hint')}>
          <span className="truncate">{city ? city.name_ru : requireCity ? 'Город' : 'Любой город'}</span><ChevronDown size={16} className="shrink-0 text-hint" />
        </button>
      </div>
      <CountrySheet open={sheet === 'country'} onClose={() => setSheet(null)} value={countryId} includeOrigin={includeOrigin}
        onSelect={(id) => { onChange(id, null); setSheet(null); }} />
      {country && (
        <CitySheet open={sheet === 'city'} onClose={() => setSheet(null)} country={country} value={cityId} allowAll={!requireCity}
          onSelect={(id) => { onChange(country.id, id); setSheet(null); }} />
      )}
    </div>
  );
}

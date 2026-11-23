import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useMe } from '@/hooks/queries';
import { storage } from './format';

interface GeoState {
  countryId: number | null;
  cityId: number | null;
  setGeo: (countryId: number | null, cityId?: number | null) => void;
}

const GeoContext = createContext<GeoState | null>(null);
const saved = storage<{ countryId: number | null; cityId: number | null; touched: boolean }>('geo-filter', {
  countryId: null,
  cityId: null,
  touched: false,
});

export function GeoProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState(saved.get);
  const { data: me } = useMe();

  // First launch: default the feed to the country the user lives in.
  useEffect(() => {
    if (!state.touched && me?.country_id && state.countryId == null) {
      setState((s) => ({ ...s, countryId: me.country_id, cityId: null }));
    }
  }, [me?.country_id, state.touched, state.countryId]);

  const setGeo = useCallback((countryId: number | null, cityId: number | null = null) => {
    const next = { countryId, cityId, touched: true };
    saved.set(next);
    setState(next);
  }, []);

  const value = useMemo(() => ({ countryId: state.countryId, cityId: state.cityId, setGeo }), [state, setGeo]);
  return <GeoContext.Provider value={value}>{children}</GeoContext.Provider>;
}

export function useGeo(): GeoState {
  const ctx = useContext(GeoContext);
  if (!ctx) throw new Error('useGeo outside GeoProvider');
  return ctx;
}

import { useQuery } from '@tanstack/react-query';
import { api, fetchMeta } from '@/lib/api';

export const useMe = () => useQuery({ queryKey: ['me'], queryFn: api.me, staleTime: 60_000 });
export const useCountries = () => useQuery({ queryKey: ['countries'], queryFn: api.countries, staleTime: 10 * 60_000 });

export function useCountry(id: number | null | undefined) {
  const { data } = useCountries();
  return data?.find((c) => c.id === id) ?? null;
}

export const useMeta = () => useQuery({ queryKey: ['meta'], queryFn: fetchMeta, staleTime: Infinity });
export const useMyContent = () => useQuery({ queryKey: ['my-content'], queryFn: api.myContent });

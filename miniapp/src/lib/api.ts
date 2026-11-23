import { getAuthHeader } from './telegram';
import type {
  AdminCountry, Country, Deal, Listing, Me, ModerationEvent, MyContent, Page, QueueItem, Sanction, Service,
  ServiceDetail, Stats, SubmitResult, Trip, TripStatus,
} from './types';

const BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

type Query = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

function qs(params?: Query): string {
  if (!params) return '';
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue;
    if (Array.isArray(value)) value.forEach((v) => sp.append(key, String(v)));
    else sp.append(key, String(value));
  }
  const s = sp.toString();
  return s ? `?${s}` : '';
}

async function request<T>(method: string, path: string, body?: unknown, params?: Query): Promise<T> {
  const headers: Record<string, string> = { Authorization: getAuthHeader() };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }
  const res = await fetch(`${BASE}/api${path}${qs(params)}`, { method, headers, body: payload });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    let message = `Ошибка ${res.status}`;
    if (data?.detail) {
      message = Array.isArray(data.detail)
        ? data.detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, '')).join('; ')
        : String(data.detail);
    }
    throw new ApiError(res.status, message);
  }
  return data as T;
}

export const mediaUrl = (url: string | null | undefined) => (url && url.startsWith('/') ? `${BASE}${url}` : url ?? '');

export const api = {
  me: () => request<Me>('GET', '/me'),
  updateMe: (body: { country_id?: number | null; city_id?: number | null; bio?: string | null }) =>
    request<Me>('PATCH', '/me', body),
  acceptRules: () => request<Me>('POST', '/me/accept-rules'),
  myContent: () => request<MyContent>('GET', '/me/content'),
  countries: () => request<Country[]>('GET', '/countries'),

  services: (params: Query) => request<Page<Service>>('GET', '/services', undefined, params),
  service: (id: number) => request<ServiceDetail>('GET', `/services/${id}`),
  createService: (body: unknown) => request<SubmitResult>('POST', '/services', body),
  updateService: (id: number, body: unknown) => request<SubmitResult>('PUT', `/services/${id}`, body),
  deleteService: (id: number) => request<void>('DELETE', `/services/${id}`),
  review: (id: number, body: { rating: number; text: string }) => request<SubmitResult>('POST', `/services/${id}/reviews`, body),

  listings: (params: Query) => request<Page<Listing>>('GET', '/listings', undefined, params),
  listing: (id: number) => request<Listing>('GET', `/listings/${id}`),
  createListing: (body: unknown) => request<SubmitResult>('POST', '/listings', body),
  updateListing: (id: number, body: unknown) => request<SubmitResult>('PUT', `/listings/${id}`, body),
  deleteListing: (id: number) => request<void>('DELETE', `/listings/${id}`),

  trips: (params: Query) => request<Page<Trip>>('GET', '/trips', undefined, params),
  trip: (id: number) => request<Trip>('GET', `/trips/${id}`),
  createTrip: (body: unknown) => request<SubmitResult>('POST', '/trips', body),
  setTripStatus: (id: number, trip_status: TripStatus) => request<Trip>('PATCH', `/trips/${id}/status`, { trip_status }),
  deleteTrip: (id: number) => request<void>('DELETE', `/trips/${id}`),

  createDeal: (body: { object_type: string; object_id: number; comment?: string }) => request<Deal>('POST', '/deals', body),
  confirmDeal: (id: number) => request<Deal>('POST', `/deals/${id}/confirm`),
  declineDeal: (id: number) => request<Deal>('POST', `/deals/${id}/decline`),

  uploadImage: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ url: string }>('POST', '/uploads/image', form);
  },

  admin: {
    stats: () => request<Stats>('GET', '/admin/stats'),
    events: (params: Query) => request<Page<ModerationEvent>>('GET', '/admin/events', undefined, params),
    resolve: (id: number, resolution: 'confirmed' | 'false_positive') =>
      request<ModerationEvent>('POST', `/admin/events/${id}/resolve`, { resolution }),
    queue: () => request<QueueItem[]>('GET', '/admin/queue'),
    decide: (type: string, id: number, action: 'approve' | 'reject', reason?: string) =>
      request<void>('POST', `/admin/queue/${type}/${id}/${action}`, { reason: reason ?? null }),
    sanctions: () => request<Sanction[]>('GET', '/admin/sanctions'),
    unban: (userId: number) => request<unknown>('POST', `/admin/users/${userId}/unban`),
    countries: () => request<AdminCountry[]>('GET', '/admin/countries'),
    addCountry: (body: unknown) => request<AdminCountry>('POST', '/admin/countries', body),
    patchCountry: (id: number, body: unknown) => request<AdminCountry>('PATCH', `/admin/countries/${id}`, body),
    addCity: (countryId: number, body: unknown) => request<unknown>('POST', `/admin/countries/${countryId}/cities`, body),
    digestPreview: () => request<{ messages: string[] }>('GET', '/admin/digest/preview'),
    digestPublish: () => request<{ sent: number }>('POST', '/admin/digest/publish'),
  },
};

export interface Meta { bot_username: string; verified_karma_threshold: number; sandbox_hours: number; sandbox_messages: number }
export const fetchMeta = () => request<Meta>('GET', '/meta');

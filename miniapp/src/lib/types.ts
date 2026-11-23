export type ModerationStatus = 'pending' | 'approved' | 'rejected' | 'needs_review' | 'archived';
export type ListingKind = 'job_vacancy' | 'job_resume' | 'housing_offer' | 'housing_request';
export type TripCarry = 'documents' | 'parcel' | 'small_items' | 'companion';
export type TripStatus = 'active' | 'full' | 'completed' | 'cancelled';

export interface City { id: number; country_id: number; name_ru: string; name_en: string; name_tk: string }
export interface Country {
  id: number; code: string; name_ru: string; name_en: string; name_tk: string; flag: string; is_origin: boolean;
  cities: City[];
}
export interface CountryShort { id: number; code: string; name_ru: string; flag: string }
export interface CityShort { id: number; name_ru: string }

export interface UserPublic {
  id: number; username: string | null; first_name: string; last_name: string | null; photo_url: string | null;
  karma: number; is_verified: boolean; country: CountryShort | null;
}
export interface Me extends UserPublic {
  language_code: string | null; country_id: number | null; city_id: number | null; city: CityShort | null;
  bio: string | null; is_admin: boolean; warnings: number; rules_accepted_at: string | null; created_at: string;
  sandbox: boolean;
}

interface Moderated { status: ModerationStatus; moderation_reason: string | null; moderation_categories: string[] }

export interface Service extends Moderated {
  id: number; kind: 'specialist' | 'company'; category: string; name: string; description: string;
  country: CountryShort; city: CityShort | null; address: string | null; telegram_username: string | null;
  phone: string | null; website: string | null; languages: string[]; photo_url: string | null;
  is_verified: boolean; rating_avg: string; rating_count: number; views: number; owner: UserPublic; created_at: string;
}
export interface Review { id: number; rating: number; text: string; status: string; author: UserPublic; created_at: string }
export interface ServiceDetail extends Service { reviews: Review[]; my_review: Review | null }

export interface Listing extends Moderated {
  id: number; kind: ListingKind; title: string; description: string; country: CountryShort; city: CityShort | null;
  price_min: number | null; price_max: number | null; currency: string; price_period: string;
  attributes: Record<string, string | number | boolean | null>; contact: string | null; photo_url: string | null;
  views: number; owner: UserPublic; published_at: string | null; created_at: string;
}

export interface Trip extends Moderated {
  id: number; from_country: CountryShort; from_city: CityShort | null; to_country: CountryShort; to_city: CityShort | null;
  departure_date: string; flexible_days: number; carry: TripCarry[]; capacity_kg: string | null;
  reward_note: string | null; note: string; trip_status: TripStatus; views: number; owner: UserPublic; created_at: string;
}

export interface Deal {
  id: number; object_type: 'listing' | 'trip' | 'service'; object_id: number; status: 'pending' | 'confirmed' | 'declined';
  comment: string | null; initiator: UserPublic; counterparty: UserPublic; created_at: string; confirmed_at: string | null;
}

export interface Page<T> { items: T[]; total: number; offset: number; limit: number }
export interface SubmitResult { id: number; status: ModerationStatus; reason: string | null; categories: string[] }
export interface MyContent { listings: Listing[]; trips: Trip[]; services: Service[]; deals: Deal[] }

export interface ModerationEvent {
  id: number; user: UserPublic | null; chat_id: number | null; message_id: number | null; object_type: string | null;
  object_id: number | null; source: string; decision: string; action: string; categories: string[]; score: number;
  reason: string | null; content_excerpt: string | null; details: Record<string, unknown>; resolution: string | null;
  reviewed_by: number | null; created_at: string;
}
export interface QueueItem {
  object_type: 'listing' | 'trip' | 'service' | 'review'; object_id: number; status: ModerationStatus; title: string;
  text: string; photo_url: string | null; categories: string[]; reason: string | null; owner: UserPublic; created_at: string;
}
export interface Sanction { id: number; user: UserPublic; type: string; reason: string; until: string | null; issued_by: number | null; created_at: string }
export interface Stats {
  users_total: number; users_new_7d: number; verified_users: number; listings_by_status: Record<string, number>;
  trips_by_status: Record<string, number>; services_by_status: Record<string, number>; events_24h: number;
  events_by_category_7d: Record<string, number>; active_sanctions: number; review_queue: number; retry_queue: number;
  ai_enabled: boolean;
}
export interface AdminCountry {
  id: number; code: string; name_ru: string; name_en: string; name_tk: string; flag: string; is_active: boolean;
  is_origin: boolean; sort_order: number; cities: (City & { is_active: boolean; sort_order: number })[];
}

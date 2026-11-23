import type { ListingKind, ModerationStatus, TripCarry, TripStatus } from './types';

export const SERVICE_CATEGORIES: Record<string, { label: string; emoji: string }> = {
  lawyer: { label: 'Юристы', emoji: '⚖️' },
  translator: { label: 'Переводчики', emoji: '🗣' },
  documents: { label: 'Документы', emoji: '📑' },
  master: { label: 'Мастера', emoji: '🛠' },
  doctor: { label: 'Врачи', emoji: '🩺' },
  logistics: { label: 'Логистика', emoji: '🚚' },
  cafe: { label: 'Кафе', emoji: '🍽' },
  shop: { label: 'Магазины', emoji: '🛍' },
  education: { label: 'Обучение', emoji: '🎓' },
  finance: { label: 'Финансы', emoji: '💳' },
  beauty: { label: 'Красота', emoji: '💇' },
  auto: { label: 'Авто', emoji: '🚗' },
  realty: { label: 'Недвижимость', emoji: '🏢' },
  other: { label: 'Другое', emoji: '✨' },
};

export const LISTING_KINDS: Record<ListingKind, { label: string; short: string; emoji: string; group: 'job' | 'housing' }> = {
  job_vacancy: { label: 'Вакансия', short: 'Вакансии', emoji: '💼', group: 'job' },
  job_resume: { label: 'Резюме', short: 'Резюме', emoji: '🙋', group: 'job' },
  housing_offer: { label: 'Сдаю жильё', short: 'Сдают', emoji: '🏠', group: 'housing' },
  housing_request: { label: 'Ищу жильё', short: 'Ищут', emoji: '🔑', group: 'housing' },
};

export const CARRY: Record<TripCarry, { label: string; emoji: string }> = {
  documents: { label: 'Документы', emoji: '📄' },
  parcel: { label: 'Посылка', emoji: '📦' },
  small_items: { label: 'Мелочи', emoji: '🎁' },
  companion: { label: 'Попутчик', emoji: '🧳' },
};

export const TRIP_STATUS: Record<TripStatus, { label: string; tone: string }> = {
  active: { label: 'Свободно', tone: 'bg-emerald-500/15 text-emerald-600' },
  full: { label: 'Мест нет', tone: 'bg-amber-500/15 text-amber-600' },
  completed: { label: 'Завершена', tone: 'bg-hint/15 text-hint' },
  cancelled: { label: 'Отменена', tone: 'bg-danger/15 text-danger' },
};

export const MODERATION_STATUS: Record<ModerationStatus, { label: string; tone: string }> = {
  pending: { label: 'На AI-проверке', tone: 'bg-sky-500/15 text-sky-600' },
  approved: { label: 'Опубликовано', tone: 'bg-emerald-500/15 text-emerald-600' },
  rejected: { label: 'Отклонено', tone: 'bg-danger/15 text-danger' },
  needs_review: { label: 'У модератора', tone: 'bg-amber-500/15 text-amber-600' },
  archived: { label: 'В архиве', tone: 'bg-hint/15 text-hint' },
};

export const CATEGORY_RU: Record<string, string> = {
  politics: 'Политика', extremism: 'Экстремизм', violence: 'Насилие', hate: 'Разжигание розни', sexual: '18+',
  sexual_minors: 'Несовершеннолетние', scam: 'Мошенничество', drugs: 'Наркотики', self_harm: 'Самоповреждение',
  spam: 'Спам', links: 'Ссылки', off_topic: 'Не по теме',
};

export const LANGUAGES: Record<string, string> = {
  tk: '🇹🇲 TK', ru: '🇷🇺 RU', en: '🇬🇧 EN', tr: '🇹🇷 TR', de: '🇩🇪 DE', ar: '🇦🇪 AR', ko: '🇰🇷 KO', pl: '🇵🇱 PL',
};

export const PERIODS: Record<string, string> = { month: '/мес', hour: '/час', day: '/день', week: '/нед', once: '' };
export const CURRENCIES = ['USD', 'EUR', 'TRY', 'AED', 'GBP', 'KRW', 'RUB', 'PLN', 'KZT', 'TMT'];

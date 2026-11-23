"""Seed reference data (countries/cities) and demo content.

python -m app.seed            # countries + cities + demo content (idempotent)
python -m app.seed --no-demo  # reference data only
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from app.db.session import SessionFactory, engine
from app.models import City, Country, Listing, Review, ServiceProvider, Trip, User
from app.models.enums import ModerationStatus
from app.services.content_moderation import recalc_rating

# code, flag, ru, en, tk, origin, sort, cities [(ru, en, tk)]
COUNTRIES: list[tuple] = [
    (
        "TM",
        "🇹🇲",
        "Туркменистан",
        "Turkmenistan",
        "Türkmenistan",
        True,
        1,
        [
            ("Ашхабад", "Ashgabat", "Aşgabat"),
            ("Туркменабат", "Turkmenabat", "Türkmenabat"),
            ("Мары", "Mary", "Mary"),
            ("Дашогуз", "Dashoguz", "Daşoguz"),
            ("Балканабат", "Balkanabat", "Balkanabat"),
            ("Туркменбаши", "Turkmenbashi", "Türkmenbaşy"),
        ],
    ),
    (
        "TR",
        "🇹🇷",
        "Турция",
        "Turkey",
        "Türkiýe",
        False,
        10,
        [
            ("Стамбул", "Istanbul", "Stambul"),
            ("Анкара", "Ankara", "Ankara"),
            ("Анталья", "Antalya", "Antalýa"),
            ("Измир", "Izmir", "Izmir"),
            ("Бурса", "Bursa", "Bursa"),
            ("Мерсин", "Mersin", "Mersin"),
            ("Алания", "Alanya", "Alanýa"),
        ],
    ),
    (
        "AE",
        "🇦🇪",
        "ОАЭ",
        "UAE",
        "BAE",
        False,
        20,
        [("Дубай", "Dubai", "Dubaý"), ("Абу-Даби", "Abu Dhabi", "Abu-Dabi"), ("Шарджа", "Sharjah", "Şarja")],
    ),
    (
        "RU",
        "🇷🇺",
        "Россия",
        "Russia",
        "Russiýa",
        False,
        30,
        [
            ("Москва", "Moscow", "Moskwa"),
            ("Санкт-Петербург", "Saint Petersburg", "Sankt-Peterburg"),
            ("Казань", "Kazan", "Kazan"),
            ("Екатеринбург", "Yekaterinburg", "Ýekaterinburg"),
        ],
    ),
    (
        "CY",
        "🇨🇾",
        "Кипр",
        "Cyprus",
        "Kipr",
        False,
        40,
        [
            ("Ларнака", "Larnaca", "Larnaka"),
            ("Лимассол", "Limassol", "Limasol"),
            ("Никосия", "Nicosia", "Nikosiýa"),
            ("Фамагуста", "Famagusta", "Famagusta"),
            ("Кирения", "Kyrenia", "Kireniýa"),
        ],
    ),
    (
        "DE",
        "🇩🇪",
        "Германия",
        "Germany",
        "Germaniýa",
        False,
        50,
        [
            ("Берлин", "Berlin", "Berlin"),
            ("Франкфурт", "Frankfurt", "Frankfurt"),
            ("Мюнхен", "Munich", "Mýunhen"),
            ("Гамбург", "Hamburg", "Gamburg"),
        ],
    ),
    (
        "US",
        "🇺🇸",
        "США",
        "USA",
        "ABŞ",
        False,
        60,
        [
            ("Нью-Йорк", "New York", "Nýu-Ýork"),
            ("Чикаго", "Chicago", "Çikago"),
            ("Лос-Анджелес", "Los Angeles", "Los-Anjeles"),
            ("Вашингтон", "Washington", "Waşington"),
        ],
    ),
    (
        "KR",
        "🇰🇷",
        "Южная Корея",
        "South Korea",
        "Günorta Koreýa",
        False,
        70,
        [("Сеул", "Seoul", "Seul"), ("Пусан", "Busan", "Pusan"), ("Инчхон", "Incheon", "Inçhon")],
    ),
    (
        "PL",
        "🇵🇱",
        "Польша",
        "Poland",
        "Polşa",
        False,
        80,
        [("Варшава", "Warsaw", "Warşawa"), ("Краков", "Krakow", "Krakow"), ("Вроцлав", "Wroclaw", "Wroslaw")],
    ),
    ("BY", "🇧🇾", "Беларусь", "Belarus", "Belarus", False, 90, [("Минск", "Minsk", "Minsk")]),
    (
        "KZ",
        "🇰🇿",
        "Казахстан",
        "Kazakhstan",
        "Gazagystan",
        False,
        100,
        [("Алматы", "Almaty", "Almaty"), ("Астана", "Astana", "Astana")],
    ),
    ("UZ", "🇺🇿", "Узбекистан", "Uzbekistan", "Özbegistan", False, 110, [("Ташкент", "Tashkent", "Daşkent")]),
    ("GB", "🇬🇧", "Великобритания", "United Kingdom", "Beýik Britaniýa", False, 120, [("Лондон", "London", "London")]),
    ("NL", "🇳🇱", "Нидерланды", "Netherlands", "Niderlandlar", False, 130, [("Амстердам", "Amsterdam", "Amsterdam")]),
    (
        "CN",
        "🇨🇳",
        "Китай",
        "China",
        "Hytaý",
        False,
        140,
        [("Гуанчжоу", "Guangzhou", "Guançžou"), ("Урумчи", "Urumqi", "Urumçi")],
    ),
    ("MY", "🇲🇾", "Малайзия", "Malaysia", "Malaýziýa", False, 150, [("Куала-Лумпур", "Kuala Lumpur", "Kuala-Lumpur")]),
]

DEMO_USERS = [
    (900000001, "merdan_law", "Мердан", "Ataýew", "TR", "Istanbul", 42, True),
    (900000002, "aylar_translate", "Айлар", "Berdiýewa", "AE", "Dubai", 31, True),
    (900000003, "serdar_cargo", "Сердар", None, "TR", "Istanbul", 18, False),
    (900000004, "gulnara_doc", "Гульнара", "Myradowa", "DE", "Berlin", 27, True),
    (900000005, "batyr_dev", "Батыр", None, "KR", "Seoul", 9, False),
    (900000006, "jeren_nyc", "Джерен", None, "US", "New York", 14, False),
    (900000007, "kerim_cy", "Керим", None, "CY", "Larnaca", 6, False),
]


async def seed_reference(session) -> None:
    for code, flag, ru, en, tk, origin, sort, cities in COUNTRIES:
        country = (await session.execute(select(Country).where(Country.code == code))).scalar_one_or_none()
        if country is None:
            country = Country(
                code=code, flag=flag, name_ru=ru, name_en=en, name_tk=tk, is_origin=origin, sort_order=sort
            )
            session.add(country)
            await session.flush()
        existing = {
            c.name_en for c in (await session.execute(select(City).where(City.country_id == country.id))).scalars()
        }
        for idx, (cru, cen, ctk) in enumerate(cities):
            if cen not in existing:
                session.add(City(country_id=country.id, name_ru=cru, name_en=cen, name_tk=ctk, sort_order=idx * 10))
    await session.commit()


async def _geo(session, code: str, city_en: str | None) -> tuple[int, int | None]:
    country = (await session.execute(select(Country).where(Country.code == code))).scalar_one()
    city_id = None
    if city_en:
        city_id = (
            await session.execute(select(City.id).where(City.country_id == country.id, City.name_en == city_en))
        ).scalar_one()
    return country.id, city_id


async def seed_demo(session) -> None:
    if (await session.execute(select(func.count(ServiceProvider.id)))).scalar_one():
        print("demo content already present — skipping")
        return
    now = datetime.now(UTC)
    for uid, username, first, last, code, city, karma, verified in DEMO_USERS:
        country_id, city_id = await _geo(session, code, city)
        session.add(
            User(
                id=uid,
                username=username,
                first_name=first,
                last_name=last,
                language_code="ru",
                country_id=country_id,
                city_id=city_id,
                karma=karma,
                is_verified=verified,
                rules_accepted_at=now,
                joined_group_at=now - timedelta(days=60),
                group_messages_count=50,
            )
        )
    await session.flush()

    approved = dict(status=ModerationStatus.APPROVED, published_at=now - timedelta(days=2))

    services = [
        (
            900000001,
            "specialist",
            "lawyer",
            "Мердан Атаев — миграционный юрист",
            "TR",
            "Istanbul",
            "Помогаю с ikamet (ВНЖ), рабочими разрешениями, продлением виз и депортационными вопросами. "
            "Консультации на туркменском, русском и турецком. Первичная консультация бесплатно.",
            "merdan_law",
            ["tk", "ru", "tr"],
            True,
            259,
        ),
        (
            900000002,
            "specialist",
            "translator",
            "Айлар — нотариальные переводы",
            "AE",
            "Dubai",
            "Переводы документов с туркменского и русского на английский и арабский, легализация, апостиль. "
            "Срочные переводы за 24 часа.",
            "aylar_translate",
            ["tk", "ru", "en", "ar"],
            True,
            147,
        ),
        (
            900000003,
            "company",
            "logistics",
            "Serdar Cargo — Стамбул ⇄ Ашхабад",
            "TR",
            "Istanbul",
            "Еженедельная доставка посылок и коммерческих грузов Стамбул — Ашхабад — Мары. Страховка, "
            "отслеживание, доставка до двери.",
            "serdar_cargo",
            ["tk", "ru", "tr"],
            False,
            378,
        ),
        (
            900000004,
            "specialist",
            "doctor",
            "Гульнара Мурадова — семейный врач",
            "DE",
            "Berlin",
            "Помогу разобраться с немецкой системой страхования, запишу к профильным специалистам, "
            "консультации на русском и туркменском.",
            "gulnara_doc",
            ["tk", "ru", "de"],
            True,
            84,
        ),
        (
            900000001,
            "company",
            "cafe",
            "Ресторан «Ak öý» — туркменская кухня",
            "TR",
            "Istanbul",
            "Плов, дограма, манты, чорба и свежий чурек каждый день. Банкеты и тои до 120 гостей, район Аксарай.",
            "merdan_law",
            ["tk", "ru", "tr"],
            True,
            623,
        ),
        (
            900000006,
            "specialist",
            "documents",
            "Джерен — документы и Green Card",
            "US",
            "New York",
            "Заполнение анкет DV Lottery, помощь с SSN, водительскими правами и арендой в Нью-Йорке.",
            "jeren_nyc",
            ["tk", "ru", "en"],
            False,
            56,
        ),
        (
            900000007,
            "specialist",
            "master",
            "Керим — ремонт и сантехника",
            "CY",
            "Larnaca",
            "Сантехника, электрика, мелкий ремонт квартир в Ларнаке и Никосии. Работаю аккуратно, гарантия.",
            "kerim_cy",
            ["tk", "ru", "en"],
            False,
            105,
        ),
        (
            900000005,
            "specialist",
            "education",
            "Батыр — подготовка к TOPIK",
            "KR",
            "Seoul",
            "Подготовка к экзамену TOPIK и поступлению в корейские университеты, помощь со стипендией GKS.",
            "batyr_dev",
            ["tk", "ru", "ko"],
            False,
            42,
        ),
    ]
    providers: list[ServiceProvider] = []
    for owner, kind, cat, name, code, city, desc, tg, langs, verified, views in services:
        country_id, city_id = await _geo(session, code, city)
        p = ServiceProvider(
            owner_id=owner,
            kind=kind,
            category=cat,
            name=name,
            description=desc,
            country_id=country_id,
            city_id=city_id,
            telegram_username=tg,
            languages=langs,
            is_verified=verified,
            views=views,
            **approved,
        )
        session.add(p)
        providers.append(p)
    await session.flush()
    review_texts = [
        (5, "Всё сделали быстро и честно, объяснили на туркменском. Sag bolsun!"),
        (5, "Очень рекомендую землякам, отношение как к родным."),
        (4, "Хороший сервис, немного задержали сроки, но результат отличный."),
        (5, "Помогли в сложной ситуации, спасибо огромное!"),
        (4, "Цены адекватные, качество на уровне."),
    ]
    user_ids = [u[0] for u in DEMO_USERS]
    for idx, provider in enumerate(providers):
        authors = [uid for uid in user_ids if uid != provider.owner_id][: 2 + idx % 4]
        for j, author in enumerate(authors):
            rating, text = review_texts[(idx + j) % len(review_texts)]
            session.add(
                Review(
                    provider_id=provider.id,
                    author_id=author,
                    rating=rating,
                    text=text,
                    status=ModerationStatus.APPROVED,
                )
            )
    await session.flush()
    for provider in providers:
        await recalc_rating(session, provider.id)

    listings = [
        (
            900000003,
            "job_vacancy",
            "Повар на туркменскую кухню",
            "TR",
            "Istanbul",
            25000,
            35000,
            "TRY",
            "month",
            "Ищем повара со знанием туркменской и турецкой кухни. Официальное оформление, питание, помощь с ikamet.",
            {"schedule": "6/1", "experience": "от 1 года"},
        ),
        (
            900000002,
            "job_vacancy",
            "Администратор в салон красоты",
            "AE",
            "Dubai",
            4000,
            5500,
            "AED",
            "month",
            "Салон в Business Bay ищет администратора со знанием русского и английского. Визу оформляем.",
            {"schedule": "5/2", "visa": "да"},
        ),
        (
            900000005,
            "job_resume",
            "Frontend-разработчик (React) ищет работу",
            "KR",
            "Seoul",
            3000,
            None,
            "USD",
            "month",
            "4 года опыта, React/TypeScript, корейский TOPIK 4. Рассмотрю удалёнку и офис в Сеуле.",
            {"experience": "4 года", "remote": "да"},
        ),
        (
            900000004,
            "housing_offer",
            "Комната в 3-комнатной квартире, Нойкёльн",
            "DE",
            "Berlin",
            550,
            550,
            "EUR",
            "month",
            "Сдаю комнату землячке, 16 м², рядом U-Bahn. Anmeldung возможна. Коммунальные включены.",
            {"rooms": "1", "for": "девушки"},
        ),
        (
            900000007,
            "housing_offer",
            "Студия у моря в Ларнаке",
            "CY",
            "Larnaca",
            650,
            700,
            "EUR",
            "month",
            "Студия 35 м² в 5 минутах от Финикудес. Мебель, кондиционер, контракт на год.",
            {"rooms": "студия"},
        ),
        (
            900000006,
            "housing_request",
            "Ищу комнату в Бруклине на 3 месяца",
            "US",
            "New York",
            None,
            1200,
            "USD",
            "month",
            "Студентка, не курю, аккуратная. Нужна комната с 1 января рядом с линией метро Q/B.",
            {"from": "январь"},
        ),
        (
            900000001,
            "job_vacancy",
            "Водитель категории C (Стамбул — Мерсин)",
            "TR",
            "Mersin",
            40000,
            50000,
            "TRY",
            "month",
            "Логистической компании нужны водители с турецкими правами категории C/CE. Оформление по закону.",
            {"license": "C/CE"},
        ),
    ]
    for owner, kind, title, code, city, pmin, pmax, cur, period, desc, attrs in listings:
        country_id, city_id = await _geo(session, code, city)
        session.add(
            Listing(
                owner_id=owner,
                kind=kind,
                title=title,
                description=desc,
                country_id=country_id,
                city_id=city_id,
                price_min=pmin,
                price_max=pmax,
                currency=cur,
                price_period=period,
                attributes=attrs,
                contact=None,
                views=12,
                expires_at=now + timedelta(days=40),
                **approved,
            )
        )

    trips = [
        (
            900000003,
            ("TR", "Istanbul"),
            ("TM", "Ashgabat"),
            5,
            ["documents", "parcel"],
            10,
            "Беру документы и небольшие посылки.",
        ),
        (900000002, ("AE", "Dubai"), ("DE", "Frankfurt"), 9, ["documents"], None, "Только документы, лечу транзитом."),
        (
            900000007,
            ("CY", "Larnaca"),
            ("TR", "Istanbul"),
            3,
            ["documents", "small_items"],
            3,
            "Могу взять лекарства по рецепту.",
        ),
        (
            900000005,
            ("KR", "Seoul"),
            ("TM", "Ashgabat"),
            14,
            ["parcel", "companion"],
            8,
            "Через Стамбул, ищу попутчика.",
        ),
        (900000006, ("US", "New York"), ("TR", "Istanbul"), 20, ["documents", "parcel"], 5, ""),
    ]
    for owner, (fc, fci), (tc, tci), days, carry, kg, note in trips:
        f_country, f_city = await _geo(session, fc, fci)
        t_country, t_city = await _geo(session, tc, tci)
        session.add(
            Trip(
                owner_id=owner,
                from_country_id=f_country,
                from_city_id=f_city,
                to_country_id=t_country,
                to_city_id=t_city,
                departure_date=date.today() + timedelta(days=days),
                flexible_days=1,
                carry=carry,
                capacity_kg=kg,
                note=note,
                reward_note="договоримся",
                **approved,
            )
        )
    await session.commit()
    print("demo content created")


async def main(demo: bool) -> None:
    async with SessionFactory() as session:
        await seed_reference(session)
        print("countries & cities ready")
        if demo:
            await seed_demo(session)
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-demo", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(demo=not args.no_demo))

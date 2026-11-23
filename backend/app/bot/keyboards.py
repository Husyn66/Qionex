import random

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from app.config import settings

CAPTCHA_ITEMS = {
    "🍎": "яблоко",
    "🚗": "машину",
    "🐪": "верблюда",
    "✈️": "самолёт",
    "🏠": "дом",
    "🍉": "арбуз",
    "⚽️": "мяч",
    "🌙": "луну",
    "🐎": "коня",
    "📦": "посылку",
}


def captcha_keyboard(target: str, scope: str) -> InlineKeyboardMarkup:
    options = random.sample([e for e in CAPTCHA_ITEMS if e != target], 5) + [target]
    random.shuffle(options)
    rows = [options[:3], options[3:]]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=e, callback_data=f"cap:{scope}:{list(CAPTCHA_ITEMS).index(e)}") for e in row]
            for row in rows
        ]
    )


def rules_keyboard(scope: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="✅ Принимаю правила", callback_data=f"rules:{scope}")]]
    )


def open_app_keyboard(text: str = "📲 Открыть приложение") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, web_app=WebAppInfo(url=settings.miniapp_url))]]
    )

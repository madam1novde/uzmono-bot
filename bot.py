"""Uz Mono bot — ko'p vazifali Telegram bot (AI'siz).

Imkoniyatlar: fayl vazifalari, kunlik limit, premium (qo'lda to'lov + admin tasdiqlashi),
admin panel, 3 til (uz/ru/en), majburiy obuna.

Ishga tushirish:  BOT_TOKEN=... python bot.py
Sozlamalar (muhit o'zgaruvchilari) README.md ichida.
"""
import asyncio
import glob
import html
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")
router = Router()
HEAVY = asyncio.Semaphore(2)  # bir vaqtda ko'pi bilan 2 ta og'ir ish

# ---------------------------------------------------------------- sozlamalar

BOT_NAME = "Uz Mono"
CHANNEL = os.getenv("CHANNEL", "@duelum")  # majburiy obuna kanali
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "u7bbek").lstrip("@")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)  # xohlasangiz raqamli ID (xavfsizroq)
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "5"))  # oddiy foydalanuvchi uchun kuniga amal soni
CARD_NUMBER = os.getenv("CARD_NUMBER", "").strip()
CARD_HOLDER = os.getenv("CARD_HOLDER", "").strip()
MAX_SEND = 50 * 1024 * 1024  # Telegram bot yuborishi mumkin bo'lgan eng katta fayl
TZ = timezone(timedelta(hours=5))  # Toshkent vaqti

# tarif: (kun, narx so'mda)
PLANS = {"d1": (1, 5000), "w1": (7, 20000), "m1": (30, 50000)}
ADM_PLAN_LABEL = {"d1": "1 kunlik", "w1": "1 haftalik", "m1": "1 oylik"}

LANGS = ("uz", "ru", "en")
MODE_KEYS = ["qr", "mp3", "stt", "dl", "img2pdf", "pdfmerge", "pdf2pptx", "resize", "circle", "sticker", "gif"]

# ---------------------------------------------------------------- tarjimalar

L = {
    "uz": {
        "b_qr": "🔳 QR kod",
        "b_mp3": "🎵 Video → MP3",
        "b_stt": "🎤 Ovoz → matn",
        "b_dl": "⬇️ Link → video",
        "b_img2pdf": "🖼 Rasm → PDF",
        "b_pdfmerge": "📎 PDF birlashtirish",
        "b_pdf2pptx": "📊 PDF → PPTX",
        "b_resize": "📐 Rasm o'lchami",
        "b_circle": "⭕ Dumaloq video",
        "b_sticker": "🙂 Rasm → stiker",
        "b_gif": "🎞 Video → GIF",
        "b_premium": "💎 Premium",
        "b_profile": "👤 Profil",
        "b_lang": "🌐 Til",
        "b_contact": "🆘 Adminga murojaat",
        "b_admin": "🛠 Admin",
        "b_done": "✅ Tayyor",
        "b_cancel": "❌ Bekor qilish",
        "p_qr": "Link yoki istalgan matnni yuboring — QR kod yasab beraman.",
        "p_mp3": "Video yuboring — musiqasini (MP3) ajratib beraman.",
        "p_stt": "Ovozli xabar yoki audio yuboring — matnga aylantirib beraman.",
        "p_dl": "YouTube, Instagram, TikTok va boshqa link yuboring.",
        "p_img2pdf": "Rasmlarni ketma-ket yuboring (sifat uchun «fayl» qilib yuborgan yaxshi). Tugagach «{done}» ni bosing.",
        "p_pdfmerge": "PDF fayllarni ketma-ket yuboring. Tugagach «{done}» ni bosing.",
        "p_pdf2pptx": "PDF yuboring — PowerPoint (.pptx) qilib beraman.",
        "p_resize": "Rasm yuboring. Keyin o'lchamni yozing, masalan: 360x600 yoki 800x800 png\n(Yoki rasmga izoh sifatida o'lchamni yozib yuboring.)",
        "p_circle": "Video yuboring (60 soniyagacha) — dumaloq video qilib beraman.",
        "p_sticker": "Rasm yuboring — stiker (WEBP) qilib beraman.",
        "p_gif": "Video yuboring (dastlabki 10 soniya olinadi) — GIF qilib beraman.",
        "choose_lang": "🌐 Tilni tanlang / Выберите язык / Choose language",
        "lang_changed": "✅ Til o'zgartirildi.",
        "welcome": "Salom, {name}{uname}! 👋\n🆔 Sizning ID: {id}\n\nKerakli vazifani tanlang 👇",
        "help": (
            "ℹ️ Yordam\n\nMen bir nechta foydali vazifani bajaraman:\n"
            "🔳 QR kod — matn/link → QR\n🎵 Video → MP3\n🎤 Ovoz → matn\n"
            "⬇️ Link → video (YouTube, Instagram, TikTok)\n🖼 Rasm → PDF\n📎 PDF birlashtirish\n"
            "📊 PDF → PPTX\n📐 Rasm o'lchami (masalan 360x600)\n⭕ Dumaloq video\n"
            "🙂 Rasm → stiker\n🎞 Video → GIF\n\n"
            "🆓 Bepul: kuniga {limit} ta amal.\n💎 Premium: cheksiz.\n\n"
            "Buyruqlar: /start /help /premium /profile /lang\n"
            "Muammo bo'lsa «🆘 Adminga murojaat» tugmasini bosing."
        ),
        "sub_needed": "Botdan foydalanish uchun avval {channel} kanaliga obuna bo'ling, so'ng «✅ Tekshirish» ni bosing 👇",
        "sub_btn": "📢 Kanalga obuna bo'lish",
        "sub_check": "✅ Tekshirish",
        "sub_thanks": "✅ Rahmat! Endi foydalanishingiz mumkin. Vazifani tanlang 👇",
        "sub_no": "Siz hali obuna bo'lmagansiz ❌",
        "choose_first": "Avval menyudan vazifani tanlang 👇",
        "cancelled": "Bekor qilindi. Yangi vazifani tanlang 👇",
        "wait": "⏳ Ishlayapman...",
        "wait_dl": "⏳ Yuklayapman, biroz kuting...",
        "err": "⚠️ Xatolik: {e}",
        "file_big": "Fayl juda katta (bot 20 MB gacha fayl qabul qiladi).",
        "bad_link": "To'g'ri link yuboring (https://...).",
        "need_file": "Bu vazifa uchun fayl yuborish kerak 📎",
        "need_text": "Bu vazifa uchun matn/link yuboring.",
        "send_img": "Avval rasm yuboring.",
        "bad_size": "O'lchamni shunday yozing: 360x600 yoki 800x800 png",
        "size_range": "O'lcham 1 dan 5000 gacha bo'lsin.",
        "img_got": "Rasm olindi ✅ Endi o'lchamni yozing, masalan: 360x600",
        "only_pdf": "Faqat PDF fayl yuboring.",
        "got_n": "✅ {n}-fayl qabul qilindi. Yana yuboring yoki «{done}» ni bosing.",
        "no_collect": "Hozir yig'iladigan fayl yo'q. Avval «Rasm → PDF» yoki «PDF birlashtirish» ni tanlang.",
        "no_files": "Hali fayl yubormadingiz.",
        "not_file": "Bu turdagi fayl emas.",
        "no_speech": "Ovozdan matn topilmadi.",
        "vid_big": "Video 50 MB dan katta, Telegram bot yubora olmaydi.",
        "limit": "⛔ Bugungi bepul limit ({n} ta) tugadi.\n💎 Premium bilan cheksiz foydalaning yoki ertaga qayta urinib ko'ring.",
        "limit_btn": "💎 Premium olish",
        "profile": "👤 Profil\n\n🆔 ID: {id}\n👤 Ism: {name}\n💎 Holat: {status}\n📊 Bugun: {usage}",
        "st_admin": "Admin (cheksiz)",
        "st_premium": "Premium — {until} gacha",
        "st_free": "Oddiy (bepul)",
        "unlimited": "cheksiz",
        "prem": "💎 Premium\n\nCheksiz foydalanish. Bepul rejimda kuniga {limit} ta amal.{note}\n\nTarifni tanlang 👇",
        "prem_note": "\n\n✅ Premium faol: {until} gacha. Yangi tarif olsangiz muddat ustiga qo'shiladi.",
        "plan_d1": "1 kun",
        "plan_w1": "1 hafta",
        "plan_m1": "1 oy",
        "cur": "so'm",
        "pay": (
            "💳 <b>To'lov</b>\n\nTarif: {plan}\nSumma: <b>{amount} {cur}</b>\n\n"
            "Karta: <code>{card}</code>{holder_line}\n\n"
            "Pulni o'tkazgach, <b>chek (skrinshot)</b>ni shu yerga yuboring. Admin tekshirib, premiumni yoqadi ✅"
        ),
        "pay_holder": "\nEgasi: {holder}",
        "pay_unavailable": "To'lov ma'lumotlari hali sozlanmagan. Iltimos, «🆘 Adminga murojaat» orqali admin bilan bog'laning.",
        "send_receipt": "🧾 Chekni (skrinshot yoki fayl) yuboring. Bekor qilish: «❌ Bekor qilish».",
        "receipt_sent": "✅ Chek adminga yuborildi. Tekshirilgach premium yoqiladi va sizga xabar keladi.",
        "receipt_no_admin": "⚠️ Admin hozircha ulanmagan. Birozdan so'ng urinib ko'ring.",
        "order_ok_user": "🎉 To'lov tasdiqlandi! Premium yoqildi: {until} gacha.",
        "order_no_user": "❌ To'lovingiz tasdiqlanmadi. Savollar bo'lsa «🆘 Adminga murojaat» ni bosing.",
        "granted_user": "🎁 Sizga admin tomonidan premium berildi: {until} gacha. Rahmat!",
        "contact_sent": "✅ Adminga xabar yuborildi. Tez orada siz bilan bog'lanadi.",
        "contact_wait": "⏳ Iltimos, biroz kuting. Yana murojaat qilish uchun {sec} soniya kuting.",
        "contact_fail": "⚠️ Admin hozircha ulanmagan. Keyinroq urinib ko'ring.",
    },
    "ru": {
        "b_qr": "🔳 QR-код",
        "b_mp3": "🎵 Видео → MP3",
        "b_stt": "🎤 Голос → текст",
        "b_dl": "⬇️ Ссылка → видео",
        "b_img2pdf": "🖼 Фото → PDF",
        "b_pdfmerge": "📎 Объединить PDF",
        "b_pdf2pptx": "📊 PDF → PPTX",
        "b_resize": "📐 Размер фото",
        "b_circle": "⭕ Круглое видео",
        "b_sticker": "🙂 Фото → стикер",
        "b_gif": "🎞 Видео → GIF",
        "b_premium": "💎 Премиум",
        "b_profile": "👤 Профиль",
        "b_lang": "🌐 Язык",
        "b_contact": "🆘 Связь с админом",
        "b_admin": "🛠 Admin",
        "b_done": "✅ Готово",
        "b_cancel": "❌ Отмена",
        "p_qr": "Отправьте ссылку или любой текст — я создам QR-код.",
        "p_mp3": "Отправьте видео — я извлеку музыку (MP3).",
        "p_stt": "Отправьте голосовое сообщение или аудио — я переведу его в текст.",
        "p_dl": "Отправьте ссылку на YouTube, Instagram, TikTok и т.д.",
        "p_img2pdf": "Отправляйте фото по очереди (для качества лучше как «файл»). В конце нажмите «{done}».",
        "p_pdfmerge": "Отправляйте PDF-файлы по очереди. В конце нажмите «{done}».",
        "p_pdf2pptx": "Отправьте PDF — сделаю PowerPoint (.pptx).",
        "p_resize": "Отправьте фото. Затем напишите размер, например: 360x600 или 800x800 png\n(Или отправьте фото с размером в подписи.)",
        "p_circle": "Отправьте видео (до 60 секунд) — сделаю круглое видео.",
        "p_sticker": "Отправьте фото — сделаю стикер (WEBP).",
        "p_gif": "Отправьте видео (берутся первые 10 секунд) — сделаю GIF.",
        "choose_lang": "🌐 Tilni tanlang / Выберите язык / Choose language",
        "lang_changed": "✅ Язык изменён.",
        "welcome": "Привет, {name}{uname}! 👋\n🆔 Ваш ID: {id}\n\nВыберите нужную задачу 👇",
        "help": (
            "ℹ️ Помощь\n\nЯ умею:\n"
            "🔳 QR-код — текст/ссылка → QR\n🎵 Видео → MP3\n🎤 Голос → текст\n"
            "⬇️ Ссылка → видео (YouTube, Instagram, TikTok)\n🖼 Фото → PDF\n📎 Объединить PDF\n"
            "📊 PDF → PPTX\n📐 Размер фото (например 360x600)\n⭕ Круглое видео\n"
            "🙂 Фото → стикер\n🎞 Видео → GIF\n\n"
            "🆓 Бесплатно: {limit} действий в день.\n💎 Премиум: без ограничений.\n\n"
            "Команды: /start /help /premium /profile /lang\n"
            "Если проблема — нажмите «🆘 Связь с админом»."
        ),
        "sub_needed": "Чтобы пользоваться ботом, сначала подпишитесь на канал {channel}, затем нажмите «✅ Проверить» 👇",
        "sub_btn": "📢 Подписаться на канал",
        "sub_check": "✅ Проверить",
        "sub_thanks": "✅ Спасибо! Теперь можно пользоваться. Выберите задачу 👇",
        "sub_no": "Вы ещё не подписались ❌",
        "choose_first": "Сначала выберите задачу в меню 👇",
        "cancelled": "Отменено. Выберите новую задачу 👇",
        "wait": "⏳ Работаю...",
        "wait_dl": "⏳ Загружаю, подождите...",
        "err": "⚠️ Ошибка: {e}",
        "file_big": "Файл слишком большой (бот принимает файлы до 20 МБ).",
        "bad_link": "Отправьте корректную ссылку (https://...).",
        "need_file": "Для этой задачи нужно отправить файл 📎",
        "need_text": "Для этой задачи отправьте текст/ссылку.",
        "send_img": "Сначала отправьте фото.",
        "bad_size": "Напишите размер так: 360x600 или 800x800 png",
        "size_range": "Размер должен быть от 1 до 5000.",
        "img_got": "Фото получено ✅ Теперь напишите размер, например: 360x600",
        "only_pdf": "Отправьте только PDF-файл.",
        "got_n": "✅ Файл №{n} принят. Отправьте ещё или нажмите «{done}».",
        "no_collect": "Сейчас нечего собирать. Сначала выберите «Фото → PDF» или «Объединить PDF».",
        "no_files": "Вы ещё не отправили файлы.",
        "not_file": "Этот тип файла не подходит.",
        "no_speech": "Текст в аудио не найден.",
        "vid_big": "Видео больше 50 МБ, бот не может его отправить.",
        "limit": "⛔ Бесплатный лимит на сегодня ({n}) исчерпан.\n💎 С премиумом — без ограничений, или попробуйте завтра.",
        "limit_btn": "💎 Получить премиум",
        "profile": "👤 Профиль\n\n🆔 ID: {id}\n👤 Имя: {name}\n💎 Статус: {status}\n📊 Сегодня: {usage}",
        "st_admin": "Админ (без ограничений)",
        "st_premium": "Премиум — до {until}",
        "st_free": "Обычный (бесплатный)",
        "unlimited": "без ограничений",
        "prem": "💎 Премиум\n\nБез ограничений. В бесплатном режиме — {limit} действий в день.{note}\n\nВыберите тариф 👇",
        "prem_note": "\n\n✅ Премиум активен до {until}. При новой покупке срок добавится.",
        "plan_d1": "1 день",
        "plan_w1": "1 неделя",
        "plan_m1": "1 месяц",
        "cur": "сум",
        "pay": (
            "💳 <b>Оплата</b>\n\nТариф: {plan}\nСумма: <b>{amount} {cur}</b>\n\n"
            "Карта: <code>{card}</code>{holder_line}\n\n"
            "После перевода отправьте сюда <b>чек (скриншот)</b>. Админ проверит и включит премиум ✅"
        ),
        "pay_holder": "\nВладелец: {holder}",
        "pay_unavailable": "Данные для оплаты пока не настроены. Свяжитесь с админом через «🆘 Связь с админом».",
        "send_receipt": "🧾 Отправьте чек (скриншот или файл). Отмена: «❌ Отмена».",
        "receipt_sent": "✅ Чек отправлен админу. После проверки премиум включится, и вы получите сообщение.",
        "receipt_no_admin": "⚠️ Админ пока не подключён. Попробуйте позже.",
        "order_ok_user": "🎉 Оплата подтверждена! Премиум включён до {until}.",
        "order_no_user": "❌ Оплата не подтверждена. Если есть вопросы, нажмите «🆘 Связь с админом».",
        "granted_user": "🎁 Админ выдал вам премиум до {until}. Спасибо!",
        "contact_sent": "✅ Сообщение отправлено админу. Он скоро свяжется с вами.",
        "contact_wait": "⏳ Подождите немного. Следующее обращение через {sec} сек.",
        "contact_fail": "⚠️ Админ пока не подключён. Попробуйте позже.",
    },
    "en": {
        "b_qr": "🔳 QR code",
        "b_mp3": "🎵 Video → MP3",
        "b_stt": "🎤 Voice → text",
        "b_dl": "⬇️ Link → video",
        "b_img2pdf": "🖼 Image → PDF",
        "b_pdfmerge": "📎 Merge PDFs",
        "b_pdf2pptx": "📊 PDF → PPTX",
        "b_resize": "📐 Image size",
        "b_circle": "⭕ Round video",
        "b_sticker": "🙂 Image → sticker",
        "b_gif": "🎞 Video → GIF",
        "b_premium": "💎 Premium",
        "b_profile": "👤 Profile",
        "b_lang": "🌐 Language",
        "b_contact": "🆘 Contact admin",
        "b_admin": "🛠 Admin",
        "b_done": "✅ Done",
        "b_cancel": "❌ Cancel",
        "p_qr": "Send a link or any text — I'll make a QR code.",
        "p_mp3": "Send a video — I'll extract the audio (MP3).",
        "p_stt": "Send a voice message or audio — I'll turn it into text.",
        "p_dl": "Send a YouTube, Instagram, TikTok or other link.",
        "p_img2pdf": "Send images one after another (better as a «file» for quality). Press «{done}» when finished.",
        "p_pdfmerge": "Send PDF files one after another. Press «{done}» when finished.",
        "p_pdf2pptx": "Send a PDF — I'll make a PowerPoint (.pptx).",
        "p_resize": "Send an image. Then type the size, e.g.: 360x600 or 800x800 png\n(Or send the image with the size as caption.)",
        "p_circle": "Send a video (up to 60 seconds) — I'll make a round video.",
        "p_sticker": "Send an image — I'll make a sticker (WEBP).",
        "p_gif": "Send a video (first 10 seconds are used) — I'll make a GIF.",
        "choose_lang": "🌐 Tilni tanlang / Выберите язык / Choose language",
        "lang_changed": "✅ Language changed.",
        "welcome": "Hello, {name}{uname}! 👋\n🆔 Your ID: {id}\n\nChoose a task 👇",
        "help": (
            "ℹ️ Help\n\nI can do these tasks:\n"
            "🔳 QR code — text/link → QR\n🎵 Video → MP3\n🎤 Voice → text\n"
            "⬇️ Link → video (YouTube, Instagram, TikTok)\n🖼 Image → PDF\n📎 Merge PDFs\n"
            "📊 PDF → PPTX\n📐 Image size (e.g. 360x600)\n⭕ Round video\n"
            "🙂 Image → sticker\n🎞 Video → GIF\n\n"
            "🆓 Free: {limit} actions per day.\n💎 Premium: unlimited.\n\n"
            "Commands: /start /help /premium /profile /lang\n"
            "Having a problem? Press «🆘 Contact admin»."
        ),
        "sub_needed": "To use the bot, first subscribe to {channel}, then press «✅ Check» 👇",
        "sub_btn": "📢 Subscribe to channel",
        "sub_check": "✅ Check",
        "sub_thanks": "✅ Thanks! You can use the bot now. Choose a task 👇",
        "sub_no": "You haven't subscribed yet ❌",
        "choose_first": "First choose a task from the menu 👇",
        "cancelled": "Cancelled. Choose a new task 👇",
        "wait": "⏳ Working...",
        "wait_dl": "⏳ Downloading, please wait...",
        "err": "⚠️ Error: {e}",
        "file_big": "File is too big (the bot accepts files up to 20 MB).",
        "bad_link": "Send a valid link (https://...).",
        "need_file": "This task needs a file 📎",
        "need_text": "This task needs text/link.",
        "send_img": "Send an image first.",
        "bad_size": "Write the size like this: 360x600 or 800x800 png",
        "size_range": "Size must be between 1 and 5000.",
        "img_got": "Image received ✅ Now type the size, e.g.: 360x600",
        "only_pdf": "Send a PDF file only.",
        "got_n": "✅ File #{n} received. Send more or press «{done}».",
        "no_collect": "Nothing to collect right now. First choose «Image → PDF» or «Merge PDFs».",
        "no_files": "You haven't sent any files yet.",
        "not_file": "Unsupported file type.",
        "no_speech": "No speech found in the audio.",
        "vid_big": "Video is larger than 50 MB, the bot cannot send it.",
        "limit": "⛔ Today's free limit ({n}) is used up.\n💎 Get Premium for unlimited use, or try again tomorrow.",
        "limit_btn": "💎 Get Premium",
        "profile": "👤 Profile\n\n🆔 ID: {id}\n👤 Name: {name}\n💎 Status: {status}\n📊 Today: {usage}",
        "st_admin": "Admin (unlimited)",
        "st_premium": "Premium — until {until}",
        "st_free": "Regular (free)",
        "unlimited": "unlimited",
        "prem": "💎 Premium\n\nUnlimited use. Free mode: {limit} actions per day.{note}\n\nChoose a plan 👇",
        "prem_note": "\n\n✅ Premium is active until {until}. A new purchase extends it.",
        "plan_d1": "1 day",
        "plan_w1": "1 week",
        "plan_m1": "1 month",
        "cur": "UZS",
        "pay": (
            "💳 <b>Payment</b>\n\nPlan: {plan}\nAmount: <b>{amount} {cur}</b>\n\n"
            "Card: <code>{card}</code>{holder_line}\n\n"
            "After the transfer, send the <b>receipt (screenshot)</b> here. The admin will check it and enable Premium ✅"
        ),
        "pay_holder": "\nCardholder: {holder}",
        "pay_unavailable": "Payment details are not set up yet. Please contact the admin via «🆘 Contact admin».",
        "send_receipt": "🧾 Send the receipt (screenshot or file). To cancel: «❌ Cancel».",
        "receipt_sent": "✅ Receipt sent to the admin. Premium will be enabled after review and you'll get a message.",
        "receipt_no_admin": "⚠️ The admin is not connected yet. Try again later.",
        "order_ok_user": "🎉 Payment confirmed! Premium is active until {until}.",
        "order_no_user": "❌ Your payment was not confirmed. If you have questions, press «🆘 Contact admin».",
        "granted_user": "🎁 The admin gave you Premium until {until}. Thank you!",
        "contact_sent": "✅ Message sent to the admin. They will contact you soon.",
        "contact_wait": "⏳ Please wait. You can contact the admin again in {sec} s.",
        "contact_fail": "⚠️ The admin is not connected yet. Try again later.",
    },
}

PREFILL = {
    "uz": f"Salom! Men {BOT_NAME} bot adminiman. Sizga qanday yordam bera olaman?",
    "ru": f"Здравствуйте! Я администратор бота {BOT_NAME}. Чем могу помочь?",
    "en": f"Hello! I'm the admin of {BOT_NAME} bot. How can I help you?",
}


def t(lang: str, key: str, **kw) -> str:
    s = L.get(lang, L["uz"]).get(key) or L["uz"][key]
    return s.format(**kw) if kw else s


# tugma matni -> kalit (barcha tillar uchun)
TXT = {k: {L[lg][k] for lg in LANGS} for k in L["uz"] if k.startswith("b_")}
LABELS = {text: k for k, texts in TXT.items() for text in texts}
MODE_TEXTS = {x for k in MODE_KEYS for x in TXT["b_" + k]}

# admin paneli (faqat o'zbekcha)
ADM_GIVE = "💎 Premium berish"
ADM_STATS = "📊 Statistika"
ADM_USERS = "👥 Foydalanuvchilar"
ADM_BACK = "🔙 Menyu"

# ---------------------------------------------------------------- baza


SCHEMA = [
    "CREATE TABLE IF NOT EXISTS users (id BIGINT PRIMARY KEY, username TEXT, name TEXT, lang TEXT, "
    "joined BIGINT, premium_until BIGINT NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS daily_use (user_id BIGINT, day TEXT, n INTEGER NOT NULL DEFAULT 0, "
    "PRIMARY KEY (user_id, day))",
    "CREATE TABLE IF NOT EXISTS orders (id BIGINT PRIMARY KEY, user_id BIGINT, plan TEXT, amount INTEGER, "
    "status TEXT, created BIGINT)",
]


class DB:
    """Ikki xil baza: DATABASE_URL bo'lsa PostgreSQL, bo'lmasa SQLite fayl."""

    def __init__(self):
        self.pg = None
        self.lite = None
        self.lock = threading.Lock()

    async def init(self):
        url = os.getenv("DATABASE_URL", "").strip()
        if url:
            import asyncpg

            parts = urlsplit(url)
            q = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
            url = urlunsplit(parts._replace(query=urlencode(q)))
            self.pg = await asyncpg.create_pool(url, min_size=1, max_size=3, statement_cache_size=0)
        else:
            log.warning(
                "DATABASE_URL yo'q: SQLite fayl ishlatiladi. Render bepul tarifida fayl o'chib ketadi — "
                "premium ro'yxati yo'qolmasligi uchun DATABASE_URL (Neon/Supabase) bering!"
            )
            self.lite = sqlite3.connect(os.getenv("DB_PATH", "bot.db"), check_same_thread=False)
            self.lite.row_factory = sqlite3.Row
        for stmt in SCHEMA:
            await self.exec(stmt)

    @staticmethod
    def _pgsql(sql: str) -> str:
        n = 0
        out = []
        for ch in sql:
            if ch == "?":
                n += 1
                out.append(f"${n}")
            else:
                out.append(ch)
        return "".join(out)

    def _run_lite(self, sql, args, mode):
        with self.lock:
            cur = self.lite.execute(sql, args)
            res = None
            if mode == "one":
                r = cur.fetchone()
                res = dict(r) if r else None
            elif mode == "all":
                res = [dict(r) for r in cur.fetchall()]
            self.lite.commit()
            return res

    async def exec(self, sql, *args):
        if self.pg:
            await self.pg.execute(self._pgsql(sql), *args)
        else:
            await asyncio.to_thread(self._run_lite, sql, args, "exec")

    async def one(self, sql, *args):
        if self.pg:
            r = await self.pg.fetchrow(self._pgsql(sql), *args)
            return dict(r) if r else None
        return await asyncio.to_thread(self._run_lite, sql, args, "one")

    async def all(self, sql, *args):
        if self.pg:
            return [dict(r) for r in await self.pg.fetch(self._pgsql(sql), *args)]
        return await asyncio.to_thread(self._run_lite, sql, args, "all")


db = DB()

# ---------------------------------------------------------------- umumiy yordamchilar


def now() -> int:
    return int(time.time())


def fmt_dt(ts: int) -> str:
    return datetime.fromtimestamp(ts, TZ).strftime("%d.%m.%Y %H:%M")


def today_key() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def money(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def fmt_card(c: str) -> str:
    digits = re.sub(r"\D", "", c)
    if len(digits) == 16:
        return " ".join(digits[i:i + 4] for i in range(0, 16, 4))
    return c


def ufmt(row: dict) -> str:
    return f"{row.get('name') or '—'}" + (f" (@{row['username']})" if row.get("username") else "")


def is_admin_user(tg) -> bool:
    if ADMIN_ID and tg.id == ADMIN_ID:
        return True
    return bool(tg.username) and tg.username.lower() == ADMIN_USERNAME.lower()


async def admin_ids() -> list[int]:
    ids = set()
    if ADMIN_ID:
        ids.add(ADMIN_ID)
    rows = await db.all("SELECT id FROM users WHERE lower(username)=?", ADMIN_USERNAME.lower())
    ids.update(r["id"] for r in rows)
    return list(ids)


async def notify_admins(bot: Bot, text: str, kb=None) -> bool:
    ok = False
    for aid in await admin_ids():
        try:
            await bot.send_message(aid, text, reply_markup=kb)
            ok = True
        except Exception as e:
            log.warning("Adminga xabar yuborib bo'lmadi (%s): %s", aid, e)
    return ok


def status_text(lang: str, user: dict, admin: bool) -> str:
    if admin:
        return t(lang, "st_admin")
    if user["premium_until"] > now():
        return t(lang, "st_premium", until=fmt_dt(user["premium_until"]))
    return t(lang, "st_free")


async def grant(uid: int, days: int) -> int:
    row = await db.one("SELECT premium_until FROM users WHERE id=?", uid)
    base = max(row["premium_until"] if row else 0, now())
    until = base + days * 86400
    await db.exec("UPDATE users SET premium_until=? WHERE id=?", until, uid)
    return until


async def used_today(uid: int) -> int:
    row = await db.one("SELECT n FROM daily_use WHERE user_id=? AND day=?", uid, today_key())
    return row["n"] if row else 0


def unlimited(user: dict, admin: bool) -> bool:
    return admin or user["premium_until"] > now()


async def check_limit(m: Message, user: dict, lang: str, admin: bool) -> bool:
    if unlimited(user, admin):
        return True
    if await used_today(user["id"]) >= DAILY_LIMIT:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text=t(lang, "limit_btn"), callback_data="showprem")]]
        )
        await m.answer(t(lang, "limit", n=DAILY_LIMIT), reply_markup=kb)
        return False
    return True


async def consume(user: dict, admin: bool) -> None:
    if unlimited(user, admin):
        return
    await db.exec(
        "INSERT INTO daily_use(user_id, day, n) VALUES (?,?,1) "
        "ON CONFLICT (user_id, day) DO UPDATE SET n = daily_use.n + 1",
        user["id"],
        today_key(),
    )


# ---------------------------------------------------------------- klaviaturalar


def kb_main(lang: str, admin: bool) -> ReplyKeyboardMarkup:
    labels = [t(lang, "b_" + k) for k in MODE_KEYS]
    rows = [[KeyboardButton(text=x) for x in labels[i:i + 2]] for i in range(0, len(labels), 2)]
    rows.append([KeyboardButton(text=t(lang, "b_premium")), KeyboardButton(text=t(lang, "b_profile"))])
    rows.append([KeyboardButton(text=t(lang, "b_lang")), KeyboardButton(text=t(lang, "b_contact"))])
    if admin:
        rows.append([KeyboardButton(text=t(lang, "b_admin"))])
    rows.append([KeyboardButton(text=t(lang, "b_done")), KeyboardButton(text=t(lang, "b_cancel"))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def kb_admin() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=ADM_GIVE), KeyboardButton(text=ADM_STATS)],
            [KeyboardButton(text=ADM_USERS), KeyboardButton(text=ADM_BACK)],
        ],
        resize_keyboard=True,
    )


def lang_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang:uz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru"),
                InlineKeyboardButton(text="🇬🇧 English", callback_data="lang:en"),
            ]
        ]
    )


def sub_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "sub_btn"), url=f"https://t.me/{CHANNEL.lstrip('@')}")],
            [InlineKeyboardButton(text=t(lang, "sub_check"), callback_data="check_sub")],
        ]
    )


def plans_kb(lang: str) -> InlineKeyboardMarkup:
    rows = []
    for p, (_, price) in PLANS.items():
        label = f"{t(lang, 'plan_' + p)} — {money(price)} {t(lang, 'cur')}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"buy:{p}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_plans_kb(uid: int, chosen: str | None = None) -> InlineKeyboardMarkup:
    rows = []
    for p, label in ADM_PLAN_LABEL.items():
        if chosen is None:
            rows.append([InlineKeyboardButton(text=label, callback_data=f"gp:{uid}:{p}")])
        else:
            mark = "✅ " if p == chosen else ""
            rows.append([InlineKeyboardButton(text=mark + label, callback_data="noop")])
    if chosen is None:
        rows.append([InlineKeyboardButton(text="🔙 Orqaga", callback_data="gn")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------------------------------------------------------------- holat (xotirada)

state: dict[int, dict] = {}  # fayl vazifalari holati
pending_receipt: dict[int, str] = {}  # uid -> tarif (chek kutilmoqda)
admin_state: dict[int, dict] = {}  # admin: {"step": "ask_id"}
last_contact: dict[int, float] = {}


def reset(uid: int) -> None:
    st = state.pop(uid, None)
    if st:
        shutil.rmtree(st["dir"], ignore_errors=True)


def clear_flows(uid: int) -> None:
    reset(uid)
    pending_receipt.pop(uid, None)
    admin_state.pop(uid, None)


def new_state(uid: int, mode: str) -> dict:
    reset(uid)
    state[uid] = {
        "mode": mode,
        "dir": Path(tempfile.mkdtemp(prefix=f"bot{uid}_")),
        "files": [],
        "img": None,
    }
    return state[uid]


# ---------------------------------------------------------------- fayl yordamchilari


async def run(*args) -> None:
    proc = await asyncio.create_subprocess_exec(
        *map(str, args), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    _, err = await proc.communicate()
    if proc.returncode:
        raise RuntimeError(err.decode(errors="ignore")[-400:])


async def save_incoming(bot: Bot, m: Message, dest: Path, prefix: str = "") -> Path | None:
    if m.photo:
        obj, ext = m.photo[-1], ".jpg"
    elif m.video:
        obj, ext = m.video, ".mp4"
    elif m.voice:
        obj, ext = m.voice, ".ogg"
    elif m.audio:
        obj, ext = m.audio, ".mp3"
    elif m.video_note:
        obj, ext = m.video_note, ".mp4"
    elif m.animation:
        obj, ext = m.animation, ".mp4"
    elif m.document:
        obj = m.document
        ext = Path(obj.file_name or "").suffix or ".bin"
    else:
        return None
    path = dest / f"{prefix}{obj.file_unique_id}{ext}"
    await bot.download(obj, destination=path)
    return path


async def send_long(m: Message, text: str) -> None:
    for i in range(0, len(text), 4000):
        await m.answer(text[i:i + 4000])


URL_RE = re.compile(r"https?://\S+", re.I)
SIZE_RE = re.compile(r"^\s*(\d{1,5})\s*[xXхХ*×]\s*(\d{1,5})\s*(jpg|jpeg|png|webp)?\s*$", re.I)


# ---------------------------------------------------------------- ishchi funksiyalar (sinxron)

def make_qr(text: str, out: Path) -> None:
    import qrcode

    qrcode.make(text).save(out)


_whisper = None


def transcribe(path: Path) -> str:
    global _whisper
    from faster_whisper import WhisperModel

    if _whisper is None:
        _whisper = WhisperModel(os.getenv("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    segments, _ = _whisper.transcribe(str(path), language=os.getenv("WHISPER_LANG") or None, vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


def ytdl(url: str, out_dir: Path) -> Path:
    import yt_dlp

    opts = {
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "format": "bv*[height<=480]+ba/b[height<=480]/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "max_filesize": MAX_SEND,
    }
    if os.getenv("COOKIES_FILE"):
        opts["cookiefile"] = os.getenv("COOKIES_FILE")
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    files = sorted(glob.glob(str(out_dir / f"{info['id']}.*")))
    if not files:
        raise RuntimeError("Video yuklab bo'lmadi (fayl juda katta yoki link yopiq bo'lishi mumkin).")
    return Path(files[0])


def images_to_pdf(files: list[Path], out: Path) -> None:
    from PIL import Image, ImageOps

    imgs = [ImageOps.exif_transpose(Image.open(f)).convert("RGB") for f in files]
    imgs[0].save(out, "PDF", save_all=True, append_images=imgs[1:], resolution=100.0)


def merge_pdfs(files: list[Path], out: Path) -> None:
    from pypdf import PdfWriter

    w = PdfWriter()
    for f in files:
        w.append(str(f))
    with open(out, "wb") as fh:
        w.write(fh)


def pdf_to_pptx(pdf: Path, out: Path, max_pages: int = 40) -> None:
    import fitz  # pymupdf
    from pptx import Presentation
    from pptx.util import Emu

    doc = fitz.open(pdf)
    prs = Presentation()
    r = doc[0].rect
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(int(12192000 * r.height / r.width))
    blank = prs.slide_layouts[6]
    for i, page in enumerate(doc):
        if i >= max_pages:
            break
        png = out.parent / f"page{i}.png"
        page.get_pixmap(dpi=130).save(png)
        slide = prs.slides.add_slide(blank)
        slide.shapes.add_picture(str(png), 0, 0, width=prs.slide_width, height=prs.slide_height)
    prs.save(out)


def resize_image(src: Path, w: int, h: int, fmt: str | None, out_dir: Path) -> Path:
    from PIL import Image, ImageOps

    fmt = (fmt or "jpg").lower()
    pil_fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}[fmt]
    im = ImageOps.exif_transpose(Image.open(src))
    im = ImageOps.fit(im, (w, h), method=Image.LANCZOS)  # nisbatni buzmasdan, ortiqchasini qirqadi
    if pil_fmt == "JPEG":
        im = im.convert("RGB")
    out = out_dir / f"rasm_{w}x{h}.{'jpg' if fmt == 'jpeg' else fmt}"
    im.save(out, pil_fmt)
    return out


def make_sticker(src: Path, out: Path) -> None:
    from PIL import Image, ImageOps

    im = ImageOps.exif_transpose(Image.open(src)).convert("RGBA")
    im.thumbnail((512, 512))
    im.save(out, "WEBP")


# ---------------------------------------------------------------- foydalanuvchi, obuna, middleware


async def is_subscribed(bot: Bot, uid: int) -> bool:
    try:
        mb = await bot.get_chat_member(CHANNEL, uid)
        return mb.status in ("member", "administrator", "creator")
    except Exception as e:
        # Odatda: bot kanalga admin qilinmagan. Bot to'xtab qolmasligi uchun o'tkazib yuboramiz.
        log.warning("Obunani tekshirib bo'lmadi (%s): botni %s kanaliga ADMIN qiling!", e, CHANNEL)
        return True


async def touch_user(tg) -> tuple[dict, bool]:
    uname = tg.username or ""
    name = tg.full_name
    row = await db.one("SELECT * FROM users WHERE id=?", tg.id)
    if row is None:
        await db.exec(
            "INSERT INTO users(id, username, name, lang, joined, premium_until) VALUES (?,?,?,?,?,0) "
            "ON CONFLICT (id) DO NOTHING",
            tg.id, uname, name, None, now(),
        )
        row = await db.one("SELECT * FROM users WHERE id=?", tg.id)
        return row, True
    if (row.get("username") or "") != uname or row.get("name") != name:
        await db.exec("UPDATE users SET username=?, name=? WHERE id=?", uname, name, tg.id)
        row["username"], row["name"] = uname, name
    return row, False


class Gate(BaseMiddleware):
    """Har bir xabar/tugma oldidan: foydalanuvchini yozadi, til va obunani tekshiradi."""

    async def __call__(self, handler, event, data):
        tg = data.get("event_from_user")
        if tg is None or tg.is_bot:
            return await handler(event, data)
        bot: Bot = data["bot"]
        is_msg = isinstance(event, Message)
        if is_msg and event.chat.type != "private":
            return  # guruhlarda ishlamaymiz

        user, is_new = await touch_user(tg)
        admin = is_admin_user(tg)
        if is_new and not admin:
            uname = f" (@{tg.username})" if tg.username else ""
            await notify_admins(bot, f"🆕 Yangi foydalanuvchi\n👤 {tg.full_name}{uname}\n🆔 {tg.id}")

        data["user"] = user
        data["lang"] = user["lang"] or "uz"
        data["is_admin"] = admin

        if not user["lang"]:  # til tanlanmagan: avval til
            if is_msg:
                await event.answer(t("uz", "choose_lang"), reply_markup=lang_kb())
                return
            if not (event.data or "").startswith("lang:"):
                await event.answer()
                return
            return await handler(event, data)

        if is_msg and not admin and not await is_subscribed(bot, tg.id):
            await event.answer(
                t(data["lang"], "sub_needed", channel=CHANNEL), reply_markup=sub_keyboard(data["lang"])
            )
            return
        return await handler(event, data)


router.message.outer_middleware(Gate())
router.callback_query.outer_middleware(Gate())


# ---------------------------------------------------------------- til, start, help, profil


async def send_welcome(m: Message, tg, lang: str, admin: bool) -> None:
    uname = f" (@{tg.username})" if tg.username else ""
    await m.answer(
        t(lang, "welcome", name=tg.full_name, uname=uname, id=tg.id), reply_markup=kb_main(lang, admin)
    )


@router.message(CommandStart())
async def start(m: Message, lang: str, is_admin: bool):
    clear_flows(m.from_user.id)
    await send_welcome(m, m.from_user, lang, is_admin)


@router.message(Command("help"))
async def help_cmd(m: Message, lang: str, is_admin: bool):
    await m.answer(t(lang, "help", limit=DAILY_LIMIT), reply_markup=kb_main(lang, is_admin))


@router.message(Command("lang"))
@router.message(F.text.in_(TXT["b_lang"]))
async def lang_cmd(m: Message, lang: str):
    await m.answer(t(lang, "choose_lang"), reply_markup=lang_kb())


@router.callback_query(F.data.startswith("lang:"))
async def set_lang(c: CallbackQuery, bot: Bot, user: dict, is_admin: bool):
    new = c.data.split(":", 1)[1]
    if new not in LANGS:
        await c.answer()
        return
    first = not user["lang"]
    await db.exec("UPDATE users SET lang=? WHERE id=?", new, c.from_user.id)
    await c.answer()
    try:
        await c.message.delete()
    except Exception:
        pass
    if not first:
        await c.message.answer(t(new, "lang_changed"), reply_markup=kb_main(new, is_admin))
        return
    if not is_admin and not await is_subscribed(bot, c.from_user.id):
        await c.message.answer(t(new, "sub_needed", channel=CHANNEL), reply_markup=sub_keyboard(new))
        return
    await send_welcome(c.message, c.from_user, new, is_admin)


@router.callback_query(F.data == "check_sub")
async def check_sub(c: CallbackQuery, bot: Bot, lang: str, is_admin: bool):
    if await is_subscribed(bot, c.from_user.id):
        await c.answer()
        await c.message.answer(t(lang, "sub_thanks"), reply_markup=kb_main(lang, is_admin))
        try:
            await c.message.delete()
        except Exception:
            pass
    else:
        await c.answer(t(lang, "sub_no"), show_alert=True)


@router.message(Command("profile"))
@router.message(F.text.in_(TXT["b_profile"]))
async def profile(m: Message, user: dict, lang: str, is_admin: bool):
    if unlimited(user, is_admin):
        usage = t(lang, "unlimited")
    else:
        usage = f"{await used_today(user['id'])}/{DAILY_LIMIT}"
    await m.answer(
        t(lang, "profile", id=user["id"], name=user["name"], status=status_text(lang, user, is_admin), usage=usage)
    )


# ---------------------------------------------------------------- premium (sotib olish)


async def show_premium(target: Message, user: dict, lang: str, admin: bool) -> None:
    note = ""
    if not admin and user["premium_until"] > now():
        note = t(lang, "prem_note", until=fmt_dt(user["premium_until"]))
    await target.answer(t(lang, "prem", limit=DAILY_LIMIT, note=note), reply_markup=plans_kb(lang))


@router.message(Command("premium"))
@router.message(F.text.in_(TXT["b_premium"]))
async def premium_cmd(m: Message, user: dict, lang: str, is_admin: bool):
    await show_premium(m, user, lang, is_admin)


@router.callback_query(F.data == "showprem")
async def showprem(c: CallbackQuery, user: dict, lang: str, is_admin: bool):
    await c.answer()
    await show_premium(c.message, user, lang, is_admin)


@router.callback_query(F.data.startswith("buy:"))
async def buy(c: CallbackQuery, lang: str):
    plan = c.data.split(":", 1)[1]
    if plan not in PLANS:
        await c.answer()
        return
    await c.answer()
    if not CARD_NUMBER:
        await c.message.answer(t(lang, "pay_unavailable"))
        return
    days, amount = PLANS[plan]
    holder_line = t(lang, "pay_holder", holder=html.escape(CARD_HOLDER)) if CARD_HOLDER else ""
    pending_receipt[c.from_user.id] = plan
    await c.message.answer(
        t(
            lang,
            "pay",
            plan=t(lang, "plan_" + plan),
            amount=money(amount),
            cur=t(lang, "cur"),
            card=html.escape(fmt_card(CARD_NUMBER)),
            holder_line=holder_line,
        ),
        parse_mode="HTML",
    )


async def handle_receipt(m: Message, user: dict, lang: str, plan: str) -> None:
    ids = await admin_ids()
    if not ids:
        await m.answer(t(lang, "receipt_no_admin"))
        return
    _, amount = PLANS[plan]
    oid = int(time.time() * 1000)
    await db.exec(
        "INSERT INTO orders(id, user_id, plan, amount, status, created) VALUES (?,?,?,?,?,?)",
        oid, user["id"], plan, amount, "pending", now(),
    )
    caption = (
        f"🧾 Yangi to'lov cheki\n👤 {ufmt(user)}\n🆔 {user['id']}\n"
        f"💎 Tarif: {L['uz']['plan_' + plan]} — {money(amount)} so'm\n#{oid}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"oa:{oid}"),
                InlineKeyboardButton(text="❌ Rad etish", callback_data=f"or:{oid}"),
            ]
        ]
    )
    sent = False
    for aid in ids:
        try:
            await m.copy_to(aid, caption=caption, reply_markup=kb)
            sent = True
        except Exception as e:
            log.warning("Chekni adminga yuborib bo'lmadi (%s): %s", aid, e)
    if not sent:
        await db.exec("UPDATE orders SET status='failed' WHERE id=?", oid)
        await m.answer(t(lang, "receipt_no_admin"))
        return
    pending_receipt.pop(user["id"], None)
    await m.answer(t(lang, "receipt_sent"))


async def user_lang(uid: int) -> str:
    row = await db.one("SELECT lang FROM users WHERE id=?", uid)
    return (row or {}).get("lang") or "uz"


async def tell_user(bot: Bot, uid: int, text: str) -> None:
    try:
        await bot.send_message(uid, text)
    except Exception as e:
        log.warning("Foydalanuvchiga xabar yuborib bo'lmadi (%s): %s", uid, e)


@router.callback_query(F.data.startswith("oa:"))
async def order_approve(c: CallbackQuery, bot: Bot, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    oid = int(c.data.split(":", 1)[1])
    o = await db.one("SELECT * FROM orders WHERE id=?", oid)
    if not o:
        await c.answer("Buyurtma topilmadi", show_alert=True)
        return
    if o["status"] != "pending":
        await c.answer(f"Allaqachon ko'rib chiqilgan: {o['status']}", show_alert=True)
        return
    await db.exec("UPDATE orders SET status='approved' WHERE id=? AND status='pending'", oid)
    until = await grant(o["user_id"], PLANS[o["plan"]][0])
    await c.answer("✅")
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await c.message.answer(f"✅ Tasdiqlandi. ID {o['user_id']} uchun premium: {fmt_dt(until)} gacha.")
    lg = await user_lang(o["user_id"])
    await tell_user(bot, o["user_id"], t(lg, "order_ok_user", until=fmt_dt(until)))


@router.callback_query(F.data.startswith("or:"))
async def order_reject(c: CallbackQuery, bot: Bot, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    oid = int(c.data.split(":", 1)[1])
    o = await db.one("SELECT * FROM orders WHERE id=?", oid)
    if not o:
        await c.answer("Buyurtma topilmadi", show_alert=True)
        return
    if o["status"] != "pending":
        await c.answer(f"Allaqachon ko'rib chiqilgan: {o['status']}", show_alert=True)
        return
    await db.exec("UPDATE orders SET status='rejected' WHERE id=? AND status='pending'", oid)
    await c.answer("❌")
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await c.message.answer(f"❌ Rad etildi. ID {o['user_id']}.")
    lg = await user_lang(o["user_id"])
    await tell_user(bot, o["user_id"], t(lg, "order_no_user"))


# ---------------------------------------------------------------- adminga murojaat


@router.message(F.text.in_(TXT["b_contact"]))
async def contact_admin(m: Message, bot: Bot, user: dict, lang: str, is_admin: bool):
    uid = m.from_user.id
    left = 60 - (time.time() - last_contact.get(uid, 0))
    if left > 0:
        await m.answer(t(lang, "contact_wait", sec=int(left) + 1))
        return
    tg = m.from_user
    prefill = PREFILL[lang]
    hint = ""
    if tg.username:
        url = f"https://t.me/{tg.username}?text={quote(prefill)}"
    else:
        url = f"tg://user?id={tg.id}"
        hint = f"\n\n⚠️ Username yo'q. Chatga o'tgach shu matnni yozing:\n{prefill}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💬 Chatga o'tish", url=url)],
            [InlineKeyboardButton(text="💎 Premium berish", callback_data=f"gq:{tg.id}")],
        ]
    )
    uname = f" (@{tg.username})" if tg.username else ""
    text = (
        f"🆘 Foydalanuvchi sizga murojaat qildi!\n\n👤 {tg.full_name}{uname}\n🆔 {tg.id}\n"
        f"🌐 Til: {lang}\n💎 {status_text('uz', user, False)}{hint}"
    )
    if await notify_admins(bot, text, kb):
        last_contact[uid] = time.time()
        await m.answer(t(lang, "contact_sent"))
    else:
        await m.answer(t(lang, "contact_fail"))


# ---------------------------------------------------------------- admin panel


@router.message(F.text.in_(TXT["b_admin"]))
async def admin_panel(m: Message, is_admin: bool):
    if not is_admin:
        return
    clear_flows(m.from_user.id)
    await m.answer("🛠 Admin panel", reply_markup=kb_admin())


@router.message(F.text == ADM_BACK)
async def admin_back(m: Message, lang: str, is_admin: bool):
    if not is_admin:
        return
    clear_flows(m.from_user.id)
    await m.answer("🏠", reply_markup=kb_main(lang, True))


@router.message(F.text == ADM_GIVE)
async def admin_give(m: Message, is_admin: bool):
    if not is_admin:
        return
    admin_state[m.from_user.id] = {"step": "ask_id"}
    await m.answer("Premium berish: foydalanuvchi ID raqamini yozing.\n(ID ni foydalanuvchi botga /start bosganda ko'radi.)")


@router.message(F.text == ADM_STATS)
async def admin_stats(m: Message, is_admin: bool):
    if not is_admin:
        return
    total = (await db.one("SELECT COUNT(*) AS c FROM users"))["c"]
    prem = (await db.one("SELECT COUNT(*) AS c FROM users WHERE premium_until>?", now()))["c"]
    start_of_day = int(datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    new_today = (await db.one("SELECT COUNT(*) AS c FROM users WHERE joined>=?", start_of_day))["c"]
    await m.answer(f"📊 Statistika\n\n👥 Jami: {total}\n💎 Faol premium: {prem}\n🆕 Bugun qo'shilgan: {new_today}")


@router.message(F.text == ADM_USERS)
async def admin_users(m: Message, is_admin: bool):
    if not is_admin:
        return
    rows = await db.all("SELECT id, username, name, premium_until FROM users ORDER BY joined DESC LIMIT 20")
    if not rows:
        await m.answer("Hali foydalanuvchi yo'q.")
        return
    lines = [
        f"{'💎' if r['premium_until'] > now() else '▫️'} {r['id']} — {ufmt(r)}" for r in rows
    ]
    await m.answer("👥 So'nggi 20 foydalanuvchi:\n\n" + "\n".join(lines))


async def admin_got_id(m: Message) -> None:
    txt = (m.text or "").strip()
    if not txt.isdigit():
        await m.answer("ID faqat raqamlardan iborat bo'lishi kerak. Qaytadan yozing:")
        return
    row = await db.one("SELECT * FROM users WHERE id=?", int(txt))
    if not row:
        await m.answer(
            "❌ Bu ID bazada yo'q. Foydalanuvchi avval botga /start bosishi kerak.\n"
            "Boshqa ID yozing yoki «🔙 Menyu» ni bosing."
        )
        return
    status = f"Premium — {fmt_dt(row['premium_until'])} gacha" if row["premium_until"] > now() else "Oddiy"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Ha, premium berish", callback_data=f"gy:{row['id']}"),
                InlineKeyboardButton(text="❌ Yo'q, bu emas", callback_data="gn"),
            ]
        ]
    )
    await m.answer(
        f"👤 {ufmt(row)}\n🆔 {row['id']}\n💎 Hozirgi holat: {status}\n\nShu foydalanuvchiga premium berasizmi?",
        reply_markup=kb,
    )


async def _show_admin_plans(c: CallbackQuery, uid: int) -> None:
    row = await db.one("SELECT * FROM users WHERE id=?", uid)
    if not row:
        await c.answer("Foydalanuvchi topilmadi", show_alert=True)
        return
    await c.answer()
    await c.message.answer(
        f"💎 {ufmt(row)} (ID {uid})\nPremium muddatini tanlang:", reply_markup=admin_plans_kb(uid)
    )


@router.callback_query(F.data.startswith("gy:"))
async def admin_yes(c: CallbackQuery, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await _show_admin_plans(c, int(c.data.split(":", 1)[1]))


@router.callback_query(F.data.startswith("gq:"))
async def admin_quick(c: CallbackQuery, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    await _show_admin_plans(c, int(c.data.split(":", 1)[1]))


@router.callback_query(F.data == "gn")
async def admin_no(c: CallbackQuery, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    admin_state[c.from_user.id] = {"step": "ask_id"}
    await c.answer()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Menyuga qaytish", callback_data="gm")]]
    )
    await c.message.answer("ID ni qaytadan yozing:", reply_markup=kb)


@router.callback_query(F.data == "gm")
async def admin_menu(c: CallbackQuery, lang: str, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    clear_flows(c.from_user.id)
    await c.answer()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await c.message.answer("🏠", reply_markup=kb_main(lang, True))


@router.callback_query(F.data.startswith("gp:"))
async def admin_grant(c: CallbackQuery, bot: Bot, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    _, uid_s, plan = c.data.split(":")
    uid = int(uid_s)
    row = await db.one("SELECT * FROM users WHERE id=?", uid)
    if not row or plan not in PLANS:
        await c.answer("Xatolik", show_alert=True)
        return
    # darrov tugmalarni bloklaymiz, shunda ikki marta bosib bo'lmaydi
    try:
        await c.message.edit_reply_markup(reply_markup=admin_plans_kb(uid, plan))
    except Exception:
        pass
    until = await grant(uid, PLANS[plan][0])
    await c.answer("✅")
    await c.message.answer(
        f"✅ {ufmt(row)} (ID {uid}) ga {ADM_PLAN_LABEL[plan]} premium berildi.\nTugash: {fmt_dt(until)}"
    )
    await tell_user(bot, uid, t(await user_lang(uid), "granted_user", until=fmt_dt(until)))
    admin_state.pop(c.from_user.id, None)


@router.callback_query(F.data == "noop")
async def noop(c: CallbackQuery):
    await c.answer()


# ---------------------------------------------------------------- fayl vazifalari: menyu


@router.message(F.text.in_(MODE_TEXTS))
async def choose_mode(m: Message, lang: str, is_admin: bool):
    key = LABELS[m.text][2:]
    uid = m.from_user.id
    clear_flows(uid)
    new_state(uid, key)
    await m.answer(t(lang, "p_" + key, done=t(lang, "b_done")), reply_markup=kb_main(lang, is_admin))


@router.message(F.text.in_(TXT["b_cancel"]))
async def cancel(m: Message, lang: str, is_admin: bool):
    clear_flows(m.from_user.id)
    await m.answer(t(lang, "cancelled"), reply_markup=kb_main(lang, is_admin))


@router.message(F.text.in_(TXT["b_done"]))
async def done(m: Message, user: dict, lang: str, is_admin: bool):
    st = state.get(m.from_user.id)
    if not st or st["mode"] not in ("img2pdf", "pdfmerge"):
        await m.answer(t(lang, "no_collect"))
        return
    if not st["files"]:
        await m.answer(t(lang, "no_files"))
        return
    if not await check_limit(m, user, lang, is_admin):
        return
    wait = await m.answer(t(lang, "wait"))
    try:
        if st["mode"] == "img2pdf":
            out, fn = st["dir"] / "rasmlar.pdf", images_to_pdf
        else:
            out, fn = st["dir"] / "birlashgan.pdf", merge_pdfs
        async with HEAVY:
            await asyncio.to_thread(fn, st["files"], out)
        await m.answer_document(FSInputFile(out))
        await consume(user, is_admin)
        for f in st["files"]:
            f.unlink(missing_ok=True)
        out.unlink(missing_ok=True)
        st["files"] = []
    except Exception as e:
        log.exception("done xatolik")
        await m.answer(t(lang, "err", e=str(e)[:300]))
    finally:
        await wait.delete()


# ---------------------------------------------------------------- matn


async def do_resize(m: Message, st: dict, w: int, h: int, fmt: str | None, user: dict, lang: str, admin: bool) -> None:
    if not (1 <= w <= 5000 and 1 <= h <= 5000):
        await m.answer(t(lang, "size_range"))
        return
    if not await check_limit(m, user, lang, admin):
        return
    out = await asyncio.to_thread(resize_image, st["img"], w, h, fmt, st["dir"])
    await m.answer_document(FSInputFile(out), caption=f"{w}x{h}")
    out.unlink(missing_ok=True)
    await consume(user, admin)


@router.message(F.text & ~F.text.startswith("/"))
async def on_text(m: Message, bot: Bot, user: dict, lang: str, is_admin: bool):
    uid = m.from_user.id
    ast = admin_state.get(uid)
    if is_admin and ast and ast.get("step") == "ask_id":
        await admin_got_id(m)
        return
    if uid in pending_receipt:
        await m.answer(t(lang, "send_receipt"))
        return
    st = state.get(uid)
    if not st:
        await m.answer(t(lang, "choose_first"), reply_markup=kb_main(lang, is_admin))
        return
    mode = st["mode"]
    try:
        if mode == "qr":
            if not await check_limit(m, user, lang, is_admin):
                return
            out = st["dir"] / "qr.png"
            await asyncio.to_thread(make_qr, m.text, out)
            await m.answer_photo(FSInputFile(out))
            out.unlink(missing_ok=True)
            await consume(user, is_admin)

        elif mode == "dl":
            mt = URL_RE.search(m.text)
            if not mt:
                await m.answer(t(lang, "bad_link"))
                return
            if not await check_limit(m, user, lang, is_admin):
                return
            wait = await m.answer(t(lang, "wait_dl"))
            job = Path(tempfile.mkdtemp(dir=st["dir"]))
            try:
                async with HEAVY:
                    path = await asyncio.to_thread(ytdl, mt.group(0), job)
                if path.stat().st_size > MAX_SEND:
                    await m.answer(t(lang, "vid_big"))
                else:
                    await m.answer_video(FSInputFile(path), supports_streaming=True)
                    await consume(user, is_admin)
            finally:
                shutil.rmtree(job, ignore_errors=True)
                await wait.delete()

        elif mode == "resize":
            if not st["img"]:
                await m.answer(t(lang, "send_img"))
                return
            mt = SIZE_RE.match(m.text)
            if not mt:
                await m.answer(t(lang, "bad_size"))
                return
            await do_resize(m, st, int(mt.group(1)), int(mt.group(2)), mt.group(3), user, lang, is_admin)

        else:
            await m.answer(t(lang, "need_file"))
    except Exception as e:
        log.exception("on_text xatolik")
        await m.answer(t(lang, "err", e=str(e)[:300]))


# ---------------------------------------------------------------- fayllar


@router.message(F.photo | F.video | F.document | F.voice | F.audio | F.video_note | F.animation)
async def on_media(m: Message, bot: Bot, user: dict, lang: str, is_admin: bool):
    uid = m.from_user.id
    plan = pending_receipt.get(uid)
    if plan:
        await handle_receipt(m, user, lang, plan)
        return

    st = state.get(uid)
    if not st:
        await m.answer(t(lang, "choose_first"), reply_markup=kb_main(lang, is_admin))
        return
    mode = st["mode"]
    if mode in ("qr", "dl"):
        await m.answer(t(lang, "need_text"))
        return

    wait = None
    job = None
    try:
        # yig'iladigan rejimlar (limit "Tayyor" bosilganda tekshiriladi)
        if mode in ("img2pdf", "pdfmerge"):
            path = await save_incoming(bot, m, st["dir"], prefix=f"{len(st['files']):03d}_")
            if path is None:
                await m.answer(t(lang, "not_file"))
                return
            if mode == "pdfmerge" and path.suffix.lower() != ".pdf":
                path.unlink(missing_ok=True)
                await m.answer(t(lang, "only_pdf"))
                return
            st["files"].append(path)
            await m.answer(t(lang, "got_n", n=len(st["files"]), done=t(lang, "b_done")))
            return

        # rasm o'lchami
        if mode == "resize":
            path = await save_incoming(bot, m, st["dir"])
            if path is None:
                await m.answer(t(lang, "send_img"))
                return
            st["img"] = path
            mt = SIZE_RE.match(m.caption or "")
            if mt:
                await do_resize(m, st, int(mt.group(1)), int(mt.group(2)), mt.group(3), user, lang, is_admin)
            else:
                await m.answer(t(lang, "img_got"))
            return

        if not await check_limit(m, user, lang, is_admin):
            return
        wait = await m.answer(t(lang, "wait"))
        job = Path(tempfile.mkdtemp(dir=st["dir"]))
        src = await save_incoming(bot, m, job)
        if src is None:
            await m.answer(t(lang, "not_file"))
            return

        ok = False
        async with HEAVY:
            if mode == "mp3":
                out = job / "audio.mp3"
                await run("ffmpeg", "-y", "-i", src, "-vn", "-c:a", "libmp3lame", "-q:a", "2", out)
                await m.answer_audio(FSInputFile(out, filename="audio.mp3"))
                ok = True

            elif mode == "stt":
                text = await asyncio.to_thread(transcribe, src)
                if text:
                    await send_long(m, text)
                    ok = True
                else:
                    await m.answer(t(lang, "no_speech"))

            elif mode == "pdf2pptx":
                if src.suffix.lower() != ".pdf":
                    await m.answer(t(lang, "only_pdf"))
                    return
                out = job / "slayd.pptx"
                await asyncio.to_thread(pdf_to_pptx, src, out)
                await m.answer_document(FSInputFile(out))
                ok = True

            elif mode == "circle":
                out = job / "circle.mp4"
                await run(
                    "ffmpeg", "-y", "-t", "60", "-i", src,
                    "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale=384:384",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", out,
                )
                await m.answer_video_note(FSInputFile(out), length=384)
                ok = True

            elif mode == "sticker":
                out = job / "sticker.webp"
                await asyncio.to_thread(make_sticker, src, out)
                await m.answer_sticker(FSInputFile(out))
                ok = True

            elif mode == "gif":
                out = job / "anim.mp4"
                await run(
                    "ffmpeg", "-y", "-t", "10", "-i", src, "-an",
                    "-vf", "fps=15,scale=480:-2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", out,
                )
                await m.answer_animation(FSInputFile(out))
                ok = True
        if ok:
            await consume(user, is_admin)
    except Exception as e:
        log.exception("on_media xatolik")
        msg = str(e)
        if "too big" in msg.lower():
            msg = t(lang, "file_big")
        await m.answer(t(lang, "err", e=msg[:300]))
    finally:
        if job:
            shutil.rmtree(job, ignore_errors=True)
        if wait:
            try:
                await wait.delete()
            except Exception:
                pass


# ---------------------------------------------------------------- ishga tushirish


async def set_commands(bot: Bot) -> None:
    names = {
        "uz": [("start", "Botni ishga tushirish"), ("help", "Yordam"), ("premium", "Premium"),
               ("profile", "Profil"), ("lang", "Tilni o'zgartirish")],
        "ru": [("start", "Запустить бота"), ("help", "Помощь"), ("premium", "Премиум"),
               ("profile", "Профиль"), ("lang", "Сменить язык")],
        "en": [("start", "Start the bot"), ("help", "Help"), ("premium", "Premium"),
               ("profile", "Profile"), ("lang", "Change language")],
    }
    try:
        await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in names["uz"]])
        for lg in ("ru", "en"):
            await bot.set_my_commands(
                [BotCommand(command=c, description=d) for c, d in names[lg]], language_code=lg
            )
    except Exception as e:
        log.warning("Buyruqlar menyusini o'rnatib bo'lmadi: %s", e)


async def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit("BOT_TOKEN o'rnatilmagan. Masalan: export BOT_TOKEN=123:ABC")
    await db.init()
    bot = Bot(token)
    dp = Dispatcher()
    dp.include_router(router)
    await set_commands(bot)

    # Render (bepul Web Service) port ochilishini talab qiladi: kichik "ok" server
    port = os.getenv("PORT")
    if port:
        from aiohttp import web

        async def health(_):
            return web.Response(text="ok")

        app = web.Application()
        app.router.add_get("/", health)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", int(port)).start()

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

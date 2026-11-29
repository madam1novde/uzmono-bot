"""Uz Mono bot — ko'p vazifali Telegram bot (AI'siz).

Imkoniyatlar: fayl vazifalari, kunlik limit, premium (qo'lda to'lov + admin tasdiqlashi),
admin panel, 3 til (uz/ru/en), majburiy obuna.

Ishga tushirish:  BOT_TOKEN=... python bot.py
Sozlamalar (muhit o'zgaruvchilari) README.md ichida.
"""
import asyncio
import glob
import html
import json
import logging
import random
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
from contextlib import asynccontextmanager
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
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardMarkup,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")
router = Router()
HEAVY = asyncio.Semaphore(int(os.getenv("HEAVY_LIMIT", "1")))  # bir vaqtda og'ir ishlar soni
MAX_QUEUE = int(os.getenv("MAX_QUEUE", "20"))  # navbatda kutayotganlar chegarasi
RUN_TIMEOUT = int(os.getenv("RUN_TIMEOUT", "240"))  # ffmpeg ishi uchun (soniya)
BG_TIMEOUT = int(os.getenv("BG_TIMEOUT", "300"))  # yuklash/matnga aylantirish uchun (soniya)

# ---------------------------------------------------------------- sozlamalar

BOT_NAME = "Uz Mono"
CHANNEL = os.getenv("CHANNEL", "@duelum")  # majburiy obuna kanali
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "u7bbek").lstrip("@")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)  # xohlasangiz raqamli ID (xavfsizroq)
PREM_LIMITS = {  # premium foydalanuvchilar uchun kunlik amal soni
    "d1": int(os.getenv("PREM_LIMIT_D1", "15")),  # 1 kunlik
    "w1": int(os.getenv("PREM_LIMIT_W1", "15")),  # 1 haftalik
    "m1": int(os.getenv("PREM_LIMIT_M1", "30")),  # 1 oylik
}
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "5"))  # oddiy foydalanuvchi uchun kuniga amal soni
GROUP_AUTO = os.getenv("GROUP_AUTO", "0") == "1"  # guruhda har bir xabarga javob berish (odatda o'chiq)
REACTIONS = ["👍", "❤", "🔥", "🎉", "🤩", "👏", "😍", "💯", "🏆", "⚡"]  # kanal postlariga qo'yiladigan reaksiyalar
REF_NEED = int(os.getenv("REF_NEED", "10"))  # nechta do'st = 1 kun premium
CIRCLE_DAILY = int(os.getenv("CIRCLE_DAILY", "10"))  # kuniga dumaloq video soni
GIF_DAILY = int(os.getenv("GIF_DAILY", "1"))  # oddiy foydalanuvchi uchun kuniga GIF soni
CARD_NUMBER = os.getenv("CARD_NUMBER", "").strip()
CARD_HOLDER = os.getenv("CARD_HOLDER", "").strip()
PROVIDER_TOKEN = os.getenv("PROVIDER_TOKEN", "").strip()  # Click/Payme tokeni: bo'lsa to'lov avtomatik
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
            "🆓 Bepul: kuniga {limit} ta amal.\n💎 Premium: kuniga 15–30 ta amal.\n🔗 Link orqali video yuklash, MP3 va qo'shiq izlash — hamma uchun cheksiz.\n\n"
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
        "limit": "⛔ Bugungi bepul limit ({n} ta) tugadi.\n💎 Premium bilan kuniga 15–30 ta amal qiling yoki ertaga qayta urinib ko'ring.",
        "limit_btn": "💎 Premium olish",
        "profile": "👤 Profil\n\n🆔 ID: {id}\n👤 Ism: {name}\n💎 Holat: {status}\n📊 Bugun: {usage}",
        "st_admin": "Admin (cheksiz)",
        "st_premium": "Premium — {until} gacha",
        "st_free": "Oddiy (bepul)",
        "unlimited": "cheksiz",
        "prem": "💎 Premium\n\n• 1 kun — kuniga 15 ta amal\n• 1 hafta — kuniga 15 ta amal\n• 1 oy — kuniga 30 ta amal\n• Link orqali yuklash, MP3, qo'shiq izlash — cheksiz\n\nBepul rejimda kuniga {limit} ta amal.{note}\n\nTarifni tanlang 👇",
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
        "receipt_sent": "✅ Chek adminga yuborildi. Odatda 1 soat ichida tekshirilib, premium akkauntingizga ulanadi va sizga xabar keladi.",
        "receipt_no_admin": "⚠️ Admin hozircha ulanmagan. Birozdan so'ng urinib ko'ring.",
        "order_ok_user": "🎉 To'lov tasdiqlandi, premium qabul qilindi! Premium faol: {until} gacha.",
        "order_no_user": "❌ To'lovingiz tasdiqlanmadi. Savollar bo'lsa «🆘 Adminga murojaat» ni bosing.",
        "granted_user": "🎁 Sizga admin tomonidan premium berildi: {until} gacha. Rahmat!",
        "contact_sent": "✅ Adminga xabar yuborildi. Tez orada siz bilan bog'lanadi.",
        "contact_wait": "⏳ Iltimos, biroz kuting. Yana murojaat qilish uchun {sec} soniya kuting.",
        "contact_fail": "⚠️ Admin hozircha ulanmagan. Keyinroq urinib ko'ring.",
        "inv_title": "Premium — {plan}",
        "inv_desc": "Cheksiz foydalanish: {plan}",
        "a_gif": "🎞 GIF",
        "a_mp3": "🎵 MP3",
        "a_circle": "⭕ Dumaloq video",
        "a_stt": "🎤 Matnga aylantirish",
        "a_pdf": "📄 PDF qilish",
        "a_addimg": "➕ Yana rasm qo'shish",
        "a_resize": "📐 O'lchamini o'zgartirish",
        "a_sticker": "🙂 Stiker",
        "a_pptx": "📊 PPTX qilish",
        "a_merge": "📎 PDF birlashtirish",
        "a_dl": "⬇️ Videoni yuklash",
        "a_qr": "🔳 QR kod",
        "pick": "Bu bilan nima qilay? 👇",
        "expired": "Bu fayl eskirgan. Iltimos, qaytadan yuboring.",
        "gif_limit": "⛔ GIF yasash kuniga {n} marta bepul. Ertaga qayta urinib ko'ring yoki 💎 Premium oling.",
        "hint": "\n\n📎 Menga video, rasm, PDF, ovozli xabar yoki link yuboring, nima qilish mumkinligini tugmalar bilan ko'rsataman.",
        "a_mute": "🔇 Ovozsiz",
        "a_compress": "🗜 Kichraytirish",
        "a_frame": "🖼 Kadr",
        "a_song": "🎵 Qo'shiq izlash",
        "a_gray": "⚫ Oq-qora",
        "a_imgcomp": "🗜 Kichraytirish",
        "a_rotate": "🔄 90° burish",
        "a_pdfimg": "🖼 Rasmlarga",
        "a_pdftxt": "📝 Matn olish",
        "a_split": "✂️ Sahifa ajratish",
        "split_ask": "✂️ PDF {n} sahifadan iborat. Kerakli sahifalarni yozing, masalan: 1-3 yoki 2,5,7",
        "bad_pages": "⚠️ Noto'g'ri. 1 dan {n} gacha sahifa kiriting, masalan: 1-3 yoki 2,5,7",
        "no_text": "⚠️ Bu PDFda matn topilmadi (skaner qilingan rasm bo'lishi mumkin).",
        "pdf_pages_cut": "ℹ️ Faqat birinchi {n} ta sahifa rasmga aylantirildi.",
        "song_found": "🎵 Aniqlandi: {name}\n\nQuyidan variantni tanlang:\n{lines}",
        "song_results": "🔎 «{q}» bo'yicha natijalar:\n\n{lines}\n\nRaqamni bosing 👇",
        "song_none": "😕 Qo'shiq topilmadi. Nomini aniqroq yozib ko'ring.",
        "song_unavailable": "⚠️ Qo'shiq xizmati hozir javob bermayapti. Birozdan keyin urinib ko'ring.",
        "song_caption": "🎵 {title}\n👤 {artist}\n💿 {album}\n\n⏱ Bu 30 soniyalik rasmiy namuna. To'liq qo'shiqni quyidagi tugmalar orqali tinglang.",
        "song_nopreview": "\n\nℹ️ Namuna mavjud emas, to'liq qo'shiqni quyidagi tugmalar orqali tinglang.",
        "circle_limit": "⛔ Dumaloq video kuniga {n} marta bepul. Ertaga qayta urinib ko'ring yoki 💎 Premium oling.",
        "group_hi": '👋 Men Uz Mono botman. Guruhda ishlatish: faylni yuborib menga @{bot} deb yozing yoki faylga javob berib /menu yuboring. Premium va sozlamalar — shaxsiy chatda: https://t.me/{bot}',
        "menu_hint": 'ℹ️ Biror xabarga (rasm, video, PDF, link) javob berib /menu yuboring yoki @bot nomini yozing.',
        "btn_ref": "🎁 Do'st taklif qilish",
        "ref_text": "🎁 Do'stlarni taklif qiling — premium oling!\n\nHar {need} ta do'stingiz sizning havolangiz orqali botga kirib, kanalga obuna bo'lsa, sizga 1 kunlik premium beriladi.\n\n🔗 Havolangiz:\n{link}\n\n📊 Joriy: {n}/{need} (jami taklif qilingan: {total})",
        "ref_joined": "👤 Yangi do'stingiz qo'shildi! {n}/{need}",
        "ref_bonus": "🎉 Tabriklaymiz! {n} ta do'st taklif qildingiz.\n💎 Sizga 1 kunlik premium berildi. Tugash: {until}",
        "plimit": "⛔ Bugungi premium limitingiz ({n} ta) tugadi. Ertaga yangilanadi.\n💎 Uzoqroq tarif olsangiz limit oshadi (1 oyda kuniga 30 ta).",
        "revoked_user": "ℹ️ Admin premium obunangizni bekor qildi.",
        "busy": "⏳ Oldingi vazifangiz hali tugamadi, biroz kuting.",
        "server_busy": "⏳ Hozir bot band (juda ko'p so'rov). 1-2 daqiqadan keyin qayta urinib ko'ring.",
        "exp_msg": "⌛ Premium muddatingiz tugadi.\n\nQayta olasizmi?",
        "btn_yes": "✅ Ha",
        "btn_no": "❌ Yo'q",
        "renew_no": "👌 Mayli! Bepul imkoniyatlardan foydalanishda davom etishingiz mumkin.",
        "shz_off": "ℹ️ Videodagi qo'shiqni aniqlash hozir o'chiq. Qo'shiq nomini yozib yuboring — topib beraman.",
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
            "🆓 Бесплатно: {limit} действий в день.\n💎 Премиум: 15–30 действий в день.\n🔗 Загрузка видео по ссылке, MP3 и поиск песен — без ограничений для всех.\n\n"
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
        "limit": "⛔ Бесплатный лимит на сегодня ({n}) исчерпан.\n💎 С премиумом — 15–30 действий в день, или попробуйте завтра.",
        "limit_btn": "💎 Получить премиум",
        "profile": "👤 Профиль\n\n🆔 ID: {id}\n👤 Имя: {name}\n💎 Статус: {status}\n📊 Сегодня: {usage}",
        "st_admin": "Админ (без ограничений)",
        "st_premium": "Премиум — до {until}",
        "st_free": "Обычный (бесплатный)",
        "unlimited": "без ограничений",
        "prem": "💎 Премиум\n\n• 1 день — 15 действий в день\n• 1 неделя — 15 действий в день\n• 1 месяц — 30 действий в день\n• Загрузка по ссылке, MP3, поиск песен — без ограничений\n\nВ бесплатном режиме — {limit} действий в день.{note}\n\nВыберите тариф 👇",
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
        "receipt_sent": "✅ Чек отправлен админу. Обычно в течение 1 часа он проверяется, премиум подключается к вашему аккаунту, и вы получаете сообщение.",
        "receipt_no_admin": "⚠️ Админ пока не подключён. Попробуйте позже.",
        "order_ok_user": "🎉 Оплата подтверждена, премиум принят! Премиум активен до {until}.",
        "order_no_user": "❌ Оплата не подтверждена. Если есть вопросы, нажмите «🆘 Связь с админом».",
        "granted_user": "🎁 Админ выдал вам премиум до {until}. Спасибо!",
        "contact_sent": "✅ Сообщение отправлено админу. Он скоро свяжется с вами.",
        "contact_wait": "⏳ Подождите немного. Следующее обращение через {sec} сек.",
        "contact_fail": "⚠️ Админ пока не подключён. Попробуйте позже.",
        "inv_title": "Премиум — {plan}",
        "inv_desc": "Безлимитное использование: {plan}",
        "a_gif": "🎞 GIF",
        "a_mp3": "🎵 MP3",
        "a_circle": "⭕ Круглое видео",
        "a_stt": "🎤 В текст",
        "a_pdf": "📄 В PDF",
        "a_addimg": "➕ Добавить фото",
        "a_resize": "📐 Изменить размер",
        "a_sticker": "🙂 Стикер",
        "a_pptx": "📊 В PPTX",
        "a_merge": "📎 Объединить PDF",
        "a_dl": "⬇️ Скачать видео",
        "a_qr": "🔳 QR-код",
        "pick": "Что сделать с этим? 👇",
        "expired": "Этот файл устарел. Отправьте его заново.",
        "gif_limit": "⛔ GIF можно делать бесплатно {n} раз в день. Попробуйте завтра или получите 💎 Премиум.",
        "hint": "\n\n📎 Отправьте мне видео, фото, PDF, голосовое сообщение или ссылку — кнопками покажу, что можно сделать.",
        "a_mute": "🔇 Без звука",
        "a_compress": "🗜 Сжать",
        "a_frame": "🖼 Кадр",
        "a_song": "🎵 Поиск песни",
        "a_gray": "⚫ Чёрно-белое",
        "a_imgcomp": "🗜 Сжать",
        "a_rotate": "🔄 Повернуть 90°",
        "a_pdfimg": "🖼 В картинки",
        "a_pdftxt": "📝 Извлечь текст",
        "a_split": "✂️ Вырезать страницы",
        "split_ask": "✂️ В PDF {n} стр. Напишите нужные страницы, например: 1-3 или 2,5,7",
        "bad_pages": "⚠️ Неверно. Введите страницы от 1 до {n}, например: 1-3 или 2,5,7",
        "no_text": "⚠️ В этом PDF не найден текст (возможно, это скан).",
        "pdf_pages_cut": "ℹ️ В картинки преобразованы только первые {n} стр.",
        "song_found": "🎵 Распознано: {name}\n\nВыберите вариант:\n{lines}",
        "song_results": "🔎 Результаты по «{q}»:\n\n{lines}\n\nНажмите номер 👇",
        "song_none": "😕 Песня не найдена. Попробуйте написать название точнее.",
        "song_unavailable": "⚠️ Сервис песен сейчас не отвечает. Попробуйте чуть позже.",
        "song_caption": "🎵 {title}\n👤 {artist}\n💿 {album}\n\n⏱ Это официальный 30-секундный фрагмент. Полную песню слушайте по кнопкам ниже.",
        "song_nopreview": "\n\nℹ️ Фрагмента нет, слушайте полную песню по кнопкам ниже.",
        "circle_limit": "⛔ Кружки — {n} раз в день бесплатно. Попробуйте завтра или возьмите 💎 Premium.",
        "group_hi": '👋 Я бот Uz Mono. В группе: отправьте файл с упоминанием @{bot} или ответьте на файл командой /menu. Премиум и настройки — в личке: https://t.me/{bot}',
        "menu_hint": 'ℹ️ Ответьте на сообщение (фото, видео, PDF, ссылку) командой /menu или упомяните бота.',
        "btn_ref": "🎁 Пригласить друзей",
        "ref_text": "🎁 Приглашайте друзей — получайте Premium!\n\nКаждые {need} друзей, которые зайдут в бота по вашей ссылке и подпишутся на канал, дают вам 1 день Premium.\n\n🔗 Ваша ссылка:\n{link}\n\n📊 Сейчас: {n}/{need} (всего приглашено: {total})",
        "ref_joined": "👤 Присоединился новый друг! {n}/{need}",
        "ref_bonus": "🎉 Поздравляем! Вы пригласили {n} друзей.\n💎 Вам выдан 1 день Premium. Действует до: {until}",
        "plimit": "⛔ Дневной лимит Premium ({n}) исчерпан. Обновится завтра.\n💎 С более длинным тарифом лимит выше (1 месяц — 30 в день).",
        "revoked_user": "ℹ️ Админ отменил вашу Premium-подписку.",
        "busy": "⏳ Предыдущая задача ещё не завершена, подождите.",
        "server_busy": "⏳ Бот сейчас перегружен. Попробуйте через 1–2 минуты.",
        "exp_msg": "⌛ Срок вашего Premium закончился.\n\nПродлить?",
        "btn_yes": "✅ Да",
        "btn_no": "❌ Нет",
        "renew_no": "👌 Хорошо! Вы можете продолжать пользоваться бесплатными возможностями.",
        "shz_off": "ℹ️ Распознавание песни из видео сейчас отключено. Напишите название песни — я найду.",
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
            "🆓 Free: {limit} actions per day.\n💎 Premium: 15–30 actions per day.\n🔗 Downloading videos by link, MP3 and song search — unlimited for everyone.\n\n"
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
        "limit": "⛔ Today's free limit ({n}) is used up.\n💎 Get Premium for 15–30 actions a day, or try again tomorrow.",
        "limit_btn": "💎 Get Premium",
        "profile": "👤 Profile\n\n🆔 ID: {id}\n👤 Name: {name}\n💎 Status: {status}\n📊 Today: {usage}",
        "st_admin": "Admin (unlimited)",
        "st_premium": "Premium — until {until}",
        "st_free": "Regular (free)",
        "unlimited": "unlimited",
        "prem": "💎 Premium\n\n• 1 day — 15 actions per day\n• 1 week — 15 actions per day\n• 1 month — 30 actions per day\n• Download by link, MP3, song search — unlimited\n\nFree mode: {limit} actions per day.{note}\n\nChoose a plan 👇",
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
        "receipt_sent": "✅ Receipt sent to the admin. It is usually reviewed within 1 hour, then Premium is enabled on your account and you get a message.",
        "receipt_no_admin": "⚠️ The admin is not connected yet. Try again later.",
        "order_ok_user": "🎉 Payment confirmed, Premium accepted! Premium is active until {until}.",
        "order_no_user": "❌ Your payment was not confirmed. If you have questions, press «🆘 Contact admin».",
        "granted_user": "🎁 The admin gave you Premium until {until}. Thank you!",
        "contact_sent": "✅ Message sent to the admin. They will contact you soon.",
        "contact_wait": "⏳ Please wait. You can contact the admin again in {sec} s.",
        "contact_fail": "⚠️ The admin is not connected yet. Try again later.",
        "inv_title": "Premium — {plan}",
        "inv_desc": "Unlimited use: {plan}",
        "a_gif": "🎞 GIF",
        "a_mp3": "🎵 MP3",
        "a_circle": "⭕ Round video",
        "a_stt": "🎤 To text",
        "a_pdf": "📄 To PDF",
        "a_addimg": "➕ Add more images",
        "a_resize": "📐 Resize",
        "a_sticker": "🙂 Sticker",
        "a_pptx": "📊 To PPTX",
        "a_merge": "📎 Merge PDFs",
        "a_dl": "⬇️ Download video",
        "a_qr": "🔳 QR code",
        "pick": "What should I do with this? 👇",
        "expired": "This file has expired. Please send it again.",
        "gif_limit": "⛔ GIF creation is free {n} time(s) per day. Try again tomorrow or get 💎 Premium.",
        "hint": "\n\n📎 Send me a video, image, PDF, voice message or link and I'll show what I can do with buttons.",
        "a_mute": "🔇 Mute",
        "a_compress": "🗜 Compress",
        "a_frame": "🖼 Frame",
        "a_song": "🎵 Find song",
        "a_gray": "⚫ Grayscale",
        "a_imgcomp": "🗜 Compress",
        "a_rotate": "🔄 Rotate 90°",
        "a_pdfimg": "🖼 To images",
        "a_pdftxt": "📝 Extract text",
        "a_split": "✂️ Extract pages",
        "split_ask": "✂️ This PDF has {n} pages. Send the pages you need, e.g. 1-3 or 2,5,7",
        "bad_pages": "⚠️ Invalid. Enter pages from 1 to {n}, e.g. 1-3 or 2,5,7",
        "no_text": "⚠️ No text found in this PDF (it may be a scan).",
        "pdf_pages_cut": "ℹ️ Only the first {n} pages were converted to images.",
        "song_found": "🎵 Identified: {name}\n\nPick a version:\n{lines}",
        "song_results": "🔎 Results for “{q}”:\n\n{lines}\n\nTap a number 👇",
        "song_none": "😕 Song not found. Try typing the name more precisely.",
        "song_unavailable": "⚠️ The song service is not responding right now. Try again shortly.",
        "song_caption": "🎵 {title}\n👤 {artist}\n💿 {album}\n\n⏱ This is the official 30-second preview. Listen to the full song with the buttons below.",
        "song_nopreview": "\n\nℹ️ No preview available, listen to the full song with the buttons below.",
        "circle_limit": "⛔ Round videos: {n} per day for free. Try again tomorrow or get 💎 Premium.",
        "group_hi": "👋 I'm the Uz Mono bot. In a group: send a file mentioning @{bot}, or reply to a file with /menu. Premium and settings are in private chat: https://t.me/{bot}",
        "menu_hint": 'ℹ️ Reply to a message (photo, video, PDF, link) with /menu or mention the bot.',
        "btn_ref": "🎁 Invite friends",
        "ref_text": "🎁 Invite friends — get Premium!\n\nEvery {need} friends who join the bot with your link and subscribe to the channel give you 1 day of Premium.\n\n🔗 Your link:\n{link}\n\n📊 Now: {n}/{need} (total invited: {total})",
        "ref_joined": "👤 A new friend joined! {n}/{need}",
        "ref_bonus": "🎉 Congratulations! You invited {n} friends.\n💎 You got 1 day of Premium. Valid until: {until}",
        "plimit": "⛔ Today's Premium limit ({n}) is used up. It resets tomorrow.\n💎 A longer plan gives a higher limit (1 month — 30 per day).",
        "revoked_user": "ℹ️ The admin cancelled your Premium subscription.",
        "busy": "⏳ Your previous task is still running, please wait.",
        "server_busy": "⏳ The bot is very busy right now. Please try again in a minute or two.",
        "exp_msg": "⌛ Your Premium has expired.\n\nWould you like to renew?",
        "btn_yes": "✅ Yes",
        "btn_no": "❌ No",
        "renew_no": "👌 No problem! You can keep using the free features.",
        "shz_off": "ℹ️ Identifying songs from video is turned off right now. Send the song name and I'll find it.",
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
ADM_CHECK = "🔍 Tekshiruv"
ADM_REVOKE = "🚫 Premiumni olish"
ADM_BACK = "🔙 Menyu"

# ---------------------------------------------------------------- baza


SCHEMA = [
    "CREATE TABLE IF NOT EXISTS users (id BIGINT PRIMARY KEY, username TEXT, name TEXT, lang TEXT, "
    "joined BIGINT, premium_until BIGINT NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS daily_use (user_id BIGINT, day TEXT, n INTEGER NOT NULL DEFAULT 0, "
    "PRIMARY KEY (user_id, day))",
    "CREATE TABLE IF NOT EXISTS orders (id BIGINT PRIMARY KEY, user_id BIGINT, plan TEXT, amount INTEGER, "
    "status TEXT, created BIGINT)",
    "CREATE TABLE IF NOT EXISTS payments (charge_id TEXT PRIMARY KEY, user_id BIGINT, plan TEXT, "
    "amount INTEGER, created BIGINT)",
    "CREATE TABLE IF NOT EXISTS referrals (user_id BIGINT PRIMARY KEY, referrer BIGINT, counted INTEGER NOT NULL DEFAULT 0, created BIGINT)",
    "CREATE TABLE IF NOT EXISTS premium_info (user_id BIGINT PRIMARY KEY, daily INTEGER)",
    "CREATE TABLE IF NOT EXISTS activity (user_id BIGINT, ts BIGINT, kind TEXT, detail TEXT)",
    "CREATE INDEX IF NOT EXISTS activity_user ON activity (user_id, ts)",
    "CREATE TABLE IF NOT EXISTS expiry_notified (user_id BIGINT, until BIGINT, PRIMARY KEY (user_id, until))",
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


def esc(x) -> str:
    return html.escape(str(x), quote=False)


def cid(n) -> str:
    """Bosilganda nusxa olinadigan ID (Telegram <code> bloki)."""
    return f"<code>{n}</code>"


def ufmt_h(row: dict) -> str:
    return esc(ufmt(row))


_tasks: set = set()


def spawn(coro) -> None:
    """Javobni kutmasdan fonda bajarish (bot tezroq javob berishi uchun)."""
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


ucache: dict[int, tuple[float, dict]] = {}  # foydalanuvchi qatori keshi (bazaga kamroq murojaat)
UCACHE_TTL = 15
sub_cache: dict[int, float] = {}  # obuna tasdiqlangan vaqt
SUB_TTL = 600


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


async def notify_admins(bot: Bot, text: str, kb=None, html_mode: bool = False) -> bool:
    ok = False
    for aid in await admin_ids():
        try:
            await bot.send_message(aid, text, reply_markup=kb, parse_mode="HTML" if html_mode else None)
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


def cap_for_days(days: int) -> int:
    key = "d1" if days <= 1 else "w1" if days <= 7 else "m1"
    return PREM_LIMITS[key]


async def grant(uid: int, days: int) -> int:
    row = await db.one("SELECT premium_until FROM users WHERE id=?", uid)
    cur = row["premium_until"] if row else 0
    until = max(cur, now()) + days * 86400
    cap = cap_for_days(days)
    if cur > now():  # muddat ustiga qo'shilsa, kattaroq limit saqlanadi
        old = await db.one("SELECT daily FROM premium_info WHERE user_id=?", uid)
        cap = max(cap, old["daily"] if old else 0)
    await db.exec("UPDATE users SET premium_until=? WHERE id=?", until, uid)
    await db.exec(
        "INSERT INTO premium_info(user_id, daily) VALUES (?,?) "
        "ON CONFLICT (user_id) DO UPDATE SET daily=excluded.daily",
        uid, cap,
    )
    ucache.pop(uid, None)
    return until


async def revoke(uid: int) -> None:
    await db.exec("UPDATE users SET premium_until=0 WHERE id=?", uid)
    await db.exec("DELETE FROM premium_info WHERE user_id=?", uid)
    ucache.pop(uid, None)


async def used_today(uid: int) -> int:
    row = await db.one("SELECT n FROM daily_use WHERE user_id=? AND day=?", uid, today_key())
    return row["n"] if row else 0


def unlimited(user: dict, admin: bool) -> bool:
    return admin  # faqat admin cheksiz; premium — kunlik limit bilan


async def daily_cap(user: dict, admin: bool) -> int | None:
    if admin:
        return None
    if user["premium_until"] > now():
        r = await db.one("SELECT daily FROM premium_info WHERE user_id=?", user["id"])
        return r["daily"] if r else PREM_LIMITS["d1"]
    return DAILY_LIMIT


async def check_limit(m: Message, user: dict, lang: str, admin: bool) -> bool:
    cap = await daily_cap(user, admin)
    if cap is None:
        return True
    if await used_today(user["id"]) >= cap:
        prem = user["premium_until"] > now()
        kb = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text=t(lang, "limit_btn"), callback_data="showprem")]]
        )
        await m.answer(t(lang, "plimit" if prem else "limit", n=cap), reply_markup=kb)
        return False
    return True


async def consume(user: dict, admin: bool) -> None:
    if admin:
        return
    await db.exec(
        "INSERT INTO daily_use(user_id, day, n) VALUES (?,?,1) "
        "ON CONFLICT (user_id, day) DO UPDATE SET n = daily_use.n + 1",
        user["id"],
        today_key(),
    )


# ---------------------------------------------------------------- klaviaturalar


def kb_main(lang: str, admin: bool) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=t(lang, "b_premium")), KeyboardButton(text=t(lang, "b_profile"))],
        [KeyboardButton(text=t(lang, "b_contact"))],
    ]
    if admin:
        rows.append([KeyboardButton(text=t(lang, "b_admin"))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def kb_admin() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=ADM_GIVE), KeyboardButton(text=ADM_STATS)],
            [KeyboardButton(text=ADM_USERS), KeyboardButton(text=ADM_CHECK)],
            [KeyboardButton(text=ADM_REVOKE), KeyboardButton(text=ADM_BACK)],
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
        "t": time.time(),
    }
    return state[uid]


# ---------------------------------------------------------------- fayl yordamchilari


async def run(*args, timeout: int | None = None) -> None:
    args = [str(a) for a in args]
    if args and args[0] == "ffmpeg":
        # kuchsiz CPU da bot javob berishda davom etishi uchun: past ustuvorlik va 1 oqim
        out = args[-1]
        core = args[1:-1]
        if "-i" in core:
            i = core.index("-i")
            core = core[:i] + ["-threads", "1"] + core[i:]
        args = ["nice", "-n", "15", "ffmpeg", "-nostdin"] + core + ["-threads", "1", out]
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), timeout or RUN_TIMEOUT)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        raise RuntimeError("Vaqt tugadi: fayl juda katta yoki murakkab.")
    if proc.returncode:
        raise RuntimeError(err.decode(errors="ignore")[-400:])


async def bg(fn, *a, timeout: int | None = None):
    """Og'ir sinxron ishni alohida oqimda, vaqt chegarasi bilan bajaradi."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *a), timeout or BG_TIMEOUT)
    except asyncio.TimeoutError:
        raise RuntimeError("Vaqt tugadi: fayl juda katta yoki murakkab.")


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


async def send_long(m: Message, text: str, html_mode: bool = False) -> None:
    if not html_mode:
        for i in range(0, len(text), 4000):
            await m.answer(text[i:i + 4000])
        return
    chunk = ""
    for line in text.split("\n"):
        if chunk and len(chunk) + len(line) + 1 > 3800:
            await m.answer(chunk, parse_mode="HTML")
            chunk = ""
        chunk += ("\n" if chunk else "") + line[:3000]
    if chunk:
        await m.answer(chunk, parse_mode="HTML")


URL_RE = re.compile(r"https?://\S+", re.I)
SIZE_RE = re.compile(r"^\s*(\d{1,5})\s*[xXхХ*×]\s*(\d{1,5})\s*(jpg|jpeg|png|webp)?\s*$", re.I)


# ---------------------------------------------------------------- ishchi funksiyalar (sinxron)

def make_qr(text: str, out: Path) -> None:
    import qrcode

    qrcode.make(text).save(out)


_whisper = None
_whisper_lock = threading.Lock()


def transcribe(path: Path) -> str:
    global _whisper
    from faster_whisper import WhisperModel

    with _whisper_lock:
        try:  # bu oqim past ustuvorlikda ishlasin, bot javob berishdan to'xtamasin
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
        except Exception:
            pass
        if _whisper is None:
            _whisper = WhisperModel(
                os.getenv("WHISPER_MODEL", "base"),
                device="cpu",
                compute_type="int8",
                cpu_threads=int(os.getenv("WHISPER_THREADS", "1")),
            )
        segments, _ = _whisper.transcribe(
            str(path), language=os.getenv("WHISPER_LANG") or None, vad_filter=True, beam_size=1
        )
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
    if time.time() - sub_cache.get(uid, 0) < SUB_TTL:
        return True
    try:
        mb = await bot.get_chat_member(CHANNEL, uid)
        ok = mb.status in ("member", "administrator", "creator")
        if ok:
            sub_cache[uid] = time.time()
        return ok
    except Exception as e:
        # Odatda: bot kanalga admin qilinmagan. Bot to'xtab qolmasligi uchun o'tkazib yuboramiz.
        log.warning("Obunani tekshirib bo'lmadi (%s): botni %s kanaliga ADMIN qiling!", e, CHANNEL)
        return True


async def touch_user(tg) -> tuple[dict, bool]:
    uname = tg.username or ""
    name = tg.full_name
    hit = ucache.get(tg.id)
    if hit and time.time() - hit[0] < UCACHE_TTL and hit[1].get("username") == uname and hit[1].get("name") == name:
        return dict(hit[1]), False
    row = await db.one("SELECT * FROM users WHERE id=?", tg.id)
    if row is not None:
        ucache[tg.id] = (time.time(), dict(row))
    if row is None:
        await db.exec(
            "INSERT INTO users(id, username, name, lang, joined, premium_until) VALUES (?,?,?,?,?,0) "
            "ON CONFLICT (id) DO NOTHING",
            tg.id, uname, name, None, now(),
        )
        row = await db.one("SELECT * FROM users WHERE id=?", tg.id)
        ucache[tg.id] = (time.time(), dict(row))
        return row, True
    if (row.get("username") or "") != uname or row.get("name") != name:
        await db.exec("UPDATE users SET username=?, name=? WHERE id=?", uname, name, tg.id)
        row["username"], row["name"] = uname, name
        ucache[tg.id] = (time.time(), dict(row))
    return row, False


async def record_referral(uid: int, code: str) -> None:
    """Yangi foydalanuvchi qaysi do'stning havolasi orqali kelganini yozadi."""
    try:
        ref = int(code)
        if ref == uid or not await db.one("SELECT id FROM users WHERE id=?", ref):
            return
        await db.exec(
            "INSERT INTO referrals(user_id, referrer, counted, created) VALUES (?,?,0,?) "
            "ON CONFLICT (user_id) DO NOTHING",
            uid, ref, now(),
        )
    except Exception:
        log.exception("referal yozilmadi")


async def credit_referral(bot: Bot, uid: int) -> None:
    """Do'st tilni tanlab, kanalga obuna bo'lgach hisoblanadi; REF_NEED tasiga 1 kun premium."""
    try:
        r = await db.one("SELECT referrer FROM referrals WHERE user_id=? AND counted=0", uid)
        if not r:
            return
        await db.exec("UPDATE referrals SET counted=1 WHERE user_id=?", uid)
        ref = r["referrer"]
        n = (await db.one("SELECT COUNT(*) AS c FROM referrals WHERE referrer=? AND counted=1", ref))["c"]
        row = await db.one("SELECT lang FROM users WHERE id=?", ref) or {}
        lg = row.get("lang") or "uz"
        if n % REF_NEED == 0:
            until = await grant(ref, 1)
            text = t(lg, "ref_bonus", n=n, until=fmt_dt(until))
        else:
            text = t(lg, "ref_joined", n=n % REF_NEED, need=REF_NEED)
        await bot.send_message(ref, text)
    except Exception:
        log.exception("referal hisoblanmadi")


async def ref_text(bot: Bot, uid: int, lang: str) -> str:
    n = (await db.one("SELECT COUNT(*) AS c FROM referrals WHERE referrer=? AND counted=1", uid))["c"]
    link = f"https://t.me/{await bot_username(bot)}?start=ref_{uid}"
    return t(lang, "ref_text", link=link, need=REF_NEED, n=n % REF_NEED, total=n)


async def group_wants(m: Message, bot: Bot) -> bool:
    """Guruhda xabar botga qaratilganmi: buyruq, @eslatma yoki botga javob."""
    if GROUP_AUTO:
        return True
    uname = (await bot_username(bot)).lower()
    text = (m.text or m.caption or "").strip()
    if text.startswith("/"):
        first = text.split()[0].lower()
        return "@" not in first or first.endswith("@" + uname)
    if "@" + uname in text.lower():
        return True
    r = m.reply_to_message
    return bool(r and r.from_user and (r.from_user.username or "").lower() == uname)


async def log_activity(event, uid: int) -> None:
    """Foydalanuvchi nima qilganini qisqacha yozib boradi (admin «Tekshiruv» uchun)."""
    try:
        if isinstance(event, Message):
            if event.text:
                kind, detail = "💬", event.text
            elif getattr(event, "successful_payment", None):
                kind, detail = "💳", "to'lov"
            else:
                names = ("photo", "video", "document", "voice", "audio", "video_note", "animation")
                kind = "📎 " + next((n for n in names if getattr(event, n, None)), "fayl")
                detail = event.caption or ""
        else:
            d = event.data or ""
            if d in ("noop",) or d.startswith("lang:"):
                return
            kind, detail = "🔘", d
        await db.exec(
            "INSERT INTO activity(user_id, ts, kind, detail) VALUES (?,?,?,?)",
            uid, now(), kind, (detail or "")[:200],
        )
    except Exception:
        log.exception("activity yozilmadi")


class Gate(BaseMiddleware):
    """Har bir xabar/tugma oldidan: foydalanuvchini yozadi, til va obunani tekshiradi."""

    async def __call__(self, handler, event, data):
        tg = data.get("event_from_user")
        if tg is None or tg.is_bot:
            return await handler(event, data)
        bot: Bot = data["bot"]
        is_msg = isinstance(event, Message)
        if is_msg and event.chat.type not in ("private", "group", "supergroup"):
            return
        if is_msg and event.chat.type != "private" and not await group_wants(event, bot):
            return  # guruhda faqat murojaat qilingan xabarlarga javob beramiz

        user, is_new = await touch_user(tg)
        admin = is_admin_user(tg)
        if is_new and is_msg and (event.text or "").startswith("/start ref_"):
            await record_referral(tg.id, event.text.split("ref_", 1)[1].strip())
        if is_new and not admin:
            uname = f" (@{tg.username})" if tg.username else ""
            await notify_admins(
                bot, f"🆕 Yangi foydalanuvchi\n👤 {esc(tg.full_name)}{esc(uname)}\n🆔 {cid(tg.id)}", html_mode=True
            )

        data["user"] = user
        data["lang"] = user["lang"] or "uz"
        data["is_admin"] = admin
        if not admin:
            spawn(log_activity(event, tg.id))

        # To'lov xabari hech qachon bloklanmasin (obuna/til tekshiruvisiz o'tadi)
        if is_msg and event.successful_payment:
            return await handler(event, data)

        if not user["lang"]:  # til tanlanmagan: avval til
            if is_msg and event.chat.type != "private":
                await event.answer(f"👉 https://t.me/{await bot_username(bot)}  — /start")
                return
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
    await credit_referral(m.bot, tg.id)
    uname = f" (@{tg.username})" if tg.username else ""
    await m.answer(
        t(lang, "welcome", name=esc(tg.full_name), uname=esc(uname), id=cid(tg.id)) + t(lang, "hint"),
        reply_markup=kb_main(lang, admin),
        parse_mode="HTML",
    )


@router.message(CommandStart())
async def start(m: Message, bot: Bot, lang: str, is_admin: bool):
    clear_flows(m.from_user.id)
    if m.chat.type != "private":
        await m.answer(t(lang, "group_hi", bot=await bot_username(bot)))
        return
    await send_welcome(m, m.from_user, lang, is_admin)


@router.message(Command("help"))
async def help_cmd(m: Message, lang: str, is_admin: bool):
    kb = kb_main(lang, is_admin) if m.chat.type == "private" else None
    await m.answer(t(lang, "help", limit=DAILY_LIMIT) + t(lang, "hint"), reply_markup=kb)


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
    ucache.pop(c.from_user.id, None)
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
        await credit_referral(bot, c.from_user.id)
        try:
            await c.message.delete()
        except Exception:
            pass
    else:
        await c.answer(t(lang, "sub_no"), show_alert=True)


@router.message(Command("profile"))
@router.message(F.text.in_(TXT["b_profile"]))
async def profile(m: Message, user: dict, lang: str, is_admin: bool):
    cap = await daily_cap(user, is_admin)
    usage = t(lang, "unlimited") if cap is None else f"{await used_today(user['id'])}/{cap}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "btn_ref"), callback_data="ref")],
            [InlineKeyboardButton(text=t(lang, "b_lang"), callback_data="chlang")],
        ]
    )
    await m.answer(
        t(lang, "profile", id=cid(user["id"]), name=esc(user["name"]), status=esc(status_text(lang, user, is_admin)), usage=usage),
        reply_markup=kb,
        parse_mode="HTML",
    )


# ---------------------------------------------------------------- premium (sotib olish)


async def show_premium(target: Message, user: dict, lang: str, admin: bool) -> None:
    if target.chat.type != "private":  # to'lov faqat shaxsiy chatda
        await target.answer(t(lang, "group_hi", bot=await bot_username(target.bot)))
        return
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
    days, amount = PLANS[plan]
    if PROVIDER_TOKEN:  # avtomatik to'lov (Click/Payme)
        plan_name = t(lang, "plan_" + plan)
        await c.message.answer_invoice(
            title=t(lang, "inv_title", plan=plan_name),
            description=t(lang, "inv_desc", plan=plan_name),
            payload=plan,
            provider_token=PROVIDER_TOKEN,
            currency="UZS",
            prices=[LabeledPrice(label=plan_name, amount=amount * 100)],  # tiyinda
        )
        return
    if not CARD_NUMBER:
        await c.message.answer(t(lang, "pay_unavailable"))
        return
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


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    if q.invoice_payload in PLANS:
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message="Tarif topilmadi / Plan not found")


@router.message(F.successful_payment)
async def paid(m: Message, bot: Bot, user: dict, lang: str):
    sp = m.successful_payment
    plan = sp.invoice_payload
    try:
        if await db.one("SELECT charge_id FROM payments WHERE charge_id=?", sp.telegram_payment_charge_id):
            return  # allaqachon hisobga olingan
        if plan not in PLANS:
            raise ValueError(f"noma'lum tarif: {plan}")
        await db.exec(
            "INSERT INTO payments(charge_id, user_id, plan, amount, created) VALUES (?,?,?,?,?) "
            "ON CONFLICT (charge_id) DO NOTHING",
            sp.telegram_payment_charge_id, user["id"], plan, sp.total_amount // 100, now(),
        )
        until = await grant(user["id"], PLANS[plan][0])
        await m.answer(t(lang, "order_ok_user", until=fmt_dt(until)))
        await notify_admins(
            bot,
            f"💳 Avtomatik to'lov qabul qilindi\n👤 {ufmt_h(user)}\n🆔 {cid(user['id'])}\n"
            f"💎 {L['uz']['plan_' + plan]} — {money(sp.total_amount // 100)} so'm\nTugash: {fmt_dt(until)}",
            html_mode=True,
        )
    except Exception as e:
        log.exception("to'lovni qayta ishlashda xatolik")
        await notify_admins(
            bot,
            f"⚠️ To'lov o'tdi, lekin premium yoqilmadi! Qo'lda bering.\n🆔 {cid(user['id'])}\n"
            f"Tarif: {plan}, summa: {sp.total_amount // 100}\nTo'lov ID: {cid(esc(sp.telegram_payment_charge_id))}\nXato: {esc(e)}",
            html_mode=True,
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
        f"🧾 Yangi to'lov cheki\n👤 {ufmt_h(user)}\n🆔 {cid(user['id'])}\n"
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
            await m.copy_to(aid, caption=caption, reply_markup=kb, parse_mode="HTML")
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
    await c.message.answer(
        f"✅ Tasdiqlandi. ID {cid(o['user_id'])} uchun premium: {fmt_dt(until)} gacha.", parse_mode="HTML"
    )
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
        f"🆘 Foydalanuvchi sizga murojaat qildi!\n\n👤 {esc(tg.full_name)}{esc(uname)}\n🆔 {cid(tg.id)}\n"
        f"🌐 Til: {lang}\n💎 {esc(status_text('uz', user, False))}{esc(hint)}"
    )
    if await notify_admins(bot, text, kb, html_mode=True):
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


@router.message(F.text == ADM_REVOKE)
async def admin_revoke(m: Message, is_admin: bool):
    if not is_admin:
        return
    admin_state[m.from_user.id] = {"step": "revoke"}
    await m.answer("🚫 Premiumni olib tashlash: foydalanuvchi ID raqami yoki @username yozing.")


async def find_user(q: str) -> dict | None:
    q = (q or "").strip()
    if q.isdigit():
        return await db.one("SELECT * FROM users WHERE id=?", int(q))
    return await db.one("SELECT * FROM users WHERE LOWER(username)=?", q.lstrip("@").lower())


async def revoke_prompt(target: Message, row: dict) -> None:
    if row["premium_until"] <= now():
        await target.answer(f"ℹ️ {ufmt_h(row)} ({cid(row['id'])}) da faol premium yo'q.", parse_mode="HTML")
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Ha, olib tashlash", callback_data=f"rvy:{row['id']}"),
                InlineKeyboardButton(text="❌ Yo'q", callback_data="rvn"),
            ]
        ]
    )
    await target.answer(
        f"👤 {ufmt_h(row)}\n🆔 {cid(row['id'])}\n💎 Premium — {fmt_dt(row['premium_until'])} gacha\n\n"
        "Premiumni hozir olib tashlaymizmi?",
        reply_markup=kb,
        parse_mode="HTML",
    )


async def admin_revoke_lookup(m: Message) -> None:
    row = await find_user(m.text)
    if not row:
        await m.answer("❌ Bunday foydalanuvchi topilmadi. Boshqa ID/username yozing yoki «🔙 Menyu» ni bosing.")
        return
    await revoke_prompt(m, row)


@router.callback_query(F.data.startswith("rv:"))
async def admin_rv(c: CallbackQuery, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    row = await db.one("SELECT * FROM users WHERE id=?", int(c.data.split(":", 1)[1]))
    await c.answer()
    if row:
        await revoke_prompt(c.message, row)


@router.callback_query(F.data.startswith("rvy:"))
async def admin_rvy(c: CallbackQuery, bot: Bot, is_admin: bool):
    if not is_admin:
        await c.answer("⛔", show_alert=True)
        return
    uid = int(c.data.split(":", 1)[1])
    row = await db.one("SELECT * FROM users WHERE id=?", uid)
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    if not row:
        await c.answer("Foydalanuvchi topilmadi", show_alert=True)
        return
    await revoke(uid)
    await c.answer("✅")
    await c.message.answer(f"✅ {ufmt_h(row)} ({cid(uid)}) ning premiumi olib tashlandi.", parse_mode="HTML")
    await tell_user(bot, uid, t(await user_lang(uid), "revoked_user"))
    admin_state.pop(c.from_user.id, None)


@router.callback_query(F.data == "rvn")
async def admin_rvn(c: CallbackQuery, is_admin: bool):
    await c.answer()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


@router.message(F.text == ADM_CHECK)
async def admin_check(m: Message, is_admin: bool):
    if not is_admin:
        return
    admin_state[m.from_user.id] = {"step": "check"}
    await m.answer("🔍 Tekshiruv: foydalanuvchi ID raqami yoki username yozing (masalan 123456789 yoki @bob).")


async def admin_check_user(m: Message) -> None:
    q = (m.text or "").strip()
    if q.isdigit():
        row = await db.one("SELECT * FROM users WHERE id=?", int(q))
    else:
        row = await db.one("SELECT * FROM users WHERE LOWER(username)=?", q.lstrip("@").lower())
    if not row:
        await m.answer("❌ Bunday foydalanuvchi topilmadi. Boshqa ID/username yozing yoki «🔙 Menyu» ni bosing.")
        return
    uid = row["id"]
    prem = f"Premium — {fmt_dt(row['premium_until'])} gacha" if row["premium_until"] > now() else "Oddiy"
    orders = await db.all("SELECT plan, status, created FROM orders WHERE user_id=? ORDER BY created DESC LIMIT 3", uid)
    ords = "\n".join(f"   • {o['plan']} — {o['status']} ({fmt_dt(o['created'])})" for o in orders) or "   yo'q"
    is_prem = row["premium_until"] > now()
    cap = await daily_cap(row, False)
    head = (
        f"👤 {ufmt_h(row)}\n🆔 {cid(uid)}\n🌐 Til: {esc(row['lang'] or '—')}\n📅 Qo'shilgan: {fmt_dt(row['joined'])}\n"
        f"💎 {prem}\n📊 Bugungi amallar: {await used_today(uid)}/{cap}\n🧾 So'nggi buyurtmalar:\n{ords}\n"
    )
    acts = await db.all("SELECT ts, kind, detail FROM activity WHERE user_id=? ORDER BY ts DESC LIMIT 25", uid)
    if acts:
        lines = [esc(f"{fmt_dt(a['ts'])} {a['kind']} {a['detail']}".rstrip()) for a in reversed(acts)]
        body = "\n📝 So'nggi harakatlar:\n" + "\n".join(lines)
    else:
        body = "\n📝 Yozuvlar yo'q (tarix bot yangilangandan keyin yozila boshlaydi)."
    await send_long(m, head + body, html_mode=True)
    kb = None
    if is_prem:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="🚫 Premiumni olib tashlash", callback_data=f"rv:{uid}")]]
        )
    await m.answer("Yana ID/username yozishingiz yoki «🔙 Menyu» ni bosishingiz mumkin.", reply_markup=kb)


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
        f"{'💎' if r['premium_until'] > now() else '▫️'} {cid(r['id'])} — {ufmt_h(r)}" for r in rows
    ]
    await m.answer("👥 So'nggi 20 foydalanuvchi (ID ni bossangiz nusxa olinadi):\n\n" + "\n".join(lines), parse_mode="HTML")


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
        f"👤 {ufmt_h(row)}\n🆔 {cid(row['id'])}\n💎 Hozirgi holat: {status}\n\nShu foydalanuvchiga premium berasizmi?",
        reply_markup=kb,
        parse_mode="HTML",
    )


async def _show_admin_plans(c: CallbackQuery, uid: int) -> None:
    row = await db.one("SELECT * FROM users WHERE id=?", uid)
    if not row:
        await c.answer("Foydalanuvchi topilmadi", show_alert=True)
        return
    await c.answer()
    await c.message.answer(
        f"💎 {ufmt_h(row)} (ID {cid(uid)})\nPremium muddatini tanlang:",
        reply_markup=admin_plans_kb(uid),
        parse_mode="HTML",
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
        f"✅ {ufmt_h(row)} (ID {cid(uid)}) ga {ADM_PLAN_LABEL[plan]} premium berildi "
        f"(kuniga {cap_for_days(PLANS[plan][0])} ta amal).\nTugash: {fmt_dt(until)}",
        parse_mode="HTML",
    )
    await tell_user(bot, uid, t(await user_lang(uid), "granted_user", until=fmt_dt(until)))
    admin_state.pop(c.from_user.id, None)


@router.callback_query(F.data == "noop")
async def noop(c: CallbackQuery):
    await c.answer()


# ---------------------------------------------------------------- fayl vazifalari (ekrandagi tugmalar)

items: dict[int, dict[int, dict]] = {}  # uid -> {message_id: fayl/matn ma'lumoti}

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
VID_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".3gp"}
AUD_EXT = {".mp3", ".ogg", ".oga", ".wav", ".m4a", ".aac", ".flac", ".opus"}
MAX_DOWNLOAD = 20 * 1024 * 1024  # Telegram bot qabul qila oladigan eng katta fayl
KEEP_SECONDS = 20 * 60  # yuklangan videoni keyingi tugmalar uchun saqlash muddati

# fayl turiga qarab ekranda chiqadigan tugmalar
ACTIONS = {
    "video": ["gif", "mp3", "circle", "stt", "song", "mute", "compress", "frame"],
    "image": ["pdf", "addimg", "resize", "sticker", "gray", "imgcomp", "rotate"],
    "pdf": ["pptx", "merge", "pdfimg", "pdftxt", "split"],
    "audio": ["stt", "song", "mp3"],
    "link": ["dl", "mp3", "song", "qr"],
    "text": ["song", "qr"],
}
FREE_ACTS = {"dl", "song", "mp3"}  # cheksiz: kunlik limitga kirmaydi
COLLECT_MODE = {"addimg": "img2pdf", "merge": "pdfmerge", "resize": "resize", "split": "split"}


def describe(m: Message) -> dict | None:
    """Xabardagi fayl turini aniqlaydi."""
    if m.photo:
        o = m.photo[-1]
        return {"kind": "image", "file_id": o.file_id, "ext": ".jpg", "size": o.file_size}
    if m.video:
        return {"kind": "video", "file_id": m.video.file_id, "ext": ".mp4", "size": m.video.file_size}
    if m.video_note:
        return {"kind": "video", "file_id": m.video_note.file_id, "ext": ".mp4", "size": m.video_note.file_size}
    if m.animation:
        return {"kind": "video", "file_id": m.animation.file_id, "ext": ".mp4", "size": m.animation.file_size}
    if m.voice:
        return {"kind": "audio", "file_id": m.voice.file_id, "ext": ".ogg", "size": m.voice.file_size}
    if m.audio:
        return {"kind": "audio", "file_id": m.audio.file_id, "ext": ".mp3", "size": m.audio.file_size}
    if m.document:
        d = m.document
        ext = Path(d.file_name or "").suffix.lower()
        mime = (d.mime_type or "").lower()
        if ext == ".pdf" or mime == "application/pdf":
            kind, e = "pdf", ".pdf"
        elif mime.startswith("image/") or ext in IMG_EXT:
            kind, e = "image", ext or ".jpg"
        elif mime.startswith("video/") or ext in VID_EXT:
            kind, e = "video", ext or ".mp4"
        elif mime.startswith("audio/") or ext in AUD_EXT:
            kind, e = "audio", ext or ".mp3"
        else:
            return None
        return {"kind": kind, "file_id": d.file_id, "ext": e, "size": d.file_size}
    return None


async def fetch(bot: Bot, item: dict, dest: Path, prefix: str = "") -> Path:
    path = dest / f"{prefix}{uuid.uuid4().hex[:10]}{item['ext']}"
    if item.get("path"):  # botning o'zi yuklagan video (serverda saqlangan)
        src = Path(item["path"])
        if not src.exists():
            raise RuntimeError("expired_file")
        await asyncio.to_thread(shutil.copy, src, path)
        return path
    await bot.download(item["file_id"], destination=path)
    return path


def remember(uid: int, mid: int, item: dict) -> None:
    d = items.setdefault(uid, {})
    d[mid] = item
    while len(d) > 30:
        d.pop(next(iter(d)))


def action_kb(lang: str, kind: str, mid: int, acts: list[str] | None = None) -> InlineKeyboardMarkup:
    btns = [
        InlineKeyboardButton(text=t(lang, "a_" + a), callback_data=f"a:{a}:{mid}")
        for a in (acts or ACTIONS[kind])
    ]
    return InlineKeyboardMarkup(inline_keyboard=[btns[i:i + 2] for i in range(0, len(btns), 2)])


def collect_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=t(lang, "b_done"), callback_data="fin"),
                InlineKeyboardButton(text=t(lang, "b_cancel"), callback_data="cx"),
            ]
        ]
    )


def prem_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t(lang, "limit_btn"), callback_data="showprem")]]
    )


# ---- GIF uchun alohida kunlik limit


LIMITED = {"gif": ("gif", GIF_DAILY, "gif_limit"), "circle": ("circle", CIRCLE_DAILY, "circle_limit")}


def special_key(act: str) -> str:
    return LIMITED[act][0] + ":" + today_key()


def gif_key() -> str:
    return special_key("gif")


async def special_allowed(target: Message, act: str, user: dict, lang: str, admin: bool) -> bool:
    if unlimited(user, admin):
        return True
    _, cap, msg = LIMITED[act]
    row = await db.one("SELECT n FROM daily_use WHERE user_id=? AND day=?", user["id"], special_key(act))
    if (row["n"] if row else 0) >= cap:
        await target.answer(t(lang, msg, n=cap), reply_markup=prem_kb(lang))
        return False
    return True


async def gif_allowed(target, user, lang, admin):
    return await special_allowed(target, "gif", user, lang, admin)


async def consume_special(act: str, user: dict, admin: bool) -> None:
    if unlimited(user, admin):
        return
    await db.exec(
        "INSERT INTO daily_use(user_id, day, n) VALUES (?,?,1) "
        "ON CONFLICT (user_id, day) DO UPDATE SET n = daily_use.n + 1",
        user["id"],
        special_key(act),
    )


async def consume_gif(user, admin):
    await consume_special("gif", user, admin)


# ---- band bo'lish, navbat (ko'p odam bir vaqtda ishlatganda bot qotmasligi uchun)

waiting = 0
busy_users: set[int] = set()


@asynccontextmanager
async def heavy(target: Message, lang: str):
    """Og'ir ish uchun joy oladi. Navbat juda uzun bo'lsa, yangi ishni rad etadi."""
    global waiting
    if waiting >= MAX_QUEUE:
        await target.answer(t(lang, "server_busy"))
        yield False
        return
    waiting += 1
    try:
        await HEAVY.acquire()
    finally:
        waiting -= 1
    try:
        yield True
    finally:
        HEAVY.release()


# ---- qo'shimcha ishchi funksiyalar (sinxron)


def img_gray(src: Path, out: Path) -> None:
    from PIL import Image, ImageOps

    ImageOps.exif_transpose(Image.open(src)).convert("L").save(out, "PNG")


def img_compress(src: Path, out: Path) -> None:
    from PIL import Image, ImageOps

    im = ImageOps.exif_transpose(Image.open(src))
    im.thumbnail((1600, 1600))
    im.convert("RGB").save(out, "JPEG", quality=70, optimize=True)


def img_rotate(src: Path, out: Path) -> None:
    from PIL import Image, ImageOps

    im = ImageOps.exif_transpose(Image.open(src))
    im.rotate(-90, expand=True).convert("RGB").save(out, "JPEG", quality=92)


def pdf_page_count(pdf: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(pdf)).pages)


def pdf_extract(pdf: Path, pages: list[int], out: Path) -> None:
    from pypdf import PdfReader, PdfWriter

    r = PdfReader(str(pdf))
    w = PdfWriter()
    for p in pages:
        w.add_page(r.pages[p - 1])
    with open(out, "wb") as fh:
        w.write(fh)


def pdf_to_images(pdf: Path, out_dir: Path, max_pages: int = 10) -> tuple[list[Path], int]:
    import fitz  # pymupdf

    doc = fitz.open(pdf)
    total = len(doc)
    paths = []
    for i, page in enumerate(doc):
        if i >= max_pages:
            break
        p = out_dir / f"sahifa_{i + 1}.png"
        page.get_pixmap(dpi=110).save(p)
        paths.append(p)
    return paths, total


def pdf_text(pdf: Path) -> str:
    import fitz  # pymupdf

    doc = fitz.open(pdf)
    return "\n\n".join(page.get_text() for page in doc).strip()


def parse_pages(text: str, n: int) -> list[int] | None:
    """'1-3', '2,5,7' kabi yozuvni sahifalar ro'yxatiga aylantiradi."""
    pages: list[int] = []
    for part in re.split(r"[,\s;]+", text.strip()):
        if not part:
            continue
        mt = re.fullmatch(r"(\d+)(?:[-–—](\d+))?", part)
        if not mt:
            return None
        a = int(mt.group(1))
        b = int(mt.group(2) or a)
        if a < 1 or b < a or b > n:
            return None
        pages.extend(range(a, b + 1))
    return pages[:300] or None


# ---- qo'shiq izlash (Deezer: bepul qidiruv + 30 soniyalik rasmiy namuna; Shazam: aniqlash)

_bot_username: str | None = None


async def bot_username(bot: Bot) -> str:
    global _bot_username
    if not _bot_username:
        _bot_username = (await bot.get_me()).username
    return _bot_username


async def http_json(url: str, params: dict | None = None, timeout: int = 10):
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
        async with s.get(url, params=params) as r:
            r.raise_for_status()
            return await r.json(content_type=None)


async def http_bytes(url: str, timeout: int = 20, limit: int = 8 * 1024 * 1024) -> bytes:
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
        async with s.get(url) as r:
            r.raise_for_status()
            data = await r.content.read(limit)
            return data


async def deezer_search(q: str, limit: int = 8) -> list[dict]:
    data = await http_json("https://api.deezer.com/search", {"q": q, "limit": limit})
    out = []
    for x in (data or {}).get("data", []):
        out.append(
            {
                "id": x["id"],
                "title": x.get("title", ""),
                "artist": (x.get("artist") or {}).get("name", ""),
                "duration": x.get("duration") or 0,
            }
        )
    return out


async def deezer_track(tid: str) -> dict | None:
    data = await http_json(f"https://api.deezer.com/track/{int(tid)}")
    if not data or data.get("error"):
        return None
    return {
        "id": data["id"],
        "title": data.get("title", ""),
        "artist": (data.get("artist") or {}).get("name", ""),
        "album": (data.get("album") or {}).get("title", ""),
        "preview": data.get("preview"),
        "link": data.get("link"),
    }


SHZ_PY = os.getenv("SHZ_PY", "/opt/shz/bin/python")
SHZ_WORKER = Path(__file__).with_name("shz_worker.py")


def shazam_available() -> bool:
    return Path(SHZ_PY).exists() and SHZ_WORKER.exists()


async def shazam_identify(src: Path, job: Path) -> dict | None:
    """Tovushdan qo'shiqni aniqlaydi (alohida muhitdagi shazamio orqali)."""
    if not shazam_available():
        return None
    sample = job / "sample.mp3"
    try:
        await run(
            "ffmpeg", "-y", "-i", src, "-vn", "-t", "25", "-ac", "1", "-ar", "44100",
            "-c:a", "libmp3lame", "-b:a", "128k", sample, timeout=90,
        )
        proc = await asyncio.create_subprocess_exec(
            SHZ_PY, str(SHZ_WORKER), str(sample),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), 90)
        data = json.loads(out.decode(errors="ignore").strip().splitlines()[-1])
        return data if data.get("title") else None
    except Exception as e:
        log.warning("Shazam aniqlay olmadi: %s", e)
        return None


def fmt_dur(sec: int) -> str:
    return f"{sec // 60}:{sec % 60:02d}"


async def handle_song(target: Message, bot: Bot, item: dict, job: Path, lang: str) -> bool:
    query = None
    found = None
    if item["kind"] == "text":
        query = item["text"].strip()
    else:
        if item["kind"] == "link":
            mt = URL_RE.search(item["text"])
            if not mt:
                await target.answer(t(lang, "bad_link"))
                return False
            src = await bg(ytdl, mt.group(0), job)
        else:
            src = await fetch(bot, item, job)
        found = await shazam_identify(src, job)
        if found:
            query = f"{found.get('artist') or ''} {found['title']}".strip()
        elif item["kind"] == "audio":
            # ovozli xabarda qo'shiq nomi aytilgan bo'lishi mumkin: matnga aylantirib izlaymiz
            query = (await bg(transcribe, src)).strip() or None
        elif not shazam_available():
            await target.answer(t(lang, "shz_off"))
            return False
    if not query:
        await target.answer(t(lang, "song_none"))
        return False
    try:
        results = await deezer_search(query[:100])
    except Exception:
        log.exception("Deezer qidiruvi xatolik")
        await target.answer(t(lang, "song_unavailable"))
        return False
    if not results:
        await target.answer(t(lang, "song_none"))
        return False
    results = results[:8]
    lines = "\n".join(
        f"{i}. {r['title']} — {r['artist']}" + (f" ({fmt_dur(r['duration'])})" if r["duration"] else "")
        for i, r in enumerate(results, 1)
    )
    btns = [InlineKeyboardButton(text=str(i), callback_data=f"sg:{r['id']}") for i, r in enumerate(results, 1)]
    kb = InlineKeyboardMarkup(inline_keyboard=[btns[i:i + 4] for i in range(0, len(btns), 4)])
    if found:
        name = f"{found.get('artist') or ''} — {found['title']}".strip(" —")
        head = t(lang, "song_found", name=name, lines=lines)
    else:
        head = t(lang, "song_results", q=query[:60], lines=lines)
    await target.answer(head, reply_markup=kb)
    return True


@router.callback_query(F.data.startswith("sg:"))
async def on_song_pick(c: CallbackQuery, lang: str):
    await c.answer()
    try:
        tr = await deezer_track(c.data.split(":", 1)[1])
    except Exception:
        log.exception("Deezer track xatolik")
        tr = None
    if not tr:
        await c.message.answer(t(lang, "song_unavailable"))
        return
    q = quote(f"{tr['artist']} {tr['title']}")
    rows = []
    if tr.get("link"):
        rows.append([InlineKeyboardButton(text="🎧 Deezer", url=tr["link"])])
    rows.append(
        [
            InlineKeyboardButton(text="▶️ YouTube", url=f"https://www.youtube.com/results?search_query={q}"),
            InlineKeyboardButton(text="🟢 Spotify", url=f"https://open.spotify.com/search/{q}"),
        ]
    )
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    caption = t(lang, "song_caption", title=tr["title"], artist=tr["artist"], album=tr["album"] or "—")
    if tr.get("preview"):
        tmpdir = Path(tempfile.mkdtemp(prefix="song_"))
        try:
            data = await http_bytes(tr["preview"])
            f = tmpdir / "preview.mp3"
            f.write_bytes(data)
            await c.message.answer_audio(
                FSInputFile(f, filename=f"{tr['artist']} - {tr['title']} (30s).mp3"),
                title=tr["title"],
                performer=tr["artist"],
                caption=caption,
                reply_markup=kb,
            )
            return
        except Exception:
            log.exception("Namunani yuborib bo'lmadi")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    await c.message.answer(caption + t(lang, "song_nopreview"), reply_markup=kb)


# ---- vazifalarning o'zi


async def do_convert(act: str, src: Path, job: Path, target: Message, lang: str) -> bool:
    if act == "mp3":
        out = job / "audio.mp3"
        await run("ffmpeg", "-y", "-i", src, "-vn", "-c:a", "libmp3lame", "-q:a", "2", out)
        await target.answer_audio(FSInputFile(out, filename="audio.mp3"))
        return True
    if act == "stt":
        text = await bg(transcribe, src)
        if not text:
            await target.answer(t(lang, "no_speech"))
            return False
        await send_long(target, text)
        return True
    if act == "pptx":
        if src.suffix.lower() != ".pdf":
            await target.answer(t(lang, "only_pdf"))
            return False
        out = job / "slayd.pptx"
        await bg(pdf_to_pptx, src, out)
        await target.answer_document(FSInputFile(out))
        return True
    if act == "circle":
        out = job / "circle.mp4"
        await run(
            "ffmpeg", "-y", "-t", "60", "-i", src,
            "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale=384:384",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", out,
        )
        await target.answer_video_note(FSInputFile(out), length=384)
        return True
    if act == "sticker":
        out = job / "sticker.webp"
        await asyncio.to_thread(make_sticker, src, out)
        await target.answer_sticker(FSInputFile(out))
        return True
    if act == "gif":
        out = job / "anim.mp4"
        await run(
            "ffmpeg", "-y", "-t", "10", "-i", src, "-an",
            "-vf", "fps=15,scale=480:-2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", out,
        )
        await target.answer_animation(FSInputFile(out))
        return True
    if act == "pdf":
        out = job / "rasm.pdf"
        await asyncio.to_thread(images_to_pdf, [src], out)
        await target.answer_document(FSInputFile(out))
        return True
    if act == "mute":
        out = job / "ovozsiz.mp4"
        try:
            await run("ffmpeg", "-y", "-i", src, "-an", "-c:v", "copy", "-movflags", "+faststart", out)
        except RuntimeError:
            await run(
                "ffmpeg", "-y", "-i", src, "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out,
            )
        await target.answer_video(FSInputFile(out), supports_streaming=True)
        return True
    if act == "compress":
        out = job / "kichik.mp4"
        await run(
            "ffmpeg", "-y", "-i", src, "-vf", "scale='min(854,iw)':-2",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", out,
        )
        if out.stat().st_size > MAX_SEND:
            await target.answer(t(lang, "vid_big"))
            return False
        await target.answer_video(FSInputFile(out), supports_streaming=True)
        return True
    if act == "frame":
        out = job / "kadr.jpg"
        for ss in ("1", "0"):
            try:
                await run("ffmpeg", "-y", "-ss", ss, "-i", src, "-frames:v", "1", "-q:v", "2", out, timeout=60)
            except RuntimeError:
                continue
            if out.exists() and out.stat().st_size > 0:
                break
        else:
            raise RuntimeError("Kadr olib bo'lmadi")
        await target.answer_photo(FSInputFile(out))
        return True
    if act == "gray":
        out = job / "oq_qora.png"
        await asyncio.to_thread(img_gray, src, out)
        await target.answer_document(FSInputFile(out))
        return True
    if act == "imgcomp":
        out = job / "kichik.jpg"
        await asyncio.to_thread(img_compress, src, out)
        await target.answer_document(FSInputFile(out))
        return True
    if act == "rotate":
        out = job / "burilgan.jpg"
        await asyncio.to_thread(img_rotate, src, out)
        await target.answer_document(FSInputFile(out))
        return True
    if act == "pdfimg":
        paths, total = await bg(pdf_to_images, src, job)
        for p in paths:
            await target.answer_document(FSInputFile(p))
        if total > len(paths):
            await target.answer(t(lang, "pdf_pages_cut", n=len(paths)))
        return True
    if act == "pdftxt":
        text = await bg(pdf_text, src)
        if not text:
            await target.answer(t(lang, "no_text"))
            return False
        if len(text) <= 4000:
            await target.answer(text)
        else:
            out = job / "matn.txt"
            out.write_text(text, encoding="utf-8")
            await target.answer_document(FSInputFile(out))
        return True
    return False


async def do_qr(target: Message, text: str, job: Path) -> bool:
    out = job / "qr.png"
    await asyncio.to_thread(make_qr, text, out)
    await target.answer_photo(FSInputFile(out))
    return True


async def do_dl(target: Message, bot: Bot, uid: int, text: str, job: Path, lang: str) -> bool:
    mt = URL_RE.search(text)
    if not mt:
        await target.answer(t(lang, "bad_link"))
        return False
    path = await bg(ytdl, mt.group(0), job)
    if path.stat().st_size > MAX_SEND:
        await target.answer(t(lang, "vid_big"))
        return False
    # videoni keyingi tugmalar (dumaloq video, qo'shiq izlash) uchun vaqtincha saqlab qo'yamiz
    keep = Path(tempfile.mkdtemp(prefix="keep_"))
    kept = keep / f"video{path.suffix or '.mp4'}"
    shutil.move(str(path), str(kept))
    asyncio.get_running_loop().call_later(KEEP_SECONDS, shutil.rmtree, keep, True)
    uname = await bot_username(bot)
    caption = f'🤖 <a href="https://t.me/{uname}">{BOT_NAME}</a>'
    sent = await target.answer_video(
        FSInputFile(kept), supports_streaming=True, caption=caption, parse_mode="HTML"
    )
    remember(uid, sent.message_id, {"kind": "video", "path": str(kept), "ext": kept.suffix})
    try:
        await sent.edit_reply_markup(
            reply_markup=action_kb(lang, "video", sent.message_id, acts=["circle", "song", "mp3"])
        )
    except Exception:
        log.warning("Tugmalarni qo'shib bo'lmadi")
    return True


async def do_resize(
    m: Message, st: dict, w: int, h: int, fmt: str | None, user: dict, lang: str, admin: bool
) -> None:
    if not (1 <= w <= 5000 and 1 <= h <= 5000):
        await m.answer(t(lang, "size_range"))
        return
    if not await check_limit(m, user, lang, admin):
        return
    out = await asyncio.to_thread(resize_image, st["img"], w, h, fmt, st["dir"])
    await m.answer_document(FSInputFile(out), caption=f"{w}x{h}")
    out.unlink(missing_ok=True)
    await consume(user, admin)


async def finish_collect(target: Message, uid: int, user: dict, lang: str, admin: bool) -> None:
    st = state.get(uid)
    if not st or st["mode"] not in ("img2pdf", "pdfmerge"):
        await target.answer(t(lang, "no_collect"))
        return
    if not st["files"]:
        await target.answer(t(lang, "no_files"))
        return
    if not await check_limit(target, user, lang, admin):
        return
    wait = await target.answer(t(lang, "wait"))
    try:
        if st["mode"] == "img2pdf":
            out, fn = st["dir"] / "rasmlar.pdf", images_to_pdf
        else:
            out, fn = st["dir"] / "birlashgan.pdf", merge_pdfs
        async with heavy(target, lang) as slot:
            if not slot:
                return
            await bg(fn, st["files"], out)
        await target.answer_document(FSInputFile(out))
        await consume(user, admin)
        reset(uid)
    except Exception as e:
        log.exception("finish_collect xatolik")
        await target.answer(friendly_error(lang, e))
    finally:
        try:
            await wait.delete()
        except Exception:
            pass


def friendly_error(lang: str, e: Exception) -> str:
    msg = str(e)
    if "expired_file" in msg:
        return t(lang, "expired")
    if "too big" in msg.lower():
        msg = t(lang, "file_big")
    return t(lang, "err", e=msg[:300])


# ---- ekrandagi tugmalar (callback)


@router.callback_query(F.data.startswith("a:"))
async def on_action(c: CallbackQuery, bot: Bot, user: dict, lang: str, is_admin: bool):
    try:
        _, act, mid_s = c.data.split(":")
        mid = int(mid_s)
    except ValueError:
        await c.answer()
        return
    uid = c.from_user.id
    item = items.get(uid, {}).get(mid)
    if not item:
        await c.answer(t(lang, "expired"), show_alert=True)
        return
    await c.answer()
    target = c.message

    if uid in busy_users:
        await target.answer(t(lang, "busy"))
        return

    # bir nechta fayl yig'iladigan yoki qo'shimcha ma'lumot (o'lcham, sahifalar) so'raladigan vazifalar
    if act in COLLECT_MODE:
        mode = COLLECT_MODE[act]
        st = new_state(uid, mode)
        try:
            path = await fetch(bot, item, st["dir"], prefix="000_")
            if mode == "split":
                st["pages"] = await bg(pdf_page_count, path)
        except Exception as e:
            log.exception("fetch xatolik")
            reset(uid)
            await target.answer(friendly_error(lang, e))
            return
        if mode == "resize":
            st["img"] = path
            await target.answer(t(lang, "img_got"))
        elif mode == "split":
            st["img"] = path
            await target.answer(t(lang, "split_ask", n=st["pages"]))
        else:
            st["files"].append(path)
            await target.answer(t(lang, "got_n", n=1, done=t(lang, "b_done")), reply_markup=collect_kb(lang))
        return

    prem_active = user["premium_until"] > now()
    special = act in LIMITED and not prem_active and not is_admin  # GIF/dumaloq: bepul foydalanuvchiga alohida limit
    free = act in FREE_ACTS or (act in LIMITED and is_admin)  # cheksiz
    if not free and not special and not await check_limit(target, user, lang, is_admin):
        return
    if special and not await special_allowed(target, act, user, lang, is_admin):
        return

    busy_users.add(uid)
    wait = await target.answer(t(lang, "wait_dl" if act == "dl" else "wait"))
    job = Path(tempfile.mkdtemp(prefix=f"job{uid}_"))
    try:
        ok = False
        if act == "qr" and item["kind"] in ("text", "link"):
            ok = await do_qr(target, item["text"], job)
        else:
            async with heavy(target, lang) as slot:
                if slot:
                    if act == "dl":
                        ok = await do_dl(target, bot, uid, item["text"], job, lang)
                    elif act == "song":
                        ok = await handle_song(target, bot, item, job, lang)
                    elif act == "mp3" and item["kind"] == "link":
                        mt = URL_RE.search(item["text"])
                        if not mt:
                            await target.answer(t(lang, "bad_link"))
                        else:
                            src = await bg(ytdl, mt.group(0), job)
                            ok = await do_convert("mp3", src, job, target, lang)
                    else:
                        src = await fetch(bot, item, job)
                        ok = await do_convert(act, src, job, target, lang)
        if ok:
            if special:
                await consume_special(act, user, is_admin)
            elif not free:
                await consume(user, is_admin)
    except Exception as e:
        log.exception("on_action xatolik")
        await target.answer(friendly_error(lang, e))
    finally:
        busy_users.discard(uid)
        shutil.rmtree(job, ignore_errors=True)
        try:
            await wait.delete()
        except Exception:
            pass


@router.callback_query(F.data == "fin")
async def on_fin(c: CallbackQuery, user: dict, lang: str, is_admin: bool):
    await c.answer()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await finish_collect(c.message, c.from_user.id, user, lang, is_admin)


@router.callback_query(F.data == "cx")
async def on_cancel(c: CallbackQuery, lang: str, is_admin: bool):
    clear_flows(c.from_user.id)
    await c.answer()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await c.message.answer(t(lang, "cancelled"), reply_markup=kb_main(lang, is_admin))


@router.message(Command("invite"))
async def invite_cmd(m: Message, bot: Bot, lang: str):
    if m.chat.type != "private":
        await m.answer(t(lang, "group_hi", bot=await bot_username(bot)))
        return
    await m.answer(await ref_text(bot, m.from_user.id, lang))


@router.callback_query(F.data == "ref")
async def on_ref(c: CallbackQuery, bot: Bot, lang: str):
    await c.answer()
    await c.message.answer(await ref_text(bot, c.from_user.id, lang))


@router.callback_query(F.data == "chlang")
async def on_change_lang(c: CallbackQuery, lang: str):
    await c.answer()
    await c.message.answer(t(lang, "choose_lang"), reply_markup=lang_kb())


@router.callback_query(F.data.startswith("rn:"))
async def on_renew(c: CallbackQuery, user: dict, lang: str, is_admin: bool):
    """Premium tugagach: «Qayta olasizmi?» → Ha / Yo'q."""
    await c.answer()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    if c.data.endswith(":y"):
        await show_premium(c.message, user, lang, is_admin)
    else:
        await c.message.answer(t(lang, "renew_no"), reply_markup=kb_main(lang, is_admin))


# ---------------------------------------------------------------- guruhlar: /menu va kanal reaksiyalari


async def menu_for(src: Message, reply_to: Message, uid: int, lang: str) -> bool:
    """src xabari (fayl, matn yoki link) uchun tugmalarni reply_to ga javoban ko'rsatadi."""
    item = describe(src)
    if item:
        if item.get("size") and item["size"] > MAX_DOWNLOAD:
            await reply_to.answer(t(lang, "file_big"))
            return True
    else:
        txt = (src.text or src.caption or "").strip()
        if not txt:
            return False
        item = {"kind": "link" if URL_RE.search(txt) else "text", "text": txt}
    mid = src.message_id
    remember(uid, mid, item)
    await reply_to.reply(t(lang, "pick"), reply_markup=action_kb(lang, item["kind"], mid))
    return True


@router.message(Command("menu"))
async def menu_cmd(m: Message, lang: str):
    r = m.reply_to_message
    if not r or not await menu_for(r, m, m.from_user.id, lang):
        await m.answer(t(lang, "menu_hint"))


@router.channel_post()
async def on_channel_post(m: Message, bot: Bot):
    """Bot kanalda admin bo'lsa, har bir yangi postga reaksiya qo'yadi."""
    try:
        from aiogram.types import ReactionTypeEmoji

        await bot.set_message_reaction(
            chat_id=m.chat.id,
            message_id=m.message_id,
            reaction=[ReactionTypeEmoji(emoji=random.choice(REACTIONS))],
        )
    except Exception as e:
        log.warning("Reaksiya qo'yib bo'lmadi (%s): %s", m.chat.id, e)


# ---------------------------------------------------------------- matn


@router.message(F.text & ~F.text.startswith("/"))
async def on_text(m: Message, bot: Bot, user: dict, lang: str, is_admin: bool):
    uid = m.from_user.id
    private = m.chat.type == "private"
    ast = admin_state.get(uid) if private else None
    if is_admin and ast and ast.get("step") == "ask_id":
        await admin_got_id(m)
        return
    if is_admin and ast and ast.get("step") == "check":
        await admin_check_user(m)
        return
    if is_admin and ast and ast.get("step") == "revoke":
        await admin_revoke_lookup(m)
        return
    if private and uid in pending_receipt:
        await m.answer(t(lang, "send_receipt"))
        return
    text = m.text
    st = state.get(uid)
    try:
        if not private:
            uname = await bot_username(bot)
            r = m.reply_to_message
            clean = re.sub("@" + re.escape(uname), "", m.text, flags=re.I).strip()
            # «@bot» deb boshqa xabarga javob berilsa: o'sha xabar ustida ishlaymiz
            if r and not (r.from_user and r.from_user.is_bot) and not clean:
                if await menu_for(r, m, uid, lang):
                    return
            text = clean or m.text
        if st and st["mode"] == "resize":
            mt = SIZE_RE.match(text)
            if mt:
                await do_resize(m, st, int(mt.group(1)), int(mt.group(2)), mt.group(3), user, lang, is_admin)
                return
            reset(uid)  # o'lcham emas: oddiy matn sifatida davom etamiz
        elif st and st["mode"] == "split":
            pages = parse_pages(text, st["pages"])
            if not pages:
                await m.answer(t(lang, "bad_pages", n=st["pages"]))
                return
            if not await check_limit(m, user, lang, is_admin):
                return
            out = st["dir"] / "sahifalar.pdf"
            await bg(pdf_extract, st["img"], pages, out)
            await m.answer_document(FSInputFile(out))
            await consume(user, is_admin)
            reset(uid)
            return
        elif st and st["mode"] in ("img2pdf", "pdfmerge"):
            await m.answer(t(lang, "need_file"), reply_markup=collect_kb(lang))
            return
        kind = "link" if URL_RE.search(text) else "text"
        remember(uid, m.message_id, {"kind": kind, "text": text})
        await m.reply(t(lang, "pick"), reply_markup=action_kb(lang, kind, m.message_id))
    except Exception as e:
        log.exception("on_text xatolik")
        await m.answer(friendly_error(lang, e))


# ---------------------------------------------------------------- fayllar


@router.message(F.photo | F.video | F.document | F.voice | F.audio | F.video_note | F.animation)
async def on_media(m: Message, bot: Bot, user: dict, lang: str, is_admin: bool):
    uid = m.from_user.id
    plan = pending_receipt.get(uid) if m.chat.type == "private" else None
    if plan:
        await handle_receipt(m, user, lang, plan)
        return

    item = describe(m)
    st = state.get(uid)
    try:
        # bir nechta fayl yig'ilmoqda (rasm → PDF yoki PDF birlashtirish)
        if st and st["mode"] in ("img2pdf", "pdfmerge"):
            need = "image" if st["mode"] == "img2pdf" else "pdf"
            if not item or item["kind"] != need:
                await m.answer(t(lang, "only_pdf" if need == "pdf" else "not_file"), reply_markup=collect_kb(lang))
                return
            if item.get("size") and item["size"] > MAX_DOWNLOAD:
                await m.answer(t(lang, "file_big"), reply_markup=collect_kb(lang))
                return
            path = await fetch(bot, item, st["dir"], prefix=f"{len(st['files']):03d}_")
            st["files"].append(path)
            st["t"] = time.time()
            await m.answer(
                t(lang, "got_n", n=len(st["files"]), done=t(lang, "b_done")), reply_markup=collect_kb(lang)
            )
            return

        if not item:
            await m.answer(t(lang, "not_file"))
            return
        if item.get("size") and item["size"] > MAX_DOWNLOAD:
            await m.answer(t(lang, "file_big"))
            return
        if st:
            reset(uid)

        # rasmga izoh sifatida o'lcham yozilgan bo'lsa (masalan 360x600), darrov o'zgartiramiz
        if item["kind"] == "image":
            mt = SIZE_RE.match(m.caption or "")
            if mt:
                st = new_state(uid, "resize")
                st["img"] = await fetch(bot, item, st["dir"])
                await do_resize(m, st, int(mt.group(1)), int(mt.group(2)), mt.group(3), user, lang, is_admin)
                return

        remember(uid, m.message_id, item)
        await m.reply(t(lang, "pick"), reply_markup=action_kb(lang, item["kind"], m.message_id))
    except Exception as e:
        log.exception("on_media xatolik")
        await m.answer(friendly_error(lang, e))


# ---------------------------------------------------------------- fon vazifalari

last_reminded: dict[int, float] = {}
REMIND_AFTER = 15 * 60  # 15 daqiqa


async def reminder_loop(bot: Bot) -> None:
    """Tasdiqlanmagan to'lovlarni adminga qayta eslatadi."""
    while True:
        try:
            await asyncio.sleep(60)
            rows = await db.all(
                "SELECT * FROM orders WHERE status='pending' AND created<? AND created>?",
                now() - REMIND_AFTER,
                now() - 3 * 86400,
            )
            for o in rows:
                if time.time() - last_reminded.get(o["id"], 0) < REMIND_AFTER:
                    continue
                u = await db.one("SELECT * FROM users WHERE id=?", o["user_id"]) or {"name": "?", "username": ""}
                mins = (now() - o["created"]) // 60
                kb = InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"oa:{o['id']}"),
                            InlineKeyboardButton(text="❌ Rad etish", callback_data=f"or:{o['id']}"),
                        ]
                    ]
                )
                text = (
                    f"⏰ Eslatma: tasdiqlanmagan to'lov bor ({mins} daqiqa)\n"
                    f"👤 {ufmt_h(u)}\n🆔 {cid(o['user_id'])}\n"
                    f"💎 {L['uz']['plan_' + o['plan']]} — {money(o['amount'])} so'm\n#{o['id']}"
                )
                if await notify_admins(bot, text, kb, html_mode=True):
                    last_reminded[o["id"]] = time.time()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("reminder_loop xatolik")


async def expiry_loop(bot: Bot) -> None:
    """Premium muddati tugaganlarga bir marta «Qayta olasizmi?» deb yozadi."""
    while True:
        try:
            await asyncio.sleep(300)
            rows = await db.all(
                "SELECT u.id AS id, u.lang AS lang, u.premium_until AS until FROM users u "
                "LEFT JOIN expiry_notified e ON e.user_id=u.id AND e.until=u.premium_until "
                "WHERE u.premium_until>0 AND u.premium_until<? AND e.user_id IS NULL LIMIT 50",
                now(),
            )
            for r in rows:
                lg = r["lang"] or "uz"
                kb = InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(text=t(lg, "btn_yes"), callback_data="rn:y"),
                            InlineKeyboardButton(text=t(lg, "btn_no"), callback_data="rn:n"),
                        ]
                    ]
                )
                try:
                    await bot.send_message(r["id"], t(lg, "exp_msg"), reply_markup=kb)
                except Exception as e:
                    log.warning("Premium tugagani haqida yozib bo'lmadi (%s): %s", r["id"], e)
                await db.exec(
                    "INSERT INTO expiry_notified(user_id, until) VALUES (?,?) "
                    "ON CONFLICT (user_id, until) DO NOTHING",
                    r["id"], r["until"],
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("expiry_loop xatolik")


async def janitor_loop() -> None:
    """Eskirgan vaqtinchalik holatlarni tozalaydi (xotira va disk to'lib qolmasligi uchun)."""
    while True:
        try:
            await asyncio.sleep(300)
            for uid, st in list(state.items()):
                if time.time() - st.get("t", time.time()) > 1800:
                    reset(uid)
            await db.exec("DELETE FROM activity WHERE ts<?", now() - 30 * 86400)
            if len(items) > 1000:
                for uid in list(items)[:500]:
                    items.pop(uid, None)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("janitor_loop xatolik")


# ---------------------------------------------------------------- ishga tushirish


async def set_commands(bot: Bot) -> None:
    names = {
        "uz": [("start", "Botni ishga tushirish"), ("help", "Yordam"), ("premium", "Premium"),
               ("profile", "Profil"), ("menu", "Javob berilgan xabar uchun tugmalar"), ("invite", "Do'st taklif qilish"), ("lang", "Tilni o'zgartirish")],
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
    bg_tasks = [  # noqa: F841 (havolalar saqlanadi)
        asyncio.create_task(reminder_loop(bot)),
        asyncio.create_task(expiry_loop(bot)),
        asyncio.create_task(janitor_loop()),
    ]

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

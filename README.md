# Uz Mono bot

Ko'p vazifali Telegram bot: QR, MP3, ovoz→matn, link→video, rasm→PDF, PDF birlashtirish, PDF→PPTX,
rasm o'lchami, dumaloq video, stiker, GIF. Kunlik limit, premium, admin panel, 3 til (uz/ru/en), majburiy obuna.

## Render'da sozlash (Environment Variables)

| Nomi | Qiymati | Majburiy |
|---|---|---|
| `BOT_TOKEN` | BotFather tokeni | ha |
| `DATABASE_URL` | Neon yoki Supabase bazasi havolasi (pastga qarang) | ha (aks holda premium ro'yxati yo'qoladi) |
| `CARD_NUMBER` | to'lov kartasi raqami (16 xonali) | ha (premium sotish uchun) |
| `CARD_HOLDER` | karta egasi ismi | yo'q |
| `ADMIN_USERNAME` | `u7bbek` (standart) | yo'q |
| `ADMIN_ID` | admin raqamli ID (xavfsizroq) | yo'q |
| `CHANNEL` | `@duelum` (standart) | yo'q |
| `DAILY_LIMIT` | `5` (standart) | yo'q |
| `WHISPER_MODEL` | `tiny` (bepul serverda) | tavsiya |

**Karta raqamini kodga yozmang**, faqat `CARD_NUMBER` ga qo'ying. Karta amal qilish muddati (srok) umuman kerak emas.

## Bepul baza (Neon)
1. neon.tech → ro'yxatdan o'ting → yangi Project oching.
2. "Connection string" ni nusxalang (`postgresql://...`).
3. Render'da `DATABASE_URL` ga qo'ying. Jadvallar bot ishga tushganda o'zi yaratiladi.

## Birinchi ishga tushirishdan keyin
1. **Admin** (`@u7bbek`) botga `/start` bossin — bot adminni shunda taniydi va xabarlarni unga yuboradi.
2. Botni `@duelum` kanaliga **administrator** qilib qo'shing (majburiy obuna ishlashi uchun).
3. Admin ID'ni botdan ko'rib `ADMIN_ID` ga qo'ysangiz, username almashsa ham xavfsiz bo'ladi.

## Premium qanday ishlaydi
- Oddiy foydalanuvchi: kuniga 5 ta amal (barcha vazifalar birgalikda). Premium va admin uchun cheksiz.
- Narxlar: 1 kun — 5 000, 1 hafta — 20 000, 1 oy — 50 000 so'm (`PLANS` ni bot.py'da o'zgartirish mumkin).
- Foydalanuvchi tarif tanlaydi → bot karta raqamini ko'rsatadi → foydalanuvchi chek yuboradi →
  adminga chek keladi (✅/❌) → admin tasdiqlaganda premium avtomatik yoqiladi.
- Admin panel: 💎 Premium berish (ID → tasdiqlash → muddat), 📊 Statistika, 👥 Foydalanuvchilar.

## Lokal ishga tushirish
```
pip install -r requirements.txt
export BOT_TOKEN=... CARD_NUMBER=...
python bot.py
```
ffmpeg o'rnatilgan bo'lishi kerak. `DATABASE_URL` berilmasa `bot.db` (SQLite) fayli ishlatiladi.

## Cheklovlar
- Bot 20 MB gacha fayl qabul qiladi, 50 MB gacha yuboradi.
- PDF → PPTX: har sahifa rasm sifatida qo'yiladi, ko'pi bilan 40 sahifa.
- Link → video: YouTube/Instagram qoidalari va mualliflik huquqiga rioya qiling; `pip install -U yt-dlp` qilib turing.

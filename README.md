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
| `PROVIDER_TOKEN` | Click/Payme to'lov tokeni (bo'lsa premium **avtomatik** yoqiladi) | yo'q |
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

## Avtomatik to'lov (Click/Payme)
`PROVIDER_TOKEN` kiritilsa, tarif tanlanganda bot Telegram to'lov oynasini ochadi; to'lov o'tishi bilan
premium **avtomatik** yoqiladi (admin tasdiqlashi shart emas, karta raqami ko'rinmaydi). Token yo'q bo'lsa,
chek yuborish va admin tasdiqlash usuli ishlaydi.
Token olish: avval Click yoki Payme'da sotuvchi (merchant) akkaunt oching → BotFather → `/mybots` → botni tanlang →
Payments → Click/Payme → ulang → berilgan token'ni Render'da `PROVIDER_TOKEN` ga qo'ying.

## Menyu (ekrandagi tugmalar)
Pastdagi menyuda: 💎 Premium, 👤 Profil, 🆘 Adminga murojaat (+ admin uchun 🛠 Admin). Tilni o'zgartirish — Profil xabari tagidagi 🌐 tugma yoki /lang.
Foydalanuvchi **fayl yoki matn yuborsa**, bot xabar ostida mos tugmalarni chiqaradi:
- video → 🎞 GIF, 🎵 MP3, ⭕ Dumaloq video, 🎤 Matnga aylantirish
- rasm → 📄 PDF, ➕ Yana rasm qo'shish, 📐 O'lcham, 🙂 Stiker (rasmga izoh qilib `360x600` yozilsa darrov o'lchamni o'zgartiradi)
- PDF → 📊 PPTX, 📎 PDF birlashtirish
- ovozli xabar/audio → 🎤 Matnga aylantirish, 🎵 MP3
- link → ⬇️ Videoni yuklash, 🔳 QR kod; oddiy matn → 🔳 QR kod

## Limitlar
- Oddiy foydalanuvchi: kuniga `DAILY_LIMIT` (5) ta amal; GIF esa alohida, kuniga `GIF_DAILY` (1) ta. Premium va admin uchun cheksiz.

## Tasdiqlanmagan to'lov eslatmasi
Chek yuborilib, 15 daqiqa ichida tasdiqlanmasa, bot adminga ✅/❌ tugmalari bilan qayta eslatadi
(har 15 daqiqada, 3 kungacha yoki hal qilinguncha).


## Yangi imkoniyatlar
- Video: GIF, MP3, dumaloq video, matnga aylantirish, 🎵 qo'shiq izlash, 🔇 ovozsiz, 🗜 kichraytirish, 🖼 kadr.
- Rasm: PDF, bir nechta rasm → PDF, o'lcham, stiker, ⚫ oq-qora, 🗜 kichraytirish, 🔄 burish.
- PDF: PPTX, birlashtirish, 🖼 rasmlarga, 📝 matn olish, ✂️ sahifa ajratish.
- Ovozli xabar/audio: matnga aylantirish, 🎵 qo'shiq izlash, MP3.
- Link yuborilsa video yuklanadi, tagida bot havolasi, ostida ⭕ Dumaloq video va 🎵 Qo'shiq izlash tugmalari chiqadi.
- 🎵 Qo'shiq izlash: Deezer orqali qidiradi, raqam tanlansa 30 soniyalik rasmiy namuna + Deezer/YouTube/Spotify tugmalari. To'liq qo'shiq yuklab berilmaydi (mualliflik huquqi). Videodagi qo'shiqni aniqlash shazamio orqali (o'rnatilmasa o'chiq turadi).
- Premium tugaganda bot foydalanuvchiga «Qayta olasizmi?» (Ha/Yo'q) deb yozadi; Ha → xarid oynasi.

## Yuklama (ko'p foydalanuvchi)
- `HEAVY_LIMIT` (2) — bir vaqtda nechta og'ir ish; `MAX_QUEUE` (20) — navbat chegarasi; `RUN_TIMEOUT` (240), `BG_TIMEOUT` (300) soniya.
- Bepul Render (0.1 CPU) kuchsiz: ko'p odam bir vaqtda og'ir fayl yuborsa navbat bo'ladi. Ko'p foydalanuvchi bo'lsa pullik tarifga o'ting.

## Limitlar (yangilangan)
- Cheksiz (kunlik limitga kirmaydi): link → video yuklash, 🎵 qo'shiq izlash, MP3 ajratib olish.
- ⭕ Dumaloq video: kuniga `CIRCLE_DAILY` (10) ta. 🎞 GIF: kuniga `GIF_DAILY` (1) ta.
- Boshqa amallar: kuniga `DAILY_LIMIT` (5) ta. Premium va admin uchun hammasi cheksiz.

## Admin: 🔍 Tekshiruv
Admin panelda 🔍 Tekshiruv → ID yoki @username yozing. Bot profil, premium holati, buyurtmalar va so'nggi 25 harakatni (yozgan matnlari, yuborgan fayl turi, bosgan tugmalari) ko'rsatadi. Harakatlar 30 kun saqlanadi; faylning o'zi saqlanmaydi.

## Guruhlar va kanallar
- Botni guruhga qo'shing. Guruhda bot faqat o'ziga qaratilgan xabarlarga javob beradi: buyruqlar, `@uzmono_bot` eslatmasi yoki botga javob. Fayl/link yuborib `@uzmono_bot` deb yozing yoki biror xabarga javob berib `/menu` (yoki `@uzmono_bot`) yuboring — tugmalar chiqadi.
- Bot hamma xabarni ko'rishi uchun (ixtiyoriy): BotFather → /setprivacy → Disable, yoki botni guruhda admin qiling. Har xabarga javob berishini xohlasangiz `GROUP_AUTO=1` qo'ying (tavsiya etilmaydi).
- To'lov/premium faqat shaxsiy chatda.
- Kanal: botni kanalga admin qiling — har bir yangi postga bot avtomatik reaksiya (👍❤🔥🎉🤩👏😍💯🏆⚡ dan tasodifiy) qo'yadi. Telegram botga bitta postga faqat 1 ta reaksiya qo'yishga ruxsat beradi.

## Referal (do'st taklif qilish)
Profil → 🎁 Do'st taklif qilish (yoki /invite) shaxsiy havola beradi. Har `REF_NEED` (10) ta do'st shu havola orqali kirib, til tanlab, kanalga obuna bo'lsa, taklif qilgan odamga 1 kun premium beriladi (har 10 tasiga qayta). O'zini taklif qilish va mavjud foydalanuvchilar hisoblanmaydi.

## Premium limitlari, bekor qilish, ID nusxalash

- Premium kunlik limiti: 1 kunlik — 15, 1 haftalik — 15, 1 oylik — 30 ta amal (`PREM_LIMIT_D1`, `PREM_LIMIT_W1`, `PREM_LIMIT_M1`). Muddat ustiga qo'shilsa, kattaroq limit saqlanadi. Eski premium egalari uchun 15.
- Link orqali yuklash, MP3 va qo'shiq izlash hamma uchun cheksiz; admin cheksiz.
- Admin panel → «🚫 Premiumni olish» (yoki 🔍 Tekshiruv natijasidagi tugma): ID/@username → tasdiqlash → premium bekor, foydalanuvchiga xabar boradi.
- Botdagi barcha ID lar `<code>` shaklida — bir marta bossangiz nusxa olinadi.
- Tezlik: foydalanuvchi va obuna keshi, fonda log, ffmpeg/whisper past ustuvorlik (`HEAVY_LIMIT=1`, `WHISPER_THREADS=1`, `WHISPER_MODEL=base`).

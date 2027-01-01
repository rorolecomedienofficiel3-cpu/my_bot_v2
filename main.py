# -*- coding: utf-8 -*-
"""Movie Indexer V3 Multi-Source
Dependencies: pip install telethon python-telegram-bot aiohttp
Set BOT_TOKEN, API_ID, API_HASH, OWNER_ID in environment variables.
"""
import asyncio, os, re, sqlite3, unicodedata, json, urllib.parse, urllib.request, html, tempfile, random
from pathlib import Path
from difflib import SequenceMatcher
from functools import lru_cache
from datetime import datetime, timezone, timedelta
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.tl.types import DocumentAttributeVideo, InputPeerChannel
import contextvars
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, BotCommand, MessageEntity
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters, PreCheckoutQueryHandler
from types import SimpleNamespace
try:
    from aiohttp import web  # Only needed when the Mini App is enabled
except Exception:  # aiohttp missing -> Mini App stays disabled, bot still works
    web = None

# ---------- Colored buttons (Telegram button styles) ----------
# success = green, danger = red, primary = blue. One wrapper colors every
# button in the bot by its label; an explicit style= always wins. On old
# python-telegram-bot versions without style support the button is created
# without a color instead of crashing.
_OrigInlineKeyboardButton = InlineKeyboardButton

def _auto_button_style(text):
    """Color language (v48): red = destructive only (delete / remove /
    hide / clean / cancel), no color = navigation (back / menu),
    green = committing a positive action (send / publish / add /
    subscribe / redeem / confirm), blue = everything else (browse,
    open, main actions). Favorites is a destination, not a deletion,
    so it is blue now."""
    t = str(text or "")
    if any(k in t for k in ("حذف", "🗑", "➖", "إزالة", "إخفاء", "تنظيف", "إلغاء", "مسح")):
        return "danger"
    if t.strip().startswith("⬅️") or "رجوع" in t or "القائمة" in t:
        return None
    if any(k in t for k in ("✅", "➕", "🔔", "أضف", "إضافة", "إرسال", "نشر", "تأكيد", "اشتراك", "استبدال", "وفرته", "مكافأة")):
        return "success"
    return "primary"

# Distinctive signature emoji per button color (movie-themed, not plain circles):
# blue = popcorn (browse/open), green = rocket (send/add), red = fire (delete).
_BUTTON_CIRCLES = {"primary": "🍿 ", "success": "🚀 ", "danger": "🔥 "}

# Current UI language for the update being handled (set at handler entry).
_CUR_LANG = contextvars.ContextVar("cur_lang", default="ar")

_BTN_EN = {
    "⬅️ رجوع": "⬅️ Back", "💬 رد برسالة للمستخدم": "💬 Reply to user",
    "✅ إغلاق الرسالة": "✅ Close ticket", "⬅️ كل رسائل الدعم": "⬅️ All support messages",
    "✅ وفرته — بلّغ المستخدم": "✅ Provided — notify user", "🗑 حذف الطلب": "🗑 Delete request",
    "⬅️ كل الطلبات": "⬅️ All requests", "📩 فتح الطلبات": "📩 Open requests",
    "🔎 بحث": "🔎 Search", "▶️ افتح الحلقة الجديدة": "▶️ Open the new episode",
    "🔕 إلغاء تنبيه هذا المسلسل": "🔕 Turn off alerts for this series",
    "🔔 تنبيه عند نزول حلقة جديدة": "🔔 Alert me on new episodes",
    "📩 اطلب هذا من الإدارة بضغطة وحدة": "📩 Request this from admin (one tap)",
    "🔎 بحث آخر": "🔎 New search", "🔎 بحث عن فلم أم مسلسل": "🔎 Search a movie or series",
    "📩 طلب فلم أو مسلسل": "📩 Request a movie or series", "⭐ اشتراك VIP": "⭐ VIP subscription",
    "🆘 الدعم": "🆘 Support", "🎲 اقترح لي فلم السهرة": "🎲 Suggest tonight's movie",
    "▶️ كمّل مسلسلاتي": "▶️ Continue my series", "🕘 آخر ما شاهدت": "🕘 Recently watched",
    "⭐ مفضلاتي": "⭐ My favorites",     "🔥 الأكثر مشاهدة": "🔥 Most watched", "🎁 VIP مجاني": "🎁 Free VIP", "🆘 دعم VIP ⚡": "🆘 VIP Support ⚡", "❌ إزالة": "❌ Remove", "⬅️ القائمة": "⬅️ Menu",
    "✅ تحقّق من الاشتراك": "✅ Verify subscription", "🔎 جرّب اسمًا آخر": "🔎 Try another title",
    "📝 وصف الفلم": "📝 Movie description", "📺 اختيار الحلقة / إرسال الكل": "📺 Choose episode / Send all",
    "📡 إدارة المصادر": "📡 Sources management", "➕ إضافة مصدر": "➕ Add source",
    "📊 إحصائيات الفهرسة": "📊 Indexing stats", "📩 طلبات الأفلام والمسلسلات": "📩 Movie & series requests",
    "🆘 رسائل الدعم": "🆘 Support messages", "📊 التقرير اليومي": "📊 Daily report",
    "🔒 الاشتراك الإجباري": "🔒 Forced subscription", "📣 إذاعة للمستخدمين": "📣 Broadcast to users",
    "🔎 بحث كمالك": "🔎 Search as owner", "🧪 اختبار البوت": "🧪 Test the bot",
    "👥 إدارة المشرفين": "👥 Supervisors management", "🔄 إعادة فهرسة جميع المصادر": "🔄 Re-index all sources",
    "📋 عرض المصادر": "📋 View sources", "➖ حذف مصدر": "➖ Delete source", "إلغاء": "Cancel",
    "✅ نعم، احذف هذه القناة نهائيًا": "✅ Yes, delete this channel permanently",
    "⬅️ إلغاء — رجوع لقائمة القنوات": "⬅️ Cancel — back to channels",
    "🆘 فتح رسائل الدعم": "🆘 Open support messages", "😱 أقوى وأجرأ": "😱 Stronger & bolder",
    "😌 أخف وأهدأ": "😌 Lighter & calmer", "🎲 بدّل الاقتراحات": "🎲 Shuffle suggestions",
    "🏠 القائمة الرئيسية": "🏠 Main menu", "🎬 طلب فلم أو مسلسل": "🎬 Request a movie or series",
    "⚠️ الإبلاغ عن مشكلة": "⚠️ Report a problem", "➕ إضافة قناة": "➕ Add channel",
    "➖ حذف قناة": "➖ Remove channel", "➕ إضافة مشرف": "➕ Add supervisor",
    "➖ حذف مشرف": "➖ Remove supervisor", "📋 عرض المشرفين": "📋 List supervisors",
    "⭐ أضف إلى المفضلة": "⭐ Add to favorites", "❌ إزالة من المفضلة": "❌ Remove from favorites",
}
_BTN_PREFIX_EN = [
    ("▶️ كمّل ", "▶️ Continue "),
    ("📦 إرسال كل الحلقات المتبقية (", "📦 Send all remaining episodes ("),
    ("📦 إرسال الدفعة التالية (", "📦 Send next batch ("),
    ("📦 إرسال بقية الأجزاء (", "📦 Send remaining parts ("),
    ("📢 اشترك في ", "📢 Subscribe to "),
]


def _btn_text(text):
    """Translate a button label to English when the current user's UI
    language is English. Titles and dynamic labels pass through unchanged."""
    if not isinstance(text, str) or _CUR_LANG.get() != "en":
        return text
    core = text
    for mark in ("🍿 ", "🚀 ", "🔥 "):
        if core.startswith(mark):
            core = core[len(mark):]
            break
    if core in _BTN_EN:
        return _BTN_EN[core]
    for ar_p, en_p in _BTN_PREFIX_EN:
        if core.startswith(ar_p):
            return en_p + core[len(ar_p):]
    return text

_ADULT_MARKERS = ("18+", "+18", "🔞", "للكبار", "للبالغين", "adults only", "adult only")


def is_adult_work(*texts):
    """True when a work's title/caption carries an adults-only marker
    exactly as written in the storage post (18+, +18, للكبار…)."""
    blob = " ".join(str(t or "") for t in texts).lower()
    return any(m in blob for m in _ADULT_MARKERS)


def _emoji_for_callback(callback_data):
    """Per-button premium emoji from the owner's map. Season buttons in
    the series picker get the series/TV premium emoji (not digit stickers:
    those garble the button text on Android)."""
    if not callback_data:
        return None
    cb = str(callback_data)
    try:
        if cb.startswith("season_pick:"):
            # NOT the season's digit emoji: the tall digit stickers render
            # over the button's Arabic text on Android and garble the word
            # «حلقات» (owner's screenshot, 2026-11-11). The season number
            # stays in the label text; the icon is the series/TV premium.
            return EMOJI_BY_BUTTON.get("my_series") or "5226497916696292309"
        for _k, _v in EMOJI_BY_BUTTON.items():
            if _k.endswith(":") and cb.startswith(_k):
                return _v
        return EMOJI_BY_BUTTON.get(cb)
    except Exception:
        return None


def _custom_emoji_for(style):
    try:
        return {"primary": EMOJI_PRIMARY_ID, "success": EMOJI_SUCCESS_ID,
                "danger": EMOJI_DANGER_ID}.get(style) or None
    except Exception:
        return None


def _is_emoji_base(ch):
    return unicodedata.category(ch) == "So" or ch in "‼⁉" or ord(ch) >= 0x1F000


def _emoji_clusters(text):
    """Yield (start, end, base_char) for each emoji cluster in text:
    base symbol plus its variation selectors, skin tones, ZWJ joins,
    regional-indicator pairs and keycap sequences."""
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "0123456789#*" and i + 1 < n and (
                text[i + 1] == "\u20E3" or
                (text[i + 1] == "\uFE0F" and i + 2 < n and text[i + 2] == "\u20E3")):
            end = i + (3 if text[i + 1] == "\uFE0F" else 2)
            yield i, end, ch
            i = end
            continue
        if _is_emoji_base(ch):
            j = i + 1
            if 0x1F1E6 <= ord(ch) <= 0x1F1FF and j < n and 0x1F1E6 <= ord(text[j]) <= 0x1F1FF:
                j += 1
            while j < n:
                cj = text[j]
                if cj in ("\uFE0F", "\u20E3") or 0x1F3FB <= ord(cj) <= 0x1F3FF:
                    j += 1
                elif cj == "\u200D" and j + 1 < n and _is_emoji_base(text[j + 1]):
                    j += 2
                else:
                    break
            yield i, j, ch
            i = j
            continue
        i += 1


def _u16len(s):
    return len(s.encode("utf-16-le")) // 2


def _premiumize_text(text):
    """(new_text, entities): every plain emoji in the text becomes the
    owner's matching premium emoji (kept char + custom_emoji entity),
    and plain emojis without a counterpart are removed. Offsets are
    UTF-16 code units, as the Bot API expects."""
    if not isinstance(text, str) or not text or (not EMOJI_TEXT_MAP and not EMOJI_SEASON_DIGITS):
        return text, []
    clusters = list(_emoji_clusters(text))
    if not clusters:
        return text, []
    out, entities, pos, units = [], [], 0, 0
    dropped = False
    for start, end, base in clusters:
        seg = text[pos:start]
        out.append(seg)
        units += _u16len(seg)
        cluster = text[start:end]
        pid = None
        if base in "0123456789" and len(cluster) >= 2:
            pid = EMOJI_SEASON_DIGITS.get(int(base))
        if pid is None:
            pid = EMOJI_TEXT_MAP.get(base)
        if pid:
            entities.append(MessageEntity(type="custom_emoji", offset=units,
                                          length=_u16len(cluster), custom_emoji_id=str(pid)))
            out.append(cluster)
            units += _u16len(cluster)
            pos = end
        else:
            dropped = True
            pos = end
            if pos < len(text) and text[pos] == " " and (start == 0 or text[start - 1] in " \n"):
                pos += 1
    out.append(text[pos:])
    new_text = "".join(out)
    if dropped:
        new_text = new_text.rstrip()
    return new_text, entities


def _with_title_copy_entity(text, title):
    """(text, entities): the usual premium entities PLUS a tap-to-copy
    (code) entity over the first occurrence of title — one tap on the
    name copies it (Telegram's own behaviour for code text)."""
    nt, ents = _premiumize_text(text)
    ents = list(ents)
    title = str(title or "")
    if title:
        i = nt.find(title)
        if i >= 0:
            ents.append(MessageEntity(type="code", offset=_u16len(nt[:i]),
                                      length=_u16len(title)))
    return nt, ents


def _strip_emoji_chars(text):
    """Remove every plain emoji character (for surfaces where custom
    emoji entities are impossible: toast answers, command lists)."""
    if not isinstance(text, str) or not text:
        return text
    clusters = list(_emoji_clusters(text))
    if not clusters:
        return text
    out, pos = [], 0
    for start, end, base in clusters:
        out.append(text[pos:start])
        pos = end
        if pos < len(text) and text[pos] == " " and (start == 0 or text[start - 1] in " \n"):
            pos += 1
    out.append(text[pos:])
    return re.sub(r" {2,}", " ", "".join(out)).strip()


def _install_premium_text_patch():
    """Route the bot's outgoing texts through _premiumize_text by
    patching the Bot class methods once. Texts that already carry
    entities or a parse_mode are left exactly as the caller made them."""
    from telegram import Bot as _Bot
    if getattr(_Bot, "_premium_patched", False):
        return

    orig_send_message = _Bot.send_message

    async def send_message(self, chat_id, text=None, *args, **kwargs):
        if text and "entities" not in kwargs and "parse_mode" not in kwargs:
            new_text, ents = _premiumize_text(text)
            if ents:
                kwargs["entities"] = ents
            text = new_text
        return await orig_send_message(self, chat_id, text, *args, **kwargs)

    orig_edit = _Bot.edit_message_text

    async def edit_message_text(self, *args, **kwargs):
        text = kwargs.pop("text", None)
        if text is None and args and isinstance(args[0], str):
            text = args[0]
            args = args[1:]
        if text and "entities" not in kwargs and "parse_mode" not in kwargs:
            new_text, ents = _premiumize_text(text)
            if ents:
                kwargs["entities"] = ents
            text = new_text
        return await orig_edit(self, text, *args, **kwargs)

    orig_send_photo = _Bot.send_photo

    async def send_photo(self, chat_id=None, photo=None, *args, **kwargs):
        cap = kwargs.get("caption")
        if cap and "caption_entities" not in kwargs and "parse_mode" not in kwargs:
            new_cap, ents = _premiumize_text(cap)
            if ents:
                kwargs["caption_entities"] = ents
            kwargs["caption"] = new_cap
        return await orig_send_photo(self, chat_id, photo, *args, **kwargs)

    orig_send_document = _Bot.send_document

    async def send_document(self, chat_id=None, document=None, *args, **kwargs):
        cap = kwargs.get("caption")
        if cap and "caption_entities" not in kwargs and "parse_mode" not in kwargs:
            new_cap, ents = _premiumize_text(cap)
            if ents:
                kwargs["caption_entities"] = ents
            kwargs["caption"] = new_cap
        return await orig_send_document(self, chat_id, document, *args, **kwargs)

    orig_acq = _Bot.answer_callback_query

    async def answer_callback_query(self, callback_query_id, text=None, *args, **kwargs):
        if text:
            text = _strip_emoji_chars(text)
        return await orig_acq(self, callback_query_id, text, *args, **kwargs)

    orig_smc = _Bot.set_my_commands

    async def set_my_commands(self, commands, *args, **kwargs):
        try:
            from telegram import BotCommand as _BC
            commands = [_BC(c.command, _strip_emoji_chars(c.description)) for c in commands]
        except Exception:
            pass
        return await orig_smc(self, commands, *args, **kwargs)

    _Bot.send_message = send_message
    _Bot.edit_message_text = edit_message_text
    _Bot.send_photo = send_photo
    _Bot.send_document = send_document
    _Bot.answer_callback_query = answer_callback_query
    _Bot.set_my_commands = set_my_commands
    _Bot._premium_patched = True


def _strip_label_emoji(text, callback_data=None):
    """Remove plain emojis from a button label — anywhere in it, not
    just the start: the button carries the owner's premium icon now,
    so a plain emoji in the text is a leftover. A leading ✅ on
    season/episode picker buttons is kept — it marks finished/received."""
    if not isinstance(text, str) or not text:
        return text
    keep_status = str(callback_data or "").startswith(("season_pick:", "ep_pick:"))
    clusters = list(_emoji_clusters(text))
    if not clusters:
        return text
    out, pos = [], 0
    for start_i, end_i, base in clusters:
        if keep_status and start_i == 0 and base == "✅":
            continue
        out.append(text[pos:start_i])
        pos = end_i
        if pos < len(text) and text[pos] == " " and (start_i == 0 or text[start_i - 1] in " \n"):
            pos += 1
    out.append(text[pos:])
    cleaned = re.sub(r" {2,}", " ", "".join(out)).strip()
    return cleaned or text


def InlineKeyboardButton(text, *args, **kwargs):  # noqa: F811 - intentional shadow
    style = kwargs.pop("style", None) or _auto_button_style(text)
    icon = kwargs.pop("icon_custom_emoji_id", None) or _emoji_for_callback(kwargs.get("callback_data")) or _custom_emoji_for(style)
    if EMOJI_ADULT_ID and is_adult_work(text) and str(kwargs.get("callback_data") or "").startswith("open:"):
        icon = EMOJI_ADULT_ID
    text = _btn_text(text)
    if icon:
        text = _strip_label_emoji(text, kwargs.get("callback_data"))
    elif style in _BUTTON_CIRCLES and isinstance(text, str) and not text.lstrip().startswith(("🍿", "🚀", "🔥")):
        # Without a premium icon, a distinctive emoji matching the button
        # color starts every label, so the coding is visible on older
        # Telegram too.
        text = _BUTTON_CIRCLES[style] + text
    extra = {}
    if style:
        extra["style"] = style
    if icon:
        extra["icon_custom_emoji_id"] = str(icon)
    if extra:
        try:
            return _OrigInlineKeyboardButton(text, *args, **{**extra, **kwargs})
        except TypeError:
            pass  # old library: plain button still works
    return _OrigInlineKeyboardButton(text, *args, **kwargs)

def _load_dotenv():
    """Minimal .env loader (no extra dependency): reads KEY=VALUE lines from
    a .env file sitting next to this script. Real environment variables win."""
    try:
        env_path = Path(__file__).resolve().parent / ".env"
        if env_path.exists():
            for raw in env_path.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key, value = key.strip(), value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except Exception as exc:
        print(f"[ENV] could not read .env: {exc!r}")

_load_dotenv()

# ============================================================
#  عبّي هنا قبل التشغيل — اكتب بياناتك بين علامتي التنصيص " "
#  وبعدها احفظ الملف وشغّله. لا تحتاج أي ملف ثاني.
# ============================================================
BOT_TOKEN_HERE = ""          # توكن البوت من BotFather
API_ID_HERE = ""             # API ID من my.telegram.org (أرقام)
API_HASH_HERE = ""           # API Hash من my.telegram.org
OWNER_ID_HERE = ""           # رقم حسابك الرقمي على تيليجرام (أرقام)
STORAGE_CHANNELS_HERE = ""   # قناة/قنوات المخزن، مثال: "@movies_storage" — ولو أكثر من وحدة افصل بفاصلة
AI_API_KEY_HERE = ""         # اختياري: مفتاح ذكاء اصطناعي (OpenAI) حتى يولّد البوت وصفًا للأفلام المجهولة — اتركه فارغًا إذا ما عندك
CHANNEL_LINK_HERE = ""       # ⭐ رابط قناتك أنت (مثل https://t.me/mychannel) — الاستبدال/الحقوق: يحلّ محل روابط ويوزرات القنوات الأخرى بكابشن الأفلام المُرسلة
ANNOUNCE_CHANNEL_HERE = ""   # اختياري: قناة «جديد المكتبة» للنشر الاختياري من لوحة الإدارة — يوزر القناة مثل "@mychannel" أو رقمها -100... (لازم البوت يكون مشرف بيها بصلاحية نشر) — اتركها فارغة لتعطيل النشر
EMOJI_PRIMARY_HERE = "4958664490557112996"   # إيموجي نتفليكس — للأزرار الزرقاء عامة (و زر اشتراك VIP)
EMOJI_SUCCESS_HERE = "5251595639694848975"   # علامة الصح ✓ — للأزرار الخضراء (تأكيد/إضافة)
EMOJI_DANGER_HERE  = "5251457350337849697"   # علامة الخطأ ✗ — للأزرار الحمراء (حذف/إزالة)
EMOJI_ADULT_HERE   = "5348029758707882690"   # إيموجي +18 — شارة الأعمال المصنفة للكبار (تظهر على زر العمل ووصفه إذا عنوانه/كابشنه بيه 18+ أو «للكبار»)
# إيموجي خاص لكل زر — بدّل أي رقم هنا يتبدل إيموجي زره:
EMOJI_BY_BUTTON_HERE = {
  "user_search": "5210832727858771079",     # بحث عن فلم أو مسلسل — إيموجي الأفلام
  "user_request": "5330237710655306682",    # طلب فلم أو مسلسل — شعار تلغرام
  "vip_info": "4958664490557112996",        # اشتراك VIP — نتفليكس
  "vip_buy": "4958664490557112996",         # زر شراء VIP — نتفليكس
  "support_menu": "5888979137292408953",    # دعم VIP — إيموجي VIP
  "support_report": "5888979137292408953",  # الإبلاغ عن مشكلة — إيموجي VIP
  "mood_ask": "6021626096968011909",
  "series_fix": "5226497916696292309",
  "how_to_use": "6021423546310332848",
  "trending_now": "5891182846357281226",     # الأكثر مشاهدة — TOP        # شنو أشاهد اليوم؟ — علامة استفهام
  "my_series": "5226497916696292309",       # كمّل مسلسلاتي — نتفليكس متحركة
  "points_page": "5841676480618175939",     # VIP مجاني — فلوس
  "daily_bonus": "5841676480618175939",     # مكافأة اليوم — فلوس
  "redeem_menu": "5841676480618175939",     # استبدال النقاط — فلوس
  "leaderboard": "5891182846357281226",     # المتصدرون — TOP
  "my_favorites": "5438496463044752972",    # مفضلاتي — نجمة
  "recent_watched": "6021743697467543697",   # آخر ما شاهدت — انتظار/وقت
  "series_seasons:": "5891075798592397443",  # زر «كل المواسم» — سهم الرجوع (بادئة)
  "movie_desc:": "6021383126373110250",     # وصف الفلم — دفتر وفلم (بادئة: كل أزرار الوصف)
  "report_broken:": "5888979137292408953",  # الإبلاغ عن عمل لا يعمل — نداء/دعم (بادئة)
  "similar:": "5210832727858771079",        # أعمال مشابهة — أفلام/سينما (بادئة)
  "manual_add": "5210832727858771079",      # إضافة عمل يدويًا — أفلام
  "poster_prep": "6021423546310332848",
  "work_link": "5330237710655306682",     # تجهيز بوستر للنشر — شريط فلم
  "user_menu": "5891075798592397443",       # الرجوع / القائمة — سهم
  "admin_home": "5891071937416795775",      # رجوع لوحة الإدارة — قيد التجميل
}
# أرقام المواسم — زر كل موسم بمنتقي المسلسلات ياخذ رقم موسمه:
EMOJI_SEASON_DIGITS_HERE = {
  1: "5843959423239724290", 2: "5300778422597874459", 3: "5300753464542917017",
  4: "5843666334671444956", 5: "5841553932316318573", 6: "5841514521696410995",
  7: "5843957211331566038", 8: "5841304081183808225",
}
# إيموجيات النصوص: كل إيموجي عادي داخل رسائل البوت يتحول لهذا المميز،
# وأي إيموجي عادي ما إله مقابل هنا ينحذف من النص — حتى ما يبقى عادي أبدًا:
EMOJI_TEXT_MAP_HERE = {
  "🎬": "5210832727858771079", "🍿": "6021626096968011909", "🎞": "6021423546310332848",
  "🔎": "5210832727858771079", "📸": "6021423546310332848",
  "📺": "5226497916696292309", "▶": "5226497916696292309", "⏩": "5226497916696292309",
  "🔥": "5891182846357281226", "🏆": "5891182846357281226",
  "⭐": "5438496463044752972", "✨": "5438496463044752972",
  "✅": "5251595639694848975", "✔": "5251595639694848975",
  "❌": "5251457350337849697", "✖": "5251457350337849697", "🗑": "5251457350337849697",
  "💬": "5330237710655306682", "📩": "5330237710655306682",
  "📢": "5330237710655306682", "📣": "5330237710655306682",
  "🆘": "5888979137292408953",
  "🎁": "5841676480618175939", "💰": "5841676480618175939", "💵": "5841676480618175939",
  "❓": "5965138760105464060", "🎲": "5965138760105464060",
  "🔞": "5348029758707882690",
  "🕘": "6021743697467543697", "⏳": "6021743697467543697", "⌛": "6021743697467543697",
  "🏴": "6021428549947233171", "📝": "6021383126373110250",
  "⬅": "5891075798592397443",
  "⚙": "5891071937416795775", "🛠": "5891071937416795775",
  "🧹": "5891071937416795775", "🧪": "5891071937416795775",
  "🚀": "4958664490557112996",
}
VIP_PRICE_HERE = 25          # سعر اشتراك VIP بنجوم تيليجرام (Telegram Stars) بالشهر
VIP_DAYS_HERE = 30           # مدة اشتراك VIP بالأيام
PHOTO_SEARCH_FREE_WEEKLY_HERE = 2   # محاولات البحث بالصورة (التعرف بالذكاء) أسبوعيًا للمستخدم العادي — VIP بلا حدود (قرار المالك 2026-11-11: محاولتان بدل ٣)
DAILY_BONUS_POINTS_HERE = 3   # نقاط مكافأة الدخول اليومية (مرة كل يوم من صفحة «VIP مجاني»)
REQUEST_FREE_WEEKLY_HERE = 2   # طلبات الأفلام والمسلسلات أسبوعيًا للمستخدم العادي — VIP بلا حدود
AUTO_DELETE_MINUTES_HERE = 30  # حذف تلقائي للأفلام المرسلة للمستخدمين بعد هالدقائق (0 = تعطيل الحذف)
NEW_RELEASE_YEAR_HERE = 2026  # الأعمال من هالسنة فأحدث تُعد «إصدارات جديدة»
NEW_RELEASE_DELETE_MINUTES_HERE = 10  # حذف الإصدارات الجديدة بعد هالدقائق (0 = نفس المهلة العادية)
REF_POINTS_PER_INVITE_HERE = 10  # كم نقطة يربح المستخدم عن كل دعوة ناجحة (مستخدم جديد ينضم برابطه)
REF_POINTS_7D_HERE = 50          # سعر استبدال ٧ أيام VIP بالنقاط
REF_POINTS_30D_HERE = 200        # سعر استبدال ٣٠ يوم VIP بالنقاط
AI_MODEL_HERE = "gemini-2.5-flash"  # موديل ذكاء Google المجاني (معبّأ مسبقًا — غيّره فقط إذا أردت موديلًا آخر)
AI_BASE_URL_HERE = "https://generativelanguage.googleapis.com/v1beta/openai"  # خدمة Google Gemini المجانية (معبّأة مسبقًا)
# ============================================================

def _cfg_str(manual, env_name):
    return (str(manual or "").strip() or os.getenv(env_name, "").strip())

def _cfg_int(manual, env_name):
    raw = str(manual or "").strip() or os.getenv(env_name, "0").strip()
    try:
        return int(raw)
    except Exception:
        return 0

BOT_TOKEN = _cfg_str(BOT_TOKEN_HERE, "BOT_TOKEN")
API_ID = _cfg_int(API_ID_HERE, "API_ID")
API_HASH = _cfg_str(API_HASH_HERE, "API_HASH")
OWNER_ID = _cfg_int(OWNER_ID_HERE, "OWNER_ID")
AI_API_KEY = _cfg_str(AI_API_KEY_HERE, "AI_API_KEY")
AI_MODEL = _cfg_str(AI_MODEL_HERE, "AI_MODEL") or "gpt-4o-mini"
ANNOUNCE_CHANNEL = _cfg_str(ANNOUNCE_CHANNEL_HERE, "ANNOUNCE_CHANNEL")
CHANNEL_LINK = _cfg_str(CHANNEL_LINK_HERE, "CHANNEL_LINK")
AI_BASE_URL = (_cfg_str(AI_BASE_URL_HERE, "AI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
EMOJI_PRIMARY_ID = _cfg_str(EMOJI_PRIMARY_HERE, "EMOJI_PRIMARY") or None
EMOJI_SUCCESS_ID = _cfg_str(EMOJI_SUCCESS_HERE, "EMOJI_SUCCESS") or None
EMOJI_DANGER_ID  = _cfg_str(EMOJI_DANGER_HERE,  "EMOJI_DANGER") or None
EMOJI_ADULT_ID = _cfg_str(EMOJI_ADULT_HERE, "EMOJI_ADULT") or None
EMOJI_BY_BUTTON = {}
try:
    EMOJI_BY_BUTTON = {str(k): str(v) for k, v in EMOJI_BY_BUTTON_HERE.items() if str(v).strip()}
except Exception:
    EMOJI_BY_BUTTON = {}
EMOJI_SEASON_DIGITS = {}
try:
    EMOJI_SEASON_DIGITS = {int(k): str(v) for k, v in EMOJI_SEASON_DIGITS_HERE.items() if str(v).strip()}
except Exception:
    EMOJI_SEASON_DIGITS = {}
EMOJI_TEXT_MAP = {}
try:
    EMOJI_TEXT_MAP = {str(k)[:1]: str(v) for k, v in EMOJI_TEXT_MAP_HERE.items() if str(v).strip()}
except Exception:
    EMOJI_TEXT_MAP = {}
try:
    _install_premium_text_patch()
except Exception:
    pass
VIP_PRICE_STARS = max(1, _cfg_int(VIP_PRICE_HERE, "VIP_PRICE") or 25)
VIP_DAYS = max(1, _cfg_int(VIP_DAYS_HERE, "VIP_DAYS") or 30)
AUTO_DELETE_MINUTES = _cfg_int(AUTO_DELETE_MINUTES_HERE, "AUTO_DELETE_MINUTES")
AUTO_DELETE_MINUTES = 60 if AUTO_DELETE_MINUTES is None else max(0, AUTO_DELETE_MINUTES)
NEW_RELEASE_YEAR = _cfg_int(NEW_RELEASE_YEAR_HERE, "NEW_RELEASE_YEAR")
NEW_RELEASE_YEAR = 2026 if NEW_RELEASE_YEAR is None else NEW_RELEASE_YEAR
NEW_RELEASE_DELETE_MINUTES = _cfg_int(NEW_RELEASE_DELETE_MINUTES_HERE, "NEW_RELEASE_DELETE_MINUTES")
NEW_RELEASE_DELETE_MINUTES = 10 if NEW_RELEASE_DELETE_MINUTES is None else max(0, NEW_RELEASE_DELETE_MINUTES)
REF_POINTS_PER_INVITE = max(1, _cfg_int(REF_POINTS_PER_INVITE_HERE, "REF_POINTS_PER_INVITE") or 10)
REF_POINTS_7D = max(1, _cfg_int(REF_POINTS_7D_HERE, "REF_POINTS_7D") or 50)
REF_POINTS_30D = max(1, _cfg_int(REF_POINTS_30D_HERE, "REF_POINTS_30D") or 200)
FREE_AI_DAILY = 5            # حد ترشيحات الذكاء الاصطناعي المجانية باليوم لغير المشتركين
PHOTO_FREE_WEEKLY = max(0, _cfg_int(PHOTO_SEARCH_FREE_WEEKLY_HERE, "PHOTO_FREE_WEEKLY") or 2)
DAILY_BONUS_POINTS = max(0, _cfg_int(DAILY_BONUS_POINTS_HERE, "DAILY_BONUS_POINTS") or 5)
REQUEST_FREE_WEEKLY = max(0, _cfg_int(REQUEST_FREE_WEEKLY_HERE, "REQUEST_FREE_WEEKLY") or 2)
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "movie_index_v3.db"
SESSION_PATH = str(BASE_DIR / "movie_reader_session_v2")
BATCH_SIZE = 100
EPISODE_INITIAL_BATCH = 8
EPISODE_CONTINUATION_BATCH = 50
MOVIE_CONTINUATION_BATCH = 5
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()  # Mini App stays disabled until WEBAPP_URL is set on hosting.
WEBAPP_HOST = os.getenv("WEBAPP_HOST", "0.0.0.0").strip()
WEBAPP_PORT = int(os.getenv("WEBAPP_PORT", "8080") or "8080")
web_runner = None
TELETHON_SESSION = os.getenv("TELETHON_SESSION", "").strip()
# Optional: storage/source channels to auto-add on startup, comma-separated
# (@username, t.me link or numeric id). Each is fully indexed from scratch the
# first time it is seen, so running the bot immediately starts pulling every
# movie from storage without any manual admin steps.
STORAGE_CHANNELS = list(dict.fromkeys(
    [v.strip() for v in str(STORAGE_CHANNELS_HERE or "").split(",") if v.strip()]
    + [v.strip() for v in os.getenv("STORAGE_CHANNELS", "").split(",") if v.strip()]))

db = None
reader = None
app = None
index_tasks = {}
source_handlers = {}
index_locks = {}

# ---------- Database ----------
def init_database():
    con = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    try:
        # Faster on slow disks: WAL lets searches read while the bot
        # writes its small bookkeeping rows, and a bigger page cache
        # keeps the hot index pages in memory.
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("PRAGMA cache_size=-8000")
        con.execute("PRAGMA temp_store=MEMORY")
    except Exception:
        pass
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript("""
    CREATE TABLE IF NOT EXISTS sources(
      source_id INTEGER PRIMARY KEY AUTOINCREMENT,
      peer_id INTEGER NOT NULL UNIQUE,
      access_hash INTEGER NOT NULL,
      title TEXT NOT NULL,
      username TEXT NOT NULL DEFAULT '',
      bot_chat_id INTEGER NOT NULL,
      history_cursor INTEGER NOT NULL DEFAULT 0,
      history_complete INTEGER NOT NULL DEFAULT 0,
      active INTEGER NOT NULL DEFAULT 1,
      added_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS messages(
      source_id INTEGER NOT NULL,
      message_id INTEGER NOT NULL,
      title TEXT NOT NULL,
      caption TEXT NOT NULL DEFAULT '',
      normalized_title TEXT NOT NULL DEFAULT '',
      normalized_caption TEXT NOT NULL DEFAULT '',
      media_type TEXT NOT NULL DEFAULT 'text',
      grouped_id TEXT,
      has_media INTEGER NOT NULL DEFAULT 0,
      linked_message_id INTEGER,
      message_date TEXT,
      indexed_at TEXT NOT NULL,
      PRIMARY KEY(source_id, message_id),
      FOREIGN KEY(source_id) REFERENCES sources(source_id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_messages_title ON messages(normalized_title);
    CREATE INDEX IF NOT EXISTS idx_messages_group ON messages(source_id, grouped_id);
    CREATE TABLE IF NOT EXISTS supervisors(user_id INTEGER PRIMARY KEY, added_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS seen_guide(user_id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS admin_permissions(user_id INTEGER NOT NULL, perm TEXT NOT NULL, PRIMARY KEY(user_id, perm));
    CREATE TABLE IF NOT EXISTS requests(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      user_name TEXT NOT NULL DEFAULT '',
      title TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'pending',
      admin_reply TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      answered_at TEXT
    );
    CREATE TABLE IF NOT EXISTS vip_subs(
      user_id INTEGER PRIMARY KEY,
      expires_at TEXT,
      total_stars INTEGER DEFAULT 0,
      updated_at TEXT
    );
    CREATE TABLE IF NOT EXISTS support_tickets(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      user_name TEXT NOT NULL DEFAULT '',
      text TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'open',
      admin_reply TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      answered_at TEXT
    );
    CREATE TABLE IF NOT EXISTS ai_usage(
      user_id INTEGER NOT NULL,
      day TEXT NOT NULL,
      count INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id, day)
    );
    CREATE TABLE IF NOT EXISTS suggested_log(
      user_id INTEGER NOT NULL,
      item_key TEXT NOT NULL,
      ts TEXT,
      PRIMARY KEY(user_id, item_key)
    );
    CREATE TABLE IF NOT EXISTS bot_settings(
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS photo_search_usage(
      user_id INTEGER NOT NULL, week_key TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id, week_key)
    );
    CREATE TABLE IF NOT EXISTS daily_claims(
      user_id INTEGER NOT NULL, day_key TEXT NOT NULL, claimed_at TEXT NOT NULL,
      PRIMARY KEY(user_id, day_key)
    );
    CREATE TABLE IF NOT EXISTS request_usage(
      user_id INTEGER NOT NULL, week_key TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id, week_key)
    );
    CREATE TABLE IF NOT EXISTS user_points(
      user_id INTEGER PRIMARY KEY,
      points INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS referrals(
      invited_id INTEGER PRIMARY KEY,
      referrer_id INTEGER NOT NULL,
      points INTEGER NOT NULL,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS pending_deletes(
      chat_id INTEGER NOT NULL,
      message_id INTEGER NOT NULL,
      delete_at TEXT NOT NULL,
      PRIMARY KEY(chat_id, message_id)
    );
    CREATE TABLE IF NOT EXISTS user_lang(
      user_id INTEGER PRIMARY KEY,
      lang TEXT NOT NULL DEFAULT 'ar',
      updated_at TEXT
    );
    CREATE TABLE IF NOT EXISTS announced_items(
      item_key TEXT PRIMARY KEY, source_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
      title TEXT NOT NULL DEFAULT '', channel_message_id INTEGER NOT NULL DEFAULT 0,
      published_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS blocked_sources(peer_id INTEGER PRIMARY KEY, deleted_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS series_alerts(
      user_id INTEGER NOT NULL, series_key TEXT NOT NULL, series_title TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL, PRIMARY KEY(user_id, series_key)
    );
    CREATE TABLE IF NOT EXISTS search_log(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL, query TEXT NOT NULL, normalized_query TEXT NOT NULL DEFAULT '',
      found INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS required_channels(
      channel_id TEXT PRIMARY KEY, title TEXT NOT NULL, join_url TEXT NOT NULL DEFAULT '', added_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, first_seen TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS watch_history(
      user_id INTEGER NOT NULL, source_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
      watched_at TEXT NOT NULL, PRIMARY KEY(user_id,source_id,message_id)
    );
    CREATE INDEX IF NOT EXISTS idx_watch_recent ON watch_history(user_id, watched_at DESC);
    CREATE TABLE IF NOT EXISTS favorites(
      user_id INTEGER NOT NULL, source_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
      added_at TEXT NOT NULL, PRIMARY KEY(user_id,source_id,message_id)
    );
    CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id, added_at DESC);
    CREATE TABLE IF NOT EXISTS delivered_movies(
      user_id INTEGER NOT NULL, franchise_key TEXT NOT NULL, part_key TEXT NOT NULL,
      sent_at TEXT NOT NULL, PRIMARY KEY(user_id, franchise_key, part_key)
    );
    CREATE TABLE IF NOT EXISTS delivered_episodes(
      user_id INTEGER NOT NULL, series_key TEXT NOT NULL, season INTEGER NOT NULL,
      episode INTEGER NOT NULL, quality TEXT NOT NULL DEFAULT '', sent_at TEXT NOT NULL,
      PRIMARY KEY(user_id, series_key, season, episode, quality)
    );
    """)
    # Older databases gain the size/duration columns the quality
    # estimate reads (fresh tables are created without them above).
    for _col in ("file_size INTEGER NOT NULL DEFAULT 0", "duration INTEGER NOT NULL DEFAULT 0"):
        try:
            con.execute(f"ALTER TABLE messages ADD COLUMN {_col}")
        except Exception:
            pass
    # Owner-registered series names (manual correction for stubborn
    # titles the automatic episode parser cannot read).
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS series_overrides(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          fingerprint TEXT NOT NULL UNIQUE,
          series TEXT NOT NULL,
          season INTEGER,
          added_at TEXT NOT NULL DEFAULT '')""")
    except Exception:
        pass
    # Viewer reports of broken works (the «الإبلاغ: لا يعمل» button on
    # every delivery) — one row per (work, reporter).
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS broken_reports(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          source_id INTEGER NOT NULL,
          message_id INTEGER NOT NULL,
          reporter_id INTEGER NOT NULL,
          created_at TEXT NOT NULL DEFAULT '',
          UNIQUE(source_id, message_id, reporter_id))""")
    except Exception:
        pass
    # Banned users (owner panel, v105): one row per ban, keyed by the
    # numeric id when known, else by @username so a spammer can be
    # banned by username even before the bot knows his id.
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS banned_users(
          ban_key TEXT PRIMARY KEY,
          user_id INTEGER,
          username TEXT NOT NULL DEFAULT '',
          banned_at TEXT NOT NULL DEFAULT '')""")
    except Exception:
        pass
    try:
        _ucols = {row[1] for row in con.execute("PRAGMA table_info(users)").fetchall()}
        if "username" not in _ucols:
            con.execute("ALTER TABLE users ADD COLUMN username TEXT NOT NULL DEFAULT ''")
    except Exception:
        pass
    # First successful pass through the forced-subscription gate, one
    # row per user — the owner's daily report counts today's joins.
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS sub_verified(
          user_id INTEGER PRIMARY KEY,
          first_passed_at TEXT NOT NULL DEFAULT '')""")
    except Exception:
        pass
    # --- FTS5 full-text index: makes search score a small candidate pool
    # instead of every indexed message (big speed-up on large libraries).
    try:
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(normalized_title, normalized_caption, content='messages', content_rowid='rowid')")
        con.executescript("""
        CREATE TRIGGER IF NOT EXISTS messages_fts_ai AFTER INSERT ON messages BEGIN
          INSERT INTO messages_fts(rowid, normalized_title, normalized_caption) VALUES (new.rowid, new.normalized_title, new.normalized_caption);
        END;
        CREATE TRIGGER IF NOT EXISTS messages_fts_ad AFTER DELETE ON messages BEGIN
          INSERT INTO messages_fts(messages_fts, rowid, normalized_title, normalized_caption) VALUES('delete', old.rowid, old.normalized_title, old.normalized_caption);
        END;
        CREATE TRIGGER IF NOT EXISTS messages_fts_au AFTER UPDATE ON messages BEGIN
          INSERT INTO messages_fts(messages_fts, rowid, normalized_title, normalized_caption) VALUES('delete', old.rowid, old.normalized_title, old.normalized_caption);
          INSERT INTO messages_fts(rowid, normalized_title, normalized_caption) VALUES (new.rowid, new.normalized_title, new.normalized_caption);
        END;
        """)
        _fts_n = con.execute("SELECT COUNT(*) FROM messages_fts").fetchone()[0]
        _msg_n = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        if _fts_n != _msg_n:
            con.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
        con.commit()
        print("[FTS] messages_fts ready")
    except Exception as _fts_exc:
        print(f"[FTS] unavailable, search falls back to full scan: {_fts_exc!r}")
    # Lightweight migrations for earlier V3 databases.
    message_columns = {row[1] for row in con.execute("PRAGMA table_info(messages)").fetchall()}
    if "linked_message_id" not in message_columns:
        con.execute("ALTER TABLE messages ADD COLUMN linked_message_id INTEGER")
    if "video_width" not in message_columns:
        con.execute("ALTER TABLE messages ADD COLUMN video_width INTEGER DEFAULT 0")
    if "video_height" not in message_columns:
        con.execute("ALTER TABLE messages ADD COLUMN video_height INTEGER DEFAULT 0")
    columns = {row[1] for row in con.execute("PRAGMA table_info(sources)").fetchall()}
    if "access_hash" not in columns:
        con.execute("ALTER TABLE sources ADD COLUMN access_hash INTEGER NOT NULL DEFAULT 0")
    # delivered_episodes gains a quality dimension: the same episode in a
    # different quality is a different copy. Old rows keep quality '' which
    # the send paths treat as "delivered in every quality" (never repeat).
    de_columns = {row[1] for row in con.execute("PRAGMA table_info(delivered_episodes)").fetchall()}
    if de_columns and "quality" not in de_columns:
        con.executescript("""
        CREATE TABLE delivered_episodes_new(
          user_id INTEGER NOT NULL, series_key TEXT NOT NULL, season INTEGER NOT NULL,
          episode INTEGER NOT NULL, quality TEXT NOT NULL DEFAULT '', sent_at TEXT NOT NULL,
          PRIMARY KEY(user_id, series_key, season, episode, quality)
        );
        INSERT OR IGNORE INTO delivered_episodes_new(user_id,series_key,season,episode,quality,sent_at)
          SELECT user_id,series_key,season,episode,'',sent_at FROM delivered_episodes;
        DROP TABLE delivered_episodes;
        ALTER TABLE delivered_episodes_new RENAME TO delivered_episodes;
        """)
    con.commit()
    # v48: per-(movie, quality) delivery tracking — the same movie in
    # the same quality is never sent twice to the same user. One-time
    # backfill from watch history so earlier views already count.
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS delivered_movie_qualities(
          user_id INTEGER NOT NULL, group_key TEXT NOT NULL, quality TEXT NOT NULL,
          sent_at TEXT NOT NULL, PRIMARY KEY(user_id, group_key, quality))""")
        _flag = con.execute("SELECT value FROM bot_settings WHERE key='mq_backfill_v48'").fetchone()
        if not _flag:
            for _w in con.execute("""SELECT w.user_id, m.title, m.caption, w.source_id, w.message_id FROM watch_history w
                                     JOIN messages m ON m.source_id=w.source_id AND m.message_id=w.message_id""").fetchall():
                if parse_episode(_w[1], _w[2] or ""):
                    continue
                con.execute("INSERT OR IGNORE INTO delivered_movie_qualities(user_id,group_key,quality,sent_at) VALUES(?,?,?,?)",
                            (_w[0], _movie_group_key(_w[1]), detect_quality(_w[1], _w[2]) or f"POST:{_w[3]}:{_w[4]}",
                             datetime.now(timezone.utc).isoformat()))
            con.execute("INSERT OR REPLACE INTO bot_settings(key,value) VALUES('mq_backfill_v48','1')")
        con.commit()
    except Exception as _e:
        print(f"[MQ BACKFILL] {_e!r}")
    return con

def is_owner(user_id): return bool(user_id and user_id == OWNER_ID)
def is_admin(user_id):
    if is_owner(user_id): return True
    return bool(db.execute("SELECT 1 FROM supervisors WHERE user_id=?", (user_id,)).fetchone())
def normalize(value):
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", text)
    text = re.sub(r"[إأآٱ]", "ا", text).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()

# Memoized: the same titles/captions are re-normalized thousands of
# times per search on a big store — pure function, cached results are
# identical, and on slow hosting this is the single biggest CPU win.
normalize = lru_cache(maxsize=8192)(normalize)

def get_media_type(m):
    if m.photo: return "photo"
    if m.video: return "video"
    if m.document:
        return "video" if any(isinstance(a, DocumentAttributeVideo) for a in (m.document.attributes or [])) else "document"
    if m.audio: return "audio"
    if m.voice: return "voice"
    if m.sticker: return "sticker"
    return "other" if m.media else "text"

def _is_bare_video_post(row):
    """A video/document post with no useful caption, commonly placed under a film poster."""
    if not row or not row["has_media"] or str(row["caption"] or "").strip():
        return False
    return row["media_type"] in ("video", "document")

def _link_adjacent_film_posts(source_id, message_id):
    """Pair a captioned poster/description with the immediately following bare video post."""
    left = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id - 1)).fetchone()
    right = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
    if not left or not right or not _is_bare_video_post(right):
        return False
    # Prefer a poster/image with a real caption/title; allow text-only descriptions too.
    has_title_text = bool(str(left["caption"] or "").strip()) and not str(left["title"] or "").startswith("منشور ")
    is_description_post = bool(left["has_media"] and left["media_type"] == "photo" and str(left["caption"] or "").strip())
    is_text_description = bool(not left["has_media"] and str(left["caption"] or "").strip())
    if not (has_title_text and (is_description_post or is_text_description)):
        return False
    db.execute("UPDATE messages SET linked_message_id=? WHERE source_id=? AND message_id=?", (right["message_id"], source_id, left["message_id"]))
    db.execute("UPDATE messages SET linked_message_id=? WHERE source_id=? AND message_id=?", (left["message_id"], source_id, right["message_id"]))
    return True

def reconcile_adjacent_film_posts(source_id):
    """Run after history indexing too, so old already-indexed posts are paired."""
    ids = db.execute("SELECT message_id FROM messages WHERE source_id=? ORDER BY message_id", (source_id,)).fetchall()
    for item in ids:
        _link_adjacent_film_posts(source_id, int(item["message_id"]))
    db.commit()

def save_message(source_id, m):
    caption = m.message or ""
    try: filename = m.file.name if m.file and m.file.name else ""
    except Exception: filename = ""
    try: fsize = int(m.file.size) if m.file and m.file.size else 0
    except Exception: fsize = 0
    fdur = 0
    try:
        for _a in (m.document.attributes if getattr(m, "document", None) else []):
            if hasattr(_a, "duration"):
                fdur = int(_a.duration or 0)
                break
    except Exception:
        fdur = 0
    vw = vh = 0
    try:
        for _a in (m.document.attributes if getattr(m, "document", None) else []):
            if isinstance(_a, DocumentAttributeVideo):
                vw, vh = int(_a.w or 0), int(_a.h or 0)
                break
    except Exception:
        vw = vh = 0
    lines = [x.strip() for x in caption.splitlines() if x.strip()]
    title = (lines[0] if lines else (Path(filename).stem if filename else f"منشور {m.id}"))[:250]
    db.execute("""INSERT INTO messages(source_id,message_id,title,caption,normalized_title,normalized_caption,media_type,grouped_id,has_media,message_date,indexed_at,file_size,duration,video_width,video_height)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id,message_id) DO UPDATE SET
      title=excluded.title,caption=excluded.caption,normalized_title=excluded.normalized_title,normalized_caption=excluded.normalized_caption,
      media_type=excluded.media_type,grouped_id=excluded.grouped_id,has_media=excluded.has_media,message_date=excluded.message_date,indexed_at=excluded.indexed_at,
      file_size=excluded.file_size,duration=excluded.duration,video_width=excluded.video_width,video_height=excluded.video_height""",
      (source_id,m.id,title,caption,normalize(title),normalize(caption),get_media_type(m),str(m.grouped_id) if m.grouped_id else None,
       int(bool(m.media)),m.date.isoformat() if m.date else "",datetime.now(timezone.utc).isoformat(),fsize,fdur,vw,vh))
    _link_adjacent_film_posts(source_id, int(m.id))
    # Also check the next post in case the metadata post was re-indexed after the video.
    _link_adjacent_film_posts(source_id, int(m.id) + 1)

def get_sources(active_only=True):
    q = "SELECT * FROM sources" + (" WHERE active=1" if active_only else "") + " ORDER BY source_id"
    return db.execute(q).fetchall()

def source_by_id(sid): return db.execute("SELECT * FROM sources WHERE source_id=?", (sid,)).fetchone()

def register_user(user_id, username=None):
    if user_id:
        db.execute("INSERT OR IGNORE INTO users(user_id,first_seen) VALUES(?,?)", (user_id, datetime.now(timezone.utc).isoformat()))
        if username:
            try:
                db.execute("UPDATE users SET username=? WHERE user_id=?", (str(username).lstrip("@").lower(), user_id))
            except Exception:
                pass
        db.commit()

def _norm_username(value):
    return str(value or "").strip().lstrip("@").lower()

def is_banned(user_id, username=None):
    # The owner and supervisors can never be banned.
    if not user_id or is_admin(user_id):
        return False
    try:
        if db.execute("SELECT 1 FROM banned_users WHERE user_id=?", (user_id,)).fetchone():
            return True
        uname = _norm_username(username)
        if not uname:
            row = db.execute("SELECT username FROM users WHERE user_id=?", (user_id,)).fetchone()
            uname = _norm_username(row[0]) if row else ""
        if uname and db.execute("SELECT 1 FROM banned_users WHERE username=?", (uname,)).fetchone():
            return True
    except Exception:
        pass
    return False

def ban_user(user_id=None, username=""):
    uname = _norm_username(username)
    key = str(user_id) if user_id else ("@" + uname)
    db.execute("INSERT OR REPLACE INTO banned_users(ban_key,user_id,username,banned_at) VALUES(?,?,?,?)",
               (key, user_id, uname, datetime.now(timezone.utc).isoformat()))
    db.commit()

def unban_user(user_id=None, username=""):
    uname = _norm_username(username)
    cur = db.execute("DELETE FROM banned_users WHERE (? IS NOT NULL AND user_id=?) OR (? != '' AND username=?)",
                     (user_id, user_id, uname, uname))
    db.commit()
    return cur.rowcount

def _reports_today_count(user_id):
    # Broken-work reports are capped at 2 per user per Baghdad day
    # (UTC+3, no DST) so report-button spam cannot flood the owner.
    now_b = datetime.now(timezone.utc) + timedelta(hours=3)
    start_b = now_b.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = (start_b - timedelta(hours=3)).isoformat()
    row = db.execute("SELECT COUNT(*) FROM broken_reports WHERE reporter_id=? AND created_at>=?",
                     (user_id, start_utc)).fetchone()
    return int(row[0]) if row else 0

def record_watch(user_id, source_id, message_id):
    if not user_id: return
    db.execute("INSERT INTO watch_history(user_id,source_id,message_id,watched_at) VALUES(?,?,?,?) ON CONFLICT(user_id,source_id,message_id) DO UPDATE SET watched_at=excluded.watched_at",
               (user_id, source_id, message_id, datetime.now(timezone.utc).isoformat()))
    db.commit()

def is_favorite(user_id, source_id, message_id):
    return bool(db.execute("SELECT 1 FROM favorites WHERE user_id=? AND source_id=? AND message_id=?", (user_id, source_id, message_id)).fetchone())

def toggle_favorite(user_id, source_id, message_id):
    if is_favorite(user_id, source_id, message_id):
        db.execute("DELETE FROM favorites WHERE user_id=? AND source_id=? AND message_id=?", (user_id, source_id, message_id))
        result = False
    else:
        db.execute("INSERT OR IGNORE INTO favorites(user_id,source_id,message_id,added_at) VALUES(?,?,?,?)", (user_id, source_id, message_id, datetime.now(timezone.utc).isoformat()))
        result = True
    db.commit()
    return result

def user_saved_items(user_id, table, limit=10):
    if table not in ("favorites", "watch_history"):
        return []
    date_col = "added_at" if table == "favorites" else "watched_at"
    return db.execute(f"SELECT m.source_id,m.message_id,m.title,{table}.{date_col} AS saved_at FROM {table} JOIN messages m ON m.source_id={table}.source_id AND m.message_id={table}.message_id JOIN sources s ON s.source_id=m.source_id WHERE {table}.user_id=? AND s.active=1 ORDER BY {table}.{date_col} DESC LIMIT ?", (user_id, limit)).fetchall()

def source_post_counts():
    """Total indexed/saved posts for EACH source channel, biggest first."""
    return db.execute("""SELECT s.source_id, s.title, COUNT(m.message_id) AS c
        FROM sources s LEFT JOIN messages m ON m.source_id=s.source_id
        GROUP BY s.source_id ORDER BY c DESC, s.title""").fetchall()

def _pending_requests_count():
    try:
        return db.execute("SELECT COUNT(*) FROM requests WHERE status='pending'").fetchone()[0]
    except Exception:
        return 0

def _support_page():
    rows = db.execute("SELECT * FROM support_tickets WHERE status='open' ORDER BY id DESC LIMIT 30").fetchall()
    rows.sort(key=lambda r: (0 if is_vip(r["user_id"]) else 1, -r["id"]))
    rows = rows[:10]
    total_open = db.execute("SELECT COUNT(*) FROM support_tickets WHERE status='open'").fetchone()[0]
    back = [InlineKeyboardButton("⬅️ رجوع", callback_data="admin_home")]
    if not rows:
        return ("🆘 رسائل الدعم\n\nلا توجد رسائل دعم مفتوحة حاليًا.", InlineKeyboardMarkup([back]))
    buttons = [[InlineKeyboardButton(f"{'⭐VIP ' if is_vip(r['user_id']) else ''}🆘 #{r['id']} {r['text'][:30]} — {r['user_name'][:14]}", callback_data=f"support_open:{r['id']}")] for r in rows]
    buttons.append(back)
    return (f"🆘 رسائل الدعم\n\nعندك {total_open} رسالة مفتوحة. اضغط على أي رسالة للرد عليها:", InlineKeyboardMarkup(buttons))


def _support_detail(t):
    status_ar = {"open": "⏳ مفتوحة", "replied": "💬 تم الرد", "closed": "✅ مغلقة"}.get(t["status"], t["status"])
    text = (f"🆘 رسالة دعم #{t['id']}\nمن: {t['user_name']} (ID: {t['user_id']})\nالحالة: {status_ar}\n"
            f"التاريخ: {(t['created_at'] or '')[:10]}\n\n{t['text']}")
    if t["admin_reply"]:
        text += f"\n\nآخر رد من الإدارة: {t['admin_reply']}"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("💬 رد برسالة للمستخدم", callback_data=f"support_reply:{t['id']}")],
        [InlineKeyboardButton("✅ إغلاق الرسالة", callback_data=f"support_close:{t['id']}")],
        [InlineKeyboardButton("⬅️ كل رسائل الدعم", callback_data="support_list")],
    ])
    return text, kb


REQUESTS_PAGE_SIZE = 15


def _requests_page(page=0):
    """ALL pending requests, newest first, 15 per page with
    السابق/التالي navigation — the owner asked to see every request
    in the panel, not only the latest 10."""
    total_pending = _pending_requests_count()
    done_n = 0
    try:
        done_n = db.execute("SELECT COUNT(*) FROM requests WHERE status IN ('done','replied')").fetchone()[0]
    except Exception:
        pass
    back = [InlineKeyboardButton("⬅️ رجوع", callback_data="admin_home")]
    if total_pending == 0:
        return (f"📩 طلبات الأفلام والمسلسلات\n\nلا توجد طلبات جديدة بانتظار الرد.\nطلبات تم الرد عليها / توفيرها: {done_n}",
                InlineKeyboardMarkup([back]))
    pages = max(1, (total_pending + REQUESTS_PAGE_SIZE - 1) // REQUESTS_PAGE_SIZE)
    page = min(max(0, int(page)), pages - 1)
    rows = db.execute("SELECT * FROM requests WHERE status='pending' ORDER BY id DESC LIMIT ? OFFSET ?",
                      (REQUESTS_PAGE_SIZE, page * REQUESTS_PAGE_SIZE)).fetchall()
    buttons = [[InlineKeyboardButton(f"📩 #{r['id']} {r['title'][:32]} — {r['user_name'][:16]}", callback_data=f"request_open:{r['id']}")] for r in rows]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀ السابق", callback_data=f"requests_page:{page - 1}"))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("التالي ▶", callback_data=f"requests_page:{page + 1}"))
        if nav:
            buttons.append(nav)
    buttons.append([InlineKeyboardButton("🧹 تنظيف الطلبات من السبام", callback_data="req_cleanup")])
    buttons.append(back)
    first = page * REQUESTS_PAGE_SIZE + 1
    last = first + len(rows) - 1
    text = (f"📩 طلبات الأفلام والمسلسلات\n\nعندك {total_pending} طلب بانتظار الرد — عرض {first}–{last}"
            + (f" (صفحة {page + 1} من {pages})" if pages > 1 else "")
            + f":\nاضغط على أي طلب حتى ترد عليه:\n(تم الرد / التوفير سابقًا: {done_n})")
    return text, InlineKeyboardMarkup(buttons)

def _request_detail(req):
    status_ar = {"pending": "⏳ بانتظار الرد", "done": "✅ تم التوفير", "replied": "💬 تم الرد"}.get(req["status"], req["status"])
    text = (f"📩 طلب #{req['id']}\nالمطلوب: «{req['title']}»\nمن: {req['user_name']} (ID: {req['user_id']})\n"
            f"الحالة: {status_ar}\nالتاريخ: {(req['created_at'] or '')[:10]}")
    if req["admin_reply"]:
        text += f"\nآخر رد من الإدارة: {req['admin_reply']}"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("💬 رد برسالة للمستخدم", callback_data=f"request_reply:{req['id']}")],
        [InlineKeyboardButton("✅ وفرته — بلّغ المستخدم", callback_data=f"request_done:{req['id']}")],
        [InlineKeyboardButton("🗑 حذف الطلب", callback_data=f"request_delete:{req['id']}")],
        [InlineKeyboardButton("⬅️ كل الطلبات", callback_data="admin_requests")],
    ])
    # The requested name is tap-to-copy for the admin (see the helper).
    new_text, ents = _with_title_copy_entity(text, req["title"])
    return new_text, kb, ents

async def notify_admins_new_request(context, req_id, user_display, title):
    """Send every new user request to the owner and all supervisors at once."""
    recipients = []
    if OWNER_ID:
        recipients.append(OWNER_ID)
    try:
        for r in db.execute("SELECT user_id FROM supervisors").fetchall():
            if r[0] not in recipients:
                recipients.append(r[0])
    except Exception:
        pass
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("📩 فتح الطلبات", callback_data="admin_requests")]])
    _ntxt, _nents = _with_title_copy_entity(
        f"📩 طلب جديد #{req_id}\nمن: {user_display}\nالمطلوب: «{title}»\n\nافتح قسم الطلبات من لوحة الإدارة للرد عليه.\n(دوس على اسم الفلم حتى ينسخ)", title)
    for rid in recipients:
        try:
            await context.bot.send_message(
                chat_id=rid, text=_ntxt, entities=_nents or None,
                reply_markup=kb)
        except Exception as exc:
            print(f"[REQUEST NOTIFY] {rid}: {exc!r}")


# ---------- Feature helpers: alerts, request shortcut, reports, smart picks ----------
def is_series_alert(user_id, series_key):
    if not user_id:
        return False
    return bool(db.execute("SELECT 1 FROM series_alerts WHERE user_id=? AND series_key=?", (user_id, series_key)).fetchone())

def toggle_series_alert(user_id, series_key, series_title):
    if is_series_alert(user_id, series_key):
        db.execute("DELETE FROM series_alerts WHERE user_id=? AND series_key=?", (user_id, series_key))
        db.commit()
        return False
    db.execute("INSERT OR IGNORE INTO series_alerts(user_id,series_key,series_title,created_at) VALUES(?,?,?,?)",
               (user_id, series_key, series_title, datetime.now(timezone.utc).isoformat()))
    db.commit()
    return True

def _alert_button_row(user_id, episodes):
    try:
        first = episodes[0]
        info = parse_episode(first.get("title", ""), first.get("caption", ""))
        if not info:
            return [InlineKeyboardButton("🔎 بحث", callback_data="user_search")]
        on = is_series_alert(user_id, normalize(info["series"]))
        label = "🔕 إلغاء تنبيه الحلقات الجديدة" if on else "🔔 نبّهني عند نزول حلقات جديدة"
        return [InlineKeyboardButton(label, callback_data=f"alert_toggle:{first['source_id']}:{first['message_id']}")]
    except Exception:
        return [InlineKeyboardButton("🔎 بحث", callback_data="user_search")]

def _pending_request_matches(title, caption):
    """Pending user requests whose title matches a newly arrived post
    (a series request matches any new episode of that series)."""
    ep = parse_episode(title, caption)
    post_key = normalize(ep["series"]) if ep else (_title_match_key(title) or normalize(title))
    if not post_key:
        return []
    out = []
    for req in db.execute("SELECT * FROM requests WHERE status='pending'").fetchall():
        rk = _title_match_key(req["title"]) or normalize(req["title"])
        if rk and (rk == post_key or (len(rk) >= 4 and (rk in post_key or post_key in rk))):
            out.append(req)
    return out


async def _fulfill_request(bot, req, source_id, message_id):
    """Mark a request done and tell its owner, with a button that opens
    the post directly — the automatic twin of the admin «وفرته» button."""
    cur = db.execute("UPDATE requests SET status='done', answered_at=? WHERE id=? AND status='pending'",
                     (datetime.now(timezone.utc).isoformat(), req["id"]))
    db.commit()
    if not cur.rowcount:
        return
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🎬 افتحه الآن", callback_data=f"open:{source_id}:{message_id}")]])
    try:
        await bot.send_message(chat_id=req["user_id"],
                               text=tr(req["user_id"], "req_done", title=req["title"]),
                               reply_markup=kb)
    except Exception as exc:
        print(f"[REQUEST AUTO NOTIFY] {exc!r}")


async def notify_request_matches(source_id, message_obj):
    """Live arrivals only (like series alerts): fulfill matching requests."""
    if app is None:
        return
    try:
        caption = message_obj.message or ""
        lines = [x.strip() for x in caption.splitlines() if x.strip()]
        title = lines[0] if lines else ""
        if not title:
            return
        for req in _pending_request_matches(title, caption):
            await _fulfill_request(app.bot, req, source_id, int(message_obj.id))
    except Exception as exc:
        print(f"[REQUEST MATCH ERROR] {exc!r}")


async def sweep_request_matches(bot):
    """Daily sweep: fulfill pending requests that history indexing or a
    source backfill brought in while nobody was listening live."""
    try:
        for req in db.execute("SELECT * FROM requests WHERE status='pending'").fetchall():
            results = search_movies(req["title"], limit=1)
            if results and results[0].get("score", 0) >= 0.78:
                await _fulfill_request(bot, req, results[0]["source_id"], results[0]["message_id"])
    except Exception as exc:
        print(f"[REQUEST SWEEP ERROR] {exc!r}")


def _baghdad_day_key():
    return (datetime.now(timezone.utc) + timedelta(hours=3)).date().isoformat()


def claim_daily_bonus(user_id):
    """Claim today's entry bonus. Returns (claimed_now, balance)."""
    cur = db.execute("INSERT OR IGNORE INTO daily_claims(user_id,day_key,claimed_at) VALUES(?,?,?)",
                     (user_id, _baghdad_day_key(), datetime.now(timezone.utc).isoformat()))
    db.commit()
    if not cur.rowcount:
        return False, get_points(user_id)
    return True, add_points(user_id, DAILY_BONUS_POINTS)


def _month_bounds_baghdad(month_key=None):
    """(start_utc_iso, end_utc_iso, month_key) for a Baghdad month YYYY-MM."""
    tz3 = timezone(timedelta(hours=3))
    if month_key:
        y, m = int(month_key[:4]), int(month_key[5:7])
    else:
        now_b = datetime.now(tz3)
        y, m = now_b.year, now_b.month
    start_b = datetime(y, m, 1, tzinfo=tz3)
    end_b = datetime(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1, tzinfo=tz3)
    return start_b.astimezone(timezone.utc).isoformat(), end_b.astimezone(timezone.utc).isoformat(), f"{y}-{m:02d}"


def monthly_leaderboard(month_key=None, limit=10):
    """Monthly activity ranking: a successful invite is worth
    REF_POINTS_PER_INVITE activity points, each watched movie/episode 1.
    Owner and supervisors are excluded — they run the bot."""
    start, end, _mk = _month_bounds_baghdad(month_key)
    scores = {}
    for r in db.execute("SELECT referrer_id, COUNT(*) AS c FROM referrals WHERE created_at>=? AND created_at<? GROUP BY referrer_id", (start, end)).fetchall():
        scores.setdefault(r[0], {"user_id": r[0], "invites": 0, "watches": 0})["invites"] = int(r[1])
    for r in db.execute("SELECT user_id, COUNT(*) AS c FROM watch_history WHERE watched_at>=? AND watched_at<? GROUP BY user_id", (start, end)).fetchall():
        scores.setdefault(r[0], {"user_id": r[0], "invites": 0, "watches": 0})["watches"] = int(r[1])
    board = []
    for e in scores.values():
        if is_admin(e["user_id"]):
            continue
        e["score"] = e["invites"] * REF_POINTS_PER_INVITE + e["watches"]
        if e["score"] > 0:
            board.append(e)
    board.sort(key=lambda e: (-e["score"], -e["invites"], e["user_id"]))
    return board[:limit] if limit else board


async def _leaderboard_text(context, viewer_id, month_key=None):
    board = monthly_leaderboard(month_key, limit=10)
    _s, _e, mk = _month_bounds_baghdad(month_key)
    lines = [f"🏆 متصدرو {mk}",
             f"الترتيب بنقاط النشاط: الدعوة الناجحة = {REF_POINTS_PER_INVITE} نقاط، وكل مشاهدة = ١.",
             "بطل الشهر يربح VIP شهرًا كاملًا تلقائيًا ⭐", ""]
    if not board:
        lines.append("لسّا ما في نشاط هذا الشهر — كن أول واحد! 💪")
    medals = ["🥇", "🥈", "🥉"]
    for i, e in enumerate(board, 1):
        name = f"مستخدم {e['user_id']}"
        try:
            chat = await context.bot.get_chat(e["user_id"])
            name = (getattr(chat, "first_name", None) or getattr(chat, "title", None)
                    or (("@" + chat.username) if getattr(chat, "username", None) else None) or name)
        except Exception:
            pass
        mark = medals[i - 1] if i <= 3 else f"{i}."
        lines.append(f"{mark} {str(name)[:28]} — {e['score']} نقطة (دعوات {e['invites']} • مشاهدات {e['watches']})")
    full = monthly_leaderboard(month_key, limit=0)
    rank = next((i for i, e in enumerate(full, 1) if e["user_id"] == viewer_id), None)
    if rank and rank > 10:
        lines.append(f"\nأنت بالمركز {rank} — {full[rank - 1]['score']} نقطة. شدّ حيلك! 💪")
    elif rank:
        lines.append("\nأنت ضمن العشرة الأوائل 👏")
    return "\n".join(lines)


async def settle_monthly_champion(bot):
    """On the 1st of the month (Baghdad): last month's #1 wins a VIP month."""
    tz3 = timezone(timedelta(hours=3))
    now_b = datetime.now(tz3)
    if now_b.day != 1:
        return
    prev = now_b.replace(day=1) - timedelta(days=1)
    mk = f"{prev.year}-{prev.month:02d}"
    flag = f"champion_{mk}"
    if get_setting(flag):
        return
    board = monthly_leaderboard(mk, limit=1)
    if not board:
        set_setting(flag, "done")
        return
    w = board[0]
    exp = grant_vip(w["user_id"], VIP_DAYS)
    set_setting(flag, "done")
    try:
        await bot.send_message(chat_id=w["user_id"], text=(
            f"🏆 مبروك! أنت بطل {mk} — تصدّرت البوت بنقاط النشاط ({w['score']} نقطة: "
            f"دعوات {w['invites']} • مشاهدات {w['watches']}).\n"
            f"جائزتك: VIP شهر كامل ⭐ — مفعّلة لحد {exp[:10]}."))
    except Exception as exc:
        print(f"[CHAMPION NOTIFY] {exc!r}")
    if OWNER_ID:
        try:
            await bot.send_message(chat_id=OWNER_ID, text=(
                f"🏆 بطل {mk}: المستخدم {w['user_id']} برصيد {w['score']} نقطة نشاط "
                f"(دعوات {w['invites']} • مشاهدات {w['watches']}) — مُنح VIP {VIP_DAYS} يومًا تلقائيًا."))
        except Exception:
            pass


async def notify_series_alerts(source_id, message_obj):
    """When a NEW episode post arrives live in a source channel, tell every
    user who subscribed to alerts for that series. (Runs only from the live
    listener, never during history indexing.)"""
    if app is None:
        return
    try:
        caption = message_obj.message or ""
        lines = [x.strip() for x in caption.splitlines() if x.strip()]
        title = lines[0] if lines else ""
        info = parse_episode(title, caption)
        if not info:
            return
        key = normalize(info["series"])
        rows = db.execute("SELECT user_id FROM series_alerts WHERE series_key=?", (key,)).fetchall()
        if not rows:
            return
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("▶️ افتح الحلقة الجديدة", callback_data=f"open:{source_id}:{message_obj.id}")],
            [InlineKeyboardButton("🔕 إلغاء تنبيه هذا المسلسل", callback_data=f"alert_toggle:{source_id}:{message_obj.id}")],
        ])
        text = (f"🔔 نزلت حلقة جديدة من مسلسل تتابعُه!\n📺 {info['series']}\n"
                f"الموسم {info['season']} — الحلقة {info['episode']}")
        for r in rows:
            try:
                await app.bot.send_message(chat_id=r[0], text=text, reply_markup=kb)
            except Exception as exc:
                print(f"[ALERT SEND] user={r[0]}: {exc!r}")
        print(f"[ALERTS] {info['series']} S{info['season']}E{info['episode']}: notified {len(rows)} users")
    except Exception as exc:
        print(f"[ALERTS ERROR] {exc!r}")

_REQUEST_JUNK_WORDS = {
    "سلام", "السلام عليكم", "هاي", "هلو", "مرحبا", "اهلا", "هلا", "شكرا", "مشكور",
    "تست", "تجربة", "تجربه", "تمام", "اوكي", "حلو", "زين", "ممتاز", "فلم", "مسلسل",
    "طلب", "ابحث", "دور", "اريد فلم", "اريد مسلسل", "بليز",
    "hi", "hello", "test", "ok", "please",
}
_REQUEST_QUESTION_HEADS = ("شلون", "كيف", "وين", "ليش", "متى", "هل")

def _request_junk_reason(title):
    """Why this text is not a work request — or None when it can be a
    title. Users park greetings, questions, links and keyboard-mash in
    the request box, and every one used to land in the owner's list as
    a «request». Clear junk is refused before registration: it never
    reaches the panel and never consumes the weekly quota. Real titles
    are protected: a greeting word inside a longer title is fine (only
    an exact junk-word match is refused), and pure-number titles of
    3-4 digits stay allowed («1917», «300»)."""
    t = (title or "").strip()
    if not t:
        return "📩 الطلب فارغ — اكتب اسم الفلم أو المسلسل فقط."
    if re.search(r"https?://|t\.me/|www\.|@\w", t):
        return "📩 الروابط والمعرفات ما تنقبل طلبات — اكتب اسم الفلم أو المسلسل فقط."
    if len(t) > 90:
        return "📩 هذا طويل على اسم عمل — اكتب اسم الفلم أو المسلسل فقط."
    n = normalize(t)
    letters = [c for c in n if c.isalpha()]
    if n.isdigit():
        if 3 <= len(n) <= 4:
            return None
        return "📩 هذا رقم مو اسم عمل — اكتب اسم الفلم أو المسلسل فقط."
    if len(letters) < 2:
        return "📩 هذا ما يبين اسم عمل — اكتب اسم الفلم أو المسلسل فقط."
    if len(letters) / max(1, len(n.replace(" ", ""))) < 0.4:
        return "📩 هذا ما يبين اسم عمل — اكتب اسم الفلم أو المسلسل فقط."
    if n in _REQUEST_JUNK_WORDS:
        return "📩 اكتب اسم الفلم أو المسلسل اللي تريده — كلمة وحدة عامة ما تكفي."
    if any(n == h or n.startswith(h + " ") for h in _REQUEST_QUESTION_HEADS):
        return "📩 هذا سؤال مو اسم عمل — اكتب اسم الفلم أو المسلسل فقط، وإذا عندك سؤال استخدم الدعم."
    if len(set(letters)) == 1 and len(letters) >= 3:
        return "📩 هذا ما يبين اسم عمل — اكتب اسم الفلم أو المسلسل فقط."
    if re.search(r"(.)\1{4,}", n):
        return "📩 هذا ما يبين اسم عمل — اكتب اسم الفلم أو المسلسل فقط."
    toks = n.split()
    if toks and len(toks) >= 3 and len(set(toks)) == 1:
        return "📩 هذا ما يبين اسم عمل — اكتب اسم الفلم أو المسلسل فقط."
    return None


def _request_this_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📩 اطلب هذا من الإدارة بضغطة وحدة", callback_data="request_this")],
        [InlineKeyboardButton("🔎 بحث آخر", callback_data="user_search")],
    ])

async def _create_request(context, uid, display, title):
    cur = db.execute("INSERT INTO requests(user_id,user_name,title,status,created_at) VALUES(?,?,?,'pending',?)",
                     (uid, display or str(uid), title, datetime.now(timezone.utc).isoformat()))
    req_id = cur.lastrowid
    db.commit()
    await notify_admins_new_request(context, req_id, display or str(uid), title)
    return req_id

_SEARCH_MISS_NOTIFIED = set()

async def _notify_owner_search_miss(context, uid, query):
    """Owner's order 2026-12-30: search errors reach him so he knows.
    One notice per distinct failed name per Baghdad day — no spam."""
    if not OWNER_ID or uid == OWNER_ID:
        return
    _day = (datetime.now(timezone.utc) + timedelta(hours=3)).date().isoformat()
    _key = (_day, normalize(query))
    if _key in _SEARCH_MISS_NOTIFIED:
        return
    _SEARCH_MISS_NOTIFIED.add(_key)
    if len(_SEARCH_MISS_NOTIFIED) > 500:
        _SEARCH_MISS_NOTIFIED.clear(); _SEARCH_MISS_NOTIFIED.add(_key)
    _txt, _ents = _with_title_copy_entity(
        f"🔎 بحث ما لكه نتيجة\nالمطلوب: «{query}»\nمن المستخدم: {uid}\nإذا هذا العمل موجود بالمخزن، فهذا خطأ بحث — دزلي الاسم وأصلحه. (دوس على الاسم حتى ينسخ)", query)
    try:
        await context.bot.send_message(chat_id=OWNER_ID, text=_txt, entities=_ents or None)
    except Exception as exc:
        print(f"[SEARCH MISS NOTIFY] {exc!r}")

def log_search(user_id, query, found):
    try:
        db.execute("INSERT INTO search_log(user_id,query,normalized_query,found,created_at) VALUES(?,?,?,?,?)",
                   (user_id, str(query)[:200], normalize(query), int(bool(found)), datetime.now(timezone.utc).isoformat()))
        db.commit()
    except Exception as exc:
        print(f"[SEARCH LOG] {exc!r}")

def build_daily_report():
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    new_users = db.execute("SELECT COUNT(*) FROM users WHERE first_seen>=?", (since,)).fetchone()[0]
    searches = db.execute("SELECT COUNT(*) FROM search_log WHERE created_at>=?", (since,)).fetchone()[0]
    found_n = db.execute("SELECT COUNT(*) FROM search_log WHERE created_at>=? AND found=1", (since,)).fetchone()[0]
    failed_rows = db.execute("""SELECT normalized_query, COUNT(*) AS c FROM search_log
        WHERE created_at>=? AND found=0 AND normalized_query<>'' GROUP BY normalized_query ORDER BY c DESC LIMIT 8""", (since,)).fetchall()
    top_rows = db.execute("""SELECT m.title, COUNT(*) AS c FROM watch_history w
        JOIN messages m ON m.source_id=w.source_id AND m.message_id=w.message_id
        WHERE w.watched_at>=? GROUP BY m.title ORDER BY c DESC LIMIT 5""", (since,)).fetchall()
    pending = _pending_requests_count()
    total_posts = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    alert_subs = db.execute("SELECT COUNT(DISTINCT user_id) FROM series_alerts").fetchone()[0]
    lines = ["📊 تقرير البوت اليومي (آخر ٢٤ ساعة)", "",
             f"👥 مستخدمون جدد: {new_users}",
             f"🔎 عمليات بحث: {searches} (ناجحة: {found_n} — فاشلة: {searches - found_n})",
             f"📩 طلبات بانتظار الرد: {pending}",
             f"🔔 مستخدمون مفعّلين تنبيه الحلقات: {alert_subs}",
             f"🗄 إجمالي المنشورات المفهرسة: {total_posts}"]
    if top_rows:
        lines += ["", "🏆 الأكثر مشاهدة اليوم:"]
        lines += [f"{i}. {r[0][:44]} — {r[1]} مشاهدة" for i, r in enumerate(top_rows, 1)]
    if failed_rows:
        lines += ["", "🚫 انبحث وما انوجد (أضِف هاي للمخزن):"]
        lines += [f"{i}. {r[0]} — انطلب {r[1]} مرة" for i, r in enumerate(failed_rows, 1)]
    # Engagement block (his request, 2026-11-26): who actually used the
    # bot in the last 24 hours and what they did — owner report only.
    try:
        active_users = db.execute("""SELECT COUNT(*) FROM (
            SELECT user_id FROM search_log WHERE created_at>=?
            UNION SELECT user_id FROM watch_history WHERE watched_at>=?)""", (since, since)).fetchone()[0]
        watches = db.execute("SELECT COUNT(*) FROM watch_history WHERE watched_at>=?", (since,)).fetchone()[0]
        new_reqs = db.execute("SELECT COUNT(*) FROM requests WHERE created_at>=?", (since,)).fetchone()[0]
        new_favs = db.execute("SELECT COUNT(*) FROM favorites WHERE added_at>=?", (since,)).fetchone()[0]
        new_reports = db.execute("SELECT COUNT(*) FROM broken_reports WHERE created_at>=?", (since,)).fetchone()[0]
        new_posts = db.execute("SELECT COUNT(*) FROM messages WHERE indexed_at>=?", (since,)).fetchone()[0]
        active_vips = db.execute("SELECT COUNT(*) FROM vip_subs WHERE expires_at>?", (datetime.now(timezone.utc).isoformat(),)).fetchone()[0]
        top_searched = db.execute("""SELECT normalized_query, COUNT(*) AS c FROM search_log
            WHERE created_at>=? AND found=1 AND normalized_query<>'' GROUP BY normalized_query
            ORDER BY c DESC LIMIT 5""", (since,)).fetchall()
        lines += ["", "📈 تفاعل آخر ٢٤ ساعة:",
                  f"🧑‍🤝‍🧑 مستخدمون نشطون (بحث أو مشاهدة): {active_users}",
                  f"👁 عمليات مشاهدة وإرسال: {watches}",
                  f"📩 طلبات جديدة: {new_reqs}",
                  f"⭐ إضافات للمفضلة: {new_favs}",
                  f"🚨 بلاغات «لا يعمل»: {new_reports}",
                  f"🎬 منشورات جديدة انفهرست: {new_posts}",
                  f"🌟 مشتركو VIP النشطون الآن: {active_vips}"]
        if top_searched:
            lines += ["", "🔝 الأكثر بحثًا اليوم:"]
            lines += [f"{i}. {r[0]} — {r[1]} مرة" for i, r in enumerate(top_searched, 1)]
        if required_channels():
            sub_joins = db.execute("SELECT COUNT(*) FROM sub_verified WHERE first_passed_at>=?", (since,)).fetchone()[0]
            lines.append(f"📥 دخلوا عبر الاشتراك الإجباري (أول تحقق ناجح): {sub_joins}")
    except Exception as exc:
        print(f"[DAILY REPORT] engagement block failed: {exc!r}")
    return "\n".join(lines)

async def make_db_backup():
    """Consistent snapshot of the whole bot database (index, users, points,
    VIPs, settings) using SQLite's online backup — safe while the bot runs."""
    stamp = datetime.now(timezone(timedelta(hours=3))).strftime("%Y%m%d_%H%M")
    out = BASE_DIR / f"movie_index_backup_{stamp}.db"
    src = sqlite3.connect(str(DB_PATH))
    dst = sqlite3.connect(str(out))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return out


async def send_backup(bot, chat_id):
    path = await make_db_backup()
    try:
        size_mb = path.stat().st_size / (1024 * 1024)
        with open(path, "rb") as fh:
            await bot.send_document(chat_id=chat_id, document=fh, filename=path.name,
                caption=(f"💾 نسخة احتياطية من قاعدة بيانات البوت ({size_mb:.1f} MB)\n"
                         "بيها كل شي: الفهرس والمستخدمون والنقاط والاشتراكات والإعدادات.\n"
                         "إذا صار أي شي للقاعدة الأصلية، الاسترجاع: سمِّي هذا الملف movie_index_v3.db وحطّيه يم ملف البوت وشغّليه — يرجع كل شي مثل ما كان."))
    finally:
        try:
            path.unlink()
        except Exception:
            pass


async def _source_watchdog_loop():
    """Self-healing indexing (2026-11-27): every 30 minutes, re-attach
    any source whose live listener is missing and run an incremental
    catch-up scan. A channel whose startup attach failed — or whose
    new-post events were missed — must not stay invisible to users
    until somebody notices; the second store going quiet was exactly
    that failure."""
    while True:
        try:
            await asyncio.sleep(1800)
            if reader is None:
                continue
            for src in get_sources():
                sid = src["source_id"]
                try:
                    if sid not in source_handlers:
                        entity = await entity_for_source(src)
                        register_source_listener(sid, entity)
                        print(f"[WATCHDOG] re-attached listener: {src['title']}")
                    if sid not in index_tasks or index_tasks[sid].done():
                        index_tasks[sid] = asyncio.create_task(index_history(sid, False))
                except Exception as exc:
                    print(f"[WATCHDOG] {src['title']}: {exc!r}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[WATCHDOG] {exc!r}")
            await asyncio.sleep(300)


async def _daily_report_loop():
    """Send the owner a summary every day at 09:00 (Baghdad time, UTC+3)."""
    while True:
        try:
            now = datetime.now(timezone(timedelta(hours=3)))
            target = now.replace(hour=9, minute=0, second=0, microsecond=0)
            if target <= now:
                target += timedelta(days=1)
            await asyncio.sleep((target - now).total_seconds())
            if app is not None and OWNER_ID:
                await app.bot.send_message(chat_id=OWNER_ID, text=build_daily_report())
                try:
                    await send_backup(app.bot, OWNER_ID)
                except Exception as bexc:
                    print(f"[BACKUP] daily backup failed: {bexc!r}")
                try:
                    await sweep_request_matches(app.bot)
                    await settle_monthly_champion(app.bot)
                except Exception as cexc:
                    print(f"[DAILY EXTRAS] {cexc!r}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[DAILY REPORT] {exc!r}")
            await asyncio.sleep(3600)

def _find_series_anchor(series_key):
    """Find one indexed post of a series to reopen/continue it."""
    tokens = sorted(_word_tokens(series_key), key=len, reverse=True)
    rows = []
    if tokens:
        like = f"%{tokens[0]}%"
        rows = db.execute("""SELECT m.* FROM messages m JOIN sources s ON s.source_id=m.source_id
            WHERE s.active=1 AND (m.normalized_title LIKE ? OR m.normalized_caption LIKE ?)
            ORDER BY m.message_id""", (like, like)).fetchall()
    if not rows:
        rows = db.execute("""SELECT m.* FROM messages m JOIN sources s ON s.source_id=m.source_id
            WHERE s.active=1 ORDER BY m.message_id""").fetchall()
    for row in rows:
        ep = parse_episode(row["title"], row["caption"])
        if ep and normalize(ep["series"]) == series_key:
            return row["source_id"], row["message_id"], ep["series"]
    return None

# Smart wish understanding: genres/moods/audience in Arabic (incl. Iraqi) + English.
_WISH_GENRES = [
    (("ضحك", "كوميد", "مضحك", "فكاه", "comedy", "funny"), ("comedy", "كوميدي", "كوميديا", "ضحك")),
    (("رعب", "يخوف", "خوف", "horror", "scary"), ("horror", "رعب")),
    (("اكشن", "حماس", "قتال", "action"), ("action", "أكشن", "اكشن")),
    (("رومانس", "غرام", "romance"), ("romance", "رومانسي")),
    (("دراما", "حزين", "يبجي", "مؤثر", "drama"), ("drama", "دراما")),
    (("جريمه", "عصابات", "مافيا", "crime"), ("crime", "جريمة", "جريمه")),
    (("فضاء", "زمن", "مستقبل", "خيال علمي", "sci-fi", "science"), ("sci-fi", "science fiction", "فضاء", "زمن", "خيال")),
    (("تشويق", "غموض", "اثاره", "thriller", "mystery"), ("thriller", "mystery", "تشويق", "غموض", "إثارة")),
    (("عائلي", "عائله", "اطفال", "اهلي", "family", "animation"), ("family", "animation", "عائلي", "أطفال", "انيميشن")),
    (("حرب", "war"), ("war", "حرب")),
    (("تاريخ", "history"), ("history", "تاريخي")),
    (("انمي", "anime"), ("anime", "أنمي", "انمي")),
    (("رعب نفسي", "نفسي", "psychological"), ("psychological", "نفسي")),
    (("مغامر", "adventure"), ("adventure", "مغامرات")),
]
_WISH_STOP = {"اريد", "ريد", "فلم", "فيلم", "مسلسل", "شي", "شئ", "عن", "علي", "ويا", "مع", "اليوم",
              "اشاهد", "شاهد", "اتفرج", "حلو", "زين", "قوي", "كلش", "هواي", "اريدن", "ممكن", "لو",
              "بس", "اريد", "يد", "من", "في", "الى", "ان", "اني", "احب", "نوع", "افلام", "مسلسلات"}

def smart_recommend(wish, limit=5, exclude=frozenset()):
    """Understand a free-text wish ('أريد فلم يضحكني', 'مسلسل جريمة', 'شي ويا أهلي')
    and rank indexed movies/series for it using genre/mood terms, the full
    indexed descriptions, type (movie vs series) and era hints."""
    w = normalize(wish)
    if not w:
        return []
    tokens = _word_tokens(w)
    genre_terms, matched = [], 0
    for triggers, terms in _WISH_GENRES:
        hit = False
        for trig in triggers:
            tn = normalize(trig)
            if len(tn) <= 3:
                if tn in tokens:
                    hit = True
                    break
            elif tn in w:
                hit = True
                break
        if hit:
            matched += 1
            for t in terms:
                if t not in genre_terms:
                    genre_terms.append(t)
    want_series = any(k in w for k in ("مسلسل", "حلقات", "مواسم"))
    want_movie = any(k in tokens for k in ("فلم", "فيلم")) or "movie" in tokens
    era_old = any(k in w for k in ("قديم", "كلاسيك", "تسعينات", "ثمانينات"))
    era_new = any(k in w for k in ("جديد", "حديث", "هالسنه"))
    topic_tokens = [t for t in tokens if t not in _WISH_STOP and len(t) > 2]
    query_terms = topic_tokens + genre_terms
    pool_tokens = query_terms if query_terms else tokens
    rowids = _candidate_rowids(pool_tokens)
    if rowids:
        rows = _rows_by_rowids(rowids)
        # A poster/description post may be the one matching the query while
        # the watchable video post of the same album carries no caption —
        # pull the album's video/document posts into the pool as well, so
        # the work itself (not its poster) can be suggested.
        try:
            have = {(r["source_id"], r["message_id"]) for r in rows}
            extra = []
            for r in list(rows):
                if r["media_type"] == "photo" and r["grouped_id"]:
                    for sib in db.execute("""SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id
                       WHERE s.active=1 AND m.source_id=? AND m.grouped_id=? AND m.media_type IN ('video','document')""",
                                          (r["source_id"], r["grouped_id"])).fetchall():
                        k = (sib["source_id"], sib["message_id"])
                        if k not in have:
                            extra.append(sib); have.add(k)
            if extra:
                rows = rows + extra
        except Exception:
            pass
    else:
        rows = db.execute("""SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id
           WHERE s.active=1 ORDER BY m.message_id DESC LIMIT 3000""").fetchall()
    qtext = " ".join(query_terms) if query_terms else w
    scored = []
    for row in rows:
        if row["media_type"] == "photo":
            # A poster alone is not a watchable work — never suggest it.
            # (Works that also have a video post are represented by it.)
            continue
        ep = parse_episode(row["title"], row["caption"])
        if want_series and not ep:
            continue
        if want_movie and ep:
            continue
        base = score_result(qtext, row) if query_terms else 0.35
        title_n = normalize(row["title"] or "")
        cap_n = normalize(row["caption"] or "")
        genre_hits = 0
        for term in genre_terms:
            tn = normalize(term)
            if tn and (tn in cap_n or tn in title_n):
                genre_hits += 1
        if genre_terms and not genre_hits and row["grouped_id"]:
            # The work's description often sits on its paired poster post
            # (same album), while the video post itself carries no caption.
            # Judge the work by its full text, not the video post alone.
            try:
                sib = db.execute("SELECT caption FROM messages WHERE source_id=? AND grouped_id=? AND message_id!=?",
                                 (row["source_id"], row["grouped_id"], row["message_id"])).fetchall()
                sib_text = normalize(" ".join((x[0] or "") for x in sib))
                for term in genre_terms:
                    tn = normalize(term)
                    if tn and tn in sib_text:
                        genre_hits += 1
            except Exception:
                pass
        topic_hits = sum(1 for t in topic_tokens if t in cap_n or t in title_n)
        bonus = min(genre_hits * 0.07, 0.30) + min(topic_hits * 0.08, 0.24)
        year_m = re.search(r"\b(19\d{2}|20\d{2})\b", row["title"] or "")
        if year_m:
            y = int(year_m.group(1))
            if era_old and y <= 2000:
                bonus += 0.08
            if era_new and y >= 2020:
                bonus += 0.08
        s = base * 0.70 + bonus
        # A clear intent hit (the wanted genre/mood or topic words actually
        # appear in the film's own title/description) is a strong signal even
        # when the generic text score is low.
        if genre_hits or topic_hits:
            s = max(s, 0.45 + min(genre_hits + topic_hits, 4) * 0.05)
        if genre_terms and not genre_hits:
            # The user asked for a specific genre: a work that never
            # mentions it in its title/caption is not a match, however
            # high its generic text score is.
            continue
        if s < 0.28 or not (genre_hits or topic_hits or base >= 0.40):
            continue
        scored.append((s, row, ep))
    scored.sort(key=lambda item: item[0], reverse=True)
    excl_groups = set()
    for _ident in exclude:
        try:
            _s, _m = str(_ident).split(":")
            _r = db.execute("SELECT title FROM messages WHERE source_id=? AND message_id=?",
                            (int(_s), int(_m))).fetchone()
        except Exception:
            _r = None
        if _r:
            excl_groups.add(_movie_group_key(_r[0]))
    out, seen = [], set()
    for s, row, ep in scored:
        if row["grouped_id"]:
            key = ("group", row["grouped_id"])
        elif ep:
            key = ("series", normalize(ep["series"]))
        else:
            key = ("movie", _movie_group_key(row["title"]))
        if key in seen:
            continue
        seen.add(key)
        ident = f"{row['source_id']}:{row['message_id']}"
        if ident in exclude:
            continue
        if not ep and _movie_group_key(row["title"]) in excl_groups:
            continue
        out.append({"source_id": row["source_id"], "message_id": row["message_id"],
                    "title": row["title"], "score": s, "is_episode": bool(ep)})
        if len(out) >= limit:
            break
    return out

def _vip_only_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⭐ اشتراك VIP", callback_data="vip_info")],
        [InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")]])


def user_menu_kb(user_id=None):
    vip = False
    if user_id:
        try:
            vip = is_vip(user_id)
        except Exception:
            vip = False
    rows = [[InlineKeyboardButton("🔎 بحث عن فلم أم مسلسل", callback_data="user_search")]]
    rows.append([InlineKeyboardButton("📩 طلب فلم أو مسلسل", callback_data="user_request", style="success")])
    rows.append([InlineKeyboardButton("🔥 الأكثر مشاهدة", callback_data="trending_now", style="success")])
    vip_row = [InlineKeyboardButton("⭐ اشتراك VIP", callback_data="vip_info", style="success")]
    if vip:
        vip_row.append(InlineKeyboardButton("🆘 دعم VIP ⚡", callback_data="support_menu"))
    rows.append(vip_row)
    rows.append([InlineKeyboardButton("🎲 اقترح لي فلم السهرة", callback_data="mood_ask", style="success"),
                 InlineKeyboardButton("▶️ كمّل مسلسلاتي", callback_data="my_series")])
    rows.append([InlineKeyboardButton("🎁 VIP مجاني", callback_data="points_page", style="success")])
    rows.append([InlineKeyboardButton("🕘 آخر ما شاهدت", callback_data="recent_watched"),
                 InlineKeyboardButton("⭐ مفضلاتي", callback_data="my_favorites")])
    rows.append([InlineKeyboardButton("💬 تواصل معنا | مشاكل • تمويل • إعلان", url="https://t.me/scc39")])
    rows.append([InlineKeyboardButton("طريقة الاستخدام", callback_data="how_to_use", style="success")])
    return InlineKeyboardMarkup(rows)


def saved_items_kb(rows, prefix, username=None):
    buttons=[]
    for r in rows:
        buttons.append([InlineKeyboardButton(f"🎬 {r['title'][:42]}", callback_data=f"open:{r['source_id']}:{r['message_id']}"), InlineKeyboardButton("❌ إزالة" if prefix == "favorite" else "⭐ حفظ", callback_data=f"favorite:{r['source_id']}:{r['message_id']}")])
        if username and prefix == "favorite":
            _sb = _share_button(username, r['source_id'], r['message_id'], r['title'])
            if _sb: buttons.append([_sb])
    buttons.append([InlineKeyboardButton("🔎 بحث", callback_data="user_search"), InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
    return InlineKeyboardMarkup(buttons)

def get_setting(key, default=""):
    row = db.execute("SELECT value FROM bot_settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(key, value):
    db.execute("INSERT OR REPLACE INTO bot_settings(key,value) VALUES(?,?)", (key, str(value)))
    db.commit()


async def notify_admins(bot, text):
    """Send an admin notification to the owner and every supervisor."""
    targets = set()
    if OWNER_ID:
        targets.add(OWNER_ID)
    try:
        for r in db.execute("SELECT user_id FROM supervisors").fetchall():
            targets.add(r[0])
    except Exception:
        pass
    for t in targets:
        try:
            await bot.send_message(chat_id=t, text=text)
        except Exception:
            pass


def _notify_page():
    nu = get_setting("notify_new_user", "0") == "1"
    nv = get_setting("notify_vip", "1") == "1"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"👤 دخول مستخدم جديد: {'✅ مفعّل' if nu else '❌ معطّل'}", callback_data="notify_toggle:new_user")],
        [InlineKeyboardButton(f"⭐ تفعيل VIP: {'✅ مفعّل' if nv else '❌ معطّل'}", callback_data="notify_toggle:vip")],
        [InlineKeyboardButton("⬅️ رجوع", callback_data="admin_home")]])
    text = ("🔔 إشعارات الإدارة\n\n"
            "• دخول مستخدم جديد: من يفعَّل، يوصلك إشعار (للمالك والمشرفين) بكل مستخدم جديد ويا اسمه ويوزره وآيديه.\n"
            "• تفعيل VIP: إشعار بكل اشتراك VIP جديد — بالنجوم أو بالنقاط.\n\n"
            "اضغط على أي سطر للتبديل:")
    return text, kb


def get_points(user_id):
    row = db.execute("SELECT points FROM user_points WHERE user_id=?", (user_id,)).fetchone()
    return row[0] if row else 0


def add_points(user_id, amount):
    db.execute("INSERT INTO user_points(user_id,points) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET points=points+excluded.points",
               (user_id, amount))
    db.commit()
    return get_points(user_id)


def spend_points(user_id, amount):
    cur = db.execute("UPDATE user_points SET points=points-? WHERE user_id=? AND points>=?", (amount, user_id, amount))
    db.commit()
    return cur.rowcount > 0


def invite_count(user_id):
    return db.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id=?", (user_id,)).fetchone()[0]


def is_vip(user_id):
    """Active VIP (Telegram Stars) subscriber; owner/supervisors always count."""
    if not user_id:
        return False
    if is_admin(user_id):
        return True
    try:
        row = db.execute("SELECT expires_at FROM vip_subs WHERE user_id=?", (user_id,)).fetchone()
        if row and row[0]:
            return datetime.fromisoformat(row[0]) > datetime.now(timezone.utc)
    except Exception:
        pass
    return False


def vip_expiry(user_id):
    try:
        row = db.execute("SELECT expires_at FROM vip_subs WHERE user_id=?", (user_id,)).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def grant_vip(user_id, days, stars=0):
    """Activate or extend a VIP subscription; returns the new expiry ISO text."""
    now = datetime.now(timezone.utc)
    base = now
    old_stars = 0
    row = db.execute("SELECT expires_at, total_stars FROM vip_subs WHERE user_id=?", (user_id,)).fetchone()
    if row:
        old_stars = row[1] or 0
        if row[0]:
            try:
                cur = datetime.fromisoformat(row[0])
                if cur > now:
                    base = cur
            except Exception:
                pass
    exp = (base + timedelta(days=days)).isoformat()
    db.execute("INSERT OR REPLACE INTO vip_subs(user_id,expires_at,total_stars,updated_at) VALUES(?,?,?,?)",
               (user_id, exp, old_stars + int(stars or 0), now.isoformat()))
    db.commit()
    return exp


_T = {
    "welcome": {
        "ar": "🎬 أهلاً بك في مكتبة الأفلام والمسلسلات 🍿\n\n🔎 اكتب اسم الفيلم أو المسلسل — وسيُفتح أفضل تطابق تلقائيًا، بدون قوائم ولا تعقيد.\n\n🆘 للدعم وحل المشاكل، أو للتمويل والإعلانات: تواصل معنا من زر الدعم بالأسفل.",
        "en": "🎬 Welcome to the Movies & Series library 🍿\n\n🔎 Type the name of a movie or series — the best match opens automatically, no lists, no fuss.\n\n🆘 For support and issues, or for funding and ads: contact us from the support button below."},
    "guide": {
        "ar": "🎬 طريقة الاستخدام\nدليلك السريع للمكتبة 🍿\n\n🔎 البحث بالكتابة\nاكتب اسم الفلم أو المسلسل هنا مباشرة — ويوصلك بدون أزرار.\nبالعربي أو الإنجليزي، وحتى لو نقص حرف.\n\n🚀 جرّب بنفسك هسه\nاكتب «حرب» — أو امسح هذا الاسم وحط اسم أي فلم مشهور من يمك، وشوف النتيجة.\n\n📸 البحث بصورة\nدز بوستر أو لقطة من فلم — يتعرف عليه البوت ويبحث عنه.\nأو اكتب اسم الفلم بتعليق الصورة.\n\n🎲 فلم السهرة\nمحتار؟ اضغط الزر واكتب النوع اللي يعجبك: أكشن، رومانسي، رعب...\nويقترح لك من المكتبة نفسها.\n\n📩 الطلبات\nما لقيت عملك؟ اطلبه — ويوصلك تنبيه أول ما يتوفر.\n\n⭐ أعمالك\nمن «مفضلاتي» و«مسلسلاتي» ترجع لأفلامك ومسلسلاتك بسرعة، بأي وقت.",
        "en": "🎬 How to use\nYour quick guide to the library 🍿\n\n🔎 Search by typing\nType a movie or series name right here — it arrives, no buttons.\nArabic or English, even with a letter missing.\n\n🚀 Try it right now\nType «War» — or erase that name and put any famous movie you like, and see the result.\n\n📸 Search by picture\nSend a poster or a still — the bot recognises it and searches for it.\nOr write the title in the photo caption.\n\n🎲 Tonight's movie\nNot sure? Tap the button and write the kind you like: action, romance, horror...\nIt suggests from the library itself.\n\n📩 Requests\nCan't find your title? Request it — you'll be notified the moment it's available.\n\n⭐ Your titles\nFrom «My favourites» and «My series» you get back to your movies and series fast, any time."},
    "picker": {
        "ar": "🌐 اختر لغتك — Choose your language\n\n🍿🎬 أهلاً بك في مكتبة الأفلام والمسلسلات.\nWelcome to the Movies & Series library.",
        "en": "🌐 اختر لغتك — Choose your language\n\n🍿🎬 أهلاً بك في مكتبة الأفلام والمسلسلات.\nWelcome to the Movies & Series library."},
    "sub_required": {
        "ar": "🔒 الاشتراك الإجباري\n\nلم تشترك بالقناة المطلوبة، اشترك أولًا حتى تتمكن من تشغيل البوت واستخدام البحث.\n\nاشترك في جميع القنوات المطلوبة من الأزرار أعلاه، ثم اضغط «تحقّق من الاشتراك».",
        "en": "🔒 Forced subscription\n\nYou haven't joined the required channel yet. Subscribe first to use the bot and search.\n\nJoin all required channels from the buttons above, then tap «Verify subscription»."},
    "check_ok": {
        "ar": "✅ تم التحقق من اشتراكك بنجاح!\n\nأصبح بإمكانك استخدام البوت. أرسل اسم الفيلم أو المسلسل للبحث.",
        "en": "✅ Your subscription is verified!\n\nYou can use the bot now. Send a movie or series name to search."},
    "check_fail": {
        "ar": "❌ لم تشترك بالقناة المطلوبة، اشترك أولًا حتى تتمكن من تشغيل البوت.",
        "en": "❌ You haven't joined the required channel yet — join first to use the bot."},
    "search_prompt": {
        "ar": "🎬 أرسل اسم الفيلم أو المسلسل الذي تريد البحث عنه.\n📸 أو أرسل صورة البوستر وسأحاول التعرف عليه.",
        "en": "🔎 Send the name of the movie or series you want to search for.\n📸 Or send a poster image and I will try to identify it."},
    "request_prompt": {
        "ar": "📩 اكتب اسم الفيلم أو المسلسل فقط — بدون أي إضافات — وسيصل طلبك للمالك والمشرفين.",
        "en": "📩 Type the name of the movie or series you want to request — it will reach the owner and supervisors."},
    "mood_ask": {
        "ar": "🎲 اكتب لي شنو تريد بكلماتك، وأفهمك:\nمثال: «أريد فلم يضحكني» — «مسلسل جريمة مشوّق» — «شي أشاهده ويا أهلي» — «فلم عن السفر بالزمن» — «فلم أكشن جديد»\nتكدر هم تكتب لي طلبك مباشرة بأي وقت بدون ما تضغط الزر — وإذا مفعّل مفتاح الذكاء الاصطناعي، أرتب لك الأفضل وأكتب لك سبب كل ترشيح، وتكدر تطلب «أقوى» أو «أخف» بالأزرار.",
        "en": "🎲 Tell me what you're in the mood for, in your own words:\nExamples: «a comedy to make me laugh» — «a gripping crime series» — «something to watch with family» — «a time-travel movie» — «a new action film»\nYou can also type your wish anytime without pressing the button — and if the AI key is on, I'll rank the best matches with a reason for each, and you can refine with the «Stronger» / «Lighter» buttons."},
    "req_short": {"ar": "اكتب اسم الفيلم أو المسلسل بشكل أوضح.", "en": "Type the movie or series name more clearly."},
    "req_ok": {
        "ar": "✅ تم استلام طلبك: «{title}»\nوصل للإدارة (المالك والمشرفين)، وإذا توفر أو ردّوا عليك يوصلك إشعار هنا.",
        "en": "✅ Request received: «{title}»\nIt reached the admins (owner + supervisors). If it becomes available or they reply, you'll get a message here."},
    "sup_short": {"ar": "اكتب رسالتك بشكل أوضح حتى توصل للدعم.", "en": "Describe your message more clearly so support can help."},
    "sup_ok": {
        "ar": "✅ وصلت رسالتك للدعم (#{tid}). نرد عليك هنا بأقرب وقت.",
        "en": "✅ Your message reached support (#{tid}). We'll reply here as soon as possible."},
    "wish_short": {"ar": "اكتب شنو تريد أوضح — مثال: أريد فلم كوميدي، أو مسلسل جريمة.", "en": "Tell me more clearly what you want — e.g. a comedy movie, or a crime series."},
    "wish_none": {
        "ar": "🚧 اللي يناسب طلبك جاري إضافته للبوت — يتوفر قريبًا. تكدر تطلبه من الإدارة بضغطة وحدة:",
        "en": "🚧 What matches your wish is being added to the bot — available soon. You can request it from the admins with one tap:"},
    "wish_head": {"ar": "🎲 فهمتك — طلبك: «{wish}»", "en": "🎲 Got it — your wish: «{wish}»"},
    "wish_pick": {"ar": "اضغط أي واحد ويوصلك:", "en": "Tap any title and it will be sent to you:"},
    "ai_limited": {
        "ar": "ℹ️ خلّصت ترشيحات الذكاء المجانية لهاليوم، فهاي من النظام العادي — ⭐ مشتركو VIP ترشيحاتهم بالذكاء بلا حدود.",
        "en": "ℹ️ You've used up today's free AI recommendations, so these came from the standard engine — ⭐ VIP members get unlimited AI recommendations."},
    "wish_more_head": {"ar": "🎲 اقتراحات ثانية لطلبك: «{wish}»", "en": "🎲 More suggestions for your wish: «{wish}»"},
    "refine_stronger": {"ar": "أقوى وأجرأ من الاقتراحات السابقة", "en": "stronger & bolder than the previous ones"},
    "refine_lighter": {"ar": "أخف وأهدأ من الاقتراحات السابقة", "en": "lighter & calmer than the previous ones"},
    "mood_first": {"ar": "🎲 اكتب لي أول مرة شنو تريد — مثال: أريد فلم رعب.", "en": "🎲 First time — tell me what you want, e.g. a horror movie."},
    "mood_done": {
        "ar": "خلصت الاقتراحات المناسبة لطلبك من المخزن. جرّب طلب ثاني أو اطلب من الإدارة:",
        "en": "That's all the matching suggestions in the library for this wish. Try another wish, or request it from the admins:"},
    "pick_exact": {
        "ar": "✍️ ما لقيت تطابقًا مطابقًا للاسم المكتوب. اختَر الفيلم أو المسلسل الصحيح من الخيارات، وبعد اختيارك أرسله لك:",
        "en": "✍️ No exact match for the typed name. Pick the right movie or series from the options and I'll send it to you:"},
    "no_results": {
        "ar": "🚧 هذا العنوان جاري إضافته للبوت — يتوفر قريبًا إن شاء الله.\nتكدر تطلبه من الإدارة بضغطة وحدة وخلي الباقي علينا:",
        "en": "🚧 This title is being added to the bot — it will be available soon.\nYou can request it from the admins with one tap and leave the rest to us:"},
    "gone": {"ar": "هذا المحتوى لم يعد موجودًا في الفهرس.", "en": "This content is no longer in the index."},
    "fav_added": {"ar": "⭐ تمت الإضافة إلى مفضلاتك.", "en": "⭐ Added to your favorites."},
    "fav_removed": {"ar": "تمت الإزالة من مفضلاتك.", "en": "Removed from your favorites."},
    "fav_error": {"ar": "تعذر تحديث المفضلات. جرّب مرة ثانية.", "en": "Couldn't update favorites. Try again."},
    "hist_empty": {"ar": "🕘 ما عندك سجل مشاهدة بعد. افتح أي فيلم من نتائج البحث حتى يظهر هنا.", "en": "🕘 You have no watch history yet. Open any movie from search results and it will appear here."},
    "hist_head": {"ar": "🕘 آخر ما شاهدت (الأحدث أولًا):", "en": "🕘 Recently watched (newest first):"},
    "fav_empty": {"ar": "⭐ مفضلاتك فارغة. ابحث عن فيلم واضغط ⭐ لإضافته.", "en": "⭐ Your favorites are empty. Search for a movie and tap ⭐ to add it."},
    "fav_head": {"ar": "⭐ قائمة مفضلاتك:", "en": "⭐ Your favorites:"},
    "movie_gone": {"ar": "هذا الفلم لم يعد موجودًا بالمخزن.", "en": "This movie is no longer in the library."},
    "desc_series_note": {"ar": "هذا مسلسل — وصفه ومعلوماته توصلك ويا الحلقات من تفتحه.", "en": "This is a series — its description and info arrive with the episodes when you open it."},
    "alert_not_series": {"ar": "هذا مو مسلسل — التنبيهات للحلقات الجديدة من المسلسلات بس.", "en": "This isn't a series — alerts are only for new episodes of series."},
    "alert_on": {"ar": "🔔 تم تفعيل التنبيه لمسلسل «{series}» — أول ما تنزل حلقة جديدة يوصلك إشعار.", "en": "🔔 Alerts on for «{series}» — you'll be notified the moment a new episode lands."},
    "alert_off": {"ar": "🔕 تم إلغاء تنبيه مسلسل «{series}».", "en": "🔕 Alerts turned off for «{series}»."},
    "vip_status_active": {"ar": "⭐ أنت مشترك VIP — اشتراكك فعّال حتى {date}.", "en": "⭐ You're a VIP member — active until {date}."},
    "vip_status_admin": {"ar": "⭐ أنت من الإدارة — مميزات VIP مفعّلة لك دائمًا.", "en": "⭐ You're an admin — VIP perks are always on for you."},
    "vip_status_free": {"ar": "أنت على الخطة المجانية حاليًا.", "en": "You're on the free plan right now."},
    "vip_info": {
        "ar": "⭐ اشتراك VIP\n\n{status}\n\nمميزات VIP:\n• 🤖 ترشيحات الذكاء الاصطناعي بلا حدود (المجاني محدود يوميًا)\n• 🚫 بدون اشتراك إجباري بالقنوات — تتجاوزه مباشرة\n• ⚡ أولوية بطلبات الأفلام والدعم\n• ⭐ شارة VIP\n\nالسعر: {price} نجمة تيليجرام لمدة {days} يوم — الدفع داخل تيليجرام نفسه بالنجوم.",
        "en": "⭐ VIP subscription\n\n{status}\n\nVIP perks:\n• 🤖 Unlimited AI recommendations (the free plan is daily-limited)\n• 🚫 No forced channel subscription — you skip it\n• ⚡ Priority for requests and support\n• ⭐ VIP badge\n\nPrice: {price} Telegram Stars for {days} days — paid inside Telegram with Stars."},
    "vip_invoice_title": {"ar": "⭐ اشتراك VIP — بوت الأفلام", "en": "⭐ VIP subscription — Movies bot"},
    "vip_invoice_desc": {"ar": "ترشيحات ذكاء بلا حدود + تجاوز الاشتراك الإجباري + أولوية الطلبات لمدة {days} يوم.", "en": "Unlimited AI recommendations + skip forced subscription + priority requests for {days} days."},
    "vip_price_label": {"ar": "VIP — {days} يوم", "en": "VIP — {days} days"},
    "vip_invoice_error": {"ar": "صار خلل بإرسال الفاتورة. جرّب بعد قليل، وإذا استمرت المشكلة راسل الدعم من زر «🆘 الدعم».", "en": "Something went wrong sending the invoice. Try again shortly — if it persists, contact support from the «🆘 Support» button."},
    "vip_success": {
        "ar": "⭐ مبروك! صرت مشترك VIP.\nاشتراكك فعّال حتى {date}.\nانفتحت لك: ترشيحات ذكاء بلا حدود، تجاوز الاشتراك الإجباري، وأولوية الطلبات.",
        "en": "⭐ Congrats! You're a VIP member now.\nYour subscription is active until {date}.\nUnlocked: unlimited AI recommendations, skipping forced subscription, and request priority."},
    "support_vip_note": {
        "ar": "⚡ أنت VIP — رسائلك تظهر للإدارة بأولوية ويا شارة ⭐ وتنرد أسرع.",
        "en": "⚡ You're VIP — your messages reach the admins with priority and a ⭐ badge."},
    "support_menu_body": {
        "ar": "🆘 الدعم\n\nشنو تحتاج؟\n• تطلب أي فلم أو مسلسل ما لقيته بالبحث.\n• أو تبلّغ عن مشكلة (فلم ما يوصل، خطأ، أي شي).\nالمالك والمشرفون يشوفون رسالتك ويردون عليك هنا.",
        "en": "🆘 Support\n\nWhat do you need?\n• Request any movie or series you couldn't find in search.\n• Or report a problem (a movie that won't play, an error, anything).\nThe owner and supervisors see your message and reply here."},
    "support_report_prompt": {
        "ar": "⚠️ اكتب مشكلتك برسالة وحدة واشرحها زين (مثلًا: اسم الفلم + شنو صار)، وتصل للمالك والمشرفين فورًا.",
        "en": "⚠️ Describe your problem in one message, with details (e.g. the movie name + what happened). It reaches the owner and supervisors instantly."},
    "req_replied": {"ar": "💬 رد الإدارة على طلبك «{title}»:\n\n{value}", "en": "💬 Admin reply to your request «{title}»:\n\n{value}"},
    "req_done": {"ar": "✅ تم توفير طلبك: «{title}»\nابحث عنه الآن في البوت وستجده.", "en": "✅ Your request is now available: «{title}»\nSearch for it in the bot and you'll find it."},
    "sup_replied": {"ar": "💬 رد الدعم على رسالتك:\n\n{value}", "en": "💬 Support reply to your message:\n\n{value}"},
    "series_none": {"ar": "📺 ما عندك مسلسلات بدأتها بعد. ابحث عن مسلسل وافتحه، وبعدها يظهر هنا حتى تكمل من وين وقفت.", "en": "📺 You haven't started any series yet. Search for a series and open it, then it will appear here so you can continue where you stopped."},
    "series_head": {"ar": "▶️ مسلسلاتك — اضغط أي مسلسل وأرسل لك الحلقات اللي ما وصلتك بعد، من وين وقفت بالضبط:", "en": "▶️ Your series — tap any series and I'll send the episodes you haven't received yet, exactly where you stopped:"},
    "user_menu_title": {"ar": "قائمة المستخدم:", "en": "User menu:"},
    "no_sure": {
        "ar": "🚧 جاري إضافة هذا العنوان للبوت — جرّب كتابته بشكل أوضح، أو اطلبه من الإدارة بضغطة وحدة:",
        "en": "🚧 This title is being added to the bot — try writing it more clearly, or request it from the admins with one tap:"},
    "points_page": {
        "ar": "🎁 VIP مجاني\n\nرصيدك: {points} نقطة\nدعوت بنجاح: {invites} مستخدم\nكل دعوة ناجحة = {per} نقاط (مستخدم جديد ينضم من رابطك).\n\nرابط دعوتك — ابعثه لأصدقائك:\n{link}\n\nبدّل نقاطك بأيام VIP من الأزرار تحت 👇",
        "en": "🎁 Free VIP\n\nYour balance: {points} points\nSuccessful invites: {invites}\nEach successful invite = {per} points (a new user joining via your link).\n\nYour invite link — send it to friends:\n{link}\n\nRedeem your points for VIP days with the buttons below 👇"},
    "ref_notify": {
        "ar": "🎉 انضم مستخدم جديد عبر رابط دعوتك! ربحت {per} نقاط — رصيدك صار {points} نقطة. بدّلها بأيام VIP من «🎁 VIP مجاني».",
        "en": "🎉 A new user joined via your invite link! You earned {per} points — your balance is now {points}. Redeem them for VIP days in «🎁 Free VIP»."},
    "redeem_menu": {
        "ar": "🎁 استبدال النقاط بـVIP\n\nرصيدك: {points} نقطة\nاختر المدة:\n• ٧ أيام VIP — {c7} نقطة\n• ٣٠ يوم VIP — {c30} نقطة",
        "en": "🎁 Redeem points for VIP\n\nYour balance: {points} points\nChoose a duration:\n• 7 VIP days — {c7} points\n• 30 VIP days — {c30} points"},
    "redeem_ok": {
        "ar": "🎉 مبروك! استبدلت {cost} نقطة بـ{days} أيام VIP. اشتراكك ساري لحد {date}.",
        "en": "🎉 Done! You redeemed {cost} points for {days} VIP days. Your subscription is active until {date}."},
    "redeem_poor": {
        "ar": "نقاطك ما تكفي: عندك {points} وتحتاج {cost}. ادعُ أصدقاء أكثر برابط دعوتك.",
        "en": "Not enough points: you have {points} and need {cost}. Invite more friends with your link."},
    "prog_line": {
        "ar": "📺 {name}\nآخر حلقة وصلتك: {last} • شفت {done} من {total} ({pct}٪) — الباقي {left}\n{bar}",
        "en": "📺 {name}\nLast episode sent to you: {last} • watched {done} of {total} ({pct}%) — {left} left\n{bar}"},
    "prog_line_done": {
        "ar": "📺 {name}\n✅ كملت كل الحلقات المتوفرة ({total}) — إذا نزلت جديدة توصلك بالتنبيه إذا مفعّله.",
        "en": "📺 {name}\n✅ You've got every available episode ({total}) — new ones will reach you via alerts if enabled."},
    "trend_ai_head": {
        "ar": "🤖 مختارات الذكاء من الرائج هالأسبوع:",
        "en": "🤖 AI picks from this week's trends:"},
    "trend_searched_head": {
        "ar": "🔎 الأكثر بحثًا هالأسبوع:",
        "en": "🔎 Most searched this week:"},
    "trend_fill": {
        "ar": "🔥 ورائجة الآن عند المستخدمين:",
        "en": "🔥 Also trending with users right now:"},
    "trending_head": {
        "ar": "🔥 الأكثر مشاهدة — هالأسبوع عند مستخدمي البوت:",
        "en": "🔥 Most watched — this week by the bot's users:"},
    "actor_head": {
        "ar": "🎭 أعمال «{name}» الموجودة بالمكتبة ({count}):",
        "en": "🎭 Works of «{name}» in the library ({count}):"},
    "trending_empty": {
        "ar": "🔥 ما عندنا مشاهدات كافية بعد حتى تظهر قائمة الأكثر مشاهدة. شاهد كم فلم وارجع بعدين.",
        "en": "🔥 Not enough watches yet to show the most-watched list. Watch a few movies and check back."},
    "autodelete_note": {
        "ar": "⏳ تنبيه مهم: هاي النسخة تنحذف تلقائيًا بعد {mins} دقيقة — الحذف ضروري لحماية البوت من الحظر بسبب حقوق النشر. إذا تريد تحتفظ بيها، أعد توجيهها لمحفوظاتك (Saved Messages) قبل ما تنحذف. وإذا انحذفت، تكدر تطلبها مرة ثانية من البوت.",
        "en": "⏳ Important: this copy will be auto-deleted in {mins} minutes — deletion is necessary to protect the bot from being banned over copyright. If you want to keep it, forward it to your Saved Messages before it's gone. If it's deleted, you can request it again from the bot."},
    "report_thanks": {
        "ar": "✅ وصل بلاغك للإدارة — شكرًا لمساعدتك، سنراجع هذا العمل.",
        "en": "✅ Your report reached the admins — thanks for your help, we'll review this work."},
    "report_dup": {
        "ar": "سبق وبلّغت عن هذا العمل — بلاغك مسجّل عند الإدارة.",
        "en": "You already reported this work — your report is on file with the admins."},
    "choose_quality": {
        "ar": "🎬 «{title}» متوفر بأكثر من دقة — اختر الدقة اللي تريدها:",
        "en": "🎬 «{title}» is available in more than one quality — pick the quality you want:"},
    "desc_error": {"ar": "🎬 {title}\n\n📝 تعذر تجهيز الوصف حاليًا، جرّب بعد قليل.", "en": "🎬 {title}\n\n📝 Couldn't prepare the description right now — try again shortly."},
    "similar_head": {"ar": "🎞 وبما إن وصف هذا الفلم محدود، هاي أفلام مشابهة من مخزنك:", "en": "🎞 Since this movie's description is limited, here are similar movies from your library:"},
}


_LANG_CACHE = {}

def get_lang(user_id):
    if user_id in _LANG_CACHE:
        return _LANG_CACHE[user_id]
    try:
        row = db.execute("SELECT lang FROM user_lang WHERE user_id=?", (user_id,)).fetchone()
        lang = row[0] if row else None
    except Exception:
        return None
    _LANG_CACHE[user_id] = lang
    return lang


def set_lang(user_id, lang):
    db.execute("INSERT OR REPLACE INTO user_lang(user_id,lang,updated_at) VALUES(?,?,?)",
               (user_id, lang, datetime.now(timezone.utc).isoformat()))
    db.commit()
    _LANG_CACHE[user_id] = lang


def L(user_id):
    return get_lang(user_id) or "ar"


def tr(user_id, key, **kw):
    entry = _T.get(key) or {}
    txt = entry.get(L(user_id)) or entry.get("ar") or key
    return txt.format(**kw) if kw else txt


async def send_lang_picker(chat_id, context):
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar", style="primary")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en", style="success")]])
    await context.bot.send_message(chat_id=chat_id, text=_T["picker"]["ar"], reply_markup=kb)



def _trend_open(r):
    """(display title, callback) for a trending / AI-pick row: when the
    anchor post is a series episode, the entry shows the SERIES name
    and its button opens the seasons & episodes page — never one
    episode sent directly. A movie keeps its plain open: gate."""
    row = db.execute("SELECT title, caption FROM messages WHERE source_id=? AND message_id=?",
                     (r["source_id"], r["message_id"])).fetchone()
    title = (row["title"] if row else r.get("title")) or ""
    caption = (row["caption"] if row else None) or ""
    ep = parse_episode(title, caption)
    if ep:
        return ep["series"], f"series_seasons:{r['source_id']}:{r['message_id']}"
    return title, f"open:{r['source_id']}:{r['message_id']}"


def trending_items(limit=10, days=7):
    """Most watched WORKS of the last week: variant posts of the same
    movie count together (group key) and episodes count toward their
    series, so the list is truly the most watched works — strong and
    famous first — not whichever post happens to be fragmented into
    the most copies. Falls back to all-time when the week is thin."""
    # Recency weighting (his pick, 2026-11-26): a watch from today
    # weighs x3, from yesterday x2, from 2-7 days ago x1 — so what is
    # hot NOW outranks what merely accumulated views earlier in the
    # week. The shown count stays the honest raw watch count; only
    # the ORDER follows the weighted score.
    _W = ("CASE WHEN julianday('now')-julianday(w.watched_at) < 1 THEN 3 "
          "WHEN julianday('now')-julianday(w.watched_at) < 2 THEN 2 ELSE 1 END")
    def _agg(since):
        if since:
            rows = db.execute(f"""SELECT m.source_id, m.message_id, m.title, m.caption, COUNT(*) AS c,
                SUM({_W}) AS sc
                FROM watch_history w JOIN messages m ON m.source_id=w.source_id AND m.message_id=w.message_id
                JOIN sources s ON s.source_id=m.source_id
                WHERE w.watched_at>=? AND s.active=1
                GROUP BY w.source_id, w.message_id""", (since,)).fetchall()
        else:
            rows = db.execute(f"""SELECT m.source_id, m.message_id, m.title, m.caption, COUNT(*) AS c,
                SUM({_W}) AS sc
                FROM watch_history w JOIN messages m ON m.source_id=w.source_id AND m.message_id=w.message_id
                JOIN sources s ON s.source_id=m.source_id WHERE s.active=1
                GROUP BY w.source_id, w.message_id""").fetchall()
        agg = {}
        for r in rows:
            ep = parse_episode(r["title"], r["caption"] or "")
            k = ("series", normalize(ep["series"])) if ep else ("movie", _movie_group_key(r["title"]))
            cur = agg.get(k)
            if cur is None:
                agg[k] = {"source_id": r["source_id"], "message_id": r["message_id"],
                          "title": r["title"], "c": r["c"], "_best": r["c"], "_score": r["sc"] or 0}
            else:
                cur["c"] += r["c"]
                cur["_score"] += r["sc"] or 0
                if r["c"] > cur["_best"]:
                    cur["_best"] = r["c"]
                    cur["source_id"], cur["message_id"], cur["title"] = r["source_id"], r["message_id"], r["title"]
        out = sorted(agg.values(), key=lambda x: -x["_score"])[:limit]
        for o in out:
            o.pop("_best", None)
            o.pop("_score", None)
        return out
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    out = _agg(since)
    if len(out) < 3:
        out = _agg(None)
    return out


def top_searched_titles(limit=5, days=7):
    """Resolve this week's most-searched titles to indexed posts."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    queries = db.execute("""SELECT normalized_query, COUNT(*) AS c FROM search_log
        WHERE found=1 AND created_at>=? AND normalized_query<>''
        GROUP BY normalized_query ORDER BY c DESC LIMIT 12""", (since,)).fetchall()
    out, seen = [], set()
    for q_row in queries:
        try:
            res = search_movies(q_row["normalized_query"])
        except Exception:
            res = []
        if res:
            r0 = res[0]
            key = (r0["source_id"], r0["message_id"])
            if key not in seen:
                seen.add(key)
                out.append(r0)
        if len(out) >= limit:
            break
    return out


async def ai_trend_section(lang="ar"):
    """Trending candidates (most watched + most searched); when an AI key is
    set, the AI curates the top 5 with a one-line reason each."""
    cands, seen = [], set()
    for r in list(trending_items(limit=8)) + top_searched_titles(limit=5):
        key = (r["source_id"], r["message_id"])
        if key in seen:
            continue
        seen.add(key)
        cands.append(r)
    if not cands:
        return [], {}
    if AI_API_KEY and len(cands) >= 3:
        titles = [r["title"] for r in cands]
        if lang == "en":
            prompt = ("These titles are trending this week in a movie bot: "
                      + " | ".join(titles)
                      + ". Pick the best 5 for a general audience and give each a one-line English reason (max 8 words). "
                        "Reply JSON only: {\"picks\": [{\"title\": \"exact title\", \"reason\": \"...\"}]}")
        else:
            prompt = ("هذه العناوين رائجة هالأسبوع ببوت أفلام: "
                      + " | ".join(titles)
                      + ". اختر أفضل ٥ لجمهور عام وانطِ لكل واحد سببًا بسطر واحد (٦ كلمات كحد أقصى). "
                        "أجب JSON فقط: {\"picks\": [{\"title\": \"العنوان بالضبط\", \"reason\": \"...\"}]}")
        raw = await asyncio.to_thread(_ai_chat_sync, prompt, 0.4)
        data = _ai_json(raw)
        if data and data.get("picks"):
            by_title = {r["title"]: r for r in cands}
            picked, reasons = [], {}
            for pk in data["picks"]:
                row = by_title.get(pk.get("title", ""))
                if row and row not in picked:
                    picked.append(row)
                    reasons[f"{row['source_id']}:{row['message_id']}"] = str(pk.get("reason", ""))[:90]
            if picked:
                return picked[:5], reasons
    return cands[:5], {}


def series_progress(user_id, series_key):
    """Where this user stopped in a series: episodes delivered vs available,
    the last episode reached, and the next one up."""
    anchor = _find_series_anchor(series_key)
    if not anchor:
        return None
    sid, mid, title = anchor
    episodes = find_series_episodes(sid, mid)
    if not episodes:
        return None
    delivered = {(r[0], r[1]) for r in db.execute(
        "SELECT season, episode FROM delivered_episodes WHERE user_id=? AND series_key=?",
        (user_id, series_key)).fetchall()}
    avail_set = set()
    for ep in episodes:
        info = parse_episode(ep.get("title", ""), ep.get("caption", "") or "")
        if info:
            avail_set.add((info["season"], info["episode"]))
    avail = sorted(avail_set)
    if not avail:
        return None
    done_keys = [k for k in avail if k in delivered]
    done, total = len(done_keys), len(avail)
    left = total - done
    last = max(done_keys) if done_keys else None
    nxt = min((k for k in avail if k not in delivered), default=None)
    info0 = parse_episode(title, "")
    name = (info0["series"] if info0 else title)[:44]
    return {"sid": sid, "mid": mid, "name": name, "done": done, "total": total,
            "left": left, "last": last, "next": nxt,
            "pct": round(100 * done / total) if total else 0}


def user_exclusions(user_id):
    """Items never to suggest again to this user: everything already
    suggested in earlier sessions plus everything already watched."""
    keys = set()
    try:
        for r in db.execute("SELECT source_id, message_id FROM watch_history WHERE user_id=?", (user_id,)):
            keys.add(f"{r[0]}:{r[1]}")
        for r in db.execute("SELECT item_key FROM suggested_log WHERE user_id=?", (user_id,)):
            keys.add(r[0])
    except Exception:
        pass
    return keys


def log_suggested(user_id, keys):
    try:
        now = datetime.now(timezone.utc).isoformat()
        for k in keys:
            db.execute("INSERT OR REPLACE INTO suggested_log(user_id,item_key,ts) VALUES(?,?,?)", (user_id, k, now))
        db.commit()
    except Exception:
        pass


def ai_usage_today(user_id):
    day = datetime.now(timezone.utc).date().isoformat()
    row = db.execute("SELECT count FROM ai_usage WHERE user_id=? AND day=?", (user_id, day)).fetchone()
    return row[0] if row else 0


def ai_usage_bump(user_id):
    day = datetime.now(timezone.utc).date().isoformat()
    db.execute("INSERT INTO ai_usage(user_id,day,count) VALUES(?,?,1) ON CONFLICT(user_id,day) DO UPDATE SET count=count+1",
               (user_id, day))
    db.commit()


def required_channels():
    return db.execute("SELECT * FROM required_channels ORDER BY title").fetchall()


def forced_sub_stats():
    """How many users the forced-subscription gate has verified:
    total, today (Baghdad day), last 7 and last 30 days. One row per
    user at their first successful pass (sub_verified)."""
    now_utc = datetime.now(timezone.utc)
    baghdad = timezone(timedelta(hours=3))
    today_start = now_utc.astimezone(baghdad).replace(
        hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    def _count(since=None):
        try:
            if since is None:
                return db.execute("SELECT COUNT(*) FROM sub_verified").fetchone()[0]
            return db.execute(
                "SELECT COUNT(*) FROM sub_verified WHERE first_passed_at>=?",
                (since.isoformat(),)).fetchone()[0]
        except Exception:
            return 0
    return {
        "total": _count(),
        "today": _count(today_start),
        "week": _count(now_utc - timedelta(days=7)),
        "month": _count(now_utc - timedelta(days=30)),
    }

async def check_subscription(user_id, context):
    """Return True only when the user belongs to every required channel."""
    # Owner and supervisors keep the existing subscription bypass.
    if is_admin(user_id):
        return True
    # VIP subscribers skip the forced channel subscription.
    if is_vip(user_id):
        return True

    async def _probe(ch):
        try:
            member = await context.bot.get_chat_member(
                chat_id=ch["channel_id"],
                user_id=user_id,
            )
            if member.status in ("left", "kicked"):
                return False
            if member.status == "restricted" and not getattr(member, "is_member", False):
                return False
            return True
        except Exception as exc:
            # Bot demoted/removed from the required channel (or the
            # channel is gone): membership CANNOT be verified, and
            # blocking everyone — even real subscribers — is the bug
            # the owner reported 2026-12-30. That channel is skipped
            # (fail open) until the bot is admin there again; other
            # errors still fail closed.
            _msg = str(exc).lower()
            if any(k in _msg for k in ("chat not found", "bot is not a member",
                    "not enough rights", "member list is inaccessible",
                    "chat_admin_required", "bot was kicked", "user not found")):
                print(f"[SUBSCRIPTION SKIP] {ch['channel_id']}: bot cannot verify ({exc!r}) — channel skipped")
                return True
            print(f"[SUBSCRIPTION CHECK ERROR] {ch['channel_id']}: {exc!r}")
            return False

    # All channels are probed at once instead of one after another —
    # the verdict is unchanged (any failure still fails the gate),
    # only the waiting is parallel on slow hosting.
    _channels = required_channels()
    if _channels:
        _verdicts = await asyncio.gather(*[_probe(ch) for ch in _channels])
        if not all(_verdicts):
            return False
    # First successful pass through the gate is recorded once per user,
    # so the owner's daily report can count how many people the
    # required channel(s) brought in today.
    try:
        if required_channels():
            db.execute("INSERT OR IGNORE INTO sub_verified(user_id, first_passed_at) VALUES(?,?)",
                       (user_id, datetime.now(timezone.utc).isoformat()))
            db.commit()
    except Exception:
        pass
    return True

async def subscription_prompt(chat_id, context):
    rows = required_channels()
    buttons = []
    for ch in rows:
        join_url = ch["join_url"]
        if not join_url and ch["channel_id"].startswith("@"):
            join_url = "https://t.me/" + ch["channel_id"][1:]
        if join_url:
            buttons.append([
                InlineKeyboardButton(
                    f"📢 اشترك في {ch['title'][:40]}",
                    url=join_url,
                )
            ])

    buttons.append([
        InlineKeyboardButton(
            "✅ تحقّق من الاشتراك",
            callback_data="check_subscription",
        )
    ])
    await context.bot.send_message(
        chat_id=chat_id,
        text=tr(chat_id, "sub_required"),
        reply_markup=InlineKeyboardMarkup(buttons),
    )

# ---------- Source resolution and indexing ----------
def _invite_link_hash(value):
    """The hash of a private invite link (t.me/+HASH, t.me/joinchat/HASH,
    or a bare +HASH), or None for any other source reference."""
    v = (value or "").strip()
    m = re.search(r"(?:t\.me/|telegram\.me/)(?:\+|joinchat/)([A-Za-z0-9_-]+)", v)
    if m:
        return m.group(1)
    if re.fullmatch(r"\+[A-Za-z0-9_-]{8,}", v):
        return v[1:]
    return None


def _raise_invite_error(e):
    """Name an invite-link failure in plain words. Telegram forbids the
    invite calls to bot accounts entirely, so that case must never
    surface as a raw API error the owner cannot act on."""
    text = str(e)
    low = text.lower()
    if "bot" in low and ("restrict" in low or "executed as a bot" in low or "bot_method" in low):
        raise ValueError("حساب الفهرسة المسجّل هنا بوت — الروابط الخاصة تحتاج حساب تيليجرام شخصيًا (نفس حسابك اللي تدخل بيه من تلفونك)، لأن تيليجرام يمنع البوتات من فحص روابط الدعوة والانضمام منها.")
    if "expired" in low or "invalid" in low or "revoked" in low:
        raise ValueError("رابط الدعوة هذا منتهي أو ملغي — سوّي رابط دعوة جديدًا من إعدادات القناة وجرّب مرة ثانية.")
    raise ValueError(f"تعذر فتح رابط الدعوة: {text}")


async def _resolve_invite_source(inv_hash):
    """Resolve a private channel from its invite link with the indexing
    account: already a member → the channel itself; not a member yet →
    the account joins through the link first, then resolves — so a
    private source can be added by its link alone."""
    from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
    try:
        info = await reader(CheckChatInviteRequest(hash=inv_hash))
    except Exception as e:
        _raise_invite_error(e)
    chat = getattr(info, "chat", None)
    if chat is not None:
        return chat
    try:
        result = await reader(ImportChatInviteRequest(hash=inv_hash))
    except Exception as e:
        _raise_invite_error(e)
    for chat in (getattr(result, "chats", None) or []):
        return chat
    raise ValueError("انضم حساب الفهرسة للقناة بس ما قدرت أقرأ بياناتها — جرّب إضافتها برقمها.")


async def resolve_source(value):
    value = value.strip()
    if not value: raise ValueError("أرسل رابط القناة أو اسمها أو رقمها.")
    entity = None
    _inv_hash = _invite_link_hash(value)
    if _inv_hash:
        entity = await _resolve_invite_source(_inv_hash)
    # Numeric channel IDs are not always resolvable alone; use dialog lookup first.
    numeric = None if entity is not None else re.fullmatch(r"-?100?\d+|\d+", value)
    if numeric:
        digits = value.lstrip("-")
        if digits.startswith("100") and len(digits) > 10: digits = digits[3:]
        wanted = int(digits)
        async for d in reader.iter_dialogs():
            ent = d.entity
            if getattr(ent, "id", None) == wanted:
                entity = ent; break
        if entity is None:
            try: entity = await reader.get_entity(int(value))
            except Exception: pass
    elif entity is None:
        entity = await reader.get_entity(value)
    if entity is None or not hasattr(entity, "id"):
        raise ValueError("لم أستطع العثور على القناة. تأكد أن حساب الفهرسة عضو فيها.")
    # Bot API channel IDs must be -100 followed by Telegram's raw channel id.
    from telethon.tl.types import Channel
    if not isinstance(entity, Channel):
        raise ValueError("المصدر الذي أرسلته ليس قناة تيليجرام.")
    peer_id = int(entity.id)
    title = getattr(entity, "title", str(peer_id))
    username = getattr(entity, "username", None) or ""
    return entity, peer_id, int(entity.access_hash), title, username, int(f"-100{peer_id}")

async def entity_for_source(src):
    if src["access_hash"]:
        try:
            return await reader.get_entity(InputPeerChannel(src["peer_id"], src["access_hash"]))
        except Exception:
            pass  # The stored hash was issued to a previous reader
            # account (e.g. the session was re-logged from the bot
            # account to the owner's personal account). Fall through
            # to this account's dialogs and refresh the stored hash
            # instead of failing every index of this source forever.
    async for dialog in reader.iter_dialogs():
        if getattr(dialog.entity, "id", None) == src["peer_id"]:
            ent = dialog.entity
            if getattr(ent, "access_hash", None):
                db.execute("UPDATE sources SET access_hash=? WHERE source_id=?", (int(ent.access_hash), src["source_id"]))
                db.commit()
            return ent
    raise ValueError("تعذر الوصول إلى المصدر؛ تأكد أن حساب الفهرسة عضو بالقناة.")

async def index_history(source_id, full=False):
    lock = index_locks.setdefault(source_id, asyncio.Lock())
    if lock.locked(): return
    async with lock:
        src = source_by_id(source_id)
        if not src or not src["active"]: return
        try:
            entity = await entity_for_source(src)
            cursor = 0 if full else int(src["history_cursor"])
            if cursor > 0:
                try:
                    _latest = await reader.get_messages(entity, limit=1)
                    _lid = int(_latest[0].id) if _latest else 0
                    if _lid and cursor > _lid:
                        print(f"[INDEX] {src['title']}: cursor {cursor} ahead of newest post {_lid} — resetting to 0 (full rescan)")
                        cursor = 0
                except Exception:
                    pass
            scanned = 0; last_id = cursor
            options = {"reverse": True}
            if cursor > 0: options["min_id"] = cursor
            async for m in reader.iter_messages(entity, **options):
                save_message(source_id, m)
                scanned += 1; last_id = max(last_id, m.id)
                if scanned % BATCH_SIZE == 0:
                    db.execute("UPDATE sources SET history_cursor=? WHERE source_id=?", (last_id, source_id)); db.commit()
            db.execute("UPDATE sources SET history_cursor=?,history_complete=1 WHERE source_id=?", (last_id, source_id)); db.commit()
            reconcile_adjacent_film_posts(source_id)
            print(f"[INDEX] {src['title']}: {scanned} messages processed")
        except Exception as e:
            db.commit(); print(f"[INDEX ERROR] source={source_id}: {e!r}")

def register_source_listener(source_id, entity):
    old = source_handlers.get(source_id)
    if old: reader.remove_event_handler(old)
    async def handler(event):
        try:
            src = source_by_id(source_id)
            if src and src["active"]:
                save_message(source_id, event.message); db.commit()
                print(f"[NEW] {src['title']} / {event.message.id}")
                await notify_series_alerts(source_id, event.message)
                await notify_request_matches(source_id, event.message)
        except Exception as e:
            db.rollback(); print(f"[NEW MESSAGE ERROR] {e!r}")
    reader.add_event_handler(handler, events.NewMessage(chats=entity))
    source_handlers[source_id] = handler

async def ensure_storage_sources():
    """Auto-add STORAGE_CHANNELS as sources (once) and fully index them, plus
    report a plain startup summary of storage channels and indexed posts."""
    for value in STORAGE_CHANNELS:
        try:
            entity, peer_id, access_hash, title, username, bot_chat_id = await resolve_source(value)
            if db.execute("SELECT 1 FROM blocked_sources WHERE peer_id=?", (peer_id,)).fetchone():
                print(f"[STORAGE] skipped (deleted by owner earlier): {value}")
                continue
            existing = db.execute("SELECT source_id FROM sources WHERE peer_id=?", (peer_id,)).fetchone()
            if existing:
                continue
            cur = db.execute("INSERT INTO sources(peer_id,access_hash,title,username,bot_chat_id,added_at) VALUES(?,?,?,?,?,?)",
                             (peer_id, access_hash, title, username, bot_chat_id, datetime.now(timezone.utc).isoformat()))
            sid = cur.lastrowid
            db.commit()
            register_source_listener(sid, entity)
            index_tasks[sid] = asyncio.create_task(index_history(sid, True))
            print(f"[STORAGE] added and full indexing started: {title}")
        except Exception as exc:
            print(f"[STORAGE ERROR] {value!r}: {exc!r} (check the reader account is a member of this channel)")
    total_sources = len(get_sources(False))
    total_msgs = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    print(f"[STARTUP] storage channels: {total_sources} | movies/posts already indexed: {total_msgs}")
    if total_sources == 0:
        print("[STARTUP] WARNING: no storage channel yet. Add one from the bot admin panel (/admin) or write it in STORAGE_CHANNELS_HERE at the top of this file, otherwise search will find nothing.")

async def check_bot_access_to_sources():
    """Log, for every storage channel, whether the BOT can deliver from it."""
    missing = []
    try:
        me = await app.bot.get_me()
    except Exception:
        return missing
    for src_row in get_sources(False):
        ok = await _bot_can_access(app.bot, src_row, me.id)
        if ok:
            print(f"[BOT ACCESS] «{src_row['title']}»: البوت عضو — الإرسال المباشر يعمل")
        else:
            missing.append(src_row["title"])
            _why = _BOT_ACCESS_ERRORS.get(src_row["source_id"])
            print(f"[BOT ACCESS] «{src_row['title']}»: البوت ليس عضوًا في القناة — أضف البوت (@{me.username}) كمشرف فيها حتى يرسل الأفلام مباشرة وبدون أخطاء" + (f" (سبب تيليجرام: {_why})" if _why else ""))
    return missing

async def attach_all_sources():
    for src in get_sources():
        try:
            entity = await entity_for_source(src)
            register_source_listener(src["source_id"], entity)
            index_tasks[src["source_id"]] = asyncio.create_task(index_history(src["source_id"], False))
        except Exception as e: print(f"[SOURCE LOAD ERROR] {src['source_id']}: {e!r}")

# ---------- Search and delivery ----------
def _word_tokens(text):
    # Keep meaningful tokens from the entire caption/description, not only its first line.
    return [w for w in normalize(text).split() if len(w) > 1]


@lru_cache(maxsize=8192)
def _row_tokens(ntitle, ncaption):
    """(title token set, caption token set) of one stored row, shared by
    score_result and the search loop — both used to re-tokenize the same
    title/caption on every query, which on a full-store scan was most of
    the CPU. Pure function of the two normalized strings: a changed row
    has different strings, so a cached entry can never go stale."""
    return (frozenset(_word_tokens(ntitle)), frozenset(_word_tokens(ncaption)))

def score_result(query, row):
    """Rank using both title and the FULL caption/description.

    Title matches remain strongest for name searches. For natural-language plot
    searches, caption token coverage and phrase matches can independently surface
    the relevant film even when its title never appears in the query.
    """
    q = normalize(query)
    title = normalize(row["normalized_title"] or row["title"] or "")
    caption = normalize(row["normalized_caption"] or row["caption"] or "")
    if not q:
        return 0.0
    if title and q == title:
        return 1.0
    if title and q in title:
        return 0.97

    q_tokens = _word_tokens(q)
    if not q_tokens:
        return 0.0
    q_set = set(q_tokens)
    title_tokens, cap_set = _row_tokens(title, caption)

    title_coverage = len(q_set & title_tokens) / len(q_set)
    title_precision = len(q_set & title_tokens) / max(1, len(title_tokens))

    # Typo-tolerant token matching: "Lantrens" can still match "Lanterns".
    # Very short words need a stricter threshold to avoid unrelated matches.
    def fuzzy_token_coverage(query_tokens, candidate_tokens):
        if not query_tokens or not candidate_tokens:
            return 0.0
        matched = 0
        for token in query_tokens:
            if token in candidate_tokens:
                matched += 1
                continue
            threshold = 0.82 if len(token) <= 3 else 0.70
            # Length bound: ratio can never exceed 2*min/(la+lb), so
            # candidates outside it cannot reach the threshold and the
            # SequenceMatcher call is skipped — same matched count,
            # far fewer comparisons against long captions (v102 speed).
            lt = len(token)
            best_ratio = 0.0
            for candidate in candidate_tokens:
                lc = len(candidate)
                if 2 * min(lt, lc) < threshold * (lt + lc):
                    continue
                r = SequenceMatcher(None, token, candidate).ratio()
                if r > best_ratio:
                    best_ratio = r
                    if best_ratio >= threshold:
                        break
            if best_ratio >= threshold:
                matched += 1
        return matched / len(query_tokens)

    fuzzy_title_coverage = fuzzy_token_coverage(q_tokens, list(title_tokens))
    _title_other = max(title_coverage * 0.92,
                       title_coverage * 0.76 + title_precision * 0.20,
                       fuzzy_title_coverage * 0.86)
    # title_seq*0.90 can only win when the rest is below 0.90.
    title_seq = SequenceMatcher(None, q, title).ratio() if title and _title_other < 0.90 else 0.0
    title_score = max(title_seq * 0.90, _title_other)

    # Caption is treated as a searchable document. Coverage is query-oriented,
    # so a short query that occurs in a long description is not unfairly penalized.
    cap_coverage = len(q_set & cap_set) / len(q_set)
    cap_precision = len(q_set & cap_set) / max(1, len(cap_set))
    phrase_score = 1.0 if q and q in caption else 0.0
    fuzzy_caption_coverage = fuzzy_token_coverage(q_tokens, cap_set)
    _cap_other = max(phrase_score * 0.96,
                     cap_coverage * 0.84,
                     cap_coverage * 0.70 + cap_precision * 0.10,
                     fuzzy_caption_coverage * 0.78)
    # The caption-window SequenceMatcher is the priciest call in scoring;
    # seq_score*0.76 can only win when the rest is below 0.76, so it is
    # skipped otherwise — identical score, much less work (v102 speed).
    seq_score = 0.0
    if caption and _cap_other < 0.76:
        # For long natural-language queries, compare against caption
        # windows rather than the entire multi-paragraph caption.
        if len(q) <= 100:
            seq_score = SequenceMatcher(None, q, caption[:max(len(q) * 3, 250)]).ratio()
        else:
            q_short = q[:140]
            for pos in range(0, min(len(caption), 1800), 80):
                seq_score = max(seq_score, SequenceMatcher(None, q_short, caption[pos:pos + len(q_short) * 2]).ratio())
                if seq_score >= 1.0:
                    break
    caption_score = max(_cap_other, seq_score * 0.76)

    # A query that looks like a title should prioritize titles. Longer queries
    # usually describe plot/genre and should prioritize the full description.
    if len(q_tokens) <= 3:
        score = max(title_score, caption_score * 0.86)
    else:
        score = max(title_score * 0.92, caption_score * 0.98)

    # Avoid a single common word in a caption generating a false positive.
    if len(q_tokens) == 1 and q_tokens[0] not in title_tokens:
        if q_tokens[0] not in cap_set and fuzzy_title_coverage < 0.70:
            return 0.0
        # A single fuzzy title token is useful for typo correction, but keep its
        # score capped so it cannot outrank an exact title match.
        score = min(score, 0.78 if fuzzy_title_coverage >= 0.70 else 0.68)
    return min(score, 0.995)

def _candidate_rowids(tokens, title_only=False, limit=3000):
    """Rowids of plausible matches via FTS5 + title/caption substring checks.

    Returns a non-empty list when a usable pool exists, otherwise None so the
    caller falls back to the original full scan (no behaviour is lost, e.g.
    for heavily misspelled single-word queries).

    The pool is capped, so it is filled NEWEST FIRST (rowid DESC): with
    tens of thousands of posts, a common title word matches thousands of
    rows, and an oldest-first pool silently cut freshly added works out
    of the search entirely — the owner adds a series, searches it, and
    gets an older similar name instead (reported 2026-11-21).
    """
    tokens = [t for t in dict.fromkeys(tokens or []) if t]
    if not tokens:
        return None
    rowids = []
    seen = set()
    def _add(rid):
        if rid not in seen:
            seen.add(rid)
            rowids.append(rid)
    try:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages_fts'").fetchone():
            _cap = 8 if title_only else 10
            _prefix = "normalized_title: " if title_only else ""
            if len(tokens) >= 2:
                _and = " AND ".join(f'{_prefix}"{t}"' for t in tokens[:_cap])
                for r in db.execute("SELECT rowid FROM messages_fts WHERE messages_fts MATCH ? ORDER BY rowid DESC LIMIT 500", (_and,)).fetchall():
                    _add(r[0])
            match = " OR ".join(f'{_prefix}"{t}"' for t in tokens[:_cap])
            for r in db.execute("SELECT rowid FROM messages_fts WHERE messages_fts MATCH ? ORDER BY rowid DESC LIMIT ?", (match, limit)).fetchall():
                _add(r[0])
    except Exception as exc:
        print(f"[FTS SEARCH] {exc!r}")
    columns = ("normalized_title",) if title_only else ("normalized_title", "normalized_caption")
    for token in tokens[:6]:
        for col in columns:
            try:
                for r in db.execute(f"SELECT rowid FROM messages WHERE {col} LIKE ? ORDER BY rowid DESC LIMIT 600", (f"%{token}%",)).fetchall():
                    _add(r[0])
            except Exception:
                pass
        if len(rowids) >= limit:
            break
    return rowids[:limit] if rowids else None

def _rows_by_rowids(rowids, linked_filter=False):
    if not rowids:
        return []
    placeholders = ",".join("?" * len(rowids))
    extra = " AND NOT (m.linked_message_id IS NOT NULL AND m.linked_message_id < m.message_id)" if linked_filter else ""
    return db.execute(f"""SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id
       WHERE s.active=1 AND m.rowid IN ({placeholders}){extra} ORDER BY m.message_id DESC""", tuple(rowids)).fetchall()

# Episode parsing: accept common release naming conventions and extract ONLY
# the series prefix before the episode marker (not the episode title/quality after it).
_EPISODE_PATTERNS = [
    re.compile(r"(?i)(?<![A-Za-z0-9])(S\d{1,2})\s*[._ -]?\s*E\s*(\d{1,3})(?!\d)"),
    re.compile(r"(?i)(?<![A-Za-z0-9])(\d{1,2})\s*x\s*(\d{1,3})(?!\d)"),
    re.compile(r"(?i)\bseason\s*(\d{1,2})[\s\-–—:.|]*(?:episode|ep)\s*(\d{1,3})\b"),
    re.compile(r"(?i)\b(?:episode|ep)\s*(\d{1,3})\b"),
    # Arabic markers (digits are Latin-ized before matching, see
    # _episode_marker): «الموسم 2 الحلقة 3» and a bare «الحلقة 5».
    re.compile(r"(?:الموسم|موسم)\s*(\d{1,2})[\s\-–—:.|•·]*(?:و\s*)?(?:الحلقة|الحلقه|حلقة|حلقه)\s*[:.]?\s*(\d{1,3})(?!\d)"),
    # Episode-first Arabic: «الحلقة 1 موسم 2» — groups are (episode, season).
    re.compile(r"(?:الحلقة|الحلقه|حلقة|حلقه)\s*[:.]?\s*(\d{1,3})(?!\d)[\s\-–—:.|•·]*(?:و\s*)?(?:الموسم|موسم)\s*(\d{1,2})(?!\d)"),
    re.compile(r"(?:الحلقة|الحلقه|حلقة|حلقه)\s*[:.]?\s*(\d{1,3})(?!\d)"),
]

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _digits_to_latin(text):
    """Arabic-Indic / Persian digits to Latin, one char for one char,
    so match offsets stay valid for the original string."""
    return str(text or "").translate(_AR_DIGITS)


def _episode_marker(text):
    text = _digits_to_latin(str(text or ""))
    for index, pattern in enumerate(_EPISODE_PATTERNS):
        match = pattern.search(text)
        if not match:
            continue
        if index == 0:
            season, episode = int(match.group(1)[1:]), int(match.group(2))
        elif index in (1, 2, 4):
            season, episode = int(match.group(1)), int(match.group(2))
        elif index == 5:
            season, episode = int(match.group(2)), int(match.group(1))
        elif index == 6:
            season, episode = 1, int(match.group(1))
        else:
            season, episode = 1, int(match.group(1))
        if index in (3, 6):
            # Bare-episode match: if the same text states a season
            # explicitly («الموسم 7» / «Season 7»), it wins over the
            # default season 1 — a separator the combined patterns do
            # not know must never demote a real season to 1.
            _sm = re.search(r"(?i)(?:الموسم|موسم|season)\s*(\d{1,2})(?!\d)", text)
            if _sm:
                season = int(_sm.group(1))
        return match, season, episode
    return None

def _clean_series_prefix(prefix):
    prefix = str(prefix or "").strip()
    prefix = re.sub(r"(?i)^\s*(?:series|show|مسلسل)(?:\s*[:：-]\s*|\s+)", "", prefix)
    prefix = re.sub(r"[|:–—_-]+$", "", prefix).strip(" .-_|[]()")
    # Ignore release metadata accidentally placed before the episode marker.
    prefix = re.sub(r"(?i)\b(1080p|720p|2160p|4k|web[- .]?dl|bluray|hdtv|x264|x265)\b", "", prefix).strip(" .-_|[]()")
    return prefix

_SERIES_OVERRIDES_CACHE = None


def _reset_series_overrides_cache():
    global _SERIES_OVERRIDES_CACHE
    _SERIES_OVERRIDES_CACHE = None


def _load_series_overrides():
    """{fingerprint: (series, season)} for owner-registered series
    (manual correction). Cached; saving or deleting a registration
    resets the cache."""
    global _SERIES_OVERRIDES_CACHE
    if _SERIES_OVERRIDES_CACHE is None:
        _SERIES_OVERRIDES_CACHE = {}
        try:
            for r in db.execute("SELECT fingerprint, series, season FROM series_overrides").fetchall():
                _SERIES_OVERRIDES_CACHE[r[0]] = (r[1], r[2])
        except Exception:
            pass
    return _SERIES_OVERRIDES_CACHE


def _series_fingerprint(title):
    """A title with every episode marker and number stripped — all
    posts of one series share it, whatever their numbering style."""
    t = normalize(title)
    t = re.sub(r"(الموسم|موسم|الحلقه|حلقه|season|episodes?|ep)", " ", t)
    t = re.sub(r"\d+", " ", t)
    t = re.sub(r"\b[sex]\b", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -|:·")


def _series_override_parse(text):
    """When the owner registered this text's fingerprint as a series,
    place the post as an episode of it; the episode number is read
    from the post itself (a marker, «حلقة N», or its last plain
    number — years and quality numbers never count)."""
    if not text:
        return None
    ovs = _load_series_overrides()
    if not ovs:
        return None
    hit = ovs.get(_series_fingerprint(text))
    if not hit:
        return None
    series, season_fixed = hit
    conv = _digits_to_latin(text)
    season, ep = season_fixed, None
    m = _episode_marker(text)
    if m:
        season = season_fixed or m[1]
        ep = m[2]
    if ep is None:
        mm = re.search(r"(?:الحلقة|الحلقه|حلقة|حلقه)\s*(\d{1,3})", conv)
        if mm:
            ep = int(mm.group(1))
    if season is None:
        ms = re.search(r"(?:الموسم|موسم)\s*(\d{1,2})", conv)
        season = int(ms.group(1)) if ms else 1
    if ep is None:
        nums = [int(n) for n in re.findall(r"\d+", conv)
                if int(n) <= 999 and int(n) not in (480, 720) and not 1900 <= int(n) <= 2099]
        if nums:
            ep = nums[-1]
    if ep is None:
        return None
    return {"series": series, "season": int(season or 1), "episode": int(ep)}


def _clean_series_suffix(text):
    """The series name when it comes AFTER the episode marker:
    «الحلقة 5 من مسلسل الوادي» -> «الوادي»."""
    t = str(text or "").strip(" .-_|[]():：،")
    t = re.sub(r"^(?:من\s+)?(?:مسلسل|مسلسلات)\s+", "", t).strip(" .-_|[]():：،")
    t = re.split(r"[|\-–—:]", t)[0].strip()
    t = re.sub(r"(?i)\b(1080p|720p|2160p|4k|web[- .]?dl|bluray|hdtv)\b.*$", "", t).strip(" .-_|")
    return t if 1 < len(t) <= 80 else ""


def parse_episode(title, caption=""):
    """Return a stable series name and season/episode from title OR caption."""
    title = str(title or "").strip()
    caption = str(caption or "").strip()
    # An owner registration (manual correction) wins over guessing.
    _ov = _series_override_parse(title)
    if _ov is None and caption:
        _ov = _series_override_parse(caption)
    if _ov is not None:
        return _ov
    found = _episode_marker(title)
    source = title
    if found:
        title_prefix = _clean_series_prefix(title[:found[0].start()])
        caption_found = _episode_marker(caption) if caption else None
        caption_prefix = _clean_series_prefix(caption[:caption_found[0].start()]) if caption_found else ""
        # A generic title like "Episode 1" is not the series name. Prefer the
        # caption's real series prefix when it provides one.
        if not title_prefix and caption_found and caption_prefix:
            found, source = caption_found, caption
    else:
        # Captions often carry the real series title while the indexed first line
        # is only a generic filename such as "Episode 1".
        found = _episode_marker(caption)
        source = caption
    if not found:
        return None
    match, season, episode = found
    prefix = source[:match.start()]
    series = _clean_series_prefix(prefix)
    if not series:
        # Fallback to the title when the marker was in a caption with no prefix.
        title_match = _episode_marker(title)
        if title_match:
            series = _clean_series_prefix(title[:title_match[0].start()])
        else:
            # Remove generic episode labels; do not use "Episode 1" as a series name.
            series = _clean_series_prefix(re.sub(r"(?i)\b(?:episode|ep)\s*\d{1,3}\b", "", title))
    if not series:
        # Name AFTER the marker: «الحلقة 5 من مسلسل الوادي».
        series = _clean_series_suffix(source[match.end():])
    if not series or normalize(series) in {"episode", "ep", "season", "series", "show"}:
        return None
    return {"series": series, "season": season, "episode": episode}

# Movie sequel grouping: conservatively recognize common sequel suffixes while
# leaving years and ordinary numbered titles alone.
_MOVIE_PART_PATTERNS = [
    re.compile(r"(?i)\s+(?:part|chapter|volume|vol\.?|film|movie|installment)\s+(\d{1,2}|[ivx]{2,5})\s*$"),
    re.compile(r"(?i)\s*[:\-–—]\s*(?:part|chapter|volume|vol\.?|film|movie|installment)\s+(\d{1,2}|[ivx]{2,5})\s*$"),
    re.compile(r"(?i)\s+(\d{1,2}|ii|iii|iv|v)\s*$"),
]

def _roman_to_int(value):
    value = str(value or '').upper()
    values = {'I': 1, 'V': 5, 'X': 10}
    total = 0
    previous = 0
    for char in reversed(value):
        current = values.get(char, 0)
        total += -current if current < previous else current
        previous = max(previous, current)
    return total

def movie_part_info(title):
    """Return a conservative franchise key and sequel order for common title suffixes."""
    raw = str(title or '').strip()
    normalized = normalize(raw)
    for pattern in _MOVIE_PART_PATTERNS:
        match = pattern.search(raw)
        if not match:
            continue
        marker = match.group(1)
        number = int(marker) if marker.isdigit() else _roman_to_int(marker)
        # Avoid interpreting a year such as 2022 as a sequel number.
        if marker.isdigit() and len(marker) == 4:
            continue
        if number < 2 or number > 30:
            continue
        base = normalize(raw[:match.start()].strip(' :.-–—_'))
        if len(base) >= 2:
            return {'key': base, 'order': number, 'part_key': normalized}
    return {'key': normalized, 'order': 1, 'part_key': normalized}

def find_movie_parts(source_id, message_id):
    """Find distinct indexed movie parts across sources, ignoring episode posts and duplicate copies."""
    selected = db.execute('SELECT title,caption FROM messages WHERE source_id=? AND message_id=?', (source_id, message_id)).fetchone()
    if not selected or parse_episode(selected['title'], selected['caption']):
        return []
    selected_info = movie_part_info(selected['title'])
    # Prefilter in SQL by the longest franchise token instead of scanning all.
    _part_tokens = sorted(_word_tokens(selected_info['key']), key=len, reverse=True)
    rows = []
    if _part_tokens:
        _like = f"%{_part_tokens[0]}%"
        rows = db.execute("SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id WHERE s.active=1 AND (m.normalized_title LIKE ? OR m.normalized_caption LIKE ?) ORDER BY m.message_id", (_like, _like)).fetchall()
    if not rows:
        rows = db.execute("SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id WHERE s.active=1 ORDER BY m.message_id").fetchall()
    candidates = []
    seen_titles = set()
    seen_parts = set()
    for row in rows:
        if parse_episode(row['title'], row['caption']):
            continue
        info = movie_part_info(row['title'])
        if info['key'] != selected_info['key']:
            continue
        title_key = normalize(row['title'])
        # Treat alternate labels for the same numbered part as one item.
        part_identity = (info['order'], title_key if info['order'] == 1 else str(info['order']))
        if not title_key or title_key in seen_titles or part_identity in seen_parts:
            continue
        seen_titles.add(title_key)
        seen_parts.add(part_identity)
        candidates.append({'source_id': row['source_id'], 'message_id': row['message_id'],
                           'title': row['title'], 'caption': row['caption'], 'bot_chat_id': row['bot_chat_id'],
                           'franchise_key': selected_info['key'], 'part_key': title_key, 'part_order': info['order']})
    # A normal single movie should keep the normal delivery flow.
    if len(candidates) < 2:
        return []
    candidates.sort(key=lambda item: (item['part_order'], item['title'].casefold(), item['message_id']))
    return candidates

def _movie_part_was_delivered(user_id, part):
    if not user_id:
        return False
    return db.execute('SELECT 1 FROM delivered_movies WHERE user_id=? AND franchise_key=? AND part_key=?',
                      (user_id, part['franchise_key'], part['part_key'])).fetchone() is not None

async def _send_movie_part_batch(chat_id, parts, context, user_id=None):
    sent = 0
    for part in parts:
        if _movie_part_was_delivered(user_id, part):
            continue
        try:
            await copy_source_message(chat_id, part['source_id'], part['message_id'], context, signature=True)
            sent += 1
            if user_id:
                record_watch(user_id, part['source_id'], part['message_id'])
                db.execute('INSERT OR IGNORE INTO delivered_movies(user_id,franchise_key,part_key,sent_at) VALUES(?,?,?,?)',
                           (user_id, part['franchise_key'], part['part_key'], datetime.now(timezone.utc).isoformat()))
                db.commit()
        except Exception as exc:
            print(f"[MOVIE PART COPY ERROR] {part['title']!r}: {exc!r}")
    if sent:
        _pmins = min((_delete_minutes_for(p.get("title", ""), p.get("caption") or "") for p in parts), default=AUTO_DELETE_MINUTES)
        await _autodelete_note(chat_id, context, user_id, minutes=_pmins)
    return sent

async def send_movie_parts(chat_id, source_id, message_id, context, user_id=None, continuation=False):
    parts = find_movie_parts(source_id, message_id)
    if not parts:
        return False
    remaining = [part for part in parts if not _movie_part_was_delivered(user_id, part)]
    if not remaining:
        kb = None
        if user_id:
            label = '❌ إزالة من المفضلة' if is_favorite(user_id, source_id, message_id) else '⭐ أضف السلسلة للمفضلة'
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f'favorite:{source_id}:{message_id}')]])
        await context.bot.send_message(chat_id, '✅ سبق إرسال كل أجزاء هذا الفيلم لك، بدون تكرار.', reply_markup=kb)
        return True
    batch_size = MOVIE_CONTINUATION_BATCH if continuation else 1
    batch = remaining[:batch_size]
    sent = await _send_movie_part_batch(chat_id, batch, context, user_id)
    left = [part for part in parts if not _movie_part_was_delivered(user_id, part)]
    anchor = parts[0]
    buttons = []
    if user_id:
        label = '❌ إزالة من المفضلة' if is_favorite(user_id, source_id, message_id) else '⭐ أضف السلسلة للمفضلة'
        buttons.append([InlineKeyboardButton(label, callback_data=f'favorite:{source_id}:{message_id}')])
    buttons.append([InlineKeyboardButton('📝 وصف الفلم', callback_data=f'movie_desc:{source_id}:{message_id}')])
    if left:
        buttons.append([InlineKeyboardButton(f'📦 إرسال بقية الأجزاء ({len(left)})',
                           callback_data=f'remaining_movies:{source_id}:{message_id}:0')])
    buttons.append([InlineKeyboardButton('🔎 بحث', callback_data='user_search'), InlineKeyboardButton('⭐ مفضلاتي', callback_data='my_favorites')])
    if not continuation:
        text = f'🎬 أرسلت جزءًا واحدًا من {len(parts)} أجزاء متوفرة.\nاضغط «إرسال بقية الأجزاء» إذا تريد تكمل.'
    else:
        text = f'🎬 أرسلت {sent} أجزاء في هذه الدفعة. المتبقي: {len(left)}.'
    await context.bot.send_message(chat_id, text, reply_markup=InlineKeyboardMarkup(buttons))
    return True

def find_series_episodes(source_id, message_id):
    row = db.execute("SELECT title,caption FROM messages WHERE source_id=? AND message_id=?", (source_id,message_id)).fetchone()
    if not row:
        return []
    info = parse_episode(row["title"], row["caption"])
    if not info:
        return []
    # Prefilter in SQL by the longest series token instead of scanning all.
    _series_tokens = sorted(_word_tokens(info["series"]), key=len, reverse=True)
    rows = []
    if _series_tokens:
        _like = f"%{_series_tokens[0]}%"
        rows = db.execute("SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id WHERE s.active=1 AND (m.normalized_title LIKE ? OR m.normalized_caption LIKE ?) ORDER BY m.message_id", (_like, _like)).fetchall()
    if not rows:
        rows = db.execute("SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id WHERE s.active=1 ORDER BY m.message_id").fetchall()
    copies = {}
    target = normalize(info["series"])
    for item in rows:
        ep = parse_episode(item["title"], item["caption"])
        if not ep or normalize(ep["series"]) != target:
            continue
        quality = _copy_quality(item) or "UNKNOWN"
        key = (ep["season"], ep["episode"], quality)
        # The same episode in the SAME quality (even from another source) is
        # ONE copy — the first wins deterministically. A DIFFERENT quality is
        # a different copy and stays in the stream.
        copies.setdefault(key, {"source_id": item["source_id"], "message_id": item["message_id"],
                                "title": item["title"], "caption": item["caption"], "bot_chat_id": item["bot_chat_id"],
                                "season": ep["season"], "episode": ep["episode"], "quality": quality,
                                "file_size": _row_file_size(item),
                                "duration": item["duration"] if "duration" in item.keys() else 0})
    def _quality_rank(entry):
        return _QUALITY_ORDER.index(entry["quality"]) if entry["quality"] in _QUALITY_ORDER else 99
    # Strict order: season, then episode, then best quality first.
    result = sorted(copies.values(), key=lambda e: (e["season"], e["episode"], _quality_rank(e)))
    print(f"[SERIES GROUP] selected={row['title']!r} series={info['series']!r} copies_found={len(result)}")
    return result

_BOT_ACCESS_ERRORS = {}
async def _bot_can_access(bot, src_row, bot_id):
    """True when the BOT itself is a member of the source channel.
    copy_message only works then; otherwise Telegram answers 'Chat not found'.
    On failure, Telegram's real reason is kept in _BOT_ACCESS_ERRORS so the
    startup log and the admin self-test can show WHY, not a bare warning.
    If the numeric id probe fails, a second probe by the channel's public
    @username runs before giving up."""
    sid = None
    try: sid = src_row["source_id"]
    except Exception: pass
    async def _probe(chat_ref):
        member = await bot.get_chat_member(chat_id=chat_ref, user_id=bot_id)
        return member.status not in ("left", "kicked")
    try:
        if await _probe(src_row["bot_chat_id"]):
            _BOT_ACCESS_ERRORS.pop(sid, None)
            return True
        _BOT_ACCESS_ERRORS[sid] = "Telegram says the bot has left / was kicked from this channel"
        return False
    except Exception as exc:
        first_error = f"{type(exc).__name__}: {exc}"
    uname = ""
    try: uname = (src_row["username"] or "").strip()
    except Exception: uname = ""
    if uname:
        try:
            if await _probe("@" + uname.lstrip("@")):
                _BOT_ACCESS_ERRORS.pop(sid, None)
                return True
        except Exception as exc2:
            _BOT_ACCESS_ERRORS[sid] = f"{first_error} | by username: {type(exc2).__name__}: {exc2}"
            return False
    _BOT_ACCESS_ERRORS[sid] = first_error
    return False

def schedule_delete(chat_id, message_id, minutes=None):
    """Queue a bot-sent message for auto-deletion (survives restarts)."""
    if AUTO_DELETE_MINUTES <= 0 or not message_id:
        return
    mins = AUTO_DELETE_MINUTES if minutes is None else minutes
    if mins <= 0:
        return
    try:
        when = (datetime.now(timezone.utc) + timedelta(minutes=mins)).isoformat()
        db.execute("INSERT OR REPLACE INTO pending_deletes(chat_id,message_id,delete_at) VALUES(?,?,?)",
                   (chat_id, int(message_id), when))
        db.commit()
    except Exception as exc:
        print(f"[AUTODELETE] schedule failed: {exc!r}")


def _delete_minutes_for(title, caption=""):
    """Minutes before a delivered copy is auto-deleted. New releases
    (a year >= NEW_RELEASE_YEAR in the title/caption) are deleted
    faster — they carry the highest copyright-ban risk."""
    if 0 < NEW_RELEASE_DELETE_MINUTES != AUTO_DELETE_MINUTES:
        years = re.findall(r"(?:19|20)\d{2}", f"{title or ''} {caption or ''}")
        if years and max(int(y) for y in years) >= NEW_RELEASE_YEAR:
            return NEW_RELEASE_DELETE_MINUTES
    return AUTO_DELETE_MINUTES


async def _autodelete_note(chat_id, context, user_id, minutes=None):
    if AUTO_DELETE_MINUTES <= 0:
        return
    mins = AUTO_DELETE_MINUTES if minutes is None else minutes
    if mins <= 0:
        return
    try:
        m = await context.bot.send_message(chat_id, tr(user_id, "autodelete_note", mins=mins))
        schedule_delete(chat_id, m.message_id, minutes=mins)
    except Exception:
        pass


async def autodelete_sweeper(app):
    """Background loop: delete delivered copies whose time is up."""
    while True:
        try:
            now = datetime.now(timezone.utc).isoformat()
            rows = db.execute("SELECT chat_id, message_id FROM pending_deletes WHERE delete_at<=? LIMIT 200", (now,)).fetchall()
            for r in rows:
                try:
                    await app.bot.delete_message(chat_id=r[0], message_id=r[1])
                except Exception:
                    pass  # already deleted by the user, or not deletable
                db.execute("DELETE FROM pending_deletes WHERE chat_id=? AND message_id=?", (r[0], r[1]))
            if rows:
                db.commit()
        except Exception as exc:
            print(f"[AUTODELETE] sweep failed: {exc!r}")
        await asyncio.sleep(30)


_FOREIGN_LINK_RE = re.compile(r"(?:https?://|www\.)[^\s<>]+|t\.me/[^\s<>]+|telegram\.me/[^\s<>]+", re.I)
_FOREIGN_USER_RE = re.compile(r"@[A-Za-z0-9_]{4,}")


def _rebrand_caption(caption, bot_username, channel_link):
    """Owner's branding rule: no foreign source is named in a
    delivered movie. Every foreign @username in the caption becomes
    the bot's own @username, and every foreign link becomes the
    owner's channel link (or the bot's own link when no channel
    link is set) — replaced in place, the rest of the caption
    (title, story) untouched. The bot's own mentions and the
    channel link itself are never rewritten."""
    if not caption:
        return caption
    uname = (bot_username or "").lstrip("@").strip()
    mine_user = f"@{uname}" if uname else ""
    mine_link = (channel_link or "").strip() or (f"https://t.me/{uname}" if uname else "")

    def _link_sub(m):
        s = m.group(0)
        if mine_link and s.rstrip("/").lower() == mine_link.rstrip("/").lower():
            return s
        if uname and uname.lower() in s.lower():
            return s
        return mine_link

    def _user_sub(m):
        s = m.group(0)
        if mine_user and s.lower() == mine_user.lower():
            return s
        if mine_link and s.lower() in mine_link.lower():
            return s
        return mine_user

    out = _FOREIGN_LINK_RE.sub(_link_sub, caption)
    out = _FOREIGN_USER_RE.sub(_user_sub, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def _signature_block(bot_username):
    """The owner's rights block for delivered MOVIES: his bot's
    @username, plus his channel link when he filled one in."""
    uname = (bot_username or "").lstrip("@").strip()
    lines = []
    if uname:
        lines.append(f"@{uname}")
    link = (CHANNEL_LINK or "").strip()
    if link:
        lines.append(link)
    return "\n".join(lines)


def _signed_caption(raw_caption, title, bot_username):
    """A movie caption carrying the owner's rights: foreign marks are
    replaced in place (the v49 rule) AND his signature block is
    appended, so every film he sends is signed — even a bare video
    file whose post has no caption at all (it gets title + signature).
    A store caption that already carries the bot's own @ counts as
    already signed and is never signed twice."""
    raw = raw_caption or ""
    base = _rebrand_caption(raw, bot_username, CHANNEL_LINK)
    if not base:
        base = (title or "").strip()
    sig = _signature_block(bot_username)
    if not sig:
        return base
    uname = (bot_username or "").lstrip("@").strip()
    if uname and raw and f"@{uname}".lower() in raw.lower():
        return base
    out = f"{base}\n\n{sig}" if base else sig
    return out if len(out) <= 1024 else base


async def _copy_source_message_raw(chat_id, source_id, message_id, context, signature=False):
    """Deliver one indexed post to a user, trying in order:
    1) Bot API copy by numeric channel id (works when the bot is in the channel).
    2) Bot API copy by public @username (fixes 'Chat not found' for some public channels).
    3) Download + re-upload through the bot, ONLY for files up to ~45MB
       (the Bot API upload limit is 50MB; the old code tried this for movies
       of hundreds of MB, so delivery always failed after a long download).
    4) Server-side FORWARD via the Telethon reader account for large files
       (no download, no size limit). The permanent fix for steps 2-4 being
       needed at all is adding the bot itself to the storage channel.
    """
    src = source_by_id(source_id)
    if not src:
        raise ValueError(f"Unknown source_id={source_id}")
    bot = context.bot
    _cap_kw = {}
    try:
        _row = db.execute("SELECT title, caption, has_media FROM messages WHERE source_id=? AND message_id=?",
                          (source_id, message_id)).fetchone()
        if _row and _row["has_media"]:
            if signature:
                # Movies carry the owner's rights on every send.
                _clean = _signed_caption(_row["caption"] or "", _row["title"] or "",
                                         getattr(bot, "username", "") or "")
                if _clean and _clean != (_row["caption"] or "").strip() and len(_clean) <= 1024:
                    _cap_kw = {"caption": _clean}
            elif (_row["caption"] or "").strip():
                _clean = _rebrand_caption(_row["caption"], getattr(bot, "username", "") or "", CHANNEL_LINK)
                if not _clean:
                    _clean = (_row["title"] or "").strip()
                if _clean and _clean != (_row["caption"] or "").strip() and len(_clean) <= 1024:
                    _cap_kw = {"caption": _clean}
    except Exception:
        _cap_kw = {}
    try:
        return await bot.copy_message(chat_id=chat_id, from_chat_id=src["bot_chat_id"], message_id=message_id, **_cap_kw)
    except Exception as exc1:
        print(f"[COPY] id copy failed source={source_id} message={message_id}: {exc1!r}")
    username = (src["username"] or "").strip()
    if username:
        try:
            return await bot.copy_message(chat_id=chat_id, from_chat_id=f"@{username}", message_id=message_id, **_cap_kw)
        except Exception as exc2:
            print(f"[COPY] @username copy failed source={source_id} message={message_id}: {exc2!r}")
    entity = await entity_for_source(src)
    message = await reader.get_messages(entity, ids=int(message_id))
    if isinstance(message, (list, tuple)):
        message = message[0] if message else None
    if not message:
        raise ValueError(f"Source post {message_id} no longer exists or is inaccessible to the reader account")
    _raw_cap = (message.message or "").strip()
    caption = _signed_caption(_raw_cap, "", getattr(bot, "username", "") or "") if signature else _rebrand_caption(_raw_cap, getattr(bot, "username", "") or "", CHANNEL_LINK)
    if not message.media:
        if caption:
            return await bot.send_message(chat_id=chat_id, text=caption)
        raise ValueError(f"Source post {message_id} has no text or media")
    size = 0
    try:
        size = int(getattr(getattr(message, "file", None), "size", 0) or 0)
    except Exception:
        size = 0
    if message.photo or (0 < size <= 45 * 1024 * 1024) or size == 0 and not message.video and not message.document:
        # Small media (or unknown-size non-video): download and re-upload via the bot.
        with tempfile.TemporaryDirectory(prefix="movie_indexer_relay_") as tmp:
            path = await reader.download_media(message, file=tmp + os.sep)
            if not path or not os.path.isfile(path):
                raise ValueError(f"Could not download source media for post {message_id}")
            extra_caption = ""
            media_caption = caption
            if len(media_caption) > 1024:
                extra_caption = media_caption[1024:]
                media_caption = media_caption[:1024]
            with open(path, "rb") as handle:
                if message.photo:
                    result = await bot.send_photo(chat_id=chat_id, photo=handle, caption=media_caption or None)
                elif message.video or any(isinstance(a, DocumentAttributeVideo) for a in (getattr(message.document, "attributes", []) or [])):
                    result = await bot.send_video(chat_id=chat_id, video=handle, caption=media_caption or None)
                elif message.audio:
                    result = await bot.send_audio(chat_id=chat_id, audio=handle, caption=media_caption or None)
                elif message.voice:
                    result = await bot.send_voice(chat_id=chat_id, voice=handle, caption=media_caption or None)
                else:
                    result = await bot.send_document(chat_id=chat_id, document=handle, caption=media_caption or None)
            if extra_caption:
                await bot.send_message(chat_id=chat_id, text=extra_caption[:4096])
            return result
    # Large file: forward server-side through the reader account (no download).
    print(f"[COPY FORWARD] large file size={size} source={source_id} message={message_id}: forwarding via reader account")
    for drop in (True, False):
        try:
            fwd = await reader.forward_messages(entity=chat_id, messages=int(message_id), from_peer=entity, drop_author=drop)
            if isinstance(fwd, (list, tuple)):
                fwd = fwd[0] if fwd else None
            if fwd:
                return fwd
        except Exception as fexc:
            print(f"[COPY FORWARD] drop_author={drop} failed: {fexc!r}")
    print(f"[DELIVERY FAILED] source={source_id} message={message_id} channel={src['title']!r}: "
          "الحل الدائم — أضف البوت نفسه كمشرف في هذه القناة حتى يرسل منها مباشرة بدون تحويل.")
    raise ValueError(f"تعذر تسليم المنشور {message_id} من قناة «{src['title']}»")


async def perform_add_source(value):
    """Resolve and register a source channel. Returns (status, title_or_error)
    with status in {'added', 'exists', 'error'}."""
    try:
        entity, peer_id, access_hash, title, username, bot_chat_id = await resolve_source(value)
        existing = db.execute("SELECT source_id FROM sources WHERE peer_id=?", (peer_id,)).fetchone()
        if existing:
            return ("exists", title)
        db.execute("DELETE FROM blocked_sources WHERE peer_id=?", (peer_id,))
        cur = db.execute("INSERT INTO sources(peer_id,access_hash,title,username,bot_chat_id,added_at) VALUES(?,?,?,?,?,?)",
                         (peer_id, access_hash, title, username, bot_chat_id, datetime.now(timezone.utc).isoformat()))
        sid = cur.lastrowid
        db.commit()
        register_source_listener(sid, entity)
        index_tasks[sid] = asyncio.create_task(index_history(sid, True))
        return ("added", title)
    except Exception as e:
        return ("error", str(e))


async def analyze_source(value):
    """Sample a candidate channel's last 100 posts and grade it as a source:
    real Telegram video files vs link-only posts, title quality, duplicates,
    activity, and whether the bot itself can access it."""
    entity, peer_id, access_hash, title, username, bot_chat_id = await resolve_source(value)
    posts = await reader.get_messages(entity, limit=100)
    posts = [p for p in (posts or []) if p is not None]
    total = len(posts)
    if not total:
        return (f"🧪 فحص المصدر: {title}\n\nما لقيت منشورات أفحصها — القناة فارغة أو ما أقدر أوصلها.", value)
    videos = photos = links_only = 0
    seen_titles, dup = set(), 0
    with_year = 0
    for p in posts:
        text = (getattr(p, "message", "") or "")
        has_video = bool(getattr(p, "video", None)) or bool(getattr(p, "document", None))
        if has_video:
            videos += 1
        elif getattr(p, "photo", None):
            photos += 1
        if not getattr(p, "media", None) and ("http://" in text or "https://" in text or "t.me/" in text):
            links_only += 1
        cap_title = text.strip().split("\n")[0][:80] if text.strip() else ""
        if cap_title:
            k = normalize(cap_title)
            if k in seen_titles:
                dup += 1
            seen_titles.add(k)
            if re.search(r"\b(19|20)\d{2}\b", cap_title):
                with_year += 1
    last_date = max((p.date for p in posts if getattr(p, "date", None)), default=None)
    bot_ok = "غير معروف"
    try:
        me = await app.bot.get_me() if app else None
        if me and bot_chat_id:
            member = await app.bot.get_chat_member(chat_id=bot_chat_id, user_id=me.id)
            bot_ok = "✅ البوت عضو بالقناة" if member.status not in ("left", "kicked") else "❌ البوت مو عضو — ضيفه مشرف حتى يسلّم منها"
    except Exception:
        bot_ok = "❌ البوت مو عضو — ضيفه مشرف حتى يسلّم منها"
    pct = round(100 * videos / total) if total else 0
    if pct >= 60:
        verdict = "🟢 مصدر قوي — أغلب منشوراته ملفات فيديو حقيقية."
    elif pct >= 30:
        verdict = "🟡 مصدر متوسط — بيه ملفات حقيقية بس هواية محتوى ثاني."
    else:
        verdict = "🔴 مصدر ضعيف لبوتك — أغلبه روابط/صور، والبوت ما يسلّم من الروابط الخارجية."
    report = (f"🧪 فحص المصدر: {title}\n\n"
              f"• منشورات مفحوصة: {total}\n"
              f"• ملفات فيديو حقيقية: {videos} ({pct}%)\n"
              f"• صور فقط: {photos} — روابط بدون ملف: {links_only}\n"
              f"• عناوين بيها سنة إنتاج: {with_year} — مكررة: {dup}\n"
              f"• آخر منشور: {(str(last_date)[:10] if last_date else 'غير معروف')}\n"
              f"• وصول البوت: {bot_ok}\n\n"
              f"الحكم: {verdict}")
    return (report, value)


async def scan_dead_links(limit_total=5000):
    """Check indexed posts against their channels via the reader account.
    Returns (dead[(source_id, message_id)], scanned, capped). Each run
    resumes after the previous run's watermark (setting cleanup_wm), so
    repeated runs walk the whole index instead of re-checking the same
    first posts forever; a completed pass clears the watermark."""
    dead, scanned, capped = [], 0, False
    wm_src = wm_mid = 0
    try:
        _wm = (get_setting("cleanup_wm", "") or "").split(":")
        if len(_wm) == 2:
            wm_src, wm_mid = int(_wm[0]), int(_wm[1])
    except Exception:
        wm_src = wm_mid = 0
    last_src = last_mid = 0
    for src in db.execute("SELECT * FROM sources WHERE active=1 ORDER BY source_id").fetchall():
        if src["source_id"] < wm_src:
            continue
        entity = await entity_for_source(src)
        ids = [r[0] for r in db.execute("SELECT message_id FROM messages WHERE source_id=? ORDER BY message_id", (src["source_id"],)).fetchall()]
        if src["source_id"] == wm_src:
            ids = [i for i in ids if i > wm_mid]
        for i in range(0, len(ids), 100):
            if scanned >= limit_total:
                capped = True
                break
            chunk = ids[i:i + 100]
            msgs = await reader.get_messages(entity, ids=chunk)
            if msgs is None:
                msgs = []
            if not isinstance(msgs, (list, tuple)):
                msgs = [msgs]
            alive = {getattr(m, "id", None) for m in msgs if m is not None}
            for mid in chunk:
                scanned += 1
                last_src, last_mid = src["source_id"], mid
                if mid not in alive:
                    dead.append((src["source_id"], mid))
        if capped:
            break
    try:
        if capped and last_src:
            set_setting("cleanup_wm", f"{last_src}:{last_mid}")
        else:
            set_setting("cleanup_wm", "")
    except Exception:
        pass
    return dead, scanned, capped


async def copy_source_message(chat_id, source_id, message_id, context, signature=False):
    """Deliver one indexed post; bot-sent copies are queued for auto-deletion.
    Reader-forwarded copies (huge files) arrive from another account, so the
    bot cannot recall them — everything else is covered."""
    try:
        result = await _copy_source_message_raw(chat_id, source_id, message_id, context, signature=signature)
    except ValueError as _ve:
        if "no longer exists or is inaccessible" in str(_ve):
            try:
                db.execute("DELETE FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id))
                db.commit()
                print(f"[DEAD CLEAN] removed stale post source={source_id} message={message_id}")
            except Exception:
                pass
        raise
    try:
        if result is not None and type(result).__module__.startswith("telegram"):
            _mins = AUTO_DELETE_MINUTES
            try:
                _r = db.execute("SELECT title,caption FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
                if _r:
                    _mins = _delete_minutes_for(_r["title"], _r["caption"] or "")
            except Exception:
                pass
            schedule_delete(chat_id, result.message_id, minutes=_mins)
    except Exception:
        pass
    return result

async def _send_episode_batch(chat_id, episodes, context, user_id=None):
    """Send a de-duplicated episode batch; persistent per-user tracking prevents repeated sends."""
    sent = 0
    for ep in episodes:
        episode_info = parse_episode(ep.get("title", ""), ep.get("caption", ""))
        series_key = normalize(episode_info["series"]) if episode_info else ""
        if user_id and episode_info:
            if _episode_quality_delivered(user_id, ep):
                continue
        try:
            await copy_source_message(chat_id, ep["source_id"], ep["message_id"], context)
            sent += 1
            if user_id:
                record_watch(user_id, ep["source_id"], ep["message_id"])
                if episode_info:
                    db.execute(
                        "INSERT OR IGNORE INTO delivered_episodes(user_id,series_key,season,episode,quality,sent_at) VALUES(?,?,?,?,?,?)",
                        (user_id, series_key, episode_info["season"], episode_info["episode"],
                         ep.get("quality") or detect_quality(ep.get("title", ""), ep.get("caption", "")) or "UNKNOWN",
                         datetime.now(timezone.utc).isoformat()),
                    )
                    db.commit()
        except Exception as exc:
            print(f"[EPISODE COPY ERROR] {ep['title']!r}: {exc!r}")
    if sent:
        _nmins = min((_delete_minutes_for(ep.get("title", ""), ep.get("caption", "")) for ep in episodes), default=AUTO_DELETE_MINUTES)
        await _autodelete_note(chat_id, context, user_id, minutes=_nmins)
    return sent

def _episode_quality_delivered(user_id, ep):
    """True when THIS copy — same episode in the SAME quality — was already
    sent to this user. A different quality is a different copy and may still
    be sent. A legacy row with unknown quality ('') counts as sent for every
    quality, so episodes delivered before quality tracking are never
    repeated."""
    if not user_id:
        return False
    info = parse_episode(ep.get("title", ""), ep.get("caption", ""))
    if not info:
        return False
    quality = ep.get("quality") or detect_quality(ep.get("title", ""), ep.get("caption", "")) or "UNKNOWN"
    rows = db.execute(
        "SELECT quality FROM delivered_episodes WHERE user_id=? AND series_key=? AND season=? AND episode=?",
        (user_id, normalize(info["series"]), info["season"], info["episode"]),
    ).fetchall()
    return any(r[0] == quality or r[0] == "" or (quality == "UNKNOWN" and r[0] == "SD") for r in rows)


def _episode_was_delivered(user_id, ep):
    info = parse_episode(ep.get("title", ""), ep.get("caption", ""))
    if not user_id or not info:
        return False
    return db.execute(
        "SELECT 1 FROM delivered_episodes WHERE user_id=? AND series_key=? AND season=? AND episode=?",
        (user_id, normalize(info["series"]), info["season"], info["episode"]),
    ).fetchone() is not None

def _season_done_map(user_id, episodes):
    """{(season, episode): True} for episodes this user already received in
    ANY quality — drives the marks in the picker."""
    done = {}
    if not user_id or not episodes:
        return done
    info0 = parse_episode(episodes[0].get("title", ""), episodes[0].get("caption", "") or "")
    if not info0:
        return done
    rows = db.execute(
        "SELECT DISTINCT season, episode FROM delivered_episodes WHERE user_id=? AND series_key=?",
        (user_id, normalize(info0["series"]))).fetchall()
    return {(r[0], r[1]): True for r in rows}


_BOT_USERNAME = None

async def _bot_username(context):
    """The bot's own @username, fetched once and cached — share links
    need it on every picker page, and a get_me call per render is a
    wasted API round-trip on slow hosting."""
    global _BOT_USERNAME
    if _BOT_USERNAME:
        return _BOT_USERNAME
    try:
        me = await context.bot.get_me()
        if me and me.username:
            _BOT_USERNAME = me.username
    except Exception:
        pass
    return _BOT_USERNAME


def _share_button(username, source_id, message_id, title):
    """The v59 share button, reusable on any page: a t.me/share URL
    wrapping this work's get_ deep link, so the recipient lands in
    the bot on this exact work."""
    if not username:
        return None
    deep = f"https://t.me/{username}?start=get_{source_id}_{message_id}"
    url = "https://t.me/share/url?url=" + urllib.parse.quote(deep, safe="") + "&text=" + urllib.parse.quote(f"شاهد «{str(title)[:60]}» بهذا البوت 🎬")
    return InlineKeyboardButton("📤 شارك هذا العمل", url=url)


async def send_series_picker(chat_id, source_id, message_id, context, user_id=None):
    """Visual season picker: one button per season with its episode count
    (a finished season is marked), plus a whole-series remaining button."""
    episodes = find_series_episodes(source_id, message_id)
    if not episodes:
        await context.bot.send_message(chat_id, "ما لقيت حلقات بصيغة S01E01 لهذا المسلسل.")
        return
    info = parse_episode(episodes[0]["title"], episodes[0]["caption"])
    name = info["series"] if info else episodes[0]["title"]
    done = _season_done_map(user_id, episodes)
    seasons = {}
    for ep in episodes:
        seasons.setdefault(ep["season"], set()).add(ep["episode"])
    rows = []
    for season in sorted(seasons):
        ep_numbers = seasons[season]
        finished = bool(ep_numbers) and all(done.get((season, n)) for n in ep_numbers)
        mark = "✅ " if finished else ""
        rows.append([InlineKeyboardButton(f"{mark}الموسم {season} — {len(ep_numbers)} {'حلقة' if len(ep_numbers) == 1 else 'حلقات'}",
                                          callback_data=f"season_pick:{source_id}:{message_id}:{season}")])
    rows.append([InlineKeyboardButton("📦 إرسال كل الحلقات المتبقية", callback_data=f"remaining_episodes:{source_id}:{message_id}:0")])
    if user_id:
        label = "❌ إزالة المسلسل من المفضلة" if is_favorite(user_id, source_id, message_id) else "⭐ أضف المسلسل للمفضلة"
        rows.append([InlineKeyboardButton(label, callback_data=f"favorite:{source_id}:{message_id}")])
        rows.append(_alert_button_row(user_id, episodes))
    _sb = _share_button(await _bot_username(context), source_id, message_id, name)
    if _sb: rows.append([_sb])
    rows.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
    await context.bot.send_message(
        chat_id,
        f"📺 {name}\nاختر الموسم اللي تريده:",
        reply_markup=InlineKeyboardMarkup(rows))


async def send_season_picker(chat_id, source_id, message_id, context, season, user_id=None):
    """One season's page: how many episodes it has, one button per episode
    (received ones marked), a send-whole-season button, and back."""
    all_eps = find_series_episodes(source_id, message_id)
    episodes = [e for e in all_eps if e["season"] == season]
    if not episodes:
        await context.bot.send_message(chat_id, "هذا الموسم ما عاد متوفرًا.")
        return
    info = parse_episode(episodes[0]["title"], episodes[0]["caption"])
    name = info["series"] if info else ""
    done = _season_done_map(user_id, all_eps)
    uniq = sorted({e["episode"] for e in episodes})
    rows, row = [], []
    for ep_no in uniq:
        mark = "✅ " if done.get((season, ep_no)) else ""
        row.append(InlineKeyboardButton(f"{mark}حلقة {ep_no}", callback_data=f"ep_pick:{source_id}:{message_id}:{season}:{ep_no}"))
        if len(row) == 3:
            rows.append(row); row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(f"📦 إرسال كل حلقات الموسم {season}", callback_data=f"season_all:{source_id}:{message_id}:{season}")])
    _sb = _share_button(await _bot_username(context), source_id, message_id, name)
    if _sb: rows.append([_sb])
    rows.append([InlineKeyboardButton("⬅️ كل المواسم", callback_data=f"series_seasons:{source_id}:{message_id}")])
    await context.bot.send_message(
        chat_id,
        f"📺 {name} — الموسم {season}\nمتوفرة {len(uniq)} حلقة. اختر حلقة، أو أرسل الموسم كله بالترتيب:",
        reply_markup=InlineKeyboardMarkup(rows))


async def _send_single_episode_copy(chat_id, source_id, message_id, context, user_id=None, force=False):
    """Deliver exactly one episode post chosen in the picker. An explicit
    tap sends even when ANOTHER quality of the same episode was received
    before — but the SAME episode in the SAME quality is never resent
    silently (the owner's first rule): the user gets a notice with an
    explicit «أرسلها مرة ثانية» button, exactly like movies."""
    await _backfill_group_meta(source_id, message_id)
    if user_id and not force:
        _row = db.execute("SELECT title,caption,file_size,duration FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
        if _row:
            _ep = {"title": _row["title"], "caption": _row["caption"] or "",
                   "quality": _copy_quality(_row)}
            if _episode_quality_delivered(user_id, _ep):
                _info = parse_episode(_row["title"], _row["caption"] or "")
                _q = _ep["quality"]
                _qtxt = _q if _q else _estimated_quality_label(_row_file_size(_row), _row["duration"])
                kb = InlineKeyboardMarkup([
                    [InlineKeyboardButton("📩 أرسلها مرة ثانية", callback_data=f"ep_resend:{source_id}:{message_id}")],
                    [InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")],
                ])
                await context.bot.send_message(chat_id,
                    f"هاي الحلقة (الموسم {_info['season']} الحلقة {_info['episode']} — {_qtxt}) وصلتك من قبل — البوت ما يرسل نفس الحلقة ونفس الدقة مرتين.",
                    reply_markup=kb)
                return
    context.user_data["force_single_episode"] = True
    try:
        await send_original(chat_id, source_id, message_id, context, user_id)
    finally:
        context.user_data.pop("force_single_episode", None)


async def pick_episode(chat_id, source_id, message_id, context, season, episode, user_id=None):
    """Episode tapped in the picker: a single copy is sent directly;
    several quality copies open a quality choice (best first)."""
    await _backfill_group_meta(source_id, message_id)
    copies = [e for e in find_series_episodes(source_id, message_id)
              if e["season"] == season and e["episode"] == episode]
    if not copies:
        await context.bot.send_message(chat_id, "هذه الحلقة ما عادت متوفرة.")
        return
    if len(copies) > 1:
        # Read every copy's real dimensions before naming its quality —
        # not just the anchor's — so no button carries a guessed label
        # while the file itself knows its resolution.
        _bf_seen = set()
        for _c in copies:
            _bk = (_c["source_id"], _c["message_id"])
            if _bk in _bf_seen or len(_bf_seen) >= 10:
                continue
            _bf_seen.add(_bk)
            await _backfill_group_meta(_c["source_id"], _c["message_id"])
        copies = [e for e in find_series_episodes(source_id, message_id)
                  if e["season"] == season and e["episode"] == episode] or copies
    if len(copies) == 1:
        return await _send_single_episode_copy(chat_id, copies[0]["source_id"], copies[0]["message_id"], context, user_id)
    rows = []
    for c in copies:
        _lbl = f"🎞 {_quality_label(c['quality'], c)}"
        if _episode_quality_delivered(user_id, c):
            _lbl += " (وصلتك)"
        rows.append([InlineKeyboardButton(_lbl, callback_data=f"ep_quality:{c['source_id']}:{c['message_id']}")])
    rows.append([InlineKeyboardButton("📦 إرسال كل دقات الحلقة", callback_data=f"ep_quality_all:{source_id}:{message_id}:{season}:{episode}")])
    _epinfo = parse_episode(copies[0]["title"], copies[0]["caption"] or "")
    _sb = _share_button(await _bot_username(context), source_id, message_id, _epinfo["series"] if _epinfo else copies[0]["title"])
    if _sb: rows.append([_sb])
    rows.append([InlineKeyboardButton("⬅️ رجوع للموسم", callback_data=f"season_pick:{source_id}:{message_id}:{season}")])
    await context.bot.send_message(chat_id, f"الحلقة {episode} من الموسم {season} متوفرة بأكثر من دقة — اختر الدقة:",
                                   reply_markup=InlineKeyboardMarkup(rows))


def _best_episode_copies(episodes):
    """One copy per (season, episode) — the best quality — keeping
    the strict season/episode order."""
    def _qrank(e):
        q = e.get("quality") or detect_quality(e.get("title", ""), e.get("caption", "")) or "UNKNOWN"
        return _QUALITY_ORDER.index(q) if q in _QUALITY_ORDER else len(_QUALITY_ORDER)
    best = {}
    for e in episodes:
        k = (e["season"], e["episode"])
        if k not in best or _qrank(e) < _qrank(best[k]):
            best[k] = e
    return [best[k] for k in sorted(best)]


async def send_season_episodes(chat_id, source_id, message_id, context, season, user_id=None):
    """Send every not-yet-sent copy of ONE season in the smart order
    (per-quality no-repeat), in continuation batches."""
    episodes = [e for e in find_series_episodes(source_id, message_id) if e["season"] == season]
    if not episodes:
        await context.bot.send_message(chat_id, "هذا الموسم ما عاد متوفرًا.")
        return
    episodes = _best_episode_copies(episodes)
    remaining = [e for e in episodes if not _episode_quality_delivered(user_id, e)]
    if not remaining:
        await context.bot.send_message(chat_id, f"✅ كل حلقات الموسم {season} سبق إرسالها لك، بدون تكرار.")
        return
    batch = remaining[:EPISODE_CONTINUATION_BATCH]
    sent = await _send_episode_batch(chat_id, batch, context, user_id)
    left = [e for e in episodes if not _episode_quality_delivered(user_id, e)]
    rows = []
    if left:
        rows.append([InlineKeyboardButton(f"📦 إرسال الدفعة التالية من الموسم ({len(left)})", callback_data=f"season_all:{source_id}:{message_id}:{season}")])
    rows.append([InlineKeyboardButton("⬅️ كل المواسم", callback_data=f"series_seasons:{source_id}:{message_id}")])
    await context.bot.send_message(
        chat_id,
        f"✅ أرسلت {sent} من حلقات الموسم {season} بالترتيب. الباقي لك من هذا الموسم: {len(left)}.",
        reply_markup=InlineKeyboardMarkup(rows))


async def send_episode_list(chat_id, source_id, message_id, context, user_id=None):
    # find_series_episodes returns episodes in strict season/episode order and
    # de-duplicates identical SxxExx episodes across all active sources.
    episodes = _best_episode_copies(find_series_episodes(source_id, message_id))
    if not episodes:
        await context.bot.send_message(chat_id, "ما لقيت حلقات بصيغة S01E01 لهذا المسلسل.")
        return

    available = [ep for ep in episodes if not _episode_quality_delivered(user_id, ep)]
    if not available:
        kb = None
        if user_id:
            label = "❌ إزالة المسلسل من المفضلة" if is_favorite(user_id, source_id, message_id) else "⭐ أضف المسلسل للمفضلة"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f"favorite:{source_id}:{message_id}")]])
        if kb is not None and user_id:
            kb.inline_keyboard.append(_alert_button_row(user_id, episodes))
        await context.bot.send_message(chat_id, "✅ كل الحلقات المتوفرة سبق إرسالها لك. ماكو حلقات جديدة.", reply_markup=kb)
        return

    initial = available[:EPISODE_INITIAL_BATCH]
    sent = await _send_episode_batch(chat_id, initial, context, user_id)
    # Recalculate from the database after sending: this avoids stale offsets and
    # makes the 'send remaining' button skip any episodes sent individually.
    remaining = [ep for ep in episodes if not _episode_quality_delivered(user_id, ep)]
    if not remaining:
        kb = None
        if user_id:
            label = "❌ إزالة المسلسل من المفضلة" if is_favorite(user_id, source_id, message_id) else "⭐ أضف المسلسل للمفضلة"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=f"favorite:{source_id}:{message_id}")]])
        if kb is not None and user_id:
            kb.inline_keyboard.append(_alert_button_row(user_id, episodes))
        await context.bot.send_message(chat_id, f"✅ أرسلت {sent} حلقة بالترتيب، وماكو حلقات إضافية.", reply_markup=kb)
        return

    # Keep the flow simple: automatically send the first batch, then offer only
    # the remaining episodes button. No episode picker is shown in this flow.
    buttons = []
    if user_id:
        label = "❌ إزالة المسلسل من المفضلة" if is_favorite(user_id, source_id, message_id) else "⭐ أضف المسلسل للمفضلة"
        buttons.append([InlineKeyboardButton(label, callback_data=f"favorite:{source_id}:{message_id}")])
    buttons.append([InlineKeyboardButton(
        f"📦 إرسال كل الحلقات المتبقية ({len(remaining)})",
        callback_data=f"remaining_episodes:{source_id}:{message_id}:0"
    )])
    if user_id:
        buttons.append(_alert_button_row(user_id, episodes))
    buttons.append([InlineKeyboardButton("🔎 بحث", callback_data="user_search"), InlineKeyboardButton("⭐ مفضلاتي", callback_data="my_favorites")])
    await context.bot.send_message(
        chat_id,
        f"📺 تم إرسال الدفعة الأولى: {sent} حلقات بالترتيب (الموسم ثم رقم الحلقة).\n"
        f"باقي {len(remaining)} حلقة متوفرة. إذا تريدها كلها اضغط الزر أدناه.",
        reply_markup=InlineKeyboardMarkup(buttons),
    )

async def send_all_episodes(chat_id, source_id, message_id, context, user_id=None, offset=0):
    # Each press sends the next batch of not-yet-delivered episodes in order.
    # We intentionally recalculate from SQLite rather than trusting a stale offset.
    episodes = _best_episode_copies(find_series_episodes(source_id, message_id))
    if not episodes:
        await context.bot.send_message(chat_id, "ما لقيت حلقات متوفرة لهذا المسلسل.")
        return
    remaining = [ep for ep in episodes if not _episode_quality_delivered(user_id, ep)]
    if not remaining:
        await context.bot.send_message(chat_id, "✅ تم إرسال كل الحلقات المتوفرة لك مسبقًا، بدون تكرار.")
        return

    batch = remaining[:EPISODE_CONTINUATION_BATCH]
    sent = await _send_episode_batch(chat_id, batch, context, user_id)
    # Re-query after sending so continuation only appears if episodes truly remain.
    left = [ep for ep in episodes if not _episode_quality_delivered(user_id, ep)]
    buttons = []
    if user_id:
        label = "❌ إزالة المسلسل من المفضلة" if is_favorite(user_id, source_id, message_id) else "⭐ أضف المسلسل للمفضلة"
        buttons.append([InlineKeyboardButton(label, callback_data=f"favorite:{source_id}:{message_id}")])
    if left:
        buttons.append([InlineKeyboardButton(
            f"📦 إرسال الدفعة التالية ({len(left)} متبقية)",
            callback_data=f"remaining_episodes:{source_id}:{message_id}:0"
        )])
    keyboard = InlineKeyboardMarkup(buttons) if buttons else None
    await context.bot.send_message(
        chat_id,
        f"✅ أرسلت {sent} حلقة من الدفعة الحالية بالترتيب.\n"
        f"الحلقات المتبقية التي لم تُرسل لك: {len(left)}.",
        reply_markup=keyboard,
    )

def _suggest_full_scan(text, limit=5):
    # Full-scan twin used only as a fallback; see suggest_similar_titles.
    return suggest_similar_titles(text, limit, _force_full=True)

def suggest_similar_titles(text, limit=5, _force_full=False):
    """Return likely title corrections when a search has no confident match.

    Suggestions are ranked from indexed titles (not captions), so a plot word in
    a description cannot produce an unrelated spelling suggestion. Episode
    titles are grouped under their series name.
    """
    q = _clean_search_query(normalize(text))
    q_tokens = _word_tokens(q)
    if not q or len(q) < 2:
        return []

    # Arabic-script query: heard in Latin like search does — the
    # Arabic-token pool cannot contain the Latin title, so full scan
    # and skeleton-match (suggestions used to come back empty for
    # «انترستيلر» while search found Interstellar).
    _latin_q = _latinize_ar(q)
    _suggest_pool = None if (_force_full or _latin_q) else _candidate_rowids(q_tokens, title_only=True)
    if _suggest_pool:
        rows = _rows_by_rowids(_suggest_pool)
        _gk0 = _movie_group_key(q)
        if len(_word_tokens(_gk0)) >= 2:
            _have = {(r["source_id"], r["message_id"]) for r in rows}
            rows = list(rows) + [r for r in _rows_title_all_tokens(_gk0)
                                 if (r["source_id"], r["message_id"]) not in _have]
    else:
        rows = db.execute("""SELECT m.*,s.bot_chat_id FROM messages m
        JOIN sources s ON s.source_id=m.source_id
        WHERE s.active=1 ORDER BY m.message_id DESC""").fetchall()
    ranked = []
    seen = {}
    for row in rows:
        raw_title = str(row["title"] or "").strip()
        if not raw_title:
            continue
        ep = parse_episode(raw_title, row["caption"] or "")
        display_title = (ep.get("series") if ep else raw_title) or raw_title
        candidate = normalize(display_title)
        if not candidate:
            continue

        # Ignore common release noise when it appears in a title.
        candidate = _GROUP_STRIP.sub(" ", _digits_to_latin(candidate))
        candidate = re.sub(r"\b(?:19|20)\d{2}\b", " ", candidate)
        candidate = re.sub(r"\s+", " ", candidate).strip()
        if not candidate:
            continue

        candidate_tokens = _word_tokens(candidate)
        if not candidate_tokens:
            continue
        overlap = len(set(q_tokens) & set(candidate_tokens)) / max(1, len(set(q_tokens)))
        fuzzy_matches = 0
        for token in set(q_tokens):
            if token in candidate_tokens:
                fuzzy_matches += 1
                continue
            threshold = 0.82 if len(token) <= 3 else 0.58
            lt = len(token)
            for ct in candidate_tokens:
                lc = len(ct)
                if 2 * min(lt, lc) < threshold * (lt + lc):
                    continue
                if SequenceMatcher(None, token, ct).ratio() >= threshold:
                    fuzzy_matches += 1
                    break
        fuzzy_coverage = fuzzy_matches / max(1, len(set(q_tokens)))
        _other = max(overlap * 0.82, fuzzy_coverage * 0.78)
        # seq can only raise the score past _other when its length bound
        # does; otherwise the SequenceMatcher call changes nothing.
        _bound = 2 * min(len(q), len(candidate)) / max(1, len(q) + len(candidate))
        seq = SequenceMatcher(None, q, candidate).ratio() if _bound > _other else 0.0
        score = max(seq, _other)
        if _latin_q and _arabic_title_match(_latin_q, candidate):
            score = max(score, 0.85)

        # Short queries need a reasonable direct similarity; longer queries can
        # rely on matching most of their words even if their order differs.
        threshold = 0.43 if len(q) >= 6 else 0.46
        if len(q_tokens) > 1 and fuzzy_coverage >= 0.75:
            threshold = min(threshold, 0.36)
        if score < threshold:
            continue

        # One entry per WORK: a poster post and the film post of the
        # same movie share a group key even when their stored titles
        # differ («Me Before You» vs «Me Before You 2016 1080p»), so
        # they can no longer appear as two same-name choices — and the
        # film post, never the poster alone, anchors the entry.
        if ep:
            key = ("series", normalize(display_title))
        else:
            _gk = _movie_group_key(display_title)
            key = ("movie", _gk) if _gk else ("title", normalize(display_title))
            if key[0] == "movie" and key not in seen:
                for _k2 in seen:
                    if _k2[0] == "movie" and _group_keys_match(_k2[1], key[1]):
                        key = _k2
                        break
        if key in seen:
            _idx = seen[key]
            if ranked[_idx][1]["media_type"] == "photo" and row["media_type"] in ("video", "document"):
                ranked[_idx] = (max(ranked[_idx][0], score), row, display_title, key)
            continue
        seen[key] = len(ranked)
        ranked.append((score, row, display_title, key))

    ranked.sort(key=lambda item: item[0], reverse=True)
    if not ranked and _suggest_pool:
        # Pool may miss a heavily misspelled title; fall back to the full scan
        # exactly once so typo suggestions keep their old recall.
        return _suggest_full_scan(text, limit)
    output = []
    final_seen = set()
    for score, row, display_title, key in ranked:
        if key in final_seen:
            continue
        final_seen.add(key)
        output.append({
            "source_id": row["source_id"],
            "message_id": row["message_id"],
            "title": display_title,
            "score": round(score, 3),
            "is_episode": bool(parse_episode(row["title"], row["caption"] or "")),
        })
        if len(output) >= limit:
            break
    return output


def _title_match_key(value):
    """Normalize a title for exact-vs-typo selection without losing year-only titles."""
    value = _digits_to_latin(normalize(value))
    if not value:
        return ""
    cleaned = _fold_number_words(_GROUP_STRIP.sub(" ", value))
    # Remove a release year only when other title text remains (so a title like 1917 stays intact).
    without_year = re.sub(r"\b(?:19|20|21)\d{2}\b", " ", cleaned)
    if re.search(r"[a-z\u0600-\u06ff]", without_year):
        cleaned = without_year
    return re.sub(r"\s+", " ", cleaned).strip()


def _display_title(title):
    """Clean name for buttons and pick lists: the stored title minus
    release noise (quality/codec/source tags, «فلم/مسلسل» prefixes,
    bracketed group tags, dot/underscore separators), so a suggestion
    shows the work's real name instead of the storage post's raw line
    (owner's report 2026-12-11: «الاسم ما يكتبه صح»). The year stays —
    it tells remakes apart."""
    t = _digits_to_latin(str(title or "").strip())
    t = re.sub(r"\[[^\]]*\]", " ", t)
    t = re.sub(r"[._]+", " ", t)
    t = re.sub(_GROUP_STRIP.pattern, " ", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(?:فلم|مسلسل)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—:|•·")
    return t or str(title or "").strip()


def _result_work_key(item):
    """Identity of the WORK a search result belongs to: a series by
    its series name, a movie by its group key."""
    title = item.get("title", "") or ""
    if item.get("is_episode"):
        ep = parse_episode(title, "")
        if ep:
            return ("series", normalize(ep["series"]))
    gk = _movie_group_key(title)
    return ("movie", gk) if gk else ("title", normalize(title))


def _same_work(a, b):
    ka, kb = _result_work_key(a), _result_work_key(b)
    if ka == kb:
        return True
    return ka[0] == kb[0] == "movie" and _group_keys_match(ka[1], kb[1])


def title_suggestion_keyboard(results):
    buttons = []
    for item in results:
        label = _display_title(item.get("title") or "نتيجة")[:52]
        buttons.append([InlineKeyboardButton(f"🎬 {label}", callback_data=f"open:{item['source_id']}:{item['message_id']}")])
    buttons.append([InlineKeyboardButton("🔎 جرّب اسمًا آخر", callback_data="user_search")])
    buttons.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
    return InlineKeyboardMarkup(buttons)


def _edit_le1(a, b):
    """True when a and b differ by at most one edit: a substitution, an
    insertion, a deletion, or one adjacent transposition."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (len(diff) == 2 and diff[1] == diff[0] + 1
                and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if la > lb:
        a, b, la, lb = b, a, lb, la
    i = j = 0
    skipped = False
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1
            j += 1
        elif not skipped:
            skipped = True
            j += 1
        else:
            return False
    return True


def _edit_le2(a, b):
    """True when a and b differ by at most two edits (substitution,
    insertion, deletion). Bounded DP with early exit — only ever called
    on long title words, where two typos are still unmistakably the
    same word («avanjers» -> «avengers»)."""
    la, lb = len(a), len(b)
    if abs(la - lb) > 2:
        return False
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        row_min = cur[0]
        ai = a[i - 1]
        for j in range(1, lb + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1,
                         prev[j - 1] + (0 if ai == b[j - 1] else 1))
            if cur[j] < row_min:
                row_min = cur[j]
        if row_min > 2:
            return False
        prev = cur
    return prev[lb] <= 2


def _title_typo_match(q, title):
    """Every query word (3+ letters) appears in the title either exactly
    or with a spelling mistake. Short words must match exactly; words of
    4-6 letters may be one edit away; long words (7+) may be TWO edits
    away (v102, his pick «أخطاء أكثر») — «avanjers» still opens
    «Avengers» directly, while a short title is never guessed from two
    wrong letters. This is the confident-typo signal: the handlers open
    such a match directly instead of doubting it with suggestions."""
    qt = [t for t in _word_tokens(q) if len(t) >= 3]
    if not qt:
        return False
    tt = _word_tokens(title)
    if not tt:
        return False
    tt_set = set(tt)
    for tok in qt:
        if tok in tt_set:
            continue
        lt = len(tok)
        if lt < 4:
            return False
        matched = False
        for cand in tt:
            lc = len(cand)
            if lt >= 7:
                if abs(lt - lc) <= 2 and _edit_le2(tok, cand):
                    matched = True
                    break
                if 2 * min(lt, lc) >= 0.80 * (lt + lc) and SequenceMatcher(None, tok, cand).ratio() >= 0.80:
                    matched = True
                    break
            else:
                if abs(lt - lc) <= 1 and _edit_le1(tok, cand):
                    matched = True
                    break
                if 2 * min(lt, lc) >= 0.84 * (lt + lc) and SequenceMatcher(None, tok, cand).ratio() >= 0.84:
                    matched = True
                    break
        if not matched:
            return False
    return True


_AR2LAT = {
    "ا": "a", "أ": "a", "إ": "a", "آ": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "j",
    "ح": "h", "خ": "kh", "د": "d", "ذ": "z", "ر": "r", "ز": "z", "س": "s", "ش": "sh",
    "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "q",
    "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "ة": "a", "و": "w", "ؤ": "w",
    "ي": "y", "ى": "a", "ئ": "y", "ء": "",
}


def _latinize_ar(text):
    """Arabic-script text -> its Latin phonetic form (مايكل -> maykl),
    so a name typed in Arabic exactly as it sounds can meet the Latin
    title in the store. '' when the text has no Arabic letters."""
    if not text or not re.search(r"[\u0600-\u06FF]", text):
        return ""
    return re.sub(r"\s+", " ", "".join(_AR2LAT.get(ch, ch) for ch in text)).strip()


def _name_skeleton(token):
    """Vowel-less, digraph-folded form for cross-script name matching:
    michael -> mkl, maykl -> mkl, heat -> ht, hyth -> ht."""
    t = (token or "").lower()
    for a, b in (("ch", "k"), ("ph", "f"), ("th", "t"), ("kh", "k"), ("sh", "s"), ("gh", "g"), ("ck", "k")):
        t = t.replace(a, b)
    t = re.sub(r"[aeiouy]", "", t)
    t = re.sub(r"(.)\1+", r"\1", t)
    return t


@lru_cache(maxsize=8192)
def _title_skeletons(title):
    """Cached skeleton list of one stored title — the Arabic-name scan
    touches every title, and recomputing skeletons per query was pure
    repeat work (v102 speed). Pure function of the title string."""
    return tuple(s for s in (_name_skeleton(t) for t in _word_tokens(title)) if s)


def _arabic_title_match(latin_q, title):
    """Every word of the latinized Arabic query skeleton-matches a
    title word (one skeleton edit allowed). Sound-alike names match;
    translated titles (العراب for The Godfather) honestly do not —
    letters are all this layer has."""
    qt = [t for t in _word_tokens(latin_q) if len(t) >= 2]
    if not qt:
        return False
    skels = _title_skeletons(title)
    if not skels:
        return False
    for tok in qt:
        sk = _name_skeleton(tok)
        if not sk:
            continue
        if sk in skels or any(_edit_le1(sk, s) for s in skels):
            continue
        return False
    return True


def _clean_search_query(q):
    cleaned = _GROUP_STRIP.sub(" ", _digits_to_latin(q or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned if len(cleaned) >= 2 else q


def search_movies(text, limit=8):
    q = _clean_search_query(normalize(text))
    if not q or len(q) < 2:
        return []
    # An Arabic-script query is also heard in Latin (see _latinize_ar).
    # Its candidate pool is built on Arabic tokens and cannot be
    # trusted to contain the Latin title, so the full scan runs.
    latin_q = _latinize_ar(q)
    # Fast path: score only a candidate pool (FTS5/substring). Fallback to the
    # original full scan when no pool exists, so fuzzy behaviour is unchanged.
    _pool = _candidate_rowids(_word_tokens(q))
    if _pool and not latin_q:
        rows = _rows_by_rowids(_pool, linked_filter=True)
        _gk0 = _movie_group_key(q)
        if len(_word_tokens(_gk0)) >= 2:
            _have = {(r["source_id"], r["message_id"]) for r in rows}
            rows = list(rows) + [r for r in _rows_title_all_tokens(_gk0)
                                 if (r["source_id"], r["message_id"]) not in _have]
    else:
        rows = db.execute("""SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id
       WHERE s.active=1
         AND NOT (m.linked_message_id IS NOT NULL AND m.linked_message_id < m.message_id)
       ORDER BY m.message_id DESC""").fetchall()
    scored = []
    _q_gk = _movie_group_key(q)
    q_tokens = _word_tokens(q)
    q_set = set(q_tokens)
    for row in rows:
        title = normalize(row["normalized_title"] or row["title"] or "")
        caption = normalize(row["normalized_caption"] or row["caption"] or "")
        if not title and not caption:
            continue
        title_tokens, caption_tokens = _row_tokens(title, caption)
        title_overlap = len(q_set & title_tokens) / max(1, len(q_set))
        caption_overlap = len(q_set & caption_tokens) / max(1, len(q_set))
        title_phrase = bool(q and q in title)
        caption_phrase = bool(q and q in caption)
        ar_match = bool(latin_q) and _arabic_title_match(latin_q, title)
        title_typo_match = bool(title and _title_typo_match(q, title)) or bool(
            title and len(q) >= 4
            and 2 * min(len(q), len(title)) >= 0.70 * (len(q) + len(title))
            and SequenceMatcher(None, q, title).ratio() >= 0.70) or ar_match
        # Long descriptions are allowed to match even if the title is different;
        # typo-tolerant title matching lets a single misspelled name pass the gate.
        # The expensive full scoring runs only when one of these cheap gate
        # conditions already holds: when none holds, the row is excluded
        # whatever its score would be, so the results are identical and
        # only the wasted scoring of hopeless rows is skipped.
        if title_phrase or title_typo_match or title_overlap >= 0.50 or caption_phrase or caption_overlap >= (0.50 if len(q_tokens) <= 3 else 0.42):
            score = score_result(q, row)
            if ar_match:
                score = max(score, 0.85)
            # Same work by group identity («The Batman» query, film
            # stored as «Batman 2022 1080p»; «Rocky II» vs «Rocky 2»)
            # is an exact match however the raw strings score — without
            # this the film fell under the threshold and only its
            # poster remained (2026-12-21 probe).
            if score < 0.97 and _q_gk and _group_keys_match(_movie_group_key(row["title"]), _q_gk):
                score = 0.97
            threshold = 0.42 if len(q_tokens) >= 4 else (0.52 if len(q_tokens) >= 2 else 0.64)
            if score >= threshold:
                scored.append((score, row, caption_overlap, title_overlap, title_typo_match))
    scored.sort(key=lambda item: (item[0], item[3], item[2]), reverse=True)
    out = []
    seen = {}
    for score, row, _, _, typo_flag in scored:
        # Deduplicate media groups, exact repeated titles across sources, and
        # episode posts belonging to the same series. Episode picker exposes them.
        ep = parse_episode(row["title"], row["caption"])
        if ep:
            keys = [("series", normalize(ep["series"]))]
        else:
            # One result per movie: poster and film posts of the same
            # work group together even when their stored titles differ
            # by year/quality tags — raw-title keys let both through
            # as two same-name choices, one of them poster-only
            # (owner's report 2026-12-11). An album post carries BOTH
            # its album key and its movie key, so a grouped poster
            # still merges with the film instead of standing alone.
            _gk = _movie_group_key(row["title"])
            keys = [("movie", _gk) if _gk else ("title", normalize(row["title"]))]
            if row["grouped_id"]:
                keys.append(("group", row["grouped_id"]))
        idx = next((seen[k] for k in keys if k in seen), None)
        if idx is None:
            for k in keys:
                if k[0] != "movie":
                    continue
                for _k2, _i2 in seen.items():
                    if _k2[0] == "movie" and _group_keys_match(_k2[1], k[1]):
                        idx = _i2
                        break
                if idx is not None:
                    break
        # The face of a merged result: the film post, never the poster
        # alone; among film copies the cleanest title (fewest leftover
        # release tokens — «Dune Part Two» over «Dune.Part.Two.FGT»),
        # then the best written quality.
        _q = detect_quality(row["title"], row["caption"] or "")
        _rank = (1 if row["media_type"] == "photo" else 0,
                 len(_movie_group_key(row["title"]).split()),
                 _QUALITY_ORDER.index(_q) if _q in _QUALITY_ORDER else 99)
        if idx is not None:
            for k in keys:
                seen.setdefault(k, idx)
            if _rank < out[idx].get("_rank", (9, 99, 99)):
                out[idx].update({"source_id": row["source_id"], "message_id": row["message_id"],
                                 "title": row["title"], "is_episode": bool(ep), "typo": typo_flag,
                                 "_rank": _rank})
            continue
        if len(out) >= limit:
            # Full: no NEW works, but keep scanning — a later copy of
            # an already-listed work must still merge into it and take
            # over as its face (the film behind its poster).
            continue
        for k in keys:
            seen[k] = len(out)
        # Do not expose source/channel names to users.
        out.append({"source_id": row["source_id"], "message_id": row["message_id"], "title": row["title"], "score": score,
                    "is_episode": bool(ep), "typo": typo_flag, "_rank": _rank})
    for item in out:
        item.pop("_rank", None)
    return out

# ---------- Smart bilingual content information (TVmaze + indexed captions) ----------
_tv_info_cache = {}
_translation_cache = {}

def _translate_to_arabic_sync(text):
    """Best-effort public translation; no API key. Tries MyMemory first,
    then the public Google Translate endpoint. Returns '' only when both
    fail, so callers can drop the text instead of showing English."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return ""
    if text in _translation_cache:
        return _translation_cache[text]
    translated = ""
    try:
        query = urllib.parse.urlencode({"q": text[:4500], "langpair": "en|ar"})
        req = urllib.request.Request(
            f"https://api.mymemory.translated.net/get?{query}",
            headers={"User-Agent": "MovieIndexerV3/1.1"},
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
        cand = html.unescape(((data.get("responseData") or {}).get("translatedText") or "")).strip()
        if cand and cand.lower() not in {"no translation available", "quota exceeded"}:
            translated = cand
    except Exception as exc:
        print(f"[TRANSLATION] MyMemory unavailable: {exc!r}")
    if not translated:
        try:
            query = urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": "ar", "dt": "t", "q": text[:4500]})
            req = urllib.request.Request(
                f"https://translate.googleapis.com/translate_a/single?{query}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
            cand = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0]).strip()
            if cand:
                translated = cand
        except Exception as exc:
            print(f"[TRANSLATION] Google fallback unavailable: {exc!r}")
    if translated:
        _translation_cache[text] = translated[:4500]
        return _translation_cache[text]
    return ""


# ---------- Smart movie description (button: وصف الفلم) ----------
_desc_cache = {}
_GENRE_LABELS = ["كوميدي", "رعب", "أكشن", "رومانسي", "دراما", "جريمة", "خيال علمي",
                 "إثارة وتشويق", "عائلي / أنيميشن", "حرب", "تاريخي", "أنمي", "نفسي", "مغامرات"]

def _arabic_ratio(text):
    letters = [c for c in str(text or "") if c.isalpha()]
    if not letters:
        return 0.0
    ar = sum(1 for c in letters if "\u0600" <= c <= "\u06FF")
    return ar / len(letters)

def _detect_genres(text):
    nt = normalize(text or "")
    found = []
    for (_, terms), label in zip(_WISH_GENRES, _GENRE_LABELS):
        if any(normalize(t) and normalize(t) in nt for t in terms):
            found.append(label)
    return found

def _clean_caption_description(caption, title):
    """Extract a real synopsis from an indexed post caption: drop the title
    line, links, channel promos and quality/metadata lines."""
    out = []
    for raw in str(caption or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if normalize(s) == normalize(title):
            continue
        if any(k in s for k in ("اشترك", "قناتنا", "انضم", "تابعنا", "رابط التحميل", "للمشاهدة اضغط", "بوتنا")):
            continue
        # A plot line polluted by a link or a channel mention is still
        # the post's own description — strip the branding, keep the text.
        s = re.sub(r"(https?://|t\.me/)\S+", "", s)
        s = re.sub(r"@[A-Za-z0-9_]{3,}", "", s).strip()
        if len(s) < 12:
            continue
        low = s.lower()
        if re.fullmatch(r"[\W_]+", s):
            continue
        if re.search(r"\b(1080p|720p|480p|2160p|4k|web[- ]?dl|bluray|hdtv|x264|x265|hevc)\b", low) and len(s) < 70:
            continue
        out.append(re.sub(r"#\S+", "", s).strip())
    text = "\n".join(x for x in out if x).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    # A couple of short metadata lines are not a description.
    if len(re.sub(r"\s+", " ", text)) < 40:
        return ""
    return text[:1400]

def _fetch_wiki_summary_sync(title):
    """Best-effort plot summary from Wikipedia (Arabic first, then English)."""
    clean = re.sub(r"\b(19|20)\d{2}\b", "", str(title or "")).strip(" -:|")
    if not clean:
        return None
    for lang in ("ar", "en"):
        try:
            q = urllib.parse.urlencode({"action": "query", "list": "search",
                                        "srsearch": f"{clean} film" if lang == "en" else clean,
                                        "format": "json", "srlimit": 3})
            req = urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php?{q}",
                                         headers={"User-Agent": "MovieIndexerV3/1.2"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            results = ((data.get("query") or {}).get("search") or [])
            if not results:
                continue
            page = results[0].get("title")
            if not page:
                continue
            q2 = urllib.parse.urlencode({"action": "query", "prop": "extracts", "explaintext": 1,
                                         "exintro": 1, "titles": page, "format": "json"})
            req2 = urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php?{q2}",
                                          headers={"User-Agent": "MovieIndexerV3/1.2"})
            with urllib.request.urlopen(req2, timeout=6) as resp:
                data2 = json.loads(resp.read().decode("utf-8"))
            pages = ((data2.get("query") or {}).get("pages") or {})
            for pg in pages.values():
                extract = re.sub(r"\s+", " ", (pg.get("extract") or "")).strip()
                if len(extract) >= 80:
                    return extract[:1600], lang, page
        except Exception as exc:
            print(f"[MOVIE DESC] wikipedia {lang} failed for {title!r}: {exc!r}")
    return None


def _extract_caption_fields(caption):
    """Pull labeled fields (story/cast/director/origin/duration) out of a post
    caption — many posts carry these even when they have no full synopsis."""
    cap = str(caption or "")
    fields = {}
    m = re.search(r"(?:قصة(?:\s*الفيلم)?|نبذة|تدور\s*(?:الأحداث|احداث))[:：\-]*\s*(.+)", cap, re.S)
    if m:
        story = m.group(1).strip()
        story = re.split(r"\n\s*(?:بطولة|تمثيل|إخراج|اخراج|التصنيف|النوع|الجودة|سنة|المدة|البلد)[:：]", story)[0].strip()
        story = re.sub(r"(https?://|t\.me/)\S+", "", story).strip()
        if len(story) >= 25:
            fields["story"] = story[:1200]
    m = re.search(r"(?:بطولة|تمثيل)[:：]\s*(.+)", cap)
    if m:
        fields["cast"] = m.group(1).strip()[:150]
    m = re.search(r"(?:إخراج|اخراج)[:：]\s*(.+)", cap)
    if m:
        fields["director"] = m.group(1).strip()[:100]
    m = re.search(r"(?:المدة|مدة الفيلم)[:：]\s*(.+)", cap)
    if m:
        fields["duration"] = m.group(1).strip()[:40]
    for word, label in (("مدبلج", "مدبلج إلى العربية"), ("مترجم", "مترجم إلى العربية"),
                        ("هندي", "من السينما الهندية"), ("تركي", "إنتاج تركي"),
                        ("كوري", "إنتاج كوري"), ("مصري", "إنتاج مصري"), ("ياباني", "إنتاج ياباني")):
        if word in cap:
            fields["country"] = label
            break
    return fields

def _compose_smart_description(title, year, genres, fields):
    """Compose an honest mini-description purely from the movie's own known
    data when no written synopsis exists anywhere."""
    clean_title = re.sub(r"\b(19|20)\d{2}\b", "", str(title or "")).strip(" -:|") or str(title or "")
    g = " و".join(genres[:2]) if genres else ""
    if g and year:
        parts = [f"«{clean_title}» فيلم {g} من إنتاج سنة {year}."]
    elif year:
        parts = [f"«{clean_title}» فيلم من إنتاج سنة {year}."]
    elif g:
        parts = [f"«{clean_title}» فيلم {g}."]
    else:
        parts = [f"«{clean_title}» فيلم محفوظ بمكتبة القناة."]
    if fields.get("cast"):
        parts.append(f"من بطولة {fields['cast']}.")
    if fields.get("director"):
        parts.append(f"وإخراج {fields['director']}.")
    if fields.get("country"):
        parts.append(f"وهو {fields['country']}.")
    if fields.get("duration"):
        parts.append(f"مدته {fields['duration']}.")
    parts.append("ما توفرت له نبذة قصصية جاهزة بالمصادر، فهذه النبذة ركّبها البوت ذكيًا من بيانات الفلم نفسه حتى تاخذ فكرة عامة عنه قبل المشاهدة.")
    return " ".join(parts)


def _ai_models_sync():
    """Model ids the configured AI endpoint offers for this key (or [])."""
    try:
        req = urllib.request.Request(f"{AI_BASE_URL}/models",
                                     headers={"Authorization": f"Bearer {AI_API_KEY}"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [str(m.get("id")) for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
    except Exception:
        return []


def _ai_candidate_models():
    """Ordered fallback models from this key's own model list: stable
    Flash models first, lite next, previews/preview-only lines (near-zero
    free quota) last. Ids are normalised (a leading 'models/' is stripped)."""
    pool = []
    for raw in _ai_models_sync():
        mid = raw.split("/", 1)[1] if raw.startswith("models/") else raw
        if mid and mid not in pool and mid != (AI_MODEL or "gpt-4o-mini"):
            pool.append(mid)
    def has(m, *words): return any(w in m.lower() for w in words)
    tiers = [
        [m for m in pool if has(m, "flash") and not has(m, "lite", "preview", "omni", "exp")],
        [m for m in pool if has(m, "flash") and not has(m, "preview", "omni", "exp")],
        [m for m in pool if has(m, "gemini") and not has(m, "preview", "omni", "exp")],
        [m for m in pool if has(m, "flash")],
        list(pool),
    ]
    ordered = []
    for tier in tiers:
        for m in sorted(tier, reverse=True):
            if m not in ordered:
                ordered.append(m)
    return ordered


def _ai_post_sync(body_obj, timeout=25):
    """POST one chat/completions body and return the parsed JSON dict.
    Providers retire model names for new keys (a fresh Google AI Studio key
    answers 404 for a model an older key still has) and each free model has
    its own daily quota (429). On a model/quota failure, walk this key's own
    model list (stable models first), remember the first that answers in
    AI_MODEL so later calls start right, and return its reply."""
    global AI_MODEL
    def _send(model):
        payload = dict(body_obj); payload["model"] = model
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(f"{AI_BASE_URL}/chat/completions", data=body,
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {AI_API_KEY}"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    current = AI_MODEL or "gpt-4o-mini"
    try:
        return _send(current)
    except urllib.error.HTTPError as exc:
        detail = ""
        try: detail = exc.read().decode("utf-8", "ignore")
        except Exception: pass
        if exc.code not in (404, 429) and "model" not in detail.lower():
            raise
        first_exc = exc
    for cand in _ai_candidate_models():
        try:
            data = _send(cand)
        except Exception:
            continue
        print(f"[AI] model '{current}' unavailable - switching to '{cand}' from this key's model list")
        AI_MODEL = cand
        return data
    raise first_exc


def _ai_chat_sync(prompt, temperature=0.3):
    """One raw AI chat call (same endpoint/key as the description generator).
    Returns the reply text or '' on any failure."""
    if not AI_API_KEY:
        return ""
    try:
        data = _ai_post_sync({"model": AI_MODEL or "gpt-4o-mini",
                              "messages": [{"role": "user", "content": prompt}],
                              "temperature": temperature}, timeout=20)
        return (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    except Exception as exc:
        print(f"[AI TASTE] chat failed: {exc!r}")
        return ""


def _ai_json(text):
    if not text:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    chunk = text[start:end + 1]
    try:
        return json.loads(chunk)
    except Exception:
        pass
    try:
        # Models sometimes answer with single quotes ({'title': 'X'}) —
        # the vision prompt itself shows that shape, so accept it too.
        import ast
        val = ast.literal_eval(chunk)
        return val if isinstance(val, dict) else None
    except Exception:
        return None


def _ai_vision_title_sync(image_bytes):
    """Ask the vision model which movie/series a poster or screenshot
    shows. Returns a title string or '' — only runs when the owner set an
    AI key; never invents a title on failure."""
    if not AI_API_KEY or not image_bytes:
        return ""
    try:
        import base64
        b64 = base64.b64encode(image_bytes).decode("ascii")
        prompt = ("Look at this movie/TV poster or screenshot. Identify the work it shows. "
                  "Reply with ONLY a JSON object like {'title': 'Inception'} with the original title of the work. "
                  "If you cannot identify it, reply {'title': ''}.")
        data = _ai_post_sync({"model": AI_MODEL or "gpt-4o-mini",
                              "messages": [{"role": "user", "content": [
                                  {"type": "text", "text": prompt},
                                  {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}],
                              "temperature": 0}, timeout=30)
        content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        parsed = _ai_json(content)
        if parsed and parsed.get("title"):
            return str(parsed["title"]).strip()
        if content and "{" not in content:
            return content.splitlines()[0].strip()[:120]
        return ""
    except Exception as exc:
        print(f"[PHOTO SEARCH] vision failed: {exc!r}")
        return ""


_WISH_STARTERS = ("اريد", "أريد", "دور لي", "دورلي", "دوّر", "رشح", "اقترح", "مزاجي",
                  "خاطري اشاهد", "نفسي اشاهد", "شنو اشاهد", "شو اشاهد", "ما ادري شنو اشاهد",
                  "recommend", "what to watch", "movie for tonight")


def _looks_like_wish(text):
    """True when a plain chat message reads like a taste request rather than a
    title search, so the bot answers conversationally ('دور فلم على ذوقك')."""
    t = " " + normalize(text or "") + " "
    return any(normalize(k) in t for k in _WISH_STARTERS)


_WISH_FILLER = {"فلم", "فيلم", "مسلسل", "اشاهد", "شاهد", "لي", "على", "علي", "عن", "و"}


def _strip_wish_framing(text):
    """Remove the wish framing from a message so the NAME inside it can
    be searched: «اريد فلم مايكل» -> «مايكل». Pure mood text leaves
    only genre words, which never produce a confident title hit."""
    t = normalize(text or "")
    for k in _WISH_STARTERS:
        t = t.replace(normalize(k), " ")
    return " ".join(w for w in t.split() if w not in _WISH_FILLER)


def _named_title_hit(text):
    """The confidently-named stored work in a free text, or None:
    an exact title (release tags ignored) or a one-letter-typo /
    arabic-name confident match. Anything weaker stays a wish."""
    if not text or len(text.strip()) < 2:
        return None
    rs = search_movies(text)
    if not rs:
        return None
    g = _movie_group_key(text)
    for r in rs:
        if g and _group_keys_match(_movie_group_key(r.get("title", "")), g):
            return r
    return rs[0] if rs[0].get("typo") else None


_ACTOR_PREFIX_RE = re.compile(r"(?:أفلام|افلام|أعمال|اعمال|مسلسلات|فيلمات)\s+(.+)$")

def _actor_query_name(text):
    """The actor name in an explicit «أفلام/أعمال/مسلسلات X» query, or ''.
    Genre words («أفلام أكشن») are wishes, not people — never actors."""
    m = _ACTOR_PREFIX_RE.search(str(text or ""))
    if not m:
        return ""
    name = _clean_request_title(m.group(1))
    name = re.sub(r"^(?:الممثل|للممثل)\s+", "", name).strip()
    nn = normalize(name)
    if len(nn) < 3:
        return ""
    for (_terms, _labels) in _WISH_GENRES:
        if any(normalize(t) == nn for t in _terms):
            return ""
    if nn in {normalize(w) for w in _WISH_STOP}:
        return ""
    return name


def _actor_works(name, limit=10):
    """Works in the store whose post names this actor (his request,
    2026-11-27: send an actor's name, get his films AND series). The
    cast field («بطولة:») is the strong signal; a plain caption mention
    counts only for multi-word names and only when no cast hit exists.
    One entry per work; posters never anchor a work."""
    name = _clean_request_title(str(name or ""))
    nname = normalize(name)
    if len(nname) < 3:
        return []
    rows = db.execute("""SELECT m.* FROM messages m JOIN sources s ON s.source_id=m.source_id
        WHERE s.active=1 AND m.media_type<>'photo' AND m.normalized_caption LIKE ?
        ORDER BY m.message_id DESC LIMIT 400""", (f"%{nname}%",)).fetchall()
    cast_hits, plain_hits = [], []
    for r in rows:
        cast = _extract_caption_fields(r["caption"] or "").get("cast", "")
        if nname in normalize(cast):
            cast_hits.append(r)
        elif len(nname.split()) >= 2:
            plain_hits.append(r)
    works, seen = [], set()
    for r in (cast_hits or plain_hits):
        ep = parse_episode(r["title"], r["caption"] or "")
        k = ("series", normalize(ep["series"])) if ep else ("movie", _movie_group_key(r["title"]))
        if k in seen:
            continue
        seen.add(k)
        works.append({"source_id": r["source_id"], "message_id": r["message_id"], "title": r["title"]})
        if len(works) >= limit:
            break
    return works


def _actor_has_cast(name):
    """True when some stored post names this actor in its cast field —
    the strong signal that a bare name means the person, not a title."""
    nname = normalize(_clean_request_title(str(name or "")))
    if len(nname) < 3:
        return False
    rows = db.execute("""SELECT m.caption FROM messages m JOIN sources s ON s.source_id=m.source_id
        WHERE s.active=1 AND m.normalized_caption LIKE ? LIMIT 60""", (f"%{nname}%",)).fetchall()
    return any(nname in normalize(_extract_caption_fields(r["caption"] or "").get("cast", "")) for r in rows)


async def _present_actor_works(update, context, uid, name, works):
    lines = [tr(uid, "actor_head", name=name, count=len(works))]
    buttons = []
    for w in works:
        _t, _cb = _trend_open(w)
        lines.append(f"🎬 {_t[:52]}")
        buttons.append([InlineKeyboardButton(f"🎬 {_t[:44]}", callback_data=_cb)])
    buttons.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
    return await update.effective_message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))


def _episode_query_hit(epq):
    """The stored post of ONE exact episode named by a parsed query
    («series + season + episode»), best quality first — or None when
    that episode is not in the store, so the caller falls back to the
    normal search (which still opens the series)."""
    try:
        cands = search_movies(epq["series"], limit=8)
    except Exception:
        return None
    for r in cands:
        try:
            eps = find_series_episodes(r["source_id"], r["message_id"])
        except Exception:
            continue
        if not eps:
            continue
        match = [e for e in eps
                 if e.get("season") == epq["season"] and e.get("episode") == epq["episode"]]
        if match:
            best = _best_episode_copies(match)
            if best:
                return best[0]
    return None


def _work_year(text):
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(text or ""))
    return int(m.group(1)) if m else None


def _cast_names(cast_text):
    """Individual names out of a «بطولة:» string."""
    out = []
    for p in re.split(r"[,،/·•|]+", str(cast_text or "")):
        p = re.sub(r"\s+", " ", p).strip(" -:")
        if len(normalize(p)) >= 4 and len(p) <= 40:
            out.append(p)
    return out[:6]


def _similar_works(source_id, message_id, limit=6):
    """Works in the store most similar to this one, ranked by shared
    signals — same cast first, then shared genres, same director, same
    kind (film/series), close year. One entry per work (a series is a
    single entry), never the work itself, never a poster-only work.
    Each result carries a «why» built from the signals that fired, so
    the list explains itself even with no AI key."""
    anchor = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
    if not anchor:
        return []
    a_text = (anchor["title"] or "") + "\n" + (anchor["caption"] or "")
    a_ep = parse_episode(anchor["title"], anchor["caption"] or "")
    a_fields = _extract_caption_fields(anchor["caption"] or "")
    a_cast = _cast_names(a_fields.get("cast", ""))
    a_genres = _detect_genres(a_text)
    a_year = _work_year(a_text)
    a_key = ("s", normalize(a_ep["series"])) if a_ep else ("m", _movie_group_key(anchor["title"]))
    pool_tokens = set()
    for nm in a_cast:
        pool_tokens |= set(_word_tokens(normalize(nm)))
    if a_fields.get("director"):
        pool_tokens |= set(_word_tokens(normalize(a_fields["director"])))
    for (_terms, _label) in zip(_WISH_GENRES, _GENRE_LABELS):
        if _label in a_genres:
            for t in _terms:
                pool_tokens |= set(_word_tokens(normalize(t)))
    rowids = _candidate_rowids(sorted(pool_tokens), title_only=False, limit=1200) if pool_tokens else None
    rows = _rows_by_rowids(rowids, linked_filter=True) if rowids else []
    if not rows:
        rows = db.execute("SELECT m.*, s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id WHERE s.active=1 ORDER BY m.message_id DESC LIMIT 1500").fetchall()
    best = {}
    for r in rows:
        if r["media_type"] == "photo":
            continue
        r_text = (r["title"] or "") + "\n" + (r["caption"] or "")
        r_ep = parse_episode(r["title"], r["caption"] or "")
        r_key = ("s", normalize(r_ep["series"])) if r_ep else ("m", _movie_group_key(r["title"]))
        if r_key == a_key:
            continue
        r_fields = _extract_caption_fields(r["caption"] or "")
        n_text = normalize(r_text)
        shared_cast = [nm for nm in a_cast if normalize(nm) and normalize(nm) in n_text]
        r_genres = _detect_genres(r_text)
        shared_genres = [g for g in a_genres if g in r_genres]
        same_dir = bool(a_fields.get("director") and r_fields.get("director") and normalize(a_fields["director"]) == normalize(r_fields["director"]))
        if not shared_cast and not shared_genres and not same_dir:
            continue
        score = 3.0 * len(shared_cast) + 2.0 * len(shared_genres) + (1.5 if same_dir else 0.0)
        if bool(r_ep) == bool(a_ep):
            score += 0.7
        r_year = _work_year(r_text)
        if a_year and r_year:
            d = abs(a_year - r_year)
            if d <= 3:
                score += 0.5
            elif d <= 7:
                score += 0.25
        why = []
        if shared_cast:
            why.append("بطولة " + shared_cast[0])
        if shared_genres:
            why.append("نفس النوع: " + " و".join(shared_genres[:2]))
        if same_dir:
            why.append("نفس المخرج")
        cur = best.get(r_key)
        if cur is None or score > cur[0]:
            best[r_key] = (score, r, why)
    ranked = sorted(best.values(), key=lambda x: -x[0])
    out = []
    for score, r, why in ranked[:limit]:
        out.append({"source_id": r["source_id"], "message_id": r["message_id"], "title": r["title"],
                    "is_episode": bool(parse_episode(r["title"], r["caption"] or "")),
                    "why": "، ".join(why), "score": score})
    return out


async def _similar_ai_rerank(anchor, cands, limit=6):
    """AI re-orders the rule-ranked similar works by real similarity of
    story and mood, one-line reason each. Returns (works, reasons by
    «sid:mid») or None when AI is off/fails — the caller then keeps
    the rule order with its signal reasons."""
    if not AI_API_KEY or len(cands) < 2:
        return None
    a_fields = _extract_caption_fields(anchor["caption"] or "")
    a_desc = (a_fields.get("story") or _clean_caption_description(anchor["caption"] or "", anchor["title"]) or "")[:220]
    listing = []
    for i, r in enumerate(cands):
        _cr = db.execute("SELECT caption FROM messages WHERE source_id=? AND message_id=?", (r["source_id"], r["message_id"])).fetchone()
        cap = re.sub(r"\s+", " ", str((_cr[0] if _cr else "") or "")).strip()[:200]
        listing.append(f"{i}. {r['title']} — {cap}")
    prompt = (
        f"عمل اسمه «{anchor['title']}»" + (f" وقصته: {a_desc}" if a_desc else "")
        + "\nهاي أعمال مرشحة من نفس المكتبة:\n" + "\n".join(listing)
        + "\nرتّب المرشحين من الأقرب لهذا العمل فعلًا (قصة وأجواء ونوع وبطولة)، واستبعد أي مرشح ما يشبهه."
        + f"\nأعد JSON فقط بمفتاح picks: قائمة عناصر، كل عنصر بيه i (رقم المرشح) وreason (سبب قصير بالعربي ليش يشبه العمل). اختر بحد أقصى {limit}، ولا تخترع أرقام من خارج القائمة.")
    raw = await asyncio.to_thread(_ai_chat_sync, prompt)
    parsed = _ai_json(raw) or {}
    picks, reasons = [], {}
    for pk in parsed.get("picks") or []:
        try:
            i = int(pk.get("i"))
        except Exception:
            continue
        if 0 <= i < len(cands) and i not in picks:
            picks.append(i)
            reasons[f"{cands[i]['source_id']}:{cands[i]['message_id']}"] = str(pk.get("reason") or "")[:120]
        if len(picks) >= limit:
            break
    if not picks:
        return None
    return ([cands[i] for i in picks], reasons)


def _genre_store_picks(query, limit=5):
    """Store picks for a genre/vibe query that no title matched
    («أكشن», «رعب»): the store's best of that kind, via the taste
    engine whose genre condition is hard (v65), judged from each
    work's full text (v66), poster-free. Empty when the query names
    no genre — a missing TITLE keeps the classic not-found path."""
    if not _detect_genres(query or ""):
        return []
    try:
        return smart_recommend(query, limit=limit)
    except Exception:
        return []


async def _present_genre_picks(update, context, uid, query, picks):
    """The genre-browse answer: the store's best of the kind the user
    named, as a numbered list with open buttons — plus the menu's
    request button for a SPECIFIC title, never a request for the
    genre word itself."""
    _glabel = " و".join(_detect_genres(query)[:2])
    _lines = [f"🔎 ما في عمل باسم «{query}» بالمخزن — بس إذا تدور {_glabel}، هذني من أفضل أعمال {_glabel} بالمكتبة:"]
    _btns = []
    for _i, _c in enumerate(picks, 1):
        _t, _cb = _trend_open(_c)
        _lines.append(f"{_i}. {_t}")
        _btns.append([InlineKeyboardButton(f"🎬 {_t[:44]}", callback_data=_cb)])
    _btns.append([InlineKeyboardButton("📩 اطلب فلم معين بالاسم", callback_data="user_request")])
    _btns.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
    return await update.effective_message.reply_text("\n".join(_lines), reply_markup=InlineKeyboardMarkup(_btns))


def _ai_named_store_hit(title):
    """Verify one AI-proposed name against the store (his idea,
    2026-12-12: «الذكاء يساعد بأسماء ويدور بمخزن»): the AI proposes
    real film/series names fitting the wish, and only a confident
    store match — exact work identity or confident typo, never a
    poster alone — is ever shown. A name the store does not have is
    dropped silently; availability is never invented."""
    hit = _named_title_hit(str(title or "").strip())
    if not hit:
        return None
    try:
        row = db.execute("SELECT media_type FROM messages WHERE source_id=? AND message_id=?",
                         (hit["source_id"], hit["message_id"])).fetchone()
        if row and row[0] == "photo":
            return None
    except Exception:
        pass
    if hit.get("is_episode"):
        ep = parse_episode(hit["title"], "")
        if ep:
            hit = {**hit, "title": ep["series"]}
    return hit


async def _ai_search_rescue(query, uid=None):
    """AI helps the bot MORE (owner 2026-12-30: «خلي ذكاء يساعد بوت
    اكثر»): when plain search misses — a meaning-translated Arabic
    name («العراب»), a foreign description, a garbled name — the AI
    proposes the real titles it could be, each verified against the
    store; only verified works are offered. [] without a key."""
    if not AI_API_KEY:
        return []
    if uid is not None and not is_vip(uid) and ai_usage_today(uid) >= FREE_AI_DAILY:
        return []
    raw = await asyncio.to_thread(
        _ai_chat_sync,
        "مستخدم دوّر بهذا النص عن فلم أو مسلسل وما انلكى:\n"
        f"«{query}»\n"
        "خمّن الأعمال الحقيقية المشهورة اللي ممكن يقصدها (اسم مترجم بالمعنى، وصف، أو اسم مكتوب غلط) وأعد JSON فقط: "
        '{"titles": [{"t": "العنوان الأصلي الإنجليزي مع سنة الإنتاج", "r": "سبب قصير"}]} '
        "لحد ٨ أعمال حقيقية فقط، لا تخترع أسماء.")
    parsed = _ai_json(raw) or {}
    hits, works = [], []
    for _item in (parsed.get("titles") or [])[:8]:
        _t = str(_item.get("t") or _item.get("title") or "").strip() if isinstance(_item, dict) else str(_item or "").strip()
        if len(_t) < 2:
            continue
        _hit = _ai_named_store_hit(_t)
        if _hit and not any(_same_work(_hit, _w) for _w in works):
            works.append(_hit); hits.append(_hit)
        if len(hits) >= 5:
            break
    if hits and uid is not None and not is_vip(uid):
        ai_usage_bump(uid)
    return hits


async def smart_recommend_ai(wish, limit=5, exclude=frozenset(), history=None, refine="", lang="ar"):
    """AI layer on top of smart_recommend (idea: taste finder wired to AI).
    1) AI reads the wish (plus this chat's earlier wishes/refinements) and
    turns it into a genre/keyword profile. 2) The indexed library is ranked by
    that profile via the normal matcher. 3) AI re-ranks the top candidates and
    gives a one-line Arabic reason per pick.
    Returns (recs, reasons{key: reason}, note) or None if AI is off/fails."""
    if not AI_API_KEY:
        return None
    hist = ""
    if history:
        hist = "\nطلبات سابقة بنفس الجلسة: " + " | ".join(str(h) for h in history[-4:])
    if refine:
        hist += f"\nتعديل جديد من المستخدم على الاقتراحات السابقة: {refine}"
    _lang_note = "\nWrite the note in English." if lang == "en" else ""
    profile_raw = await asyncio.to_thread(
        _ai_chat_sync,
        "حلل طلب مستخدم يبحث عن فلم أو مسلسل على ذوقه، وأعد JSON فقط:\n"
        f"الطلب: «{wish}»{hist}\n"
        'المطلوب JSON: {"genres": [من: أكشن، رعب، كوميديا، دراما، جريمة، خيال علمي، رومانسي، إثارة، مغامرات، عائلي، تاريخي، أنمي], '
        '"keywords": [كلمات بحث حرة عربي/إنجليزي عن الموضوع], '
        '"titles": [{"t": "اسم عمل حقيقي مشهور يناسب الطلب، بالعنوان الأصلي الإنجليزي مع سنة الإنتاج", "r": "سبب قصير ليش يناسبه"}], '
        '"note": "جملة وحدة تلخص فهمك لذوق المستخدم"} '
        'بـtitles اذكر لحد ١٢ عملًا حقيقيًا معروفًا يناسب الطلب فعلًا (مسلسلات إذا طلب مسلسلًا) — أسماء حقيقية فقط، لا تخترع أسماء.' + _lang_note)
    profile = _ai_json(profile_raw) or {}
    genres = [str(g) for g in (profile.get("genres") or [])][:4]
    keywords = [str(k) for k in (profile.get("keywords") or [])][:6]
    note = str(profile.get("note") or "").strip()[:200]
    # AI-proposed names, verified one by one against the store.
    named, named_reasons, _named_keys, _named_works = [], {}, set(), []
    for _item in (profile.get("titles") or [])[:12]:
        if isinstance(_item, dict):
            _t = str(_item.get("t") or _item.get("title") or "").strip()
            _r = str(_item.get("r") or _item.get("reason") or "").strip()[:120]
        else:
            _t, _r = str(_item or "").strip(), ""
        if len(_t) < 2:
            continue
        _hit = _ai_named_store_hit(_t)
        if not _hit:
            continue
        _key = f"{_hit['source_id']}:{_hit['message_id']}"
        if _key in exclude or _key in _named_keys:
            continue
        if any(_same_work(_hit, _w) for _w in _named_works):
            continue
        _named_keys.add(_key)
        _named_works.append(_hit)
        named.append(_hit)
        if _r:
            named_reasons[_key] = _r
        if len(named) >= limit:
            break
    pool_query = " ".join([wish] + genres + keywords)
    cands = smart_recommend(pool_query, limit=30, exclude=exclude)
    if len(cands) < limit:
        seenk = {f"{r['source_id']}:{r['message_id']}" for r in cands}
        for r in smart_recommend(wish, limit=30, exclude=exclude):
            k = f"{r['source_id']}:{r['message_id']}"
            if k not in seenk:
                cands.append(r); seenk.add(k)
    if not cands:
        return (named[:limit], named_reasons, note)
    listing = []
    for i, r in enumerate(cands[:25]):
        cap = ""
        try:
            _cr = db.execute("SELECT caption, grouped_id FROM messages WHERE source_id=? AND message_id=?",
                             (r["source_id"], r["message_id"])).fetchone()
            cap = re.sub(r"\s+", " ", str((_cr[0] if _cr else "") or "")).strip()
            if not cap and _cr and _cr[1]:
                _pr = db.execute("SELECT caption FROM messages WHERE source_id=? AND grouped_id=? AND media_type='photo' AND caption<>'' ORDER BY message_id LIMIT 1",
                                 (r["source_id"], _cr[1])).fetchone()
                if _pr:
                    cap = re.sub(r"\s+", " ", str(_pr[0] or "")).strip()
            cap = cap[:200]
        except Exception:
            cap = ""
        listing.append(f"{i}. {r['title']} — {cap}")
    rerank_prompt = (
        "رتّب هاي الأعمال لمستخدم طلب: "
        f"«{wish}»{hist}\nهاي المرشحين من مكتبته:\n" + "\n".join(listing)
        + "\nاحكم على كل عمل من وصفه المكتوب وياه: لا تختر عملًا لا يطابق نوع الطلب فعلًا، ولا تختر عملًا وصفه فارغ أو غامض إذا توفر غيره أوضح."
        + f"\nأعد JSON فقط بمفتاح picks: قائمة عناصر، كل عنصر بيه i (رقم المرشح) وreason (سبب قصير ليش يناسبه{' بالإنجليزية' if lang == 'en' else ' بالعربي'}). اختر الأفضل أولًا وبحد أقصى {limit}، ولا تخترع أرقام من خارج القائمة.")
    rerank_raw = await asyncio.to_thread(_ai_chat_sync, rerank_prompt)
    parsed = _ai_json(rerank_raw) or {}
    picks, reasons = [], {}
    for pk in parsed.get("picks") or []:
        try:
            i = int(pk.get("i"))
        except Exception:
            continue
        if 0 <= i < len(cands) and i not in picks:
            picks.append(i)
            reasons[f"{cands[i]['source_id']}:{cands[i]['message_id']}"] = str(pk.get("reason") or "")[:120]
        if len(picks) >= limit:
            break
    if not picks:
        picks = list(range(min(limit, len(cands))))
    # Store-verified AI names lead; the reranked store picks fill the
    # rest. One work never appears twice.
    merged, _merged_keys = list(named), set(_named_keys)
    for i in picks:
        _key = f"{cands[i]['source_id']}:{cands[i]['message_id']}"
        if _key in _merged_keys:
            continue
        if any(_same_work(cands[i], _w) for _w in merged):
            continue
        _merged_keys.add(_key)
        merged.append(cands[i])
        if len(merged) >= limit:
            break
    return (merged[:limit], {**reasons, **named_reasons}, note)


def _fetch_ai_description_sync(title, year, genres, fields):
    """Generate an Arabic synopsis with an AI API (only when AI_API_KEY is set
    in the fill-in section). Returns '' when the model is unsure or on error,
    so the caller falls back to the composed description instead of inventing."""
    if not AI_API_KEY:
        return ""
    try:
        prompt = (f"اكتب نبذة عربية قصيرة (٤-٦ أسطر) عن الفيلم «{title}»"
                  + (f" إنتاج {year}" if year else "")
                  + (f"، تصنيفه: {'، '.join(genres)}" if genres else "")
                  + (f"، بطولة: {fields['cast']}" if fields.get("cast") else "")
                  + ". اكتب فقط معلومات واثق منها عن قصته، وإذا لم تعرف الفيلم بدقة اكتب حرفيًا: غير معروف بدقة")
        data = _ai_post_sync({"model": AI_MODEL or "gpt-4o-mini",
                              "messages": [{"role": "user", "content": prompt}],
                              "temperature": 0.4}, timeout=25)
        text = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        if "غير معروف بدقة" in text or len(text) < 60:
            return ""
        return text[:1500]
    except Exception as exc:
        print(f"[MOVIE DESC] AI generation failed: {exc!r}")
        return ""

_GENRE_EN = {"رعب": "Horror", "كوميديا": "Comedy", "أكشن": "Action", "دراما": "Drama",
             "جريمة": "Crime", "خيال علمي": "Sci-Fi", "رومانسي": "Romance", "إثارة": "Thriller",
             "مغامرات": "Adventure", "عائلي": "Family", "تاريخي": "History", "حرب": "War",
             "أنمي": "Anime", "غربي": "Western", "سيرة": "Biography"}


async def _build_movie_description_en(title, caption):
    """English description: the post's own English synopsis -> English
    Wikipedia -> AI (when a key is set) -> an honest data-based fallback."""
    fields = _extract_caption_fields(caption)
    cleaned = fields.get("story") or _clean_caption_description(caption, title)
    if cleaned and _arabic_ratio(cleaned) < 0.5 and len(cleaned) > 80:
        return f"🎬 {title}\n\n{cleaned[:1800]}"
    try:
        wiki = await asyncio.to_thread(_fetch_wiki_summary_sync, title)
    except Exception:
        wiki = None
    if wiki and wiki[1] == "en":
        return f"🎬 {title}\n\n{wiki[0][:1800]}"
    if AI_API_KEY:
        year_m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
        genres = [_GENRE_EN.get(g, g) for g in _detect_genres((caption or "") + " " + title)]
        raw = await asyncio.to_thread(
            _ai_chat_sync,
            f"Write a short English synopsis (4-6 lines) of the movie \u00ab{title}\u00bb"
            + (f" ({year_m.group(1)})" if year_m else "")
            + (f", genre: {', '.join(genres)}" if genres else "")
            + ". Only write facts you are confident about; if you do not know this exact movie, reply exactly: UNKNOWN")
        if raw and "UNKNOWN" not in raw[:20] and len(raw) > 60:
            return f"🎬 {title}\n\n{raw[:1800]}"
    parts = [f"🎬 {title}"]
    year_m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
    if year_m:
        parts.append(f"📅 Year: {year_m.group(1)}")
    genres = [_GENRE_EN.get(g, g) for g in _detect_genres((caption or "") + " " + title)]
    if genres:
        parts.append(f"🎭 Genre: {', '.join(genres)}")
    if fields.get("cast"):
        parts.append(f"⭐ Cast: {fields['cast']}")
    if fields.get("director"):
        parts.append(f"🎬 Director: {fields['director']}")
    parts.append("No synopsis is available in the sources for this title yet — the details above come from the indexed post itself.")
    return "\n".join(parts)


async def build_movie_description(title, caption, lang="ar"):
    """Compose the smartest available description for a movie:
    its own indexed synopsis (translated when needed) -> Wikipedia -> fallback."""
    if lang == "en":
        return await _build_movie_description_en(title, caption)
    title = str(title or "").strip()
    key = normalize(title) + "|" + lang
    now = asyncio.get_running_loop().time()
    cached = _desc_cache.get(key)
    if cached and now - cached[0] < 3600:
        return cached[1]
    year_m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
    genres = _detect_genres((caption or "") + " " + title)
    fields = _extract_caption_fields(caption)
    desc, source = "", ""
    cleaned = fields.get("story") or _clean_caption_description(caption, title)
    if cleaned:
        desc, source = cleaned, "نبذة المنشور نفسه بالمخزن"
        if _arabic_ratio(desc) < 0.3:
            ar = await asyncio.to_thread(_translate_to_arabic_sync, desc)
            if ar and _arabic_ratio(ar) >= 0.3:
                desc = ar
            # If translation fails, the post's OWN description still
            # wins (owner's rule: a movie that has a description never
            # gets a replacement from Wikipedia/AI/composition) — it
            # is presented exactly as written in the post.
    if not desc:
        wiki = None
        try:
            wiki = await asyncio.to_thread(_fetch_wiki_summary_sync, title)
        except Exception as exc:
            print(f"[MOVIE DESC] wiki lookup failed for {title!r}: {exc!r}")
        if wiki:
            wtext, lang, _page = wiki
            if lang == "ar":
                desc = wtext
            else:
                ar = await asyncio.to_thread(_translate_to_arabic_sync, wtext)
                desc = ar if ar and _arabic_ratio(ar) >= 0.3 else ""
            if desc:
                source = "ويكيبيديا"
            if not genres:
                genres = _detect_genres(desc)
    if not desc and AI_API_KEY:
        try:
            ai_text = await asyncio.to_thread(_fetch_ai_description_sync, title,
                                              year_m.group(1) if year_m else "", genres, fields)
        except Exception as exc:
            print(f"[MOVIE DESC] AI stage failed for {title!r}: {exc!r}")
            ai_text = ""
        if ai_text:
            desc, source = ai_text, "وصف مولّد بالذكاء الاصطناعي — قد يحتاج مراجعة"
    if not desc:
        desc = _compose_smart_description(title, year_m.group(1) if year_m else "", genres, fields)
        source = "نبذة ذكية مركّبة من بيانات الفلم"
    lines = [f"🎬 {title}"]
    if year_m:
        lines.append(f"📅 سنة الإصدار: {year_m.group(1)}")
    if fields.get("cast"):
        lines.append(f"🎭 بطولة: {fields['cast']}")
    if fields.get("director"):
        lines.append(f"🎞 إخراج: {fields['director']}")
    if fields.get("country"):
        lines.append(f"🌍 {fields['country']}")
    if genres:
        lines.append("🏷 التصنيف: " + "، ".join(genres[:4]))
    lines.append("")
    if desc:
        lines.append("📝 وصف الفلم:")
        lines.append(desc[:1500])
        lines.append("")
        lines.append(f"(المصدر: {source})")
    else:
        lines.append("📝 ما توفر وصف مكتوب لهذا الفلم — لا بمنشوره بالمخزن ولا بالمصادر الخارجية حاليًا.")
        lines.append("إذا تعرف نبذة عنه، اطلبه من الإدارة واكتبها لهم بالطلب.")
    text = "\n".join(lines)
    _desc_cache[key] = (now, text)
    return text

async def send_movie_description(chat_id, title, caption, context, source_id=None, message_id=None, lang="ar"):
    _CUR_LANG.set(lang)
    try:
        text = await build_movie_description(title, caption, lang=lang)
    except Exception as exc:
        print(f"[MOVIE DESC ERROR] {exc!r}")
        text = tr(chat_id, "desc_error", title=title)
    _desc_kwargs = {"disable_web_page_preview": True, "reply_markup": user_menu_kb(chat_id)}
    if is_adult_work(title, caption):
        text = "🔞 للكبار فقط (+18)\n\n" + text
        if EMOJI_ADULT_ID:
            try:
                _desc_kwargs["entities"] = [MessageEntity(type="custom_emoji", offset=0, length=2,
                                                          custom_emoji_id=str(EMOJI_ADULT_ID))]
            except Exception:
                pass
    await context.bot.send_message(chat_id, text[:4000], **_desc_kwargs)
    # When the description had to be composed (little real data), also offer
    # similar well-documented movies from the same storage.
    if "مركّبة من بيانات الفلم" in text:
        try:
            genres = _detect_genres((caption or "") + " " + title)
            if genres:
                excl = {f"{source_id}:{message_id}"} if source_id else frozenset()
                recs = [r for r in smart_recommend(genres[0], limit=3, exclude=excl)
                        if normalize(r["title"]) != normalize(title)]
                if recs:
                    kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"🎬 {r['title'][:42]}", callback_data=f"open:{r['source_id']}:{r['message_id']}")] for r in recs])
                    await context.bot.send_message(
                        chat_id,
                        tr(chat_id, "similar_head"),
                        reply_markup=kb)
        except Exception as exc:
            print(f"[MOVIE DESC SIMILAR] {exc!r}")

def _fetch_tv_info_sync(title):
    """Fetch show details from TVmaze. A close title match is required."""
    query = urllib.parse.urlencode({"q": title})
    req = urllib.request.Request(
        f"https://api.tvmaze.com/search/shows?{query}",
        headers={"User-Agent": "MovieIndexerV3/1.1"},
    )
    with urllib.request.urlopen(req, timeout=5) as response:
        matches = json.loads(response.read().decode("utf-8"))
    if not matches:
        return None
    wanted = normalize(title)
    best = None
    best_score = 0.0
    for item in matches[:8]:
        show = item.get("show") or {}
        name = normalize(show.get("name") or "")
        score = SequenceMatcher(None, wanted, name).ratio()
        if wanted == name:
            score = 1.0
        elif wanted and (wanted in name or name in wanted):
            score = max(score, 0.82)
        if score > best_score:
            best, best_score = show, score
    if not best or best_score < 0.62:
        return None
    show_id = best.get("id")
    if not show_id:
        return None
    episodes = []
    try:
        episodes_req = urllib.request.Request(
            f"https://api.tvmaze.com/shows/{int(show_id)}/episodes",
            headers={"User-Agent": "MovieIndexerV3/1.1"},
        )
        with urllib.request.urlopen(episodes_req, timeout=5) as response:
            episodes = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        print(f"[TV INFO] Episode count unavailable for {title!r}: {exc!r}")
    summary = re.sub(r"<[^>]+>", " ", html.unescape(best.get("summary") or ""))
    summary = re.sub(r"\s+", " ", summary).strip()
    seasons = {ep.get("season") for ep in episodes if ep.get("season") is not None}
    premiered = best.get("premiered") or ""
    return {
        "name": best.get("name") or title,
        "episodes": len(episodes),
        "seasons": len(seasons),
        "status": best.get("status") or "غير معروف",
        "year": premiered[:4],
        "genres": (best.get("genres") or [])[:5],
        "summary_en": summary[:1800],
        "score": best_score,
        "image": ((best.get("image") or {}).get("original") or (best.get("image") or {}).get("medium") or ""),
    }

async def send_content_info(chat_id, title, caption, context, is_series=False):
    """Send content metadata. Movies never show a synopsis/description; series may show bilingual details."""
    title = str(title or "").strip()
    caption = re.sub(r"\s+", " ", str(caption or "")).strip()
    key = normalize(title)
    if not key:
        return

    # Movie flow: deliberately show only the title and basic movie information.
    # Do not use TVmaze (a TV-series database) or display/translate indexed captions.
    if not is_series:
        year_match = re.search(r"\b(19\d{2}|20\d{2}|21\d{2})\b", title)
        lines = [f"🎬 معلومات الفيلم: {title}"]
        if year_match:
            lines.append(f"📅 سنة الإصدار: {year_match.group(1)}")
        await context.bot.send_message(chat_id, "\n".join(lines), disable_web_page_preview=True)
        return

    info = None
    now = asyncio.get_running_loop().time()
    cached = _tv_info_cache.get(key)
    if cached and now - cached[0] < 3600:
        info = cached[1]
    else:
        try:
            info = await asyncio.to_thread(_fetch_tv_info_sync, title)
        except Exception as exc:
            print(f"[TV INFO] Could not retrieve metadata for {title!r}: {exc!r}")
        _tv_info_cache[key] = (now, info)

    if info and info.get("score", 0) >= 0.62:
        name = info.get("name") or title
        lines = [f"📺 معلومات المسلسل: {name}"]
        lines.append(f"🎞️ عدد الحلقات: {info['episodes']}" if info.get("episodes") else "🎞️ عدد الحلقات: غير متوفر حاليًا")
        lines.append(f"📚 عدد المواسم: {info['seasons']}" if info.get("seasons") else "📚 عدد المواسم: غير متوفر حاليًا")
        lines.append(f"📡 الحالة: {info['status']}")
        if info.get("year"):
            lines.append(f"📅 سنة البداية: {info['year']}")
        if info.get("genres"):
            lines.append("🏷️ التصنيف: " + "، ".join(info["genres"]))
        summary_en = info.get("summary_en") or _rebrand_caption(caption, await _bot_username(context), CHANNEL_LINK)
        summary_ar = await asyncio.to_thread(_translate_to_arabic_sync, summary_en) if summary_en else ""
        if summary_ar:
            lines.extend(["", "📝 النبذة بالعربي:", summary_ar])
        if summary_en:
            lines.extend(["", "📝 English overview:", summary_en])
        await context.bot.send_message(chat_id, "\n".join(lines), disable_web_page_preview=True)
        return

    # Fallback when metadata lookup fails: use the right content type and preserve
    # the indexed description. Never label a known series as a film.
    year_match = re.search(r"\b(19\d{2}|20\d{2}|21\d{2})\b", title)
    if is_series:
        lines = [f"📺 معلومات المسلسل: {title}"]
        if year_match:
            lines.append(f"📅 سنة البداية: {year_match.group(1)}")
    else:
        lines = [f"🎬 معلومات الفيلم: {title}"]
        if year_match:
            lines.append(f"📅 سنة الإصدار: {year_match.group(1)}")
    description = _rebrand_caption(caption, await _bot_username(context), CHANNEL_LINK)
    # Movie descriptions are intentionally hidden; series keep their bilingual
    # synopsis behavior. Do not translate or repeat film captions here.
    if is_series and description and normalize(description) != normalize(title):
        arabic = await asyncio.to_thread(_translate_to_arabic_sync, description)
        if arabic:
            lines.extend(["", "📝 النبذة بالعربي:", arabic])
        lines.extend(["", "📝 English overview:", description[:1800]])
    await context.bot.send_message(chat_id, "\n".join(lines), disable_web_page_preview=True)

async def send_smart_series_info(chat_id, title, context, caption=""):
    # Backward-compatible wrapper for the existing series flow.
    await send_content_info(chat_id, title, caption, context, is_series=True)

_QUALITY_ORDER = ["4K", "1440p", "1080p", "720p", "576p", "480p", "360p", "240p", "BluRay", "WEB", "HD", "CAM", "SD"]
_QUALITY_PATTERNS = [
    (r"(?<!\d)2160p?(?!\d)|\b4k\b|uhd|ultra[- ]?hd", "4K"),
    (r"(?<!\d)1440p?(?!\d)|qhd", "1440p"),
    (r"(?<!\d)1080p?(?!\d)|full[- ]?hd|\bfhd\b", "1080p"),
    (r"(?<!\d)720p?(?!\d)", "720p"),
    (r"(?<!\d)576p?(?!\d)", "576p"),
    (r"(?<!\d)480p?(?!\d)", "480p"),
    (r"(?<!\d)360p?(?!\d)", "360p"),
    (r"(?<!\d)240p?(?!\d)", "240p"),
    (r"bluray|blu[- ]?ray|bdrip|brrip|بلوراي", "BluRay"),
    (r"web[- .]?dl|webrip", "WEB"),
    (r"hdrip|hdtv|\bhd\b", "HD"),
    (r"\bcam\b|hdcam|hdts", "CAM"),
]


def _scan_quality(blob):
    # Arabic-Indic digits («١٠٨٠») and glued forms («HD1080»,
    # «1920x1080») are real written quality too (2026-12-21).
    blob = _digits_to_latin((blob or "").lower())
    for pat, label in _QUALITY_PATTERNS:
        if re.search(pat, blob):
            return label
    return None


def detect_quality(*texts):
    """Quality of THIS copy. The title is scanned alone first: captions
    routinely MENTION other qualities («متوفر أيضًا بـ1080p»), and with
    a combined scan the highest mentioned quality won — mislabeling the
    copy and collapsing distinct copies into one picker bucket. The
    caption fallback prefers an explicit «الجودة: X» line."""
    if not texts:
        return None
    hit = _scan_quality(texts[0])
    if hit:
        return hit
    for extra in texts[1:]:
        for line in str(extra or "").splitlines():
            low = line.lower()
            if any(w in line for w in ("جودة", "جوده", "دقة", "دقه")) or "quality" in low:
                hit = _scan_quality(line)
                if hit:
                    return hit
    for extra in texts[1:]:
        hit = _scan_quality(extra)
        if hit:
            return hit
    return None


_GROUP_STRIP = re.compile(
    r"\b(?:\d{3,4}\s*[x×]\s*\d{3,4}"
    r"|(?:3840|2560|1920|1680|1600|1440|1366|1280|1024|960|854|640)\s+(?:2160|1440|1080|900|768|720|576|540|480|420|360)"
    r"|full\s*hd|ultra\s*hd|dolby\s*vision|directors?\s*cut"
    r"|(?:2160|1440|1080|720|576|480|360|240)p(?:24|25|30|48|50|60|120)"
    r"|\d+(?:\.\d+)?\s*(?:gb|mb|tb)|\d+\s+\d+(?:gb|mb)|\d+\s*(?:min|mins|minutes)"
    r"|(?:fhd|uhd|hd|sd)(?:2160|1440|1080|720|576|480|360|240)p?"
    r"|(?:2160|1440|1080|720|576|480|360|240)p?(?:fhd|uhd|hd)"
    r"|2160p|1440p|1080p|720p|576p|480p|360p|240p|2160|1440|1080|720|576|480|360|240"
    r"|4k|uhd|fhd|hd|sd|bluray|blu[- ]?ray|bdrip|brrip|web[- .]?dl|webrip|web|hdrip|dvdrip|hdtv"
    r"|hdcam|hdts|cam|ts|dvdscr|remux|quality|resolution|ultra|qhd"
    r"|eng|sub|subs|dub|av1|vp9|theatrical|complete|imdb|tmdb"
    r"|yify|yts|rarbg|eztv|fgt|psa|mx|mp4|mkv|avi|mov|wmv|flv|webm|m4v"
    r"|amzn|amazon|hulu|dsnp|netflix|hbo|imax|edition|uncut|3d"
    r"|x264|x265|h264|h265|hevc|xvid|divx|aac|ac3|dts|mp3|10bit|8bit|hdr10\+?|hdr"
    r"|dolby|atmos|truehd|extended|unrated|remastered|proper|repack|internal|limited"
    r"|arabic|english|hindi|french|turkish|korean|spanish|italian|german|russian|dual|multi|dubbed|subbed"
    r"|الجودة|الجوده|جودة|جوده|بجودة|بجوده|الدقة|الدقه|دقة|دقه|بدقة|بدقه"
    r"|عالية|عاليه|العالية|العاليه|منخفضة|منخفضه|الترجمة|الترجمه|ترجمة|ترجمه"
    r"|مترجم|مترجمة|مترجمه|مدبلج|مدبلجة|مدبلجه|مدمجة|مدمجه|صوتية|صوتيه"
    r"|فيلم|الفيلم|الفلم|افلام|أفلام|حصري|حصريا|حصريًا|نسخة|نسخه"
    r"|ممتازة|ممتازه|فائقة|فائقه|فايقة|فايقه|واضحة|واضحه|نقية|نقيه|البلوراي|المترجم|المدبلج|الحصري"
    r"|للعربية|للعربيه|بالعربية|بالعربيه|عربية|عربيه|دبلجة|دبلجه|بدون|حذف"
    r"|مباشرة|مباشره|مباشر|رابط|دقيقة|دقيقه|دقائق"
    r"|كامل|كاملة|كامله|مشاهدة|مشاهده|تحميل|اونلاين|أونلاين|بلوراي|المخرج|عربي|عربى|انجليزي|انكليزي|هندي|تركي|فرنسي|كوري)\b")


_NUMBER_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7",
    "viii": "8", "ix": "9", "xi": "11", "xii": "12",
    "الاول": "1", "الأول": "1", "الثاني": "2", "الثالث": "3",
    "الرابع": "4", "الخامس": "5", "السادس": "6", "السابع": "7",
    "الثامن": "8", "التاسع": "9", "العاشر": "10",
}


def _fold_number_words(value):
    return " ".join(_NUMBER_WORDS.get(t, t) for t in str(value or "").split())


def _movie_group_key(title):
    """Group key for 'the same movie' across sources: the normalized
    title with every release tag stripped (resolutions, codecs, sources,
    Arabic release words) and the year dropped when a real title
    remains. Sequel/part markers and bare sequel numbers are KEPT, so
    different parts never merge."""
    # A bracketed release-group tag («[YTS.MX]») is not part of the name.
    _raw = re.sub(r"\[[^\]]*\.[^\]]*\]", " ", str(title or ""))
    value = _digits_to_latin(normalize(_raw))
    value = re.sub(r"[._\-]+", " ", value)
    value = re.sub(r"\bimdb\s+\d+(?:\s+\d+)?\b", " ", value)
    value = _GROUP_STRIP.sub(" ", value)
    value = _fold_number_words(value)
    without_year = re.sub(r"\b(?:19|20|21)\d{2}\b", " ", value)
    if re.search(r"[a-z\u0600-\u06ff]", without_year):
        value = without_year
    value = re.sub(r"\s+", " ", value).strip()
    return value or _title_match_key(title or "")

_movie_group_key = lru_cache(maxsize=8192)(_movie_group_key)


_SEQUEL_TOKENS = {"part", "parts", "chapter", "season", "ii", "iii", "iv",
                  "جزء", "الجزء", "بارت", "موسم", "فصل"}


def _group_keys_match(k1, k2):
    """Same-movie test for quality grouping: exact keys, or keys that
    differ by exactly ONE harmless token (a release-group suffix, an
    article…). Differing by a number or a part/season marker means a
    different work and never matches."""
    if k1 == k2:
        return True
    # A leading number/time in the name («3:10 to Yuma», «12 Monkeys»)
    # is part of the title, but storage posts often drop it («to
    # Yuma»): extra LEADING numeric tokens still mean the same work.
    # A trailing number is a sequel («It 2») and never forgives.
    _t1, _t2 = k1.split(), k2.split()
    if _t1 and _t2 and len(_t1) != len(_t2):
        _long, _short = (_t1, _t2) if len(_t1) > len(_t2) else (_t2, _t1)
        _extra = _long[:len(_long) - len(_short)]
        if _long[len(_extra):] == _short and all(t.isdigit() for t in _extra):
            return True
    _diff_all = set(k1.split()).symmetric_difference(k2.split())
    if _diff_all and _diff_all <= {"the", "a", "an"}:
        return True
    if len(k1.split()) < 2 or len(k2.split()) < 2:
        # A one-token title («Heat») forgives nothing: any extra word
        # is a different movie («City Heat»), not a release suffix.
        return False
    diff = set(k1.split()).symmetric_difference(k2.split())
    if len(diff) != 1:
        return False
    tok = next(iter(diff))
    return not (tok.isdigit() or tok in _SEQUEL_TOKENS)


def _meta_quality(w, h):
    """A copy's REAL quality from its own video dimensions — the file
    knows its resolution even when the post never writes it (the
    standing «بدون دقة مذكورة» complaint: the quality was knowable
    all along, just never read). Landscape tiers take the better of
    the height tier and the width tier, so scope-cropped encodes
    (1920x800) still read as their true 1080p; portrait files tier by
    width, which is their «p» number."""
    try:
        w = int(w or 0); h = int(h or 0)
    except Exception:
        return None
    if w <= 0 or h <= 0:
        return None
    def _tier_h(x):
        if x >= 2000: return "4K"
        if x >= 1300: return "1440p"
        if x >= 950: return "1080p"
        if x >= 650: return "720p"
        if x >= 500: return "576p"
        if x >= 400: return "480p"
        if x >= 300: return "360p"
        if x >= 200: return "240p"
        return None
    if h >= w:
        return _tier_h(w)
    by_h = _tier_h(h)
    by_w = None
    if w >= 3600: by_w = "4K"
    elif w >= 2400: by_w = "1440p"
    elif w >= 1700: by_w = "1080p"
    elif w >= 1100: by_w = "720p"
    elif w >= 750: by_w = "480p"
    elif w >= 550: by_w = "360p"
    cands = [t for t in (by_h, by_w) if t]
    if not cands:
        return None
    return min(cands, key=lambda t: _QUALITY_ORDER.index(t) if t in _QUALITY_ORDER else 99)


def _copy_quality(row):
    """One derivation everywhere a copy's quality is named, grouped
    or recorded: as written in the post first (the written name is
    always the truth), else the file's real resolution from its
    stored dimensions, else None."""
    q = detect_quality(row["title"], row["caption"] or "")
    if q:
        return q
    # Dimensions written in the post itself («نسخة 1920x1080») are the
    # file's stated resolution — read them before the stored dimensions.
    try:
        _dm = re.search(r"(\d{3,4})\s*[x×✕]\s*(\d{3,4})",
                        f"{row['title']} {row['caption'] or ''}")
        if _dm:
            _dq = _meta_quality(int(_dm.group(1)), int(_dm.group(2)))
            if _dq:
                return _dq
    except Exception:
        pass
    try:
        return _meta_quality(row["video_width"], row["video_height"])
    except Exception:
        return None


_CAPTION_SIZE_RE = re.compile(
    r"(?:الحجم|حجم\s*الملف|size)\s*[:：]?\s*(\d+(?:[.,]\d+)?)\s*"
    r"(TB|GB|MB|KB|غيغا|جيجا|ميغا|ميجا|غ\.ب|م\.ب)", re.IGNORECASE)


def _caption_file_size(caption):
    """The size a post STATES in its own description («💾 الحجم: 930 MB») —
    knowledge written in the post, used when the index row itself carries
    no file size (the owner's rule: the bot reads the description)."""
    if not caption:
        return 0
    m = _CAPTION_SIZE_RE.search(str(caption))
    if not m:
        return 0
    try:
        value = float(m.group(1).replace(",", "."))
    except Exception:
        return 0
    unit = m.group(2).lower()
    if unit == "tb":
        mult = 1024 ** 4
    elif unit in ("gb", "غيغا", "جيجا", "غ.ب"):
        mult = 1024 ** 3
    elif unit in ("mb", "ميغا", "ميجا", "م.ب"):
        mult = 1024 ** 2
    else:
        mult = 1024
    return int(value * mult)


def _row_file_size(row):
    """A copy's file size: the indexed value, else the size its own
    description states."""
    try:
        size = int(row["file_size"] or 0)
    except Exception:
        size = 0
    if size > 0:
        return size
    try:
        return _caption_file_size(row["caption"] or "")
    except Exception:
        return 0


def _estimated_quality_label(file_size=0, duration=0):
    """The owner's display rule for a copy whose quality is written
    nowhere: estimate it from the file itself — a big file reads
    «دقة زينة», a small one «دقة متوسطة» (bitrate when the duration
    is known, raw size otherwise). No size on record keeps the
    honest «بدون دقة مذكورة». Since v98 the label also names the
    copy's shared picker bucket (see _estimate_key)."""
    try: size = int(file_size or 0)
    except Exception: size = 0
    if size <= 0:
        return "بدون دقة مذكورة"
    try: dur = int(duration or 0)
    except Exception: dur = 0
    if dur > 0:
        mbps = size * 8 / dur / 1_000_000
        return "دقة زينة" if mbps >= 2.5 else "دقة متوسطة"
    return "دقة زينة" if size >= 900 * 1024 * 1024 else "دقة متوسطة"


def _estimate_key(row):
    """Grouping key for a copy whose quality is written nowhere: all
    such copies of a film share ONE picker entry per size estimate —
    the owner's choice (v98): one «دقة متوسطة» button instead of one
    button per post. The entry's copy is the bucket's largest file."""
    return "EST:" + _estimated_quality_label(_row_file_size(row), row["duration"])


def _quality_label(q, row=None):
    """Display name for a quality key. An undetected copy (POST:… key,
    or the episodes' UNKNOWN bucket) shows its size-based estimate
    when the row carries a file size, else «بدون دقة مذكورة»."""
    qs = str(q)
    if qs.startswith("EST:"):
        return qs[4:]
    if qs.startswith("POST:") or qs == "UNKNOWN":
        if row is not None:
            try:
                _mq = _meta_quality(row["video_width"], row["video_height"])
                if _mq:
                    return _mq
            except Exception:
                pass
            try:
                return _estimated_quality_label(_row_file_size(row), row["duration"])
            except Exception:
                pass
        return "بدون دقة مذكورة"
    return qs


def _movie_quality_delivered(user_id, group_key, quality, post=None):
    """True when this user already received this movie in this quality
    (from any post of it — duplicates in the storage count once).
    Rows the v48 backfill wrote for undetected copies carry the
    legacy quality 'SD'; such a row counts for every undetected
    copy of the movie (which one is unknowable — never risk a
    repeat of the same name at the same unknown quality)."""
    if not user_id or not group_key:
        return False
    quals = {r[0] for r in db.execute(
        "SELECT quality FROM delivered_movie_qualities WHERE user_id=? AND group_key=?",
        (user_id, group_key)).fetchall()}
    if quality in quals:
        return True
    if post and f"POST:{post[0]}:{post[1]}" in quals:
        # This very post was delivered before, back when its quality
        # could not be named — it still counts as delivered now that
        # the copy carries its real quality.
        return True
    return (str(quality).startswith("POST:") or str(quality).startswith("EST:")) and "SD" in quals


def _record_movie_quality(user_id, source_id, message_id, title, caption):
    """Record a delivered movie quality at the send choke point.
    Episodes are skipped: they keep their own (episode, quality)
    tracking in delivered_episodes."""
    if not user_id:
        return
    try:
        if parse_episode(title, caption or ""):
            return
        _mrow = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
        _mq2 = _copy_quality(_mrow) if _mrow else detect_quality(title, caption)
        db.execute("INSERT OR IGNORE INTO delivered_movie_qualities(user_id,group_key,quality,sent_at) VALUES(?,?,?,?)",
                   (user_id, _movie_group_key(title), _mq2 or (_estimate_key(_mrow) if _mrow else f"POST:{source_id}:{message_id}"),
                    datetime.now(timezone.utc).isoformat()))
        db.commit()
    except Exception:
        pass


def _rows_title_all_tokens(key, limit=2000):
    """Rows whose stored title contains EVERY token of a group key —
    the precise fallback when the capped OR candidate pool missed the
    film copy behind a poster (big store, common title word)."""
    tokens = [t for t in _word_tokens(key) if t]
    if not tokens:
        return []
    cond = " AND ".join("m.normalized_title LIKE ? ESCAPE '\\'" for _ in tokens)
    params = []
    for t in tokens:
        esc = t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{esc}%")
    try:
        return db.execute(
            f"""SELECT m.*,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id
                WHERE s.active=1 AND {cond} ORDER BY m.message_id DESC LIMIT ?""",
            (*params, limit)).fetchall()
    except Exception as exc:
        print(f"[TITLE AND SEARCH] {exc!r}")
        return []


def quality_copies(source_id, message_id):
    """All indexed copies of the same movie (same group key), one per
    quality, best quality first. Empty when this post is an episode."""
    row = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
    if not row or parse_episode(row["title"], row["caption"] or ""):
        return []
    key = _movie_group_key(row["title"])
    rowids = _candidate_rowids(_word_tokens(key), title_only=False)
    rows = _rows_by_rowids(rowids) if rowids else [row]
    if all(r["message_id"] != message_id or r["source_id"] != source_id for r in rows):
        rows = list(rows) + [row]
    by_q = {}
    _est = {}
    _seen_rows = set()
    def _collect(_rows):
        for r in _rows:
            _rk = (r["source_id"], r["message_id"])
            if _rk in _seen_rows:
                continue
            _seen_rows.add(_rk)
            _collect_one(r)
    def _collect_one(r):
        if not _group_keys_match(_movie_group_key(r["title"]), key):
            return
        if parse_episode(r["title"], r["caption"] or ""):
            return
        if r["media_type"] == "photo":
            # A poster photo post is not a copy of the film — listing it
            # as one («بدون دقة مذكورة») sent the poster alone. Posters
            # ride along with the film at delivery time instead.
            return
        q = _copy_quality(r)
        if q:
            if q not in by_q:
                by_q[q] = r
        else:
            # No quality is written anywhere for this copy. It is NOT
            # «SD» — dressing it up as SD was the old error. Since v98
            # (owner's choice) undetected copies share one entry per
            # size estimate instead of one button per post; the
            # bucket's representative is its largest file.
            _ek = _estimate_key(r)
            if _ek not in _est or _row_file_size(r) > _row_file_size(_est[_ek]):
                _est[_ek] = r
    _collect(rows)
    if not by_q and not _est:
        _collect(_rows_title_all_tokens(key))
    _EST_ORDER = {"EST:دقة زينة": 0, "EST:دقة متوسطة": 1, "EST:بدون دقة مذكورة": 2}
    unknown = sorted(_est.items(), key=lambda kv: _EST_ORDER.get(kv[0], 3))
    return sorted(by_q.items(), key=lambda kv: _QUALITY_ORDER.index(kv[0]) if kv[0] in _QUALITY_ORDER else 99) + unknown



async def _backfill_group_meta(source_id, message_id):
    """Posts indexed before file sizes were stored carry no size, so
    their quality estimate could only say «بدون دقة مذكورة». When such
    a film — or a series episode — is opened, fetch its copies' sizes
    once through the reader, store them, and the estimate («دقة زينة» /
    «دقة متوسطة») appears — no manual source re-index needed.
    Best-effort: any failure keeps the old honest label.
    (v72: episodes were excluded outright in v71, so an episode with
    no written quality could never get an estimate — this closes it.)"""
    try:
        anchor = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
        if not anchor:
            return
        _ep = parse_episode(anchor["title"], anchor["caption"] or "")
        if _ep:
            # Episode anchor: backfill the copies of this same
            # season/episode (the rows pick_episode shows), not films.
            todo_rows = [e for e in find_series_episodes(source_id, message_id)
                         if e["season"] == _ep["season"] and e["episode"] == _ep["episode"]
                         and (not (e.get("file_size") or 0) or not (e.get("video_height") or 0))][:6]
        else:
            key = _movie_group_key(anchor["title"])
            rowids = _candidate_rowids(_word_tokens(key), title_only=False)
            rows = _rows_by_rowids(rowids) if rowids else [anchor]
            todo_rows = [r for r in rows
                         if _group_keys_match(_movie_group_key(r["title"]), key)
                         and r["media_type"] != "photo"
                         and not parse_episode(r["title"], r["caption"] or "")
                         and (not (r["file_size"] or 0) or not (r["video_height"] or 0))][:6]
        if not todo_rows:
            return
        entities = {}
        for r in todo_rows:
            try:
                if r["source_id"] not in entities:
                    src = source_by_id(r["source_id"])
                    entities[r["source_id"]] = await entity_for_source(src) if src else None
                entity = entities[r["source_id"]]
                if entity is None:
                    continue
                msg = await reader.get_messages(entity, ids=int(r["message_id"]))
                if isinstance(msg, (list, tuple)):
                    msg = msg[0] if msg else None
                if not msg:
                    continue
                try: fsize = int(msg.file.size) if msg.file and msg.file.size else 0
                except Exception: fsize = 0
                fdur = 0
                try:
                    for _a in (msg.document.attributes if getattr(msg, "document", None) else []):
                        if hasattr(_a, "duration"):
                            fdur = int(_a.duration or 0)
                            break
                except Exception:
                    fdur = 0
                vw = vh = 0
                try:
                    for _a in (msg.document.attributes if getattr(msg, "document", None) else []):
                        if isinstance(_a, DocumentAttributeVideo):
                            vw, vh = int(_a.w or 0), int(_a.h or 0)
                            break
                except Exception:
                    vw = vh = 0
                if fsize or vw:
                    db.execute("UPDATE messages SET file_size=?, duration=?, video_width=?, video_height=? WHERE source_id=? AND message_id=?",
                               (fsize or int(r["file_size"] or 0), fdur or int(r["duration"] or 0), vw, vh, r["source_id"], r["message_id"]))
            except Exception as exc:
                print(f"[META BACKFILL] {exc!r}")
        db.commit()
    except Exception as exc:
        print(f"[META BACKFILL] {exc!r}")

async def deliver_movie(chat_id, source_id, message_id, context, user_id=None, direct=False):
    """Quality gate: if the movie exists in several qualities, let the
    user pick; with a single copy, send it straight away. A quality
    this user already received (same movie + same quality, even from
    a duplicate storage post) is marked «(وصلتك)», the automatic
    paths never re-send it, and a single-copy open of it shows a
    notice with an explicit resend button instead of silently
    sending the same thing twice."""
    await _backfill_group_meta(source_id, message_id)
    copies = quality_copies(source_id, message_id) if user_id else []
    if len(copies) > 1:
        _bf_seen = set()
        for _q0, _r0 in copies:
            _bk = (_r0["source_id"], _r0["message_id"])
            if _bk in _bf_seen or len(_bf_seen) >= 10:
                continue
            _bf_seen.add(_bk)
            await _backfill_group_meta(_r0["source_id"], _r0["message_id"])
        copies = quality_copies(source_id, message_id) or copies
    if direct and copies and user_id:
        # The user named this film exactly: send it at once — best
        # quality first — with no suggestion list and no quality
        # picker in between, even when several qualities exist
        # (owner's order 2026-12-11: «يدزه مباشر بدون اقتراحات حتى
        # لو أكثر من دقة»). A quality this user already received is
        # never re-sent («نفس دقة ما تندز مرتين»): the next quality
        # goes instead, and when every quality was already delivered
        # the picker below shows them marked «(وصلتك)».
        _dkey = _movie_group_key(copies[0][1]["title"])
        for _dq, _dr in copies:
            if _movie_quality_delivered(user_id, _dkey, _dq, (_dr["source_id"], _dr["message_id"])):
                continue
            if len(copies) > 1:
                context.user_data["more_qualities_ref"] = (source_id, message_id)
            return await send_original(chat_id, _dr["source_id"], _dr["message_id"], context, user_id)
    if len(copies) > 1:
        title = copies[0][1]["title"]
        key = _movie_group_key(title)
        buttons = []
        _unknown_total = sum(1 for q, _r in copies if str(q).startswith("POST:"))
        _unknown_seen = 0
        for q, r in copies:
            label = f"🎞 {_quality_label(q, r)}"
            if str(q).startswith("POST:"):
                _unknown_seen += 1
                if _unknown_total > 1:
                    label += f" ({_unknown_seen})"
            if _movie_quality_delivered(user_id, key, q, (r["source_id"], r["message_id"])):
                label += " (وصلتك)"
            buttons.append([InlineKeyboardButton(label, callback_data=f"quality:{r['source_id']}:{r['message_id']}")])
        buttons.append([InlineKeyboardButton("📦 إرسال كل الدقات", callback_data=f"quality_all:{source_id}:{message_id}")])
        _sb = _share_button(await _bot_username(context), source_id, message_id, title)
        if _sb: buttons.append([_sb])
        buttons.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
        await context.bot.send_message(chat_id, tr(user_id, "choose_quality", title=_display_title(title)[:60]),
                                       reply_markup=InlineKeyboardMarkup(buttons))
        return True
    if len(copies) == 1 and user_id:
        q0, r0 = copies[0]
        if _movie_quality_delivered(user_id, _movie_group_key(r0["title"]), q0, (r0["source_id"], r0["message_id"])):
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("📩 أرسلها مرة ثانية", callback_data=f"quality:{r0['source_id']}:{r0['message_id']}")],
                [InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")]])
            _qtxt = _quality_label(q0, r0) if str(q0).startswith(("POST:", "EST:")) else f"بدقة {q0}"
            await context.bot.send_message(
                chat_id,
                f"هاي النسخة ({_qtxt}) من «{r0['title'][:60]}» وصلتك من قبل — البوت ما يرسل نفس الاسم ونفس الدقة مرتين.",
                reply_markup=kb)
            return True
    return await send_original(chat_id, source_id, message_id, context, user_id)


def _poster_ref_for(source_id, message_id):
    """(source_id, message_id) of the poster photo belonging to this
    work, or None: the linked partner or album sibling first, then the
    nearest same-title photo post in the same source."""
    ref = _announce_poster_ref(source_id, message_id)
    if ref:
        return ref
    row = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
    if not row:
        return None
    key = _movie_group_key(row["title"])
    if not key:
        return None
    rowids = _candidate_rowids(_word_tokens(key), title_only=True)
    best = None
    _pool_rows = _rows_by_rowids(rowids) if rowids else []
    for r in list(_pool_rows) + _rows_title_all_tokens(key):
        if r["source_id"] != source_id or r["media_type"] != "photo":
            continue
        if not _group_keys_match(_movie_group_key(r["title"]), key):
            continue
        dist = abs(int(r["message_id"]) - int(message_id))
        if best is None or dist < best[0]:
            best = (dist, int(r["message_id"]))
    return (source_id, best[1]) if best else None


async def _copy_album(chat_id, source_id, ids, context, signature=False):
    """Copy several posts of one work as a single album (poster + film
    grouped, exactly like in the source channel) via copyMessages.
    copyMessages cannot override captions, so the branding cleanup is
    applied afterwards with editMessageCaption on whichever copied
    message carries a changed caption. Returns False when the album
    copy is impossible — the caller then copies one by one as before."""
    src = source_by_id(source_id)
    if not src:
        return False
    bot = context.bot
    refs = [src["bot_chat_id"]]
    username = (src["username"] or "").strip()
    if username:
        refs.append(f"@{username}")
    new_ids = None
    for ref in refs:
        try:
            res = await bot.copy_messages(chat_id=chat_id, from_chat_id=ref, message_ids=list(ids))
            new_ids = [getattr(m, "message_id", None) for m in (res or [])]
            break
        except Exception as exc:
            print(f"[COPY ALBUM] ref={ref} ids={ids}: {exc!r}")
    if not new_ids or len(new_ids) != len(ids):
        return False
    _uname = getattr(bot, "username", "") or ""
    _sig_block = _signature_block(_uname) if signature else ""
    _sig_applied = False
    for old_id, new_id in zip(ids, new_ids):
        if not new_id:
            continue
        try:
            r = db.execute("SELECT title, caption, has_media FROM messages WHERE source_id=? AND message_id=?",
                           (source_id, old_id)).fetchone()
            if not r or not r["has_media"]:
                continue
            _raw = (r["caption"] or "").strip()
            if signature and _raw and not _sig_applied:
                # The first captioned post of the album carries the
                # signature for the whole set.
                final = _signed_caption(r["caption"] or "", r["title"] or "", _uname)
                if _sig_block and _sig_block in final:
                    _sig_applied = True
            elif _raw:
                final = _rebrand_caption(r["caption"] or "", _uname, CHANNEL_LINK)
            else:
                final = ""
            if final and final != _raw and len(final) <= 1024:
                await bot.edit_message_caption(chat_id=chat_id, message_id=new_id, caption=final)
            elif signature and _raw and _sig_block and _sig_block.split("\n")[0] in _raw:
                _sig_applied = True
        except Exception as exc:
            print(f"[COPY ALBUM] caption edit for {old_id} failed: {exc!r}")
    if signature and not _sig_applied:
        # No post in the album carried a caption to sign: put the
        # rights block on the film post itself.
        try:
            _pairs = dict(zip(ids, new_ids))
            for old_id in ids:
                r = db.execute("SELECT title, media_type FROM messages WHERE source_id=? AND message_id=?",
                               (source_id, old_id)).fetchone()
                if r and r["media_type"] in ("video", "document") and _pairs.get(old_id):
                    _cap = _signed_caption("", r["title"] or "", _uname)
                    if _cap:
                        await bot.edit_message_caption(chat_id=chat_id, message_id=_pairs[old_id], caption=_cap)
                    break
        except Exception as exc:
            print(f"[COPY ALBUM] signature placement failed: {exc!r}")
    return True


async def send_original(chat_id, source_id, message_id, context, user_id=None):
    src=source_by_id(source_id)
    if not src:
        await context.bot.send_message(chat_id, "المصدر غير موجود."); return
    row=db.execute("SELECT grouped_id,title,caption,media_type FROM messages WHERE source_id=? AND message_id=?",(source_id,message_id)).fetchone()
    if not row:
        await context.bot.send_message(chat_id, "المنشور غير موجود في قاعدة البيانات."); return
    if row["media_type"] == "photo" and not parse_episode(row["title"], row["caption"] or ""):
        # A poster post is never the delivery: opening one sent the
        # poster alone and the film never arrived (owner's report
        # 2026-12-11: «يدز بس بوستر وفلم ما يدزه»). Redirect to the
        # film's best copy — the poster rides along as its album
        # partner. A work with no film copy in the store keeps the
        # old behaviour: the poster is all there is to send.
        _film_copies = quality_copies(source_id, message_id)
        if _film_copies:
            _fr = _film_copies[0][1]
            return await send_original(chat_id, _fr["source_id"], _fr["message_id"], context, user_id)
    ids=[message_id]
    detail = db.execute("SELECT linked_message_id,grouped_id FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
    if detail and detail["linked_message_id"]:
        # Keep the poster/description first, then copy the directly-following film file.
        ids = sorted({int(message_id), int(detail["linked_message_id"])})
    elif row["grouped_id"]:
        ids=[r[0] for r in db.execute("SELECT message_id FROM messages WHERE source_id=? AND grouped_id=? ORDER BY message_id",(source_id,row["grouped_id"])).fetchall()]
    # When a search result is an episode (e.g. Series Name S01E01), treat it as
    # a request for the series: automatically send the first 8 available episodes
    # in order, then let the user request the rest. This avoids requiring an
    # extra button press just to start receiving the series.
    episode_info = parse_episode(row["title"], row["caption"] or "")
    if episode_info and not context.user_data.get("force_single_episode"):
        # Opening a series shows the visual season picker (seasons ->
        # episodes -> quality when several copies exist); the smart auto
        # send stays behind "كمّل مسلسلاتي" and the remaining buttons.
        await send_series_picker(chat_id, source_id, message_id, context, user_id)
        await send_smart_series_info(chat_id, episode_info["series"], context, row["caption"] or "")
        return
    if not episode_info:
        handled_parts = await send_movie_parts(chat_id, source_id, message_id, context, user_id)
        if handled_parts:
            return
    # The poster rides with the film as ONE album — the owner's
    # settled call, confirmed by his own tap on 2026-11-02:
    # «الفلم والبوستر يندزان سوة بألبوم واحد». When the index knows a
    # poster for this work and it is not already in the delivery set
    # (album sibling / linked partner), it joins the set.
    poster_ref = _poster_ref_for(source_id, message_id)
    if poster_ref and poster_ref[1] not in ids:
        ids = [poster_ref[1]] + ids
    try:
        # Several posts of one work go as ONE album so they land grouped
        # like in the source channel; when that is impossible they are
        # copied one by one, as before.
        if not (len(ids) > 1 and await _copy_album(chat_id, source_id, sorted(set(ids)), context, signature=not episode_info)):
            for mid in ids:
                await copy_source_message(chat_id, source_id, mid, context, signature=not episode_info)
        if user_id:
            record_watch(user_id, source_id, message_id)
            _record_movie_quality(user_id, source_id, message_id, row["title"], row["caption"] or "")
            label = "❌ إزالة من المفضلة" if is_favorite(user_id, source_id, message_id) else "⭐ أضف إلى المفضلة"
            extra_rows = [[InlineKeyboardButton(label, callback_data=f"favorite:{source_id}:{message_id}")]]
            _mq = context.user_data.pop("more_qualities_ref", None)
            if _mq:
                extra_rows.append([InlineKeyboardButton("🎞 باقي الدقات", callback_data=f"open:{_mq[0]}:{_mq[1]}")])
            if not parse_episode(row["title"], row["caption"] or ""):
                extra_rows.append([InlineKeyboardButton("📝 وصف الفلم", callback_data=f"movie_desc:{source_id}:{message_id}")])
            episode_info = parse_episode(row["title"], row["caption"] or "")
            if episode_info:
                db.execute(
                    "INSERT OR IGNORE INTO delivered_episodes(user_id,series_key,season,episode,quality,sent_at) VALUES(?,?,?,?,?,?)",
                    (user_id, normalize(episode_info["series"]), episode_info["season"], episode_info["episode"],
                     _copy_quality(row) or "UNKNOWN",
                     datetime.now(timezone.utc).isoformat()),
                )
                db.commit()
                extra_rows.append([InlineKeyboardButton("📺 اختيار الحلقة / إرسال الكل", callback_data=f"series_seasons:{source_id}:{message_id}")])
            extra_rows.append([InlineKeyboardButton("🎬 أعمال مشابهة", callback_data=f"similar:{source_id}:{message_id}")])
            extra_rows.append([InlineKeyboardButton("🔎 بحث", callback_data="user_search"), InlineKeyboardButton("🕘 آخر ما شاهدت", callback_data="recent_watched"), InlineKeyboardButton("⭐ مفضلاتي", callback_data="my_favorites")])
            # Share-this-work: a t.me/share URL wrapping this work's
            # get_ deep link, so the recipient lands in the bot on
            # this exact work (a series opens on its picker).
            _sb = _share_button(await _bot_username(context), source_id, message_id, row["title"])
            if _sb:
                extra_rows.append([_sb])
            extra_rows.append([InlineKeyboardButton("🚨 الإبلاغ: هذا العمل لا يعمل", callback_data=f"report_broken:{source_id}:{message_id}")])
            await context.bot.send_message(chat_id, "تم فتح المحتوى. تقدر تحفظه بمفضلاتك أو ترجع للقائمة.", reply_markup=InlineKeyboardMarkup(extra_rows))
            # Smart series metadata is optional; failure never blocks the movie post.
            await send_content_info(chat_id, row["title"], row["caption"] or "", context, is_series=False)
            await _autodelete_note(chat_id, context, user_id, minutes=_delete_minutes_for(row["title"], row["caption"] or ""))
    except Exception as e:
        print(f"[COPY ERROR] source={source_id}, message={message_id}: {e!r}")
        await context.bot.send_message(chat_id, "تعذر إرسال هذا المنشور. قد يكون محذوفًا أو تعذّر جلب ملفه. راجع سجل تشغيل البوت لمعرفة السبب.")


# ---------- Announcement channel ("جديد المكتبة") ----------
# Selective publishing ONLY: nothing is ever posted automatically. An admin
# (owner or supervisor) opens the admin section, picks one of the latest
# un-announced works, gets a private preview (poster + synopsis), and only
# the "انشر الآن" button posts it to ANNOUNCE_CHANNEL. A series is announced
# once (not per episode); a movie once. Announced items leave the list.

def announce_item_key(row):
    """Stable key for one publishable work: a whole series counts once,
    a movie counts once by its title key."""
    title = str(row["title"] or "")
    caption = str(row["caption"] or "")
    ep = parse_episode(title, caption)
    if ep:
        return "series:" + normalize(ep["series"])
    return "title:" + _title_match_key(title)


def _announce_meta_row(row):
    """The post of this work that carries the written metadata: when the
    anchor is a bare video file, its paired poster/description post holds
    the real title and caption (they are linked in the index)."""
    if str(row["caption"] or "").strip():
        return row
    linked = row["linked_message_id"]
    if linked:
        other = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (row["source_id"], int(linked))).fetchone()
        if other and str(other["caption"] or "").strip():
            return other
    if row["grouped_id"]:
        sib = db.execute("SELECT * FROM messages WHERE source_id=? AND grouped_id=? AND caption<>'' ORDER BY message_id LIMIT 1",
                         (row["source_id"], row["grouped_id"])).fetchone()
        if sib:
            return sib
    return row


def unpublished_items(limit=10):
    """Latest indexed works that were not announced yet, newest first.
    Each work appears once, anchored at its most recent video post."""
    published = {r[0] for r in db.execute("SELECT item_key FROM announced_items").fetchall()}
    items, seen = [], set()
    rows = db.execute(
        "SELECT * FROM messages WHERE has_media=1 ORDER BY message_date DESC, message_id DESC LIMIT 600"
    ).fetchall()
    for row in rows:
        if row["media_type"] not in ("video", "document"):
            continue
        meta = _announce_meta_row(row)
        key = announce_item_key(meta)
        if not key or key in seen or key in published:
            continue
        seen.add(key)
        items.append({"key": key, "source_id": int(row["source_id"]), "message_id": int(row["message_id"]),
                      "title": str(meta["title"] or ""), "caption": str(meta["caption"] or "")})
        if len(items) >= limit:
            break
    return items


def _announce_poster_ref(source_id, message_id):
    """(source_id, message_id) of the poster photo post paired with this
    work in the storage channel, or None when the work has no poster post."""
    row = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, message_id)).fetchone()
    if not row:
        return None
    if row["media_type"] == "photo":
        return (source_id, message_id)
    linked = row["linked_message_id"]
    if linked:
        other = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (source_id, int(linked))).fetchone()
        if other and other["media_type"] == "photo":
            return (source_id, int(linked))
    if row["grouped_id"]:
        ph = db.execute("SELECT message_id FROM messages WHERE source_id=? AND grouped_id=? AND media_type='photo' ORDER BY message_id LIMIT 1",
                        (source_id, row["grouped_id"])).fetchone()
        if ph:
            return (source_id, int(ph[0]))
    return None


async def _announce_description(title, caption, is_series=False):
    """One synopsis for a channel announcement, built with the same honesty
    chain as the in-bot description: the storage post's own synopsis ->
    TVmaze (series) / Wikipedia -> AI (only when a key is filled in) ->
    a plainly composed line. Returns (text, genres, fields)."""
    fields = _extract_caption_fields(caption)
    genres = _detect_genres((caption or "") + " " + title)
    text = fields.get("story") or _clean_caption_description(caption, title)
    if text and _arabic_ratio(text) < 0.3:
        ar = await asyncio.to_thread(_translate_to_arabic_sync, text)
        text = ar if ar and _arabic_ratio(ar) >= 0.3 else ""
    if not text and is_series:
        try:
            info = await asyncio.to_thread(_fetch_tv_info_sync, title)
        except Exception:
            info = None
        if info and info.get("summary_en"):
            ar = await asyncio.to_thread(_translate_to_arabic_sync, info["summary_en"])
            if ar and _arabic_ratio(ar) >= 0.3:
                text = ar
    if not text:
        try:
            wiki = await asyncio.to_thread(_fetch_wiki_summary_sync, title)
        except Exception:
            wiki = None
        if wiki:
            wtext, wlang, _page = wiki
            if wlang == "ar":
                text = wtext
            else:
                ar = await asyncio.to_thread(_translate_to_arabic_sync, wtext)
                text = ar if ar and _arabic_ratio(ar) >= 0.3 else ""
    if not text and AI_API_KEY:
        year_m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
        try:
            text = await asyncio.to_thread(_fetch_ai_description_sync, title,
                                           year_m.group(1) if year_m else "", genres, fields)
        except Exception:
            text = ""
    if not text:
        year_m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
        text = _compose_smart_description(title, year_m.group(1) if year_m else "", genres, fields)
    return (text or "").strip(), genres, fields


def _compose_announce_text(parts):
    """Render the announcement text from its parts, so an admin edit of the
    description (or any part) re-renders the exact same layout."""
    lines = ["🎬 جديد في المكتبة!", "", f"📌 {parts['display_title']}"]
    if parts.get("year"):
        lines.append(f"📅 سنة الإصدار: {parts['year']}")
    if parts.get("genres"):
        lines.append("🏷 التصنيف: " + "، ".join(parts["genres"][:4]))
    if parts.get("cast"):
        lines.append(f"🎭 بطولة: {parts['cast']}")
    if parts.get("is_series"):
        lines.append("📺 مسلسل — كل الحلقات متوفرة في البوت")
    if parts.get("desc"):
        lines += ["", "📝 " + parts["desc"][:700]]
    lines += ["", "🔎 دوس على اسم العمل بأعلى المنشور ينسخ فورًا — الصقه في البوت ويطلع لك."]
    return "\n".join(lines)


def _announce_confirm_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ انشر الآن في القناة", callback_data="ann_publish")],
        [InlineKeyboardButton("✏️ تعديل الوصف", callback_data="ann_edit_desc"),
         InlineKeyboardButton("🖼 تغيير البوستر", callback_data="ann_edit_poster")],
        [InlineKeyboardButton("🙈 إخفاء بدون نشر", callback_data="ann_hide")],
        [InlineKeyboardButton("❌ إلغاء", callback_data="announce_list")]])


async def _resend_announce_preview(context, chat_id, prev):
    """Re-send the (possibly edited) preview to the admin with fresh
    confirm/edit buttons. Used after a description or poster change."""
    item = prev["item"]
    kb_watch = await _announce_watch_kb(context, item["source_id"], item["message_id"])
    await _send_announcement(context, chat_id, {"text": prev["text"], "poster": prev["poster"], "title": (prev.get("parts") or {}).get("display_title", "")}, kb_watch)
    await context.bot.send_message(chat_id=chat_id,
                                   text="👆 معاينة محدّثة — تنشرها كما هي، أم تعدّل أكثر؟",
                                   reply_markup=_announce_confirm_kb())


async def _build_announcement(context, item):
    """Build (text, poster, parts) for one unpublished item.
    poster is ('post', source_id, message_id) for the storage poster post,
    ('url', image_url) for a TVmaze poster, ('file_id', id) after an admin
    replaces it, or None (text-only post). parts feeds later admin edits."""
    title = item["title"]
    caption = item["caption"]
    ep = parse_episode(title, caption)
    is_series = bool(ep)
    display_title = ep["series"] if ep else title
    desc, genres, fields = await _announce_description(display_title, caption, is_series)
    year_m = re.search(r"\b(19\d{2}|20\d{2})\b", title)
    parts = {"display_title": display_title, "year": year_m.group(1) if year_m else "",
             "genres": genres, "cast": fields.get("cast") or "",
             "is_series": is_series, "desc": desc}
    text_out = _compose_announce_text(parts)
    poster = None
    ref = _announce_poster_ref(item["source_id"], item["message_id"])
    if ref:
        poster = ("post", ref[0], ref[1])
    elif is_series:
        try:
            info = await asyncio.to_thread(_fetch_tv_info_sync, display_title)
        except Exception:
            info = None
        if info and info.get("image"):
            poster = ("url", info["image"])
    return text_out, poster, parts


async def _announce_watch_kb(context, source_id, message_id):
    """The channel post's button: a deep link into THIS bot (not an external
    link). Tapping it opens the bot on this exact work via ?start=get_..."""
    try:
        me = await context.bot.get_me()
        if me and me.username:
            url = f"https://t.me/{me.username}?start=get_{source_id}_{message_id}"
            return InlineKeyboardMarkup([[InlineKeyboardButton("👉 اضغط هنا للمشاهدة", url=url, style="success")]])
    except Exception as exc:
        print(f"[ANNOUNCE] get_me failed: {exc!r}")
    return None


async def _copy_poster_with_caption(context, chat_id, source_id, message_id, text, kb, ann_title=""):
    """Post the storage poster photo into chat_id with the announcement as
    its caption: Bot API copy first (bot must reach the storage channel),
    otherwise download the (small) photo via the reader and re-upload it."""
    src = source_by_id(source_id)
    bot = context.bot
    caption, cap_ents = _with_title_copy_entity(text[:1024], ann_title)
    if src:
        try:
            return await bot.copy_message(chat_id=chat_id, from_chat_id=src["bot_chat_id"],
                                          message_id=message_id, caption=caption, caption_entities=cap_ents, reply_markup=kb)
        except Exception as exc:
            print(f"[ANNOUNCE] poster copy by id failed: {exc!r}")
        username = (src["username"] or "").strip()
        if username:
            try:
                return await bot.copy_message(chat_id=chat_id, from_chat_id=f"@{username}",
                                              message_id=message_id, caption=caption, caption_entities=cap_ents, reply_markup=kb)
            except Exception as exc:
                print(f"[ANNOUNCE] poster copy by @ failed: {exc!r}")
    entity = await entity_for_source(src)
    message = await reader.get_messages(entity, ids=int(message_id))
    if isinstance(message, (list, tuple)):
        message = message[0] if message else None
    if not message or not getattr(message, "photo", None):
        raise ValueError("poster post unavailable")
    with tempfile.TemporaryDirectory(prefix="announce_poster_") as tmp:
        path = await reader.download_media(message, file=tmp + os.sep)
        if not path or not os.path.isfile(path):
            raise ValueError("poster download failed")
        with open(path, "rb") as handle:
            return await bot.send_photo(chat_id=chat_id, photo=handle, caption=caption, caption_entities=cap_ents, reply_markup=kb)


async def _send_announcement(context, chat_id, data, kb):
    """Send one built announcement (preview to the admin, or the real post
    to the channel). Falls back to a text post when no poster is usable."""
    poster = data.get("poster")
    text = data["text"]
    ann_title = str(data.get("title") or "")
    if poster and poster[0] == "file_id":
        try:
            cap, cap_ents = _with_title_copy_entity(text[:1024], ann_title)
            return await context.bot.send_photo(chat_id=chat_id, photo=poster[1],
                                                caption=cap, caption_entities=cap_ents, reply_markup=kb)
        except Exception as exc:
            print(f"[ANNOUNCE] custom poster failed, text-only: {exc!r}")
    if poster and poster[0] == "post":
        try:
            return await _copy_poster_with_caption(context, chat_id, poster[1], poster[2], text, kb, ann_title)
        except Exception as exc:
            print(f"[ANNOUNCE] poster path failed, text-only: {exc!r}")
    if poster and poster[0] == "url":
        try:
            cap, cap_ents = _with_title_copy_entity(text[:1024], ann_title)
            return await context.bot.send_photo(chat_id=chat_id, photo=poster[1],
                                                caption=cap, caption_entities=cap_ents, reply_markup=kb)
        except Exception as exc:
            print(f"[ANNOUNCE] poster url failed, text-only: {exc!r}")
    msg_text, msg_ents = _with_title_copy_entity(text[:4096], ann_title)
    return await context.bot.send_message(chat_id, msg_text, reply_markup=kb,
                                          disable_web_page_preview=True, entities=msg_ents)


def _mark_announced(item, channel_message_id):
    db.execute(
        "INSERT OR REPLACE INTO announced_items(item_key,source_id,message_id,title,published_at,channel_message_id) VALUES(?,?,?,?,?,?)",
        (item["key"], item["source_id"], item["message_id"], item["title"],
         datetime.now(timezone.utc).isoformat(), int(channel_message_id or 0)))
    db.commit()


def _publish_channel():
    """Channel for prepared posts: set from the panel (optional, saved
    in settings) or the ANNOUNCE_CHANNEL_HERE file slot."""
    return (get_setting("publish_channel", "") or "").strip() or ANNOUNCE_CHANNEL


def _announce_page():
    back = [InlineKeyboardButton("⬅️ رجوع", callback_data="admin_home")]
    refresh = [InlineKeyboardButton("🔄 تحديث القائمة", callback_data="announce_list")]
    if not ANNOUNCE_CHANNEL:
        return ("📢 نشر في قناة «جديد المكتبة»\n\n"
                "قناة النشر غير مضبوطة بعد.\n"
                "عبّئ ANNOUNCE_CHANNEL_HERE في بداية الملف بيوزر قناتك الأساسية أو الجديدة (مثل @mychannel) أو رقمها، "
                "وأضف البوت مشرفًا فيها بصلاحية النشر، ثم أعد تشغيل البوت.",
                InlineKeyboardMarkup([back]))
    items = unpublished_items(10)
    if not items:
        return (f"📢 نشر في قناة «جديد المكتبة» — {ANNOUNCE_CHANNEL}\n\n"
                "لا توجد عناوين جديدة غير منشورة حاليًا.",
                InlineKeyboardMarkup([refresh, back]))
    rows = [[InlineKeyboardButton(f"🎬 {it['title'][:44]}", callback_data=f"ann_preview:{it['source_id']}:{it['message_id']}")] for it in items]
    rows.append(refresh)
    rows.append(back)
    return (f"📢 نشر في قناة «جديد المكتبة» — {ANNOUNCE_CHANNEL}\n\n"
            "اختر عنوانًا لبناء معاينته (بوستر + وصف). لا يُنشر أي شيء إلا بعد ضغط «انشر الآن» في المعاينة:",
            InlineKeyboardMarkup(rows))


# ---------- Keyboards ----------
# Per-supervisor permissions («كل مشرف له صلاحيات» — the owner alone
# assigns them). Sections mirror the shared admin panel. A supervisor
# with NO rows in admin_permissions keeps the legacy full access;
# once the owner opens their permissions page the full set is
# materialized and only the listed permissions stay open.
ADMIN_PERMS = [
    ("sources", "📡 المصادر وإدارتها"),
    ("requests", "📩 الطلبات"),
    ("support", "🆘 الدعم"),
    ("announce", "📢 نشر قناة الجديد"),
    ("stats", "📊 الإحصائيات والتقرير"),
    ("notify", "🔔 إشعارات الإدارة"),
]

_ADMIN_CALLBACK_PERMS = {
    "sources": "sources", "source_add": "sources", "source_list": "sources",
    "source_delete": "sources", "source_test": "sources",
    "cleanup_scan": "sources", "cleanup_confirm": "sources", "reindex_all": "sources",
    "series_fix": "sources", "sfix_byname": "sources", "sfix_confirm": "sources", "sfix_rename": "sources", "manual_add": "sources",
    "admin_requests": "requests", "req_cleanup": "requests", "req_cleanup_confirm": "requests",
    "support_list": "support",
    "announce_list": "announce", "ann_publish": "announce", "poster_prep": "announce", "poster_publish": "announce", "poster_set_channel": "announce", "work_link": "announce",
    "ann_edit_desc": "announce", "ann_edit_poster": "announce", "ann_hide": "announce",
    "stats": "stats", "report_now": "stats", "sub_stats": "owner",
    "notify_settings": "notify",
    "supervisors": "owner", "sup_add": "owner", "sup_remove": "owner", "sup_list": "owner",
    "required_channels": "owner", "required_add": "owner", "required_remove": "owner",
    "broadcast": "owner", "owner_search": "owner", "self_test": "owner", "backup_now": "owner",
}
_ADMIN_CALLBACK_PREFIX_PERMS = (
    ("source_delete_pick:", "sources"), ("source_delete_confirm:", "sources"),
    ("sfix_del:", "sources"),
    ("request_open:", "requests"), ("request_reply:", "requests"),
    ("request_done:", "requests"), ("request_delete:", "requests"),
    ("requests_page:", "requests"),
    ("support_open:", "support"), ("support_reply:", "support"), ("support_close:", "support"),
    ("ann_preview:", "announce"), ("work_link_pick:", "announce"),
    ("notify_toggle:", "notify"),
    ("sup_perms:", "owner"), ("sup_perm_toggle:", "owner"),
)


def _admin_perm_rows(user_id):
    return {r[0] for r in db.execute("SELECT perm FROM admin_permissions WHERE user_id=?", (user_id,)).fetchall()}


def has_perm(user_id, perm):
    """Owner: everything. Non-admin: nothing. Supervisor: everything
    until the owner customizes (no rows), then only the listed perms."""
    if is_owner(user_id):
        return True
    if not is_admin(user_id):
        return False
    rows = _admin_perm_rows(user_id)
    if not rows:
        return True
    return perm in rows


def _materialize_perms(user_id):
    if not _admin_perm_rows(user_id):
        for p, _label in ADMIN_PERMS:
            db.execute("INSERT OR IGNORE INTO admin_permissions(user_id,perm) VALUES(?,?)", (user_id, p))
        db.commit()


def _sup_perms_kb(target):
    # State is written in words («مفتوحة/مقفلة»): the button wrapper
    # strips plain emoji from labels that carry a premium icon, so a
    # ✅/⬜ prefix would vanish. Open = green, closed = plain blue.
    granted = _admin_perm_rows(target)
    rows = []
    for p, label in ADMIN_PERMS:
        if p in granted:
            rows.append([InlineKeyboardButton(f"{label} — مفتوحة", callback_data=f"sup_perm_toggle:{target}:{p}", style="success")])
        else:
            rows.append([InlineKeyboardButton(f"{label} — مقفلة", callback_data=f"sup_perm_toggle:{target}:{p}")])
    rows.append([InlineKeyboardButton("⬅️ رجوع", callback_data="sup_list")])
    return InlineKeyboardMarkup(rows)


def main_admin_kb(owner=False, uid=None):
    # The owner sees everything. A supervisor sees only the sections
    # the owner left open for them (all of them until customized).
    def _ok(perm):
        return owner or uid is None or has_perm(uid, perm)
    rows = []
    if _ok("sources"):
        rows += [
            [InlineKeyboardButton("📡 إدارة المصادر",callback_data="sources")],
            [InlineKeyboardButton("🧪 اختبار مصدر",callback_data="source_test"), InlineKeyboardButton("🧹 تنظيف الروابط الميتة",callback_data="cleanup_scan")],
            [InlineKeyboardButton("➕ إضافة مصدر",callback_data="source_add")],
            [InlineKeyboardButton("📺 تصحيح مسلسل",callback_data="series_fix")],
            [InlineKeyboardButton("➕ إضافة عمل يدويًا",callback_data="manual_add")],
        ]
    if _ok("stats"):
        rows.append([InlineKeyboardButton("📊 إحصائيات الفهرسة",callback_data="stats")])
    # Requests are open to every supervisor, whatever their other
    # permissions (owner's order 2026-12-30).
    rows.append([InlineKeyboardButton("📩 طلبات الأفلام والمسلسلات",callback_data="admin_requests")])
    if _ok("support"):
        rows.append([InlineKeyboardButton("🆘 رسائل الدعم",callback_data="support_list")])
    if _ok("announce"):
        rows.append([InlineKeyboardButton("📢 نشر في قناة الجديد",callback_data="announce_list")])
        rows.append([InlineKeyboardButton("🔗 رابط عمل مباشر",callback_data="work_link")])
    # Prepared-post tool open to every supervisor (owner 2026-12-30),
    # distinctive green so it stands out in the panel.
    rows.append([InlineKeyboardButton("🖼 تجهيز منشور ونشره بالقناة",callback_data="poster_prep",style="success")])
    if _ok("notify"):
        rows.append([InlineKeyboardButton("🔔 إشعارات الدخول وVIP",callback_data="notify_settings")])
    if _ok("stats"):
        rows.append([InlineKeyboardButton("📊 التقرير اليومي",callback_data="report_now")])
    if owner:
        rows.extend([
          [InlineKeyboardButton("🔒 الاشتراك الإجباري",callback_data="required_channels")],
          [InlineKeyboardButton("📥 إحصاء الاشتراك الإجباري",callback_data="sub_stats")],
          [InlineKeyboardButton("📣 إذاعة للمستخدمين",callback_data="broadcast")],
          [InlineKeyboardButton("🔎 بحث كمالك",callback_data="owner_search")],
          [InlineKeyboardButton("🧪 اختبار البوت",callback_data="self_test")],
          [InlineKeyboardButton("💾 نسخة احتياطية الآن",callback_data="backup_now")],
          [InlineKeyboardButton("👥 إدارة المشرفين",callback_data="supervisors")],
          [InlineKeyboardButton("🚫 حظر مستخدمين",callback_data="ban_users")]
        ])
    if _ok("sources"):
        rows.append([InlineKeyboardButton("🔄 إعادة فهرسة جميع المصادر",callback_data="reindex_all")])
    return InlineKeyboardMarkup(rows)
def sources_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("➕ إضافة مصدر",callback_data="source_add")],
      [InlineKeyboardButton("📋 عرض المصادر",callback_data="source_list")],
      [InlineKeyboardButton("➖ حذف مصدر",callback_data="source_delete")],
      [InlineKeyboardButton("⬅️ رجوع",callback_data="admin_home")]])
def cancel_kb(): return InlineKeyboardMarkup([[InlineKeyboardButton("إلغاء",callback_data="cancel_action")]])

def source_delete_kb():
    """One button per stored source channel: tap a channel to delete it."""
    rows = get_sources(False)
    buttons = [
        [InlineKeyboardButton(
            f"🗑️ {r['title'][:36]} ({'نشط' if r['active'] else 'متوقف'})",
            callback_data=f"source_delete_pick:{r['source_id']}",
        )]
        for r in rows
    ]
    buttons.append([InlineKeyboardButton("⬅️ رجوع", callback_data="sources")])
    return InlineKeyboardMarkup(buttons)

def source_delete_confirm_kb(source_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ نعم، احذف هذه القناة نهائيًا", callback_data=f"source_delete_confirm:{source_id}")],
        [InlineKeyboardButton("⬅️ إلغاء — رجوع لقائمة القنوات", callback_data="source_delete")],
    ])

async def _delete_source_fully(source_id):
    """Stop listening/indexing for a source and delete it + its indexed posts."""
    src = source_by_id(source_id)
    if not src:
        return None
    handler = source_handlers.pop(source_id, None)
    if handler:
        try:
            reader.remove_event_handler(handler)
        except Exception:
            pass
    task = index_tasks.pop(source_id, None)
    if task and not task.done():
        task.cancel()
    title = src["title"]
    # Remember the deletion: a channel listed in STORAGE_CHANNELS_HERE must NOT
    # silently come back on the next restart after the owner deleted it.
    db.execute("INSERT OR REPLACE INTO blocked_sources(peer_id,deleted_at) VALUES(?,?)",
               (int(src["peer_id"]), datetime.now(timezone.utc).isoformat()))
    db.execute("DELETE FROM sources WHERE source_id=?", (source_id,))
    db.commit()
    return title

async def language_command(update, context):
    uid = update.effective_user.id
    register_user(uid)
    _CUR_LANG.set(L(uid))
    return await send_lang_picker(update.effective_chat.id, context)


async def support_command(update, context):
    uid = update.effective_user.id
    register_user(uid)
    _CUR_LANG.set(L(uid))
    if not await check_subscription(uid, context):
        return await subscription_prompt(update.effective_chat.id, context)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🎬 طلب فلم أو مسلسل", callback_data="user_request")],
        [InlineKeyboardButton("⚠️ الإبلاغ عن مشكلة", callback_data="support_report")],
        [InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")]])
    if not is_vip(uid):
        return await update.effective_message.reply_text("🆘 الدعم صار لمشتركي VIP فقط ⭐", reply_markup=_vip_only_kb())
    body_s = tr(uid, "support_menu_body") + (("\n\n" + tr(uid, "support_vip_note")) if is_vip(uid) else "")
    return await update.effective_message.reply_text(body_s, reply_markup=kb)


def _series_sibling_anchor(source_id, row):
    """An episode post belonging to the same series as a NON-episode post
    (a poster or a «المسلسل كامل» announcement): its album siblings first,
    then same-source posts whose group key matches and that parse as
    episodes (video preferred). None when the work is not a series."""
    try:
        gid = row["grouped_id"]
    except Exception:
        gid = None
    if gid:
        sibs = db.execute("SELECT message_id,title,caption,media_type FROM messages WHERE source_id=? AND grouped_id=? AND message_id!=?",
                          (source_id, gid, row["message_id"] if "message_id" in row.keys() else -1)).fetchall()
        for sib in sibs:
            if parse_episode(sib["title"], sib["caption"] or ""):
                return sib["message_id"]
    key = _movie_group_key(row["title"])
    if not key:
        return None
    rowids = _candidate_rowids(_word_tokens(key), title_only=True)
    best = None
    _pool_rows = _rows_by_rowids(rowids) if rowids else []
    for r in list(_pool_rows) + _rows_title_all_tokens(key):
        if r["source_id"] != source_id:
            continue
        if not _group_keys_match(_movie_group_key(r["title"]), key):
            continue
        if not parse_episode(r["title"], r["caption"] or ""):
            continue
        if r["media_type"] == "video":
            return r["message_id"]
        if best is None:
            best = r["message_id"]
    return best


def _welcome_text(uid):
    """The welcome text; on the user's very first entry the short
    how-to guide rides along — once only (tracked in seen_guide)."""
    w = tr(uid, "welcome")
    try:
        if not db.execute("SELECT 1 FROM seen_guide WHERE user_id=?", (uid,)).fetchone():
            db.execute("INSERT OR IGNORE INTO seen_guide(user_id) VALUES(?)", (uid,))
            db.commit()
            w += "\n\n" + tr(uid, "guide")
    except Exception:
        pass
    return w


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    register_user(uid)
    await update.effective_message.reply_text(tr(uid, "guide"), reply_markup=user_menu_kb(uid))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    is_new_user = db.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone() is None
    register_user(uid, getattr(update.effective_user, "username", None))
    if is_banned(uid, getattr(update.effective_user, "username", None)):
        return await update.effective_message.reply_text("🚫 أنت محظور من استخدام هذا البوت.")
    if is_new_user and getattr(context, "args", None):
        arg0 = str(context.args[0]) if context.args else ""
        if arg0.startswith("ref_"):
            try:
                referrer = int(arg0[4:])
            except ValueError:
                referrer = None
            if referrer and referrer != uid and db.execute("SELECT 1 FROM users WHERE user_id=?", (referrer,)).fetchone():
                cur = db.execute("INSERT OR IGNORE INTO referrals(invited_id,referrer_id,points,created_at) VALUES(?,?,?,?)",
                                 (uid, referrer, REF_POINTS_PER_INVITE, datetime.now(timezone.utc).isoformat()))
                db.commit()
                if cur.rowcount:
                    new_balance = add_points(referrer, REF_POINTS_PER_INVITE)
                    try:
                        await context.bot.send_message(referrer, tr(referrer, "ref_notify", per=REF_POINTS_PER_INVITE, points=new_balance))
                    except Exception:
                        pass
    if is_new_user and get_setting("notify_new_user", "0") == "1":
        try:
            usr = update.effective_user
            uname = f"@{usr.username}" if getattr(usr, "username", None) else "بدون يوزر"
            total_u = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            ref_line = ""
            rrow = db.execute("SELECT referrer_id FROM referrals WHERE invited_id=?", (uid,)).fetchone()
            if rrow:
                ref_line = f"\n🔗 جاء عبر دعوة المستخدم: {rrow[0]}"
            await notify_admins(context.bot,
                f"👤 مستخدم جديد دخل البوت!\nالاسم: {usr.first_name or '—'}\nاليوزر: {uname}\nالآيدي: {uid}\nإجمالي المستخدمين: {total_u}{ref_line}")
        except Exception as exc:
            print(f"[NEW USER NOTIFY] {exc!r}")
    _CUR_LANG.set(L(uid))
    if get_lang(uid) is None:
        return await send_lang_picker(update.effective_chat.id, context)
    if not await check_subscription(uid, context):
        return await subscription_prompt(update.effective_chat.id, context)
    if getattr(context, "args", None):
        arg_get = str(context.args[0]) if context.args else ""
        if arg_get.startswith("get_"):
            try:
                _gp = arg_get.split("_"); sid_g, mid_g = int(_gp[1]), int(_gp[2])
            except Exception:
                sid_g = mid_g = None
            if sid_g is not None:
                row_g = db.execute("SELECT message_id,title,caption,grouped_id FROM messages WHERE source_id=? AND message_id=?", (sid_g, mid_g)).fetchone()
                if row_g:
                    if parse_episode(row_g["title"], row_g["caption"] or ""):
                        await send_series_picker(update.effective_chat.id, sid_g, mid_g, context, uid)
                    else:
                        _sib_g = _series_sibling_anchor(sid_g, row_g)
                        if _sib_g:
                            await send_series_picker(update.effective_chat.id, sid_g, _sib_g, context, uid)
                        else:
                            await deliver_movie(update.effective_chat.id, sid_g, mid_g, context, uid)
                    return
    await update.effective_message.reply_text(_welcome_text(uid), reply_markup=user_menu_kb(uid))
async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid=update.effective_user.id
    register_user(uid)
    _CUR_LANG.set(L(uid))
    if not is_admin(uid): return await update.effective_message.reply_text("هذا الأمر مخصص للإدارة.")
    await update.effective_message.reply_text("لوحة الإدارة:",reply_markup=main_admin_kb(is_owner(uid), uid))
def _photo_week_key():
    """Current week in Baghdad time (UTC+3, no DST), ISO format 2026-W44 —
    the free photo quota resets every Monday."""
    now_b = datetime.now(timezone.utc) + timedelta(hours=3)
    iso = now_b.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def _photo_attempts_used(user_id):
    row = db.execute("SELECT attempts FROM photo_search_usage WHERE user_id=? AND week_key=?",
                     (user_id, _photo_week_key())).fetchone()
    return int(row[0]) if row else 0


def _photo_attempt_consume(user_id):
    key = _photo_week_key()
    db.execute("INSERT OR IGNORE INTO photo_search_usage(user_id,week_key,attempts) VALUES(?,?,0)",
               (user_id, key))
    db.execute("UPDATE photo_search_usage SET attempts=attempts+1 WHERE user_id=? AND week_key=?",
               (user_id, key))
    db.commit()


_REQUEST_FIELD_LABELS = ("النوع", "السنة", "سنه", "الجودة", "الدقة", "اللغة",
                         "التصنيف", "القصة", "الوصف", "الممثلين", "بطولة",
                         "genre", "year", "quality", "language", "type", "cast")


def _clean_request_title(cand):
    cand = _strip_emoji_chars(str(cand or ""))
    cand = cand.split("|")[0]
    cand = re.sub(r"^(?:اسم\s+(?:الفلم|الفيلم|المسلسل|العمل)|الاسم)\s+", "", cand)
    cand = re.sub(r"^(?:طلب|أطلب|اطلب|أريد|اريد|ابحث عن|بحث عن)\s+", "", cand)
    cand = cand.strip(" \"«»'_-—–:：·")
    return re.sub(r"\s+", " ", cand)[:120].strip()


def _extract_request_title(raw):
    """Users paste whole request templates («كليشة») instead of a bare
    name. The name is what follows the name label, or the first line —
    the rest of the template (النوع/السنة/...) is dropped, so the
    request is stored, matched and searched by its clean name."""
    text = str(raw or "").strip()
    if not text:
        return ""
    m = re.search(r"(?:اسم\s+(?:الفلم|الفيلم|المسلسل|العمل)|الاسم|name|title)\s*[:：\-]\s*(.+)",
                  text, flags=re.S | re.I)
    if m:
        cand = m.group(1)
        for lab in _REQUEST_FIELD_LABELS:
            cand = re.split(re.escape(lab) + r"\s*[:：]", cand, flags=re.I)[0]
        return _clean_request_title(cand.splitlines()[0] if cand else "")
    for line in text.splitlines():
        if line.strip():
            return _clean_request_title(line)
    return _clean_request_title(text)


def _requests_used_this_week(user_id):
    row = db.execute("SELECT attempts FROM request_usage WHERE user_id=? AND week_key=?",
                     (user_id, _photo_week_key())).fetchone()
    return int(row[0]) if row else 0


def _request_quota_state(user_id):
    """(allowed, remaining) for a request. VIP (incl. owner/supervisors)
    is unlimited and gets remaining=None."""
    if is_vip(user_id):
        return True, None
    used = _requests_used_this_week(user_id)
    return used < REQUEST_FREE_WEEKLY, max(0, REQUEST_FREE_WEEKLY - used)


def _request_quota_consume(user_id):
    if is_vip(user_id):
        return
    key = _photo_week_key()
    db.execute("INSERT OR IGNORE INTO request_usage(user_id,week_key,attempts) VALUES(?,?,0)",
               (user_id, key))
    db.execute("UPDATE request_usage SET attempts=attempts+1 WHERE user_id=? AND week_key=?",
               (user_id, key))
    db.commit()


async def _present_photo_query(chat_id, uid, query, context):
    """Run a title query exactly like a typed search: exact title delivers,
    close spellings offer choices, nothing found offers the request button."""
    results = search_movies(query)
    suggestions = suggest_similar_titles(query)
    query_key = _title_match_key(query)
    exact_choice = next(
        (item for item in suggestions if query_key and _title_match_key(item.get("title", "")) == query_key),
        None,
    )
    log_search(uid, query, 1 if (exact_choice or suggestions or (results and (results[0].get("score", 0) >= 0.78 or results[0].get("typo")))) else 0)
    if exact_choice:
        return await deliver_movie(chat_id, exact_choice["source_id"], exact_choice["message_id"], context, uid, direct=True)
    if suggestions:
        return await context.bot.send_message(chat_id, tr(uid, "pick_exact"),
                                              reply_markup=title_suggestion_keyboard(suggestions))
    if not results:
        context.user_data["last_failed_query"] = query
        return await context.bot.send_message(chat_id, tr(uid, "no_results"), reply_markup=_request_this_kb())
    best = results[0]
    if best.get("score", 0) < 0.78 and not best.get("typo"):
        context.user_data["last_failed_query"] = query
        return await context.bot.send_message(chat_id, tr(uid, "no_sure"), reply_markup=_request_this_kb())
    return await deliver_movie(chat_id, best["source_id"], best["message_id"], context, uid, direct=True)


async def photo_search(update, context):
    """📸 Search by image: the user sends a poster or a screenshot.
    A caption on the photo is the query. Without a caption, the owner's AI
    vision model names the work (only when a key is set). Without a key the
    bot says so plainly — it never pretends to recognise a picture."""
    uid = update.effective_user.id
    msg = update.effective_message
    photos = getattr(msg, "photo", None) or []
    if not photos:
        return
    if not await check_subscription(uid, context):
        return await subscription_prompt(update.effective_chat.id, context)
    chat_id = update.effective_chat.id
    caption = (getattr(msg, "caption", "") or "").strip()
    if caption and len(caption) >= 2 and not caption.startswith("/"):
        return await _present_photo_query(chat_id, uid, caption, context)
    if not AI_API_KEY:
        return await msg.reply_text(
            "📸 البحث بالصورة بالتعرف التلقائي يحتاج مفتاح الذكاء مفعّلًا عند المالك، وهو غير مُدخل حاليًا.\n"
            "بديل يشتغل الآن: أعد إرسال الصورة واكتب اسم الفلم بتعليقها (الكابشن) وأبحث لك به، أو اكتب الاسم نصيًا.")
    quota_note = ""
    if not is_vip(uid):
        used = _photo_attempts_used(uid)
        if used >= PHOTO_FREE_WEEKLY:
            return await msg.reply_text(
                f"📸 وصلت حد البحث بالصورة لهذا الأسبوع — الخطة المجانية {PHOTO_FREE_WEEKLY} محاولات تعرّف بالأسبوع، وتتجدد يوم الاثنين.\n"
                "⭐ مشتركو VIP عندهم البحث بالصورة بلا حدود.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⭐ اشتراك VIP", callback_data="vip_info")]]))
        _photo_attempt_consume(uid)
        quota_note = f"\n📸 تبقى لك {PHOTO_FREE_WEEKLY - used - 1} من محاولات هذا الأسبوع."
    status = await msg.reply_text("🔎 جارٍ التعرف على الصورة..." + quota_note)
    try:
        tg_file = await context.bot.get_file(photos[-1].file_id)
        raw = bytes(await tg_file.download_as_bytearray())
    except Exception as exc:
        print(f"[PHOTO SEARCH] download failed: {exc!r}")
        return await status.edit_text("تعذر تحميل الصورة. جرّب إرسالها من جديد.")
    title = await asyncio.to_thread(_ai_vision_title_sync, raw)
    if not title:
        return await status.edit_text("ما قدرت أتعرف على هذا العمل من الصورة. جرّب بوسترًا أوضح فيه الاسم، أو اكتب اسمه نصيًا وأبحث لك.")
    await status.edit_text(f"🎬 أظن هذا العمل هو: «{title}» — أبحث عنه بالمكتبة...")
    return await _present_photo_query(chat_id, uid, title, context)


async def announce_poster_photo_handler(update, context):
    """Receive a replacement poster photo while an announcement preview is
    waiting for one (the admin pressed «🖼 تغيير البوستر» in the preview).
    Any other photo message is ignored, exactly as photos were before."""
    uid = update.effective_user.id
    register_user(uid)
    if await _poster_prep_photo(update, context):
        return
    if await _series_fix_forward(update, context):
        return
    if await _manual_add_forward(update, context):
        return
    if context.user_data.get("admin_action") != "ann_set_poster" or not is_admin(uid):
        return await photo_search(update, context)
    context.user_data.pop("admin_action", None)
    prev = context.user_data.get("announce_preview")
    photos = getattr(update.effective_message, "photo", None) or []
    if not prev or not photos:
        return await update.effective_message.reply_text("لم تصل صورة صالحة، أو انتهت المعاينة.")
    prev["poster"] = ("file_id", photos[-1].file_id)
    return await _resend_announce_preview(context, update.effective_chat.id, prev)


async def search_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid=update.effective_user.id
    register_user(uid, getattr(update.effective_user, "username", None))
    if is_banned(uid, getattr(update.effective_user, "username", None)):
        return await update.effective_message.reply_text("🚫 أنت محظور من استخدام هذا البوت.")
    if is_owner(uid):
        ce = [e for e in (update.effective_message.entities or [])
              if getattr(e, "type", "") == "custom_emoji" and getattr(e, "custom_emoji_id", None)]
        if ce:
            lines = ["🆔 <b>آيديات الإيموجي المميز اللي دزيته:</b>"]
            for e in ce:
                lines.append(f"<code>{e.custom_emoji_id}</code>")
            lines.append("\nانسخ الآيدي وحطه بقسم «عبّي هنا قبل التشغيل» ببداية الملف (EMOJI_PRIMARY_HERE للأزرق، EMOJI_SUCCESS_HERE للأخضر، EMOJI_DANGER_HERE للأحمر) ثم شغّل البوت من جديد.")
            return await update.effective_message.reply_text("\n".join(lines), parse_mode="HTML")
    if context.user_data.get("admin_action") and is_admin(uid):
        action=context.user_data.pop("admin_action")
        value=(update.effective_message.text or "").strip()
        if action=="work_link_name":
            if not has_perm(uid, "announce"):
                return await update.effective_message.reply_text("🚫 ما عندك صلاحية النشر — المالك يحدد صلاحيات كل مشرف من «إدارة المشرفين».")
            name = _clean_request_title(value)
            if not name:
                context.user_data["admin_action"] = "work_link_name"
                return await update.effective_message.reply_text("الاسم فارغ — اكتب اسم الفلم أو المسلسل.")
            hit = _named_title_hit(name)
            results = search_movies(name, limit=6)
            if hit and results:
                # Never coin-flip between two different works: a rival
                # work scoring as high as the hit means the admin picks.
                _hg = _movie_group_key(hit["title"])
                _hs = hit.get("score", 0)
                if any(_movie_group_key(r["title"]) != _hg and r.get("score", 0) >= _hs - 0.04 and r.get("score", 0) >= 0.50 for r in results):
                    hit = None
            if not hit:
                if results:
                    context.user_data["admin_action"] = "work_link_name"
                    rows = [[InlineKeyboardButton(f"🎬 {r['title'][:40]}", callback_data=f"work_link_pick:{r['source_id']}:{r['message_id']}")] for r in results]
                    rows.append([InlineKeyboardButton("⬅️ لوحة الإدارة", callback_data="admin_home")])
                    return await update.effective_message.reply_text(
                        "لكيت أعمال قريبة من هذا الاسم — اختر العمل اللي تريد رابطه، أو اكتب الاسم من جديد:",
                        reply_markup=InlineKeyboardMarkup(rows))
                context.user_data["admin_action"] = "work_link_name"
                return await update.effective_message.reply_text("ما لكيت عمل بهذا الاسم بالمخزن — تأكد من الاسم واكتبه من جديد.")
            built = await _build_work_link(context, hit["source_id"], hit["message_id"])
            if not built:
                context.user_data["admin_action"] = "work_link_name"
                return await update.effective_message.reply_text("صار خطأ ببناء الرابط — حاول من جديد.")
            txt, ents, kb = built
            return await context.bot.send_message(update.effective_chat.id, txt, entities=ents, reply_markup=kb)
        if action=="series_fix_byname":
            fp = _series_fingerprint(value)
            if len(fp) < 2:
                return await update.effective_message.reply_text("الاسم قصير أو فارغ — اكتب اسم المسلسل مثل ما يظهر بالعناوين.")
            matches = _series_fp_matches(fp)
            if not matches:
                return await update.effective_message.reply_text("ما لقيت أي منشور بهذا الاسم بالمخزن. تأكد إن الاسم مكتوب مثل ما يظهر بالعناوين بالضبط.")
            context.user_data["series_fix_pending"] = {"fp": fp, "name": value}
            return await update.effective_message.reply_text(
                _series_fix_confirm_text(context.user_data["series_fix_pending"], matches[:5], len(matches)),
                reply_markup=_series_fix_confirm_kb())
        if action=="series_fix_newname":
            pend = context.user_data.get("series_fix_pending")
            if not pend:
                return await update.effective_message.reply_text("انتهت الجلسة — افتح «تصحيح مسلسل» من لوحة الإدارة من جديد.")
            pend["name"] = value
            matches = _series_fp_matches(pend["fp"])
            return await update.effective_message.reply_text(
                _series_fix_confirm_text(pend, matches[:5], len(matches)),
                reply_markup=_series_fix_confirm_kb())
        if action=="set_publish_channel":
            _ch = value.strip()
            if not (_ch.startswith("@") or re.fullmatch(r"-100\d+", _ch)):
                context.user_data["admin_action"] = "set_publish_channel"
                return await update.effective_message.reply_text("اكتب يوزر القناة مثل @mychannel أو رقمها -100... فقط.")
            set_setting("publish_channel", _ch)
            return await update.effective_message.reply_text(
                f"✅ قناة النشر صارت {_ch} — المنشورات الجاهزة تنشر بيها من زر «انشره بالقناة».",
                reply_markup=main_admin_kb(is_owner(uid), uid))
        if action=="ann_edit_desc":
            prev = context.user_data.get("announce_preview")
            if not prev:
                return await update.effective_message.reply_text("انتهت المعاينة — ابنِ معاينة جديدة من لوحة الإدارة.")
            if not value:
                return await update.effective_message.reply_text("الوصف الذي أرسلته فارغ — لم يتغيّر شيء.")
            prev["parts"]["desc"] = value[:700]
            prev["text"] = _compose_announce_text(prev["parts"])
            return await _resend_announce_preview(context, update.effective_chat.id, prev)
        if action=="ann_set_poster":
            return await update.effective_message.reply_text("كنت أنتظر صورة للبوستر الجديد. اضغط «🖼 تغيير البوستر» من المعاينة من جديد وأرسل صورة واحدة.")
        if action=="broadcast":
            if not is_owner(uid): return await update.effective_message.reply_text("الإذاعة للمالك فقط.")
            users = db.execute("SELECT user_id FROM users").fetchall()
            sent = 0; failed = 0
            status = await update.effective_message.reply_text(f"بدأت الإذاعة إلى {len(users)} مستخدم...")
            for user in users:
                try:
                    await context.bot.copy_message(chat_id=user[0], from_chat_id=update.effective_chat.id, message_id=update.effective_message.message_id)
                    sent += 1
                except Exception:
                    try:
                        await context.bot.send_message(chat_id=user[0], text=value)
                        sent += 1
                    except Exception:
                        failed += 1
            return await status.edit_text(f"انتهت الإذاعة.\nتم الإرسال: {sent}\nفشل الإرسال: {failed}", reply_markup=main_admin_kb(True))
        if action=="add_required_channel":
            if not is_owner(uid): return await update.effective_message.reply_text("للمالك فقط.")
            parts=value.split("|",1); channel_id=parts[0].strip(); join_url=parts[1].strip() if len(parts)>1 else ""
            if not channel_id: return await update.effective_message.reply_text("أرسل @username أو رقم القناة. يمكن إضافة رابط خاص بهذا الشكل: -1001234567890|https://t.me/+invite")
            try:
                chat=await context.bot.get_chat(channel_id)
                title=chat.title or channel_id
                db.execute("INSERT OR REPLACE INTO required_channels(channel_id,title,join_url,added_at) VALUES(?,?,?,?)",(str(chat.id),title,join_url or ("https://t.me/"+chat.username if getattr(chat,"username",None) else ""),datetime.now(timezone.utc).isoformat()))
                db.commit()
                return await update.effective_message.reply_text(f"تمت إضافة قناة الاشتراك: {title}\nتأكد أن البوت يستطيع التحقق من عضوية المستخدمين.",reply_markup=main_admin_kb(True))
            except Exception as e:
                return await update.effective_message.reply_text(f"تعذرت إضافة القناة: {e}\nللقناة الخاصة أرسل المعرف الرقمي ورابط الدعوة بهذا الشكل: -1001234567890|https://t.me/+invite",reply_markup=main_admin_kb(True))
        if action=="remove_required_channel":
            try:
                db.execute("DELETE FROM required_channels WHERE channel_id=?",(value,)); db.commit()
                return await update.effective_message.reply_text("تم حذف القناة إن كانت موجودة.",reply_markup=main_admin_kb(True))
            except Exception as e:
                return await update.effective_message.reply_text(f"تعذر الحذف: {e}",reply_markup=main_admin_kb(True))
        if action.startswith("support_reply:"):
            try:
                tid = int(action.split(":")[1])
            except Exception:
                return await update.effective_message.reply_text("رقم الرسالة غير صالح.", reply_markup=main_admin_kb(is_owner(uid), uid))
            t = db.execute("SELECT * FROM support_tickets WHERE id=?", (tid,)).fetchone()
            if not t:
                return await update.effective_message.reply_text("هذه الرسالة لم تعد موجودة.", reply_markup=main_admin_kb(is_owner(uid), uid))
            try:
                await context.bot.send_message(chat_id=t["user_id"], text=tr(t["user_id"], "sup_replied", value=value))
                sent_note = "تم إرسال ردك للمستخدم."
            except Exception as exc:
                sent_note = f"حفظت الرد لكن تعذر إرساله للمستخدم: {exc}"
            db.execute("UPDATE support_tickets SET status='replied', admin_reply=?, answered_at=? WHERE id=?",
                       (value, datetime.now(timezone.utc).isoformat(), tid))
            db.commit()
            return await update.effective_message.reply_text(f"🆘 رسالة دعم #{tid}\n{sent_note}", reply_markup=main_admin_kb(is_owner(uid), uid))
        if action.startswith("reply_request:"):
            try:
                rid = int(action.split(":")[1])
            except Exception:
                return await update.effective_message.reply_text("رقم الطلب غير صالح.", reply_markup=main_admin_kb(is_owner(uid), uid))
            req = db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
            if not req:
                return await update.effective_message.reply_text("هذا الطلب لم يعد موجودًا.", reply_markup=main_admin_kb(is_owner(uid), uid))
            try:
                await context.bot.send_message(chat_id=req["user_id"], text=tr(req["user_id"], "req_replied", title=req['title'], value=value))
                sent_note = "تم إرسال ردك للمستخدم."
            except Exception as exc:
                sent_note = f"حفظت الرد لكن تعذر إرساله للمستخدم: {exc}"
            db.execute("UPDATE requests SET status='replied', admin_reply=?, answered_at=? WHERE id=?",
                       (value, datetime.now(timezone.utc).isoformat(), rid))
            db.commit()
            return await update.effective_message.reply_text(f"📩 طلب #{rid}: «{req['title']}»\n{sent_note}", reply_markup=main_admin_kb(is_owner(uid), uid))
        if action=="owner_search":
            results=search_movies(value)
            if not results:
                suggestions=suggest_similar_titles(value)
                if suggestions:
                    return await update.effective_message.reply_text("ما لقيت تطابقًا مباشرًا. هل تقصد أحد هذه العناوين؟",reply_markup=title_suggestion_keyboard(suggestions))
                return await update.effective_message.reply_text("ما لقيت نتيجة أو اسمًا قريبًا. جرّب كتابة الاسم بطريقة ثانية.",reply_markup=main_admin_kb(True))
            buttons=[[InlineKeyboardButton(f"🎬  {r['title'][:48]}",callback_data=f"open:{r['source_id']}:{r['message_id']}")] for r in results]
            return await update.effective_message.reply_text("نتائج البحث كمالك:",reply_markup=InlineKeyboardMarkup(buttons))
        if action=="add_source":
            msg=await update.effective_message.reply_text("جارٍ التحقق من المصدر وإضافته...")
            status, title = await perform_add_source(value)
            if status == "exists":
                await msg.edit_text("هذا المصدر مضاف مسبقًا.", reply_markup=sources_kb())
            elif status == "added":
                await msg.edit_text(f"تمت إضافة المصدر: {title}\nبدأت فهرسة منشوراته القديمة وسيتم استقبال الجديد تلقائيًا.", reply_markup=sources_kb())
            else:
                await msg.edit_text(f"تعذرت إضافة المصدر: {title}", reply_markup=sources_kb())
            return
        if action=="test_source":
            msg=await update.effective_message.reply_text("🧪 جارٍ فحص القناة — أفحص آخر ١٠٠ منشور...")
            try:
                report, ref = await analyze_source(value)
                context.user_data["tested_source_ref"] = ref
                kb_t = InlineKeyboardMarkup([
                    [InlineKeyboardButton("➕ أضفه كمصدر", callback_data="source_add_tested")],
                    [InlineKeyboardButton("⬅️ رجوع", callback_data="sources")]])
                await msg.edit_text(report, reply_markup=kb_t)
            except Exception as e:
                await msg.edit_text(f"تعذر فحص هذه القناة: {e}", reply_markup=sources_kb())
            return
        if action in ("ban_user", "unban_user"):
            if not is_owner(uid): return await update.effective_message.reply_text("هذه العملية للمالك فقط.")
            raw = value.strip()
            target_id = None
            target_name = ""
            if raw.lstrip("-").isdigit():
                target_id = int(raw)
                row_u = db.execute("SELECT username FROM users WHERE user_id=?", (target_id,)).fetchone()
                target_name = _norm_username(row_u[0]) if row_u else ""
            else:
                target_name = _norm_username(raw.split()[0] if raw.split() else "")
                if not target_name:
                    return await update.effective_message.reply_text("أرسل اليوزر مثل @username أو الآيدي الرقمي.", reply_markup=main_admin_kb(True))
                row_u = db.execute("SELECT user_id FROM users WHERE username=?", (target_name,)).fetchone()
                if row_u:
                    target_id = int(row_u[0])
                else:
                    try:
                        chat_u = await context.bot.get_chat("@" + target_name)
                        target_id = int(chat_u.id)
                    except Exception:
                        target_id = None
            if target_id and target_id == OWNER_ID:
                return await update.effective_message.reply_text("ما تگدر تحظر نفسك يا مالك 😄", reply_markup=main_admin_kb(True))
            label = ("@" + target_name) if target_name else str(target_id)
            if action == "ban_user":
                ban_user(target_id, target_name)
                note = "" if target_id else "\n(انحظر باليوزر، ومن يدخل البوت ينحظر فورًا)"
                return await update.effective_message.reply_text(f"🚫 تم حظر {label}{note}", reply_markup=main_admin_kb(True))
            removed = unban_user(target_id, target_name)
            return await update.effective_message.reply_text(
                f"✅ تم رفع الحظر عن {label}" if removed else f"⚠️ {label} مو موجود بقائمة المحظورين.",
                reply_markup=main_admin_kb(True))
        if action=="add_supervisor":
            if not is_owner(uid): return await update.effective_message.reply_text("هذه العملية للمالك فقط.")
            try:
                new_id=int(value)
                if new_id==OWNER_ID: return await update.effective_message.reply_text("المالك لا يحتاج إلى إضافته كمشرف.",reply_markup=main_admin_kb(True))
                db.execute("INSERT OR IGNORE INTO supervisors(user_id,added_at) VALUES(?,?)",(new_id,datetime.now(timezone.utc).isoformat())); db.commit()
                await update.effective_message.reply_text(f"تمت إضافة المشرف: {new_id}",reply_markup=main_admin_kb(True))
            except ValueError: await update.effective_message.reply_text("أرسل رقم المستخدم الرقمي فقط.",reply_markup=main_admin_kb(True))
            return
        if action=="remove_supervisor":
            if not is_owner(uid): return await update.effective_message.reply_text("هذه العملية للمالك فقط.")
            try:
                new_id=int(value); db.execute("DELETE FROM supervisors WHERE user_id=?",(new_id,)); db.execute("DELETE FROM admin_permissions WHERE user_id=?",(new_id,)); db.commit()
                await update.effective_message.reply_text(f"تم حذف المشرف إن كان موجودًا: {new_id}",reply_markup=main_admin_kb(True))
            except ValueError: await update.effective_message.reply_text("أرسل رقم المستخدم الرقمي فقط.",reply_markup=main_admin_kb(True))
            return
        if action=="delete_source":
            try:
                sid=int(value); src=source_by_id(sid)
                if not src: return await update.effective_message.reply_text("رقم المصدر غير موجود.",reply_markup=sources_kb())
                h=source_handlers.pop(sid,None)
                if h: reader.remove_event_handler(h)
                task=index_tasks.get(sid)
                if task and not task.done(): task.cancel()
                db.execute("DELETE FROM sources WHERE source_id=?",(sid,)); db.commit()
                await update.effective_message.reply_text(f"تم حذف المصدر وبياناته المفهرسة: {src['title']}",reply_markup=sources_kb())
            except ValueError: await update.effective_message.reply_text("أرسل رقم المصدر الظاهر في قائمة المصادر.",reply_markup=sources_kb())
            return
        return
    _CUR_LANG.set(L(uid))
    if get_lang(uid) is None and not is_admin(uid):
        return await send_lang_picker(update.effective_chat.id, context)
    if not await check_subscription(uid, context):
        return await subscription_prompt(update.effective_chat.id, context)
    if context.user_data.pop("awaiting_support", False):
        if not is_vip(uid):
            return await update.effective_message.reply_text("🆘 الدعم صار لمشتركي VIP فقط ⭐", reply_markup=_vip_only_kb())
        msg_text = (update.effective_message.text or "").strip()
        if len(msg_text) < 3:
            context.user_data["awaiting_support"] = True
            return await update.effective_message.reply_text(tr(uid, "sup_short"), reply_markup=user_menu_kb())
        user_obj = update.effective_user
        display = (getattr(user_obj, "first_name", "") or "").strip()
        if getattr(user_obj, "username", None):
            display = (display + f" (@{user_obj.username})").strip()
        cur = db.execute("INSERT INTO support_tickets(user_id,user_name,text,status,created_at) VALUES(?,?,?,'open',?)",
                         (uid, display or str(uid), msg_text[:2000], datetime.now(timezone.utc).isoformat()))
        tid = cur.lastrowid
        db.commit()
        recipients = []
        if OWNER_ID:
            recipients.append(OWNER_ID)
        try:
            for r in db.execute("SELECT user_id FROM supervisors").fetchall():
                if r[0] not in recipients:
                    recipients.append(r[0])
        except Exception:
            pass
        kb_n = InlineKeyboardMarkup([[InlineKeyboardButton("🆘 فتح رسائل الدعم", callback_data="support_list")]])
        for rid in recipients:
            try:
                await context.bot.send_message(chat_id=rid, text=f"🆘 رسالة دعم جديدة #{tid}\nمن: {display or uid}\n\n{msg_text[:500]}", reply_markup=kb_n)
            except Exception as exc:
                print(f"[SUPPORT NOTIFY] {exc!r}")
        return await update.effective_message.reply_text(tr(uid, "sup_ok", tid=tid), reply_markup=user_menu_kb())
    if context.user_data.pop("awaiting_request", False):
        title_req = _extract_request_title(update.effective_message.text or "")
        if len(title_req) < 2:
            return await update.effective_message.reply_text(tr(uid, "req_short"), reply_markup=user_menu_kb())
        _junk = _request_junk_reason(title_req)
        if _junk:
            # Spam/gibberish never registers, never eats the weekly
            # quota, and the request box stays open for a real name.
            context.user_data["awaiting_request"] = True
            return await update.effective_message.reply_text(_junk, reply_markup=user_menu_kb())
        # Already in the store? Send it right away instead of parking a
        # request for something the bot already has (the owner's rule:
        # «حتى لو طلبه موجود يدوّره ويدزله الفلم»).
        _hit = _named_title_hit(title_req)
        if _hit:
            # …unless a DIFFERENT work scores just as high — then the
            # name is ambiguous and the strong search below offers the
            # pick list instead of delivering one film on a coin flip.
            _amb = False
            _all0 = search_movies(title_req)
            if _all0 and (_all0[0]["source_id"], _all0[0]["message_id"]) == (_hit["source_id"], _hit["message_id"]):
                _hs = _all0[0].get("score", 0)
                _amb = any(not _same_work(r, _hit) and r.get("score", 0) >= _hs - 0.04 and r.get("score", 0) >= 0.50 for r in _all0[1:])
            if not _amb:
                log_search(uid, title_req, 1)
                await update.effective_message.reply_text(f"🎬 «{title_req}» موجود أصلًا في المكتبة — دزيته لك:")
                return await deliver_movie(update.effective_chat.id, _hit["source_id"], _hit["message_id"], context, uid, direct=True)
        # Stronger store search before anything is registered (his
        # order, 2026-11-27: «اريدها اقوى ك بحث — اذا موجود توصله،
        # إذا ماكو يندز طلب»): the full fuzzy / typo-tolerant / Arabic
        # / caption search, not only the confident named-title check
        # above. A confident hit is delivered at once; close works are
        # offered as a pick list with a register-anyway button; only a
        # true miss falls through to registration below.
        _res = search_movies(title_req)
        _qg = _movie_group_key(title_req)
        _exact = next((r for r in _res if _qg and _group_keys_match(_movie_group_key(r.get("title", "")), _qg)), None)
        _best = _res[0] if _res else None
        _conf = bool(_best and (_best.get("score", 0) >= 0.78 or _best.get("typo")))
        _rival = bool(_conf and any(not _same_work(r, _best) and r.get("score", 0) >= _best.get("score", 0) - 0.04 and r.get("score", 0) >= 0.50 for r in _res[1:]))
        if _exact or (_conf and not _rival):
            _pick = _exact or _best
            log_search(uid, title_req, 1)
            await update.effective_message.reply_text(f"🎬 «{title_req}» موجود أصلًا في المكتبة — دزيته لك:")
            return await deliver_movie(update.effective_chat.id, _pick["source_id"], _pick["message_id"], context, uid, direct=True)
        _cands, _seen_g = [], set()
        for r in _res:
            if r.get("score", 0) < 0.45:
                continue
            _ep = parse_episode(r["title"], "") if r.get("is_episode") else None
            _disp = _ep["series"] if _ep else r["title"]
            _gk = ("s", normalize(_ep["series"])) if _ep else ("m", _movie_group_key(r["title"]))
            if _gk in _seen_g:
                continue
            _seen_g.add(_gk)
            _cands.append({**r, "title": _disp})
            if len(_cands) >= 5:
                break
        if not _cands:
            _cands = suggest_similar_titles(title_req)[:5] or await _ai_search_rescue(title_req, uid)
        if _cands:
            context.user_data["pending_request_title"] = title_req
            _btns = []
            for _c in _cands:
                _t, _cb = _trend_open(_c)
                _btns.append([InlineKeyboardButton(f"🎬 {_display_title(_t)[:44]}", callback_data=_cb)])
            _btns.append([InlineKeyboardButton("📩 لا — سجّل طلبي بهذا الاسم", callback_data="req_register_anyway")])
            _btns.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
            return await update.effective_message.reply_text(
                f"🔎 قبل ما أسجّل طلبك: لكيت أعمال قريبة من «{title_req}» بالمكتبة.\nإذا واحد منها هو المقصود دوسه ويوصلك فورًا، وإلا دوس زر التسجيل وأرسل طلبك للإدارة مثل ما كتبته:",
                reply_markup=InlineKeyboardMarkup(_btns))
        allowed_r, _rem_r = _request_quota_state(uid)
        if not allowed_r:
            return await update.effective_message.reply_text("📩 وصلت حد الطلبات لهذا الأسبوع — الخطة المجانية طلبان كل أسبوع، وتتجدد يوم الاثنين.\n⭐ مشتركو VIP طلباتهم بلا حدود.", reply_markup=_vip_only_kb())
        user_obj = update.effective_user
        display = (getattr(user_obj, "first_name", "") or "").strip()
        if getattr(user_obj, "username", None):
            display = (display + f" (@{user_obj.username})").strip()
        _request_quota_consume(uid)
        cur = db.execute("INSERT INTO requests(user_id,user_name,title,status,created_at) VALUES(?,?,?,'pending',?)",
                         (uid, display or str(uid), title_req, datetime.now(timezone.utc).isoformat()))
        req_id = cur.lastrowid
        db.commit()
        await notify_admins_new_request(context, req_id, display or str(uid), title_req)
        return await update.effective_message.reply_text(tr(uid, "req_ok", title=title_req), reply_markup=user_menu_kb())
    if not context.user_data.get("awaiting_wish") and not context.user_data.get("admin_action") and _looks_like_wish(update.effective_message.text):
        # A wish-phrased message that NAMES a stored work («اريد فلم
        # مايكل») is a search for that name, not a taste request.
        _named = _strip_wish_framing(update.effective_message.text)
        _hit = _named_title_hit(_named) if len(_named) >= 2 else None
        if _hit:
            log_search(uid, _named, 1)
            return await deliver_movie(update.effective_chat.id, _hit["source_id"], _hit["message_id"], context, uid, direct=True)
        context.user_data["awaiting_wish"] = True
    if context.user_data.pop("awaiting_wish", False):
        wish = (update.effective_message.text or "").strip()
        # A title typed after the mood button names a work — search it
        # directly instead of reading it as a mood description.
        _hit = _named_title_hit(wish)
        if _hit:
            log_search(uid, wish, 1)
            return await deliver_movie(update.effective_chat.id, _hit["source_id"], _hit["message_id"], context, uid, direct=True)
        if len(wish) < 2:
            return await update.effective_message.reply_text(tr(uid, "wish_short"), reply_markup=user_menu_kb())
        context.user_data["last_wish"] = wish
        context.user_data["last_failed_query"] = wish
        context.user_data["taste_history"] = [wish]
        base_excl = user_exclusions(uid)
        ai_limited = False
        if is_vip(uid) or ai_usage_today(uid) < FREE_AI_DAILY:
            ai_out = await smart_recommend_ai(wish, limit=5, exclude=base_excl, lang=L(uid))
            if ai_out and not is_vip(uid):
                ai_usage_bump(uid)
        else:
            ai_out, ai_limited = None, True
        if ai_out:
            recs, reasons, ai_note = ai_out
            context.user_data["wish_ai"] = True
        else:
            recs, reasons, ai_note = smart_recommend(wish, limit=5, exclude=base_excl), {}, ""
            context.user_data["wish_ai"] = False
        context.user_data["wish_seen"] = [f"{r['source_id']}:{r['message_id']}" for r in recs]
        log_suggested(uid, context.user_data["wish_seen"])
        if not recs:
            # No AI key is not a dead end: offer the store's best of
            # the named genre, else similar store names, before any
            # request is suggested.
            recs = _genre_store_picks(wish, limit=5) or suggest_similar_titles(wish)[:5]
            if recs:
                context.user_data["wish_seen"] = [f"{r['source_id']}:{r['message_id']}" for r in recs]
                _lines = [tr(uid, "wish_head", wish=wish)]
                for i, r in enumerate(recs, 1):
                    _lines.append(f"{i}. 🎬 {r['title'][:60]}")
                _lines.append(tr(uid, "wish_pick"))
                _btns = [[InlineKeyboardButton(f"🎬 {r['title'][:44]}", callback_data=f"open:{r['source_id']}:{r['message_id']}")] for r in recs]
                _btns.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
                return await update.effective_message.reply_text("\n".join(_lines), reply_markup=InlineKeyboardMarkup(_btns))
            return await update.effective_message.reply_text(
                tr(uid, "wish_none"),
                reply_markup=_request_this_kb())
        lines = [tr(uid, "wish_head", wish=wish)]
        if ai_note:
            lines.append(f"🤖 {ai_note}")
        for i, r in enumerate(recs, 1):
            rsn = reasons.get(f"{r['source_id']}:{r['message_id']}")
            lines.append(f"{i}. 🎬 {r['title'][:60]}" + (f" — {rsn}" if rsn else ""))
        if ai_limited:
            lines.append(tr(uid, "ai_limited"))
        lines.append(tr(uid, "wish_pick"))
        buttons = [[InlineKeyboardButton(f"🎬 {r['title'][:44]}", callback_data=f"open:{r['source_id']}:{r['message_id']}")] for r in recs]
        if len(recs) < 5:
            have_k = {f"{r['source_id']}:{r['message_id']}" for r in recs}
            have_g = {_movie_group_key(r["title"]) for r in recs}
            fill = [t for t in trending_items(limit=8)
                    if f"{t['source_id']}:{t['message_id']}" not in have_k
                    and _movie_group_key(t["title"]) not in have_g][:(5 - len(recs))]
            if fill:
                pos = len(lines) - (2 if ai_limited else 1)
                lines[pos:pos] = [tr(uid, "trend_fill")] + [f"🔥 🎬 {t['title'][:60]}" for t in fill]
                buttons[len(recs):len(recs)] = [[InlineKeyboardButton(f"🔥 {t['title'][:44]}", callback_data=f"open:{t['source_id']}:{t['message_id']}")] for t in fill]
                fill_keys = [f"{t['source_id']}:{t['message_id']}" for t in fill]
                context.user_data["wish_seen"] = context.user_data.get("wish_seen", []) + fill_keys
                log_suggested(uid, fill_keys)
        if context.user_data.get("wish_ai"):
            buttons.append([InlineKeyboardButton("😱 أقوى وأجرأ", callback_data="mood_refine:stronger"),
                            InlineKeyboardButton("😌 أخف وأهدأ", callback_data="mood_refine:lighter")])
        buttons.append([InlineKeyboardButton("🎲 بدّل الاقتراحات", callback_data="mood_more")])
        buttons.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
        return await update.effective_message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))
    query = (update.effective_message.text or "").strip()
    # Episode intent in the query itself — «الوادي الحلقة 1 موسم 2»
    # names ONE exact episode: when that episode is in the store,
    # deliver IT (best quality) instead of landing on a picker. When
    # it is not, the normal search below still opens the series.
    _epq = parse_episode(query, "")
    if _epq and len((_epq.get("series") or "").strip()) >= 2:
        _ep_hit = _episode_query_hit(_epq)
        if _ep_hit:
            log_search(uid, query, 1)
            await update.effective_message.reply_text(
                f"📺 «{_epq['series']}» — الموسم {_epq['season']}، الحلقة {_epq['episode']}:")
            return await deliver_movie(update.effective_chat.id, _ep_hit["source_id"], _ep_hit["message_id"], context, uid)
    # Actor intent — «أفلام/أعمال/مسلسلات + اسم ممثل»: when the store's
    # posts name that actor, list HIS works (films and series) instead
    # of treating the words as a title or a genre wish.
    _aname = _actor_query_name(query)
    if _aname:
        _aworks = _actor_works(_aname)
        if _aworks:
            log_search(uid, query, 1)
            return await _present_actor_works(update, context, uid, _aname, _aworks)
    results = search_movies(query)
    # Exact title first — release tags (year/quality/source/group…) are
    # ignored, so a title copied from the storage post itself, like
    # «Dune Part Two 2024 480p», IS the stored «Dune Part Two 1080p»
    # and opens at once instead of being doubted with suggestions.
    q_group = _movie_group_key(query)
    exact = next(
        (r for r in results if q_group and _group_keys_match(_movie_group_key(r.get("title", "")), q_group)),
        None,
    )
    if exact:
        log_search(uid, query, 1)
        print(f"[SMART SEARCH] exact title query={query!r} matched={exact['title']!r}")
        return await deliver_movie(update.effective_chat.id, exact["source_id"], exact["message_id"], context, uid, direct=True)
    # A bare actor name (no exact title above): when the store's posts
    # name him in their cast and he has several works here, his works
    # list is the answer — the caption matches below would otherwise
    # scatter them into a look-alike pick list.
    _bname = _clean_request_title(query)
    if _bname and _actor_has_cast(_bname):
        _bworks = _actor_works(_bname)
        if len(_bworks) >= 2:
            log_search(uid, query, 1)
            return await _present_actor_works(update, context, uid, _bname, _bworks)
    # A confident fuzzy/caption match is delivered directly; spelling
    # suggestions are kept for weak or missing matches only, so they
    # can no longer override a movie the search already found.
    best = results[0] if results else None
    if best and (best.get("score", 0) >= 0.78 or best.get("typo")):
        # Ambiguity guard: in a crowded store, several DIFFERENT works can
        # score almost identically for one typed name, and auto-opening the
        # first hides the work the user meant behind a similar name
        # (reported 2026-11-21: an added series never appeared, a similar
        # film opened instead). An exact group match already returned
        # above, so here a close rival means "ask, don't guess": show the
        # top distinct works as a pick list.
        _rivals = [r for r in results[1:]
                   if not _same_work(r, best)
                   and r.get("score", 0) >= best.get("score", 0) - 0.04
                   and r.get("score", 0) >= 0.50]
        if _rivals:
            log_search(uid, query, 1)
            _pick, _pick_seen = [], set()
            for _r in results:
                _wk = _result_work_key(_r)
                if _wk in _pick_seen or any(_same_work(_r, _p) for _p in _pick):
                    continue
                _pick_seen.add(_wk)
                _t = _r["title"]
                if _r.get("is_episode"):
                    _ep = parse_episode(_r["title"], "")
                    if _ep:
                        _t = _ep["series"]
                _pick.append({**_r, "title": _t})
                if len(_pick) >= 6:
                    break
            return await update.effective_message.reply_text(
                tr(uid, "pick_exact"),
                reply_markup=title_suggestion_keyboard(_pick),
            )
        log_search(uid, query, 1)
        print(f"[SMART SEARCH] query={query!r} matched={best['title']!r} score={best.get('score', 0):.3f} typo={bool(best.get('typo'))}")
        return await deliver_movie(update.effective_chat.id, best["source_id"], best["message_id"], context, uid, direct=True)
    suggestions = suggest_similar_titles(query)
    if not results:
        # A bare actor name that no title matched: when the store's
        # posts name him in their cast (or several works mention him),
        # his works are the answer — ahead of spelling suggestions and
        # of «not found».
        _bname = _clean_request_title(query)
        _bworks = _actor_works(_bname) if _bname else []
        if _bworks and (_actor_has_cast(_bname) or len(_bworks) >= 2 or not suggestions):
            log_search(uid, query, 1)
            return await _present_actor_works(update, context, uid, _bname, _bworks)
    log_search(uid, query, 1 if suggestions else 0)
    if suggestions:
        return await update.effective_message.reply_text(
            tr(uid, "pick_exact"),
            reply_markup=title_suggestion_keyboard(suggestions),
        )
    if not results:
        # A genre/vibe query («أكشن») is a browse, not a missing title:
        # answer with the store's best of that kind instead of parking
        # a request for a genre word on the owner's desk (his order,
        # 2026-11-27). No last_failed_query is set, so the genre word
        # can never be filed as a request from here either.
        _picks = _genre_store_picks(query)
        if _picks:
            return await _present_genre_picks(update, context, uid, query, _picks)
        _ai_hits = await _ai_search_rescue(query, uid)
        if _ai_hits:
            log_search(uid, query, 1)
            _btns = []
            for _c in _ai_hits:
                _t, _cb = _trend_open(_c)
                _btns.append([InlineKeyboardButton(f"🎬 {_display_title(_t)[:44]}", callback_data=_cb)])
            _btns.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
            return await update.effective_message.reply_text(
                f"🤖 ما لكيت «{query}» بالاسم، بس الذكاء يقترح هاي الأعمال من المكتبة — إذا واحد منها المقصود دوسه:",
                reply_markup=InlineKeyboardMarkup(_btns))
        context.user_data["last_failed_query"] = query
        await _notify_owner_search_miss(context, uid, query)
        return await update.effective_message.reply_text(
            tr(uid, "no_results"),
            reply_markup=_request_this_kb())
    # Same genre rule at the weak-results exit: the query matched only
    # captions (a genre word lives in many plots — its hits land at the
    # single-word caption cap) and nothing is deliverable. A browse
    # gets the store's best of that kind; a near-miss TITLE keeps the
    # classic path — told apart by the top hit's title sharing no word
    # with the query at all.
    _top = results[0] if results else None
    _title_hit = bool(_top) and bool(set(_word_tokens(normalize(query))) & set(_word_tokens(normalize(_top["title"]))))
    if not _title_hit:
        _picks = _genre_store_picks(query)
        if _picks:
            return await _present_genre_picks(update, context, uid, query, _picks)
    _ai_hits = await _ai_search_rescue(query, uid)
    if _ai_hits:
        log_search(uid, query, 1)
        _btns = []
        for _c in _ai_hits:
            _t, _cb = _trend_open(_c)
            _btns.append([InlineKeyboardButton(f"🎬 {_display_title(_t)[:44]}", callback_data=_cb)])
        _btns.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
        return await update.effective_message.reply_text(
            f"🤖 ما لكيت «{query}» بالاسم، بس الذكاء يقترح هاي الأعمال من المكتبة — إذا واحد منها المقصود دوسه:",
            reply_markup=InlineKeyboardMarkup(_btns))
    context.user_data["last_failed_query"] = query
    await _notify_owner_search_miss(context, uid, query)
    return await update.effective_message.reply_text(
        tr(uid, "no_sure"),
        reply_markup=_request_this_kb())

def _series_fp_matches(fp, source_id=None):
    """Titles of every stored post sharing this series fingerprint."""
    if source_id:
        rows = db.execute("SELECT title FROM messages WHERE source_id=?", (source_id,)).fetchall()
    else:
        rows = db.execute("SELECT title FROM messages").fetchall()
    return [r[0] for r in rows if _series_fingerprint(r[0]) == fp]


def _series_fix_page():
    rows = []
    try:
        rows = db.execute("SELECT id, fingerprint, series FROM series_overrides ORDER BY id").fetchall()
    except Exception:
        rows = []
    counts = {}
    for r in db.execute("SELECT title FROM messages").fetchall():
        fp = _series_fingerprint(r[0])
        counts[fp] = counts.get(fp, 0) + 1
    lines = ["📺 تصحيح مسلسل",
             "",
             "للمسلسلات اللي البوت ما يفهم تسميتها وحده. طريقتان:",
             "١. حوّل لي أي منشور حلقة من قناة المخزن (وأنت بهذا القسم).",
             "٢. أو اضغط «✍️ تسجيل باسم أكتبه» واكتب اسم المسلسل مثل ما يظهر بالعناوين.",
             "بعدها البوت يعامل كل منشور بنفس التسمية كحلقة من هذا المسلسل، ورقم الحلقة يقراه من المنشور نفسه."]
    buttons = [[InlineKeyboardButton("✍️ تسجيل باسم أكتبه", callback_data="sfix_byname")]]
    if rows:
        lines.append("")
        lines.append("المسجلة حاليًا:")
        for r in rows:
            lines.append(f"• {r['series']} — {counts.get(r['fingerprint'], 0)} منشور")
            buttons.append([InlineKeyboardButton(f"❌ حذف «{r['series'][:24]}»", callback_data=f"sfix_del:{r['id']}")])
    buttons.append([InlineKeyboardButton("⬅️ رجوع", callback_data="admin_home")])
    return "\n".join(lines), InlineKeyboardMarkup(buttons)


def _series_fix_confirm_text(pending, samples, count):
    lines = [f"📺 تسجيل مسلسل: «{pending['name']}»",
             f"المنشورات اللي راح تنحسب حلقات منه: {count}"]
    if samples:
        lines.append("")
        lines.append("أمثلة عليها:")
        for t in samples:
            lines.append(f"• {str(t)[:60]}")
    lines.append("")
    lines.append("تأكد الأمثلة كلها من نفس المسلسل — أي فلم بنفس الاسم وبرقم (مثل «الاسم 2») راح ينحسب حلقة منه.")
    return "\n".join(lines)


def _series_fix_confirm_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ سجّل", callback_data="sfix_confirm")],
        [InlineKeyboardButton("✏️ غيّر الاسم", callback_data="sfix_rename")],
        [InlineKeyboardButton("⬅️ إلغاء", callback_data="series_fix")],
    ])


async def _series_fix_forward(update, context):
    """A forwarded storage post while «تصحيح مسلسل» is open: build a
    registration from this one example. True when the message was one."""
    uid = update.effective_user.id if update.effective_user else None
    if not uid or not is_admin(uid) or not context.user_data.get("series_fix_wait"):
        return False
    msg = update.effective_message
    origin = getattr(msg, "forward_origin", None)
    chat = getattr(origin, "chat", None) or getattr(msg, "forward_from_chat", None)
    fmid = getattr(origin, "message_id", None) or getattr(msg, "forward_from_message_id", None)
    if chat is None and fmid is None:
        return False
    if not chat or not fmid:
        await msg.reply_text("ما قدرت أقرأ مصدر هاي التحويلة — حوّل منشورًا من قناة مخزن مباشرة.")
        return True
    src = db.execute("SELECT * FROM sources WHERE bot_chat_id=?", (int(chat.id),)).fetchone()
    if not src:
        await msg.reply_text("هاي القناة مو من قنوات المخزن المسجلة عندي.")
        return True
    row = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?",
                     (src["source_id"], int(fmid))).fetchone()
    if not row:
        await msg.reply_text("هذا المنشور مو مفهرس عندي بعد — جرّب منشورًا آخر.")
        return True
    context.user_data.pop("series_fix_wait", None)
    fp = _series_fingerprint(row["title"])
    matches = _series_fp_matches(fp, src["source_id"])
    mk = _episode_marker(row["title"])
    guess = _clean_series_prefix(row["title"][:mk[0].start()]) if mk else ""
    if not guess and mk:
        guess = _clean_series_suffix(row["title"][mk[0].end():])
    if not guess:
        guess = fp
    context.user_data["series_fix_pending"] = {"fp": fp, "name": guess}
    await msg.reply_text(
        _series_fix_confirm_text(context.user_data["series_fix_pending"], matches[:5], len(matches)),
        reply_markup=_series_fix_confirm_kb())
    return True


async def _poster_prep_description(name):
    """Best description for a poster-prep reply: the store's own synopsis
    when the named work is indexed; otherwise Wikipedia (Arabic first),
    then the AI writer when a key exists. '' when nothing real is found —
    the supervisor is told plainly instead of getting an invented text."""
    caption = ""
    hit = _named_title_hit(name)
    if hit:
        row = db.execute("SELECT caption FROM messages WHERE source_id=? AND message_id=?",
                         (hit["source_id"], hit["message_id"])).fetchone()
        caption = (row["caption"] if row else "") or ""
    if caption:
        story = _extract_caption_fields(caption).get("story") or _clean_caption_description(caption, name)
        if story:
            if _arabic_ratio(story) < 0.3:
                ar = await asyncio.to_thread(_translate_to_arabic_sync, story)
                if ar and _arabic_ratio(ar) >= 0.3:
                    story = ar
            return story[:1500]
    try:
        wiki = await asyncio.to_thread(_fetch_wiki_summary_sync, name)
    except Exception:
        wiki = None
    if wiki:
        wtext, wlang, _page = wiki
        if wlang == "ar":
            return wtext[:1500]
        ar = await asyncio.to_thread(_translate_to_arabic_sync, wtext)
        if ar and _arabic_ratio(ar) >= 0.3:
            return ar[:1500]
    try:
        year_m = re.search(r"\b(19\d{2}|20\d{2})\b", name)
        ai = await asyncio.to_thread(_fetch_ai_description_sync, name,
                                     year_m.group(1) if year_m else "",
                                     _detect_genres(name), {})
        if ai:
            return ai[:1500]
    except Exception:
        pass
    return ""


async def _build_work_link(context, source_id, message_id):
    """(text, entities, keyboard) carrying this work's direct deep link,
    tap-to-copy — or None when the post is gone or the bot username is
    unknown. A series anchor displays the series name; the link itself
    opens the work in the bot (a series lands on its seasons page)."""
    row = db.execute("SELECT title, caption FROM messages WHERE source_id=? AND message_id=?",
                     (source_id, message_id)).fetchone()
    if not row:
        return None
    username = await _bot_username(context)
    if not username:
        return None
    ep = parse_episode(row["title"], row["caption"] or "")
    disp = ep["series"] if ep else row["title"]
    if not ep:
        # A published link should carry the clean work name, not one
        # copy's release tag («مطاردة الليل 720p» -> «مطاردة الليل»).
        _q = detect_quality(row["title"])
        if _q:
            _clean = re.sub(r"\s+", " ", re.sub(re.escape(_q), "", disp, flags=re.IGNORECASE))
            _clean = re.sub(r"[\s\-\u2013\u2014_\.]+$", "", _clean).strip()
            if _clean:
                disp = _clean
    deep = f"https://t.me/{username}?start=get_{source_id}_{message_id}"
    text = (f"🔗 رابط «{disp}» المباشر:\n{deep}\n\n"
            "دوس الرابط حتى تنسخه، والصقه بمنشور قناتك — أي مستخدم يدوسه يدخل للعمل نفسه بالبوت مباشرة"
            + (" (المسلسل يفتح على مواسمه وحلقاته)." if ep else "."))
    idx = text.index(deep)
    ents = [MessageEntity(type="code", offset=_u16len(text[:idx]), length=_u16len(deep))]
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 عمل ثاني", callback_data="work_link")],
        [InlineKeyboardButton("⬅️ لوحة الإدارة", callback_data="admin_home")]])
    return text, ents, kb


async def _poster_prep_photo(update, context):
    """Poster-prep tool (his request, 2026-11-26): a supervisor who armed
    «🖼 تجهيز بوستر للنشر» sends a poster photo with the film's name as
    its caption; the bot answers with THE POSTER ITSELF carrying the
    ready-to-publish text as its caption — the name tap-to-copy (code
    entity), the description plain under it, fetched (store ->
    Wikipedia -> AI) when the work itself has none. (v101, his
    correction 2026-12-12: «يعطي بس نص ما يعطي نص وبوستر» — text
    alone was not enough; poster + text, one forwardable post.)"""
    uid = update.effective_user.id if update.effective_user else None
    if not uid or not is_admin(uid) or not context.user_data.get("poster_prep_wait"):
        return False
    msg = update.effective_message
    photos = getattr(msg, "photo", None) or []
    if not photos:
        return False
    caption = (getattr(msg, "caption", None) or "").strip()
    name = _clean_request_title(caption.splitlines()[0]) if caption else ""
    if not name:
        await msg.reply_text("اكتب اسم الفلم بكابشن الصورة — الاسم هو اللي يصير نسخ بدوسة بالرد الجاهز.")
        return True
    context.user_data.pop("poster_prep_wait", None)
    desc = await _poster_prep_description(name)
    # Screenshot layout (owner 2026-12-30): فيلم: الاسم (السنة) /
    # التقييم / النوع #هاشتاغ / القصة / للمشاهدة ادخل للبوت، and the
    # film itself is pulled from the store for the direct watch link.
    hit = _named_title_hit(name)
    store_cap = ""
    if hit:
        _r = db.execute("SELECT caption FROM messages WHERE source_id=? AND message_id=?",
                        (hit["source_id"], hit["message_id"])).fetchone()
        store_cap = (_r[0] if _r else "") or ""
    _year_m = re.search(r"\b(19\d{2}|20\d{2})\b", name + " " + store_cap)
    _rate_m = re.search(r"(?:التقييم|⭐)\s*:?\s*(\d+(?:\.\d+)?)", store_cap + " " + caption)
    _gm = re.search(r"النوع\s*:\s*(.+)", store_cap)
    _genres = [g.strip(" #•·") for g in re.split(r"[•·,،/]", _gm.group(1)) if g.strip(" #•·")][:3] if _gm else _detect_genres(store_cap + " " + name)
    _lines = [f"🎬 فيلم : {name}" + (f"\n( {_year_m.group(1)} )" if _year_m else "")]
    if _rate_m:
        _lines.append(f"⭐ التقييم: {_rate_m.group(1)}")
    if _genres:
        _lines.append("📺 النوع: " + " • ".join("#" + g.replace(" ", "_") for g in _genres[:3]))
    _lines.append("📁 القصة:")
    _lines.append(desc if desc else "(ما لكيت وصفًا جاهزًا لهذا العمل — أضف الوصف بنفسك قبل النشر.)")
    _lines.append("🎬 للمشاهدة : ادخل للبوت لعرض الفيلم ⬇️")
    text = "\n".join(_lines)
    photo_id = getattr(photos[-1], "file_id", None)
    context.user_data["poster_ready"] = {"name": name, "text": text, "photo_id": photo_id,
                                         "hit": (hit["source_id"], hit["message_id"]) if hit else None}
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 انشره بالقناة", callback_data="poster_publish", style="success")],
        [InlineKeyboardButton("📺 تحديد قناة النشر", callback_data="poster_set_channel")],
        [InlineKeyboardButton("🖼 جهّز منشور ثاني", callback_data="poster_prep")],
        [InlineKeyboardButton("⬅️ لوحة الإدارة", callback_data="admin_home")]])
    # Telegram caps photo captions at 1024 chars: a longer description
    # rides as a follow-up text under the poster so nothing is cut.
    if photo_id and _u16len(text) <= 1024:
        nt, ents = _with_title_copy_entity(text, name)
        await context.bot.send_photo(update.effective_chat.id, photo=photo_id,
                                     caption=nt, caption_entities=ents, reply_markup=kb)
    elif photo_id:
        nt, ents = _with_title_copy_entity(f"🎬 {name}", name)
        await context.bot.send_photo(update.effective_chat.id, photo=photo_id,
                                     caption=nt, caption_entities=ents)
        await context.bot.send_message(update.effective_chat.id, desc, reply_markup=kb)
    else:
        nt, ents = _with_title_copy_entity(text, name)
        await context.bot.send_message(update.effective_chat.id, nt, entities=ents, reply_markup=kb)
    return True


async def _manual_add_forward(update, context):
    """A post sent to the bot while «إضافة عمل يدويًا» is open: copy it
    into the FIRST storage channel, where the reader indexes it like
    any other store post. The supervisor gets back what the bot
    understood — a film, or a series episode with season/episode.
    True when the message was consumed."""
    uid = update.effective_user.id if update.effective_user else None
    if not uid or not is_admin(uid) or not context.user_data.get("manual_add_wait"):
        return False
    if not has_perm(uid, "sources"):
        return False
    msg = update.effective_message
    src = db.execute("SELECT * FROM sources ORDER BY source_id LIMIT 1").fetchone()
    if not src:
        context.user_data.pop("manual_add_wait", None)
        await msg.reply_text("ما عندك أي قناة مخزن مسجلة بعد — أضف مصدرًا أولًا.")
        return True
    try:
        await context.bot.copy_message(chat_id=src["bot_chat_id"], from_chat_id=msg.chat_id, message_id=msg.message_id)
    except Exception as exc:
        await msg.reply_text(f"ما قدرت أنشره بالمخزن — تأكد أن البوت مشرف بقناة «{src['title']}» وبيه صلاحية نشر. ({type(exc).__name__})")
        return True
    context.user_data.pop("manual_add_wait", None)
    caption = getattr(msg, "caption", "") or ""
    media = getattr(msg, "video", None) or getattr(msg, "document", None)
    fname = (getattr(media, "file_name", "") or "") if media else ""
    title_guess = ""
    for line in caption.splitlines():
        if line.strip():
            title_guess = line.strip()
            break
    if not title_guess and fname:
        title_guess = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", fname).replace("_", " ").replace(".", " ").strip()
    ep = parse_episode(title_guess, caption) if title_guess else None
    if ep:
        verdict = f"انفهم كمسلسل «{ep['series']}» — الموسم {ep['season']}، الحلقة {ep['episode']}"
    elif title_guess:
        verdict = f"انفهم كفلم «{title_guess[:60]}»"
    else:
        verdict = "انحفظ، بس بدون عنوان واضح — البحث عنه يصير أصعب؛ الأفضل منشور بكابشن يحمل الاسم"
    await msg.reply_text(
        f"✅ انحفظ بالمخزن «{src['title']}» وينفهرس هسه.\n{verdict}.\nيظهر بالبحث خلال لحظات.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("➕ أضف واحدًا آخر", callback_data="manual_add")],
                                           [InlineKeyboardButton("⬅️ لوحة الإدارة", callback_data="admin_home")]]))
    return True


async def series_fix_media_handler(update, context):
    if await _manual_add_forward(update, context):
        return
    await _series_fix_forward(update, context)


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    # Buttons pressed inside a group/channel: stay silent (no spam).
    if q.message is not None and getattr(getattr(q.message, "chat", None), "type", "private") != "private":
        try:
            await q.answer()
        except Exception:
            pass
        return
    data = q.data or ""
    uid = q.from_user.id
    # Keep everyone who interacts with the bot in the broadcast recipient list.
    register_user(uid, getattr(q.from_user, "username", None))
    if is_banned(uid, getattr(q.from_user, "username", None)):
        return await q.answer("🚫 أنت محظور من استخدام هذا البوت.", show_alert=True)
    _CUR_LANG.set(L(uid))

    # The verification branch needs its own callback answer so it can display
    # a real alert; all other callback actions are acknowledged here.
    if data != "check_subscription":
        await q.answer()

    if data == "check_subscription":
        if await check_subscription(uid, context):
            await q.answer("✅ تم التحقق من اشتراكك بنجاح.")
            return await q.edit_message_text(
                tr(uid, "check_ok"),
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔎 بحث عن فلم أم مسلسل", callback_data="user_search")],
                    [InlineKeyboardButton("🏠 القائمة الرئيسية", callback_data="user_menu")],
                ]),
            )
        await q.answer(
            tr(uid, "check_fail"),
            show_alert=True,
        )
        # Re-show channel links and the retry button in the chat.
        await subscription_prompt(q.message.chat_id, context)
        return
    if data in ("lang_ar", "lang_en"):
        set_lang(uid, "en" if data == "lang_en" else "ar")
        _CUR_LANG.set(L(uid))
        return await q.message.reply_text(_welcome_text(uid), reply_markup=user_menu_kb(uid))
    if data == "lang_menu":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar", style="primary")],
            [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en", style="success")]])
        return await q.message.reply_text(_T["picker"]["ar"], reply_markup=kb)
    if data.startswith("remaining_movies:"):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        try:
            _, sid, mid, *_ = data.split(":")
            await send_movie_parts(q.message.chat_id, int(sid), int(mid), context, uid, continuation=True)
        except Exception as exc:
            print(f"[MOVIE PART CALLBACK ERROR] {exc!r}")
            await q.message.reply_text("تعذر إرسال بقية الأجزاء. راجع سجل تشغيل البوت لمعرفة السبب.")
        return
    if data.startswith(("series_episodes:", "all_episodes:", "remaining_episodes:")):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        try:
            parts = data.split(":")
            action, sid, mid = parts[0], int(parts[1]), int(parts[2])
            if action == "series_episodes":
                await send_episode_list(q.message.chat_id, sid, mid, context, uid)
            elif action == "remaining_episodes":
                offset = int(parts[3]) if len(parts) > 3 else 8
                await send_all_episodes(q.message.chat_id, sid, mid, context, uid, offset)
            else:
                await send_all_episodes(q.message.chat_id, sid, mid, context, uid, 0)
        except Exception as exc:
            print(f"[EPISODE CALLBACK ERROR] {exc!r}")
            await q.message.reply_text("تعذر تحميل الحلقات. تأكد من فهرسة منشورات المسلسل.")
        return
    if data.startswith(("series_seasons:", "season_pick:", "ep_pick:", "ep_quality:", "ep_quality_all:", "season_all:", "ep_resend:")):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        try:
            parts = data.split(":")
            action_p, sid_p, mid_p = parts[0], int(parts[1]), int(parts[2])
            if action_p == "series_seasons":
                await send_series_picker(q.message.chat_id, sid_p, mid_p, context, uid)
            elif action_p == "season_pick":
                await send_season_picker(q.message.chat_id, sid_p, mid_p, context, int(parts[3]), uid)
            elif action_p == "ep_pick":
                await pick_episode(q.message.chat_id, sid_p, mid_p, context, int(parts[3]), int(parts[4]), uid)
            elif action_p == "ep_quality":
                await _send_single_episode_copy(q.message.chat_id, sid_p, mid_p, context, uid)
            elif action_p == "ep_resend":
                await _send_single_episode_copy(q.message.chat_id, sid_p, mid_p, context, uid, force=True)
            elif action_p == "ep_quality_all":
                _eps = [e for e in find_series_episodes(sid_p, mid_p)
                        if e["season"] == int(parts[3]) and e["episode"] == int(parts[4])]
                for _e in _eps:
                    if _episode_quality_delivered(uid, _e):
                        continue
                    await _send_single_episode_copy(q.message.chat_id, _e["source_id"], _e["message_id"], context, uid)
            elif action_p == "season_all":
                await send_season_episodes(q.message.chat_id, sid_p, mid_p, context, int(parts[3]), uid)
        except Exception as exc:
            print(f"[PICKER CALLBACK ERROR] {exc!r}")
            await q.message.reply_text("تعذر فتح هذا الاختيار.")
        return
    if data.startswith("quality_all:"):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        try:
            _, _sid, _mid = data.split(":")
            _copies = quality_copies(int(_sid), int(_mid))
            _key = _movie_group_key(_copies[0][1]["title"]) if _copies else ""
            _sent = _skipped = 0
            for _q, _r in _copies:
                if _movie_quality_delivered(uid, _key, _q, (_r["source_id"], _r["message_id"])):
                    _skipped += 1
                    continue
                await send_original(q.message.chat_id, _r["source_id"], _r["message_id"], context, uid)
                _sent += 1
            if _sent and _skipped:
                await context.bot.send_message(q.message.chat_id, f"📦 انرسلت {_sent} دقة جديدة، وتخطّيت {_skipped} وصلوك من قبل.", reply_markup=user_menu_kb(uid))
            elif _sent:
                await context.bot.send_message(q.message.chat_id, "📦 انرسلت كل الدقات المتوفرة.", reply_markup=user_menu_kb(uid))
            elif _skipped:
                await context.bot.send_message(q.message.chat_id, "كل الدقات وصلوك من قبل — ما انرسل شي جديد.", reply_markup=user_menu_kb(uid))
        except Exception: await q.message.reply_text(tr(uid, "gone"))
        return
    if data.startswith("similar:"):
        try:
            _, s_sid, s_mid = data.split(":")
            s_sid, s_mid = int(s_sid), int(s_mid)
        except Exception:
            return await q.answer("زر غير صالح.", show_alert=True)
        s_row = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (s_sid, s_mid)).fetchone()
        if not s_row:
            return await q.answer(tr(uid, "gone"), show_alert=True)
        s_ep = parse_episode(s_row["title"], s_row["caption"] or "")
        s_disp = s_ep["series"] if s_ep else s_row["title"]
        if not s_ep:
            _q = detect_quality(s_row["title"])
            if _q:
                _clean = re.sub(r"\s+", " ", re.sub(re.escape(_q), "", s_disp, flags=re.IGNORECASE))
                _clean = re.sub(r"[\s\-\u2013\u2014_\.]+$", "", _clean).strip()
                if _clean:
                    s_disp = _clean
        cands = _similar_works(s_sid, s_mid, limit=8)
        reasons = {}
        if cands:
            _ai = await _similar_ai_rerank(s_row, cands, limit=6)
            if _ai:
                cands, reasons = _ai
        if not cands:
            return await q.message.reply_text(f"🎬 ما لكيت أعمال مشابهة لـ«{s_disp}» بالمخزن بعد — المكتبة تنمو، جرّب بعدين.", reply_markup=user_menu_kb(uid))
        lines = [f"🎬 أعمال مشابهة لـ«{s_disp}»:"]
        btns = []
        for i, c in enumerate(cands[:6], 1):
            _t, _cb = _trend_open(c)
            _why = reasons.get(f"{c['source_id']}:{c['message_id']}") or c.get("why") or ""
            lines.append(f"{i}. {_t}" + (f" — {_why}" if _why else ""))
            btns.append([InlineKeyboardButton(f"🎬 {_t[:44]}", callback_data=_cb)])
        btns.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
        return await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(btns))
    if data in ("ban_users", "ban_user_prompt", "unban_user_prompt", "ban_list"):
        if not is_owner(uid):
            return await q.answer("للمالك فقط.", show_alert=True)
        if data == "ban_list":
            rows_b = db.execute("SELECT user_id, username, banned_at FROM banned_users ORDER BY banned_at DESC LIMIT 50").fetchall()
            if not rows_b:
                text_b = "🚫 قائمة المحظورين فارغة."
            else:
                lines_b = ["🚫 المحظورون:"]
                for r_b in rows_b:
                    who_b = ("@" + r_b[1]) if r_b[1] else "بدون يوزر"
                    lines_b.append(f"• {who_b} — {r_b[0] or '؟'}")
                text_b = "\n".join(lines_b)
            return await q.message.reply_text(text_b, reply_markup=main_admin_kb(True))
        if data == "ban_users":
            kb_b = InlineKeyboardMarkup([
                [InlineKeyboardButton("🚫 حظر بيوزر", callback_data="ban_user_prompt")],
                [InlineKeyboardButton("✅ رفع حظر بيوزر", callback_data="unban_user_prompt")],
                [InlineKeyboardButton("📋 قائمة المحظورين", callback_data="ban_list")],
                [InlineKeyboardButton("⬅️ رجوع", callback_data="admin_home")]])
            return await q.message.reply_text("🚫 حظر مستخدمين — اختر:", reply_markup=kb_b)
        context.user_data["admin_action"] = "ban_user" if data == "ban_user_prompt" else "unban_user"
        verb_b = "حظره" if data == "ban_user_prompt" else "رفع الحظر عنه"
        return await q.message.reply_text(f"أرسل يوزر المستخدم اللي تريد {verb_b} مثل @username (أو الآيدي الرقمي):")
    if data.startswith("report_broken:"):
        # A viewer flags a delivered work as broken. The report is
        # stored once per (work, user); the owner and every supervisor
        # are notified — the first 5 reports per work, the rest only
        # raise the count so a popular broken work cannot spam them.
        try:
            _, r_sid, r_mid = data.split(":")
            r_sid, r_mid = int(r_sid), int(r_mid)
        except Exception:
            return await q.answer("زر غير صالح.", show_alert=True)
        r_row = db.execute("SELECT title FROM messages WHERE source_id=? AND message_id=?", (r_sid, r_mid)).fetchone()
        if not r_row:
            return await q.answer(tr(uid, "gone"), show_alert=True)
        if not is_admin(uid) and _reports_today_count(uid) >= 2:
            return await q.answer("وصلت حد البلاغات اليومي: بلاغين بس باليوم. جرّب باجر.", show_alert=True)
        cur = db.execute("INSERT OR IGNORE INTO broken_reports(source_id,message_id,reporter_id,created_at) VALUES(?,?,?,?)",
                         (r_sid, r_mid, uid, datetime.now(timezone.utc).isoformat()))
        db.commit()
        if not cur.rowcount:
            return await q.answer(tr(uid, "report_dup"), show_alert=True)
        r_total = db.execute("SELECT COUNT(*) FROM broken_reports WHERE source_id=? AND message_id=?", (r_sid, r_mid)).fetchone()[0]
        if r_total <= 5:
            r_src = source_by_id(r_sid)
            r_store = (r_src["title"] if r_src else "") or "؟"
            r_name = (getattr(q.from_user, "first_name", "") or "").strip()
            r_uname = getattr(q.from_user, "username", None)
            r_who = (r_name + (f" (@{r_uname})" if r_uname else "") + f" — {uid}").strip()
            await notify_admins(context.bot,
                f"🎬 بلاغ: عمل لا يعمل\nالعمل: «{r_row['title']}»\nالمخزن: {r_store}\nالمُبلّغ: {r_who}\nعدد بلاغات هذا العمل: {r_total}")
        return await q.answer(tr(uid, "report_thanks"), show_alert=True)
    if data.startswith("quality:"):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        try: _,sid,mid=data.split(":"); await send_original(q.message.chat_id,int(sid),int(mid),context,uid)
        except Exception: await q.message.reply_text(tr(uid, "gone"))
        return
    if data.startswith("open:"):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        try: _,sid,mid=data.split(":"); await deliver_movie(q.message.chat_id,int(sid),int(mid),context,uid)
        except Exception: await q.message.reply_text("تعذر فتح النتيجة.")
        return
    if data in ("user_menu", "how_to_use", "user_search", "user_request", "recent_watched", "my_favorites", "vip_info", "vip_buy", "support_menu", "support_report", "lang_menu", "trending_now", "points_page", "redeem_menu", "daily_bonus", "leaderboard") or data.startswith("favorite:") or data.startswith("redeem:"):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        if data == "user_menu":
            return await q.message.reply_text(tr(uid, "user_menu_title"), reply_markup=user_menu_kb(uid))
        if data == "how_to_use":
            return await q.message.reply_text(tr(uid, "guide"), reply_markup=user_menu_kb(uid))
        if data == "points_page":
            me = await context.bot.get_me()
            link = f"https://t.me/{me.username}?start=ref_{uid}"
            share_url = "https://t.me/share/url?url=" + urllib.parse.quote(link, safe="") + "&text=" + urllib.parse.quote(tr(uid, "wish_ask") if False else ("شاهد أفلام ومسلسلات مجانًا بهذا البوت 🎬" if L(uid) == "ar" else "Watch movies and series for free with this bot 🎬"))
            bredeem = "🎁 Redeem points for VIP" if L(uid) == "en" else "🎁 استبدال نقاطي بـVIP"
            bshare = "📤 Share my invite link" if L(uid) == "en" else "📤 مشاركة رابط الدعوة"
            kb_p = InlineKeyboardMarkup([
                [InlineKeyboardButton(bredeem, callback_data="redeem_menu")],
                [InlineKeyboardButton("🎁 مكافأة اليوم", callback_data="daily_bonus")],
                [InlineKeyboardButton("🏆 المتصدرون", callback_data="leaderboard")],
                [InlineKeyboardButton(bshare, url=share_url)],
                [InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")]])
            return await q.message.reply_text(
                tr(uid, "points_page", points=get_points(uid), invites=invite_count(uid), per=REF_POINTS_PER_INVITE, link=link),
                reply_markup=kb_p)
        if data == "daily_bonus":
            claimed, balance = claim_daily_bonus(uid)
            if claimed:
                return await q.message.reply_text(
                    f"🎁 أخذت مكافأة اليوم: +{DAILY_BONUS_POINTS} نقاط!\nرصيدك الآن: {balance} نقطة. ارجع باجر — مكافأة جديدة بانتظارك.",
                    reply_markup=user_menu_kb(uid))
            return await q.message.reply_text(
                f"✅ أخذت مكافأة اليوم أصلًا. رصيدك: {balance} نقطة — ارجع باجر.",
                reply_markup=user_menu_kb(uid))
        if data == "leaderboard":
            txt_l = await _leaderboard_text(context, uid)
            return await q.message.reply_text(
                txt_l,
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ رجوع", callback_data="points_page")]]))
        if data == "redeem_menu":
            if L(uid) == "en":
                b7 = f"🎁 7 VIP days — {REF_POINTS_7D} pts"
                b30 = f"🎁 30 VIP days — {REF_POINTS_30D} pts"
            else:
                b7 = f"🎁 ٧ أيام VIP — {REF_POINTS_7D} نقطة"
                b30 = f"🎁 ٣٠ يوم VIP — {REF_POINTS_30D} نقطة"
            kb_r = InlineKeyboardMarkup([
                [InlineKeyboardButton(b7, callback_data="redeem:7")],
                [InlineKeyboardButton(b30, callback_data="redeem:30")],
                [InlineKeyboardButton("⬅️ رجوع", callback_data="points_page")]])
            return await q.message.reply_text(
                tr(uid, "redeem_menu", points=get_points(uid), c7=REF_POINTS_7D, c30=REF_POINTS_30D),
                reply_markup=kb_r)
        if data.startswith("redeem:"):
            days = 7 if data == "redeem:7" else 30
            cost = REF_POINTS_7D if days == 7 else REF_POINTS_30D
            if not spend_points(uid, cost):
                return await q.answer(tr(uid, "redeem_poor", points=get_points(uid), cost=cost), show_alert=True)
            grant_vip(uid, days)
            exp = vip_expiry(uid)
            if get_setting("notify_vip", "1") == "1":
                await notify_admins(context.bot,
                    f"⭐ تفعيل VIP بالنقاط!\nالمستخدم: {uid}\nاستبدل {cost} نقطة بـ{days} أيام VIP — الاشتراك حتى {(str(exp)[:10] if exp else '')}.")
            return await q.answer(tr(uid, "redeem_ok", cost=cost, days=days, date=(str(exp)[:10] if exp else "")), show_alert=True)
        if data == "trending_now":
            rows = trending_items()
            picks, reasons = await ai_trend_section(L(uid))
            if not rows and not picks:
                return await q.message.reply_text(tr(uid, "trending_empty"), reply_markup=user_menu_kb(uid))
            lines, buttons = [], []
            if rows:
                lines.append(tr(uid, "trending_head"))
                for i, r in enumerate(rows, 1):
                    _t_title, _t_cb = _trend_open(r)
                    lines.append(f"{i}. 🎬 {_t_title[:52]}  👁 {r['c']}")
                    buttons.append([InlineKeyboardButton(f"🎬 {_t_title[:44]}", callback_data=_t_cb)])
            if picks:
                lines.append("")
                lines.append(tr(uid, "trend_ai_head" if reasons else "trend_searched_head"))
                have_p = {(r["source_id"], r["message_id"]) for r in rows}
                shown_p = 0
                for r in picks:
                    if (r["source_id"], r["message_id"]) in have_p:
                        continue
                    shown_p += 1
                    rsn = reasons.get(f"{r['source_id']}:{r['message_id']}")
                    _p_title, _p_cb = _trend_open(r)
                    lines.append(f"🔥 🎬 {_p_title[:52]}" + (f" — {rsn}" if rsn else ""))
                    buttons.append([InlineKeyboardButton(f"🔥 {_p_title[:44]}", callback_data=_p_cb)])
                if not shown_p:
                    lines = lines[:-2] if lines[-2] == "" else lines
            buttons.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
            return await q.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))
        if data == "user_search":
            return await q.message.reply_text(tr(uid, "search_prompt"))
        if data == "user_request":
            allowed_r, remaining_r = _request_quota_state(uid)
            if not allowed_r:
                return await q.message.reply_text("📩 وصلت حد الطلبات لهذا الأسبوع — الخطة المجانية طلبان كل أسبوع، وتتجدد يوم الاثنين.\n⭐ مشتركو VIP طلباتهم بلا حدود.", reply_markup=_vip_only_kb())
            context.user_data["awaiting_request"] = True
            extra_r = "" if remaining_r is None else f"\n📩 تبقى لك {remaining_r} من طلبات هذا الأسبوع."
            return await q.message.reply_text(tr(uid, "request_prompt") + extra_r)
        if data == "vip_info":
            exp = vip_expiry(uid)
            if is_vip(uid) and exp:
                status = tr(uid, "vip_status_active", date=exp[:10])
            elif is_vip(uid):
                status = tr(uid, "vip_status_admin")
            else:
                status = tr(uid, "vip_status_free")
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(f"💳 اشترك بـ {VIP_PRICE_STARS} نجمة / {VIP_DAYS} يوم", callback_data="vip_buy")],
                [InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")]])
            return await q.message.reply_text(
                tr(uid, "vip_info", status=status, price=VIP_PRICE_STARS, days=VIP_DAYS),
                reply_markup=kb)
        if data == "vip_buy":
            try:
                await context.bot.send_invoice(
                    chat_id=q.message.chat_id,
                    title=tr(uid, "vip_invoice_title"),
                    description=tr(uid, "vip_invoice_desc", days=VIP_DAYS),
                    payload="vip_monthly",
                    currency="XTR",
                    prices=[LabeledPrice(tr(uid, "vip_price_label", days=VIP_DAYS), VIP_PRICE_STARS)])
                return await q.answer("أرسلت لك فاتورة الاشتراك ⭐")
            except Exception as exc:
                print(f"[VIP INVOICE] {exc!r}")
                return await q.message.reply_text(tr(uid, "vip_invoice_error"))
        if data == "support_menu":
            if not is_vip(uid):
                return await q.message.reply_text("🆘 الدعم صار لمشتركي VIP فقط ⭐", reply_markup=_vip_only_kb())
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("🎬 طلب فلم أو مسلسل", callback_data="user_request")],
                [InlineKeyboardButton("⚠️ الإبلاغ عن مشكلة", callback_data="support_report")],
                [InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")]])
            body_s = tr(uid, "support_menu_body") + (("\n\n" + tr(uid, "support_vip_note")) if is_vip(uid) else "")
            return await q.message.reply_text(body_s, reply_markup=kb)
        if data == "support_report":
            if not is_vip(uid):
                return await q.message.reply_text("🆘 الدعم صار لمشتركي VIP فقط ⭐", reply_markup=_vip_only_kb())
            context.user_data["awaiting_support"] = True
            return await q.message.reply_text(tr(uid, "support_report_prompt"))
        if data.startswith("favorite:"):
            try:
                _, sid, mid = data.split(":")
                sid, mid = int(sid), int(mid)
                row = db.execute("SELECT 1 FROM messages WHERE source_id=? AND message_id=?", (sid, mid)).fetchone()
                if not row: return await q.message.reply_text(tr(uid, "gone"))
                added = toggle_favorite(uid, sid, mid)
                return await q.message.reply_text(tr(uid, "fav_added") if added else tr(uid, "fav_removed"), reply_markup=user_menu_kb())
            except Exception:
                return await q.message.reply_text(tr(uid, "fav_error"))
        if data == "recent_watched":
            rows = user_saved_items(uid, "watch_history", 10)
            if not rows: return await q.message.reply_text(tr(uid, "hist_empty"), reply_markup=user_menu_kb())
            return await q.message.reply_text(tr(uid, "hist_head"), reply_markup=saved_items_kb(rows, "recent"))
        if data == "my_favorites":
            rows = user_saved_items(uid, "favorites", 20)
            if not rows: return await q.message.reply_text(tr(uid, "fav_empty"), reply_markup=user_menu_kb())
            return await q.message.reply_text(tr(uid, "fav_head"), reply_markup=saved_items_kb(rows, "favorite", await _bot_username(context)))
    if data in ("my_series", "mood_ask", "mood_more", "request_this", "req_register_anyway") or data.startswith("alert_toggle:") or data.startswith("movie_desc:") or data.startswith("mood_refine:"):
        if not await check_subscription(uid, context):
            await subscription_prompt(q.message.chat_id, context); return
        if data.startswith("movie_desc:"):
            try:
                _, d_sid, d_mid = data.split(":")
                d_sid, d_mid = int(d_sid), int(d_mid)
            except Exception:
                return await q.message.reply_text("زر غير صالح.")
            d_row = db.execute("SELECT title,caption FROM messages WHERE source_id=? AND message_id=?", (d_sid, d_mid)).fetchone()
            if not d_row:
                return await q.message.reply_text(tr(uid, "movie_gone"))
            if parse_episode(d_row["title"], d_row["caption"]):
                return await q.message.reply_text(tr(uid, "desc_series_note"))
            await send_movie_description(q.message.chat_id, d_row["title"], d_row["caption"] or "", context, d_sid, d_mid, lang=L(uid))
            return
        if data.startswith("alert_toggle:"):
            try:
                _, a_sid, a_mid = data.split(":")
                a_sid, a_mid = int(a_sid), int(a_mid)
            except Exception:
                return await q.message.reply_text("زر غير صالح.")
            a_row = db.execute("SELECT title,caption FROM messages WHERE source_id=? AND message_id=?", (a_sid, a_mid)).fetchone()
            a_info = parse_episode(a_row["title"], a_row["caption"]) if a_row else None
            if not a_info:
                return await q.message.reply_text(tr(uid, "alert_not_series"))
            a_on = toggle_series_alert(uid, normalize(a_info["series"]), a_info["series"])
            return await q.message.reply_text(
                tr(uid, "alert_on", series=a_info['series']) if a_on
                else tr(uid, "alert_off", series=a_info['series']),
                reply_markup=user_menu_kb())
        if data == "mood_ask":
            context.user_data["awaiting_wish"] = True
            return await q.message.reply_text(
                tr(uid, "mood_ask"))
        if data.startswith("mood_refine:") or data == "mood_more":
            wish = context.user_data.get("last_wish")
            if not wish:
                context.user_data["awaiting_wish"] = True
                return await q.message.reply_text(tr(uid, "mood_first"))
            seen = set(context.user_data.get("wish_seen") or []) | user_exclusions(uid)
            refine = ""
            if data == "mood_refine:stronger":
                refine = "أقوى وأجرأ وأشد إثارة/رعبًا من الاقتراحات السابقة"
            elif data == "mood_refine:lighter":
                refine = "أخف وأهدأ وأنسب للعائلة من الاقتراحات السابقة"
            if refine:
                context.user_data.setdefault("taste_history", []).append(refine)
            reasons, ai_note = {}, ""
            recs = None
            if context.user_data.get("wish_ai"):
                ai_out = await smart_recommend_ai(wish, limit=5, exclude=seen,
                                                  history=context.user_data.get("taste_history") or [],
                                                  refine=refine, lang=L(uid))
                if ai_out:
                    recs, reasons, ai_note = ai_out
            if recs is None:
                recs = smart_recommend(wish, limit=5, exclude=seen)
            context.user_data["wish_seen"] = list(seen) + [f"{r['source_id']}:{r['message_id']}" for r in recs]
            log_suggested(uid, [f"{r['source_id']}:{r['message_id']}" for r in recs])
            if not recs:
                return await q.message.reply_text(tr(uid, "mood_done"), reply_markup=_request_this_kb())
            buttons = [[InlineKeyboardButton(f"🎬 {r['title'][:44]}", callback_data=f"open:{r['source_id']}:{r['message_id']}")] for r in recs]
            if context.user_data.get("wish_ai"):
                buttons.append([InlineKeyboardButton("😱 أقوى وأجرأ", callback_data="mood_refine:stronger"),
                                InlineKeyboardButton("😌 أخف وأهدأ", callback_data="mood_refine:lighter")])
            buttons.append([InlineKeyboardButton("🎲 بدّل الاقتراحات", callback_data="mood_more")])
            buttons.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
            _suffix = ""
            if refine:
                _suffix = " — " + (tr(uid, "refine_stronger") if data == "mood_refine:stronger" else tr(uid, "refine_lighter"))
            mlines = [tr(uid, "wish_more_head", wish=wish) + _suffix]
            for i, r in enumerate(recs, 1):
                rsn = reasons.get(f"{r['source_id']}:{r['message_id']}")
                mlines.append(f"{i}. 🎬 {r['title'][:60]}" + (f" — {rsn}" if rsn else ""))
            return await q.message.reply_text("\n".join(mlines), reply_markup=InlineKeyboardMarkup(buttons))
        if data == "req_register_anyway":
            title_req = (context.user_data.pop("pending_request_title", None) or "").strip()
            if not title_req:
                return await q.answer("هذا الطلب انتهى — اطلب من جديد من القائمة", show_alert=True)
            _junk = _request_junk_reason(title_req)
            if _junk:
                return await q.message.reply_text(_junk, reply_markup=user_menu_kb())
            allowed_r, _rem_r = _request_quota_state(uid)
            if not allowed_r:
                return await q.message.reply_text("📩 وصلت حد الطلبات لهذا الأسبوع — الخطة المجانية طلبان كل أسبوع، وتتجدد يوم الاثنين.\n⭐ مشتركو VIP طلباتهم بلا حدود.", reply_markup=_vip_only_kb())
            user_obj = q.from_user
            display = (getattr(user_obj, "first_name", "") or "").strip()
            if getattr(user_obj, "username", None):
                display = (display + f" (@{user_obj.username})").strip()
            _request_quota_consume(uid)
            await _create_request(context, uid, display or str(uid), title_req)
            return await q.message.reply_text(
                f"✅ تم — طلبك «{title_req}» وصل للمالك والمشرفين. إذا توفر أو ردّوا عليك يوصلك إشعار هنا.",
                reply_markup=user_menu_kb())
        if data == "request_this":
            allowed_r, _rem_r = _request_quota_state(uid)
            if not allowed_r:
                return await q.message.reply_text("📩 وصلت حد الطلبات لهذا الأسبوع — الخطة المجانية طلبان كل أسبوع، وتتجدد يوم الاثنين.\n⭐ مشتركو VIP طلباتهم بلا حدود.", reply_markup=_vip_only_kb())
            title_req = (context.user_data.pop("last_failed_query", None) or context.user_data.get("last_wish") or "").strip()
            if not title_req:
                context.user_data["awaiting_request"] = True
                return await q.message.reply_text(tr(uid, "request_prompt"))
            _junk = _request_junk_reason(title_req)
            if _junk:
                return await q.message.reply_text(_junk, reply_markup=user_menu_kb())
            # Search first, register only a true miss (owner 2026-12-30):
            # a confident/exact store hit is delivered at once, close
            # works are offered, and only then may the request register.
            _res = search_movies(title_req)
            _qg = _movie_group_key(title_req)
            _exact = next((r for r in _res if _qg and _group_keys_match(_movie_group_key(r.get("title", "")), _qg)), None)
            _best = _res[0] if _res else None
            _conf = bool(_best and (_best.get("score", 0) >= 0.78 or _best.get("typo")))
            _rival = bool(_conf and any(not _same_work(r, _best) and r.get("score", 0) >= _best.get("score", 0) - 0.04 and r.get("score", 0) >= 0.50 for r in _res[1:]))
            if _exact or (_conf and not _rival):
                _pick = _exact or _best
                log_search(uid, title_req, 1)
                await q.message.reply_text(f"🎬 «{title_req}» موجود أصلًا في المكتبة — دزيته لك:")
                return await deliver_movie(q.message.chat_id, _pick["source_id"], _pick["message_id"], context, uid, direct=True)
            _cands = [r for r in _res if r.get("score", 0) >= 0.45][:5] or suggest_similar_titles(title_req)[:5]
            if _cands:
                context.user_data["pending_request_title"] = title_req
                _btns = []
                for _c in _cands:
                    _t, _cb = _trend_open(_c)
                    _btns.append([InlineKeyboardButton(f"🎬 {_display_title(_t)[:44]}", callback_data=_cb)])
                _btns.append([InlineKeyboardButton("📩 لا — سجّل طلبي بهذا الاسم", callback_data="req_register_anyway")])
                _btns.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
                return await q.message.reply_text(
                    f"🔎 قبل ما أسجّل طلبك: لكيت أعمال قريبة من «{title_req}» بالمكتبة.\nإذا واحد منها هو المقصود دوسه ويوصلك فورًا، وإلا دوس زر التسجيل وأرسل طلبك للإدارة مثل ما كتبته:",
                    reply_markup=InlineKeyboardMarkup(_btns))
            user_obj = q.from_user
            display = (getattr(user_obj, "first_name", "") or "").strip()
            if getattr(user_obj, "username", None):
                display = (display + f" (@{user_obj.username})").strip()
            _request_quota_consume(uid)
            await _create_request(context, uid, display or str(uid), title_req)
            return await q.message.reply_text(
                f"✅ تم — طلبك «{title_req}» وصل للمالك والمشرفين. إذا توفر أو ردّوا عليك يوصلك إشعار هنا.",
                reply_markup=user_menu_kb())
        if data == "my_series":
            rows_s = db.execute("""SELECT series_key, MAX(sent_at) AS last_at FROM delivered_episodes
                WHERE user_id=? GROUP BY series_key ORDER BY last_at DESC LIMIT 10""", (uid,)).fetchall()
            lines_s = [tr(uid, "series_head")]
            buttons_s = []
            for r_s in rows_s:
                pr = series_progress(uid, r_s["series_key"])
                if not pr:
                    continue
                if pr["left"] > 0:
                    last_txt = (f"S{pr['last'][0]:02d}E{pr['last'][1]:02d}" if pr["last"] else "—")
                    bar = "▓" * round(pr["pct"] / 10) + "░" * (10 - round(pr["pct"] / 10))
                    lines_s.append(tr(uid, "prog_line", name=pr["name"], last=last_txt,
                                      done=pr["done"], total=pr["total"], pct=pr["pct"],
                                      left=pr["left"], bar=bar))
                    buttons_s.append([InlineKeyboardButton(f"▶️ كمّل {pr['name'][:36]}", callback_data=f"remaining_episodes:{pr['sid']}:{pr['mid']}:0")])
                else:
                    lines_s.append(tr(uid, "prog_line_done", name=pr["name"], total=pr["total"]))
                    buttons_s.append([InlineKeyboardButton(f"✅ {pr['name'][:38]}", callback_data=f"series_seasons:{pr['sid']}:{pr['mid']}")])
            if not buttons_s:
                return await q.message.reply_text(tr(uid, "series_none"), reply_markup=user_menu_kb())
            buttons_s.append([InlineKeyboardButton("⬅️ القائمة", callback_data="user_menu")])
            return await q.message.reply_text(
                "\n\n".join(lines_s),
                reply_markup=InlineKeyboardMarkup(buttons_s))
    if not is_admin(uid): return await q.message.reply_text("غير مسموح.")
    if data=="admin_home": return await q.edit_message_text("لوحة الإدارة:",reply_markup=main_admin_kb(is_owner(uid), uid))
    _perm = _ADMIN_CALLBACK_PERMS.get(data)
    if _perm is None:
        for _pfx, _p in _ADMIN_CALLBACK_PREFIX_PERMS:
            if data.startswith(_pfx):
                _perm = _p
                break
    if _perm == "owner" and not is_owner(uid):
        return await q.message.reply_text("🔒 هذا القسم للمالك فقط.")
    if _perm and _perm not in ("owner", "requests") and data not in ("poster_prep", "poster_publish", "poster_set_channel") and not has_perm(uid, _perm):
        return await q.message.reply_text("🚫 ما عندك هاي الصلاحية — المالك يحدد صلاحيات كل مشرف من «إدارة المشرفين».")
    if data=="poster_prep":
        context.user_data["poster_prep_wait"] = 1
        return await q.edit_message_text(
            "🖼 تجهيز منشور ونشره بالقناة\n\nدز بوست الفلم هنا (صورة البوستر واسم الفلم بكابشنها) — البوت يجهز المنشور بنفس شكل القنوات: الاسم والسنة والتقييم والنوع والقصة، ويسحب الفلم من المخزن حتى يحط زر «اضغط هنا للمشاهدة» برابط مباشر.\nوبعدها دوس «انشره بالقناة» وينشره بقناتك (تحددها مرة وحدة من زر «تحديد قناة النشر» — اختياري).",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ رجوع",callback_data="admin_home")]]))
    if data=="work_link":
        if not is_admin(uid):
            return await q.answer("للمشرفين فقط", show_alert=True)
        context.user_data["admin_action"] = "work_link_name"
        return await q.edit_message_text(
            "🔗 رابط عمل مباشر\n\nاكتب اسم الفلم أو المسلسل مثل ما هو بالمخزن، ويرجع لك البوت رابطه المباشر جاهزًا للنسخ والنشر بقناتك — المستخدم اللي يدوس الرابط يدخل للعمل نفسه بالبوت (والمسلسل يفتح على مواسمه وحلقاته).",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ رجوع",callback_data="admin_home")]]))
    if data.startswith("work_link_pick:"):
        if not is_admin(uid):
            return await q.answer("للمشرفين فقط", show_alert=True)
        try:
            _ws, _wm = int(data.split(":")[1]), int(data.split(":")[2])
        except Exception:
            return await q.answer("رابط غير صالح", show_alert=True)
        _built = await _build_work_link(context, _ws, _wm)
        if not _built:
            return await q.answer("هذا العمل ما عاد موجود بالمخزن", show_alert=True)
        _txt, _ents, _kb = _built
        return await q.edit_message_text(_txt, entities=_ents, reply_markup=_kb)
    if data=="manual_add":
        context.user_data["manual_add_wait"] = 1
        return await q.edit_message_text(
            "➕ إضافة عمل يدويًا\n\nدز المنشور هنا (فيديو أو ملف) مثل ما هو — يتحوّل لأول قناة مخزن وينفهرس، والبوت يفهمه: فلم أو مسلسل (بموسمه وحلقته من العنوان/الكابشن).\nالكابشن هو العنوان الأوضح — إذا المنشور بلا كابشن، يُقرأ الاسم من اسم الملف.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ رجوع",callback_data="admin_home")]]))
    if data=="series_fix":
        context.user_data["series_fix_wait"] = 1
        context.user_data.pop("series_fix_pending", None)
        text_f, kb_f = _series_fix_page()
        return await q.edit_message_text(text_f, reply_markup=kb_f)
    if data=="sfix_byname":
        context.user_data["admin_action"] = "series_fix_byname"
        return await q.edit_message_text("✍️ اكتب اسم المسلسل مثل ما يظهر بعناوين المنشورات بالضبط (مثال: الوادي).", reply_markup=cancel_kb())
    if data=="sfix_rename":
        context.user_data["admin_action"] = "series_fix_newname"
        return await q.edit_message_text("✏️ اكتب الاسم الصحيح للمسلسل:", reply_markup=cancel_kb())
    if data=="sfix_confirm":
        pend = context.user_data.pop("series_fix_pending", None)
        if not pend:
            return await q.answer("انتهت الجلسة — افتح القسم من جديد.", show_alert=True)
        db.execute("INSERT OR REPLACE INTO series_overrides(fingerprint, series, season, added_at) VALUES(?,?,NULL,?)",
                   (pend["fp"], pend["name"], datetime.now(timezone.utc).isoformat()))
        db.commit()
        _reset_series_overrides_cache()
        text_f, kb_f = _series_fix_page()
        return await q.edit_message_text(f"✅ انحفظ: «{pend['name']}» صار مسلسلًا مسجلًا.\n\n" + text_f, reply_markup=kb_f)
    if data.startswith("sfix_del:"):
        try:
            oid = int(data.split(":")[1])
        except Exception:
            oid = 0
        db.execute("DELETE FROM series_overrides WHERE id=?", (oid,))
        db.commit()
        _reset_series_overrides_cache()
        text_f, kb_f = _series_fix_page()
        return await q.edit_message_text(text_f, reply_markup=kb_f)
    if data=="poster_set_channel":
        context.user_data["admin_action"] = "set_publish_channel"
        _cur = _publish_channel()
        return await q.message.reply_text(
            "📺 دز يوزر قناة النشر مثل @mychannel أو رقمها -100... (لازم البوت يكون مشرف بيها بصلاحية نشر).\n"
            + (f"القناة الحالية: {_cur}" if _cur else "ما محددة قناة بعد — النشر يقف لحد ما تحددها."),
            reply_markup=cancel_kb())
    if data=="poster_publish":
        ready = context.user_data.get("poster_ready")
        if not ready:
            return await q.message.reply_text("انتهى المنشور الجاهز — جهّز منشورًا جديدًا من اللوحة.")
        channel = _publish_channel()
        if not channel:
            return await q.message.reply_text("ما محددة قناة نشر بعد — دوس «تحديد قناة النشر» وحط قناتك مرة وحدة.",
                                              reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📺 تحديد قناة النشر", callback_data="poster_set_channel", style="success")]]))
        kb_watch = None
        if ready.get("hit"):
            kb_watch = await _announce_watch_kb(context, ready["hit"][0], ready["hit"][1])
        try:
            if ready.get("photo_id"):
                _cap, _ents = _with_title_copy_entity(ready["text"][:1024], ready["name"])
                await context.bot.send_photo(chat_id=channel, photo=ready["photo_id"],
                                             caption=_cap, caption_entities=_ents, reply_markup=kb_watch)
            else:
                _t, _ents = _with_title_copy_entity(ready["text"][:4096], ready["name"])
                await context.bot.send_message(chat_id=channel, text=_t, entities=_ents, reply_markup=kb_watch)
        except Exception as exc:
            return await q.message.reply_text(f"تعذر النشر بالقناة: {exc}\nتأكد أن البوت مشرف بالقناة بصلاحية نشر وأن يوزرها صحيح.")
        context.user_data.pop("poster_ready", None)
        return await q.message.reply_text(f"✅ نُشر المنشور بقناة {channel} ويا زر المشاهدة المباشر.",
                                          reply_markup=main_admin_kb(is_owner(uid), uid))
    if data=="announce_list":
        text_a, kb_a = _announce_page()
        return await q.edit_message_text(text_a, reply_markup=kb_a)
    if data.startswith("ann_preview:"):
        if not ANNOUNCE_CHANNEL:
            text_a, kb_a = _announce_page()
            return await q.edit_message_text(text_a, reply_markup=kb_a)
        try:
            _a, sid_a, mid_a = data.split(":"); sid_a, mid_a = int(sid_a), int(mid_a)
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        row_a = db.execute("SELECT * FROM messages WHERE source_id=? AND message_id=?", (sid_a, mid_a)).fetchone()
        if not row_a:
            return await q.message.reply_text("هذا العنوان لم يعد موجودًا في الفهرس.")
        meta_a = _announce_meta_row(row_a)
        item_a = {"key": announce_item_key(meta_a), "source_id": sid_a, "message_id": mid_a,
                  "title": str(meta_a["title"] or ""), "caption": str(meta_a["caption"] or "")}
        await q.edit_message_text("⏳ جارٍ بناء المعاينة (البوستر والوصف)...")
        text_a, poster_a, parts_a = await _build_announcement(context, item_a)
        context.user_data["announce_preview"] = {"item": item_a, "text": text_a, "poster": poster_a, "parts": parts_a}
        kb_watch_a = await _announce_watch_kb(context, sid_a, mid_a)
        await _send_announcement(context, q.message.chat_id, {"text": text_a, "poster": poster_a, "title": parts_a.get("display_title", "")}, kb_watch_a)
        return await q.message.reply_text("👆 هذه معاينة المنشور كما سيظهر في القناة بالضبط. تنشره، أم تعدّل الوصف أو البوستر أولًا؟", reply_markup=_announce_confirm_kb())
    if data=="ann_publish":
        prev_a = context.user_data.get("announce_preview")
        if not prev_a:
            return await q.message.reply_text("انتهت المعاينة — ابنِ معاينة جديدة من القائمة.")
        if not ANNOUNCE_CHANNEL:
            return await q.message.reply_text("قناة النشر غير مضبوطة في بداية الملف.")
        item_a = prev_a["item"]
        kb_watch_a = await _announce_watch_kb(context, item_a["source_id"], item_a["message_id"])
        try:
            sent_a = await _send_announcement(context, ANNOUNCE_CHANNEL, {"text": prev_a["text"], "poster": prev_a["poster"], "title": (prev_a.get("parts") or {}).get("display_title", "")}, kb_watch_a)
        except Exception as exc:
            return await q.message.reply_text(f"تعذر النشر في القناة: {exc}\nتأكد أن البوت مشرف في القناة بصلاحية النشر، وأن معرّف القناة في الملف صحيح.")
        _mark_announced(item_a, getattr(sent_a, "message_id", 0))
        context.user_data.pop("announce_preview", None)
        return await q.message.reply_text("✅ نُشر في قناة «جديد المكتبة» وحُذف من قائمة غير المنشور.", reply_markup=main_admin_kb(is_owner(uid), uid))
    if data=="ann_edit_desc":
        if not context.user_data.get("announce_preview"):
            return await q.message.reply_text("انتهت المعاينة — ابنِ معاينة جديدة من القائمة.")
        context.user_data["admin_action"] = "ann_edit_desc"
        return await q.message.reply_text("✏️ أرسل الوصف الجديد كما تريد أن يظهر في المنشور بالضبط، وسأحدّث المعاينة:", reply_markup=cancel_kb())
    if data=="ann_edit_poster":
        if not context.user_data.get("announce_preview"):
            return await q.message.reply_text("انتهت المعاينة — ابنِ معاينة جديدة من القائمة.")
        context.user_data["admin_action"] = "ann_set_poster"
        return await q.message.reply_text("🖼 أرسل الآن صورة البوستر الجديد (صورة واحدة)، وسأحدّث المعاينة:", reply_markup=cancel_kb())
    if data=="ann_hide":
        prev_a = context.user_data.get("announce_preview")
        if not prev_a:
            return await q.message.reply_text("انتهت المعاينة — ابنِ معاينة جديدة من القائمة.")
        _mark_announced(prev_a["item"], 0)
        context.user_data.pop("announce_preview", None)
        text_a, kb_a = _announce_page()
        return await q.edit_message_text("🙈 أُخفي العنوان ولن يظهر في القائمة مرة أخرى.\n\n" + text_a, reply_markup=kb_a)
    if data=="broadcast":
        if not is_owner(uid): return await q.message.reply_text("الإذاعة للمالك فقط.")
        context.user_data["admin_action"]="broadcast"
        return await q.edit_message_text("أرسل رسالة الإذاعة الآن. ستُرسل إلى جميع مستخدمي البوت المسجلين الذين سبق لهم فتح البوت أو التفاعل معه. الإذاعة الحالية تدعم النص فقط.",reply_markup=cancel_kb())
    if data=="owner_search":
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        context.user_data["admin_action"]="owner_search"
        return await q.edit_message_text("أرسل اسم الفيلم للبحث بصلاحيات المالك.",reply_markup=cancel_kb())
    if data=="required_channels":
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        rows=required_channels()
        txt="قنوات الاشتراك الإجباري:\n"+("\n".join(f"{r['channel_id']} — {r['title']}" for r in rows) if rows else "لا توجد قنوات.")
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("➕ إضافة قناة",callback_data="required_add")],[InlineKeyboardButton("➖ حذف قناة",callback_data="required_remove")],[InlineKeyboardButton("⬅️ رجوع",callback_data="admin_home")]])
        return await q.edit_message_text(txt[:4000],reply_markup=kb)
    if data in ("required_add","required_remove"):
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        context.user_data["admin_action"]="add_required_channel" if data=="required_add" else "remove_required_channel"
        hint="أرسل @username أو رقم القناة. للقناة الخاصة استخدم: -1001234567890|https://t.me/+invite" if data=="required_add" else "أرسل رقم القناة المخزّن كما يظهر بالقائمة."
        return await q.edit_message_text(hint,reply_markup=cancel_kb())
    if data=="self_test":
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        try:
            db.execute("SELECT 1").fetchone()
            source_count=len(get_sources(False)); msg_count=db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            reader_ok=bool(reader and reader.is_connected())
            bot_me=await context.bot.get_me()
            access_lines = []
            for s in get_sources(False):
                ok_s = await _bot_can_access(context.bot, s, bot_me.id)
                _why_s = _BOT_ACCESS_ERRORS.get(s["source_id"])
                access_lines.append(f"  - {s['title']}: {'البوت عضو — يرسل' if ok_s else 'البوت ليس عضوًا — أضفه للقناة'}" + (f" (سبب تيليجرام: {_why_s})" if (not ok_s and _why_s) else ""))
            result=("اختبار البوت\n" f"قاعدة البيانات: OK\n" f"اتصال حساب الفهرسة: {'OK' if reader_ok else 'غير متصل'}\n" f"واجهة البوت: OK (@{bot_me.username})\n" f"المصادر: {source_count}\n" f"المنشورات المفهرسة: {msg_count}\n" f"قنوات الاشتراك: {len(required_channels())}\n" f"المستخدمون المسجلون: {db.execute('SELECT COUNT(*) FROM users').fetchone()[0]}"
                    + "\nوصول البوت لقنوات المخزن:\n" + ("\n".join(access_lines) if access_lines else "لا توجد قنوات"))
        except Exception as e: result=f"فشل الاختبار: {e!r}"
        return await q.edit_message_text(result,reply_markup=main_admin_kb(True))
    if data=="sources":
        return await q.edit_message_text(f"إدارة المصادر:\nعندك {len(get_sources(False))} قناة مخزن مسجلة.",reply_markup=sources_kb())
    if data=="source_add":
        context.user_data["admin_action"]="add_source"
        return await q.edit_message_text("أرسل رابط القناة أو @username أو رقمها.\nيجب أن يكون حساب الفهرسة عضوًا فيها.",reply_markup=cancel_kb())
    if data=="source_list":
        rows=get_sources(False)
        if not rows: textmsg="لا توجد مصادر مضافة."
        else:
            counts_map = {r[0]: r[2] for r in source_post_counts()}
            textmsg="المصادر المسجلة:\n"+"\n".join(f"{r['source_id']}. {r['title']} | {'نشط' if r['active'] else 'متوقف'} | محفوظ منها: {counts_map.get(r['source_id'], 0)} منشور | {'مكتملة' if r['history_complete'] else 'قيد الفهرسة'}" for r in rows)
        return await q.edit_message_text(textmsg[:4000],reply_markup=source_delete_kb())
    if data=="source_delete":
        rows = get_sources(False)
        if not rows:
            return await q.edit_message_text("ما عندك أي قناة مخزن مسجلة أصلًا.",reply_markup=sources_kb())
        return await q.edit_message_text(
            f"🗑️ حذف قناة مصدر\n\nعندك {len(rows)} قناة مخزن.\nاضغط على القناة التي تريد حذفها — بس اضغط، بدون كتابة أي رقم:",
            reply_markup=source_delete_kb())
    if data.startswith("source_delete_pick:"):
        try:
            sid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        src_row = source_by_id(sid)
        if not src_row:
            return await q.edit_message_text("هذه القناة لم تعد موجودة.",reply_markup=sources_kb())
        msg_count = db.execute("SELECT COUNT(*) FROM messages WHERE source_id=?", (sid,)).fetchone()[0]
        return await q.edit_message_text(
            f"⚠️ متأكد تريد حذف قناة المخزن «{src_row['title']}»؟\n"
            f"سيتم حذف القناة وكل منشوراتها المفهرسة ({msg_count} منشور) نهائيًا، ولا يمكن التراجع.\n"
            "وإذا القناة مكتوبة بسطر STORAGE_CHANNELS_HERE ببداية الملف، امسحها من هناك أيضًا حتى ما ترجع.",
            reply_markup=source_delete_confirm_kb(sid))
    if data.startswith("source_delete_confirm:"):
        try:
            sid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        deleted_title = await _delete_source_fully(sid)
        if not deleted_title:
            return await q.edit_message_text("هذه القناة لم تعد موجودة.",reply_markup=sources_kb())
        remaining = len(get_sources(False))
        return await q.edit_message_text(
            f"✅ تم حذف قناة المخزن: {deleted_title}\nباقي عندك {remaining} قناة مخزن.",
            reply_markup=sources_kb())
    if data=="report_now":
        return await q.message.reply_text(build_daily_report()[:4000], reply_markup=main_admin_kb(is_owner(uid), uid))
    if data=="source_test":
        context.user_data["admin_action"] = "test_source"
        return await q.edit_message_text("🧪 الصق يوزر القناة أو رابطها (مثل @channel أو t.me/channel) وأفحصها لك قبل ما تضيفها:", reply_markup=cancel_kb())
    if data=="source_add_tested":
        ref = context.user_data.get("tested_source_ref")
        if not ref:
            return await q.edit_message_text("انتهت جلسة الفحص — افحص القناة من جديد.", reply_markup=sources_kb())
        await q.edit_message_text("جارٍ التحقق من المصدر وإضافته...")
        status, title = await perform_add_source(ref)
        if status == "exists":
            return await q.edit_message_text("هذا المصدر مضاف مسبقًا.", reply_markup=sources_kb())
        if status == "added":
            return await q.edit_message_text(f"تمت إضافة المصدر: {title}\nبدأت فهرسة منشوراته القديمة وسيتم استقبال الجديد تلقائيًا.", reply_markup=sources_kb())
        return await q.edit_message_text(f"تعذرت إضافة المصدر: {title}", reply_markup=sources_kb())
    if data=="cleanup_scan":
        await q.edit_message_text("🧹 جارٍ فحص المنشورات المفهرسة مقابل قنواتها... قد ياخذ وقت حسب حجم الفهرس.")
        dead, scanned, capped = await scan_dead_links()
        context.user_data["dead_found"] = dead
        if not dead:
            return await q.message.reply_text(f"✅ فحصت {scanned} منشور — ما لقيت أي روابط ميتة." + (" (توقفت عند حد الفحص — شغّله مرة ثانية للباقي)" if capped else ""), reply_markup=main_admin_kb(is_owner(uid), uid))
        kb_c = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🗑 نعم، احذف {len(dead)} منشور ميت", callback_data="cleanup_confirm")],
            [InlineKeyboardButton("⬅️ إلغاء", callback_data="admin_home")]])
        return await q.message.reply_text(
            f"🧹 فحصت {scanned} منشور ولقيت {len(dead)} منشور محذوف أصلًا من قنواته." + (" (توقفت عند حد الفحص)" if capped else "") + "\nأحذفها من الفهرس حتى ما توصل للمستخدمين؟",
            reply_markup=kb_c)
    if data=="cleanup_confirm":
        dead = context.user_data.pop("dead_found", [])
        n = 0
        for sid, mid in dead:
            db.execute("DELETE FROM messages WHERE source_id=? AND message_id=?", (sid, mid))
            n += 1
        db.commit()
        return await q.edit_message_text(f"✅ حذفت {n} منشور ميت من الفهرس.", reply_markup=main_admin_kb(is_owner(uid), uid))
    if data=="backup_now":
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        await q.answer("جارٍ تجهيز النسخة الاحتياطية...")
        try:
            await send_backup(context.bot, uid)
            return await q.message.reply_text("✅ أرسلت لك النسخة الاحتياطية كملف فوق 👆 احتفظ بيها بمكان آمن.")
        except Exception as exc:
            return await q.message.reply_text(f"تعذر إنشاء النسخة: {exc}")
    if data=="notify_settings":
        text_n, kb_n = _notify_page()
        return await q.edit_message_text(text_n, reply_markup=kb_n)
    if data.startswith("notify_toggle:"):
        which = data.split(":", 1)[1]
        if which == "new_user":
            cur = get_setting("notify_new_user", "0") == "1"
            set_setting("notify_new_user", "0" if cur else "1")
        else:
            cur = get_setting("notify_vip", "1") == "1"
            set_setting("notify_vip", "0" if cur else "1")
        text_n, kb_n = _notify_page()
        return await q.edit_message_text(text_n, reply_markup=kb_n)
    if data=="support_list":
        text_s, kb_s = _support_page()
        return await q.edit_message_text(text_s, reply_markup=kb_s)
    if data.startswith("support_open:"):
        try:
            tid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        t = db.execute("SELECT * FROM support_tickets WHERE id=?", (tid,)).fetchone()
        if not t:
            text_s, kb_s = _support_page()
            return await q.edit_message_text("هذه الرسالة لم تعد موجودة.", reply_markup=kb_s)
        text_s, kb_s = _support_detail(t)
        return await q.edit_message_text(text_s, reply_markup=kb_s)
    if data.startswith("support_reply:"):
        try:
            tid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        context.user_data["admin_action"] = f"support_reply:{tid}"
        return await q.edit_message_text(f"💬 اكتب ردك على رسالة الدعم #{tid} الآن، وسيصل للمستخدم مباشرة:", reply_markup=cancel_kb())
    if data.startswith("support_close:"):
        try:
            tid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        db.execute("UPDATE support_tickets SET status='closed', answered_at=? WHERE id=?", (datetime.now(timezone.utc).isoformat(), tid))
        db.commit()
        text_s, kb_s = _support_page()
        return await q.edit_message_text("✅ تم إغلاق رسالة الدعم.", reply_markup=kb_s)
    if data=="req_cleanup":
        rows_c = db.execute("SELECT id, title FROM requests WHERE status='pending' ORDER BY id").fetchall()
        junk = [(r["id"], r["title"]) for r in rows_c if _request_junk_reason(r["title"])]
        if not junk:
            return await q.edit_message_text("🧹 ما لكيت طلبات سبام بالقائمة — كل الطلبات المعلقة تبين أسماء أعمال.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ كل الطلبات", callback_data="admin_requests")]]))
        context.user_data["req_cleanup_ids"] = [i for i, _t in junk]
        lines = [f"🧹 لكيت {len(junk)} طلب سبام/خربطة من أصل {len(rows_c)} طلب معلّق. أمثلة:"]
        lines += [f"• {_t[:50]}" for _i, _t in junk[:8]]
        lines.append("\nأحذف هذني بس؟ الطلبات الحقيقية ما تنمس.")
        kb_c = InlineKeyboardMarkup([
            [InlineKeyboardButton("🗑 أي — احذف السبام", callback_data="req_cleanup_confirm")],
            [InlineKeyboardButton("⬅️ لا — رجوع للطلبات", callback_data="admin_requests")]])
        return await q.edit_message_text("\n".join(lines), reply_markup=kb_c)
    if data=="req_cleanup_confirm":
        ids = context.user_data.pop("req_cleanup_ids", None)
        if not ids:
            return await q.answer("انتهت جلسة التنظيف — افتحها من جديد", show_alert=True)
        cur = db.execute(f"DELETE FROM requests WHERE status='pending' AND id IN ({','.join('?' * len(ids))})", ids)
        db.commit()
        text_r, kb_r = _requests_page()
        return await q.edit_message_text(f"🧹 انحذف {cur.rowcount} طلب سبام.\n\n" + text_r, reply_markup=kb_r)
    if data=="admin_requests":
        text_r, kb_r = _requests_page()
        return await q.edit_message_text(text_r, reply_markup=kb_r)
    if data.startswith("requests_page:"):
        try:
            pg = int(data.split(":")[1])
        except Exception:
            pg = 0
        text_r, kb_r = _requests_page(pg)
        return await q.edit_message_text(text_r, reply_markup=kb_r)
    if data.startswith("request_open:"):
        try:
            rid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        req = db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if not req:
            text_r, kb_r = _requests_page()
            return await q.edit_message_text("هذا الطلب لم يعد موجودًا.", reply_markup=kb_r)
        text_r, kb_r, ents_r = _request_detail(req)
        return await q.edit_message_text(text_r, reply_markup=kb_r, entities=ents_r)
    if data.startswith("request_reply:"):
        try:
            rid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        context.user_data["admin_action"] = f"reply_request:{rid}"
        return await q.edit_message_text(f"💬 اكتب ردك على الطلب #{rid} الآن، وسيصل للمستخدم مباشرة:", reply_markup=cancel_kb())
    if data.startswith("request_done:"):
        try:
            rid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        req = db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if not req:
            text_r, kb_r = _requests_page()
            return await q.edit_message_text("هذا الطلب لم يعد موجودًا.", reply_markup=kb_r)
        db.execute("UPDATE requests SET status='done', answered_at=? WHERE id=?", (datetime.now(timezone.utc).isoformat(), rid))
        db.commit()
        try:
            await context.bot.send_message(chat_id=req["user_id"], text=tr(req["user_id"], "req_done", title=req['title']))
        except Exception as exc:
            print(f"[REQUEST DONE NOTIFY] {exc!r}")
        req = db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        text_r, kb_r, ents_r = _request_detail(req)
        return await q.edit_message_text(text_r, reply_markup=kb_r, entities=ents_r)
    if data.startswith("request_delete:"):
        try:
            rid = int(data.split(":")[1])
        except Exception:
            return await q.message.reply_text("زر غير صالح.")
        db.execute("DELETE FROM requests WHERE id=?", (rid,))
        db.commit()
        text_r, kb_r = _requests_page()
        return await q.edit_message_text(f"🗑 تم حذف الطلب #{rid}.\n\n" + text_r, reply_markup=kb_r)
    if data=="stats":
        total=db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        media=db.execute("SELECT COUNT(*) FROM messages WHERE has_media=1").fetchone()[0]
        sources=len(get_sources(False)); active=len(get_sources(True))
        per_channel = "\n".join(f"• {r[1]}: {r[2]} منشور محفوظ" for r in source_post_counts())
        return await q.edit_message_text(f"إحصائيات الفهرسة\nالمصادر: {sources} (نشط: {active})\nإجمالي المنشورات المحفوظة: {total}\nمنشورات بوسائط: {media}\n\n📊 المحفوظ من كل قناة:\n{per_channel or 'لا توجد قنوات'}",reply_markup=main_admin_kb(is_owner(uid), uid))
    if data=="sub_stats":
        st = forced_sub_stats()
        chans = required_channels()
        lines = ["📥 إحصاء الاشتراك الإجباري", ""]
        if chans:
            lines.append("القنوات الإجبارية:")
            for ch in chans:
                line = f"• {ch['title']}"
                try:
                    _cnt = await context.bot.get_chat_member_count(chat_id=ch["channel_id"])
                    line += f" — مشتركوها الآن: {_cnt}"
                except Exception:
                    pass
                lines.append(line)
            lines.append("")
        else:
            lines += ["ما عندك قناة اشتراك إجباري مفعّلة حاليًا.", ""]
        lines += [
            f"👥 دخلوا عبر الاشتراك الإجباري (المجموع): {st['total']}",
            f"📅 اليوم: {st['today']}",
            f"🗓 آخر ٧ أيام: {st['week']}",
            f"🗓 آخر ٣٠ يومًا: {st['month']}",
            "",
            "ملاحظة: العدّ من أول تحقق ناجح لكل مستخدم، ويبدأ من يوم تفعيل العدّ بالبوت — اللي دخلوا قبلها ما ينحسبون. VIP والمشرفون يتجاوزون الاشتراك الإجباري فما ينحسبون.",
        ]
        return await q.edit_message_text("\n".join(lines), reply_markup=main_admin_kb(is_owner(uid), uid))
    if data=="supervisors":
        if not is_owner(uid): return await q.message.reply_text("إدارة المشرفين للمالك فقط.")
        return await q.edit_message_text("إدارة المشرفين:",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("➕ إضافة مشرف",callback_data="sup_add")],[InlineKeyboardButton("➖ حذف مشرف",callback_data="sup_remove")],[InlineKeyboardButton("📋 عرض المشرفين",callback_data="sup_list")],[InlineKeyboardButton("⬅️ رجوع",callback_data="admin_home")]]))
    if data in ("sup_add","sup_remove"):
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        context.user_data["admin_action"]="add_supervisor" if data=="sup_add" else "remove_supervisor"
        return await q.edit_message_text("أرسل رقم المستخدم الرقمي (User ID):",reply_markup=cancel_kb())
    if data=="sup_list":
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        rows=db.execute("SELECT user_id FROM supervisors ORDER BY user_id").fetchall()
        txt="المشرفون:\n"+("\n".join(str(r[0]) for r in rows) if rows else "لا يوجد مشرفون.")
        kb_rows=[[InlineKeyboardButton(f"🎛 صلاحيات {r[0]}",callback_data=f"sup_perms:{r[0]}")] for r in rows]
        kb_rows.append([InlineKeyboardButton("⬅️ رجوع",callback_data="supervisors")])
        return await q.edit_message_text(txt,reply_markup=InlineKeyboardMarkup(kb_rows))
    if data.startswith("sup_perms:"):
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        try: target=int(data.split(":")[1])
        except Exception: return await q.message.reply_text("زر غير صالح.")
        _materialize_perms(target)
        return await q.edit_message_text(f"🎛 صلاحيات المشرف {target}:\nاضغط أي صلاحية لتشغيلها أو إطفائها. المالك وحده يغيّرها.",reply_markup=_sup_perms_kb(target))
    if data.startswith("sup_perm_toggle:"):
        if not is_owner(uid): return await q.message.reply_text("للمالك فقط.")
        try: target=int(data.split(":")[1]); perm=data.split(":")[2]
        except Exception: return await q.message.reply_text("زر غير صالح.")
        _materialize_perms(target)
        if perm in _admin_perm_rows(target):
            db.execute("DELETE FROM admin_permissions WHERE user_id=? AND perm=?",(target,perm))
        else:
            db.execute("INSERT OR IGNORE INTO admin_permissions(user_id,perm) VALUES(?,?)",(target,perm))
        db.commit()
        return await q.edit_message_text(f"🎛 صلاحيات المشرف {target}:\nاضغط أي صلاحية لتشغيلها أو إطفائها. المالك وحده يغيّرها.",reply_markup=_sup_perms_kb(target))
    if data=="reindex_all":
        for src in get_sources():
            sid=src["source_id"]
            if sid not in index_tasks or index_tasks[sid].done(): index_tasks[sid]=asyncio.create_task(index_history(sid,True))
        return await q.edit_message_text("تم بدء إعادة فهرسة المصادر. تابع السجل لمعرفة التقدم.",reply_markup=main_admin_kb(is_owner(uid), uid))
    if data=="cancel_action":
        context.user_data.pop("admin_action",None)
        return await q.edit_message_text("تم إلغاء العملية.",reply_markup=main_admin_kb(is_owner(uid), uid))

# ---------- Telegram Mini App API ----------
def validate_webapp_init_data(init_data: str):
    """Validate Telegram WebApp initData using the bot token; return parsed user or None."""
    import hashlib, hmac, json, time
    if not init_data or not BOT_TOKEN:
        return None
    try:
        from urllib.parse import parse_qsl
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", "")
        if not received_hash:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            return None
        auth_date = int(pairs.get("auth_date", "0"))
        if auth_date <= 0 or abs(time.time() - auth_date) > 86400:
            return None
        user = json.loads(pairs.get("user", "{}"))
        user_id = int(user.get("id", 0))
        if user_id <= 0:
            return None
        return user
    except Exception:
        return None

async def miniapp_user(request):
    user = validate_webapp_init_data(request.headers.get("X-Telegram-Init-Data", ""))
    if not user:
        raise web.HTTPUnauthorized(text='{"ok":false,"error":"افتح الواجهة من داخل تيليجرام."}', content_type="application/json")
    return user

async def miniapp_subscription_ok(user_id):
    if is_admin(user_id):
        return True
    for ch in required_channels():
        try:
            member = await app.bot.get_chat_member(chat_id=ch["channel_id"], user_id=user_id)
            if member.status in ("left", "kicked"):
                return False
        except Exception:
            return False
    return True

async def miniapp_index(request):
    _index = BASE_DIR / "miniapp" / "index.html"
    if not _index.exists():
        return web.Response(text="Mini App UI is not installed on this host.", content_type="text/plain")
    return web.FileResponse(_index)

async def miniapp_search(request):
    import json
    user = await miniapp_user(request)
    uid = int(user["id"])
    register_user(uid)
    if not await miniapp_subscription_ok(uid):
        return web.json_response({"ok": False, "subscription_required": True, "channels": [{"title": c["title"], "url": c["join_url"] or ("https://t.me/" + c["channel_id"][1:] if c["channel_id"].startswith("@") else "")} for c in required_channels()]}, status=403)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "طلب غير صالح."}, status=400)
    query = str(body.get("query", "")).strip()[:120]
    results = search_movies(query, limit=12)
    return web.json_response({"ok": True, "results": [{"source_id": r["source_id"], "message_id": r["message_id"], "title": r["title"], "score": round(r["score"], 3)} for r in results]})

async def miniapp_open(request):
    user = await miniapp_user(request)
    uid = int(user["id"])
    register_user(uid)
    if not await miniapp_subscription_ok(uid):
        return web.json_response({"ok": False, "subscription_required": True}, status=403)
    try:
        body = await request.json()
        sid, mid = int(body.get("source_id", 0)), int(body.get("message_id", 0))
    except Exception:
        return web.json_response({"ok": False, "error": "النتيجة غير صالحة."}, status=400)
    row = db.execute("SELECT m.grouped_id,s.bot_chat_id FROM messages m JOIN sources s ON s.source_id=m.source_id WHERE m.source_id=? AND m.message_id=? AND s.active=1", (sid, mid)).fetchone()
    if not row:
        return web.json_response({"ok": False, "error": "لم تعد هذه النتيجة متاحة."}, status=404)
    ids = [mid]
    if row["grouped_id"]:
        ids = [r[0] for r in db.execute("SELECT message_id FROM messages WHERE source_id=? AND grouped_id=? ORDER BY message_id", (sid, row["grouped_id"])).fetchall()]
    try:
        # Reuse copy_source_message so the Mini App gets the same reader-relay
        # fallback when the bot cannot copy from the storage channel directly.
        _ctx = SimpleNamespace(bot=app.bot)
        for message_id in ids:
            await copy_source_message(uid, sid, message_id, _ctx)
        record_watch(uid, sid, mid)
        return web.json_response({"ok": True, "message": "تم إرسال المنشور إلى محادثتك مع البوت."})
    except Exception as exc:
        print(f"[MINIAPP COPY ERROR] {exc!r}")
        return web.json_response({"ok": False, "error": "تعذر إرسال المنشور. تأكد من صلاحيات البوت في قناة التخزين."}, status=500)

async def connect_reader_resilient():
    """Connect the Telethon reader account. On a phone, the network drops or
    Telegram is briefly unreachable (Errno 113) — dying at startup made the
    whole bot look broken. Keep retrying with a clear Arabic status instead."""
    attempt = 0
    while True:
        attempt += 1
        try:
            print("الاتصال بحساب تيليجرام للفهرسة...")
            await reader.start()
            try:
                _me = await reader.get_me()
                if getattr(_me, "bot", False):
                    print("⚠️ تنبيه: حساب الفهرسة المسجّل بوت — الروابط الخاصة (t.me/+…) ما تنضاف إلا بحساب شخصي، وسجّل الدخول بحسابك الشخصي حتى تكتمل الفهرسة من القنوات الخاصة.")
            except Exception:
                pass
            print("✅ اتصل حساب الفهرسة بنجاح.")
            return
        except Exception as exc:
            print(f"[NET] محاولة اتصال حساب الفهرسة {attempt} فشلت: {exc!r}")
            print("⚠️ مشكلة شبكة: هسا ما يوصل لتيليجرام. جرّب: الإنترنت شغال؟ بدّل بين Wi-Fi وبيانات الموبايل، عطّل الـVPN أو شغّله إذا شبكتك تحجب تيليجرام، وتأكد أن تطبيق البايثون عنده صلاحية إنترنت — البوت رح يبقى يحاول وحده كل ٢٠ ثانية، لا تطفيه.")
            await asyncio.sleep(20)


async def start_miniapp_server():
    global web_runner
    if web is None:
        print("[MINI APP] aiohttp is not installed; Mini App server disabled (pip install aiohttp).")
        return
    web_app = web.Application(client_max_size=1024 * 1024)
    web_app.router.add_get("/", miniapp_index)
    web_app.router.add_post("/api/search", miniapp_search)
    web_app.router.add_post("/api/open", miniapp_open)
    web_runner = web.AppRunner(web_app)
    await web_runner.setup()
    site = web.TCPSite(web_runner, WEBAPP_HOST, WEBAPP_PORT)
    await site.start()
    print(f"[MINI APP] API listening on {WEBAPP_HOST}:{WEBAPP_PORT}; public URL={WEBAPP_URL or '(not configured)'}")

async def error_handler(update, context):
    print("[BOT ERROR]",repr(context.error))

async def vip_precheckout(update, context):
    q = update.pre_checkout_query
    if q is None:
        return
    if q.invoice_payload != "vip_monthly" or q.currency != "XTR" or q.total_amount != VIP_PRICE_STARS:
        return await q.answer(ok=False, error_message="بيانات الدفع غير صحيحة، جرّب من جديد.")
    await q.answer(ok=True)


async def vip_payment_success(update, context):
    msg = update.effective_message
    sp = getattr(msg, "successful_payment", None)
    if not sp or sp.invoice_payload != "vip_monthly":
        return
    uid = update.effective_user.id
    exp = grant_vip(uid, VIP_DAYS, stars=sp.total_amount)
    if get_setting("notify_vip", "1") == "1":
        try:
            uname = f"@{update.effective_user.username}" if getattr(update.effective_user, "username", None) else "بدون يوزر"
            await notify_admins(context.bot,
                f"⭐ تفعيل VIP جديد (بالنجوم)!\nالمستخدم: {uid} ({uname})\nدفع {sp.total_amount} نجمة — الاشتراك حتى {exp[:10]}.")
        except Exception as exc:
            print(f"[VIP NOTIFY] {exc!r}")
    _CUR_LANG.set(L(uid))
    await msg.reply_text(tr(uid, "vip_success", date=exp[:10]), reply_markup=user_menu_kb())


async def main():
    global db,reader,app
    if not BOT_TOKEN or BOT_TOKEN=="PUT_BOT_TOKEN_HERE": raise RuntimeError("BOT_TOKEN مفقود: اكتبه في بداية هذا الملف بسطر BOT_TOKEN_HERE (قسم: عبّي هنا قبل التشغيل).")
    if API_ID<=0 or not API_HASH or API_HASH=="PUT_API_HASH_HERE": raise RuntimeError("API_ID/API_HASH مفقودة: خذها من my.telegram.org واكتبها في بداية هذا الملف (قسم: عبّي هنا قبل التشغيل).")
    if OWNER_ID<=0: raise RuntimeError("OWNER_ID مفقود: اكتب رقم حسابك في بداية هذا الملف بسطر OWNER_ID_HERE.")
    db=init_database()
    if os.getenv("RENDER") and not TELETHON_SESSION:
        raise RuntimeError("على Render أضف TELETHON_SESSION في Environment. أنشئ StringSession محليًا بواسطة generate_session.py ولا ترسلها لأي شخص.")
    session = StringSession(TELETHON_SESSION) if TELETHON_SESSION else SESSION_PATH
    reader=TelegramClient(session,API_ID,API_HASH)
    if not TELETHON_SESSION and not os.path.exists(SESSION_PATH + ".session"):
        print("[تنبيه] لا توجد جلسة فهرسة محفوظة: أول تشغيل يجب أن يكون على جهازك حتى تسجل دخول حساب الفهرسة برقم الهاتف مرة واحدة. ضع ملف الجلسة movie_reader_session_v2.session بجانب البوت إذا نقلته لجهاز ثانٍ.")
    await connect_reader_resilient()
    app=Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start",start,filters=filters.ChatType.PRIVATE)); app.add_handler(CommandHandler("admin",admin_command,filters=filters.ChatType.PRIVATE)); app.add_handler(CommandHandler("help",help_command,filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("language",language_command,filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("support",support_command,filters=filters.ChatType.PRIVATE))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,search_handler))
    app.add_handler(MessageHandler(filters.PHOTO & filters.ChatType.PRIVATE,announce_poster_photo_handler))
    app.add_handler(MessageHandler((filters.VIDEO | filters.Document.ALL) & filters.ChatType.PRIVATE,series_fix_media_handler))
    app.add_handler(PreCheckoutQueryHandler(vip_precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT,vip_payment_success))
    app.add_error_handler(error_handler)
    try:
        await app.bot.set_my_commands([
            BotCommand("start", "🚀 Start — بدء البوت"),
            BotCommand("language", "🌐 Language — اللغة"),
            BotCommand("support", "🆘 Support — الدعم"),
            BotCommand("help", "❓ Help — طريقة الاستخدام"),
            BotCommand("admin", "🛠 Admin — لوحة الإدارة")])
    except Exception as exc:
        print(f"[COMMANDS] set_my_commands failed: {exc!r}")
    for _net_attempt in range(1, 10000):
        try:
            await app.initialize(); await app.start(); await app.updater.start_polling()
            break
        except Exception as exc:
            print(f"[NET] بدء واجهة البوت تأخر (محاولة {_net_attempt}): {exc!r} — مشكلة شبكة غالبًا. إعادة المحاولة بعد ١٥ ثانية...")
            await asyncio.sleep(15)
    print("وضع التجربة المحلية: البحث والإدارة وسجل المشاهدة والمفضلات يعملون عبر تيليجرام؛ واجهة Mini App تحتاج خادم HTTPS عند تفعيلها.")
    await check_bot_access_to_sources()
    await attach_all_sources()
    await ensure_storage_sources()
    asyncio.create_task(_daily_report_loop())
    asyncio.create_task(_source_watchdog_loop())
    if WEBAPP_URL:
        asyncio.create_task(start_miniapp_server())
    if AUTO_DELETE_MINUTES > 0:
        asyncio.create_task(autodelete_sweeper(app))
        print(f"[AUTODELETE] on — delivered copies are deleted after {AUTO_DELETE_MINUTES} minutes.")
    print("Movie Indexer V3 Multi يعمل.")
    try: await asyncio.Event().wait()
    finally:
        for task in index_tasks.values():
            if not task.done(): task.cancel()
        if app.updater and app.updater.running: await app.updater.stop()
        await app.stop(); await app.shutdown(); await reader.disconnect(); db.close()

if __name__=="__main__":
    try: asyncio.run(main())
    except KeyboardInterrupt: print("تم إيقاف البوت.")
    except Exception as exc: print("خطأ تشغيل:",repr(exc))

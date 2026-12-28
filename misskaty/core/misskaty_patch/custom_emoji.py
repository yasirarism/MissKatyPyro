import re
from copy import copy

from pyrogram import raw
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardButton

# Ikon diam dari pack TgAndroidIcons dan tgiosicons.
CUSTOM_EMOJI = {
    "⚠": 5881702736843511327,
    "❌": 5778527486270770928,
    "✅": 5774022692642492953,
    "☑": 5774022692642492953,
    "✔": 5825794181183836432,
    "ℹ": 5879785854284599288,
    "❗": 5879813604068298387,
    "❓": 5873121512445187130,
    "🚫": 5872829476143894491,
    "⛔": 5872829476143894491,
    "🔍": 5874960879434338403,
    "🔎": 5874960879434338403,
    "🔄": 5877410604225924969,
    "🗑": 5841541824803509441,
    "🚮": 5841541824803509441,
    "✏": 5879841310902324730,
    "📝": 6039779802741739617,
    "🔗": 5877465816030515018,
    "📥": 5877307202888273539,
    "⬇": 5899757765743615694,
    "⬅": 5960671702059848143,
    "👤": 6035084557378654059,
    "👥": 6032609071373226027,
    "🔒": 5879895758202735862,
    "🔐": 5879895758202735862,
    "⏳": 5891211339170326418,
    "⌛": 5891211339170326418,
    "⏱": 5936170807716745162,
    "🕒": 5778605968208170641,
    "🕓": 5778605968208170641,
    "📅": 5967412305338568701,
    "📆": 5967412305338568701,
    "🎬": 6005986106703613755,
    "📹": 6005986106703613755,
    "📽": 6005986106703613755,
    "🎞": 5937999673510858217,
    "🎵": 5891249688933305846,
    "🎧": 6007938409857815902,
    "🎤": 5897554554894946515,
    "🔊": 5890997763331591703,
    "🌐": 5879585266426973039,
    "👁": 5960714428394507968,
    "🏷": 5854776233950188167,
    "📦": 5884479287171485878,
    "📂": 6039630677182254664,
    "🤖": 5931415565955503486,
    "👍": 5992199545151295755,
    "👎": 5994368422031397063,
    "👑": 5807868868886009920,
    "📍": 5778661935927004845,
    "📌": 5796440171364749940,
    "⭐": 5958376256788502078,
    "📊": 5931472654660800739,
    "📢": 6021418126061605425,
    "🎛": 5875431869842985304,
    "🧹": 6007942490076745785,
    "🧩": 5837069325034331827,
    "🎉": 5994502837327892086,
    "🎮": 5938413566624272793,
    "🎯": 6032949275732742941,
    "💬": 6030784887093464891,
    "🛠": 5988023995125993550,
    "💻": 5967816500415827773,
    "🖥": 5967816500415827773,
    "⚡": 5843553939672274145,
    "🔞": 5922610170034132416,
    "🎭": 5891093751555694829,
    "❤": 5994453058656931434,
    "🌞": 6005924903419646424,
    "🔖": 6030425896546996257,
}

# Telegram membatasi 100 entity per pesan.
MAX_ENTITIES = 100

_GLYPH = "[" + "".join(CUSTOM_EMOJI) + "]"
# Lewati emoji gabungan (ZWJ) dan yang memakai warna kulit.
_EMOJI = rf"(?<!\u200d)({_GLYPH})\ufe0f?(?![\ufe0f\u200d\U0001F3FB-\U0001F3FF])"
_EMOJI_RE = re.compile(_EMOJI)
_LEAD_RE = re.compile(rf"^\s*{_EMOJI}\s*")
_TRAIL_RE = re.compile(rf"\s*{_EMOJI}\s*$")
_SKIP = (
    raw.types.MessageEntityCode,
    raw.types.MessageEntityPre,
    raw.types.MessageEntityCustomEmoji,
)


def split_button_text(text: str) -> tuple[str, int | None]:
    lead = _LEAD_RE.search(text)
    label = text[lead.end():] if lead else text
    trail = _TRAIL_RE.search(label)
    if trail and (not lead or trail[1] == lead[1]):
        label = label[: trail.start()]
    match = lead or trail
    if not match or not label.strip():
        return text, None
    return label.strip(), CUSTOM_EMOJI[match[1]]


def _utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def add_custom_emoji(text: str, entities: list | None) -> list | None:
    result = list(entities or [])
    skip = [(e.offset, e.offset + e.length) for e in result if isinstance(e, _SKIP)]
    for match in _EMOJI_RE.finditer(text):
        if len(result) >= MAX_ENTITIES:
            break
        start = _utf16_len(text[: match.start()])
        length = _utf16_len(match[0])
        if any(start < end and begin < start + length for begin, end in skip):
            continue
        result.append(
            raw.types.MessageEntityCustomEmoji(
                offset=start, length=length, document_id=CUSTOM_EMOJI[match[1]]
            )
        )
    return sorted(result, key=lambda e: (e.offset, -e.length)) or entities


def patch_buttons():
    if getattr(InlineKeyboardButton, "_misskaty_emoji_patched", False):
        return
    orig_write = InlineKeyboardButton.write

    async def write(self, client):
        label, icon = split_button_text(self.text)
        if icon is None:
            return await orig_write(self, client)
        button = copy(self)
        button.text = label
        button.icon_custom_emoji_id = self.icon_custom_emoji_id or icon
        return await orig_write(button, client)

    InlineKeyboardButton.write = write
    InlineKeyboardButton._misskaty_emoji_patched = True


def patch_parser(client):
    orig_parse = client.parser.parse

    async def parse(text, mode=None):
        result = await orig_parse(text, mode)
        if (mode or client.parse_mode) == ParseMode.DISABLED:
            return result
        result["entities"] = add_custom_emoji(result["message"], result["entities"])
        return result

    client.parser.parse = parse

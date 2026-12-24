"""Understanding time in a question: "yesterday's lecture", "last week", "in March", "vor drei Tagen", "3月". In every language that LibreWispr listens to."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache

# For each language, without accents: the twelve months, the seven days (Monday first), and phrases. A phrase stands for a number of days (d), weeks (w), months (m)
# or years (y) from now: -1w is last week. With a # in it, the number is said. A + after the unit means "from then until now".
_WORDS = {
    "en": ("january february march april may june july august september october november december", "monday tuesday wednesday thursday friday saturday sunday", {
        "0d": "today|this (?:morning|afternoon|evening)|tonight|earlier today", "-1d": "yesterday|last night", "-2d": "(?:the )?day before yesterday", "0w": "this week(?! of)", "-1w": "last week(?! of)|(?:the )?previous week",
        "0m": "this month(?! of)", "-1m": "last month(?! of)|(?:the )?previous month", "0y": "this year", "-1y": "last year(?! of)", "-#d": "# days? ago", "-#w": "# weeks? ago", "-#m": "# months? ago", "-#y": "# years? ago",
        "-#d+": "(?:in |over |during |within )?(?:the )?(?:last|past) # days", "-#w+": "(?:in |over |during |within )?(?:the )?(?:last|past) # weeks", "-#m+": "(?:in |over |during |within )?(?:the )?(?:last|past) # months",
        "-7d+": "recently|lately|the other day|(?:in |over )?the last few days"}),
    "de": ("januar februar marz april mai juni juli august september oktober november dezember", "montag dienstag mittwoch donnerstag freitag samstag sonntag", {
        "0d": "heute", "-1d": "gestern", "-2d": "vorgestern", "0w": "diese woche|dieser woche", "-1w": "letzte woche|letzter woche|vorige woche", "0m": "diesen monat|diesem monat", "-1m": "letzten monat|letztem monat|vorigen monat",
        "0y": "dieses jahr|diesem jahr", "-1y": "letztes jahr|letztem jahr", "-#d": "vor # tag(?:en)?", "-#w": "vor # wochen?", "-#m": "vor # monat(?:en)?", "-#d+": "(?:in den )?letzten # tagen?", "-#w+": "(?:in den )?letzten # wochen", "-7d+": "neulich|kurzlich"}),
    "nl": ("januari februari maart april mei juni juli augustus september oktober november december", "maandag dinsdag woensdag donderdag vrijdag zaterdag zondag", {
        "0d": "vandaag", "-1d": "gisteren", "-2d": "eergisteren", "0w": "deze week", "-1w": "vorige week|afgelopen week", "0m": "deze maand", "-1m": "vorige maand|afgelopen maand", "0y": "dit jaar", "-1y": "vorig jaar",
        "-#d": "# dag(?:en)? geleden", "-#w": "# we(?:ek|ken) geleden", "-#m": "# maand(?:en)? geleden", "-7d+": "onlangs|laatst"}),
    "fr": ("janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre", "lundi mardi mercredi jeudi vendredi samedi dimanche", {
        "0d": "aujourd.?hui|ce matin", "-1d": "hier", "-2d": "avant.?hier", "0w": "cette semaine", "-1w": "(?:la )?semaine derniere|(?:la )?semaine passee", "0m": "ce mois(?:.ci)?", "-1m": "(?:le )?mois dernier|(?:le )?mois passe",
        "0y": "cette annee", "-1y": "(?:l.)?annee derniere", "-#d": "il y a # jours?", "-#w": "il y a # semaines?", "-#m": "il y a # mois", "-7d+": "recemment|dernierement|l.autre jour"}),
    "es": ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre", "lunes martes miercoles jueves viernes sabado domingo", {
        "0d": "hoy|esta manana", "-1d": "ayer|anoche", "-2d": "anteayer|antes de ayer", "0w": "esta semana", "-1w": "(?:la )?semana pasada", "0m": "este mes", "-1m": "(?:el )?mes pasado", "0y": "este ano", "-1y": "(?:el )?ano pasado",
        "-#d": "hace # dias?", "-#w": "hace # semanas?", "-#m": "hace # mes(?:es)?", "-7d+": "hace poco|recientemente|el otro dia"}),
    "it": ("gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre", "lunedi martedi mercoledi giovedi venerdi sabato domenica", {
        "0d": "oggi|stamattina", "-1d": "ieri", "-2d": "(?:l.)?altro ieri|avantieri", "0w": "questa settimana", "-1w": "(?:la )?settimana scorsa|(?:la )?scorsa settimana", "0m": "questo mese", "-1m": "(?:il )?mese scorso|(?:lo )?scorso mese",
        "0y": "quest.anno", "-1y": "(?:l.)?anno scorso", "-#d": "# giorn[oi] fa", "-#w": "# settiman[ae] fa", "-#m": "# mes[ei] fa", "-7d+": "di recente|recentemente|(?:l.)?altro giorno"}),
    "pt": ("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro", "segunda terca quarta quinta sexta sabado domingo", {
        "0d": "hoje", "-1d": "ontem", "-2d": "anteontem", "0w": "esta semana|essa semana", "-1w": "(?:a )?semana passada", "0m": "este mes", "-1m": "(?:o )?mes passado", "0y": "este ano", "-1y": "(?:o )?ano passado",
        "-#d": "ha # dias?|# dias? atras", "-#w": "ha # semanas?|# semanas? atras", "-#m": "ha # mes(?:es)?|# mes(?:es)? atras", "-7d+": "recentemente|(?:o )?outro dia"}),
    "pl": (r"stycz\w+ lut(?:y|ego|ym) mar(?:zec|ca|cu) kwie(?:cien|tnia|tniu) maj(?:a|u)? czerw(?:iec|ca|cu) lip(?:iec|ca|cu) sierp(?:ien|nia|niu) wrzes(?:ien|nia|niu) pazdz\w+ listopad\w* grud(?:zien|nia|niu)", r"poniedzial(?:ek|ku) wtor(?:ek|ku) srod[aeyo] czwart(?:ek|ku) piat(?:ek|ku) sobot[aeyo] niedziel[aeio]", {
        "0d": "dzis(?:iaj)?", "-1d": "wczoraj", "-2d": "przedwczoraj", "0w": "(?:w )?tym tygodniu", "-1w": "(?:w )?(?:zeszlym|ubieglym|poprzednim) tygodniu", "0m": "(?:w )?tym miesiacu", "-1m": "(?:w )?(?:zeszlym|ubieglym|poprzednim) miesiacu",
        "0y": "(?:w )?tym roku", "-1y": "(?:w )?(?:zeszlym|ubieglym) roku", "-#d": "# dni temu", "-#w": "# tygodni[ea]? temu", "-#m": "# miesi[ea]\\w* temu", "-7d+": "niedawno|ostatnio"}),
    "el": (r"ιανουαρι\w+ φεβρουαρι\w+ μαρτι\w+ απριλι\w+ μαι(?:οσ|ου|ο) ιουνι\w+ ιουλι\w+ αυγουστ\w+ σεπτεμβρι\w+ οκτωβρι\w+ νοεμβρι\w+ δεκεμβρι\w+", "δευτερα τριτη τεταρτη πεμπτη παρασκευη σαββατο κυριακη", {
        "0d": "σημερα", "-1d": "χθεσ|χτεσ|εχθεσ", "-2d": "προχθεσ|προχτεσ", "0w": "αυτη την? εβδομαδα", "-1w": "(?:την )?περασμενη εβδομαδα|(?:την )?προηγουμενη εβδομαδα", "0m": "αυτον? τον? μηνα", "-1m": "(?:τον )?περασμενο μηνα|(?:τον )?προηγουμενο μηνα",
        "0y": "φετοσ", "-1y": "περσι|περυσι", "-#d": "πριν (?:απο )?# μερ(?:εσ|α)", "-#w": "πριν (?:απο )?# εβδομαδ(?:εσ|α)", "-#m": "πριν (?:απο )?# μην(?:εσ|α)", "-7d+": "προσφατα|τισ προαλλεσ"}),
    "ar": ("يناير فبراير مارس ابريل مايو يونيو يوليو اغسطس سبتمبر اكتوبر نوفمبر ديسمبر", "الاثنين الثلاثاء الاربعاء الخميس الجمعة السبت الاحد", {
        "0d": "اليوم", "-1d": "امس|البارحة", "-2d": "اول امس", "0w": "هذا الاسبوع", "-1w": "الاسبوع الماضي", "0m": "هذا الشهر", "-1m": "الشهر الماضي", "0y": "هذا العام|هذه السنة", "-1y": "العام الماضي|السنة الماضية",
        "-#d": "(?:قبل|منذ) # (?:ايام|يوم)", "-#w": "(?:قبل|منذ) # (?:اسابيع|اسبوع)", "-#m": "(?:قبل|منذ) # (?:اشهر|شهر)", "-7d+": "مؤخرا"}),
    "vi": ("", "", {
        "0d": "hom nay|sang nay", "-1d": "hom qua|toi qua", "-2d": "hom kia", "0w": "tuan nay", "-1w": "tuan truoc", "0m": "thang nay", "-1m": "thang truoc", "0y": "nam nay", "-1y": "nam ngoai", "-#d": "# ngay truoc", "-#w": "# tuan truoc", "-#m": "# thang truoc", "-7d+": "gan day"}),
    "zh": ("", "", {
        "0d": "今天|今早", "-1d": "昨天|昨晚", "-2d": "前天", "0w": "这周|本周|这个?星期|這週", "-1w": "上周|上个?星期|上個?星期|上週", "0m": "这个月|本月|這個月", "-1m": "上个月|上個月", "0y": "今年", "-1y": "去年",
        "-#d": "#\\s*天前", "-#w": "#\\s*(?:周|个?星期|個星期|週)前", "-#m": "#\\s*(?:个|個)月前", "-7d+": "最近|前几天|前幾天"}),
    "ja": ("", "", {
        "0d": "今日|今朝", "-1d": "昨日|昨夜", "-2d": "おととい|一昨日", "0w": "今週", "-1w": "先週", "0m": "今月", "-1m": "先月", "0y": "今年", "-1y": "去年|昨年", "-#d": "#\\s*日前", "-#w": "#\\s*週間前", "-#m": "#\\s*(?:か|ヶ|カ)月前", "-7d+": "最近|この間|先日"}),
    "ko": ("", "", {
        "0d": "오늘", "-1d": "어제", "-2d": "그저께|그제", "0w": "이번\\s*주", "-1w": "지난\\s*주", "0m": "이번\\s*달", "-1m": "지난\\s*달", "0y": "올해", "-1y": "작년|지난해", "-#d": "#\\s*일\\s*전", "-#w": "#\\s*주\\s*전", "-#m": "#\\s*(?:달|개월)\\s*전", "-7d+": "최근|얼마\\s*전"}),
}
_ASIAN_DAYS = {"一月월": 0, "二火화": 1, "三水수": 2, "四木목": 3, "五金금": 4, "六土토": 5, "日天일": 6}
_NUMBERS = {w: n for n, words in enumerate((
    "", "a an one ein einem einer einen een un une una uno um uma jeden jednego ena mia ενα μια واحد mot 一 한", "two couple zwei twee deux dos due dois duas dwa dwoch δυο اثنين hai 两 二 兩 두", "three few drei drie trois tres tre trzy τρεισ τρια ثلاثة ba 三 세",
    "four vier quatre cuatro quattro quatro cztery τεσσερισ اربعة bon 四 네", "five funf vijf cinq cinco cinque piec πεντε خمسة nam 五 다섯", "six sechs zes seis sei szesc εξι ستة sau 六", "seven sieben zeven sept siete sette sete siedem سبعة bay 七",
    "eight acht huit ocho otto oito osiem ثمانية tam 八", "nine neun negen neuf nueve nove dziewiec تسعة chin 九", "ten zehn tien dix diez dieci dez dziesiec عشرة muoi 十")) for w in words.split()}
_PAST = re.compile(r"\b(?:did|was|were|said|told|talked|discussed|decided|agreed|mentioned|promised|recorded|dictated|asked|happened|went)\b|'s (?:lecture|class|meeting|call|memo|talk|recording|session|seminar)")
# With the name of a month or a day, more is needed: "what did we say in August" is about when it was said, "how much did it cost in August" isn't.
_SAYING = re.compile(r"\b(?:say|said|tell|told|talk(?:ed)?|discuss(?:ed)?|decided?|agreed?|mention(?:ed)?|promised?|record(?:ed)?|dictated?|ask(?:ed)?|gesagt|sagte|gesprochen|besprochen|beschlossen|entschieden|gezegd|besproken|besloten|"
                     r"dit|parle|decidimos|dije|dijo|dijimos|hablamos|acordamos|detto|parlato|deciso|disse|falamos|powiedzial\w*|mowil\w*)\b|\b(?:lecture|class|meeting|call|memo|talk|recording|session|seminar|vorlesung|besprechung|reunion|riunione|vergadering)\b")
_SEASONS = {"spring": (3, 5), "summer": (6, 8), "autumn": (9, 11), "fall": (9, 11), "winter": (12, 2)}


@dataclass
class Span:
    start: float
    end: float
    words: str  # as it was said
    sure: bool  # it says when something was said. Otherwise it may be what the question is about: "What is due on Friday?"

    @property
    def near(self) -> bool:
        """A certain day or week, which is as good as naming the entry itself."""
        return self.sure and self.end - self.start <= 9 * 86400

    @property
    def label(self) -> str:
        a, b = date.fromtimestamp(self.start) if self.start > 0 else None, date.fromtimestamp(self.end - 1)
        if a is None:
            return f"before {b + timedelta(days=1):%B} {(b + timedelta(days=1)).day}"
        return f"{a:%B} {a.day}, {a.year}" + ("" if a == b else f" to {b:%B} {b.day}, {b.year}")


def is_date(word: str) -> bool:
    """A month or a day of the week?"""
    return any(re.fullmatch(k, word) for names in _names() for k in names)


def fold(text: str) -> str:
    """Lower case without accents, for comparing. Chinese, Japanese and Korean stay as they are."""
    out = []
    for c in unicodedata.normalize("NFC", text).casefold():
        out.append(c if ord(c) < 128 or "\u3040" <= c <= "\u9fff" or "\uac00" <= c <= "\ud7a3" else "".join(d for d in unicodedata.normalize("NFKD", c) if not unicodedata.combining(d)))
    return "".join(out).translate(_SPECIAL)


_SPECIAL = str.maketrans({"’": "'", "‘": "'", "đ": "d", "ł": "l", "ø": "o", "æ": "ae", "œ": "oe", "ı": "i", "أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ـ": ""})


@lru_cache(maxsize=1)
def _patterns() -> list[tuple[re.Pattern, str]]:
    number = r"(\d{1,3}|" + "|".join(sorted(map(re.escape, _NUMBERS), key=len, reverse=True)) + r")(?: of)?"
    out = []
    for lang, (_, _, phrases) in _WORDS.items():
        for code, words in phrases.items():
            words = words.replace("#", number)
            out.append((re.compile(words if lang in ("zh", "ja", "ko") else rf"(?<!\w)(?:{words})(?!\w)"), code))
    return sorted(out, key=lambda p: ("#" not in p[1], -len(p[0].pattern)))  # "three days ago" and "day before yesterday" before the shorter ones


@lru_cache(maxsize=1)
def _names() -> tuple[dict[str, int], dict[str, int]]:
    """Patterns for all months and days, and which one each is."""
    months, days = {}, {}
    for m, d, _ in _WORDS.values():
        months.update({w: i + 1 for i, w in enumerate(m.split())})
        days.update({w: i for i, w in enumerate(d.split())})
    return months, days


def _day(d: date) -> float:
    return datetime(d.year, d.month, d.day).timestamp()


def _month(year: int, month: int) -> tuple[date, date]:
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    return date(year, month, 1), date(year + month // 12, month % 12 + 1, 1)


def _from_now(code: str, n: int, now: datetime) -> tuple[date, date]:
    """What a code from the table above stands for: the first day, and the day after the last."""
    today, unit, back = now.date(), code.rstrip("+")[-1], n if "#" in code else -int(code.rstrip("+")[:-1])
    if unit == "d":
        a = today - timedelta(days=back)
        b = a + timedelta(days=1)
    elif unit == "w":
        a = today - timedelta(days=today.weekday() + 7 * back + (1 if back else 0))  # weeks begin on Sunday for some
        b = a + timedelta(days=8)
    elif unit == "m":
        a, b = _month(today.year, today.month - back)
    else:
        a, b = date(today.year - back, 1, 1), date(today.year - back + 1, 1, 1)
    return a, today + timedelta(days=1) if code.endswith("+") else b


def find(question: str, now: float) -> Span | None:
    """The time a question talks about, if it does."""
    q, today = fold(question), datetime.fromtimestamp(now)
    past = bool(_PAST.search(q))
    for rx, code in _patterns():
        if m := rx.search(q):
            n = next((int(g) if g.isdigit() else _NUMBERS[g] for g in m.groups() if g), 0)
            a, b = _from_now(code, n, today)
            return Span(_day(a), _day(b), m[0], past or not code.startswith("0"))
    if m := re.search(r"\b(?:last|this|in|during|over) (?:the )?(spring|summer|autumn|fall|winter)\b(?: (\d{4}))?", q):
        first, last = _SEASONS[m[1]]
        year = int(m[2]) if m[2] else today.year if (today.month >= first) else today.year - 1
        a, b = _month(year, first)[0], _month(year + (last < first), last)[1]
        return Span(_day(a), _day(b), m[0], past)
    past = bool(_SAYING.search(q))
    found = _date(q, today)
    if not found:
        return None
    a, b, words, at = found
    if a.year > today.year or a > today.date():
        return None  # still to come: that's what the question is about, not when something was said
    lead = q[:at].rstrip().split(" ")[-1]
    if lead in ("since", "after", "seit", "depuis", "desde", "dal", "od", "sinds"):
        return Span(_day(a), now + 1, words, past)
    if lead in ("before", "until", "vor", "avant", "antes", "przed", "prima"):
        return Span(0, _day(a), words, past)
    return Span(_day(a), _day(b), words, past)


def _date(q: str, now: datetime) -> tuple[date, date, str, int] | None:
    """A day or a month that is named: "March 3", "3. März", "in March", "on Monday", "3月5日"."""
    def made(year: int, month: int, day: int) -> date | None:
        try:
            return date(year, month, day)
        except ValueError:
            return None

    def latest(month: int, day: int = 1) -> int:  # the year of the last time it was that month
        return now.year if (month, day) <= (now.month, now.day) else now.year - 1
    months, days = _names()
    if (m := re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", q)) and (d := made(int(m[1]), int(m[2]), int(m[3]))):
        return d, d + timedelta(days=1), m[0], m.start()
    if m := re.search(r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*[月월](?:\s*(\d{1,2})\s*[日号號일])?|\bthang (\d{1,2})\b", q):
        month, day = int(m[2] or m[4]), int(m[3] or 0)
        if 1 <= month <= 12 and (d := made(int(m[1] or latest(month, day or 1)), month, day or 1)):
            return d, d + timedelta(days=1) if day else _month(d.year, d.month)[1], m[0], m.start()
    name = "|".join(sorted(months, key=len, reverse=True))
    for m in re.finditer(rf"(?:\b(\d{{1,2}})(?:st|nd|rd|th|\.|er|o)? (?:of |de |di )?)?(?<!\w)({name})(?!\w)(?: (\d{{1,2}})(?:st|nd|rd|th)?(?!\d))?(?:,? (?:of |de )?(\d{{4}}))?", q):
        month = next(v for k, v in months.items() if re.fullmatch(k, m[2]))
        day = int(m[1] or m[3] or 0)
        if m[2] in ("may", "march", "mars") and not (day or m[4] or re.search(r"\b(?:in|last|since|before|until|during|of|en|le) $", q[:m.start()])):
            continue  # "may I", "we march"
        d = made(int(m[4] or latest(month, day or 1)), month, day or 1)
        if d:
            return d, d + timedelta(days=1) if day else _month(d.year, d.month)[1], m[0], m.start()
    if m := re.search(rf"(?<!\w)({'|'.join(days)})(?:'?s)?(?!\w)", q):
        back = (now.weekday() - next(v for k, v in days.items() if re.fullmatch(k, m[1]))) % 7 or 7
    elif m := re.search(r"(?:星期|礼拜|禮拜|周|週)([一二三四五六日天])|([月火水木金土日])曜|([월화수목금토일])요일", q):
        back = (now.weekday() - next(v for k, v in _ASIAN_DAYS.items() if (m[1] or m[2] or m[3]) in k)) % 7 or 7
    elif m := re.search(r"\b(?:in|since|before|anno|en|im jahr) (20\d\d)\b", q):
        return date(int(m[1]), 1, 1), date(int(m[1]) + 1, 1, 1), m[1], m.start(1)
    else:
        return None
    d = now.date() - timedelta(days=back)
    return d, d + timedelta(days=1), m[0], m.start()

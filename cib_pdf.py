"""ЗМС-ийн «Зээлийн мэдээллийн лавлагаа» PDF-ийг AI-гүйгээр, тодорхой дүрмээр унших.

Загвар (Бүрэн скор ЗМС, ЗГ-ын 2023 оны 100-р тогтоол, e-Mongolia):
  ЗЭЭЛДЭГЧИЙН МЭДЭЭЛЭЛ (РД, овог, нэр, яс үндэс, хүйс, хаяг …, «Лавлагааны зориулалт»)
  → «# Төрөл Валют Анх олгосон …» хүснэгт (зээлдэгчийн өөрийн зээл)
  → «ХАМТРАН ЗЭЭЛДЭГЧЭЭР ОРСОН ӨР ТӨЛБӨРҮҮД» хүснэгт (+ үндсэн зээлдэгчийн нэр, РД)
  → «Тайлбар : …» хөл, «2026 оны 12-р сарын 12-ны өдөр».

Хувийн мэдээлэл: эхний хүснэгтийн толгойноос ӨМНӨХ текстийг (зээлдэгчийн блок) огт уншихгүй.
Мөр бүрээс ЗӨВХӨН `privacy.LOAN_FIELDS`-ийг гаргана; хамтран зээлдэгчийн мөрийн үндсэн зээлдэгчийн
нэр, РД, барьцааны гэрчилгээний дугаар, «Тайлбар» баганыг хаяна. Эх текстийг хаана ч хадгалахгүй.
"""
import re

import privacy

TITLE_RE = re.compile(r"зээлийн\s+мэдээллийн\s+лавлагаа", re.IGNORECASE)
HEADER_RE = re.compile(r"#\s*Төрөл\s+Валют")
CO_RE = re.compile(r"ХАМТРАН\s+ЗЭЭЛДЭГЧЭЭР\s+ОРСОН", re.IGNORECASE)
FOOTER_RE = re.compile(r"(Тайлбар\s*:|ТӨРИЙН\s+ҮЙЛЧИЛГЭЭНИЙ\s+НЭГДСЭН)")
REPORT_DATE_RE = re.compile(r"(\d{4})\s*оны\s*(\d{1,2})\s*-?\s*р\s+сарын\s+(\d{1,2})")

NUM = r"-?\d[\d,]*(?:\.\d+)?"
DATE = r"\d{4}-\d{2}-\d{2}"
# Нэг мөр: # Төрөл Валют Анх_олгосон Хүү Олгосон Төлөгдөх Төлөгдсөн Сүүлд_шинэчлэгдсэн(+цаг) Үлдэгдэл Хэтэрсэн
ROW_RE = re.compile(
    rf"(?<!\S)(?P<n>\d{{1,3}})\s+(?P<product>[^\d\[\]\-]{{2,40}}?)\s+(?P<cur>[A-Z]{{3}})\s+(?P<orig>{NUM})\s+"
    rf"(?P<rate>\d+(?:[.,]\d+)?)\s+(?P<opened>{DATE})\s+(?P<mat>{DATE}|-)\s+(?P<closed>{DATE}|-)\s+"
    rf"(?P<upd>{DATE})(?:\s+\d{{1,2}}:\d{{2}}(?::\d{{2}})?)?\s+(?P<bal>{NUM})\s+(?P<od>Тийм|Үгүй)")
KIND_RE = re.compile(r"\[(Банк|ББСБ|ХЗХ|[^\[\]\d]{2,20})\]\s*")
KINDS = {"банк": "bank", "ббсб": "nbfi"}
# Зээлдүүлэгчийн нэр эдгээр үгээр төгсдөг (Хаан банк, Покет ББСБ, … ХХК)
LENDER_END_RE = re.compile(r"^(.*?(?:(?<!\S)(?:банк|Банк|БАНК|ББСБ|ХХК|ХЗХ|ТӨХК|ХК)(?!\S)))")
CAPS_TAIL_RE = re.compile(r"(?:\s+[А-ЯЁӨҮ]{2,}(?:-[А-ЯЁӨҮ]+)?)+\s*$")


def _clean(text: str) -> str:
    t = re.sub(r"\s+", " ", text or "")
    # PDF-ийн баганад хуваагдсан огноо: «2025-11- 17» → «2025-11-17»
    return re.sub(r"(\d{4}-\d{2}-)\s+(\d{2})(?!\d)", r"\1\2", t)


def _lender(rest: str, co: bool):
    """Мөрийн үлдсэн хэсгээс (барьцаа … [ББСБ] Нэр … Тайлбар) зөвхөн зээлдүүлэгчийн нэр, төрлийг гаргана."""
    tags = list(KIND_RE.finditer(rest))
    if not tags:
        return "Зээлдүүлэгч", "other"
    tag = tags[-1]
    kind = KINDS.get(tag.group(1).strip().lower(), "other")
    name = rest[tag.end():]
    # Хамтран зээлдэгч: «Хаан банк БОЛД АА12345678 -» → РД-ээс хойшхыг, РД-ийн өмнөх том үсгийн нэрийг хаяна
    rd = privacy.RD_RE.search(name)
    if rd:
        name = name[:rd.start()]
    m = LENDER_END_RE.match(name)
    if m:  # «… банк/ББСБ/ХХК»-аар таслана — араас нь ирэх нэр, тайлбар хаягдана
        name = m.group(1)
    else:
        name = re.sub(r"(\s+-)+\s*$", "", name)
        if co or rd:  # үндсэн зээлдэгчийн том үсгийн нэрийг хаяна
            name = CAPS_TAIL_RE.sub("", name)
    name = privacy.scrub(privacy.LONG_ID_RE.sub("", name)).strip(" -")
    return (name or "Зээлдүүлэгч")[:40], kind


def _num(s: str):
    return float(s.replace(",", "")) if s else 0.0


def parse(text: str):
    """Лавлагааны текстээс зээлийн мөрүүд (`privacy.LOAN_FIELDS`) буцаана.

    None → ЗМС-ийн лавлагааны загвар танигдсангүй (өөр баримт, эсвэл бүтэц өөрчлөгдсөн).
    [] → лавлагаа зөв боловч зээл байхгүй.
    """
    t = _clean(text)
    head = HEADER_RE.search(t)
    if not head or not TITLE_RE.search(t[:head.start()]):
        return None
    d = REPORT_DATE_RE.search(t)
    report_date = f"{int(d.group(1)):04d}-{int(d.group(2)):02d}-{int(d.group(3)):02d}" if d else None
    body = t[head.start():]  # зээлдэгчийн блокийг ХАЯНА
    foot = FOOTER_RE.search(body)
    body = body[:foot.start()] if foot else body
    co = CO_RE.search(body)
    sections = [("own", body[:co.start()] if co else body)] + ([("co_borrower", body[co.end():])] if co else [])

    rows = []
    for section, s in sections:
        ms = list(ROW_RE.finditer(s))
        # Дугаарлалт 1..n дараалсан байх ёстой — үгүй бол мөр алдсан гэж үзээд загварыг танигдаагүй гэнэ
        if [int(m.group("n")) for m in ms] != list(range(1, len(ms) + 1)):
            return None
        # Хүснэгтэд мөр байгаа хэрнээ нэгийг ч танихгүй бол бүтэц өөрчлөгдсөн
        if not ms and re.search(r"(?<!\S)1\s+\S+.*?\b(MNT|USD|CNY|EUR)\b", s):
            return None
        for i, m in enumerate(ms):
            rest = s[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(s)]
            lender, kind = _lender(rest, section == "co_borrower")
            od = m.group("od") == "Тийм"
            rows.append({
                "section": section, "lender": lender, "lender_kind": kind,
                "product": m.group("product").strip(), "currency": m.group("cur"),
                "original": _num(m.group("orig")), "rate": _num(m.group("rate").replace(",", ".")),
                "opened": m.group("opened"), "maturity": None if m.group("mat") == "-" else m.group("mat"),
                "closed": None if m.group("closed") == "-" else m.group("closed"),
                "balance": _num(m.group("bal")), "overdue": od, "overdue_days": None,
                "report_date": report_date,
            })
    return privacy.loan_only(rows)

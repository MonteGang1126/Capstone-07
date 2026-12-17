"""ЗМС-ийн «Зээлийн мэдээллийн лавлагаа» PDF-ийг AI-гүйгээр, тодорхой дүрмээр унших.

Загвар (Бүрэн скор ЗМС, ЗГ-ын 2023 оны 100-р тогтоол, e-Mongolia):
  ЗЭЭЛДЭГЧИЙН МЭДЭЭЛЭЛ (РД, овог, нэр, яс үндэс, хүйс, хаяг …, «Лавлагааны зориулалт»)
  → «# Төрөл Валют Анх олгосон … Олгосон байгууллага Тайлбар» хүснэгт (зээлдэгчийн өөрийн зээл)
  → «ХАМТРАН ЗЭЭЛДЭГЧЭЭР ОРСОН ӨР ТӨЛБӨРҮҮД» хүснэгт (+ үндсэн зээлдэгчийн нэр, РД)
  → «Тайлбар : …» тэмдэглэл.
  Хуудас БҮРИЙН төгсгөлд «ТӨРИЙН ҮЙЛЧИЛГЭЭНИЙ НЭГДСЭН СИСТЕМЭЭР … огноо, хаяг, серийн дугаар» хөл давтагдана.

Олон хуудас, олон мөр: `app.pdf_text` хуудсуудыг PAGE_BREAK-аар тусгаарлана → хуудас бүрийн хөлийг тухайн
хуудсанд нь хасаж нэгтгэнэ (хуудасны заагт тасарсан мөр дахин нийлнэ) → давтагдсан хүснэгтийн толгойг хасна.

Хувийн мэдээлэл: эхний хүснэгтийн толгойноос ӨМНӨХ текстийг (зээлдэгчийн блок) огт уншихгүй.
Мөр бүрээс ЗӨВХӨН `privacy.LOAN_FIELDS`-ийг гаргана; хамтран зээлдэгчийн мөрийн үндсэн зээлдэгчийн
нэр, РД, барьцааны гэрчилгээний дугаар, «Тайлбар» баганыг хаяна. Эх текстийг хаана ч хадгалахгүй.
"""
import re

import privacy

PAGE_BREAK = "\f"  # app.pdf_text хуудсуудыг үүгээр тусгаарлана
TITLE_RE = re.compile(r"зээлийн\s+мэдээллийн\s+лавлагаа", re.IGNORECASE)
HEADER_RE = re.compile(r"#\s*Төрөл\s+Валют")
# Баганын толгой бүхэлдээ («# Төрөл Валют … Тайлбар»); огноо агуулахгүй тул мөр рүү халихгүй
TABLE_HEAD_RE = re.compile(r"#\s*Төрөл\s+Валют(?:(?!\d{4}-\d{2}).){0,700}?(?<!\S)Тайлбар(?!\s*:)")
CO_RE = re.compile(r"ХАМТРАН\s+ЗЭЭЛДЭГЧЭЭР\s+ОРСОН", re.IGNORECASE)
PAGE_FOOTER_RE = re.compile(r"ТӨРИЙН\s+ҮЙЛЧИЛГЭЭНИЙ\s+НЭГДСЭН")  # хуудас бүрийн хөл
END_RE = re.compile(r"Тайлбар\s*:")  # лавлагааны төгсгөлийн тэмдэглэл
REPORT_DATE_RE = re.compile(r"(\d{4})\s*оны\s*(\d{1,2})\s*-?\s*р\s+сарын\s+(\d{1,2})")

NUM = r"-?\d[\d,]*(?:\.\d+)?"
DATE = r"\d{4}-\d{2}-\d{2}"
# Нэг мөр: # Төрөл Валют Анх_олгосон Хүү Олгосон Төлөгдөх Төлөгдсөн Сүүлд_шинэчлэгдсэн(+цаг) Үлдэгдэл Хэтэрсэн
ROW_RE = re.compile(
    rf"(?<!\S)(?P<n>\d{{1,3}})\s+(?P<product>[^\d\[\]]{{2,60}}?)\s+(?P<cur>[A-Z]{{3}})\s+(?P<orig>{NUM})\s+"
    rf"(?P<rate>\d+(?:[.,]\d+)?|-)\s+(?P<opened>{DATE})\s+(?P<mat>{DATE}|-)\s+(?P<closed>{DATE}|-)\s+"
    rf"(?P<upd>{DATE})(?:\s+\d{{1,2}}:\d{{2}}(?::\d{{2}})?)?\s+(?P<bal>{NUM})\s+(?P<od>Тийм|Үгүй)")
# Мөрийн эхлэл шиг харагдах бүхэн (№ Төрөл ВАЛЮТ тоо): танигдаагүй мөрийг илрүүлэх, өмнөх мөрийн үлдэгдлийг таслахад
LOOSE_ROW_RE = re.compile(r"(?<!\S)(?P<n>\d{1,3})\s+[^\d\[\]]{2,60}?\s+[A-Z]{3}\s+-?\d")
KIND_RE = re.compile(r"\[(Банк|ББСБ|ХЗХ|[^\[\]\d]{2,20})\]\s*")
KINDS = {"банк": "bank", "ббсб": "nbfi"}
# Зээлдүүлэгчийн нэр эдгээр үгээр төгсдөг (Хаан банк, Покет ББСБ, … ХХК)
LENDER_END_RE = re.compile(
    r"^(.*?(?:(?<!\S)(?:банк|Банк|БАНК|ББСБ|ХХК|ХЗХ|ТӨХК|ХК|LLC|корпораци|Корпораци)(?!\S)))")
CAPS_TAIL_RE = re.compile(r"(?:\s+[А-ЯЁӨҮ]{2,}(?:-[А-ЯЁӨҮ]+)?)+\s*$")


def _clean(text: str) -> str:
    t = re.sub(r"\s+", " ", text or "")
    # PDF-ийн баганад хуваагдсан огноо: «2025-11- 17», «2025- 11-17» → «2025-11-17»
    return re.sub(r"(?<!\d)(\d{4})\s*-\s*(\d{2})\s*-\s*(\d{2})(?!\d)", r"\1-\2-\3", t)


def strip_page_footers(text: str, footer_re=PAGE_FOOTER_RE) -> str:
    """Хуудас бүрийн (PAGE_BREAK-аар тусгаарласан) хөлийг тухайн хуудсанд нь хасаж, хуудсуудыг нэгтгэнэ."""
    out = []
    for page in (text or "").split(PAGE_BREAK):
        m = footer_re.search(page)
        out.append(page[:m.start()] if m else page)
    return "\n".join(out)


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
        name = CAPS_TAIL_RE.sub("", name)  # үндсэн зээлдэгчийн том үсгийн нэрийг хаяна
        # Төгсгөлийн үг танигдаагүй → эхний хэдэн үгийг л авна (араас нь ирж болох хүний нэрийг хаяна)
        name = " ".join(name.split()[:3 if (co or rd) else 4])
    name = privacy.scrub(privacy.LONG_ID_RE.sub("", name)).strip(" -")
    return (name or "Зээлдүүлэгч")[:40], kind


def _num(s: str):
    return float(s.replace(",", "")) if s and s != "-" else 0.0


def parse(text: str, info: dict | None = None):
    """Лавлагааны текстээс зээлийн мөрүүд (`privacy.LOAN_FIELDS`) буцаана.

    `text`: хуудсуудыг PAGE_BREAK-аар тусгаарласан текст (`app.pdf_text`). Хуудас, мөрийн тоо хязгааргүй.
    None → ЗМС-ийн лавлагааны загвар танигдсангүй (өөр баримт, эсвэл бүтэц өөрчлөгдсөн).
    [] → лавлагаа зөв боловч зээл байхгүй.
    `info` өгвөл info["missing"] = [(section, №), …]: мөр шиг харагдсан боловч уншиж чадаагүй мөрүүд.
    Бусад мөрийг уншина; апп хэрэглэгчид гараар нэмэхийг сануулна.
    """
    raw = _clean(text)
    t = _clean(strip_page_footers(text))
    head = HEADER_RE.search(t)
    if not head or not TITLE_RE.search(t[:head.start()]):
        return None
    d = REPORT_DATE_RE.search(raw)  # лавлагааны огноо хөлд байдаг тул хөл хасахаас өмнөх текстээс
    report_date = f"{int(d.group(1)):04d}-{int(d.group(2)):02d}-{int(d.group(3)):02d}" if d else None
    body = t[head.start():]  # зээлдэгчийн блокийг ХАЯНА
    end = END_RE.search(body)
    body = body[:end.start()] if end else body
    co = CO_RE.search(body)
    sections = [("own", body[:co.start()] if co else body)] + ([("co_borrower", body[co.end():])] if co else [])

    rows, missing = [], []
    for section, s in sections:
        s = TABLE_HEAD_RE.sub(" ", s)  # эхний болон хуудас бүрт давтагдсан баганын толгой
        ms, last = [], 0
        for m in ROW_RE.finditer(s):  # дугаар дараалан өсөх ёстой (хэдэн мөр алдсан ч); андуурсан тоог алгасна
            if last < int(m.group("n")) <= last + 5:
                ms.append(m)
                last = int(m.group("n"))
        got = {int(m.group("n")) for m in ms}
        loose = {int(m.group("n")) for m in LOOSE_ROW_RE.finditer(s)}
        if not ms:
            if 1 in loose:  # хүснэгтэд мөр байгаа хэрнээ нэгийг ч танихгүй → бүтэц өөрчлөгдсөн
                return None
            continue
        # Дутуу мөр: танигдсан дугааруудын хоорондох цоорхой + сүүлийнхийн араас дараалан ирсэн танигдаагүй мөр
        gone, top = set(range(1, max(got))) - got, max(got)
        while top + 1 in loose:
            top += 1
            gone.add(top)
        missing += [(section, n) for n in sorted(gone)]
        for i, m in enumerate(ms):
            rest = s[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(s)]
            nxt = LOOSE_ROW_RE.search(rest)  # танигдаагүй дараагийн мөрийн зээлдүүлэгчийг энэ мөрт бүү холь
            rest = rest[:nxt.start()] if nxt else rest
            lender, kind = _lender(rest, section == "co_borrower")
            rows.append({
                "section": section, "lender": lender, "lender_kind": kind,
                "product": m.group("product").strip(), "currency": m.group("cur"),
                "original": _num(m.group("orig")), "rate": _num(m.group("rate").replace(",", ".")),
                "opened": m.group("opened"), "maturity": None if m.group("mat") == "-" else m.group("mat"),
                "closed": None if m.group("closed") == "-" else m.group("closed"),
                "balance": _num(m.group("bal")), "overdue": m.group("od") == "Тийм", "overdue_days": None,
                "report_date": report_date,
            })
    if info is not None:
        info["missing"] = missing
    return privacy.loan_only(rows)

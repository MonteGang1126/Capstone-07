"""Хувийн мэдээллээс хамгаалах.

Дүрэм: өгөгдлийн санд ЗӨВХӨН зээлтэй холбоотой мэдээлэл хадгална.
Регистрийн дугаар, ургийн овог, овог, эцэг/эхийн нэр, нэр, яс үндэс, хүйс, төрсөн огноо,
оршин суугаа хаяг, утас, и-мэйл зэргийг ХЭЗЭЭ Ч хадгалахгүй.

- `scrub(text)`: чөлөөт текстээс (чат, тэмдэглэл, зээлдүүлэгчийн нэр) РД, утас, и-мэйлийг арилгана.
- `strip_report(text)`: ЗМС-ийн лавлагааны текстээс хувийн мэдээллийн мөрүүдийг AI руу илгээхээс өмнө хасна.
- `LOAN_FIELDS`: лавлагаанаас хүлээн авах цорын ганц талбарууд (whitelist).
"""
import re

# Монгол РД: 2 кирилл үсэг + 8 оронтой тоо (зай, зураастай байж болно)
RD_RE = re.compile(r"[А-ЯЁӨҮа-яёөү]{2}[\s\-]?\d{2}[\s\-]?\d{2}[\s\-]?\d{2}[\s\-]?\d{2}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?976[\s\-]?)?[5-9]\d{3}[\s\-]?\d{4}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

# Эдгээр түлхүүр үг агуулсан мөрийг лавлагаанаас хасна (талбарын нэр + утга нэг мөрөнд байдаг)
# «Байгууллагын нэр: Хаан банк» гэх мөрийг хасахгүйн тулд «нэр/овог»-ыг зөвхөн мөрийн эхэнд, эсвэл «овог нэр» хэлбэрээр барина.
PII_LINE_RE = re.compile(
    r"(регистр|\bРД\b|ургийн\s*овог|овог\s*,?\s*нэр|^\s*(овог|нэр|харилцагч(ийн)?\s*нэр)\s*[:\-]|эцэг|эх(ийн)?\s*нэр|"
    r"яс\s*үндэс|үндэс\s*угсаа|хүйс|төрсөн|хаяг|оршин\s*суу|утас|и-?мэйл|e-?mail|иргэний\s*үнэмлэх|паспорт|гэрийн)",
    re.IGNORECASE | re.MULTILINE)

# ЗМС-ийн лавлагааны (Бүрэн скор ЗМС, ЗГ-ын 100-р тогтоолын загвар) «ЗЭЭЛДЭГЧИЙН МЭДЭЭЛЭЛ» блок:
# PDF-ээс текст гаргахад шошго, утга тусдаа мөрөнд хуваагддаг тул блокыг БҮХЭЛД нь хасна.
BORROWER_BLOCK_START = re.compile(r"зээлдэгчийн\s+мэдээлэл", re.IGNORECASE)
BORROWER_BLOCK_END = re.compile(r"(лавлагааны\s+зориулалт|^\s*#\s|төрөл\s+валют|\bвалют\b)", re.IGNORECASE)
# Хамтран зээлдэгчийн хүснэгтэд үндсэн зээлдэгчийн НЭР (том үсгээр) РД-ийн өмнө байдаг
CAPS_NAME_BEFORE_RD = re.compile(r"[А-ЯЁӨҮ]{3,}(?:\s+[А-ЯЁӨҮ]{3,})?\s+(?=[А-ЯЁӨҮа-яёөү]{2}[\s\-]?\d{8})")
# Барьцаа хөрөнгийн гэрчилгээний дугаар г.м. урт тодорхойлогч ([Y2205075481000819807])
LONG_ID_RE = re.compile(r"\[?[A-ZА-ЯЁӨҮ]?\d{12,}\]?")

# ЗМС-ийн лавлагаанаас хүлээн авах цорын ганц талбарууд (хүснэгтийн түүхий утга; тооцоог сервер хийнэ)
LOAN_FIELDS = ("section", "lender", "lender_kind", "product", "currency", "original", "rate", "opened", "maturity",
               "closed", "balance", "overdue", "overdue_days", "report_date")


def scrub(text: str) -> str:
    if not text:
        return text
    text = RD_RE.sub("[РД нуусан]", text)
    text = EMAIL_RE.sub("[и-мэйл нуусан]", text)
    return PHONE_RE.sub("[утас нуусан]", text)


def strip_report(text: str) -> str:
    """Лавлагааны текстээс хувийн мэдээллийг AI руу илгээхээс өмнө хасна.

    1) «ЗЭЭЛДЭГЧИЙН МЭДЭЭЛЭЛ» блокийг бүхэлд нь (РД, овог, нэр, яс үндэс, хүйс, хаяг)
    2) хувийн мэдээллийн түлхүүр үгтэй мөр
    3) хамтран зээлдэгчийн хүснэгт дэх бусдын нэр, РД, барьцааны гэрчилгээний дугаар, и-мэйл
    """
    keep, in_block = [], False
    for l in (text or "").splitlines():
        if BORROWER_BLOCK_START.search(l):
            in_block = True
            continue
        if in_block:
            if BORROWER_BLOCK_END.search(l):
                in_block = False
                if re.search(r"лавлагааны\s+зориулалт", l, re.IGNORECASE):
                    continue
            else:
                continue
        if not PII_LINE_RE.search(l):
            keep.append(l)
    out = CAPS_NAME_BEFORE_RD.sub("", "\n".join(keep))
    # Утасны regex-ийг энд хэрэглэхгүй: 8 оронтой мөнгөн дүнг (56000000) андуурна. Утасны мөрийг түлхүүр үгээр хассан.
    out = RD_RE.sub("[РД нуусан]", out)
    out = LONG_ID_RE.sub("[дугаар нуусан]", out)
    return EMAIL_RE.sub("[и-мэйл нуусан]", out)


def loan_only(rows):
    """AI-ийн гаргасан мөрөөс зөвхөн зээлийн талбаруудыг үлдээнэ."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict):
            x = {k: r.get(k) for k in LOAN_FIELDS}
            x["lender"] = scrub(LONG_ID_RE.sub("", str(x.get("lender") or "Зээлдүүлэгч")))[:40]
            x["product"] = scrub(str(x.get("product") or ""))[:40]
            out.append(x)
    return out

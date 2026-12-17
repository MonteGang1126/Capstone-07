"""Нийгмийн даатгалын шимтгэл төлөлтийн лавлагаа (e-Mongolia, НДЕГ) PDF-ээс сарын цалинг AI-гүйгээр унших.

Загвар: «ДААТГУУЛАГЧ  Овог : … Нэр : … Регистр : …» → хүснэгт
  # | НД газрын нэр | Ажил олгогчийн дугаар | Ажил олгогчийн нэр | Он | Сар | Даатгуулагчийн төрлийн код |
  Даатгуулагчийн цалин | Шимтгэл | Ажил олгогч шимтгэл төлсөн эсэх
→ хуудас БҮРИЙН төгсгөлд «ТӨРИЙН ҮЙЛЧИЛГЭЭНИЙ НЭГДСЭН СИСТЕМЭЭР …» хөл.

Олон хуудас, олон мөр: хуудас бүрийн хөлийг тухайн хуудсанд нь хасаж нэгтгэнэ (хуудасны заагт тасарсан мөр
нийлнэ), давтагдсан баганын толгойг хасна. Мөрийн тоо хязгааргүй.

Хувийн мэдээлэл: мөр бүрийн ЗӨВХӨН төгсгөлийн «Он Сар Код Цалин Шимтгэл Төлөв» хэсгийг уншина.
Овог, нэр, РД, НД газар, ажил олгогчийн нэр/дугаарыг огт гаргахгүй, текстийг хадгалахгүй.
"""
import re

from cib_pdf import strip_page_footers

TITLE_RE = re.compile(r"шимтгэл\s+төлөлтийн\s+лавлагаа", re.IGNORECASE)
FOOTER_RE = re.compile(r"ТӨРИЙН\s+ҮЙЛЧИЛГЭЭНИЙ\s+НЭГДСЭН")
# Баганын толгой («# Нийгмийн даатгалын газрын нэр … Ажил олгогч шимтгэл төлсөн эсэх»), хуудас бүрт давтагдаж болно
TABLE_HEAD_RE = re.compile(r"#\s*\S+\s+даатгалын\s+газрын\s+нэр.{0,500}?төлсөн\s+эсэх", re.IGNORECASE)
AMT = r"\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"
# «… 2026 11 01001 3,000,000.00 720,000.00 Төлсөн»
ROW_RE = re.compile(rf"(?<!\d)(?P<y>20\d{{2}})\s+(?P<m>1[0-2]|0?[1-9])\s+(?P<code>\d{{3,6}})\s+(?P<sal>{AMT})\s+"
                    rf"(?P<fee>{AMT})\s+(?P<st>[А-ЯЁӨҮа-яёөү]+)")


def _num(s):
    return float(s.replace(",", ""))


def parse(text: str):
    """[{"y", "m", "code", "salary", "paid"}] буцаана. None → НДШ-ийн лавлагаа биш.

    `text`: хуудсуудыг `cib_pdf.PAGE_BREAK`-аар тусгаарласан текст (`app.pdf_text`).
    """
    if not TITLE_RE.search(re.sub(r"\s+", " ", text or "")):
        return None
    t = re.sub(r"\s+", " ", strip_page_footers(text, FOOTER_RE))
    t = TABLE_HEAD_RE.sub(" ", t)
    return [{"y": int(m.group("y")), "m": int(m.group("m")), "code": m.group("code"),
             "salary": _num(m.group("sal")), "paid": m.group("st").lower().startswith("төлсөн")}
            for m in ROW_RE.finditer(t)]


def monthly_income(rows, *, codes=("01",), months=3, employee_rate=11.5, pit_rate=10.0):
    """Сүүлийн `months` сарын дундаж цалин (нийт, гарт олгох ойролцоо дүн) ба орлого буурсан эсэх.

    - Зөвхөн хөдөлмөрийн гэрээт ажилтны кодтой мөр (`codes` угтвар; сайн дурын даатгал г.м.-г тооцохгүй).
    - Нэг сард хэд хэдэн ажил олгогч бол нийлбэр.
    - Сүүлийн сараас хойш `months` календарийн сар; цалингүй сар 0 гэж тооцно (ажилгүй байсан сар).
    - Гарт: цалин × (1 − НДШ ажилтны хувь) × (1 − ХХОАТ). Хөнгөлөлтийг тооцохгүй — ойролцоо дүн.
    - Буурсан: сүүлийн `months` сарын дундаж өмнөх `months` сарынхаас 20%+ бага.
    """
    by = {}
    for r in rows:
        if any(r["code"].startswith(c) for c in codes):
            by[(r["y"], r["m"])] = by.get((r["y"], r["m"]), 0) + r["salary"]
    if not by:
        return None
    y, m = max(by)
    seq = []
    for _ in range(months * 2):
        seq.append(by.get((y, m), 0))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    recent, prev = seq[:months], seq[months:]
    gross = sum(recent) / months
    prev_avg = sum(prev) / months if any(prev) else 0
    net = gross * (1 - employee_rate / 100) * (1 - pit_rate / 100)
    latest = max(by)
    return {"gross": round(gross), "net": round(net / 1000) * 1000, "months": months,
            "latest": f"{latest[0]}-{latest[1]:02d}", "drop": bool(prev_avg and gross < prev_avg * 0.8)}

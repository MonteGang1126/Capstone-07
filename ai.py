"""Claude API: AI туслах (tool use), залилангийн тайлбар, зээлийн лавлагааны зураг унших.

Нэвтрэх: `ant auth login` эсвэл ANTHROPIC_API_KEY орчны хувьсагч.
Түлхүүр байхгүй / алдаа гарвал AIUnavailable шиднэ — app.py дүрмийн хариулт руу шилжинэ.

Зарчим: LLM тоо зохиохгүй. Бүх дүнг finance.Fin-ийн хэрэгслээс (tool calling) авна.
"""
import json
import os
import re
from datetime import date

import anthropic

import finance
import privacy

MODEL = os.environ.get("TENTSVER_MODEL", "claude-sonnet-5-5")          # чат, лавлагаа унших
MODEL_QUICK = os.environ.get("TENTSVER_MODEL_QUICK", "claude-haiku-5-5")  # богино тайлбар
# Server-side fallback: татгалзсан хүсэлтийг өөр загвараар дахин ажиллуулна (Haiku-д байхгүй).
FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1"}
MAX_TOOL_ROUNDS = 6

RULES = """Чи «Тэнцвэр» аппын санхүүгийн туслах. Аль ч банк, ББСБ-д харьяалагдахгүй. Хэрэглэгч бол давхар зээлтэй, цалингийн орлоготой иргэн.
Дүрэм:
1. Монгол хэлээр, энгийн, найрсаг, буруутгахгүй өнгө аястай. 110 үгээс бүү хэтрүүл. Markdown ашиглахгүй; жагсаалт хэрэгтэй бол «•» тэмдэг.
2. Тоо, дүн, огноог ЗӨВХӨН хэрэгслээс (get_profile, simulate_plan, compare_restructure, check_scam) ав. Өөрөө бүү зохио.
3. Шинэ зээл, зээлээр зээл төлөхийг хэзээ ч бүү зөвлө.
4. Нэг удаагийн код, нууц үг, картын дугаар, регистрийн дугаар хэзээ ч бүү асуу.
5. 48 сарын бүтцийн өөрчлөлтийг банк шийднэ; нийт хүү нэмэгддэгийг заавал хэл.
6. Ажилгүй болсон, эмнэлгийн яаралтай байдал, сэтгэл санааны хүнд байдал дурдвал «Хүн зөвлөхтэй холбогдох» товчийг санал болго.
7. Эцэст нь нэг тодорхой дараагийн алхам санал болго.
8. ЗМС-ийн эрсдэлийн оноог (get_profile → bureau_risk) асуувал оноо, зэрэглэл, шалтгаануудыг тайлбарлаж, оноог өсгөх 2–3 бодит алхам хэл (хэтрэлтээ барагдуулах, шинэ зээл авахгүй байх, апп зээлээ хаах).
9. Зээлийн жингийн (debt_weight) түвшинг хэлэхдээ «та өндөр байна» гэж буруутгахгүй: жин, чулууны зүйрлэлээр, хамгийн хүнд чулууг хэрхэн буулгах тал руу чиглүүл."""

TOOLS = [
    {"name": "get_profile",
     "description": "Хэрэглэгчийн орлого, зарлага, бүх зээл, DTI, оноо, ангилал, эрсдэлийн дохиог буцаана.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "simulate_plan",
     "description": "Өр хаах төлөвлөгөөг сар сараар тооцоолно: өрөөс гарах огноо, нийт хүү, хаагдах дараалал.",
     "input_schema": {"type": "object", "properties": {
         "strategy": {"type": "string", "enum": ["snowball", "avalanche"]},
         "restructure": {"type": "boolean", "description": "банкны зээлүүдийг 48 сар болгох эсэх"},
         "cut_pct": {"type": "number", "description": "хүсэл зарлагыг танах хувь 0-70"}}}},
    {"name": "compare_restructure",
     "description": "Зээл бүрийн одоогийн болон 48 сарын хувилбарын сарын төлбөр, нийт хүүг харьцуулна.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "check_scam", "description": "Мессежийг залилангийн дүрмээр шалгана.",
     "input_schema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
]


class AIUnavailable(Exception):
    pass


_client = None


def _get_client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def _system():
    return RULES + f"\nӨнөөдөр: {date.today().isoformat()} (Улаанбаатар)."


def _create(model, **kw):
    """Нэг хүсэлт. Боломжтой загварт server-side fallback-ийг асаана."""
    client = _get_client()
    try:
        if model in FALLBACK_MODELS:
            resp = client.beta.messages.create(model=model, betas=["server-side-fallback-2026-07-01"],
                                               fallbacks="default", **kw)
        else:
            resp = client.messages.create(model=model, **kw)
    except anthropic.AuthenticationError as e:
        raise AIUnavailable("Claude API-д нэвтрээгүй байна (ant auth login эсвэл ANTHROPIC_API_KEY).") from e
    except anthropic.PermissionDeniedError as e:
        raise AIUnavailable("API түлхүүрт энэ загварыг ашиглах эрх алга.") from e
    except anthropic.NotFoundError as e:
        raise AIUnavailable(f"Загвар олдсонгүй: {model}. TENTSVER_MODEL-ийг шалгана уу.") from e
    except anthropic.RateLimitError as e:
        raise AIUnavailable("Хүсэлтийн хязгаар хэтэрлээ. Түр хүлээгээд дахин оролдоно уу.") from e
    except anthropic.APIStatusError as e:
        raise AIUnavailable(f"Claude API алдаа ({e.status_code}).") from e
    except anthropic.APIConnectionError as e:
        raise AIUnavailable("Claude API-тай холбогдож чадсангүй. Интернэтээ шалгана уу.") from e
    except anthropic.AnthropicError as e:
        raise AIUnavailable(str(e)) from e
    except TypeError as e:
        if "authentication" not in str(e):
            raise
        raise AIUnavailable("Claude API-д нэвтрээгүй байна. `ant auth login` эсвэл ANTHROPIC_API_KEY тохируулна уу.") from e
    if resp.stop_reason == "refusal":
        raise AIUnavailable("AI энэ хүсэлтэд хариулахаас татгалзлаа.")
    return resp


def _text(resp):
    return "\n".join(b.text for b in resp.content if b.type == "text").strip()


def _run_tool(F: finance.Fin, name, inp):
    inp = inp or {}
    if name == "get_profile":
        return F.profile_json()
    if name == "simulate_plan":
        return F.plan_json(inp.get("strategy"), inp.get("restructure"), inp.get("cut_pct"))
    if name == "compare_restructure":
        return F.compare_restructure()
    if name == "check_scam":
        return finance.check_scam(str(inp.get("text", "")))
    return {"error": "unknown_tool"}


def chat(F: finance.Fin, history: list[dict], question: str) -> str:
    """AI туслах: history = [{"role": "user"|"assistant", "content": str}] (сүүлийн 6)."""
    hist = "\n".join(("Хэрэглэгч: " if h["role"] == "user" else "Туслах: ") + h["content"] for h in history[-6:])
    prompt = (f"Өмнөх яриа:\n{hist}\n\n" if hist else "") + f"Хэрэглэгчийн асуулт: {question}"
    messages = [{"role": "user", "content": prompt}]
    for _ in range(MAX_TOOL_ROUNDS):
        resp = _create(MODEL, max_tokens=4000, system=_system(), tools=TOOLS, messages=messages,
                       output_config={"effort": "medium"})
        uses = [b for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason != "tool_use" or not uses:
            text = _text(resp)
            if not text:
                raise AIUnavailable("AI хоосон хариу буцаалаа.")
            return text
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for u in uses:
            try:
                out, err = _run_tool(F, u.name, u.input), False
            except Exception as e:  # хэрэгслийн алдааг Claude-д буцаана, аппыг унагаахгүй
                out, err = {"error": str(e)}, True
            results.append({"type": "tool_result", "tool_use_id": u.id,
                            "content": json.dumps(out, ensure_ascii=False)[:20000], "is_error": err})
        messages.append({"role": "user", "content": results})
    raise AIUnavailable("AI хэт олон алхам хийлээ. Асуултаа товчлоод дахин асууна уу.")


def scam_explain(text: str) -> str:
    prompt = ("Чи залилангаас хамгаалах туслах. Доорх мессежийг монголоор 60 үгэнд багтаан шинжил: "
              "яагаад залилан байж болох, хэрэглэгч яг юу хийх ёстой. Markdown хэрэглэхгүй.\n\n"
              f'Мессеж: """{text[:3000]}"""')
    out = _text(_create(MODEL_QUICK, max_tokens=1000, messages=[{"role": "user", "content": prompt}]))
    if not out:
        raise AIUnavailable("AI хоосон хариу буцаалаа.")
    return out


REPORT_PROMPT = """Энэ бол Монголын зээлийн мэдээллийн сангийн (ЗМС) «Зээлийн мэдээллийн лавлагаа» (Бүрэн скор ЗМС г.м.).
Хоёр хүснэгт байж болно: (1) зээлдэгчийн өөрийн зээлүүд, (2) «ХАМТРАН ЗЭЭЛДЭГЧЭЭР ОРСОН ӨР ТӨЛБӨРҮҮД».
Хоёр хүснэгтийн МӨР БҮРИЙГ (хаагдсан ч) хүснэгтэд байгаагаар нь хуулж JSON массиваар буцаа. Тооцоо бүү хий, утгыг бүү зохио.
[{"section":"own" эсвэл "co_borrower",
  "lender":"Олгосон байгууллагын нэр, [Банк]/[ББСБ] угтваргүй (жишээ: Хаан банк)",
  "lender_kind":"bank" ([Банк]) | "nbfi" ([ББСБ]) | "other",
  "product":"Төрөл баганын утга (Зээл, Зээлийн шугам, Кредит карт ...)",
  "currency":"MNT г.м.",
  "original":Анх олгосон зээлийн хэмжээ (тоо),
  "rate":Зээлийн хүү (тоо, хүснэгтэд байгаагаар),
  "opened":"Олгосон огноо YYYY-MM-DD", "maturity":"Төлөгдөх огноо YYYY-MM-DD",
  "closed":"Төлөгдсөн огноо YYYY-MM-DD" эсвэл null,
  "balance":Үндсэн зээлийн үлдэгдэл (тоо),
  "overdue":Хугацаа хэтэрсэн эсэх true/false, "overdue_days":хоног (байвал) эсвэл null,
  "report_date":"лавлагааны огноо YYYY-MM-DD"}]
Огноо хоёр мөрөнд хуваагдсан бол (2025-11- / 17) нийлүүлнэ. Зөвхөн JSON.
ХУВИЙН МЭДЭЭЛЭЛ ОГТ БҮҮ ГАРГА: регистрийн дугаар, овог, нэр, ургийн овог, эцэг/эхийн нэр, яс үндэс, хүйс, төрсөн огноо,
хаяг, утас, «Үндсэн зээлдэгч»-ийн нэр, барьцаа хөрөнгийн гэрчилгээний дугаар, гэрээний дугаарыг JSON-д бүү оруул."""


def read_report(*, text: str = None, pdf_b64: str = None, image_b64: str = None, media_type: str = None) -> list[dict]:
    """ЗМС-ийн лавлагаанаас ЗӨВХӨН зээлийн жагсаалт гаргана (privacy.loan_only-оор шүүнэ).

    text: PDF-ээс сервер дээр гаргаж, хувийн мөрүүдийг хассан текст (хамгийн аюулгүй, давуу).
    pdf_b64: текстгүй (скан) PDF. image_b64 + media_type: зураг.
    """
    if text:
        content = [{"type": "text", "text": f'Лавлагааны текст:\n"""\n{text[:60000]}\n"""\n\n{REPORT_PROMPT}'}]
    elif pdf_b64:
        content = [{"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": pdf_b64}},
                   {"type": "text", "text": REPORT_PROMPT}]
    else:
        content = [{"type": "image", "source": {"type": "base64", "media_type": media_type, "data": image_b64}},
                   {"type": "text", "text": REPORT_PROMPT}]
    resp = _create(MODEL, max_tokens=4000, messages=[{"role": "user", "content": content}])
    m = re.search(r"[\[{][\s\S]*[\]}]", _text(resp))
    if not m:
        raise AIUnavailable("Лавлагаанаас зээл олдсонгүй.")
    try:
        v = json.loads(m.group(0))
    except ValueError as e:
        raise AIUnavailable("AI-ийн хариуг уншиж чадсангүй.") from e
    arr = privacy.loan_only(v if isinstance(v, list) else v.get("loans", []) if isinstance(v, dict) else [])
    if not arr:
        raise AIUnavailable("Лавлагаанаас зээл олдсонгүй.")
    return arr

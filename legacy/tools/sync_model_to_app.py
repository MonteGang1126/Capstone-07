"""Загварын шинэ үр дүнг апп руу суулгаж, Apps Script хувилбарыг шинэчилнэ.

Ажиллуулах (төслийн үндсэн хавтаснаас):
    python tools/sync_model_to_app.py

Хийдэг зүйл:
  1) model/scorecard.json → app/index.html доторх `const SC=...;`
     (апп зөвхөн оноо бодоход хэрэгтэй хэсгийг авна: intercept, coef, woe-г орхино)
  2) model/segments.json  → app/index.html доторх `const SEG=...;`
  3) app/index.html-ийг apps-script/Index.html руу хуулна.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app" / "index.html"
GAS = ROOT / "apps-script" / "Index.html"
DROP = {"intercept", "coef", "woe"}


def embed(obj):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return s.replace("<", "\\u003c")  # </script>-ийг эвдэхгүй


def replace_const(text, name, obj):
    pat = re.compile(r"const " + name + r"=\{.*?\};\n", re.S)
    if not pat.search(text):
        raise SystemExit(f"app/index.html дотор `const {name}=` олдсонгүй")
    return pat.sub(lambda _m: f"const {name}={embed(obj)};\n", text, count=1)


def main():
    sc = json.loads((ROOT / "model" / "scorecard.json").read_text(encoding="utf-8"))
    seg = json.loads((ROOT / "model" / "segments.json").read_text(encoding="utf-8"))
    sc = {k: v for k, v in sc.items() if k not in DROP}
    html = APP.read_text(encoding="utf-8")
    html = replace_const(html, "SC", sc)
    html = replace_const(html, "SEG", seg)
    APP.write_text(html, encoding="utf-8")
    GAS.write_text(html, encoding="utf-8")
    v = sc.get("validation", {}).get("oot", {})
    print(f"✓ Суулгалаа. OOT Gini {v.get('gini', 0):.1%}, KS {v.get('ks', 0):.1%}; "
          f"{len(seg.get('types', []))} төрөл. apps-script/Index.html шинэчлэгдлээ.")


if __name__ == "__main__":
    main()

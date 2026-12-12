# Apps Script-ээр байршуулах заавар (≈15 минут)

Үр дүн: хэн ч нэвтрэхгүйгээр утас, компьютерээсээ нээх боломжтой `https://script.google.com/macros/s/…/exec` холбоос. AI туслах таны Claude API түлхүүрээр ажиллана.

## Шаардлагатай зүйл
- Google бүртгэл
- Claude API түлхүүр: console.anthropic.com → API Keys. Billing хэсэгт сарын зарлагын дээд хязгаар тавихыг зөвлөж байна.

## 1. Google Sheet ба скрипт үүсгэх
1. sheets.google.com → шинэ хүснэгт → нэр: **Тэнцвэр — сервер**.
2. **Extensions → Apps Script**.
3. Нээгдсэн `Code.gs`-ийн бүх агуулгыг устгаад `apps-script/Code.gs`-ийг хуулж тавина.
4. Зүүн талын **+ → HTML** → нэр: `Index` (өргөтгөлгүй). Агуулгыг нь `apps-script/Index.html`-ээр солино.
5. ⚙️ **Project Settings** → «Show "appsscript.json" manifest file in editor»-ийг асаана. `appsscript.json`-ийн агуулгыг `apps-script/appsscript.json`-ээр солино.

## 2. API түлхүүрийг нууцлах
**Project Settings → Script properties → Add script property**
- Property: `ANTHROPIC_API_KEY`
- Value: `sk-ant-…` (урд хойно нь хоосон зай үлдээхгүй)

## 3. Шалгах
1. Засварлагчийн дээд талаас `setup`-ийг сонгоод **Run**. Анх удаа Google зөвшөөрөл асууна: **Advanced → Go to … (unsafe) → Allow**. Энэ нь таны өөрийн скрипт тул аюулгүй. Хүснэгтэд «Log» хуудас үүснэ.
2. `testApi`-г сонгоод **Run** → **Execution log**-д хоёр загвар дээр `✅` гарах ёстой.

## 4. Веб апп болгож нийтлэх
1. **Deploy → New deployment** → ⚙️ → **Web app**.
2. Execute as: **Me**. Who has access: **Anyone**.
3. **Deploy** → гарсан `/exec` холбоосыг хуулна. Энэ бол таны хуваалцах холбоос.

## 5. Шинэчлэх
Кодоо зассаны дараа: **Deploy → Manage deployments → ✏️ → Version: New version → Deploy**. Холбоос өөрчлөгдөхгүй.

Төслийн хавтаснаас шинэчлэх дараалал:
```bash
python tools/sync_model_to_app.py   # app/index.html → apps-script/Index.html
```
Дараа нь `apps-script/Index.html`-ийг Apps Script-ийн `Index` файлд дахин хуулна.
Хэрэв clasp ашигладаг бол: `.clasp.json.example`-ийг `.clasp.json` болгож scriptId-гаа бичээд `clasp push` хийнэ.

## Тохиргоо (Code.gs-ийн дээд хэсэг)
| Тогтмол | Анхны утга | Тайлбар |
|---|---|---|
| `MODELS.default` | `claude-sonnet-5-5` | Чат, лавлагааны зураг унших |
| `MODELS.quick` | `claude-haiku-5-5` | Залилангийн мессеж тайлбарлах |
| `MAX_TOKENS` | 1200 | Нэг хариултын дээд урт |
| `DAILY_LIMIT` | 1000 | Өдөрт Claude-г дуудах дээд тоо |

## Алдаа засах
| Аппад харагдах / Log-ийн «Алдаа» багана | Шалтгаан | Шийдэл |
|---|---|---|
| `no_key` | Түлхүүр нэмээгүй | 2-р алхам |
| `key_invalid` | Түлхүүр буруу, хүчингүй | Шинэ түлхүүр үүсгэж солих |
| `no_credit` | Дансны үлдэгдэл дууссан | console.anthropic.com → Billing |
| `model` | Загварын нэр буруу | `MODELS`-ийг консол дээрх нэрээр солих |
| `busy` / `limit` | Түр ачаалал эсвэл өдрийн хязгаар хүрсэн | Хүлээх эсвэл `DAILY_LIMIT`-ийг нэмэх |
| AI хариулахгүй, «Дүрмийн горим» | Хэрэглэгч AI зөвшөөрөл өгөөгүй | Апп доторх «AI зөвшөөрөл өгөх» |

AI ажиллахгүй үед ч апп дүрмийн горимоор бүрэн ажиллана: оноо, төлөвлөгөө, залилан шалгах бүгд хөтөч дээр тооцогддог.

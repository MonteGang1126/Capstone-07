/**
 * Тэнцвэр — Google Apps Script сервер
 *
 * Хийдэг зүйл:
 *  1) Index.html-ийг хэн ч нэвтрэхгүйгээр нээж болох веб апп болгон үзүүлнэ.
 *  2) Claude API түлхүүрийг серверт нууцалж, аппын AI хүсэлтийг дамжуулна.
 *     (Хэрэгслийн давталт буюу tool loop нь хөтөч дээр явагдана: тоо бүр
 *      аппын тооцоолуураас гарна, сервер зөвхөн Claude руу дамжуулна.)
 *  3) Хэрэглээний статистикийг (агуулгагүйгээр) "Log" хуудсанд бүртгэнэ.
 *
 * Хувийн мэдээлэл: асуулт, зураг, зээлийн мэдээллийг Sheet-д ХАДГАЛАХГҮЙ.
 * Зөвхөн огноо, төрөл, токены тоо, хугацаа, алдааны код бүртгэгдэнэ.
 *
 * Тохируулах зүйл: доорх тогтмолууд. API түлхүүрийг кодонд бүү бич —
 * Project Settings → Script properties → ANTHROPIC_API_KEY.
 */
const MODELS = {
  default: 'claude-sonnet-5-5',  // чат, лавлагаа унших
  quick: 'claude-haiku-5-5'      // залилан шалгах гэх мэт богино ажил
};
const MAX_TOKENS = 1200;          // нэг хариултын дээд хэмжээ
const DAILY_LIMIT = 1000;         // өдөрт Claude-г дуудах дээд тоо (зардлаас хамгаална)
const MAX_PAYLOAD_MB = 4.5;       // зураг оруулсан хүсэлтийн дээд хэмжээ
const LOG_HEADERS = ['Огноо', 'Төрөл', 'Загвар', 'Оролт токен', 'Гаралт токен', 'Хугацаа (мс)', 'Хэрэгсэл дуудсан', 'Зурагтай', 'Алдаа'];

/* ---------- Веб апп ---------- */
function doGet() {
  return HtmlService.createHtmlOutputFromFile('Index')
    .setTitle('Тэнцвэр — өрийн дарамтаас гарах төлөвлөгөө')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

/* ---------- Анхны тохиргоо: засварлагч дээр setup-г нэг удаа Run ---------- */
function setup() {
  const ss = SpreadsheetApp.getActive();
  if (ss) {
    let log = ss.getSheetByName('Log');
    if (!log) log = ss.insertSheet('Log');
    if (log.getLastRow() === 0) {
      log.appendRow(LOG_HEADERS);
      log.setFrozenRows(1);
      log.getRange(1, 1, 1, LOG_HEADERS.length).setFontWeight('bold');
    }
  } else {
    Logger.log('Санамж: скрипт Google Sheet-тэй холбоогүй тул бүртгэл хөтлөхгүй (апп ажиллана).');
  }
  const key = PropertiesService.getScriptProperties().getProperty('ANTHROPIC_API_KEY');
  Logger.log(key ? 'Бэлэн. API түлхүүр олдлоо.' : 'Анхаар: Script properties-д ANTHROPIC_API_KEY нэмээгүй байна.');
}

/* ---------- Аппаас дууддаг цорын ганц функц ---------- */
/**
 * @param {{messages:Array, tools?:Array, tier?:string}} req
 * @return {{content:Array, stop_reason:string}}
 */
function claudeMsg(req) {
  const t0 = Date.now();
  const tier = req && req.tier === 'quick' ? 'quick' : 'default';
  const meta = { kind: 'chat', model: MODELS[tier], inTok: 0, outTok: 0, tool: false, img: false, err: '' };
  try {
    if (!req || !Array.isArray(req.messages) || !req.messages.length) throw new Error('bad_request');
    if (req.messages.length > 14) throw new Error('bad_request');
    const raw = JSON.stringify(req.messages);
    if (raw.length > MAX_PAYLOAD_MB * 1024 * 1024) throw new Error('too_large');
    meta.img = raw.indexOf('"type":"image"') >= 0;
    meta.tool = raw.indexOf('"tool_result"') >= 0;
    meta.kind = meta.img ? 'лавлагаа' : (req.tools ? 'чат' : 'богино');
    quota_();
    const body = {
      model: MODELS[tier],
      max_tokens: MAX_TOKENS,
      system: system_(),
      messages: req.messages
    };
    if (Array.isArray(req.tools) && req.tools.length) {
      body.tools = req.tools.slice(0, 8).map(function (t) {
        return { name: String(t.name).slice(0, 64), description: String(t.description || '').slice(0, 1000),
                 input_schema: t.input_schema || { type: 'object', properties: {} } };
      });
    }
    const j = anthropic_(body);
    meta.inTok = (j.usage && j.usage.input_tokens) || 0;
    meta.outTok = (j.usage && j.usage.output_tokens) || 0;
    return { content: j.content || [], stop_reason: j.stop_reason || 'end_turn' };
  } catch (e) {
    meta.err = String(e.message || e);
    throw new Error(meta.err);
  } finally {
    log_(meta, Date.now() - t0);
  }
}

/* ---------- Дотоод туслах функцууд ---------- */
function system_() {
  return 'Чи «Тэнцвэр» аппын санхүүгийн туслах. Өнөөдөр: ' +
    Utilities.formatDate(new Date(), 'Asia/Ulaanbaatar', 'yyyy-MM-dd') +
    ' (Улаанбаатар). Хэрэглэгчийн өгсөн дүрмийг баримтал. Нэг удаагийн код, нууц үг, картын дугаар хэзээ ч бүү асуу.';
}

function quota_() {
  const props = PropertiesService.getScriptProperties();
  const k = 'q_' + Utilities.formatDate(new Date(), 'Asia/Ulaanbaatar', 'yyyyMMdd');
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const n = Number(props.getProperty(k) || 0);
    if (n >= DAILY_LIMIT) throw new Error('limit');
    props.setProperty(k, String(n + 1));
  } finally { lock.releaseLock(); }
}

function anthropic_(body) {
  const key = PropertiesService.getScriptProperties().getProperty('ANTHROPIC_API_KEY');
  if (!key) throw new Error('no_key');
  const res = UrlFetchApp.fetch('https://api.anthropic.com/v1/messages', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { 'x-api-key': key.trim(), 'anthropic-version': '2023-06-01' },
    payload: JSON.stringify(body)
  });
  const code = res.getResponseCode();
  let j = {};
  try { j = JSON.parse(res.getContentText()); } catch (e) {}
  if (code !== 200) {
    const msg = String((j.error && j.error.message) || res.getContentText()).slice(0, 300);
    console.error('Claude API алдаа ' + code + ': ' + msg);
    if (code === 429 || code === 529) throw new Error('busy');
    if (code === 401 || code === 403) throw new Error('key_invalid');
    if (/credit|balance|billing/i.test(msg)) throw new Error('no_credit');
    if (code === 404 || /model/i.test(msg)) throw new Error('model');
    throw new Error('api_' + code);
  }
  return j;
}

function log_(m, ms) {
  try {
    const ss = SpreadsheetApp.getActive();
    const sh = ss && ss.getSheetByName('Log');
    if (!sh) return;
    sh.appendRow([new Date(), m.kind, m.model, m.inTok, m.outTok, ms, m.tool ? 1 : 0, m.img ? 1 : 0, m.err]);
  } catch (e) { /* бүртгэл алдаа аппыг зогсоохгүй */ }
}

/* ---------- Оношлогоо: засварлагч дээр testApi-г сонгоод Run ---------- */
function testApi() {
  const key = PropertiesService.getScriptProperties().getProperty('ANTHROPIC_API_KEY');
  if (!key) { Logger.log('❌ ANTHROPIC_API_KEY олдсонгүй. Project Settings → Script properties-д нэмнэ үү.'); return; }
  Logger.log('Түлхүүр: ' + key.slice(0, 10) + '… (' + key.length + ' тэмдэгт)');
  ['default', 'quick'].forEach(function (tier) {
    try {
      const j = anthropic_({ model: MODELS[tier], max_tokens: 30, messages: [{ role: 'user', content: 'Сайн уу гэж ганц үгээр хариул.' }] });
      Logger.log('✅ ' + MODELS[tier] + ': ' + (j.content || []).map(function (b) { return b.text || ''; }).join(''));
    } catch (e) {
      const hint = {
        key_invalid: 'Түлхүүр буруу/хүчингүй. console.anthropic.com дээр шинээр үүсгэнэ үү.',
        no_credit: 'Дансны үлдэгдэл хүрэлцэхгүй. console.anthropic.com → Billing.',
        model: 'Загварын нэр буруу. Code.gs-ийн MODELS-ийг console.anthropic.com дээрх нэрээр солино уу.',
        busy: 'Түр ачаалалтай, дахин оролдоно уу.'
      }[e.message] || 'Executions хэсэгт дэлгэрэнгүйг харна уу.';
      Logger.log('❌ ' + MODELS[tier] + ': ' + e.message + ' — ' + hint);
    }
  });
}

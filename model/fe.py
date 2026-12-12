"""
Feature engineering: ЗМС лавлагааны зээл тус бүрийн мөр + орлого → харилцагчийн 20 хувьсагч, 6 ангилал.

Энэ томъёог апп-ын `finance.Fin.weigh()` ЯГ ДАВТАНА (сонгогдсон хувьсагчид). Нэгийг өөрчилбөл нөгөөг нь өөрчил.

Ангилал (апп дахь «чулуу»):
  late   Төлөлт        — одоогийн ба 12 сарын хэтрэлт
  count  Зээлийн тоо   — нээлттэй зээл, зээлдүүлэгч, ББСБ/апп
  size   Үлдэгдэл      — өр/орлого, шугам картын ашиглалт, төлөгдсөн хэсэг
  dti    Дарамт        — сарын төлбөр/орлого
  fast   Шинэ зээл     — сүүлийн 6/12 сард авсан, хамгийн сүүлийн зээл
  hist   Түүх, барьцаа — хамгийн эртний зээл, хаагдсан зээл, барьцаатай, хамтран
"""
import numpy as np
import pandas as pd

FEATURES = {
    # key: (ангилал, монгол нэр, тайлбар)
    "dpd_now_max":   ("late", "Одоогийн хамгийн их хэтрэлт", "хоног"),
    "n_overdue_now": ("late", "Одоо хэтэрсэн зээлийн тоо", "тоо"),
    "worst12_max":   ("late", "12 сарын хамгийн их хэтрэлт", "хоног"),
    "n_late12":      ("late", "12 сард хоцорсон зээлийн тоо", "тоо"),
    "n_open":        ("count", "Нээлттэй зээлийн тоо", "0 үлдэгдэлтэй шугам орно"),
    "n_lenders":     ("count", "Зээлдүүлэгчийн тоо", "тоо"),
    "n_nbfi":        ("count", "ББСБ ба апп зээлийн тоо", "тоо"),
    "share_nbfi":    ("count", "ББСБ/апп зээлийн эзлэх хувь", "нээлттэйгээс"),
    "bal_inc":       ("size", "Нийт үлдэгдэл ÷ сарын орлого", "сар"),
    "line_util":     ("size", "Шугам, картын ашиглалт", "үлдэгдэл ÷ лимит"),
    "paid_share":    ("size", "Төлөгдсөн хэсэг (хуваарьт зээл)", "1 − үлдэгдэл ÷ анх олгосон"),
    "max_bal_share": ("size", "Хамгийн том зээлийн эзлэх хувь", "үлдэгдлээс"),
    "dti":           ("dti", "Сарын төлбөр ÷ орлого", "DTI"),
    "dti_nbfi":      ("dti", "ББСБ/апп төлбөр ÷ орлого", ""),
    "new6":          ("fast", "Сүүлийн 6 сард авсан зээл", "тоо"),
    "new12":         ("fast", "Сүүлийн 12 сард авсан зээл", "тоо"),
    "m_since_new":   ("fast", "Хамгийн сүүлийн зээлээс хойш", "сар"),
    "oldest_m":      ("hist", "Хамгийн эртний нээлттэй зээл", "сар"),
    "n_closed5":     ("hist", "5 жилд хаасан зээлийн тоо", "тоо"),
    "has_secured":   ("hist", "Барьцаатай зээлтэй эсэх", "0/1"),
    "n_cob":         ("hist", "Хамтран зээлдэгчээр орсон зээл", "тоо"),
}
MISSING = -1.0
# ЗМС-ийн PDF лавлагаанаас тооцох боломжгүй (хоног, 12 сарын түүх) → загварт оруулахгүй
NOT_IN_PDF = {"dpd_now_max", "worst12_max", "n_late12"}
CATS = {"late": "Төлөлт", "count": "Зээлийн тоо", "size": "Үлдэгдэл", "dti": "Сарын дарамт",
        "fast": "Шинэ зээл", "hist": "Түүх, барьцаа"}


def build(loans: pd.DataFrame, cust: pd.DataFrame) -> pd.DataFrame:
    idx = cust.customer_id
    inc = cust.set_index("customer_id").income.clip(lower=1)
    own = loans[(loans.role == "own") & (~loans.closed)]
    o = own.groupby("customer_id")
    rv = own[own["product"].isin(["card", "line"])].groupby("customer_id")
    am = own[~own["product"].isin(["card", "line"])].groupby("customer_id")
    nb = own[own.lender_type != "bank"].groupby("customer_id")

    def s(x, fill=0.0):
        return x.reindex(idx, fill_value=fill).to_numpy(float)

    n_open = s(o.size())
    bal = s(o.balance.sum())
    f = pd.DataFrame({"customer_id": idx.to_numpy()})
    f["dpd_now_max"] = s(o.dpd_now.max())
    f["n_overdue_now"] = s(o.dpd_now.apply(lambda v: (v > 0).sum()))
    f["worst12_max"] = s(o.worst12.max())
    f["n_late12"] = s(o.worst12.apply(lambda v: (v > 0).sum()))
    f["n_open"] = n_open
    f["n_lenders"] = s(o.lender_id.nunique())
    f["n_nbfi"] = s(nb.size())
    f["share_nbfi"] = np.where(n_open > 0, f.n_nbfi / np.maximum(n_open, 1), 0)
    f["bal_inc"] = bal / inc.reindex(idx).to_numpy()
    # −1 = «хамааралгүй» (шугам/карт байхгүй, хуваарьт зээл байхгүй, үлдэгдэл 0) → тусдаа бүлэг
    f["line_util"] = np.where(s(rv.orig.sum()) > 0, s(rv.balance.sum()) / np.maximum(s(rv.orig.sum()), 1), MISSING)
    f["paid_share"] = np.where(s(am.orig.sum()) > 0, 1 - s(am.balance.sum()) / np.maximum(s(am.orig.sum()), 1), MISSING)
    f["max_bal_share"] = np.where(bal > 0, s(o.balance.max()) / np.maximum(bal, 1), MISSING)
    f["dti"] = s(o.pay.sum()) / inc.reindex(idx).to_numpy()
    f["dti_nbfi"] = s(nb.pay.sum()) / inc.reindex(idx).to_numpy()
    f["new6"] = s(o.opened_m.apply(lambda v: (v <= 6).sum()))
    f["new12"] = s(o.opened_m.apply(lambda v: (v <= 12).sum()))
    f["m_since_new"] = s(o.opened_m.min(), 120)
    f["oldest_m"] = s(o.opened_m.max())
    f["n_closed5"] = s(loans[loans.closed & (loans.role == "own")].groupby("customer_id").size())
    f["has_secured"] = (s(own[own.collateral != "none"].groupby("customer_id").size()) > 0).astype(float)
    f["n_cob"] = s(loans[loans.role == "cob"].groupby("customer_id").size())
    return f


if __name__ == "__main__":
    loans = pd.read_csv("synthetic_zms_loans.csv")
    cust = pd.read_csv("synthetic_zms_customers.csv")
    f = build(loans, cust)
    print(f.describe().T.round(2).to_string())

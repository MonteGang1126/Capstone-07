"""
ЗМС-ийн лавлагааны БҮТЭЦТЭЙ синтетик өгөгдөл (зээл тус бүрээр), v3.

Бодит лавлагааны баганууд → энд үүсгэх талбар:
  Төрөл (Зээл / Зээлийн шугам / Кредит карт)   → product: loan | line | card | mortgage
  Олгосон байгууллага ([Банк] / [ББСБ] / апп)   → lender_type: bank | nbfi | app ; lender_id
  Анх олгосон зээлийн хэмжээ                    → orig (шугам, картын хувьд лимит)
  Зээлийн хүү                                    → rate (сарын %)
  Олгосон / Төлөгдөх / Төлөгдсөн огноо          → opened_m (хэдэн сарын өмнө), term_m, closed
  Үндсэн зээлийн үлдэгдэл                        → balance
  Хугацаа хэтэрсэн эсэх                          → dpd_now (одоо), worst12 (12 сарын хамгийн их)
  Барьцаа хөрөнгө                                → collateral: none | house | car
  «Хамтран зээлдэгчээр орсон өр»                → role: own | cob
Нэр, регистр, барьцааны дугаар зэрэг хувийн мэдээлэл огт үүсгэхгүй.

Орлогыг лавлагаанд байдаггүй тул хэрэглэгч оруулна гэж үзэж customers.csv-д тусад нь өгнө.

Гаралт:  synthetic_zms_loans.csv  (зээл бүр нэг мөр)
         synthetic_zms_customers.csv  (customer_id, obs_month, income, target)
Dependent: ажиглалтаас хойш 12 сард 90+ → 1; ≤30 → 0; 31–89 → −1 (хасна).
"""
# «Үнэн» эрсдэлийн функц нь салбарын таамаглалыг тусгана: хэтрэлт, ББСБ/апп, шинэ зээл, DTI, шугамын ашиглалт ↑;
# зээлийн түүх, хаасан зээл, барьцаа, төлөгдсөн хэсэг ↓. Хамтран зээлдэгч байх нь эрсдэлд нөлөөгүй.
import numpy as np
import pandas as pd

SEED = 20261213


def sig(z):
    return 1 / (1 + np.exp(-z))


def annuity(p, r, n):
    r = np.asarray(r, float) / 100
    n = np.maximum(np.asarray(n, float), 1)
    return np.where(r > 0, p * r / (1 - (1 + r) ** -n), p / n)


def make(n=50_000, seed=SEED):
    g = np.random.default_rng(seed)
    months = pd.period_range("2023-01", "2024-12", freq="M")
    obs = g.integers(0, len(months), n)
    risk = g.normal(0, 1, n)                       # ажиглагддаггүй зан төлөв
    stress = 0.45 * risk + g.normal(0, 0.9, n)     # мөнгөний дарамт
    income = np.round(np.clip(g.lognormal(np.log(1.9e6), 0.45, n), 3e5, 1.2e7), -3)
    L = np.clip(np.round(2 + g.gamma(1.4 + 0.35 * np.clip(risk, -1, 3), 0.9)), 2, 8).astype(int)
    extra = g.poisson(0.25 * L)
    n_open = L + extra
    n_closed = g.poisson(np.clip(1.3 + 0.25 * L - 0.25 * risk, 0.2, None))
    n_cob = (g.random(n) < 0.09).astype(int)

    # ----- нээлттэй, өөрийн зээлүүд
    cid = np.repeat(np.arange(n), n_open)
    k = np.concatenate([np.arange(m) for m in n_open])
    Lc = L[cid]
    lender_idx = np.where(k < Lc, k, g.integers(0, Lc))
    p_nb = np.clip(0.35 + 0.12 * risk[cid], 0.1, 0.85)
    lt = np.where(lender_idx == 0, 0, np.where(lender_idx == 1, 1, (g.random(len(cid)) < p_nb).astype(int)))
    lt = np.where((lt == 1) & (g.random(len(cid)) < np.clip(0.25 + 0.15 * risk[cid], 0.05, 0.7)), 2, lt)  # 0 банк 1 ББСБ 2 апп
    u = g.random(len(cid))
    product = np.select([lt == 0, lt == 1, lt == 2],
                        [np.where(u < .55, "loan", np.where(u < .85, "card", "mortgage")),
                         np.where(u < .5, "loan", "line"), "loan"], "loan")
    scale = (income[cid] / 1.9e6) ** 0.6
    orig = np.select([product == "mortgage", (product == "loan") & (lt == 0), product == "card",
                      (product == "loan") & (lt == 1), product == "line", lt == 2],
                     [g.lognormal(np.log(6e7), .35, len(cid)), g.lognormal(np.log(1.1e7), .5, len(cid)),
                      g.lognormal(np.log(3e6), .5, len(cid)), g.lognormal(np.log(3e6), .5, len(cid)),
                      g.lognormal(np.log(1e6), .5, len(cid)), g.lognormal(np.log(6e5), .5, len(cid))]) * scale
    orig = np.round(orig, -4)
    term = np.select([product == "mortgage", (product == "loan") & (lt == 0), product == "card",
                      (product == "loan") & (lt == 1), product == "line", lt == 2],
                     [g.integers(120, 241, len(cid)), g.integers(24, 61, len(cid)), np.full(len(cid), 60),
                      g.integers(6, 37, len(cid)), np.full(len(cid), 60), g.integers(1, 7, len(cid))])
    newish = g.random(len(cid)) < np.clip(0.18 + 0.10 * risk[cid] + 0.06 * stress[cid], 0.03, 0.7)
    opened = np.where(newish, g.integers(0, 7, len(cid)), g.integers(7, 97, len(cid)))
    opened = np.minimum(opened, term - 1)
    rate = np.select([product == "mortgage", (product == "loan") & (lt == 0), product == "card", lt == 1, lt == 2],
                     [np.full(len(cid), 0.5), g.uniform(1.4, 2.0, len(cid)), np.full(len(cid), 2.2),
                      g.uniform(2.5, 4.0, len(cid)), g.uniform(4.0, 6.0, len(cid))]).round(2)
    revolving = np.isin(product, ["card", "line"])
    util = np.clip(g.beta(2, 3, len(cid)) + 0.18 * stress[cid] + 0.08 * risk[cid], 0, 1)
    rem = (term - opened) / term
    balance = np.round(np.where(revolving, util * orig, orig * np.clip(rem * g.uniform(.85, 1.05, len(cid)), .02, 1)), -3)
    balance = np.where(revolving & (g.random(len(cid)) < 0.18), 0, balance)          # 0 үлдэгдэлтэй нээлттэй шугам
    pay = np.round(np.where(revolving, 0.05 * balance, annuity(balance, rate, term - opened)), -3)
    p_late = sig(-3.7 + 0.75 * stress[cid] + 0.55 * risk[cid] + 0.5 * (lt == 2) + 0.25 * (lt == 1))
    late = g.random(len(cid)) < p_late
    dpd_now = np.where(late, np.where(g.random(len(cid)) < .62, g.integers(1, 30, len(cid)), g.integers(30, 90, len(cid))), 0)
    hist = g.random(len(cid)) < sig(-2.7 + 0.7 * risk[cid] + 0.4 * stress[cid])
    worst12 = np.maximum(dpd_now, np.where(hist, g.choice([5, 15, 35, 65], len(cid), p=[.45, .3, .17, .08]), 0))
    coll = np.where(product == "mortgage", "house",
                    np.where((product == "loan") & (lt == 0) & (g.random(len(cid)) < .2), "car", "none"))
    own = pd.DataFrame({"customer_id": cid, "lender_id": lender_idx, "lender_type": np.array(["bank", "nbfi", "app"])[lt],
                        "product": product, "orig": orig, "rate": rate, "opened_m": opened, "term_m": term,
                        "closed": False, "balance": balance, "pay": pay, "dpd_now": dpd_now, "worst12": worst12,
                        "collateral": coll, "role": "own"})

    # ----- хаагдсан зээлүүд (сүүлийн 5 жил)
    cc = np.repeat(np.arange(n), n_closed)
    m = len(cc)
    clt = (g.random(m) < np.clip(0.45 + 0.1 * risk[cc], .1, .9)).astype(int)
    closed = pd.DataFrame({"customer_id": cc, "lender_id": 100 + np.arange(m) % 7, "lender_type": np.where(clt, "nbfi", "bank"),
                           "product": "loan", "orig": np.round(g.lognormal(np.log(2e6), .7, m), -4), "rate": 0.0,
                           "opened_m": g.integers(12, 61, m), "term_m": 12, "closed": True, "balance": 0.0, "pay": 0.0,
                           "dpd_now": 0, "worst12": 0, "collateral": "none", "role": "own"})
    # ----- хамтран зээлдэгчээр орсон зээл
    co = np.where(n_cob > 0)[0]
    q = len(co)
    mort = g.random(q) < .7
    o2 = np.round(np.where(mort, g.lognormal(np.log(5e7), .4, q), g.lognormal(np.log(1e7), .5, q)), -4)
    cob = pd.DataFrame({"customer_id": co, "lender_id": 200, "lender_type": np.where(mort, "bank", "nbfi"),
                        "product": np.where(mort, "mortgage", "loan"), "orig": o2, "rate": np.where(mort, .5, 2.8),
                        "opened_m": g.integers(6, 120, q), "term_m": np.where(mort, 180, 48), "closed": False,
                        "balance": np.round(o2 * g.uniform(.3, .95, q), -3), "pay": 0.0, "dpd_now": 0, "worst12": 0,
                        "collateral": np.where(mort, "house", "none"), "role": "cob"})
    loans = pd.concat([own, closed, cob], ignore_index=True).sort_values(["customer_id", "closed", "role"])

    # ----- «үнэн» эрсдэл (загвар үүнийг мэдэхгүй): ажиглагдах шинж + ажиглагдахгүй risk
    o = own.groupby("customer_id")
    dpd_max = o.dpd_now.max().reindex(range(n), fill_value=0).to_numpy()
    n_late12 = o.worst12.apply(lambda s: (s > 0).sum()).reindex(range(n), fill_value=0).to_numpy()
    w12 = o.worst12.max().reindex(range(n), fill_value=0).to_numpy()
    n_nb = o.lender_type.apply(lambda s: (s != "bank").sum()).reindex(range(n), fill_value=0).to_numpy()
    new6 = o.opened_m.apply(lambda s: (s <= 6).sum()).reindex(range(n), fill_value=0).to_numpy()
    dti = (o.pay.sum().reindex(range(n), fill_value=0) / income).to_numpy()
    rv = own[np.isin(own["product"], ["card", "line"])].groupby("customer_id")
    lu = (rv.balance.sum() / rv.orig.sum().clip(lower=1)).reindex(range(n), fill_value=0).to_numpy()
    oldest = o.opened_m.max().reindex(range(n), fill_value=0).to_numpy()
    bal = o.balance.sum()
    secured = own[own.collateral != "none"].groupby("customer_id").size().reindex(range(n), fill_value=0).to_numpy()
    amo = own[~np.isin(own["product"], ["card", "line"])].groupby("customer_id")
    paid = (1 - amo.balance.sum() / amo.orig.sum().clip(lower=1)).reindex(range(n), fill_value=0).to_numpy()
    since_new = o.opened_m.min().reindex(range(n), fill_value=120).to_numpy()
    z = (-4.35 + np.select([dpd_max == 0, dpd_max < 30], [0, .85], 1.7) + 0.22 * np.minimum(n_late12, 4)
         + 0.35 * (w12 >= 30) + 0.22 * np.minimum(n_nb, 5) + 0.25 * np.minimum(new6, 4)
         + 1.9 * np.clip(dti - .35, 0, .8) + 0.8 * np.clip(lu - .5, 0, .5) - 0.004 * np.minimum(oldest, 96)
         - 0.13 * np.minimum(n_closed, 5) - 0.35 * (secured > 0) - 0.55 * paid + 0.35 * (since_new <= 2)
         + 0.08 * np.log1p(bal.reindex(range(n), fill_value=0).to_numpy() / income)
         + 0.3 * risk + 0.2 * stress + 0.01 * obs
         + g.normal(0, .4, n))
    p = sig(z)
    bad = g.random(n) < p
    indet = (~bad) & (g.random(n) < np.clip(0.6 * p + .015, 0, .3))
    cust = pd.DataFrame({"customer_id": np.arange(n), "obs_month": months[obs].astype(str), "income": income,
                         "target": np.where(bad, 1, np.where(indet, -1, 0))})
    return loans, cust


if __name__ == "__main__":
    loans, cust = make()
    loans.to_csv("synthetic_zms_loans.csv", index=False)
    cust.to_csv("synthetic_zms_customers.csv", index=False)
    t = cust[cust.target >= 0].target
    print(f"{len(cust):,} харилцагч, {len(loans):,} зээлийн мөр "
          f"(нээлттэй {(~loans.closed & (loans.role == 'own')).sum():,}, хаагдсан {loans.closed.sum():,}, "
          f"хамтран {(loans.role == 'cob').sum():,}); муу хувь {t.mean():.1%}")

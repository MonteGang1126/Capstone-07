"""
Тэнцвэр — «Зээлийн жин» ML загвар, v3: ЗМС лавлагааны бүтэцтэй өгөгдөл → FE → WoE scorecard

Урсгал:
  zms_synth.py  : зээл тус бүрийн синтетик мөр (лавлагааны баганатай ижил) + орлого + target
  fe.py         : 21 хувьсагч, 6 ангилал (Төлөлт, Зээлийн тоо, Үлдэгдэл, Сарын дарамт, Шинэ зээл, Түүх/барьцаа)
  энэ файл      : монотон WoE бүлэглэлт → IV → хувьсагч сонголт (10–15) → логистик регресс →
                  оноо (PDO 40, 600 = 20:1) → 5 бүлэг → баталгаажуулалт → weight_model_v3.json

Сонголтын дүрэм:
  1) IV ≥ 0.02;  2) өмнө сонгосонтой WoE корреляц < 0.7;
  3) forward selection: in-time validation Gini-г хамгийн их өсгөх хувьсагчийг нэмнэ,
     10 хүрээгүй эсвэл өсөлт ≥ 0.15 нэгж байх хүртэл, дээд тал нь 15;
  4) коэффициент ≤ 0 (WoE-ийн эсрэг чиглэл) эсвэл p ≥ 0.05 гарвал хасаж дахин сургана.

Dependent: ажиглалтаас хойш 12 сард 90+ → 1; ≤30 → 0; 31–89 хасна. OOT: 2024.07–12.
Харьцуулалт: v2 (5 чулуу, β ≥ 0 LR) ижил өгөгдөл дээр.

АНХААР: синтетик өгөгдөл — арга зүйг шалгана. Бодит ЗМС: synthetic_zms_*.csv-г бодит
экспортоор (ижил баганатай) сольж ажиллуулна.
"""
import json

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

import fe

LEVELS = ["Бага", "Дундаас доогуур", "Дунд", "Дундаас дээгүүр", "Өндөр"]
PD_CUTS = [0.05, 0.10, 0.18, 0.30]
PDO, ODDS0, SCORE0 = 40, 20, 600
FAC = PDO / np.log(2)
OFF = SCORE0 - FAC * np.log(ODDS0)
MIN_SHARE, MAX_VARS, MIN_VARS = 0.05, 15, 10


# ---------------------------------------------------------------- хэмжүүр
def gini(y, s):
    return 2 * roc_auc_score(y, s) - 1


def ks(y, s):
    o = np.argsort(s)
    yb = y[o]
    return float(np.max(np.abs(np.cumsum(yb) / yb.sum() - np.cumsum(1 - yb) / (1 - yb).sum())))


def boot_ci(y, s, f, b=300, seed=1):
    r = np.random.default_rng(seed)
    v = [f(y[i], s[i]) for i in (r.integers(0, len(y), len(y)) for _ in range(b))]
    return [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]


def psi_counts(a, b):
    a, b = np.asarray(a, float) / np.sum(a) + 1e-6, np.asarray(b, float) / np.sum(b) + 1e-6
    return float(np.sum((a - b) * np.log(a / b)))


# ---------------------------------------------------------------- монотон WoE бүлэглэлт
def nice(v):
    if v == 0:
        return 0.0
    m = 10 ** (np.floor(np.log10(abs(v))) - 1)
    return float(np.round(v / m) * m)


def bin_feature(x, y):
    """Буцаана: дээд хязгаарууд (x ≤ edge[i] → бүлэг i; сүүлийнх нь inf), WoE, муу хувь, хувь, IV.
    x == −1 («хамааралгүй») байвал тусдаа эхний бүлэг (зааг −0.5), монотон шаардлагаас гадуур."""
    miss = x == fe.MISSING
    if miss.any() and (~miss).any():
        r = bin_feature(x[~miss], y[~miss])
        edges = [-0.5] + r["edges"]
        k = np.searchsorted(edges, x, side="left")
        n, b = np.bincount(k, minlength=len(edges)), np.bincount(k, weights=y, minlength=len(edges))
        g = n - b
        bd, gd = (b + .5) / (b.sum() + .5), (g + .5) / (g.sum() + .5)
        woe = np.log(bd / gd)
        return {"edges": [float(e) for e in edges], "woe": woe.tolist(), "bad_rate": (b / np.maximum(n, 1)).tolist(),
                "share": (n / len(x)).tolist(), "iv": float(np.sum((bd - gd) * woe)), "missing_bin": True}
    qs = np.unique([nice(q) for q in np.quantile(x, np.linspace(.05, .95, 19))])
    edges = list(qs) + [np.inf]
    direction = np.sign(np.corrcoef(x, y)[0, 1]) or 1.0

    def stats(ed):
        k = np.searchsorted(ed, x, side="left")
        n = np.bincount(k, minlength=len(ed))
        b = np.bincount(k, weights=y, minlength=len(ed))
        return n, b

    while True:
        n, b = stats(edges)
        keep = n > 0
        if not keep.all():
            edges = [e for e, kk in zip(edges, keep) if kk]
            continue
        br = b / n
        # 1) жижиг бүлэг → хөршид нэгтгэх; 2) монотон биш → нэгтгэх
        small = np.where(n / len(x) < MIN_SHARE)[0]
        bad_pair = [i for i in range(len(br) - 1) if direction * (br[i + 1] - br[i]) <= 0]
        if len(edges) <= 1 or (len(small) == 0 and not bad_pair):
            break
        i = small[0] if len(small) else bad_pair[0]
        j = i if i < len(edges) - 1 else i - 1          # edges[j]-г устгаснаар j ба j+1 нэгдэнэ
        del edges[j]
    n, b = stats(edges)
    g = n - b
    bd, gd = (b + .5) / (b.sum() + .5), (g + .5) / (g.sum() + .5)
    woe = np.log(bd / gd)
    iv = float(np.sum((bd - gd) * woe))
    return {"edges": [float(e) for e in edges], "woe": woe.tolist(), "bad_rate": (b / n).tolist(),
            "share": (n / len(x)).tolist(), "iv": iv}


def apply_woe(x, bm):
    k = np.searchsorted(bm["edges"], x, side="left")
    return np.asarray(bm["woe"])[np.minimum(k, len(bm["woe"]) - 1)]


# ---------------------------------------------------------------- логистик регресс
def fit_lr(X, y):
    m = LogisticRegression(C=1e4, max_iter=5000).fit(X, y)
    return float(m.intercept_[0]), m.coef_[0].astype(float)


def pvalues(X, y, b0, b):
    Xc = np.c_[np.ones(len(X)), X]
    p = 1 / (1 + np.exp(-(Xc @ np.r_[b0, b])))
    H = (Xc * (p * (1 - p))[:, None]).T @ Xc
    se = np.sqrt(np.diag(np.linalg.inv(H)))[1:]
    from scipy.stats import norm
    return (2 * (1 - norm.cdf(np.abs(b / se)))).tolist()


def vif(X):
    out = []
    for c in range(X.shape[1]):
        o = np.c_[np.ones(len(X)), np.delete(X, c, axis=1)]
        beta, *_ = np.linalg.lstsq(o, X[:, c], rcond=None)
        r2 = 1 - np.var(X[:, c] - o @ beta) / np.var(X[:, c])
        out.append(round(float(1 / max(1 - r2, 1e-9)), 2))
    return out


def nn_logit(X, y, l2=1e-3):
    n, k = X.shape

    def f(w):
        z = w[0] + X @ w[1:]
        p = 1 / (1 + np.exp(-z))
        return (np.sum(np.logaddexp(0, z) - y * z) / n + l2 * np.sum(w[1:] ** 2),
                np.r_[np.mean(p - y), X.T @ (p - y) / n + 2 * l2 * w[1:]])

    r = minimize(f, np.r_[np.log(y.mean() / (1 - y.mean())), np.full(k, .1)], jac=True,
                 method="L-BFGS-B", bounds=[(None, None)] + [(0, None)] * k)
    return r.x[0], r.x[1:]


def calib(y, p, q=10):
    e = np.unique(np.quantile(p, np.linspace(0, 1, q + 1)))
    k = np.clip(np.searchsorted(e, p, side="right") - 1, 0, len(e) - 2)
    rows, hl = [], 0.0
    for i in range(len(e) - 1):
        m = k == i
        n, o, ex = int(m.sum()), float(y[m].sum()), float(p[m].sum())
        rows.append({"n": n, "pred": round(ex / n, 4), "obs": round(o / n, 4)})
        if 0 < ex < n:
            hl += (o - ex) ** 2 / (ex * (1 - ex / n))
    return rows, round(hl, 2)


# ---------------------------------------------------------------- гол урсгал
def main():
    loans = pd.read_csv("synthetic_zms_loans.csv")
    cust = pd.read_csv("synthetic_zms_customers.csv")
    F = fe.build(loans, cust).merge(cust, on="customer_id")
    d = F[F.target >= 0].reset_index(drop=True)
    y = d.target.to_numpy()
    oot = (d.obs_month >= "2024-07").to_numpy()
    rr = np.random.default_rng(42).random(len(d))
    tr, te = (~oot) & (rr >= .3), (~oot) & (rr < .3)
    # e-Mongolia-гийн ЗМС-ийн PDF-д хэтрэлтийн ХОНОГ, 12 сарын түүх байхгүй («Хугацаа хэтэрсэн эсэх» Тийм/Үгүй л бий)
    # → апп PDF-ээс тооцож чадахгүй хувьсагчийг нэр дэвшигчээс хасна. Хэтрэлтийг n_overdue_now (Тийм-ийн тоо) илэрхийлнэ.
    feats = [f for f in fe.FEATURES if f not in fe.NOT_IN_PDF]

    # 1) бүлэглэлт + IV (зөвхөн train дээр)
    bins = {f: bin_feature(d.loc[tr, f].to_numpy(float), y[tr]) for f in feats}
    W = pd.DataFrame({f: apply_woe(d[f].to_numpy(float), bins[f]) for f in feats})
    iv = {f: round(bins[f]["iv"], 4) for f in feats}

    # 2) forward selection
    cand = [f for f in sorted(feats, key=lambda f: -iv[f]) if iv[f] >= 0.02 and len(bins[f]["edges"]) > 1]
    sel, trace, best = [], [], 0.0
    while cand and len(sel) < MAX_VARS:
        scores = []
        for f in cand:
            if sel and max(abs(np.corrcoef(W.loc[tr, f], W.loc[tr, s])[0, 1]) for s in sel) >= 0.7:
                continue
            b0, b = fit_lr(W.loc[tr, sel + [f]].to_numpy(), y[tr])
            scores.append((gini(y[te], W.loc[te, sel + [f]].to_numpy() @ b), f))
        if not scores:
            break
        g, f = max(scores)
        if len(sel) >= MIN_VARS and g - best < 0.0015:
            break
        sel.append(f); cand.remove(f); best = g
        trace.append({"var": f, "val_gini": round(g, 4)})
    # 3) тэмдэг шалгах
    while True:
        b0, b = fit_lr(W.loc[tr, sel].to_numpy(), y[tr])
        pv = pvalues(W.loc[tr, sel].to_numpy(), y[tr], b0, b)
        bad = [s for s, c, p_ in zip(sel, b, pv) if c <= 0 or p_ >= 0.05]
        if not bad:
            break
        sel.remove(max(bad, key=lambda s: pv[sel.index(s)]))

    Xs = W[sel].to_numpy()
    z_tr = b0 + Xs @ b
    # 4) тогтмолыг сүүлийн 6 сараар (2024.01–06) дахин тааруулах
    rec = (~oot) & (d.obs_month >= "2024-01").to_numpy()
    zr = b0 + Xs[rec] @ b
    shift = minimize(lambda a: np.sum(np.logaddexp(0, zr + a[0]) - y[rec] * (zr + a[0])), [0.0]).x[0]
    b0r = b0 + shift
    z = b0r + Xs @ b
    pdv = 1 / (1 + np.exp(-z))
    p_raw = 1 / (1 + np.exp(-(b0 + Xs @ b)))
    score = np.clip(np.round(OFF - FAC * z), 300, 850)

    # 5) оноо (points) хувьсагч бүрийн бүлэг бүрт
    k = len(sel)
    variables = []
    for s, c, pv in zip(sel, b, pvalues(Xs[tr], y[tr], b0, b)):
        bm = bins[s]
        pts = [round(float(-FAC * c * w + (OFF - FAC * b0r) / k), 1) for w in bm["woe"]]
        cat, label, unit = fe.FEATURES[s]
        # CSI: тухайн хувьсагчийн бүлгийн тархалт train ↔ OOT
        kt = np.bincount(np.minimum(np.searchsorted(bm["edges"], d.loc[tr, s], side="left"), len(pts) - 1), minlength=len(pts))
        ko = np.bincount(np.minimum(np.searchsorted(bm["edges"], d.loc[oot, s], side="left"), len(pts) - 1), minlength=len(pts))
        variables.append({"key": s, "cat": cat, "label": label, "unit": unit, "beta": round(float(c), 4),
                          "p_value": float(f"{pv:.2g}"), "iv": iv[s], "edges": [None if np.isinf(e) else e for e in bm["edges"]],
                          "woe": [round(w, 4) for w in bm["woe"]], "bad_rate": [round(v, 4) for v in bm["bad_rate"]],
                          "share": [round(v, 4) for v in bm["share"]], "points": pts, "csi": round(psi_counts(kt, ko), 4)})
    vifs = vif(Xs[tr])
    for v, vv in zip(variables, vifs):
        v["vif"] = vv
    # хасахад Gini хэд унах (тухайн хувьсагчийн өвөрмөц хувь нэмэр)
    full = gini(y[oot], z[oot])
    for v in variables:
        rest = [s for s in sel if s != v["key"]]
        c0, c = fit_lr(W.loc[tr, rest].to_numpy(), y[tr])
        v["drop_gini_oot"] = round(full - gini(y[oot], W.loc[oot, rest].to_numpy() @ c), 4)

    # 6) v2 суурь (5 чулуу) ижил өгөгдөл дээр
    pw = lambda x, pts: np.interp(x, *zip(*pts))
    st = np.c_[np.clip(np.clip(d.n_open - 2, 0, 4) * .6 + np.clip(d.n_lenders - 1, 0, 4) * .4, 0, 4),
               np.where(d.n_overdue_now == 0, 0, np.clip(np.select([d.n_overdue_now == 1, d.n_overdue_now == 2], [2.5, 3.5], 4) + (d.dpd_now_max >= 30), 0, 4)),
               pw(d.bal_inc, [(0, 0), (6, 1), (12, 2), (24, 3), (36, 4)]),
               pw(d.dti, [(0, 0), (.3, 1), (.45, 2), (.55, 3), (.7, 4)]),
               np.clip(d.n_nbfi + d.new6 * .5, 0, 4)]
    v0, v = nn_logit(st[tr], y[tr])
    z_v2 = v0 + st @ v
    allvar_b0, allvar_b = fit_lr(W.loc[tr, feats].to_numpy(), y[tr])
    z_all = allvar_b0 + W[feats].to_numpy() @ allvar_b

    def perf(s):
        return {kk: {"gini": round(gini(y[m], s[m]), 4), "ks": round(ks(y[m], s[m]), 4)}
                for kk, m in (("train", tr), ("test", te), ("oot", oot))}

    lv = np.searchsorted(PD_CUTS, pdv, side="right")
    bands = []
    for i, name in enumerate(LEVELS):
        m = oot & (lv == i)
        bands.append({"level": name, "share": round(float(m.sum() / oot.sum()), 4),
                      "bad_rate": round(float(y[m].mean()), 4) if m.sum() else None,
                      "mean_pd": round(float(pdv[m].mean()), 4) if m.sum() else None})
    cal, hl = calib(y[oot], pdv[oot])
    _, hl_raw = calib(y[oot], p_raw[oot])
    _, hl_te = calib(y[te], p_raw[te])
    ed = np.arange(300, 851, 25)
    res = {
        "version": 3,
        "note": "СИНТЕТИК өгөгдөл (v3: ЗМС лавлагааны бүтэцтэй зээл тус бүрийн мөр → 21 FE хувьсагч). Бодит ЗМС + орлогоор дахин сургана.",
        "cats": fe.CATS, "candidates": {f: {"cat": fe.FEATURES[f][0], "label": fe.FEATURES[f][1], "iv": iv[f],
                                            "selected": f in sel} for f in feats},
        "selection_trace": trace, "variables": variables,
        "intercept": round(float(b0r), 4), "intercept_train": round(float(b0), 4),
        "pdo": PDO, "odds0": ODDS0, "score0": SCORE0, "pd_cuts": PD_CUTS, "levels": LEVELS,
        "score_cuts": [int(np.round(OFF - FAC * np.log(c / (1 - c)))) for c in PD_CUTS],
        "n": {"train": int(tr.sum()), "test": int(te.sum()), "oot": int(oot.sum()),
              "bad_rate_oot": round(float(y[oot].mean()), 4), "loans": int(len(loans)), "customers": int(len(cust))},
        "perf": {"scorecard_v3": perf(z), "all_21_vars": perf(z_all), "v2_5_stones": perf(z_v2)},
        "ci_oot": {"gini": boot_ci(y[oot], z[oot], gini), "ks": boot_ci(y[oot], z[oot], ks)},
        "brier_oot": round(float(brier_score_loss(y[oot], pdv[oot])), 4),
        "brier_ref": round(float(y[oot].mean() * (1 - y[oot].mean())), 4),
        "calibration_oot": cal,
        "hosmer_lemeshow": {"test_in_time": hl_te, "oot_before_recal": hl_raw, "oot_after_recal": hl, "df": len(cal) - 2},
        "mean_pd_vs_actual_oot": {"before_recal": round(float(p_raw[oot].mean()), 4),
                                  "after_recal": round(float(pdv[oot].mean()), 4), "actual": round(float(y[oot].mean()), 4)},
        "psi_score_train_vs_oot": round(psi_counts(np.histogram(score[tr], ed)[0], np.histogram(score[oot], ed)[0]), 4),
        "bands_oot": bands,
        "monotone": all(a["bad_rate"] < c["bad_rate"] for a, c in zip(bands, bands[1:]) if a["bad_rate"] and c["bad_rate"]),
    }
    json.dump(res, open("weight_model_v3.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    out = d[["customer_id", "obs_month", "target"] + sel].copy()
    out["pd"], out["score"], out["level"] = pdv.round(4), score.astype(int), lv
    out.to_csv("synthetic_weight.csv", index=False)
    print("Сонгосон:", len(sel), sel)
    print("Perf OOT:", {k_: v_["oot"] for k_, v_ in res["perf"].items()})
    print("CI", res["ci_oot"], "HL", res["hosmer_lemeshow"], res["mean_pd_vs_actual_oot"], "PSI", res["psi_score_train_vs_oot"])
    for v_ in variables:
        print(f"  {v_['cat']:5} {v_['key']:13} β={v_['beta']:.3f} p={v_['p_value']} IV={v_['iv']:.3f} VIF={v_['vif']} "
              f"ΔGini={v_['drop_gini_oot']*100:.2f} CSI={v_['csi']} bins={len(v_['points'])} pts={v_['points']}")
    print("Not selected IV:", {f: iv[f] for f in feats if f not in sel})
    print("Bands:", [(b_["level"], b_["share"], b_["mean_pd"], b_["bad_rate"]) for b_ in bands], res["monotone"], res["score_cuts"])


if __name__ == "__main__":
    main()

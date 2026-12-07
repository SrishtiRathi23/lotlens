"""Step 3 of the pipeline (PRD 7.1, M3): expected days to sell, plus two baselines.

    python ml/train.py

Expected days describe a fairly priced, fully listed car like this one, so the model only
sees vehicle and market facts: vehicle age, mileage, log asking price (absolute level, not
price vs market), body type, make group, peer supply count and region demand index. It
never sees photos, descriptions, price position or funnel numbers; otherwise an overpriced
car would simply be "expected" to be slow and its problem would disappear.

Models (compared on the newest 20% of cars by purchase date):
  survival  lifelines Weibull AFT (penalizer 0.01), learns from sold AND unsold (censored) cars
  B0        flat 45-day rule
  B1        linear regression on sold cars only
  B2        LightGBM regressor on sold cars only
Writes predictions (expected_days) and data/build/model_results.json.
"""
from __future__ import annotations

import json
import time
import warnings

import numpy as np
import pandas as pd
from lifelines import KaplanMeierFitter, WeibullAFTFitter
from lifelines.utils import concordance_index
from sklearn.linear_model import LinearRegression

import common as C

warnings.filterwarnings("ignore", category=UserWarning)
TOP_MAKES = 12
FLAT_RULE_DAYS = 45


def log(msg: str) -> None:
    print(f"[train] {msg}", flush=True)


def model_frame(con) -> pd.DataFrame:
    df = C.read_df(con, """SELECT v.stock_id, v.cohort, v.year, v.make, v.body, v.mileage, v.price, v.supply_n,
                                  v.demand_index, e.acquired_on, e.end_on, e.exit
                           FROM vehicles v JOIN sim_events e USING (stock_id)""")
    df["duration"] = (pd.to_datetime(df["end_on"]) - pd.to_datetime(df["acquired_on"])).dt.days.clip(lower=1)
    df["event"] = (df["exit"] == "sold").astype(int)
    df["acquired_on"] = pd.to_datetime(df["acquired_on"])
    return df


def design(df: pd.DataFrame, top_makes: list[str], bodies: list[str]) -> pd.DataFrame:
    """Feature matrix: vehicle and market facts only (see module docstring)."""
    today_year = int(C.sim_params()["today"][:4])
    X = pd.DataFrame(index=df.index)
    X["vehicle_age"] = today_year - df["year"]
    X["mileage_10k"] = df["mileage"] / 10000
    X["log_price"] = np.log(df["price"])
    X["log_supply"] = np.log1p(df["supply_n"])
    X["log_demand"] = np.log(df["demand_index"])
    for b in bodies[1:]:                       # first body type is the reference level
        X[f"body_{b}"] = (df["body"] == b).astype(int)
    for m in top_makes:                        # makes outside the top 12 are the reference "other"
        X[f"make_{m}"] = (df["make"] == m).astype(int)
    return X


def km_median(durations, events) -> float | None:
    if len(durations) < 5:
        return None
    km = KaplanMeierFitter().fit(durations, events)
    m = km.median_survival_time_
    return None if not np.isfinite(m) else float(m)


def fit_survival(X: pd.DataFrame, duration, event) -> WeibullAFTFitter:
    data = X.assign(duration=duration.values, event=event.values)
    return WeibullAFTFitter(penalizer=0.01).fit(data, duration_col="duration", event_col="event")


def predict_days(model: WeibullAFTFitter, X: pd.DataFrame) -> np.ndarray:
    return np.clip(np.asarray(model.predict_median(X), dtype=float), 1, 365)


def main() -> None:
    t0 = time.time()
    con = C.connect()
    df = model_frame(con)
    top_makes = df["make"].value_counts().head(TOP_MAKES).index.tolist()
    bodies = sorted(df["body"].unique())
    X = design(df, top_makes, bodies)
    X = X.loc[:, X.std() > 0]

    # 80/20 split by acquisition date: train on older cars, test on newer ones (no leakage).
    cut = df["acquired_on"].quantile(0.8)
    train, test = df["acquired_on"] <= cut, df["acquired_on"] > cut
    Xtr, Xte = X[train], X[test]
    Xtr = Xtr.loc[:, Xtr.std() > 0]
    Xte = Xte[Xtr.columns]
    sold_tr = train & (df["event"] == 1)
    log(f"train {int(train.sum())} cars ({int(sold_tr.sum())} sold), test {int(test.sum())} cars "
        f"({int((test & (df['event'] == 1)).sum())} sold), split date {cut.date()}")

    surv = fit_survival(Xtr, df.loc[train, "duration"], df.loc[train, "event"])
    preds = {
        "flat_45_day_rule": np.full(int(test.sum()), float(FLAT_RULE_DAYS)),
        "linear_regression_sold_only": LinearRegression().fit(Xtr[sold_tr[train].values], df.loc[sold_tr, "duration"]).predict(Xte),
        "survival_weibull_aft": predict_days(surv, Xte),
    }
    try:
        from lightgbm import LGBMRegressor
        lgbm = LGBMRegressor(n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=30,
                             subsample=0.9, subsample_freq=1, colsample_bytree=0.9, random_state=42, verbose=-1)
        lgbm.fit(Xtr[sold_tr[train].values], df.loc[sold_tr, "duration"])
        preds["lightgbm_sold_only"] = lgbm.predict(Xte)
    except ImportError:
        log("lightgbm not installed: skipping B2")

    dur_te, ev_te = df.loc[test, "duration"].values, df.loc[test, "event"].values
    sold_te = ev_te == 1
    order = ["flat_45_day_rule", "linear_regression_sold_only", "lightgbm_sold_only", "survival_weibull_aft"]
    labels = {"flat_45_day_rule": "Flat 45-day rule (B0)", "linear_regression_sold_only": "Linear regression, sold cars only (B1)",
              "lightgbm_sold_only": "LightGBM, sold cars only (B2)", "survival_weibull_aft": "Survival model, Weibull AFT (LotLens)"}
    models = []
    for name in order:
        if name not in preds:
            continue
        p = preds[name]
        models.append({
            "name": name, "label": labels[name],
            "c_index": round(float(concordance_index(dur_te, p, ev_te)), 3),
            "mae_days_sold": round(float(np.mean(np.abs(p[sold_te] - dur_te[sold_te]))), 1),
            "mean_prediction_days": round(float(np.mean(p)), 1),
        })
        log(f"{labels[name]:45s} C-index {models[-1]['c_index']:.3f}  MAE {models[-1]['mae_days_sold']}")

    # Calibration: predicted vs actual (Kaplan-Meier) median by predicted-days decile.
    p = preds["survival_weibull_aft"]
    deciles = pd.qcut(pd.Series(p).rank(method="first"), 10, labels=False)
    calibration = []
    for d in range(10):
        m = (deciles == d).values
        calibration.append({"decile": d + 1, "n": int(m.sum()), "predicted_median": round(float(np.median(p[m])), 1),
                            "actual_median_km": km_median(dur_te[m], ev_te[m])})

    # Production model: all cars (sold and censored) -> expected days for every car.
    surv_all = fit_survival(X, df["duration"], df["event"])
    expected = np.rint(predict_days(surv_all, X)).astype(int)
    C.write_df(con, "predictions", pd.DataFrame({"stock_id": df["stock_id"], "expected_days": expected,
                                                 "model": "weibull_aft_all"}))
    coefs = surv_all.summary.reset_index()[["param", "covariate", "coef", "p"]]
    coefs.to_csv(C.BUILD / "model_coefficients.csv", index=False)

    test_frame = pd.DataFrame({"stock_id": df.loc[test, "stock_id"].values, "duration": dur_te, "event": ev_te,
                               **{f"pred_{k}": v for k, v in preds.items()}})
    C.write_df(con, "test_predictions", test_frame)
    results = {
        "split": {"rule": "80/20 by acquisition date", "cutoff": str(cut.date()), "train_n": int(train.sum()),
                  "test_n": int(test.sum()), "test_sold_n": int(sold_te.sum()), "test_censored_n": int((~sold_te).sum())},
        "features": list(X.columns),
        "models": models,
        "calibration": calibration,
        "production_model": {"name": "weibull_aft_all", "n": int(len(df)), "median_expected_days": float(np.median(expected))},
    }
    (C.BUILD / "model_results.json").write_text(json.dumps(results, indent=2))
    log(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()

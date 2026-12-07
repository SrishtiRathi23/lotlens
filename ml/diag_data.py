"""Diagnosis inputs straight from the build database, for any car and any "as of" date.

export_app_db.py uses it for the early-catch flags and evaluate.py for the early-catch,
planted-fault and honesty tests. It reads vehicles, events, daily funnel rows, photos and
peer statistics; it never reads sim_faults (only evaluate.py does, to pick fault-free cars
and to score the planted test).
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import pandas as pd

import common as C
from app.core.diagnoser import diagnose


def _d(value) -> date | None:
    if value is None or (isinstance(value, float) and np.isnan(value)) or value == "":
        return None
    return date.fromisoformat(str(value)[:10])


class BuildData:
    def __init__(self, con, stock_ids: list[str] | None = None):
        where = ""
        if stock_ids is not None:
            ids = ",".join(f"'{s}'" for s in stock_ids)
            where = f" WHERE stock_id IN ({ids})"
        self.vehicles = {r["stock_id"]: r for r in C.read_df(con, "SELECT * FROM vehicles" + where).to_dict("records")}
        self.events = {r["stock_id"]: r for r in C.read_df(con, "SELECT * FROM sim_events" + where).to_dict("records")}
        self.peers = {r["stock_id"]: r for r in C.read_df(con, "SELECT * FROM funnel_peers" + where).to_dict("records")}
        has_pred = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'predictions'").fetchone()
        self.pred = dict(con.execute("SELECT stock_id, expected_days FROM predictions" + where).fetchall()) if has_pred else {}
        photos = C.read_df(con, "SELECT * FROM photos" + where + " ORDER BY stock_id, position")
        self.photos: dict[str, list[dict]] = {}
        for r in photos.to_dict("records"):
            self.photos.setdefault(r["stock_id"], []).append(
                {"photo_id": r["photo_id"], "position": int(r["position"]), "angle": r["angle_label"],
                 "caption": r["caption"], "blur": r["blur"], "lighting": r["lighting"], "is_active": bool(r["is_active"])})
        daily = C.read_df(con, "SELECT * FROM sim_funnel_daily" + where + " ORDER BY stock_id, date")
        self.daily: dict[str, dict[str, np.ndarray]] = {}
        for sid, g in daily.groupby("stock_id", sort=False):
            self.daily[sid] = {"date": pd.to_datetime(g["date"]).dt.date.to_numpy(),
                               **{k: g[k].to_numpy(dtype=int) for k in ("srp_views", "vdp_views", "leads", "test_drives")}}

    # --- pieces -----------------------------------------------------------------------------

    def raw_timeline(self, sid: str) -> dict:
        e = self.events[sid]
        return {k: _d(e.get(k)) for k in ("acquired_on", "recon_start", "recon_end", "photographed_on",
                                           "listed_on", "sold_on")}

    def funnel_upto(self, sid: str, as_of: date) -> dict | None:
        """Funnel totals over live days before the as-of date (None if the car was not live)."""
        tl = self.raw_timeline(sid)
        if tl["listed_on"] is None or tl["listed_on"] > as_of:
            return None
        d = self.daily.get(sid)
        if d is None:
            return {"srp": 0, "vdp": 0, "leads": 0, "test_drives": 0}
        m = d["date"] < as_of
        return {"srp": int(d["srp_views"][m].sum()), "vdp": int(d["vdp_views"][m].sum()),
                "leads": int(d["leads"][m].sum()), "test_drives": int(d["test_drives"][m].sum())}

    def peer_groups(self, sid: str) -> dict:
        v, p = self.vehicles[sid], self.peers.get(sid) or {}
        funnel = None
        if p.get("level") is not None and not pd.isna(p.get("level")):
            funnel = {k: (None if pd.isna(p.get(k)) else p.get(k)) for k in
                      ("level", "n", "srp_per_day", "ctr", "lead_rate", "td_rate", "srp_total", "ttl",
                       "repair_days", "photo_days")}
            funnel["level"] = int(funnel["level"])
        nan = lambda x: None if x is None or (isinstance(x, float) and np.isnan(x)) else x
        market = {"level": nan(v.get("market_level")), "n": int(v.get("market_n") or 0),
                  "price_median": nan(v.get("price_median")), "photo_median": nan(v.get("photo_median")),
                  "supply_n": int(v.get("supply_n") or 0), "high_supply": int(v.get("high_supply") or 0)}
        words = {"level": nan(v.get("words_level")), "n": int(v.get("words_n") or 0), "median": nan(v.get("words_median"))}
        return {"funnel": funnel, "market": market, "words": words}

    def car(self, sid: str) -> dict:
        v = self.vehicles[sid]
        car = {k: v.get(k) for k in ("stock_id", "year", "make", "model", "trim", "mileage", "price", "vin", "body",
                                      "colour", "drivetrain", "description")}
        car["year"], car["mileage"], car["price"] = int(car["year"]), int(car["mileage"]), int(car["price"])
        car["features"] = json.loads(v.get("features_json") or "[]")
        car["photos"] = [dict(p) for p in self.photos.get(sid, [])]
        return car

    def sim_flags(self, sid: str) -> dict:
        v = self.vehicles[sid]
        return {"description": bool(v.get("sim_description")), "photo_count": bool(v.get("sim_photo_count"))}

    # --- diagnosis ------------------------------------------------------------------------------

    def diagnose(self, sid: str, as_of: date, expected_days: int | None = None, holding_cost: float = 40,
                 car: dict | None = None, raw_timeline: dict | None = None, funnel="auto", peers: dict | None = None):
        tl = raw_timeline or self.raw_timeline(sid)
        if funnel == "auto":
            funnel = self.funnel_upto(sid, as_of)
        exp = expected_days if expected_days is not None else self.pred.get(sid)
        return diagnose(car or self.car(sid), tl, funnel, peers or self.peer_groups(sid),
                        None if exp is None else int(exp), as_of, holding_cost, self.sim_flags(sid))

    def early_flag(self, sid: str, expected_days: int | None = None, first: int = 7, last: int = 15,
                   today: date | None = None) -> int | None:
        """1 if a daily check between day 7 and day 15 of age flags the car Late or At risk.

        None when the car was not on the lot long enough (sold before day 7, or younger than 7 days).
        """
        tl = self.raw_timeline(sid)
        acquired = tl["acquired_on"]
        for day in range(first, last + 1):
            as_of = acquired + timedelta(days=day)
            if (today and as_of > today) or (tl["sold_on"] and as_of >= tl["sold_on"]):
                return None if day == first else 0
            d = self.diagnose(sid, as_of, expected_days)
            if d["status"] in ("late", "at_risk"):
                return 1
        return 0

"""Reusable analysis functions for the two-plant solar monitoring dataset.

Plant A: hybrid PV + battery plant (2 hybrid inverters, 216 kWp each, set to zero export).
Plant B: on-grid PV plant (486 kWp, 4 x 125 kW string inverters).
All times are local (UTC+2). Energy from power curves = sum(kW) x interval (h).
"""
from pathlib import Path
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
TARIFF_EGP_PER_KWH = 2.5          # EXAMPLE tariff, not the actual contract price; used only to express value
PLANT_B_KWP = 486
INVERTERS_B = ["inv1_kw", "inv2_kw", "inv3_kw", "inv4_kw"]


# ---------- loading ----------
def load_plant_a_daily():
    return pd.read_csv(DATA / "plant_a_daily.csv", parse_dates=["date"])

def load_plant_a_5min():
    return pd.read_csv(DATA / "plant_a_5min.csv", parse_dates=["time"])

def load_plant_b_daily():
    return pd.read_csv(DATA / "plant_b_daily.csv", parse_dates=["date"])

def load_plant_b_15min():
    return pd.read_csv(DATA / "plant_b_15min.csv", parse_dates=["time"]).set_index("time")

def load_plant_b_faults():
    return pd.read_csv(DATA / "plant_b_faults.csv", parse_dates=["start", "end"])


# ---------- data quality ----------
def check_daily_vs_curve(daily, curve, inverter=1, tol=0.25):
    """Compare the portal's daily load total with the integral of the 5-min load curve.
    Returns days where they disagree by more than `tol` (fraction)."""
    c = curve[curve.inverter == inverter].set_index("time")
    load_curve = (c["load_kw"].resample("D").sum() * 5 / 60).rename("curve_load_kwh")
    d = daily.set_index("date")[f"inv{inverter}_load_kwh"].rename("portal_load_kwh")
    df = pd.concat([d, load_curve], axis=1).dropna()
    df["diff_pct"] = (df.portal_load_kwh - df.curve_load_kwh) / df.curve_load_kwh
    return df[df.diff_pct.abs() > tol]


# ---------- Plant A (hybrid) ----------
def plant_a_energy_balance(daily, corrections=None):
    """Load, grid import, solar+battery supply and export over the period.
    `corrections` maps (date, column) -> value for portal totals known to be wrong."""
    d = daily.copy().set_index("date")
    for (day, col), val in (corrections or {}).items():
        d.loc[pd.Timestamp(day), col] = val
    load = d.filter(like="_load_kwh").sum().sum()
    imp = d.filter(like="_grid_import_kwh").sum().sum()
    exp = d.filter(like="_grid_export_kwh").sum().sum()
    return {"load_kwh": load, "grid_import_kwh": imp, "supplied_by_plant_kwh": load - imp,
            "solar_share_of_load": (load - imp) / load, "grid_export_kwh": exp}

def hourly_profile(curve, inverter=1):
    """Average kW by hour of day: PV, load, grid import, battery."""
    c = curve[curve.inverter == inverter].copy()
    c["grid_import_kw"] = (-c["grid_kw"]).clip(lower=0)
    c["hour"] = c.time.dt.hour
    return c.groupby("hour")[["pv_kw", "load_kw", "grid_import_kw", "battery_kw"]].mean()

def grid_charging(curve, min_kw=5):
    """5-min points where the battery charges while the plant imports more from the grid
    than PV can explain (battery charging from grid). Returns energy per day and inverter."""
    c = curve.copy()
    imp = (-c["grid_kw"]).clip(lower=0)
    from_grid = pd.concat([c["battery_kw"] - c["pv_kw"], imp], axis=1).min(axis=1)
    c["grid_charge_kwh"] = from_grid.where((c["battery_kw"] > min_kw) & (from_grid > 0), 0) * 5 / 60
    out = c.groupby([c.time.dt.date, "inverter"])["grid_charge_kwh"].sum()
    return out[out > 1]


# ---------- Plant B (on-grid) ----------
def specific_yield(daily):
    d = daily.copy()
    d["kwh_per_kwp"] = d.yield_kwh / PLANT_B_KWP
    return d

def midday_dips(plant_kw, start=9, end=15, ratio=0.7):
    """15-min readings in [start, end) h that fall below `ratio` x both neighbours.
    Loss for each dip = mean(neighbours) - actual (a conservative interpolation)."""
    p = plant_kw.fillna(0)
    prev, nxt = p.shift(1), p.shift(-1)
    hrs = p.index.hour
    dip = (p < ratio * prev) & (p < ratio * nxt) & (hrs >= start) & (hrs < end)
    loss_kwh = (((prev + nxt) / 2 - p) * 0.25).where(dip, 0)
    return pd.DataFrame({"dip": dip, "loss_kwh": loss_kwh})

def envelope_loss(plant_kw, start=9, end=15, window_days=15, q=0.9, ratio=0.7, exclude_days=()):
    """Upper-bound loss: energy below a rolling 'good-day' envelope (90th percentile of the
    same 15-min slot over +/- 7 days), counted only where output < 70 % of the envelope.
    Clouds also fall below the envelope, so this over-states trips; exclude known weather days."""
    P = plant_kw.fillna(0).to_frame("p")
    P["slot"], P["day"] = P.index.time, P.index.normalize()
    piv = P.pivot_table(index="day", columns="slot", values="p")
    env = piv.rolling(window_days, center=True, min_periods=5).quantile(q)
    cols = [c for c in piv.columns if start <= c.hour < end]
    gap = ((env - piv).clip(lower=0).where(piv < ratio * env)[cols] * 0.25).sum(axis=1)
    return gap.drop([pd.Timestamp(d) for d in exclude_days if pd.Timestamp(d) in gap.index])


# ---------- alert rule (automation demo) ----------
def midday_trip_alerts(df15, rated_kw=125, start=9, end=15):
    """Rule that could run on each new 15-min reading (one-interval lag for confirmation).

    PLANT_TRIP     plant power < 70 % of both neighbouring readings, 09:00-15:00
    INVERTER_TRIP  one inverter < 50 % of the median of the other three while
                   that median is > 20 % of rated power (sun is up, others fine)
    """
    alerts = []
    dips = midday_dips(df15["plant_kw"], start, end)
    for t in dips.index[dips.dip]:
        alerts.append({"time": t, "type": "PLANT_TRIP", "inverter": "all",
                       "est_loss_kwh": round(dips.loss_kwh[t], 1)})
    win = df15.between_time(f"{start:02d}:00", f"{end - 1:02d}:45")
    for c in INVERTERS_B:
        peers = win[[x for x in INVERTERS_B if x != c]].median(axis=1)
        hit = (win[c] < 0.5 * peers) & (peers > 0.2 * rated_kw)
        for t in win.index[hit]:
            if t in dips.index[dips.dip]:
                continue  # already covered by a plant-level alert
            alerts.append({"time": t, "type": "INVERTER_TRIP", "inverter": c[3],
                           "est_loss_kwh": round((peers[t] - win[c][t]) * 0.25, 1)})
    return pd.DataFrame(alerts).sort_values("time").reset_index(drop=True)

def match_alerts_to_faults(alerts, faults, tolerance="20min"):
    """Share of alerts that have an inverter fault/alarm record within `tolerance`."""
    f = faults.sort_values("start")[["start", "fault"]].rename(columns={"start": "fault_time"})
    a = alerts.sort_values("time")
    m = pd.merge_asof(a, f, left_on="time", right_on="fault_time",
                      direction="nearest", tolerance=pd.Timedelta(tolerance))
    return m

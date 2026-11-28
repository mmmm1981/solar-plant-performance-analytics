"""Midday-trip alert rule for an on-grid PV plant (automation demo).

Usage:
    python alerts/midday_trip_alert.py                      # runs on the sample data
    python alerts/midday_trip_alert.py my_15min.csv faults.csv

Input: 15-min CSV with columns time, inv1_kw..inv4_kw, plant_kw (and optionally a fault log
with columns start, fault). Output: alerts.csv plus a short daily digest on stdout, the kind of
message that could be sent to an O&M chat group or ticketing system each evening.
"""
import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import solar_analytics as sa


def main(curve_csv=None, faults_csv=None, out="alerts.csv"):
    df = (pd.read_csv(curve_csv, parse_dates=["time"]).set_index("time")
          if curve_csv else sa.load_plant_b_15min())
    faults = (pd.read_csv(faults_csv, parse_dates=["start"]) if faults_csv
              else sa.load_plant_b_faults())
    alerts = sa.match_alerts_to_faults(sa.midday_trip_alerts(df), faults)
    first_log = faults.start.min().normalize()
    alerts["status"] = "possible cloud"
    alerts.loc[alerts.fault_time.notna(), "status"] = "CONFIRMED"
    alerts.loc[alerts.time < first_log, "status"] = "no fault log"
    alerts.to_csv(out, index=False)

    print(f"{len(alerts)} alerts written to {out}\n")
    digest = alerts.groupby(alerts.time.dt.date).agg(
        alerts=("type", "size"), confirmed=("status", lambda s: (s == "CONFIRMED").sum()),
        est_loss_kwh=("est_loss_kwh", "sum"))
    print("Daily digest (last 10 days):")
    print(digest.tail(10).to_string())


if __name__ == "__main__":
    main(*sys.argv[1:3])

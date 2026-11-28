# Solar plant performance analytics

**Turning two months of inverter-portal exports into findings an O&M team can act on.**

Two commercial solar plants in Egypt, about 60 days of monitoring data (Sep to Nov 2026), analysed to answer three questions an owner actually asks: *How much is the plant saving? What is going wrong? How much is it costing?* The analysis found repeated midday inverter trips, two control issues on the hybrid plant and two days where portal totals disagree with the measured curves, and it estimates the energy lost as a range.

> **Data integrity:** all measurements are real and unmodified; only names were anonymised. Money values use an **example tariff of 2.5 EGP/kWh**, which is *not* the plants' actual contract price. Every number below is reproduced by `notebooks/findings.ipynb` from the CSV files in `data/`.

| | Plant A | Plant B |
|---|---|---|
| Type | Hybrid PV + battery, zero export | On-grid PV |
| Size | 2 hybrid inverters, 216 kWp each | 486 kWp, 4 string inverters |
| Data | Daily totals, 5-min curves, alarm log | Daily yield, 15-min curves, fault log |

## Key findings

| # | Finding | Evidence |
|---|---|---|
| 1 | **Plant A covered 57 % of the site load** (33.4 MWh of 58.9 MWh, 24 Sep to 11 Nov), about 83k EGP at the example tariff. On inverter 1's average day, only 2 % of the load between 08:00 and 17:00 comes from the grid; at night 85 % does. | Chart 1 |
| 2 | **Plant A exported 446 kWh although it is set to zero export**, and on 8 Nov **charged its batteries with about 94 kWh from the grid**. Both point to control settings that need checking. | Notebook §2 |
| 3 | **Plant B trips repeatedly around midday.** The fault log holds 733 records in 10 days: 633 are code 640, 83 are grid overvoltage. On 10 Nov alone there were 619 records (594 of them code 640, logged 11:28 to 14:32), and plant output fell sharply three times between 13:00 and 14:30. Similar midday dips appear in the power data from September, but the fault log only starts on 2 Nov, so earlier dips cannot be confirmed as trips (some are clouds). | Charts 2, 3, 4 |
| 4 | **Estimated energy lost to midday dips: 6.3 to 27.5 MWh in 62 days (4 % to 19 % of yield)**, about 16k to 69k EGP at the example tariff. The lower bound counts only short dips; the upper bound also includes some cloud effect and long outages of unknown cause, so the true trip loss lies in between. | Notebook §3 |
| 5 | **Portal totals need checking.** The 31 Oct daily load total (347 kWh) is about 65 % below the 5-minute curve (about 990 kWh); 13 Oct is also flagged and not yet investigated. Headline figures use the portal totals as reported. | Notebook §1 |

**Recommended next steps:** ask the inverter vendor about code 640 and the missing fault history before 2 Nov, measure grid voltage at midday, correct the hybrid export and grid-charging settings, and run an insulation test on one of Plant A's PV arrays (it logged 4 PV insulation alarms).

## Charts

| | |
|---|---|
| ![Plant A daily profile](charts/1_plant_a_daily_profile.png) | ![Plant B daily yield](charts/2_plant_b_daily_yield.png) |
| ![Plant B trip day](charts/3_plant_b_trip_day.png) | ![Plant B faults](charts/4_plant_b_faults.png) |

## Method: AI-assisted, engineer-checked

1. **Collect.** Daily totals, 5/15-minute power curves and alarm logs exported from the two vendor cloud portals (no on-site gateway).
2. **Validate.** Portal daily totals are checked against the integral of the power curves before any figure is reported.
3. **Analyse.** An AI assistant (Claude) did the first pass and helped write the code in this repository: cleaning, energy balances, dip detection, fault grouping and draft reports.
4. **Check.** The author, the plants' O&M engineer, reviewed the findings against site knowledge (outage dates, weather, commissioning events). Where the data cannot separate causes (trips vs clouds), losses are given as a range, not a single number.
5. **Automate.** The detection logic is packaged as an alert rule (below).

## Automation demo: midday-trip alert

`alerts/midday_trip_alert.py` runs a rule on 15-minute data:

* **PLANT_TRIP**: plant power falls below 70 % of both neighbouring readings between 09:00 and 15:00.
* **INVERTER_TRIP**: one inverter falls below 50 % of the median of the other three while the sun is up.

Each alert is cross-checked with the inverter fault log: *CONFIRMED* if a fault was logged within 20 minutes, otherwise *possible cloud*. It writes `alerts.csv` and prints a daily digest that could be sent to an O&M chat group.

**Limits, stated plainly:** over 62 days it raised 139 alerts. Since 2 Nov (when the fault log starts) it raised 21, and only 6 of them (29 %) match a logged event: inverter faults on 2, 8 and 10 Nov and a grid outage on 4 Nov. The rest are most likely clouds, which look like trips in power data. It also misses trips that clear within a few minutes (for example inverter 3 on 9 Nov at 12:57), because they fall between 15-minute samples. Alerts before 2 Nov cannot be checked at all. This is a demonstration, not a production rule: it would need an irradiance reference (sensor or clear-sky model) or the inverter fault code as a second condition.

## Repository

```
data/        anonymised sample data (CSV)
src/         solar_analytics.py: loading, data-quality checks, loss methods, alert rule
notebooks/   findings.ipynb: reproduces every number above
charts/      figures generated by the notebook
alerts/      midday_trip_alert.py: the alert rule as a script
```

```bash
pip install -r requirements.txt
cd notebooks && jupyter notebook findings.ipynb
python alerts/midday_trip_alert.py
```

## About the data

Real monitoring data, exported from the inverter vendors' portals and not altered. It is anonymised: the client, the site, serial numbers and all commercial terms are removed, and the plants are called Plant A and Plant B. Some days have missing 5-minute points, and 11 Nov is a partial day (to about 16:30). Times are local (UTC+2). Money values use an example tariff of 2.5 EGP/kWh, not the actual contract price. Fault history for Plant B starts on 2 Nov because the portal keeps no older records.

| File | Contents |
|---|---|
| `plant_a_daily.csv` | Daily PV, load, grid import/export, battery charge/discharge per inverter |
| `plant_a_5min.csv` | 5-minute PV, load, battery, grid power and battery state of charge |
| `plant_a_alarms.csv` | Every alarm logged by the hybrid inverters |
| `plant_b_daily.csv` | Daily yield and fault-record count |
| `plant_b_15min.csv` | 15-minute active power of the 4 inverters and the plant |
| `plant_b_faults.csv` | Every fault/alarm record from 2 Nov |

## Author

**Mohamed Mostafa**: telecom network operations and automation engineer (20+ years, Huawei and Ericsson) now working in solar plant operations. Interested in data and automation roles in renewable energy and telecom.

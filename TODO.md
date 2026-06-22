# App TODO / Known Issues

## Bugs

### [x] Crosshair sync wrong date on growth charts
When hovering over a bar in the Revenue & Earnings Growth % chart (or Absolute Revenue/NI chart),
the Price/RSI and Valuation History charts show a tooltip with a wrong date (e.g. hovering Q2 2026
highlights 2024-07-01 on the price chart).

**Root cause:** Recharts `syncId` syncs charts by **array index**, not by date value. The growth
chart has ~8 bars over 2 years; the price chart has ~500 daily bars. Hovering bar index 3 on the
growth chart highlights data point index 3 on the price chart (day 3 of 500), not the matching date.

**Fix direction:** Either:
- Remove `syncId` from the growth/absolute charts (crosshair won't sync, but no misleading date)
- OR on growth bar hover, draw a `ReferenceLine` on the price chart at the matching `end_date`
  instead of relying on syncId index matching

---

## Feature Requests / Backlog

### [ ] Historical portfolio snapshots (daily net worth tracking)
Daily snapshot of held positions into `historical_snapshots` table after market close.
Enables portfolio net worth chart over time and per-ticker P&L history.
Schema already exists in `orm_models.py` — needs APScheduler job + endpoint + chart.

### [x] cycle sort by "absolute P&L inc", "absolute P&L dec", "% P&L inc", "% P&L dec" on clicking "P&L"

### [x] cycle sort by "absolute Day Change inc", "absolute Day Change dec", "% Day Change inc", "% Day Change dec" on clicking "Day Change"

### [x] save/retain "sort by" key between refreh and page loads.

### [ ] change the "charts" page name to "analysis", add a text box named "thesis" which is user fillable, with following format:

title - "64 character length title" 

"paragraph explaining what was done and why its needed"

        the title text should appear in "notes" column

### [x] implement show/hide account size button, that will show/hide account sizes like total portfolio value, units etc

### [ ] Every two weeks, do a detailed review of the app design / architure. identify any ad-hoc design points/changes that were implemented and might make the app less scalable. idetify improvements, optimization, add to todo.md as seperate section
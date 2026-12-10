# IPO Tracker 2026 — Project Handoff

Everything needed to rebuild and run the IPO Tracker dashboard on a new account and computer. Last updated: 10-Dec-2026.

**Files in this folder**

| File | What it is |
|---|---|
| `IPO Tracker.html` | Master dashboard file: 333 rows, prices as of the 10-Dec-2026 close. Opens in any browser. |
| `audit.py` | Data-check script. Run `python audit.py "IPO Tracker.html"` |
| `update.py` | Updater. `python update.py prices` (10:30, 15:00) or `python update.py ipos` (16:00). Add `--dry-run` to preview |
| `tv_bse_map.json` | BSE scrip code → TradingView BSE ticker (130 names; new ones are added automatically) |
| `logs/update.log`, `backups/` | Run log (search it for "NEEDS OWNER") and the last 30 versions of the HTML |
| `IPO-Tracker-Handoff.md` | This document |

---

## 0. What is running now (set up 10-Dec-2026 on this PC)

Folder `C:\Shreyash\IPOTrackerDashboard`. Three Windows scheduled tasks, Monday–Friday:

| Task | Time (IST) | What it does |
|---|---|---|
| `IPODashboard_Prices_1030` | 10:30 | `update.py prices`: CMP of every listed row from TradingView (tvdatafeed), recalculates Change %, updates the footer and the top-right "Updated" button |
| `IPODashboard_Prices_1500` | 15:00 | Same price update (before the 15:30 close, so it is the 15:00 price, not the official close) |
| `IPODashboard_NewIPOs_1600` | 16:00 | `update.py ipos`: Chittorgarh IPO list. Adds new upcoming IPOs, updates exchange / price band / listing date, and when an IPO has listed switches it to Listed with symbol, BSE code, listing open (first daily bar open on TradingView) and CMP. No other prices change |

- **Published at https://nexusequity.github.io/ipo/** (GitHub Pages, public repo `Nexusequity/ipo`, branch `main`). After every run `update.py` commits the page and pushes it (login via Git Credential Manager); the site refreshes about a minute later. A failed push shows as "NEEDS OWNER" in the log. `--no-push` skips it. Local copy: http://localhost:8780/ while the local server runs.
- The data stays inside the HTML (no `data.json`), so the page still opens by double-click. Each write keeps a backup.
- New IPOs list at 10:00 and are switched to Listed at the 16:00 run.
- Upcoming rows with no announced listing date get closing date + 3 working days. IPOs with no price band yet are skipped until one is announced.
- New upcoming rows have blank sector fields: the log lists them under "NEEDS OWNER".
- Top-right "Updated" button: last price run (green dot = today). Click it for the last IPO check, the schedule and the next run.
- The PC must be on (a missed run starts when it next wakes). Exchange holidays aren't skipped; the run just re-reads the last close.
- Sections 6–9 below describe the earlier cloud/broker plan. The price schedule and source there are superseded by this section.

---

## 1. Goal

A dashboard of every 2026 Indian IPO, Mainboard and SME, that:

- keeps the current look: editorial style, stat cards, scrolling ticker tape, sortable table, filters, CSV export and a light/dark toggle;
- adds each new listing **on its listing day**;
- refreshes the current price of every listed name **twice a day, Monday–Friday, at 10:30 and 15:00 IST**, from TradingView via `tvdatafeed`;
- fetches upcoming IPOs from Chittorgarh (ipo_dashboard.asp data) **once a day at 16:00**;
- lists upcoming IPOs before they list.

---

## 2. Data model

The page reads one JavaScript array, `const DATA = [...]`, inside the HTML. Each row has these fields:

| Field | Example | Notes |
|---|---|---|
| `company` | `"Encube Ethicals Ltd"` | Full legal name |
| `symbol` | `"ENCUBE"` | NSE symbol. Blank for BSE-only stocks |
| `bseCode` | `"545048"` | BSE scrip code. Blank for NSE-only stocks |
| `listingAt` | `"BSE, NSE"` / `"NSE SME"` / `"BSE SME"` / `"BSE"` / `"SME (TBA)"` | Exchange |
| `listingDate` | `"10-Dec-2026"` | Format DD-Mon-YYYY |
| `issuePrice` | `657.0` | Upper end of the price band, adjusted for splits and bonuses |
| `listOpenPrice` | `950.0` | Listing-day **opening** price (NSE for mainboard), split/bonus-adjusted. `null` if upcoming |
| `cmp` | `974.1` | Current market price. `null` if upcoming |
| `pctChange` | `2.54` | **CMP vs List Price**, in %. `null` if upcoming |
| `subSector` / `industry` / `sector` | 3 levels | Sector classification |
| `category` | `"Mainboard"` / `"SME"` | |
| `status` | `"Listed"` / `"Upcoming"` | Upcoming rows show "— Upcoming · lists DD-Mon —" |

The page calculates **List Gain %** itself as `(listOpenPrice − issuePrice) / issuePrice`. It is not stored.

**Change % rule:** always `(cmp / listOpenPrice − 1) × 100`. Every row uses this one basis.

---

## 3. Decisions already made

1. **Listing-day open for upcoming IPOs:** the owner provides it by hand or as an article link. If none arrives, fill it the day after listing. For IPOs that have already listed, look it up from sources.
2. **Corporate actions:** check every company for splits and bonuses, and adjust the issue and listing prices. Today only three are adjusted:
   - Waterways Leisure: 1:10 split
   - Aastha Spintex: 1:1 bonus
   - C K K Retail Mart: 5:1 bonus, so ₹163 ÷ 6 = ₹27.17
   - SBI Funds had a 3:1 bonus before its IPO, so it needs no adjustment.
3. **Symbols:** use Screener (screener.in) to fill missing NSE symbols and BSE codes.
4. **Sectors:** use a 3-level scheme only (Sector / Industry / Sub-Sector). The source is still to be confirmed (see Q5).
5. **Exclusions:** REITs and InvITs are left out for now.
6. **Upcoming IPOs:** rows with no prices are kept, because they are upcoming issues.
7. **Duplicates:** two rows with the same CMP are not automatically duplicates. Check the symbol or BSE code and the company name before merging.
8. **SME data:** IPO Premium (ipopremium.in) was the planned source, but it blocks automated access (HTTP 403). Use Chittorgarh or StockScans instead.

---

## 4. Data sources

| Need | Source | Notes |
|---|---|---|
| New listings, upcoming IPOs, issue price, listing date | **StockScans** (Claude connector) | `getIpoList`, `getIpoDetails`. Max 60 calls/min |
| Splits and bonuses | **StockScans** `getCorporateEvents` | Has no data at all for Shree Siddhivinayak Greentech; check it by hand |
| Listing-day open price | **Chittorgarh** "Listing Day Trading Information", plus listing articles (5paisa, Business Today, Groww, Moneycontrol, ET) | Don't rely on StockScans' "Listing price" when it equals the issue price exactly; check Chittorgarh. It was wrong for Fractal (₹900 vs the real ₹876). |
| NSE symbol / BSE code | **Screener** public pages and search API | Shows 2 industry levels only |
| Live prices (2×/day) | **TradingView via `tvdatafeed`** (decided 10-Dec-2026, replaces the broker API) | NSE symbol for NSE-listed rows; BSE ticker from `tv_bse_map.json` for BSE SME / BSE-only rows. Unofficial library, no login |
| New / upcoming IPOs (daily 16:00) | **Chittorgarh** IPO list feed (report 82, same data as ipo_dashboard.asp) | Adds new IPOs, updates price band / exchange / listing date, switches rows to Listed |

---

## 5. Current data status (master file)

- **333 rows** in total: 126 Mainboard, 207 SME, 316 listed and 17 upcoming.
- Duplicates are merged, REITs and InvITs removed, the 10 missing mainboard IPOs added, and company names are complete.
- No symbol or BSE code is used twice, and every row has a sub-sector.
- Change % uses the same basis (CMP vs List Price) on every row.
- **Splits/bonus check:** done for all 316 listed companies.
- **Listing-price check:** done for all 38 rows where List Price equalled Issue Price. 36 genuinely opened at their issue price.

**Fixes applied on 10-Dec-2026:**
- Swara Baby Products: list price set to ₹112.10.
- CSV export search now matches BSE codes.
- Shree Balajee Tapes: exchange set to NSE SME.
- See section 8D for details.

**Known minor issue:** the other 6 upcoming SME rows still show "SME (TBA)" as the exchange. Update each one when its exchange is confirmed or it lists.

---

## 6. Proposed architecture

```
Broker API ──(Mon–Fri 10:30, 12:30, 14:30, 16:30 IST)──► update script ──► data.json ──► dashboard page
StockScans ──(morning + evening)──► new listings, upcoming IPOs, splits/bonuses ──┘
Chittorgarh / articles ──(listing day)──► listing-day open price ──┘
```

- **Move the data out of the HTML.** Put `DATA` in its own `data.json` file. The page loads it, so the script only rewrites the JSON and the design is never touched.
- **Price job (decided):** runs 4 times a day, Monday–Friday, at **10:30, 12:30, 14:30 and 16:30 IST**, 2 hours apart.
  - Each run fetches every price in one batch call (NSE symbol, or BSE code for BSE SME) and recalculates `pctChange` and the "Prices as of" footer.
  - The market closes at 15:30, so the 16:30 run gives the official close.
  - It skips exchange holidays.
  - GitHub Actions cron (UTC): `0 5,7,9,11 * * 1-5`. Scheduled runs there can start 5–15 minutes late.
- **Listing job:** in the morning, check for the day's listings. At the 10:30 run, after IPOs list at 10:00, add them as listed rows. In the evening, fill in the listing-day opens and run the split/bonus check.
- **Hosting options:**
  - **A:** a scheduled Claude cloud task using StockScans. Good for the daily listing job; not for prices, because of the StockScans quota.
  - **B:** a Python script on GitHub Actions or a small cloud server, using a broker API for prices. Recommended for the price job: 4 runs × ~316 names is too many calls for StockScans' quota.
  - Likely setup: **B for prices, A or B for the daily listing job.**

---

## 7. Daily schedule (Monday–Friday, except exchange holidays)

| Time (IST) | Step | Who |
|---|---|---|
| ~9:00 | Check for IPOs listing today; add newly announced upcoming IPOs | Automatic |
| 10:00 | New IPOs start trading | — |
| **10:30** | **Price update 1.** Today's listings switch from "Upcoming" to "Listed" and get their symbol, code and opening price | Automatic, or from the owner's article |
| **12:30** | **Price update 2** | Automatic |
| **14:30** | **Price update 3** | Automatic |
| 15:30 | Market closes | — |
| **16:30** | **Price update 4:** the closing price | Automatic |
| Evening | Fill any missing listing-day opens from Chittorgarh. Run the split/bonus check on all companies. Run `audit.py` | Automatic. Anything unresolved goes to the owner |

---

## 8. Everything that needs the owner's input

### A. Decisions needed before the build (blocking)

| # | Decision | Options / notes | Answer |
|---|---|---|---|
| A1 | **Broker for live prices** | Free API: Angel One (SmartAPI), Upstox, Dhan (DhanHQ), Fyers. Paid: Zerodha (Kite Connect). Needs a trading account with that broker | |
| A2 | **Who can see the dashboard** | A private link for one person, or a public website | |
| A3 | **Where the scripts run** | GitHub Actions (needs a GitHub account) or a cloud server (name the provider). Will the new computer run anything locally? | |
| A4 | **Sector source** for Sector / Industry / Sub-Sector (3 levels only) | The RHP, NSE's industry classification, or something else | |
| A5 | **Which source wins when sources disagree** | Proposed order: exchange data, then Chittorgarh or listing articles, then StockScans | |

### B. Decisions that are useful but not blocking

| # | Decision | Options / notes | Answer |
|---|---|---|---|
| B1 | **Listing-day open for new IPOs** | Wait for the owner's article or number, or fill it from Chittorgarh the evening after listing. The earlier decision was the owner's article, otherwise the next day | |
| B2 | **Screener paid plan** | Yes or no. Only for manual symbol and listing-price lookups, never for automated price fetching | |

### C. One-time setup tasks (the owner does these)

1. Open an API account with the chosen broker (A1). Generate the **API key and secret** and store them as secrets in GitHub or the server, **never in the HTML or JSON**.
2. Create the GitHub account or cloud server account (A3).
3. On the Claude account that will run the listing job, connect **StockScans** (claude.ai → Settings → Connectors).
4. Copy this folder to the new computer, install Python 3.10 or later, and run `python audit.py "IPO Tracker.html"` to confirm the data is clean.

### D. Fixes to approve or do in the current master file

| # | Item | Action | Approve / done |
|---|---|---|---|
| D1 | **Swara Baby Products** List Price | Change ₹111 to **₹112.10** (NSE open on 09-Dec-2026; sources Chittorgarh and InvestorGain), then recalculate `pctChange` | **Done 10-Dec-2026**: list 112.10, Change % −11.69 |
| D2 | **CSV export search** ignores BSE codes | In the export filter, add `&& !(d.bseCode\|\|'').includes(q)` after the symbol check | **Done 10-Dec-2026** |
| D3 | **Shree Siddhivinayak Greentech** splits/bonuses | StockScans has no records. A web search found no bonus, split or record date. It listed on 02-Dec-2026, only days ago, so an action this soon is very unlikely | **Done**: no adjustment needed. Re-check monthly |
| D4 | **11-Dec-2026 listings**: Integris Medtech, TMC Transformers, Travelstack Tech, Shree Balajee Tapes | Shree Balajee's exchange set to **NSE SME** (NSE Emerge, per StockScans). Status, symbols, listing open and CMP can only be filled **after they list on 11-Dec**: status → Listed; add symbol/code, listing open and CMP | **Partly done**: exchange set; the rest is due 11-Dec after 10:00 |

### E. Ongoing, only when needed

| Task | How often |
|---|---|
| Send an article link or number for a new IPO's listing-day open, if available | On listing days, optional |
| Approve corrections the evening job flags (splits/bonuses found, sources disagreeing) | A few times a month |
| Look up the rare SME symbol or sector that can't be found automatically (Screener) | Occasional |
| Quick look at the dashboard after big listing days | Occasional |

**Not the owner's job:** updating prices, adding listings, recalculating percentages, checking for duplicates, or editing the HTML.

### Already decided (no action needed)
- Price updates: 4 a day, Mon–Fri, at 10:30, 12:30, 14:30 and 16:30 IST.
- Change % = CMP vs List Price for every row.
- Every company checked for splits and bonuses; issue and listing prices adjusted.
- REITs and InvITs excluded; upcoming rows kept; same CMP is not proof of a duplicate.
- Symbols from Screener; IPO Premium, TradingView and Screener ruled out for automated prices.

---

## 9. Build order once section 8 is answered

1. Apply the fixes in 8D.
2. Move `DATA` out of the HTML into `data.json`, and make the page load it. The design stays unchanged.
3. Write the price script: it takes the broker from A1 and keeps credentials as secrets. Schedule it at 10:30, 12:30, 14:30 and 16:30 IST, Mon–Fri. The GitHub Actions cron is `0 5,7,9,11 * * 1-5` in UTC.
4. Set up the listing and corporate-action job (StockScans): morning and evening.
5. Publish the page where A2/A3 decide.
6. Change the footer to show the time of the last update, e.g. "Prices as of 12:30 IST, 11-Dec-2026".

# Ship / USV Transit Ask — 2026-12-16

## The ask

Give 30 named, sonar-verified seamount candidates a modern multibeam swath.
The candidates already have a direct NCEI patch, a catalog gap, and a radius-
aware peak offset. They lack only independent confirmation by a recent survey
and an expert signature.

Three ways to do it, in order of feasibility:

1. **Transit detours (recommended).** Add 12–24 h of multibeam to any cruise
   that passes within ~250 nm of a target. No dedicated leg is needed.
2. **Dedicated leg.** 10–14 days for 4–6 targets in the central/eastern Pacific.
3. **USV mission.** One uncrewed surface vessel for 2–3 weeks over 3–4 targets.

## Target list

All 30 passing candidates are in `data/candidates/review_packet.csv`
(`status=pass`). The top 12 by relief:

| Rank | Feature | Lat | Lon | Relief | Offset | Source |
|---:|---|---:|---:|---:|---:|---|
| 1 | `sm-00f7478069cd` | −14.94 | −137.54 | 1,313 m | 4.3 km | audit |
| 2 | `sm-74be59eea489` | 15.01 | −39.67 | 1,155 m | 1.9 km | finalist |
| 3 | `sm-2de073b73e80` | 8.38 | −105.73 | 1,112 m | 0.2 km | finalist |
| 4 | `sm-788038436498` | 12.28 | −156.50 | 1,087 m | 4.3 km | audit |
| 5 | `sm-014cdc537457` | −20.03 | 88.56 | 1,059 m | 2.8 km | MB-System |
| 6 | `sm-3a7b2a25e6e2` | −11.18 | 94.98 | 1,036 m | 2.9 km | finalist |
| 7 | `sm-fb599d0b07f0` | 14.33 | −102.23 | 903 m | 3.1 km | MB-System |
| 8 | `sm-0df69a98b3be` | 39.33 | −135.88 | 846 m | 1.8 km | finalist |
| 9 | `sm-633915477111` | 10.31 | −98.59 | 843 m | 2.6 km | audit |
| 10 | `sm-5256dedbc775` | −17.15 | −135.82 | 826 m | 1.6 km | MB-System |
| 11 | `sm-16c692cc9006` | 25.25 | −140.32 | 819 m | 0.7 km | finalist |
| 12 | `sm-672e6f6de179` | 15.39 | −100.57 | 818 m | 1.3 km | finalist |

Two other high-relief pass candidates, `sm-0fba3de1c34f` and
`sm-204d91f48d23`, carry an MGDS conflict (the independent survey rejects them)
and are excluded from the top 12. Fifteen of the 30 pass candidates are already
independently replicated by a second survey.

The full 30 include 21 Pacific, 5 Indian, and 4 Atlantic candidates. One
Mediterranean candidate (`sm-cc1e6544d5b3`) needs its coordinates filled from
`regional_measurements.csv` before a transit request.

## Route arithmetic

At 10 kn (18.5 km/h), a Honolulu → Panama transit via six eastern/central
Pacific targets (`788`, `00f`, `5256`, `2de`, `fb59`, `6339`) is about
12,800 km: 29 days of transit plus 3 days of survey. A dedicated loop is a
28–32 day commitment.

Transit detours are the realistic route. Example one-day detours:

| Cruise corridor | Targets within reach |
|---|---|
| Hawaii ↔ Tahiti / Line Islands | `788`, `0fba`, `00f`, `5256` |
| Hawaii ↔ Panama | `204d`, `0df6`, `16c6`, `2de`, `fb59`, `6339`, `672e` |
| Australia ↔ Asia / Indian Ocean | `014c`, `3a7b`, `027a` |
| Canary / Cape Verde ↔ Caribbean | `74be`, `1838` |

## Platform options

| Program | Fit | Route in |
|---|---|---|
| Schmidt Ocean Institute | Global, multibeam on every leg, open data | Annual call for ship time |
| NOAA Okeanos Explorer | Pacific telepresence, multibeam mapping | NOAA Ocean Exploration notices |
| UNOLS vessels | Transit legs between Hawaii, Tahiti, Panama | Chief-scientist transit requests |
| Seabed 2030 / OceanQuest USV | Uncrewed, targeted patch mapping | Partnership proposal |
| University partners | Graduate cruise or transit project | Direct PI contact |

## What the ship does

For each target: one multibeam patch of 20 × 20 km at 12 kn, about 8–12 h,
with the existing NCEI patch as the center. The data go to NCEI MBBDB and the
project. The result is a second, independent multibeam survey that can promote
a candidate from "review" to "expert-confirmed" once two reviewers sign off.

## Why it is worth a ship day

The ocean pool has direct NCEI coverage for only 17.6% of candidates. The
independent audit puts the precision at 15.9% (95% CI 12.0–20.8), implying
about 48 directly verifiable candidates. The remaining ~52 are unreachable
without new sonar. The 30 in the packet are the highest-value subset: real
edifices, catalog-clear, context-clean, and already located to within a patch.

Contact: the project maintainer. Data and code: the repository. DOI: pending.

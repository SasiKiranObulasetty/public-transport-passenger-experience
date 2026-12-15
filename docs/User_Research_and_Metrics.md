# User Research & Metrics Framework (HEART & North-Star KPIs)

## 1. User Research Synthesis

### Key Commuter Pain Points Identified
Through transit commuter interviews and journey mapping across bus and metro corridors, four primary friction themes emerged:

1. **"Ghost Buses" & Schedule Drift**:
   - Static timetable apps display scheduled arrival times even when upstream congestion delays vehicles by 8-15 minutes.
   - *Product Response*: Delay-adjusted ETAs combining scheduled segment times with live observed route delay and headway irregularity.
2. **Boarding Anxiety & Unpredictable Crowding**:
   - Commuters cannot tell whether an approaching bus or train is comfortably empty or at crush capacity (`>= 95%`), leading to skipped boardings and missed connections.
   - *Product Response*: Real-time **Crowding Index (%)** with four clear visual threshold labels (`Low`, `Moderate`, `High`, `Severe`).
3. **Suboptimal Transfer Blindness**:
   - Riders default to familiar direct routes even when a route is severely delayed or packed, unaware that a 1-transfer alternative reaches the destination faster or with `Low`/`Moderate` crowding.
   - *Product Response*: Multi-criteria route recommender supporting **Fastest**, **Least Crowded**, and **Balanced** comparisons with explicit transfer wait estimates.
4. **Disconnected Rider Feedback Loops**:
   - Generic customer complaint forms are slow and hard to map back to specific corridor telemetry failures.
   - *Product Response*: Route-linked, tag-structured **Passenger Feedback Portal** (`crowding`, `delay`, `missed_transfer`, `info_accuracy`, `cleanliness`, `ac_ventilation`, `accessibility`) with live pain-point aggregation.

---

## 2. North-Star Metric

### **Reliable Comfort-Adjusted On-Time Journeys (%)**
> *Definition*: The share of trips/observations meeting both schedule reliability (**OTP %**: delay within `-1.0` to `+3.0` minutes) and acceptable passenger comfort (**Crowding Index < 75%**, i.e., `Low` or `Moderate`).

Why this North-Star?
- Optimizing speed alone encourages vehicle bunching and overcrowding.
- Optimizing comfort alone ignores schedule adherence.
- Combining schedule adherence (`OTP %`) with load comfort (`Crowding Index`) aligns commuter satisfaction directly with operational dispatch quality.

---

## 3. Google HEART Framework Mapping

Every metric in the HEART framework maps directly to data models and endpoints implemented in the platform:

| HEART Dimension | Goal | Signal | Metric (Implemented in Platform) | Backend Source |
| :--- | :--- | :--- | :--- | :--- |
| **Happiness** | Commuters feel confident and satisfied with trip comfort & predictability. | Rider star ratings and pain-point tags per route. | **Average Rider Rating (1-5)** & **Pain-Point Tag Share (%)** (`crowding`, `delay`, `missed_transfer`, etc.). | `GET /api/feedback`, `POST /api/feedback` |
| **Engagement** | Commuters actively compare multi-criteria options and report corridor issues. | Route comparison queries and feedback submissions. | **Recommendation Queries**, **Feedback Submission Volume**, and **Telemetry Event Count**. | `GET /api/recommendations`, `POST /api/telemetry` |
| **Adoption** | Commuters and analysts use live crowding & delay metrics across bus and metro modes. | Coverage across all routes/stops and both transit modes (`bus`, `metro`). | **Active Monitored Routes & Stops**, **Mode-Level KPI Coverage** (`bus` vs `metro`). | `GET /api/routes`, `GET /api/stops`, `GET /api/kpis` |
| **Retention** | Riders trust ETA accuracy and return for daily commute planning. | Consistent schedule adherence and low headway variance. | **On-Time Performance (OTP %)** (`-1.0 <= delay <= 3.0 min`) & **Headway Irregularity (min)**. | `GET /api/kpis` (`kpi_service.py`) |
| **Task Success** | Commuters quickly find the optimal route matching their time vs. crowding preference. | Successful itinerary discovery with transparent ETA & crowding trade-offs. | **Delay-Adjusted ETA Accuracy**, **Transfer Comparison Coverage**, and **Crowding Label Clarity** (`Low`/`Moderate`/`High`/`Severe`). | `GET /api/recommendations` (`recommender_service.py`) |

---

## 4. Exact Implemented Metric Definitions & Thresholds

These formulas match `backend/services/kpi_service.py` and `backend/services/recommender_service.py` one-to-one:

1. **Schedule Delay (`delay_min`)**:
   $$\text{delay\_min} = \text{actual\_arrival\_offset\_min} - \text{scheduled\_arrival\_offset\_min}$$
   (Or stored directly as observed `delay_min` in stop telemetry.)

2. **On-Time Performance (`otp_pct`)**:
   $$\text{OTP \%} = \frac{\text{Count}(-1.0 \le \text{delay\_min} \le 3.0)}{N} \times 100$$
   - Early arrivals more than `1.0` minute ahead of schedule and late arrivals more than `3.0` minutes behind schedule count as off-schedule.

3. **Mean Delay (`mean_delay_min`)**:
   $$\text{Mean Delay} = \frac{1}{N} \sum_{i=1}^{N} \text{delay\_min}_i$$

4. **Headway Irregularity (`headway_irregularity_min`)**:
   $$\text{Headway Irregularity} = \frac{1}{N} \sum_{i=1}^{N} \left|\text{actual\_headway\_min}_i - \text{scheduled\_headway\_min}_i\right|$$
   Measures bus/train bunching and uneven spacing directly in minutes.

5. **Crowding Index (`crowding_index`) & Threshold Labels**:
   $$\text{Crowding Index (\%)} = \min\left(150.0,\ \frac{\text{passenger\_load}}{\text{vehicle\_capacity}} \times 100\right)$$
   - `Low`: `< 45.0%` (ample seating available)
   - `Moderate`: `45.0%` to `< 75.0%` (standing room, comfortable)
   - `High`: `75.0%` to `< 95.0%` (crowded, limited standing space)
   - `Severe`: `>= 95.0%` (crush capacity / potential denied boarding)

6. **Route Recommender Scoring**:
   - **Delay-Adjusted Travel Time**:
     $$\text{ETA}_{\text{total}} = \sum_{\text{seg}} (\text{scheduled\_min}_{\text{seg}} + \max(0, \text{route\_mean\_delay}_{\text{seg}})) + \text{transfer\_wait\_min}$$
   - **`fastest`**: Sorted by `(total_eta_min, avg_crowding_index, transfers)`.
   - **`least_crowded`**: Sorted by `(max_crowding_index, avg_crowding_index, total_eta_min)`.
   - **`balanced`**: Composite score combining normalized ETA, normalized crowding, and `(100 - otp_pct)` reliability penalty.

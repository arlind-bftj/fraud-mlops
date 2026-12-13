# Speaker Notes — Final Presentation (7 min 15 s)

Target pacing: 7 minutes 15 seconds (~745 spoken words at 105 words per minute, ~3 minutes left for questions).
Speakers: Némo (Slides 1–2), Arlind (Slides 3–4), Sherazade (Slides 5–6), Nicolas (Slides 7–8).

---

## Slide 1 — Keeping a Fraud Detector Accurate Over Time
**Speaker:** Némo | **Duration:** 0:35 | **Cumulative:** 0:35

Hello everyone, I am Némo, and I am presenting with Arlind, Sherazade, and Nicolas.
Every day, a bank sees thousands of payments, but analysts can only check 100 suspicious cases.
Our main metric is Recall at 100: the share of real frauds caught inside those 100 daily alerts.
We ask one simple question: can we retrain only when needed and still catch the same frauds?

---

## Slide 2 — Why a 7-Day Label Delay Changes Everything
**Speaker:** Némo | **Duration:** 0:55 | **Cumulative:** 1:30

On any day t, our model gives every card payment a risk score right away and sends 100 alerts.
However, real fraud confirmations arrive 7 days later, so today the latest confirmed day is t minus 7.
If we trained on the 7 waiting days, we would use future fraud results by mistake.
So each new model trains on 28 confirmed days and tests on 7 newer days, and Arlind will now explain how it adapts.

---

## Slide 3 — Two Ways to Adapt: Update History vs. Retrain the Model
**Speaker:** Arlind | **Duration:** 1:05 | **Cumulative:** 2:35

Thanks Némo. Each time day t minus 7 is confirmed, our system adapts in two ways.
First, all three strategies update client and shop card-reader counters every day.
Suppose a shop card reader is hacked: 7 days later its fraud counter jumps, so even the fixed model catches future frauds there without retraining.
Second, retraining builds a new model on 28 days: never for Fixed, every 7 days for Weekly, or after a 5-point drop for Alert.
We replace the model only if it beats or matches the active one, then wait 7 confirmed days so the alert does not fire again on old predictions.

---

## Slide 4 — From Baseline Model to Cloud Run API
**Speaker:** Arlind | **Duration:** 0:55 | **Cumulative:** 3:30

Before testing adaptation, we built and deployed our starting model in two steps.
In Iteration 1, we ran 24 repeatable baseline tests tracked with DVC, and locked our model with a unique digital ID.
Look at the bar chart: adding card-reader history caught 487 extra frauds and lifted Recall at 100 from 35 to almost 75 percent.
In Iteration 2, we deployed that model on Cloud Run via Docker and GitHub Actions.
Across 1,000 live calls, 95 percent answered under 260 milliseconds with one timeout, and Sherazade will now show our final rules.

---

## Slide 5 — Strict Rules Before Opening the 10 Final Weeks
**Speaker:** Sherazade | **Duration:** 0:50 | **Cumulative:** 4:20

Thanks Arlind. Before opening the 10 unseen weeks, we froze all code and rules in GitHub under final-replay-v1.
Locking everything upfront stops us from tuning rules after seeing the final test scores.
Our alert limit of about 71 percent sits 5 points below the 76 percent score measured on the June validation week (5–11 June).
All three strategies replay the exact same 670,000 payments, and a second teammate ran a fresh copy and got identical numbers.

---

## Slide 6 — Stable 10 Weeks: Alert Matches Weekly (0 Retrains)
**Speaker:** Sherazade | **Duration:** 0:55 | **Cumulative:** 5:15

Here is what happened across those 10 unseen weeks from July to September.
Look at the zoomed chart: all three lines stay between 72 and 78 percent and never hit the red dashed alert limit at about 71 percent.
Weekly retraining reached almost 75 percent, while Fixed and Alert reached 74.8 percent, which is 99.8 percent of the Weekly score.
Weekly trained 10 models in nearly 6 minutes while Alert ran zero retrains, and Nicolas will explain why.

---

## Slide 7 — Why Weekly Retraining Added Only 11 Frauds
**Speaker:** Nicolas | **Duration:** 1:00 | **Cumulative:** 6:15

Thanks Sherazade. Out of almost 6,000 frauds, weekly retraining added only 11 frauds, under 0.2 points of recall, giving three key lessons.
First, daily card-reader updates at t minus 7 already handle routine fraud shifts without retraining.
Second, our 7-day check rejected 6 of 10 weekly models because 28-day windows add random noise when habits are steady.
Without that check, weekly retraining would have deployed 6 worse models.
Third, zero triggers proves no false alarms in calm weeks, not fast reaction to a new attack.

---

## Slide 8 — All Targets Passed — Next Step: Test a Sudden Change
**Speaker:** Nicolas | **Duration:** 1:00 | **Cumulative:** 7:15

To wrap up, we passed all three SMART goals, even after making our targets stricter after the November seminar.
Our baseline is repeatable, our Cloud Run API answers fast with 0.1 percent errors, and Alert keeps 99.8 percent of Weekly with zero retrains.
Still, these 10 simulated weeks had no sudden change in fraud, so our alert never had to fire.
Our next step is to inject a sudden new fraud pattern to test how fast the alert reacts.
Thank you, we are ready for your questions.

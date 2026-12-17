<!--
MAINTENANCE: This guide must stay in sync with the app.
After any feature or bugfix that changes user-facing behavior,
update the relevant section in the same commit.
Last verified: 2026-03-24 at 1335 tests.
-->

# climb-agent — User Guide

> Your personal climbing training engine. No guesswork, no bro-science — just a structured, evidence-based plan that adapts to you.

---

## Table of Contents

1. [How the Plan Works](#1-how-the-plan-works)
2. [The Macrocycle: What to Expect in Each Phase](#2-the-macrocycle-what-to-expect-in-each-phase)
3. [Your Weekly Routine](#3-your-weekly-routine)
4. [The Guided Session](#4-the-guided-session)
5. [Giving Feedback](#5-giving-feedback)
6. [Test Sessions](#6-test-sessions)
7. [Regenerating Your Plan](#7-regenerating-your-plan)
8. [Modifying a Session](#8-modifying-a-session)
9. [Adding Extra Sessions (Quick-Add & Supplementary)](#9-adding-extra-sessions)
10. [Replanning Your Week](#10-replanning-your-week)
11. [Free Sessions](#11-free-sessions)
12. [Confirming Next Week's Availability](#12-confirming-next-weeks-availability)
13. [Locations & Equipment](#13-locations--equipment)
14. [Outdoor Sessions](#14-outdoor-sessions)
15. [Weekly Report](#15-weekly-report)
16. [Tabata Timer](#16-tabata-timer)
16b. [The Coach (AI Chat)](#16b-the-coach-ai-chat)
17. [Don't Overtrain — Trust the Process](#17-dont-overtrain--trust-the-process)
18. [Backup & Recovery](#18-backup--recovery)
18b. [Subscription & Free Trial](#18b-subscription--free-trial)
19. [Need Help?](#19-need-help)

---

## 1. How the Plan Works

climb-agent builds your training plan through a pipeline:

**Assessment → Goal → Macrocycle → Weekly Plan → Session → Exercises**

1. **Assessment**: During onboarding, you provide your climbing experience, grades, test results, and self-reported weaknesses. This generates a 5-axis profile (finger strength, pulling strength, power endurance, technique, endurance) scored 0–100.

   Only your **redpoint** grade is required — onsight and your secondary weakness are optional, and leaving them blank costs you nothing (the engine uses a neutral value). What you *do* need is at least one place with a climbing wall or board and at least one slot you can actually train in; without those there is no climbing to schedule, and the wizard will say so rather than letting you through.

   Your answers are saved on this device as you go, so closing the app mid-wizard doesn't lose them. From the final summary you can jump back to any step and return with one tap.

2. **Goal**: You set a target grade (Fontainebleau) and a deadline. The engine calculates how many weeks you have and what needs to improve.

3. **Macrocycle**: A periodized plan (typically 10–13 weeks, minimum 9) is generated, divided into phases. Each phase has a specific physiological purpose. The plan is tailored to your weaknesses — if your finger strength is low relative to your goal, the plan allocates more time and intensity to finger training.

4. **Weekly Plan**: Each week, the planner selects sessions based on your current phase, available days, locations, and equipment. It runs several passes: primary sessions first, then complementary work, quality floors (fingers, pulling), tests when due and the key stimuli of the phase. The quality floors count what is already in the week — sessions you did, your own custom sessions and the ones you planned yourself — so a week where your fingers or pulling are already covered gets no extra dose and no "no room" warning; and after a hard or finger custom on Sunday, Monday does not open with a limit or finger session.

5. **Session Resolution**: Each session is resolved into concrete exercises with sets, reps, load, rest times, and tempo — all calculated from your current working loads and progression state.

6. **Feedback Loop**: After each session, your feedback drives the closed-loop adaptation system. Loads adjust up or down based on how the session felt. Every ~6 weeks, test sessions re-assess your profile and the plan recalibrates.

**This is fully deterministic.** Same inputs always produce the same outputs. No randomness, no AI guessing — just rules, catalogs, and your data.

---

## 2. The Macrocycle: What to Expect in Each Phase

Your macrocycle follows the Hörst 4-3-2-1 periodization model. Each phase builds on the previous one. **Trust the progression** — it's designed this way for a reason.

The **Plan** page shows your position in the cycle: completed phases get a green ✓ on the timeline, and a progress line tells you how much of the cycle is behind you. When you enter a new phase, the app celebrates the one you just completed and tells you what to expect next.

The Plan page also has a **Milestones** gallery — one-time achievements you unlock as you train: your first guided session, your first outdoor day, a new hardest grade sent, a "Perfect Week" (every planned session done, rest days included). They're all "firsts" — there are no streaks to lose and nothing ever locks back up. Unlocked ones light up; the rest stay dimmed so you can see what's ahead.

### Reading the radar

The five-axis radar at the top of the Plan page is **scored against your goal grade**, not against
some absolute maximum. The subtitle says so: *Readiness for 8a+*. A score of 100 means "you already
meet the strength benchmark that grade typically demands" — it is a finish line for *your* goal, not
a perfect score, so an axis that hits it shows **✓ At target** instead of a bare number. Two climbers
with identical strength but different goals will see different radars, and that is intended.

Tap the ⓘ next to any axis to see what it measures, what it is scored against, and — when the score
is low — what kind of training moves it.

**Technique & Tactics is your own read on yourself.** No test exists for it, so it is built from the
weakness you selected during onboarding and nothing else. It informs the coach and it is shown on the
radar, but it **never changes your plan** — a training plan should not be reshaped by a dropdown. It
used to be derived partly from the gap between your redpoint and your onsight; that gap turned out to
describe your *style* rather than your technique (a redpoint specialist runs a wide gap on purpose),
so it is now a tactical note for the coach instead of a score. Power Endurance works the same way
until you have done a repeater test: until then it sits at a neutral 50 rather than pretending.

**Goal vs Elite.** If you have entered a max hang or a weighted pull-up, a `[ Goal | Elite ]` toggle
appears above the radar. Goal is the default and is the scale everything else in the app uses. Elite
re-draws the same axes against fixed benchmarks for climbers operating around 8b–9a, so you can see
how far the top of the sport is rather than how close your own goal is. **It changes nothing but the
picture** — your plan, your weights and your progression are always computed from the Goal scale.

Only **Finger Strength** and **Pulling Strength** have an elite benchmark today; Endurance, Power
Endurance and Technique are shown greyed with an em dash, because there is no benchmark for them we
would stand behind. A greyed axis means "we have no ruler", never "you score zero".

The same radar and the same toggle appear on the public **/assessment** page, where anyone can get a
profile without an account — nothing entered there is stored.

### Base / Endurance (4–6 weeks)

**What you'll do**: ARC (Aerobic Restoration and Capillarity) training, easy sustained climbing, repeaters, technique drills, general conditioning.

**What it feels like**: Easy. You'll think "this is too easy, I should be projecting." That's normal. This phase builds the aerobic base that everything else depends on. Capillary growth in your forearms takes a minimum of 6 weeks of sustained low-intensity work.

**Don't**: Push hard, add extra bouldering at your limit, or skip sessions because they feel easy.

### Strength & Power (2–3 weeks)

**What you'll do**: Max hangs, weighted pull-ups, limit bouldering, campus work (if qualified), power exercises.

**What it feels like**: Hard. Low reps, long rests, high intensity. Sessions are shorter but more demanding neurally. You should feel strong on the wall but not pumped.

**Don't**: Add volume. Long rest periods are not wasted time — your nervous system needs them.

### Power Endurance (2–3 weeks)

**What you'll do**: 4×4 intervals, linked boulders, route intervals, PE circuits. The pump is back. Every week holds **two power-endurance sessions** and **one short limit session** — limit boulders one week, power / contact the next — so the strength of the previous phase does not fade. With a low hard-day cap the plan keeps within it and tells you what did not fit. The boulder circuit evening is aerobic volume (ARC, pyramids, 1-on-1-off at -3/-4 from your flash grade, no falling): it does not count as one of the two. The gym power-endurance session holds **one** interval drill: route intervals where your gym has routes, otherwise one boulder drill (4×4, linked boulders…) — once you have tested, the same one for the whole phase. In every set keep one technique rule under pump — silent feet, or no readjusting a hand once it is on the hold. The light finger repeaters after it stay light (never the 7/3).

**What it feels like**: The hardest phase. High intensity AND high volume. You'll feel tired. That's the point — this phase teaches your body to perform while fatigued.

**Don't**: Skip rest days. Recovery between sessions is critical in this phase.

### Performance (2 weeks)

**What you'll do**: Reduced volume, maintained intensity. Projecting, route practice, quality climbing. Each gym projecting session starts with 2-3 practice falls after the warm-up, before the first burn, so you commit to the attempts instead of taking. Once you have tested your fingers, the limit session also keeps a short max-hang dose — 3 hangs of 7 seconds at your phase working load, right after the finger ramp-up and before the limit problems — so the finger strength of the earlier phases does not fade (the same dose sits in the limit session of Power Endurance). Without a hangboard at the gym it is left out.

**What it feels like**: You're tapering. Volume drops 40–60%, but intensity stays high. Your body is consolidating all the gains from previous phases. This is where you send.

**Don't**: Panic about the reduced volume. Less is more in this phase.

### Deload (1 week)

**What you'll do**: The same climbing days as a normal week, at half the volume. One **technique** session (the drills at half the sets), one short **finger session** if you have a tested max hang — three 7-second max hangs at your working load minus 10 %, with at least 3 seconds left in reserve on every hang, then easy climbing — and easy climbing on the other days. No power-endurance intervals, no tests, no sets to failure, no weighted pull-ups.

**What it feels like**: An easy week that keeps you sharp. A full week of complete rest costs strength; a small dose of each key stimulus keeps it while you recover.

**Don't**: "Just do a quick session" at full intensity, or add max work on top. The finger session is the only one: it sits on the first day at least 48 hours after your last hard finger day, and never in the last three days of the week (the next cycle may open with a test). Its feedback does not change your working load: the next cycle starts from the load you had built.

The lunch strength sessions keep their lifts in a deload week, with one set fewer already in the plan (squat 4 sets, Romanian deadlift 3, single-leg 2, dumbbell bench press 4, fly, triceps and curl 3, and the push-up block 2 when the gym has no rings — with rings, the ring push-up follows its ladder, which drops a set as well) — stop every set at RIR 3.

**A reduced week inside the cycle (only when you need it).** There is no scheduled easy week in the middle of the cycle. If you rate two sessions *very hard* within 7 days, or you have an active pain report, the app suggests one reduced week from the next Monday — a card on **Today** and on the current **This Week**: same climbing days, half the sets, one finger exposure at your working load minus 10 %, no intervals and no tests — and you can also ask the coach for one. The card has no button that changes the plan; ✕ hides it for that week. It is only a suggestion: your plan does not change unless you decide it. It is not suggested in the five weeks after a trip taper, nor right before or during the deload.

---

## 3. Your Weekly Routine

Every week runs **Monday to Sunday**. The planner assigns sessions to the days you're available, respecting your locations and equipment.

**The Today page** shows what's planned for today. **The Week page** shows the full 7-day grid with all sessions. You can navigate to other weeks with the **Previous / Next** buttons.

Tapping **Week** in the bottom bar while you are already on the Week page jumps without scrolling: the first tap takes you back to the top, the next one to today's card, and so on. If you are looking at another week, the tap from the top brings you back to the current week, on today.

**Inside a day, the sessions are rows** separated by a thin line (not a box inside the box), so long names wrap less on a phone. Each row keeps everything it had: the pencil (session menu), the arrow that opens the exercise list, **Start / Done / Skip**, the badges and your feedback. On today's card the next session still to do has a soft highlight; the others are plain. Slots always read the same way: **Morning**, **Lunch**, **Afternoon**, **Evening**.

**On the Week page, the days before today are folded** to one line — day, status (**Done**, **Skipped**, **1/2 done**, **Not logged**, **Rest**) and what you did, with the measured minutes (e.g. *Tue 8 Dec · Done · Strength Long 62 min*). Tap the line to open the full day with all its actions; the **⌃** in its header folds it back. Picking a past day in the grid at the top opens it too. Today and the days ahead are always open. A ⚠ with a number on a folded line means its sessions carry alerts. The badge in an open day's header follows its sessions: **Completed** once every session is done (or done and skipped), **Skipped** in grey when all were skipped, **Planned** while something is still to do.

**What's tomorrow.** Once every session of today is done or skipped — or on a rest day — Today shows a small **Tomorrow** card right under the day: tomorrow's sessions with slot, place and about how long, a **Key** badge on a key session, and how many alerts the day carries (or *Rest day*). Tap it to open the Week page on that day. On Sunday it reads Monday from next week's plan; if that plan can't be loaded fresh (offline, for example), the card is simply not shown rather than showing an old copy. A rest day after the week's last session reads *Rest day today*; *No sessions planned this week* appears only when the week has no session at all.

Past weeks are **locked**: they stay exactly as you trained them and are never regenerated. If you navigate back to a week you never opened (so it has no saved plan), the app shows "This week is in the past" rather than inventing a plan after the fact. When your macrocycle has ended, Today shows "Your training plan has ended" with a prompt to **Plan your next cycle**.

At the top of **Today** you'll see a **Today's focus** banner — a short coaching cue for one of the day's sessions (e.g., "Squeeze every rep with maximal intent"). It's there to read before you start training; once all of the day's sessions are done or skipped, the banner disappears.

At the bottom of **Today**, below the daily quote, a small **"Did you know?"** card surfaces one app feature per day — things like the weekly availability override, the Session Builder, or the Coach's personal notes. Tap the link to jump straight to the feature, or the ✕ to dismiss it for the day.

Your daily workflow:

1. Open the app → **Today** shows your session(s)
2. Tap a session to see the full exercise list with loads
3. Start the **Guided Session** for step-by-step coaching, or train independently
4. When done, tap **Done** and give feedback
5. If you can't train, tap **Skip** — the system adapts

**Done** and **Skip** are always reversible — tap **Undo completion** (to reverse Done) or **Undo skip** (to reverse Skip) — don't worry about misclicks. Undoing a skip brings back the exact session you skipped, your own custom sessions included, and the usual recovery rules still apply to it. A skipped card keeps showing the session you skipped — its name, place and exercises — marked **Skipped**.

**Opening the app on a slow or missing connection.** Today shows the plan saved on your phone straight away, then refreshes it:

- On **Monday**, before the new week has loaded, you see a loading placeholder instead of last week's sessions. Offline, Today says that only last week's plan is saved. It never claims "No sessions planned this week" just because the new week hasn't arrived yet.
- If a refresh fails while your plan is on screen, a single line says **Saved plan · updated HH:MM · Retry**. The plan stays visible.
- While the app is still checking your subscription, **Done**, **Skip** and **Add** show "Checking your subscription…" instead of sending you to the subscription page.

**Picking up a session you started.** If you left a guided session halfway, the session's button reads **Resume · 3/8** (exercises done out of the total) and opens where you stopped. To throw that progress away, use **Discard saved progress** in the session menu; you get a few seconds to **Undo**. A separate resume banner appears only for a saved session that no card on the page can resume, for example one from another day.

Dismissing **Plan your week** keeps it hidden until the next week, even if you close the app. A dismissed "Did you know?" tip and milestone toasts do not come back when you return to Today.

**The week's load.** The bar on **Today** and on **This Week** reads *6/11 sessions · Load 191 / 535*: the load you have done so far against the load the week plans. It is the same number as **Total Load** in the Weekly Report — what you actually did in each session (exercises you skipped inside a session don't count), plus your other activities, every crag day you logged that week and your finished free sessions. Right after you mark a session done it moves at once; the exact figure is confirmed the next time the week loads.

The **"Your feedback adapts your training"** note appears after your first completed session and goes away by itself once you have rated three sessions — it follows your account, so it does not come back on a new phone or after clearing the browser. The ✕ still hides it at once on that device.

### Same main exercise for the whole phase (once you have tested)

Once you have done a strength test (max hang or weighted pull-up), the main exercises stay **fixed for the whole phase**, so you can see your progress week on week. This stays on when your test gets older than 90 days: nothing switches off when a test expires.

- **Finger strength** — max hangs on the 20 mm edge (half crimp) if your tested level is high enough, otherwise a submaximal variant. In Power Endurance the finger session becomes a short maintenance dose (3 sets).
- **Weighted pull-ups** — in the first **two** pulling-strength sessions of the week during Strength & Power (one in the other phases). The other sessions, and the pulling block after a limit or power day, use pull-up variations without added weight.
- **Limit bouldering** on the wall and on the board also stays the same for the phase, and so does the campus exercise during Strength & Power. If your finger test is below the strength threshold (or you have not tested your fingers), you get the gentler campus drills and wall limit bouldering instead of the hardest board and campus variants.
- **Core** in the climbing and strength sessions rotates through **three** exercises per phase, each from a different family (for example a front lever, a hanging leg raise and a carry — never two levels of the same movement), so it changes from one session to the next but stays recognisable; a session you do every other week cycles through all three too. **Shoulder accessories** alternate between two exercises (A one week, B the next). If your tested level is high, the easiest core exercises (plank, dead bug, plank shoulder taps) are left out when there is an alternative. The climbing sessions end with core and shoulder prehab only — **no push-ups**: the push work is in the **Upper Push + Arms** lunch (bench, push-ups at your level) and in the home **Upper Body** session.
- **Lunch lifts** — in the strength lunches the main lifts (bench, squat, Romanian deadlift, overhead press, lateral raise, the push lunch's dumbbell curl) never change, so their load keeps progressing; the triceps exercise, the arms lunch's curl and the legs lunch's single-leg exercise change with the training phase and stay the same all phase long (described under *Supplementary Training*); without a test the app picks among the same exercises.
- **Everything else that is picked freely** (warm-up activation, prehab, cool-down stretches, free accessories) avoids what you did in the last three weeks — and only what you **actually did** counts: in a session you logged, an exercise you skipped (or saved with 0 sets) does not count as done, so it can come back sooner; a session marked done without logging its exercises counts as prescribed.

To protect you from stacking fatigue, the heavy version steps down for that day if you did weighted pull-ups in the last 48 hours or have a limit/strength day tomorrow (a pulling session that steps down does not use up one of the two weekly heavy slots). If you did max hangs (or a finger test) in the last 72 hours, the finger block switches to sub-maximal hangs (long, light hangs with no max effort). It never gives you another max hang. Without a recent test nothing changes: exercises keep rotating as before.


### Climbing in the evening, extras at lunch (complementary slots)

If you train twice on some days — say climbing in the evening and a short gym session at lunch — you can mark a time slot as **complementary** and give it a time limit (for example 55 minutes for a lunch break — the lunch sessions last about 55 minutes, so a shorter limit gets none of them). The planner then keeps the climbing sessions of your phase on your other slots and fills each complementary slot itself with a short session from a rotation you choose: **legs**, **HIIT**, **easy cardio (Zone 2)** and **push + arms** (chest, triceps, biceps) — plus a fifth family you can add if you want it, **arms, shoulders + handstand**. Sessions longer than the slot's limit are never put there.

Which extra goes on which day is decided **every week from your actual climbing days**, not fixed in advance:

- HIIT never in the 24 hours before a max / limit / test session (a lunch HIIT the day before an evening session is fine), nor on a day climbing outdoors or in the 24 hours before it — and at most one HIIT a week (it does not count as one of your hard days). In a deload week HIIT becomes easy cardio.
- Biceps work (push + arms, and arms, shoulders + handstand) not in the 24 hours before a heavy pulling session.
- Legs not in the 48 hours before a limit session, an outdoor day or a trip departure (also when the trip starts early next week).
- No HIIT and no legs in the last days before a trip.
- Easy cardio can go anywhere.

Your own sessions count: a custom session you put on a lunch, a session you moved, an outdoor day you planned — the planner works around them and never refills a lunch you filled or emptied yourself. When you change the plan by hand (move a session next to the HIIT, for example) nothing is changed for you: the week just shows the new alert.

These are preferences, never locks: if a week cannot satisfy all of them, the planner picks the least bad option and **tells you** which rule it had to bend; if a slot cannot be filled (for example the gym lacks the equipment), or one of the rotation's sessions has no slot left this week, it says so instead of leaving it out without a word. Complementary sessions do not change how many climbing days you get.

**Setting it up (Settings → Availability → Edit).** Under the availability grid, the **Slot structure** card lists every slot you ticked. For each one pick **Any** (the default — the slot works as it always did), **Primary** (climbing sessions of your phase) or **Complementary**, and optionally a **Max minutes** limit (10–240; leave it empty for no limit). A complementary slot can also be pinned to one family (**Auto (rotation)** by default). As soon as one slot is complementary, the **Complementary rotation** list appears: add, remove and reorder legs, HIIT, Zone 2 and push + arms (all four by default; an empty rotation leaves the complementary slots free). **Arms, shoulders + handstand** is not in the default four: tap **+ Arms, shoulders + handstand** to add it — with five complementary slots and all five families, every lunch of the week gets a different one. The order of the list is the order of your complementary slots through the week (the first family on the first slot, and so on) whenever the rules above allow it; when a rule is in the way the planner swaps families around and tells you. Complementary slots don't count toward "Training days per week" or "Sessions per week" — they have their own budget, one session each. Before you save, the editor tells you which of your own sessions (customs, quick-adds, moved or edited sessions) planned from today on will be kept; after **Save & regenerate plan** a short note confirms what was kept. The weeks ahead follow the new structure; done and past sessions never change. If you never touch these settings, your plan is exactly what it was.

On **This Week**, a complementary session carries its family (for example "HIIT (treadmill)"); the rules it had to bend and the complementary slots left free are listed in the week's **alerts** card.

### Key sessions

Each phase has a few **key stimuli** that matter more than everything else — the sessions that make the phase work:

| Phase | Key sessions each week |
|---|---|
| Strength & Power | Finger max (a heavy hang session: home finger strength *or* the long strength session) · Limit (limit boulders / board / campus) · Max pulling (weighted pull-ups) |
| Power Endurance | Power-endurance intervals (two a week) · Finger maintenance · Limit (the plan puts one every week; the card asks for one at least every 12 days) |
| Performance | Project |
| Every phase | Technique (feet and body positioning near your limit) |
| Strength & Power, Power Endurance, Performance | Try-hard (falls practice / full commitment — it rides on the limit session, on the project session in Performance) |

On **This Week** the grid shows a ★ on the days that hold a key session. The star follows the session: when a skipped key is moved to another day, or another session of the week still delivers its stimulus, the old day shows nothing and the star sits on the new one. An empty red ★ appears only when the stimulus is really lost this week. Each session card carries a badge: **Key · Finger max**, **Key ✓** once done, **Supporting** / **Optional** for the other sessions of the same stimulus (Optional in a re-entry week, when you have had fewer than two limit or finger sessions in the last three weeks), and **Key lost · …** only on a lost key.

The **Key sessions this week** card lists every key stimulus with its status. A key session counts when it is done **at the dose of the phase**: a weighted pull-up or max hang well below your tested max shows as *only a partial dose* — it still helps, but the stimulus is not ticked. Outdoor days count too (a route near your redpoint is a finger-hard day and a try-hard day), and a free boulder session with at least two problems at your limit target (or marked *It was a limit session*) counts as limit and try-hard. An outdoor day ticks the technique key **only when you log its technique number**: your foot slips per go on the project, or your foot readjustments on one sample pitch (with the route or pitch, if you want). The number is what counts, not whether it is good — without it the app cannot tell whether you worked on your feet and positioning, and the day does not tick technique. Write it in the **Technique (counts for the key)** box of the outdoor log (see *Logging* in §14), or tell the coach; once it is logged the card reads, for example, *Technique — done outdoors: 2 foot slips per go (Isatis L1)*. Otherwise technique counts for the technique session or at least two feet / positioning drills (pacing, breathing and route-reading drills do not count). The try-hard counts when a session holds a **fall-practice block** — the limit session being on the plan is not enough; the card tells you which session to add it to. **Gym projecting** always opens with 2-3 practice falls right after the warm-up, so a projecting session ticks the try-hard of the performance phase; if you remove the falls from it, it no longer does. Falls need rope routes: at a gym without them the fall block is not replaced by something else — the session shows it as missing. In Power Endurance the limit stimulus can be proposed even though the phase's own plan has no limit session. An exercise of a plan session that you closed with **Done** in the guided session counts even when the timer counted no set (a single lead route with a rule, the practice falls at the wall, a walk stopped while the timer ran), and so does one ticked in the feedback form; in a custom or generated session (one of **My Sessions**, or one the coach built) **Done** in the guided session records the prescribed sets, and in the My Sessions player an exercise counts when it runs to its last set. An exercise with every set counted counts even if you closed it with **Skip** (see *What counts as done* in §4).

**The plan places the key sessions itself.** When the week is built, a key stimulus that would otherwise be missing — the lead try-hard session (falls + two committed routes) where your gym has rope routes, a limit session in Power Endurance, the second power-endurance session, technique, the project — is put on a day you train, in place of a **volume** session (aerobic or route endurance first, the duplicated one before the others, then conditioning work). Never in place of prehab or recovery, a test, a lunch extra, or another key session, and never against the recovery rules (hard-day cap, finger and hard-day gaps, the three days before a test, the days before a trip). If there is no safe place, the week says so in the *No room for …* card instead of staying quiet. Deload weeks are not touched; an athlete whose plan has no rope sessions (boulder only) is never handed a lead session.

**A key session you lose is put back by itself.** When you skip or remove a key session (or replace its day, move it, add a crag day on it, change gym), the app looks for a safe day this week with the same checks as the *Re-schedule* proposal below and puts the session there straight away. It never goes back to the day you skipped or removed it from, nor to the slot you moved it out of: that slot stays free for whatever you want to put there. If no slot is free, it can take the place of a session that is not key this week — never a session you added, moved or edited, never a done or skipped one, never a max test the plan scheduled itself (see *Test Sessions*), and never if that would leave another key stimulus short. A note tells you where it went (and what it replaced), with **Undo**: Undo removes it and puts back exactly what was there, and the app does not move that key again by itself that week (the card still offers the re-schedule if you change your mind). Undo works until you start or edit the session, and never on a past day.

When a key session is missed, the card tells you what to do:

- **Add the drill** — technique only. Technique counts with two feet / positioning drills, and drills done in different sessions of the week add up. The limit, power, circuit, power-endurance and route-endurance evenings each open with one feet drill with a measurable target (for example: no foot readjusted on the last three problems), right after the warm-up — two of them in a week cover the technique key; limit and power evenings also get a short finger ramp-up on the hangboard before the hard climbing, where the gym has one. When you are one drill short (say a session listed two and you did one), the card says so — *1 of 2 drills done on Mon, Hard Target still to do* — and offers to add just that drill to a climbing session you already have this week, right after its warm-up. Tap **Add the drill**: the rest of that session stays as it is, and the row turns to *Hard Target added to Tue 10 Nov's session*. You can remove the drill from the session like any exercise you added. If no planned session suits the drill, the card offers the whole technique session instead.
- **Re-schedule** — the app found a safe day this week (finger recovery gap, hard-day cap, upcoming tests, next week's key sessions and the heavy-pulling rules — no weighted pull-ups the day before a limit or long strength session, at most two heavy pulling sessions in 7 days — all checked). Tap **Add to my week** — or **Swap sessions** when the catch-up takes the place of a session already on that slot: the card then reads *Swap Boulder circuit gym for Technique focus gym — tonight*. When the card shows more than one proposal, each was checked with the earlier ones already in your week, so they never take the same slot. A proposal never needs another session to change: a day where the catch-up would sit inside the recovery gap of another finger session (even an easy finger maintenance) or push the week over its hard-day cap is not proposed.
- **Next key session on …** — catching up would sit too close to next week's key session: skip the catch-up, the plan already has the next one.
- **No catch-up** — you logged a very hard session in the last 3 days: recovery comes first.
- **Let it go** — no safe day left this week. A stimulus missed in a past week is gone, not a debt.

At most one finger catch-up is proposed per week. On **Today** the card appears only when something is owed. You can hide a row for the week with ✕.

**Adding a custom session** (from This Week, Today, the Coach or the body-part picker) first checks the key sessions: only if it would take a key session's place do you get a warning with **Add anyway** / **Pick another day**. Recovery alerts — landing within 72 hours of a max test, or finger-hard work inside the recovery gap of another finger-hard day (a key session you already did included) — never stop you: the session is added and the alert shows right after, in a short note and on the session card. Adding it never changes the key session or any other session of the week. Light finger endurance hangs done after power-endurance intervals (4×4, linked boulders, route intervals) do not make a custom a finger session, exactly like the app's own Power Endurance session; on their own, or next to max hangs, 7/3 repeaters or limit boulders, they still do.

**Moving a session** offers only empty slots: a slot that holds a session you already did or skipped is not free (past sessions never change). If a move is refused, a short note says why and the week stays on screen.

**Coach.** When you ask the coach for a session close to a finger key session — one you already did, one still to come, or one later the same day — (or within 72 hours of a max test), it leaves out the finger-hard exercises (and heavy pulls before a pull-up test) and tells you why on the session card. The coach's answers also know which sessions are key this week.

**Coach and recovery days.** The coach now reads the same recovery rules the plan uses for the day you ask a session for. On a day that sits next to a finger-hard day (a limit session, max hangs, a hard outdoor day, a max test) it leaves out max hangs, limit boulders and campus; on a day when heavy pulling is off (the evening before a limit or long strength session, or a week that already holds two heavy pulling sessions) it leaves out front-lever work, max-effort pulls such as the assisted one-arm pull-up, and any weighted pull-up that would land at 85% of your max or more — moderate pulling stays. A pain flag you reported (score 2 or 3) works the same way for as long as it lasts: finger pain keeps max hangs, campus and limit boulders out of any session the coach builds, pulling pain keeps heavy pulling out. Once you have a tested max, a single session never stacks more than two finger-hard or campus exercises (one when you say you are low on energy). What was left out, and why, is listed with the session, and the effort cue on the card says which work stays submaximal. It also prefers exercises you have not done in the last three weeks over the ones you keep repeating (it no longer simply hides everything recent), and it knows your tested maxima, today's anchored loads, any pain flag, your key sessions and your recent limit sessions — so its chat answers quote the same numbers the plan uses.
---

## 4. The Guided Session

The guided session is your in-gym companion. It walks you through every exercise step by step.

**How it works:**

- Each exercise is displayed one at a time with its full prescription: sets, reps, load, rest, grip type, tempo
- **Skip** and **Done** stay pinned to the bottom of the screen, so you never have to scroll down to close an exercise. The line above them tells you where Done takes you: **Next · Overhead Press**, or **Last one · then the summary** on the last exercise left. The rating, the load field and the notes are still in the card above: scroll to them when you want to fill them in, then tap Done
- **Target / Note** (A336): when the exercise carries a note written for *this* session — the measurable target of a technique or try-hard block in a custom session (e.g. *6 problems one grade above your flash, at most 3 attempts*), or a note the coach pinned on a planned session — it sits right under the prescription in a box of its own, first line in bold: **Target** on technique and try-hard drills, **Note** on everything else. The catalog's general explanation of the exercise stays in **How to**. Under the exercise name you read its kind in words (*Warm-up · general*, *Technique*, *Main strength*), not the internal code. The saved custom session player shows the same box.
- **Target result** (A337): only under a **Target** box (technique and try-hard drills; never under a **Note**, B423), right under that box you can record how it went as *X of N* — **Sent** with − / +, and **of**, pre-filled from the prescription (1×6 → 6) and editable. Tap + after each problem or set it at the end; it is optional: nothing is saved if you leave *Sent* empty (**Clear** empties it) or skip the exercise before doing any set. An exercise you stop part way keeps it: a failed or partial attempt is worth recording too. If you change *of* to a number below *Sent*, your count stays as it is and a line asks you to fix one of the two: until then it is not saved. The same row is in the feedback dialog and on the summary of the saved custom session player, and a finished session shows *Target 4/6* on the exercise (each row its own, when the same exercise appears twice). It is a record for you and the coach: it never changes your plan, your loads or your key sessions.
- **How to** opens on each new exercise with the cues, the generic notes and, when there is one, a video link. Core exercises that also appear in the Core Circuit (hollow body, dead bug, side plank, Copenhagen, L-sit, front lever tuck, tuck dragon flag, Nordic curl…) show the same illustration as the circuit, and the cooldown stretches (forearm stretch, forward fold, spinal twist, deep squat, chest stretch, couch stretch, frog…) show the one from Stretching & Mobility. Strength and prehab moves whose name doesn't tell you the position (one-leg front lever, wall slide, wall handstand, archer pull-up, lock-off, toes to bar, wrist curls, forearm rotation with a hammer, bear crawl, Turkish get-up, pistol squat, elevated pike push-up, V-sit, ring fallout, the pocket ramp-ups on the hangboard) have their own illustration. Technique drills whose position words can't teach (twist-lock and drop knee, flagging, turning the hip in, hard target, glued feet, the small-foot press, the kneebar rest, fall practice…) show a drawing of the position, two pictures when the drill has two positions; several mark the point of the drill in amber (the line of sight, a ring, a magnified detail of the foot or the hand). A few exercises have no picture on purpose, because the old one showed a different position and no picture misleads less than a wrong one (bird dog, plank hip dips, face pull, pigeon). Your saved custom sessions show it too, with the left-side picture on the left side's turn.
- **Timers** count down rest periods, hang times, and work intervals automatically — also the rest between attempts of a single set (for example 7 attempts 3 minutes apart): tap **Done rep** after each attempt, the rest counts down, then **Next rep**
- **Beeps** alert you at 3-2-1 before each work phase starts
- **Voice cues** provide encouragement and phase transitions
- **Mute**: the speaker button at the top of the guided session (and in the fullscreen timer) silences every beep and voice cue; the phone still vibrates. It stays muted on that device until you tap it again.
- **Heart-rate targets** on cardio exercises (Zone 2 runs, walks and bike, the 4x4 intervals): under the prescription you see the band in beats per minute, e.g. *♥ Work 171-180 bpm · Recovery 124-142 bpm* for a max heart rate of 190. The numbers come from the **max heart rate** you enter in **Settings → Profile** (next to weight and height, with an optional resting heart rate). The same band appears in the exercise detail sheet (tap an exercise on the session card) under **Heart rate**, so you can check it before you start. Without it the band is shown as a percentage of max heart rate, with a reminder to set it. The app never estimates it from your age: formulas like 208 − 0.7 × age can be 10 bpm or more off for a given person, so use the highest value you have actually measured with a watch or chest strap.
- **Treadmill settings** on the treadmill exercises (the Zone 2 incline walk and the 4x4 intervals): since the heart-rate band is the target and incline and speed are just the knobs, the app remembers where you set them. Under *How did it feel?* you find **Treadmill settings** — *Incline* (%), *Speed* (km/h) and, on the intervals, *Recovery* (the speed of the easy jog between them). They are optional and saved with the session. The next time the exercise comes up, a line under the heart-rate band shows them, e.g. *Last time: 6% · 10.5 km/h · recovery 7 km/h · 7 days ago*, and the fields start pre-filled with those values: change only what you ran differently, or leave them as they are to record the same settings. The same fields are in the feedback dialog when you mark the session done without the guided player, and a finished session shows *Treadmill: 6% · 10.5 km/h · recovery 7 km/h* on the exercise. These numbers are a record for you: they never change your plan or your loads.
- A **process cue** banner reminds you what to focus on today (e.g., "Place every foot so silently that no sound is audible")
- On the **Plan** page, each phase has an expandable "About this phase" section explaining *why* you're in this phase and what to expect

**When a rest runs out**: what happens depends on what comes next.

- **Timed work** (a plank, a hang, an interval): the next set starts on its own the moment the rest ends. On these the clock *is* the exercise, so tapping to restart every set would defeat the timer.
- **Rep-based work** (bouldering, a set of pull-ups): the timer stops and waits for you. It keeps counting *up* (`+2:14`) and shows a **Next set** button — the set counter does not move until you tap it. Only you know whether you're actually back on the wall, so the app never counts a set on your behalf.

One exception overrides both: a rest that ran out **while the app was in the background** always waits for your tap, whatever comes next. Nobody watched that clock, so the app will not count work you may not have done.

**Done straight after your last set.** On rep-based work you don't have to tap **Done set** before the exercise's **Done**: Done while a set is on screen counts that set, so finishing the third of three sets and tapping Done records 3 of 3 — which is what the double progression needs to see before it raises your target. (With attempts and rest between them, the set counts from its last attempt.) Done during a rest, or while a timed set is still counting down, counts only the sets already finished. **Rated easy?** When you rate a lift easy (or very easy) and the last set reached the target with every set done, the next session raises the **weight** straight away (+5 %, or +10 % for very easy) and the reps go back to the bottom of the range; rated ok, it adds one rep first. Dumbbell exercises move to the next real dumbbell (2 kg steps: 34 → 36 kg); prehab work (wrist curls, elbow eccentrics…) keeps adding reps first.

**iOS Safari note**: The timer uses a wall-clock engine specifically designed to survive Safari background suspension, and the screen is kept awake for the whole session. If you switch apps or the phone locks, the clock stays accurate — and anything that ran out while you were away waits for your tap rather than advancing the counter.

Audio cues require one initial tap to activate (iOS requirement).

**You can always**:
- Skip an exercise within the guided session
- Adjust the weight/load if the prescribed load isn't available
- Exit the guided session and mark the session manually — the feedback form pre-fills the **Session duration** with the session's own estimate (the "~N min" on its card); a fixed value per time of day is used only when the session has no estimate
- **A duration that cannot be real is not recorded.** If the player stays open for hours after you stop (phone left on the last screen overnight), the session is saved without a duration instead of a ten-hour one: anything over 5 hours is not a measure. The session card then shows the estimate, and you can type the real duration from the pencil on the feedback.

**Mistakes are reversible.** After **Done** or **Skip** on an exercise, a toast with **Undo** puts that exercise back as it was. A quick double tap counts as one. **Finish session early** asks you to confirm (**Keep going** / **Finish now**). From the summary, **Back to exercises** returns to the session, and tapping an exercise in the list reopens it; after you correct it, **Done** brings you back to the summary.

**What counts as done.** An exercise is saved as done when you close it with **Done** (or **Mark done** on the summary), and also when the timer counted **every set** — even if you then tapped **Skip**, moved on with the dots or used **Finish session early**: the summary shows it with a ✓ and *all sets counted*. Stopped partway (3 of 4 sets, then Skip), it stays *not done*, but the sets you did are saved. On a **per-side** exercise a set counts when both sides are done: right-left-right is one set, not one and a half. In a custom or generated session, **Done** on an exercise where the timer counted no set records the prescribed sets.

**Closing the app mid-session.** If the phone reloads the app or you close it, opening the session again (from Today: **Resume**) brings you back to where you were, even offline.

**Finishing without a connection.** If **Submit & finish** cannot reach the server, your feedback is saved on the phone. It is sent once, with the real session duration, as soon as the connection comes back while Today is open; a toast confirms it. In the meantime the session's button reads **Waiting to sync** (it cannot be discarded) and opens "saved on this device" with **Send now**, never a second submit.

**A session that left your plan while you trained.** If the plan changed from somewhere else (the coach swapped the session, another device moved it) while you were playing a copy on the phone, the app does not save the session against a plan that no longer has it. The player says *This session is no longer in your plan* and keeps your feedback on the phone until you choose: **Log it in place of …** (the session there now leaves the day and yours takes its slot — offered for each session still to do that day), **Log it as an extra** (only when the day has a free slot), or **Discard** (it asks first; the feedback is deleted). Until you choose, Today shows the session in a yellow note, and the other saved sessions keep syncing. To make this rare, the week is read again when you come back to the app, and **Start session** checks the plan first when the copy on the phone is more than a minute old (offline it starts as usual).

**A session changed in your plan while you trained** (B425). If an exercise of the session you are playing is swapped, added or removed in the plan (the coach changed it, or the plan was recalculated after a settings change), the player notices when you open it, when you come back to it from another app or the lock screen, and when you tap **Submit & finish**. A box at the top says *This session was changed in your plan*, with the exercises that are **New** and those **No longer in it**. **Update session** loads the plan's version: what you have already done stays (an exercise you finished that the plan no longer has stays too, at the top), the new exercises are added and the player moves to the first one still to do. **Keep going** carries on with the copy you have; you are not asked again for that change. Either way, an exercise the session no longer has is saved as done but **never moves your loads**: after the save a note says *Loads not updated* and names it. Offline, or when the plan cannot be read, the session goes on and saves as before.

**A weight far above the suggestion is checked first** (B425). If you type a load more than 1.5 times the suggested one (and at least 5 kg more), **Done** asks *Check the weight* — e.g. *You entered 70 kg per dumbbell: that is 2.1× the suggested 34 kg per dumbbell* — before closing the exercise: **Fix it** goes back to the field, **Yes, 70 kg per dumbbell** saves it. A lighter load, or a normal step up, is never asked about.

**End of a rest on rep-based work**: three beeps and the voice cue "Go", so you notice without looking at the phone. Like every cue, the beeps follow the phone's silent switch, and on iPhone there is no vibration (Safari does not allow it).

---

## 5. Giving Feedback

After completing a session, you can rate each exercise:

- **Very Easy** — Could do much more
- **Easy** — Comfortable, could add load
- **OK** — Appropriate challenge
- **Hard** — Struggled but completed
- **Very Hard** — Barely completed or had to reduce

**Nothing is pre-selected, and every answer is optional.** An exercise you did
but didn't rate (shown as "—") **counts as "OK"**: if you don't tap anything,
nothing unusual happened. Your progression moves on exactly as after an "OK" —
a bodyweight level steps up (see *How a bodyweight level moves*) — and **nothing
ever goes down** because of a missing rating: a load or a grade is never set
below what the app would have given you for that session. The weekly report and
the Coach still don't count it in the session's difficulty. Tap a selected rating
again to clear it. Exercises you mark done from the summary ("Mark remaining as
done") count as "OK" the same way; an exercise you skipped, or marked not done
without its sets, changes nothing.

**Marking a session done without sending the feedback** (the tick on the card)
counts the same way: its bodyweight-level exercises move on as after an "OK"
(loads are not touched). If you send the feedback later, it replaces that
step — nothing is counted twice — and undoing the tick puts the levels back.
The session keeps the exercises and doses it showed you when you played it,
even after your levels move on.

**A rating drives your progression.** The closed-loop system uses it to adjust loads for next time:

- "Very Easy" or "Easy" → loads increase next session
- "OK" → loads stay the same — but on weighted accessories (bench, squats, curls,
  rows…) **two complete "OK" sessions in a row at the same weight** move you one
  step on: first one more rep, then more weight (see *The load you actually used*)
- "Hard" → loads stay or decrease slightly ("Hard" twice in a row at the same
  weight goes down a bit more)
- "Very Hard" → loads decrease

**Be honest.** The system only works if your feedback is accurate. There's no benefit to saying "OK" when it was "Very Hard" — you'll just get a harder session next time that's too much.

The session's overall difficulty (used by the weekly report and by the automatic
"take it easier tomorrow" rule) is computed only when the exercises you rated
cover at least half of the session's effort: one "Very Hard" tapped on a warm-up
does not make the whole session very hard.

### Measuring instead of guessing (optional, one tap)

Some exercises ask for a number as well — always optional:

- **Weighted pull-ups / chin-ups — "Reps on your last set".** Do the prescribed
  sets, and on the **last set only** do as many clean reps as you can, stopping one
  short of failure. Enter that number. With 4 reps on a 4×3 at +30 kg the next
  session goes to about +32.5 kg (never more than +5 kg in one session); with fewer
  reps than prescribed it comes down. Doing fewer sets than prescribed never raises
  the load. When your last set shows you are stronger than your tested max, twice,
  the app notes it — the retest itself is still scheduled by the plan.
- **Max hangs — "How much longer could you have held the last hang?"** Failed /
  0–2 s / 3–5 s / >5 s. More margin raises the training load a little (within the
  weekly limit), "Failed" lowers it.
- **Overhold (guided player only, opt-in).** Tick **Overhold last rep** before a
  max hang: on the very last rep of the last set the timer keeps running past the
  target (at most +6 s) — tap it when you let go. One second is taken off for the
  time it takes you to reach the phone, and if the +6 s run out without a tap
  nothing is recorded (the set still counts). Only a timed hold of more than
  5 s past the target at ≥ 90% of your max counts as evidence for an earlier
  retest; the chip alone never does.
- **Max hangs outside the four tested exercises** (10 s hangs, Hörst 7-53) never
  go above the same ceiling as your 7 s max hang once you have a tested max.
- **Accessories (bench, squats, curls, dips…) — "Reps on your last set (target N)".**
  Double progression: when your last set reaches the target with all sets done,
  the target goes up by one rep; at the top of the range (e.g. 4 → 6 reps) the
  load goes up 2.5% and the target goes back to the bottom. "Easy" (or "Very
  Easy") with the target reached raises the load now (+5% / +10%), even if you
  skipped a set. Without a number, "Easy" adds 5% and "Very Easy" 10%.

### Any pain?

At the end of a session there is one **"Any pain?"** row: 0 None · 1 Niggle · 2 Pain ·
3 Had to stop. From 2 you pick where (fingers, elbow, shoulder, other).

- **2** — for 7 days the loads on that zone drop by 10% (loading-pin lifts too, per
  hand) and max hangs stay at or below 85% of your max; nothing on that zone goes
  up meanwhile.
- **3** — the same for 14 days, max hangs capped at 80%, and a message right after
  you save suggests marking the zone as a limitation (**Review** opens Settings →
  Injuries & Limitations; nothing changes until you decide).
- **1** is only recorded. Your plan is never rearranged and past sessions are never
  changed; the affected exercises show "Pain reported recently — keep it sub-max".
- The reduction is applied **once**: lifting the lighter load during the block does
  not lower your working load, and when the block ends you are back where you were
  (a "Hard" during the block still brings it down a little).
- A **test** of that zone is not scheduled while the pain is recent (7 days, or
  until the block ends); a test already in your plan shows the warning instead.
- **Tapped the wrong number?** Reopen the session with the pencil and set the
  right pain (0 clears it): the block that session wrote is recomputed. Saving
  without touching the pain row leaves it as it was.

### The load you actually used

For every exercise with a weight, the feedback form shows a **kg field pre-filled
with the load the app proposed**. Change it whenever you used something else —
that number, not the proposed one, is what the app remembers for next time.

This works the same way whether you run the session in the guided player or mark
it done from **Today** / **Week**: both ask for the load, and leaving the
pre-filled value confirms it.

Two things worth knowing:

- Your remembered load does **not** expire. An exercise you only train every few
  months comes back with the weight you last used, not with the beginner default.
- A remembered load only moves when your feedback says so ("Easy" or a measured
  set raises it, "Hard" lowers it). One "OK" — or no rating at all — keeps it
  where you put it.
- **Two complete "OK" in a row at the same weight move you on.** On weighted
  accessories (bench, squats, deadlifts, curls, raises, rows…) the second session
  in a row rated "OK" — or done without a rating — with **every set done**, at the
  same weight and the same reps, adds one rep to the target (e.g. 8 → 9 reps);
  at the top of the range (8 → 10) it adds the weight instead (+2.5%, or the next
  dumbbell) and the target goes back to the bottom. Not on finger exercises, not
  at 0 kg.
- **Missing sets.** If you skipped a set but rated the exercise "Easy" (or "Very
  Easy"), the weight still goes up — a set skipped for time is not a sign it was
  hard. With "OK", or no rating, nothing changes and that session does not count
  towards the two "OK" above. "Hard" lowers it as always.
- **"Hard" twice in a row on the same weight goes down further.** "Hard" at 80 kg
  proposes 78 kg next time; if you load 80 kg again and it is "Hard" again, the next
  proposal is 76 kg — one more step down, never back to 78. The weight you
  actually lifted is the reference, so log the real total.
- **A different number of reps changes the weight.** A remembered load belongs to
  the reps it was lifted for. When a session asks for another number of reps (a
  custom 3×4 after a 5×6, a 5×6 after a 3×5) the proposal is converted with the
  same rep table as your max-based lifts: 80 kg for 5 reps → 77.5 kg for 6 reps;
  75 kg for 6 reps → 79.5 kg for 4. The number of sets does not change it. On
  dumbbells the result is the nearest dumbbell. It works the same in the plan, in
  your custom sessions and in the body-part picker.

**Dumbbells: the weight of ONE dumbbell.** When an exercise uses a dumbbell in each
hand (dumbbell bench press, dumbbell row, overhead press, curls, lateral raises,
farmer's carry, loaded lunges and split squats) the app shows the load as
**"34 kg per dumbbell"** and the field is labelled **"Load per dumbbell (kg)"**: log
what one dumbbell weighs, never the sum of the two. Exercises that hold a single
dumbbell or kettlebell (goblet squat, overhead triceps extension, wrist work) show
that implement's weight; barbell, cable and machine exercises show the whole load,
as before. When you have a barbell number but have never logged the dumbbell
version of the same lift (or the other way round) the app converts it for you:
bench press 70 kg on the bar → dumbbell bench press 35 kg per dumbbell, and back.
The barbell bench press and the barbell row are only planned where you have a real
barbell (and, for the bench, a bench): with dumbbells only the app picks another
exercise for that slot (the dumbbell row needs a bench too).

**Suitcase carry: the weight you carry.** It is logged as the weight in your hand,
and "Easy" / "Hard" move **that** weight by the usual step (34 kg "Easy" → 36.5 kg),
not your body weight plus the weight.

### Max hangs and weighted pull-ups: your max vs your training load

For **max hangs (5" and 7") and weighted pull-ups / chin-ups** the app keeps two
separate numbers once you have done a **test** (at any age: when it gets older than 90 days the app proposes a new test, but nothing switches off and nothing is reset):

- **Your max** — the number from your last test. It changes **only when you test
  again**. Feedback never moves it, and saying "Hard" never schedules a test.
- **Your training load** — the weight you actually train with. It moves in small
  steps from the load you used: pull-ups "Easy" +2.5 kg, "Very Easy" +5 kg, "Hard"
  −2.5%, "Very Hard" −7.5%; max hangs ±2 kg ("Easy"/"Hard") or ±4 kg ("Very
  Easy"/"Very Hard"). "OK" keeps it. Pull-ups never rise more than 5 kg in one
  session, max hangs not more than 5% of your max in a week.

The load you're given always stays **below your max**, with room to spare:

- a 4×3 of weighted pull-ups never goes above about 85% of your estimated 1RM — to
  train heavier, the scheme changes (e.g. 4×2), the 4×3 does not get heavier;
- a max hang always leaves about three seconds in the tank (in Strength & Power at
  most ~95% of your max).

**Coming back after a break.** There is no reduced ceiling any more after a break:
the first session back already uses the full ceiling of the phase. The only thing
that changes is the number of max-hang sets — at most 5 in the first two sessions
after two weeks or more without that kind of work (your test counts as a session).

**Three hard sessions in two weeks** on the same exercise family bring the load
down to the bottom of the phase range — the app does not lower your max for it.

**The ceiling follows what you measure.** The ceiling is set by your tested max,
but a clean measured set raises it: a hang held with a margin (">5 s", "3-5 s")
or the reps of your last pull-up set show what you can do today, and the ceiling
is computed on that when it is higher than your test. It counts for 4 weeks,
only with every set done, no pain reported and no "Hard" rating. A rating alone
("Easy") moves the load up to the ceiling but never lifts it. Your tested max
itself never changes until your next test.

When you rate a session "Easy" but you are already at the ceiling, the load stays
where it is: log the hang margin (or the last-set reps) and the ceiling follows.

These notes — fatigue, ceiling, a reported pain — are shown
under the suggested load, in the exercise details and in the guided session.

**Custom sessions follow the same numbers.** In a session you built (or one the
Coach composed), these exercises are on **Auto** by default: they are
recalculated **on the day you play it**, from your max and your training load —
the same weight a planned session would give you that day (the session view
shows today's numbers). Choose **Fixed kg** in the builder when you want your own
weight every time; on Auto, the kg you type is used only if you have no recent
test. After a break the sets stay the ones of the session: there is no comeback
cap on max hangs any more.

**Every other weighted exercise of a custom session follows your feedback too**
(curls, RDL, wrist curls…): it carries your current training load for that
exercise — the same weight a planned session would give you — so rating it
"Easy" makes the next one heavier. The kg you typed is used until you have
logged the exercise once. Choose **Fixed kg** in the builder on any of them to keep
your own weight every time; the card shows **Auto load** while it follows you.

If you haven't tested yet, nothing changes for you: loads are worked out exactly
as before. A test older than 90 days still counts: your loads, your bodyweight
ladders and your phase exercises keep progressing from it. A max you typed in during
onboarding counts as a starting point, not as a test.

### Limit bouldering grades

Limit bouldering remembers your grade **per surface** — the Kilter, the MoonBoard,
the spray wall and the gym wall each keep their own, because a Kilter 7A is not a
gym 7A. It does not matter which limit exercise the session picked: a grade from
"board limit boulders" on the Kilter counts for "limit bouldering" on the Kilter too.

- The grade is remembered for **6 months**.
- **Coming back after two weeks or more** on a surface: the target is your grade —
  no easier comeback sessions any more.
- On a board you have never logged, the first target is one letter below your
  outdoor boulder redpoint (7C outdoors → 7B on the Kilter).
- One bad session does not drop the target far below the best you climbed on that
  surface in the last 6 months. Several bad sessions in a row do bring it down, half
  a grade at a time.
- Away from a surface for more than 6 months, the comeback starts from the lower of
  your last grade there and your outdoor-based anchor — never harder than a shorter
  break would give you.
- Your feedback moves the target by **half a grade** at a time: *easy* +½ (7A → 7A+),
  *very easy* +1, *ok* keeps it, *hard* −½, *very hard* −1. The `+` is never lost:
  an *ok* at 7A+ stays 7A+.

**Logging problem by problem (recommended).** In the guided session, in the custom
session player and in the **post-session feedback dialog** (when you mark a session done
from Today or This Week without running the guided player), a limit exercise shows
**Problems climbed** instead of a single grade field — the same logger everywhere, so a
limit closed from the dialog moves your target exactly like one logged in the player.
Other exercises with a grade target get an **Actual grade used** field in the dialog,
pre-filled with the target, as in the guided player. Add a row for each problem you tried: grade (pre-filled with your target),
number of tries (1–10) and the outcome — **Sent**, **High point** (you got further than
before but did not top it) or **No progress**. A new row has **no outcome** until you pick
one: a row left without an outcome is not counted (it is never read as a send). On a
*High point* or *No progress* row you can also count the **crux moves** you did — crux
moves on a problem at your target hold the target. When you log problems, they decide the
next target instead of the effort chips:

- **Up half a grade**: one send above the target, or two sends at the target.
- **Stays**: one send at the target, a high point at the target, or crux moves done —
  a session spent working one hard problem without topping it never lowers your
  target.
- **Down half a grade** only after **two sessions in a row** without progress (no send
  near the target, no high point).
- Never more than half a grade per session.
- More than **20 hard attempts** in one session (on problems at or near the target):
  the target cannot go up (it can still come down after two sessions without progress)
  and the app reminds you to recover fully — that much hard
  pulling on small holds is a finger-safety signal, not a performance.
- A send **above your boulder redpoint** on the gym wall never changes your redpoint by
  itself: after saving you get a message suggesting you update it in Settings → Profile & Maxes
  if it was a real send.

Not logging any problem keeps the old behaviour: the target grade is sent as the grade
you climbed and the effort chip moves it.

A limit exercise inside a **custom session** — including one the Coach composed — gets the
same target as the plan on the day you play it, and its outcome counts. The target is
never saved with the session: it is worked out again every time you open it, for that
day, whether you start it from Today, This Week, the session builder or the Coach's
"Add to today & run". A custom session is not tied to a gym, so when you have
more than one limit surface (Kilter, spray wall, boulder wall…) the player asks **Where are
you climbing?**: the target shown and the memory updated are the ones of the wall you pick. For the weekly **Limit** key session, a custom
session counts when you logged at least **two problems at your target** (sent or high
point); a custom limit spent on easier problems shows as a partial dose. If you log no
problems it counts as done, as before.

### Grades on endurance and technique drills

Rope intervals, threshold laps, 4×4s and drills get a grade worked out from your
onsight or redpoint (e.g. "one grade below your onsight"). Grades with a `+` keep it:
with a 7a+ onsight, route intervals one grade below come out as **6c+** (before
October 2026 the `+` was dropped and they came out as 6c). When your endurance
feedback agrees twice in a row (two *easy* or two *hard*), the remembered grade moves
by half a grade.

**Power-endurance work on routes** (route intervals, linked laps, routes on the
minute, threshold climbing) is anchored to your **onsight**, never above it: with a
7b onsight and an 8a+ redpoint, one grade below is **7a**. Your redpoint is a route
you worked for many sessions, not a grade you can link laps on. Only if you have
not entered an onsight do these drills start from three half grades below your
redpoint. Aerobic laps and ARC follow your onsight too.

A session you changed with the pencil keeps the exercises you chose, but its grade
targets still follow these rules: from today on they are worked out again each time
the week loads. Sessions you already did, skipped, or that are in the past stay exactly as they were.

---

## 6. Test Sessions

Tests re-measure your baseline numbers and update your 5-axis profile. Your max only ever changes with a test: feedback moves your working loads, not your max.

**Once you have tested** (a max hang and/or a weighted pull-up test), the plan schedules your next tests by itself:

- at the **end of the Strength & Power phase**, to measure what the block built;
- at the **start of a new cycle**;
- **12 weeks** after your last test at the latest — and, if that week cannot take it, in every later week that can (never in performance or deload, never after the end of your cycle: there the new cycle opens with the tests);
- **earlier**, when two sessions in which you measured your effort show you are clearly above your tested max (labels alone never trigger a test).

A test is never repeated within **6 weeks** of the last one, whatever its confidence — only an early retest, backed by two sessions in which you measured your effort, may come after **4 weeks** (also in the last week of the strength phase). If that gap keeps the end-of-strength test out of the phase's last week, that test is skipped: the next one comes at the start of the next cycle, or 12 weeks after your last test. A test you do on any day of the week it was due in closes that week: the plan does not put it back in the days left, also when you mark the test session done without entering the numbers (your max stays the old one until you enter them with the pencil). No tests in the performance and deload phases, in the 10 days before a trip, on a day with another sport, or within 3 days of a session you rated *very hard*. The finger test needs **72 hours** without hard finger work before it (limit bouldering, max hangs, a hard day outdoors — custom sessions count too) and the pull-up test **48 hours** without heavy pulling. When the plan rebuilds a week, the sessions you added or moved yourself — and the ones still planned for today when you rebuild "from tomorrow" — count for these 72-hour and 48-hour rules too, and a test you moved (or one already planned on a day the rebuild keeps) stays where it is instead of being scheduled a second time. When both are due they share a day: **max hang first, pull-up after**, in a later slot — also when you moved one of the two yourself, or when a rebuild keeps one where it was: the other one joins that day, or waits for its next turn if it cannot fit there. When no day can take them in two separate slots, they become **one combined session** on one day: the max hang first, then the 2RM pull-up after a 5-minute rest, then the secondary measurements — never two separate days. If even that does not fit (heavy pulling the day before, or no weights where you train that day), the max hang goes alone and the pull-up test waits for its next turn. The weighted pull-up test needs a place with weights (dumbbells, a kettlebell, a barbell or plates): the plan only puts it where they are.

**When a test expires.** A test is valid for **90 days**. When it expires nothing switches off and nothing is reset: your training loads, your bodyweight ladders, your phase exercises and the coach keep working from your last test and keep progressing with your feedback. The expiry only means it is time to measure again — or, if now is not the moment, to **postpone the expiry** by 2, 4 or 6 weeks (4 by default; fingers and pulling move together, and you can postpone again as many times as you like). A postponed expiry also means *no test before that day*: the plan proposes the test again from the new date. Undoing the postpone brings the date back to 90 days after your test.

**On Today**, from 14 days before your test's validity ends (and after it, until you choose), a card says until when your max is valid — or that it expired, and that your ladders and loads stay where they are — with only two buttons: **Do the test** and **Postpone the expiry**. It cannot be dismissed: one of the two is the way out. Both show you first what would change (the day the test goes on; the new validity date and the planned tests that leave the plan), then ask you to confirm. A test already in your plan or a test you asked for hides the card; a postponed expiry moves it to 14 days before the new date, and after a postpone it stays hidden for at least 14 days (a 2-week postpone of a max that has already expired brings it back on the new expiry day). If the app cannot save your choice, it says so — nothing is shown as saved when it is not.

The coach knows when your test is about to expire or has expired, and proposes the same two choices — never a reset.

**Do the test.** You can ask for your test at any time. If it is already in your plan, the app tells you its day. Otherwise the plan puts it on the first day that respects the usual rules — never within 72 hours of hard finger work (48 hours of heavy pulling for the pull-up test), never on a day after a *very hard* session or in the 10 days before a trip, and not within 6 weeks of your last test — in any phase except the deload (a deload has no hard days at all). The rest of the week is rebuilt around it; your past and finished sessions are never touched. When your cycle has ended, the app sends you to **Start a new cycle** instead: its first week opens with the tests. Asking for the test cancels a postponed expiry; postponing it again cancels the request.

**Week** shows a **"Your tested maxes"** card: each max with its test date and confidence, until when it is valid (*Valid until*, *Extended to* after a postpone, *Expired after … — your ladders and loads keep going*), how it moved since the previous test (under 5% counts as *stable*), and the next test with the reason — or why there is none (for example *the cycle ends first*, *you postponed it to …*, or *the pull-up test needs the hang test's day, with weights there: it waits for its next turn*). The same card has **Do the test** and **Postpone the expiry**, and **Undo postpone** on a max whose expiry you postponed (it shows the date the validity goes back to before you confirm). There is no "not now" button in the app: to decline a test, tell the coach. Only numbers from a real test appear there — an estimate made at onboarding is never shown as a tested max. If something lands too close to a planned test after the plan was made (a very hard session, a finger session you added), the card tells you — the test is not moved automatically; move it yourself if you are not fresh.

**Not this week.** If you remove a test the plan scheduled, or put another session in its place (a different session for that slot, a rest day for the whole day), the plan takes it as *not this week*: when the week is rebuilt, the test does not come back on another day of that week. Moving the test to another day is different — it stays where you put it. The app has no way to put a removed test back into that week (removing a session cannot be undone), so remove a test only when you mean to skip it. It is only that week: in a later week the plan offers the test again whenever a reason to test applies — after the end-of-strength test, that is the next one (a new cycle, 12 weeks since your last test, two sessions in which you measured your effort above your max).

**Until the plan schedules both tests itself** — you have not tested yet, you have tested only one of the two, or you train fingers on a loading pin — every **~6 weeks** a **"Time to retest"** card appears on **Today** with three choices:

- **Schedule test week** — the tests are added to next week's plan (also in the middle of a cycle)
- **Next week** — you'll be asked again in 7 days
- **Not this cycle** — you'll be asked again in about 6 weeks

Starting a new cycle forgets the old "Next week" / "Not this cycle" answers: the card can come back in the new cycle. There's no way to dismiss the card without choosing: each option tells the engine something different, and skipping the decision entirely is how baselines quietly go stale. If you keep postponing, your prescriptions stay anchored to numbers that no longer describe you.

**The tests:**

- **Max Hang (7s)**: Maximum weight you can hang for 7 seconds on a 20mm edge. Measures finger max strength.
- **Repeater (7:3 to failure)**: How many reps you can sustain at 60% of your max hang. Measures finger endurance.
- **Max Hang + Weighted Pull-Up**: both max tests in one session, when the plan has both due and no day can take them in two separate slots. Each test is run exactly as in its own session; the pull-up comes after the max hang and a full 5-minute rest. One result log updates both maxes.
- **Weighted Pull-Up (2RM)**: Maximum added weight for 2 reps — it needs weights where you do it. If a test session is opened somewhere without weights anyway (for example added by hand), the 2RM is left out — never replaced by another pull — and the rest of the session stays. This 2RM stays your pulling reference: training loads are a percentage of it for the current phase (e.g. ~86% of the 2RM total for heavy 4×3 sets in the strength phase), never the 2RM itself. Training sessions can raise the reference when a set shows you are stronger; only a set you rate *hard* or *very hard* lowers it.
- **Bodyweight Pull-Up Gate**: If you've never done the weighted test, the system first checks if you can do 15+ bodyweight pull-ups. If yes, you progress to the weighted test. Until the plan schedules your tests itself, a week in which the weighted test finds no place with weights on the days it could take gets the bodyweight test instead, on the day the weighted one would have taken.
- **Hip Flexibility**: Straddle measurement in cm. Informs mobility prescription.

If you use a **loading pin** instead of a hangboard, the system automatically substitutes the finger tests with loading pin variants (LP Max 5s and LP Repeater). Your pin numbers feed the finger-strength axis exactly like a hangboard result: enter the **external load only** for each hand (don't add your bodyweight), and the engine converts the one-hand lift into the two-hand equivalent the benchmarks are built on. Both hands are averaged, so a left/right difference shows up as an asymmetry to train rather than as extra strength.

If you only have a couple of training days a week, a test week can run out of room — a test needs to respect the same rest spacing as your hard sessions. When that happens you'll see a **"Couldn't schedule a test this week"** note on **Week**: free up an available day or move a session, then use **Replan** to fit the test in.

**Why they matter**: Without fresh test data, the system keeps using your old baselines. Your loads won't progress accurately, and your plan won't adapt to your real improvements. Tests are not optional extras — they're the system recalibrating itself.

**After a test session**: Your profile radar updates, working loads recalculate (a test result is a max, so it resets the training load to a percentage of the new max instead of becoming the next training load), and the remaining macrocycle adjusts its emphasis based on your new strengths and weaknesses. Each max-hang and pull-up test is also compared with the previous one (a change under 5% counts as **stable**) and marked as low-confidence when you hadn't trained that kind of strength in the three weeks before. Both are recorded with the test and the Coach sees them; they are not yet shown on a screen of their own.

---

## 7. Regenerating Your Plan

You can regenerate your plan from **Settings**, or with **Regenerate Macrocycle** at the very bottom of the **Plan** page (after the phase details and the milestones: it is the most invasive action of the app, so it is no longer right under the timeline). It recalculates the remaining phases from your current profile; completed phases are preserved. When your profile has changed since the plan was made, a banner at the top of the Plan page offers **Update remaining plan** instead.

On the Plan timeline, a phase too short to fit its name is abbreviated (**DL** for Deload, **Perf** for Performance, **Str**, **PE**, **Proj**, **WC**, **Vol**); the full name is in the phase list below.

- **Edit Profile or Goal**: When you save changes to your profile or goal, the system automatically recomputes your 5-axis assessment and offers to regenerate the macrocycle. The cycle you are in keeps its length: a new **plan duration** applies from your next cycle (**Plan Next Cycle**), as the goal editor says under the slider. The goal card shows **Plan ends** — the last day of your current cycle.
- **Plan Next Cycle**: When your macrocycle is ending or finished, use this to start a fresh cycle. You'll review your goal and deadline, and week 1 will include test sessions to recalibrate. Your training history is preserved — all past sessions, feedback, working loads, and outdoor logs stay intact. The previous macrocycle is archived (visible to support, used for analytics).
- **Restart Macrocycle** (Danger Zone): Creates a new macrocycle from week 1 keeping the existing goal. Use this only if you want to discard the current plan without re-reviewing your goal.

**When to regenerate:**

- After completing all tests and the plan feels misaligned
- After a long break (2+ weeks off)
- When changing your primary goal (new target grade or new deadline)
- When you make significant equipment or location changes

**When NOT to regenerate:**

- After a bad week — the closed-loop adapts automatically
- Mid-phase because you're impatient — give the phase time to work
- Because one session was too easy or too hard — feedback handles this

**After a *very hard* or *failed* session the plan is never changed for you.** The app used to downgrade your next hard session (or turn the next day into recovery after repeated very hard sessions) on its own; it no longer does. Whether to lighten the next hard session is your call: swap or edit it yourself, for example with a custom session.

**Important**: Regenerating creates a new plan. Past sessions are **never modified** — they're immutable history. Only future weeks are affected.

**What you put on the plan stays there.** Whenever a week is rebuilt — a new cycle, a change to your weekly availability or planning preferences, a one-week availability change, resuming after a pause, asking for tests — the app regenerates the parts it planned itself and keeps everything that is yours exactly as it was:

- custom sessions, sessions added from the body-part picker or the coach, quick-adds (forced or not), day overrides, sessions you moved, re-scheduled key sessions, sessions whose exercises you edited;
- sessions you already marked done or skipped, and your outdoor days with their pitch plans. **A planned crag day stays a crag day when the plan regenerates**: the app puts none of its own sessions on it — no gym session, no test, no lunch — and keeps whatever you added there yourself. If a test of the week has nowhere else to go, it is reported as not placed instead of landing on the crag day (or on a day already gone);
- the place you chose with **Change location**: the day stays at that gym (or at home) when the week is rebuilt, and the app picks its session for that place's equipment — it may be a different session from the one you saw, never one that needs equipment the place lacks;
- what you **removed**: a session you deleted, or the spot you moved a session away from, does not come back when the week is rebuilt. If you replaced a whole day with an override, the app does not add its own sessions back to the slots you replaced; if you replaced one session of a day, only that one stays out (and the new session takes its slot, e.g. the lunch). A session you added next to a planned one in the same slot does not cost you the planned one.

When the week is rebuilt, the app plans its own sessions around yours: no finger session of its own within the finger recovery gap of one of your finger sessions (or on the same day), no hard session within the hard-day gap of one of your hard sessions, and your hard days count toward your weekly limit of hard days. It never moves or blocks your sessions, and it does not change how many days you train. The recovery alerts still show on the week if something you did yourself breaks a rule.

**A week rebuilt mid-week counts what you already did.** The hard and finger sessions you marked done earlier in the week (today included) count toward your weekly limit of hard days and the recovery gaps, and a session you already did is not planned again that week. A past session you never marked done does not count.

Changing your availability or planning preferences now updates the weeks already planned (current and future), not only the weeks you have not opened yet. If a week cannot be rebuilt for a technical reason, you keep seeing your current plan unchanged and the app tries again the next time you open it.

---

## 7b. Pausing & Resuming Your Plan

Going away — travel, illness, a busy stretch? Instead of regenerating, you can **pause** your plan from **Settings**:

- **Pause plan**: Freezes your plan exactly where you are. While paused, Today shows a "Plan paused" card instead of sessions, and Week/Plan show a small "Paused" banner. No new sessions are scheduled.
- **Resume plan**: Picks up exactly where you left off and shifts the remaining weeks forward by however long you were away. Your end date moves out by the same amount.

**How the shift works:**

- The shift is measured in **whole weeks** (Monday to Monday). A short break of **less than a week** resumes in place and does **not** shift the plan.
- You can pause and resume as many times as you need — the shifts add up.
- Your start date never changes, so all your completed history stays exactly where it happened.
- The weeks ahead are rebuilt for the new timeline, but anything you put on a future date yourself (a custom session, a forced or quick-added session, an override…) stays on **the date you chose** — it is not moved along with the shift.

**While paused:**

- Replanning, regenerating, adding sessions, and changing weekly availability are turned off until you resume.
- **Free Sessions still work** — log any climbing you do while paused.
- Your subscription and trial are **not** affected by pausing.

**Paused, not missed**: Sessions that fall inside a pause window are counted as *paused* (neutral), never as *missed* — your adherence stats aren't penalised for time you deliberately took off.

---

## 8. Modifying a Session

You can modify a resolved session in several ways:

### Adding an Exercise

From the **Today** or **Week** page, tap a session card's menu to add exercises. The system shows compatible exercises filtered by your equipment and the session's focus. The added exercise gets a prescription calculated from your current working loads.

### Moving a Session

On **Week** or **Today**, move a planned session to another day or slot. The slot you leave stays empty — it simply becomes rest; nothing is added in its place. A planned session already in the slot you move to is replaced; a completed or skipped one is not — that move is refused. Nothing else changes: if the move puts two finger-heavy days back to back, or goes over your weekly limit of hard days, the week shows a recovery alert and both sessions stay as they are. Completed or skipped sessions cannot be moved.

### Removing a Session

Removing a planned session from a day leaves **that slot empty**: when the plan is recalculated (a change in Settings, a new week), the app does not put a different session there. The session you removed can still show up on another day of the same week, if the week has room for it — except a test: removing a planned test (or replacing it) skips it for that week (see *Test Sessions*). If you later remove an outdoor day you had planned, that day is given back to the plan: the sessions you had cleared to make room for the crag can come back. Removing a session you added yourself (a quick-add, a custom session) just takes it away — the slot goes back to the plan.

### Removing an Exercise

Expand a planned session card and tap the trash icon (🗑) next to any exercise to remove it. A confirmation dialog will appear. You cannot remove the last exercise — a session must always have at least one. Completed or skipped sessions cannot be modified.

### Reordering Exercises

Exercises are ordered by the engine for safety and performance (e.g., warmup → main → cooldown). If you want a different order, grab the drag handle (≡) on the left of any exercise and drag it to the desired position. A one-time warning reminds you that the default order is optimized.

### Skipping an Exercise

Within the guided session, you can skip any exercise. If you consistently skip an exercise, your feedback will signal the system to adjust.

### Changing Load

If the prescribed load isn't available (e.g., you don't have the exact weight plate), adjust within the guided session. The system will adapt based on your feedback at the end.

### Boulder only (today)

Ropes busy, closed, or no partner? Open the session's **⋯** menu and tap **Boulder only (today)**. The session is rebuilt for the boulder wall — either swapping to the boulder equivalent the catalog declares for it, or re-running the same session without the rope wall — and an amber banner marks the card. What you see is what the guided player runs and what your feedback is recorded against.

It applies to that day only and never touches the rest of your plan. **Undo** in the banner restores the planned session. If your gym has no boulder wall, the app says so rather than handing you a session that is boulder in name only.

### Session-Level Changes

For bigger changes (wrong session type, wrong day), use the **Replan** feature instead of modifying the session — see [Section 10](#10-replanning-your-week).

---

## 9. Adding Extra Sessions

### Quick-Add (Climbing Sessions)

From the **Today** or **Week** view, tap the **+** button to open the Quick-Add dialog. The system suggests sessions compatible with your current phase and today's location/equipment.

These are full engine sessions — they get resolved with exercises, loads, and prescriptions just like planned sessions. Their load counts toward your weekly total.

**What you add is what you get — the recovery rules become alerts.** The session you pick goes into the slot you chose exactly as it is, and nothing else in your week changes: the app does not ease it, does not ease the next day, and does not touch any other session. If the session breaks one of the recovery rules, a short note tells you which — see **Recovery alerts** below. Training through an alert is your decision.

### Supplementary Training

The Quick-Add dialog also offers supplementary sessions — non-climbing work you can add any time:

- **Upper Body** — Push/antagonist work (home)
- **Legs (Home)** — Squat/hinge/unilateral
- **Legs (Gym)** — Full leg session with equipment
- **Heavy Conditioning** — Full-body conditioning (gym)
- **Pulling** — Dedicated pulling session (gym)

Five of them are sized for a **lunch break** of about 55 minutes at a weights gym:

- **Treadmill HIIT 4x4** — 8 min warm-up, then 4 × 4 min at 90-95% of max heart rate with 3 min of easy jogging (about 70%) between, as in the original protocol (Helgerud 2007); then core (hollow hold — with a recent strength test, your own level instead: ab-wheel rollout or L-sit — and the Pallof press with a cable or a band; the Copenhagen stays in the arms lunch, once a week) and hip mobility. With your max heart rate in Settings the guided session shows both bands in bpm. Needs a *Treadmill* in the gym's equipment. Zero finger load, but systemically hard: keep it to one a week and out of the 24 hours before a maximal or limit session (a lunch HIIT the day before an evening session is fine).
- **Treadmill Zone 2 + Core** — 35 min steady incline walk at conversational pace, then two short floor core holds (hollow hold and arch hold — with a recent strength test, your own hollow and posterior-chain levels) and optional hip mobility. The heart-rate band is the target, incline and speed are only the knobs: slow down if you drift above it. Needs a *Treadmill*. Fits next to any climbing day.
- **Upper Push + Arms** — a strength dose: barbell bench press 5×6 (the dumbbell bench press where the gym has no barbell and bench; the load is the whole bar), dumbbell fly 4×12, a triceps exercise 4×10 (overhead dumbbell extension in Base and Power Endurance, skull crusher in Strength & Power, cable pushdown in Performance and Deload) and a dumbbell curl 4×8, all at RIR 1-2 (one or two clean reps left), plus a ring push-up that follows your push level (where the gym has rings), one core exercise that changes week by week (ab-wheel rollout or cable woodchop) and a hollow hold (with a recent strength test: your L-sit level instead). Loads come from your training loads and go up when you rate them easy. About 55 min. Needs dumbbells and a *Cable machine* in the gym's equipment. Keep it out of the 24 h before a heavy pulling session.
- **Arms, Shoulders + Handstand** — after a short warm-up with wrist preparation, the shoulder press 4×8 first, on fresh shoulders; then floor core (side plank, hollow hold — with a recent strength test, your own levels instead: your lateral level, e.g. the Copenhagen, and your L-sit, or your ab-wheel level when you have no L-sit level), lateral raises 4×12, a triceps exercise 4×10 and a curl 4×8 that change with the training phase and are never the push lunch's (skull crusher and reverse curl in Base and Power Endurance, cable pushdown and hammer curl in Strength & Power, overhead dumbbell extension and hammer curl in Performance and Deload), all at RIR 1-2 with loads from your training loads; and the handstand practice at the end: toe pulls from a chest-to-wall handstand (the bridge to freestanding), then a chest-to-wall hold, 4 × 30 s as the target. The handstand closes the session because it needs a free wall and room around it, and the gym is usually quieter at the end of the lunch hour. Your shoulders and triceps are already worked by then, so it is practice and never a set to failure: both drills are chest to the wall, and you walk the feet down as soon as the elbows soften or the shoulders sink. For dumbbell exercises the load is per dumbbell. About 55 min. Needs dumbbells. Keep it out of the 24 h before a heavy pulling session (it has curls).
- **Legs Strength + Foot Strength** — squat 5×6 (back squat where the gym has a barbell, goblet squat where it has only dumbbells — the equipment decides, so at a given gym it is always the same lift and its load can progress), Romanian deadlift 4×6 and a single-leg exercise 3×8 per leg (reverse lunge in Base and Power Endurance, Bulgarian split squat in the other phases) at RIR 1-2 (loads from your training loads), the cable woodchop 3×8 per side (Pallof press where there is only a band), a hollow hold (with a recent strength test: your ab-wheel level instead) and about 11 min of foot strength: toe flexor presses and big-toe calf raises on an edge. The app orders the exercises with its usual sequence, so the light calf raise can come before the squat. Keep heavy legs out of the 48 h before a limit or outdoor day.

The two treadmill sessions need **Treadmill** ticked in the gym's equipment (Settings → Equipment); without it the 4x4 intervals are never prescribed, and if you add the HIIT session anyway at a gym without a treadmill it shows up empty (warm-up only) instead of quietly turning into an easy walk. These five sessions are only offered for you to add: the planner does not schedule them on its own — unless you set up complementary slots (above), where it fills them from your rotation.

Supplementary sessions count as an active training day for adherence and their load counts toward your weekly total. They do not trigger replanning or macrocycle adaptation.

### Free Session

You can also add a free session from Quick-Add. See [Section 11](#11-free-sessions).

---

## 10. Replanning Your Week

The **Replan Dialog** lets you make changes to your weekly plan without regenerating everything. Access it from the **Week** view by tapping a day.

**What you can do:**

- **Change location**: Switch a day from home to gym, gym to outdoor, etc. A session that needs equipment the new place lacks is replaced by one that keeps its training stimulus: the same key stimulus if the new place offers it, else the same load (a rope evening moved to a boulder gym stays a climbing evening — projecting becomes limit bouldering, try-hard becomes technique). Moved home, a climbing evening becomes the finger or strength session your week still needs (max hangs, or max hangs + weighted pull-ups when both are owed), else a strength maintenance session (sub-max hangs, a few heavy pull-ups, core); only without a hangboard at home, or in a deload week, does it become a conditioning session as before. Projecting and try-hard cannot follow you to a boulder-only gym (no boulder session trains them): like any key session you lose, the app looks for another day for it. A test is never swapped for a training session: the weighted pull-up test moved to a gym without weights still becomes a conditioning session. The combined max hang + pull-up test moved to a gym (or home) with a hangboard but no weights keeps its max hang: the pull-up test waits for its next turn (the test card no longer shows it as planned for that day). Moving to home checks the home equipment you saved in Settings. The change stays when the week is rebuilt (see *Regenerating Your Plan*). The coach can change the place of one slot only (e.g. the evening); from the app the whole day moves.
- **Change intent**: Override what kind of session you want (e.g., strength, endurance, technique, projecting, rest, recovery, power endurance, or "hard" for auto-select)
- **Go outdoor**: Switch to an outdoor intent (easy outdoor, projecting, volume routes, boulder outdoor). The dialog asks **where**: pick one of your saved spots, or add a new one inline. Apply stays disabled until you choose — the crag name is what the Coach geocodes to give you the weather for that day, so it can't be guessed from the intent.
- **Rest**: Set the intent to "Rest" to replace a session with rest (the other sessions of the day stay — remove them too for a full rest day)

Changing a day's intent replaces **one session**: the one you opened the dialog from, or — when you replan a whole day — the app's evening session (or the app's only session of the day). A session you put there yourself (custom, coach, quick-add, a session you moved) is never replaced this way: the new one is added next to it. **Skip day** clears every session the app planned that day (lunch included) and leaves one recovery session; what you added yourself and what you already did stay. The other sessions of that day stay, and so does every other day of the week: the replanner no longer eases the following days, and a finger session you lose this way is not moved to another day. If the new session breaks a recovery rule — including two hard days in a row because of a session you added or changed — you get a recovery alert instead. Going outdoor clears the app's sessions of that day but keeps the ones you added yourself. It uses 8 indoor intents and 4 outdoor intents to handle all scenarios.

**Skipping a session** is always OK. The system is designed for real life. Skipping doesn't break anything — the plan adapts. Don't add make-up sessions to "compensate" — that leads to overtraining.

### Recovery alerts

When you change the plan yourself — quick-add, replan a day, move a session, add a custom or coach session, change gym, log an outdoor day — the app never rewrites anything you did not touch, not even its own sessions next to yours. It checks the week instead and tells you what the recovery rules object to:

- **Finger gap** — two hard finger sessions closer than the recovery gap (48 hours, more with slower recovery), Sunday of the previous week included. Hard here means max hangs, limit, board or campus work, but also repeaters and intermittent hangs worked close to failure.
- **Light finger work too close** — a light finger session (easy hangs at 50 % of your max or less, never close to failure: ramp-ups, bar dead hangs, sub-max capacity hangs, the app's Finger Aerobic Base) less than 6 hours from another finger session, or more than two light ones in a day. Light finger work can sit the day after a hard finger day, at lunch before an evening limit session (6 hours), the evening before or the morning after a crag day — not on the crag day itself. A custom session is light or hard according to its exercises; one made only of easy hangs no longer puts "no max finger work" on the days around it.
- **Before a finger test** — finger-hard work in the 72 hours before a max hang test.
- **Heavy pulling** — more than two heavy pulling days (weighted pull-ups at 85 % of your max or more) in 7 days.
- **HIIT next to a max day** — HIIT less than 24 hours before a max finger or pulling session, or on or less than 24 hours before a day at the crag. A lunch 4x4 the day before an evening max session (about 30 hours) is fine, and power endurance does not count as a max session.
- **Hard-day cap** — more hard days in the week than your cap.
- **Before a trip** — a hard session in the no-hard days before a trip.
- **After an outdoor day** — a hard session or hard finger session the day after a day at the crag (light finger work is fine).
- **Finger-hard cap** — more than three finger-hard days in the week (Monday to Sunday). Finger-hard means max hangs and hang tests, limit, board and campus sessions, comp-style boulders at your limit, redpoint attempts on a rope (indoors too) and a hard day at the crag. Repeaters and intermittent hangs below max do not count here (they still need the 48-hour finger gap). The alert sits on the latest finger-hard session past the cap.
- **Max-hang cap** — more than two max-hang days in the week (hang tests included).
- **After a crag block** — after two or more hard days at the crag in a row: the next day should be a true rest day (a lunch extra such as HIIT or legs, or recovery / prehab, is fine), the day after should not be hard, and the next finger session waits 72 hours from the end of the last crag day — after a Saturday-Sunday block, Wednesday evening is fine, Wednesday lunch is not. Only an alert: the week after a crag weekend is not rebuilt.

- **Back-to-back hard days** — a hard session the day after another hard day, when at least one of the two is a session you added or changed.
- **Few rest days** — the week has fewer than two true rest days. A day with only a lunch extra (legs, HIIT, Z2, push) or only recovery / prehab counts as rest; a day at the crag or with another sport does not. This one is about the whole week, not a single session, so it never shows up as a badge on a session or in the toast after an action; the app computes it already and will show it in the week's alerts card with the next app update. Since your training days are yours to choose, a week the app builds on your schedule can carry it too.

**Outdoor days count.** A day at the crag is a hard, finger-loading day for every one of these rules: a finger session the day before it, or within the recovery gap around it, gets a *Finger gap* alert; another hard session the day before it, *Back-to-back hard days*; the day after it, *After an outdoor day*; it counts toward the hard-day cap, toward the 72 hours before a finger test, and as a max day for HIIT. An outdoor day you planned (with a spot, or replanned as outdoor) counts before it happens (the app cannot know yet how hard it will be); if the day goes by and you never complete or log it, it stops counting. A day that is only *available* for outdoor in your schedule is not a crag day until you plan or log one. Once it is done, your route log decides: a day with a route at or above your hard-climb grade (your redpoint minus two grades) counts, an easy day out — every route logged below that grade — does not. A completed outdoor day with no routes logged counts, to be safe. The outdoor day itself never carries the alert (it has no session to change): the alert sits on the session next to it and names the crag.

Alerts are about what can still change: sessions already done, skipped or in the past are counted, never flagged. When the app builds a week on its own, it still follows every one of these rules (the rest-day count excepted: it fills the days you made available). It counts your own sessions and your crag days toward the finger caps without ever moving them: after a weekend at the crag, a week the app builds afterwards keeps Monday free, makes Tuesday easy and puts the next hard finger session on Wednesday evening or later; in a strength week where two crag days already take two of the three finger-hard days, the one left goes to limit bouldering rather than max hangs. A week already built before your crag weekend is not rebuilt: you get the alert instead. Each alert shows with its own title and a line that names the session and the numbers: *Above the weekly finger-hard cap* and *Above the weekly max-hang cap* (how many days the week has and the cap), *Light finger work too close* (the other finger session and the hours to keep between them, or how many light sessions the day holds), and after a crag block the title says which rule the session breaks — *Rest day after a crag block*, *No hard session after a crag block*, *Fingers wait after a crag block* (with the day and hour from which hard finger work is fine again, e.g. Wed 11 Nov, 18:00).

**How they read.** An alert names the sessions by the name you see on the card (your custom sessions by the name you gave them) and the days the way you say them — "Limit casa on Tue 6 Oct loads the fingers the day after Trave on Mon 5 Oct", "within 2 days of the key session on Sun 13 Dec" — never an internal id or a date like 2026-10-06.

**Where you see them.** A session with an alert carries an orange **alert** badge with one line per rule it breaks. Each alert is written once: **This Week** opens with an alerts card that counts every alert of the week, lists in full only the ones no session card shows (a day with no session left, a session already done), and for the others just says on which days' sessions you find them (e.g. *Shown on their sessions below: Sun 13 Dec*). The lunch-rotation rules follow the same rule; complementary slots left free are listed there too. **Today** does the same for the alerts of the day. Right after a quick-add, a replan or a custom session that trips a rule, a short note says so — the session is already in, as you picked it. There is no "Add hard anyway" step any more: nothing is ever eased, so there is nothing to force.

**After a Very Hard or failed session** the app may suggest lightening your next hard session or taking a recovery day. It is only a note (with a shortcut to the session builder): nothing in your plan changes. If you want a lighter session, build it yourself as a custom.

---

## 11. Free Sessions

Free Sessions let you log unstructured climbing — bouldering, board sessions, or route climbing outside the planned training.

### Surfaces

Six surfaces available: Gym Boulder, Kilter Board, MoonBoard, Other Board, Gym Routes (Lead/Top-rope), and Core Circuit. All surfaces are always shown.

### Two Modes

**Template Mode**: Choose a preset and get structure.
- **Volume** — Many problems at moderate grade, moderate rest
- **Projecting** — Few attempts at your limit, long rest
- **Endurance** — Many easy problems, short rest
- **Technique** — Easy problems, focus on movement quality

Each preset shows a **phase compatibility badge** (recommended / caution / not recommended) so you know what fits your current phase. The system computes a target grade based on your max.

**Free Mode**: Just climb and log. You get a phase-appropriate tip and nothing else.

### Logging Climbs

For each climb, you log: grade (Fontainebleau), status (Flash / Sent / Attempted), and number of attempts. For lead routes, additionally: style (Onsight / Flash / Redpoint / Project) and whether you topped out.

### Free boulder sessions as limit sessions

On a boulder surface (gym wall, Kilter, MoonBoard, other board) the summary screen has a
**It was a limit session** switch. A free boulder session counts as this week's **Limit**
key session when you climbed at least **two problems at or above your limit target for
that surface** (sent or tried), or when you turn the switch on. It never changes your
limit target and never feeds the plan's progression — free sessions stay off-plan. Even
when it does not count as a limit session, two or more climbs near your redpoint still
count as a hard finger day for the finger-recovery and test rules. Deleting the free
session removes it from the count.

### Context

When you start a Free Session, the system is context-aware:
- **Planned session not done yet**: It asks if you want to replace it (planned session becomes skipped) or add the free session on top
- **Planned session already done**: Automatically tagged as add-on
- **Rest day / no session**: Standalone

### Load

Free sessions generate a load score based on number of climbs, difficulty relative to your max, and send rate. This load feeds into your weekly total — the planner considers it when planning subsequent days.

### Body Part Training

When you need a strength workout instead of climbing, the **Body Part Training** card in Free Sessions lets you build a quick session in three steps:

1. **Equipment** — Bodyweight, Home (uses your configured gear), a specific Gym, or Show All.
2. **Body parts** — Tap the parts you want to train: fingers, forearms, biceps, triceps, shoulders, back, chest, core, legs, glutes, hips. Parts with no matching exercises for your equipment are greyed out. The live counter updates the estimated duration as you select.
3. **Preview & Start** — Review the generated exercises grouped by body part (two exercises per part, with warmup and optional mobility cooldown). "Start now" inserts the session into today's plan and opens the guided runner. The session you start is exactly the one in the preview: the same choices on the same day always give the same exercises (opening the preview again does not reshuffle them); another day can pick different ones.

The session uses resolver-light prescriptions (sets, reps, rest, loads from your working loads / hangboard baseline when available). Completion updates your working loads but doesn't drive closed-loop progression — this keeps ad-hoc strength days from skewing the long-term plan.

### Stretching & Mobility

The **Stretching & Mobility** card in Free Sessions works like the Core Circuit: you set the parameters, the app builds and runs the session for you. It draws from a pool of 35 stretches and self-massage releases across 11 body regions, and is designed for post-session and rest-day use — not as a warm-up.

- **Setup** — tap the body regions you want to work on (as many as you like), set the total duration (5–45 min), the pace (Quick / Standard / Deep — how long each hold lasts) and the rest between steps. A live counter shows how many stretches fit your time.
- **Guided flow** — the app picks the stretches (releases first — roll first, stretch second — then holds by priority, balanced across your selected regions) and runs them in a fullscreen auto-advancing timer with sound cues and voice prompts, exactly like the Core Circuit. Every stretch shows an illustration of the position (mirrored for the left side), except four whose drawing showed a different position and was removed: sleeper stretch, pigeon pose, wall soleus stretch and thread the needle. Those show the body-region outline instead. Per-side stretches sequence left → switch → right automatically. Use the arrows to skip or redo a step, tap anywhere to pause.
- **Forearm protection** — if you still have a climbing session planned today, forearm-flexor stretches are automatically left out of the flow (static finger-flexor stretching can reduce grip strength for up to an hour). The setup screen tells you what was skipped and why.
- **No training load** — mobility sessions are logged in your history but always count as zero load: stretching is recovery, and it will never inflate your weekly load numbers.

### Session Builder

Reached from **Free Sessions**, the Session Builder is for a workout you want to keep and repeat — as opposed to Body Part Training, which generates one on the spot and forgets it.

- **Build it** — give the session a name, then pick exercises from the full catalog (searchable and filterable) and set sets, reps and rest for each. Warm-up and cool-down blocks are resolved for you into concrete exercises, so you don't have to design them.
- **Harder bodyweight levels and technique drills** — the catalog also holds exercises that the planner never picks on its own and that you only find here: the steps of the bodyweight progressions (tuck → straddle L-sit → V-sit, ring fallouts and standing rollouts, dragon flag from the tuck negative, advanced-tuck and full front lever, Copenhagen variations, ring dips, pistol squats, Nordic curls…), technique and try-hard drills with a single number to track (glued feet on the board, the three-way position menu, the three-attempt comp, no-take leading, the three-step fall ladder, the pre-attempt routine) and a pocket warm-up on the hangboard's 2- and 3-finger pockets (submaximal, feet supported — never a gym mono). Each one says in its cues how to make it harder and what to measure.
- **Progress or Fixed (bodyweight levels)** — when an exercise is a step of a bodyweight progression (L-sit → V-sit, toes to bar, rollouts, front lever, Copenhagen, push-ups, dips, pistols, Nordics…), its editor shows **Progress / Fixed**. *Progress* (the default for new rows) means: if you have a recent strength test, the app sets the sets and reps from **your level on that ladder** on the day you play the session, and the card shows *Level 4/6 · Straddle L-sit · 3x20 s*. When you have done the top of the band enough times, the session shows **"Ready for V-sit 45°: switch?"** — nothing changes until you tap **Switch** (the row is rewritten for the next times; past sessions never change). **Stay** keeps you where you are. *Fixed* keeps exactly the sets and reps you typed. Rows saved before this feature are *Fixed* until you change them.
- **Save it** — your custom sessions are stored on your account and listed on the builder's home screen. Open one to view it read-only, edit it, or delete it. If you tap back with unsaved changes, the builder asks before discarding them.
- **Read the load** — the header shows the session's estimated load score and duration as you add exercises, using the same formula the engine uses for a planned session.
- **Run it** — tap **Start** on a saved session (in My Sessions, or on its preview page): it is added to today's plan in the first free slot, like the Coach's "Add to today & run", and the guided runner opens with the timer, the load fields and the per-exercise cues. An exercise with a rest between reps (for example 3 attempts 3 minutes apart) runs one rep at a time: **Done rep**, the rest counts down, then **Next rep**. If it is already on today's plan it just starts; if today is full the app tells you instead of adding it. Tapping the session's name opens a read-only preview. On the completion screen an exercise you ran to its last set is saved as done; one you left with **Skip exercise** before its last set keeps the sets you did but is *not done*; one skipped with no set done shows **Skipped**, with no load field and no rating, and is saved as not done with no load: it changes nothing in your progression.
- **Edit it** — the list is split into Warm-up, Main and Cool-down; tap a row to edit it (the arrows reorder within its group). The −/+ steppers also accept a typed value, and a bar at the bottom keeps the estimated time, load and Save always in view. Removing an exercise can be undone from the toast.

Exercises that are performed **one side at a time** — Copenhagen plank, Pallof press, side-lying hip abduction and the like — are labelled **"per side"** wherever they appear, and the runner walks you through both: it counts a RIGHT bout and a LEFT bout for each prescribed set, showing which side you're on. So "3×20s" means three sets on each side, and the session's estimated duration accounts for all six. Between the two sides of a set there is only a short **Switch side** countdown (15 s, never longer than the set rest); the full rest comes after the LEFT side. On a timed exercise (plank, hang) the other side starts on its own when the switch ends; on a rep-based one (split squat, one-arm pull-up) it waits for your tap, so you start when you're ready. Loading-pin lifts work the same way now: right hand, left hand, then the rest.

**L-sit on parallel bars** — where the gym lists *Parallel bars* in its equipment (Settings → Equipment), the lunches use the L-sit on the bars instead of the floor one: half of your longest hold, 10-30 s. At 3×30 s the app adds 2 kg of ankle weights (total, 1 kg per leg) and restarts from 20 s. Gyms without bars keep the floor L-sit.

**How a bodyweight level moves** (athletes with a recent strength test only — everyone else keeps the catalog doses): the label you give after the exercise moves the target inside its band (*ok* one step up — one rep, or 5 s, 2 s on the levers —, *easy* two, *very easy* three, *hard* one down, *very hard* two down); an exercise you did without rating it counts as *ok*, one you skipped changes nothing. A family you have never saved starts from the dose your last session of it would give (+ its steps; your whole history of the last four months counts, never the bottom of the range when a dose is known). If you enter the optional **clean reps / seconds held on your weakest set**, that number is the base and the label only adjusts it. Two *very hard* in a row drop one level. Harder skills (front lever from the advanced tuck, dragon flag, standing rollouts, Copenhagen long, ring dips, one-arm work) need **two** sessions at the top before moving up — an *ok* (or no rating) at the top counts, a *very easy* at the top moves you up at once — and a session only counts once you have actually done the top of the band (a *very easy* one step below it takes you to the top, not to the next level). At the last level of a family that has a loaded version (weighted L-sit, weighted side plank, weighted push-up, back extension, weighted hanging leg raise) the message tells you to move on to it and with how many kg to start; a slower eccentric or added kg prescribed at the last level shows up on the exercise card. After a break of more than four months (two for skills) you restart one level lower — or, in a custom session that keeps your old level, at the bottom of its band. The same holds in planned sessions: when the block cannot take the lower level (the ring push-up of the push lunch, where the floor push-up is not offered in that phase), you keep your level at the bottom of its band, and your feedback moves the ladder again. In the deload phase doses are frozen with one set fewer. In the performance phase the sets are full and you keep moving up; only the hanging and heavy-pull levels (front lever, toes to bar, windshield wipers, the hardest pulls) keep climbing inside their range and wait for the next cycle to change level. Lower-back levels (standing rollouts, straddle/full dragon flag, weighted hollow) are never assigned automatically — but if you set one yourself in Settings, planned sessions respect it. Recovery and deload sessions keep their own light doses. In planned sessions the engine itself puts you on your level and moves you up; after each session a short message tells you what changes next time ("Next time: 3x25 s", "Promoted: …"). In the catalog lunches (arms, HIIT, legs, push) the floor core is your own level too — L-sit, ab-wheel rollout, Copenhagen — instead of the fixed hollow hold and side plank; on the HIIT day the lateral exercise is one level below yours, at the top of its range. Technique: on the feet drills you can enter the **foot readjustments on your sample problem**, on the fall ladder your **max fear (0-10)** (asked only on the drills of your current feet level) — two clean sessions move you one step up the feet (P1-P4) or falls (F1-F3) ladder.

Custom sessions sit **outside the macrocycle**: running one logs the work and updates your working loads, but it does not feed the closed loop or alter your planned progression.

Max hangs and weighted pull-ups / chin-ups in a custom session are **recalculated on the day you play it** (see *Max hangs and weighted pull-ups* in §5), so a session saved weeks ago never replays a stale weight. To keep your own weight instead, open the exercise in the builder and pick **Fixed kg**.

---

## 12. Confirming Next Week's Availability

Your default availability (days, locations, time slots) is set in **Settings**. But real life changes week to week.

**Training twice in a day (split training)**: if you tick more than one time slot on the same day — say lunch at home and evening at the gym — Settings shows a second slider, **Sessions per week**. Leave it alone and nothing changes: you get one session per training day, as before. Raise it and the planner fills those extra slots, typically with a complementary session at lunch and your climbing in the evening. The extra sessions are never hard ones, and your cap on hard days per week still holds — that cap is what protects recovery, and split training does not touch it.

**Weekly Override**: From the **Week** view, you can override availability for any upcoming week. Tap the availability section to:

- Toggle days on/off
- Change location for specific days (gym, home, outdoor)
- Select which gym for each day

Overrides are temporary — they only apply to that specific week. Your default settings remain unchanged. The planner merges the override into your availability before generating that week's plan.

**Plan your week banner (Today page)**: a shortcut appears on Sundays and Mondays only.
- **Sunday** → adjusts the **upcoming** week (Mon–Sun starting tomorrow).
- **Monday** → adjusts the **current** week (the Monday you're on), as long as no session has been logged yet.
- Once any session is marked done in the current week, the banner is hidden — partial-week edits go through the per-day **Replan** dialog instead.
- Tue–Sat: the banner is hidden; use Replan for individual days.

---

## 13. Locations & Equipment

The plan is built around **what equipment you have**, not where you are. Each location (gym, home) has a set of equipment, and each session requires specific equipment. The planner only assigns sessions you can actually do.

### Setting Up

In **Settings → Locations**, configure:

- Your gym(s): name + available equipment (hangboard, campus board, pull-up bar, weights, kettlebell, bench, etc.)
- Your home setup: what equipment you have at home (hangboard, pull-up bar, weights, etc.)
- Homewall: if you have a homewall at home, boulder sessions become available for home days

### How It Works

When the planner builds your week, it checks each day's location and available equipment, then selects only sessions whose `required_equipment` is a subset of what you have. If your home gym only has a hangboard and pull-up bar, you won't get sessions that require a campus board or weight bench at home.

**The location you set for a day is binding.** If a day is marked "home", the planner keeps it at home rather than sending you to the gym — even if that means a lighter session. The one exception is when home isn't somewhere you can train at all (you've turned off the home setup, or listed no equipment there): in that case a home day falls back to your gym instead of leaving the day empty.

### Non-Standard Equipment

If you have equipment that's not in the standard list (e.g., a specific training board, a crack machine, custom setup), contact us at **[your email]** and we'll evaluate adding it to the catalog so the engine can prescribe exercises for it.

---

## 14. Outdoor Sessions

Outdoor climbing is tracked separately from indoor training.

### A planned crag day counts

A crag day you put on the plan counts as one of the week's **hard, finger-loading days**: when the week is recalculated, the plan keeps hard and finger sessions away from the day before and the day after, and counts the crag day in your weekly limit of hard days. With a low limit, a test or a hard session may move to another week to make room for the day out. A planned crag day that has passed without being completed does not count — you did not go.

### Setting Up Spots

In **Settings → Outdoor Spots**, add your regular crags with:
- Name
- Discipline (lead, boulder, or both)
- Typical days you visit

### Logging

Start an **Outdoor Session** for a live, timed day (or use **Quick log** for a no-timer entry). As you climb, log each route with one tap:
- **Sent** / **Fell / try** are the two primary buttons; on a rope a third one, **A0**, logs a try where you reached the top pulling on the quickdraws. Above them, on a rope, **Lead | 2nd | TR** says who was on the sharp end for the next try (see *Who led, and A0* below): on 2nd or TR the green **Sent** becomes a blue **Clean (2nd)** / **Clean (TR)**. On a clean **first-try send on lead** you can tag it **Onsight** (no beta) or **Flash** (with beta). A send on lead after more than one attempt is a **Redpoint** automatically.
- **Projecting**: after a **Fell**, the panel stays on the **same route** — the next Sent/Fell logs another attempt on it (no need to re-enter grade or name). Tap **New route** to switch to a different climb; a **Sent** (on any role) or an **A0** closes the project automatically.
- A **rest timer** runs between burns (with the suggested rest beside it). Each logged route shows how long ago your **last try** on it was — tap the card to expand a **per-try breakdown**: `✗ try 1 · rest — · climb 2:41`, `✓ try 2 · rest 14:20`, so you can read the rest and climb progression try after try. Rest is measured across the whole session — if you climb another route in between, that time isn't counted as rest for the next try.
- Optionally tap **Start climb timer** before a burn to time the climb itself — that try then also shows its **climb time**. This is optional; skip it and the climb segment is simply omitted.

**Crags have no signal, and the app assumes it.** Every route you log is written to your phone first and sent to the server after, so nothing depends on the network being there at the moment you tap. If you're offline you can still **start** the session (the strategy simply doesn't load — it's advice, not a requirement), log the whole day, and close it: an amber line tells you it's saved on the device and will sync when you're back online. Reopening the day — after a refresh, a crash, or a flat battery — brings back the session with every route you logged. Finish the session normally; it uploads by itself the next time you have a connection.

A live **weather widget** shows conditions for the day, rated by a **friction score** (0–100) into four bands — **PRIME / GOOD / OK / POOR** — with a plain-language verdict (e.g. "Conditions are prime — go send your project."). When a later part of the day scores clearly better, a **best window** line tells you when (e.g. "Peak conditions from 19:00 — temp drops to 17°C"). Tap to expand the metrics — each one carries a small tag that says what it means for friction (e.g. **dew spread** "15° below air — prime friction", humidity "dry air", wind "helps drying"). The same card appears on the Today page and on outdoor days. The first time, the Today page shows a small **"Show outdoor conditions"** button instead — tap it to grant location access; once granted, the widget loads automatically from then on.

**Heat is treated as a limiter, not as dry air.** Above about 26 °C the score is capped and keeps falling as it gets hotter, so a 34 °C afternoon never rates better than a 26 °C morning just because the air dried out; from 28 °C the band is at most **OK**, and from 32 °C it is **POOR**. For the same reason the **best window** never points you at an hour hotter than the one you're in — on a hot day it will simply stay silent unless the evening genuinely cools down. On a cold day a warmer later window is still suggested, as before.

**Technique (counts for the key).** Below the routes, an optional box: pick what you measured — **Foot slips per go** (on your project; an average can be decimal, 1.5 or 1,5) or **Foot readjustments on a sample pitch** — type the number (0-30) and, if you want, the route or pitch. With it, the crag day ticks the week's technique key (see *Key sessions* in §3); without it, it does not. One per crag. When you edit the log the box shows what you saved; set it back to **Not measured** to remove it.

Outdoor sessions appear in your weekly timeline. The planner knows about your outdoor days (if you've set them in availability) and plans around them — no indoor sessions are scheduled on outdoor days.

### Who led, and A0

Each try can say **who was on the sharp end**: **Lead** (you led it — the default), **2nd** (you seconded it, e.g. the pitches your partner led on a multi-pitch) or **TR** (top-rope). Each try also has a result: **Sent**, **Fell**, **Top w/ rests** (to the top resting on the rope) or **A0** (to the top pulling on the quickdraws — not free). A0 exists only on a rope, never on a boulder: if a boulder problem arrives with a role or an A0, it is saved as a plain try and an A0 as a fall.

- **Only a lead send is a send.** Your sent %, hardest send, grade progression, the weekly report's sends, the milestones (new hardest grade, first onsight) and the onsight card count only routes you **sent on lead**.
- A clean ascent on second or top-rope shows as **Second clean** / **TR clean**, in blue — never green, never a send, never a milestone, never onsight evidence. The weekly report counts these routes separately ("3 clean on second/top-rope"), so a multi-pitch climbed on alternate leads doesn't read as six failures. A route you seconded first and led later is a redpoint, not an onsight.
- **A0** is shown in amber, next to *Top w/ rests*: you reached the top, but not free.
- **Load:** a try on second or top-rope weighs a bit less than the same pitch on lead (×0.85: no clipping, no run-out, no fall exposure); it still counts fully as volume. An A0 try weighs like any other try. Days logged before this change keep exactly the same load.
- Your **hard days** don't change: a route at your hard grade loads the fingers on top-rope as much as on lead, so it still counts as a hard, finger-loading day for the plan.
- Long routes: log **one route per pitch** ("Cancer – L1", "Cancer – L2", …), each with its own grade and role.

**Where you set it.**
- **During the session**, tap **Lead**, **2nd** or **TR** above the big buttons. The choice stays set for every try you log next, including the **+✓ / +✗** on a route's row, until you change it — on a multi-pitch climbed on alternate leads, switch it at each pitch. If the app reloads (on iPhone it can, in the background), it picks up from the role of the last try you logged, never silently back to Lead. The **A0** button and the selector don't appear on a boulder.
- **In the log form** (and when you edit a session with the pencil), each try shows a small **L / 2nd / TR** tag before its result: tap the tag to change who led, tap the result to change it — **Sent → Fell → A0** on a rope, **Sent ⇄ Fell** on a boulder (a *Top w/ rests* becomes *Fell*, never *Sent*). On a rope a try on second or top-rope shows **Clean** in blue instead of the green **Sent**. A new try (**+**) takes the role of the route's last try. If you switch the session to **boulder**, the roles go and any A0 becomes a Fell.
- Wherever your tries are shown (the day's card on Today and Week, Outdoor History), a clean try on second / top-rope is a **blue** dot or ✓ tagged *2nd* / *TR*, an A0 an **amber** one. In **Outdoor History** a route climbed only on second or top-rope reads **second clean** / **TR clean** (blue) and one climbed only in A0 reads **A0** (amber) — never *onsight*, *flash* or *sent*.

**Editing a session keeps what the form doesn't show.** The day type, the conditions, the saved spot and the other details the edit form doesn't display stay as they were when you save an edit (before, an edit could silently drop them). Emptying the notes box does clear the notes.

**Multiple crags in one day:** if you climb at more than one crag on the same date (a multi-sector day), Today/Week shows both names joined ("Symplegades - Ourania") — each crag's routes are still logged and kept separate underneath, only the day's label is combined. Editing one crag of such a day never changes the others. On such a day **Edit** first asks **which crag** to open (each with its number of routes), or lets you **Add another crag**.
- **Logging a day that already has a session.** **Log routes** (Today / Week) and **Quick log** (Outdoor History) on a day that already has a log ask first: edit one of the day's crags, or **Add another crag**, which opens an empty log for that day (no crag name filled in). A new log never replaces a crag already logged that day: if you type that crag's name, nothing is saved and the app tells you to open that crag instead.
- **Renaming or adding a crag.** If you change the crag's name while editing a session, the app asks before saving: **Rename** *old* **to** *new* (the same session, under the new name) or **Add** *new* **as another crag** (a second crag of that day, saved with only what you added in the form: the routes you added, and the duration and notes if you changed them; the first crag keeps its own routes, notes and duration and stays exactly as it was — the dialog says what goes where). You can also add a second crag this way, from inside an edit: type the other crag's name, add its routes below the ones already listed (those stay with the first crag), and choose **Add** — but **Add another crag** in the crag choice above is simpler. *Add* refuses a crag that is already logged that day rather than replace it. **Start Outdoor Session** still works for a second crag today.
- **A second session at the same crag.** A live session at a crag already logged that day — the afternoon after the morning, or a session you closed too early and opened again after **Undo completion** — is added to that crag's log when you finish it: nothing logged before is replaced. A route you had already tried that day keeps all its tries together, so a fall in the morning and a send in the afternoon is one redpoint, not a fall and a flash. A route you onsighted or flashed (or sent first go) in the morning stays exactly that, and climbing it again later shows as a separate *repeat*. Routes left unnamed («route 1», «problem 1»…) are never taken for one another. The two durations add up and the notes are kept one after the other. A session saved twice (no signal, then synced) is added only once. The **Log routes** form still refuses a new log under a crag already logged that day: there, open that crag and edit it.
- **Deleting one crag.** The trash icon in **Outdoor History** deletes only the crag of that row; on a multi-crag day the others stay, and the day on Today / Week drops that crag's name and its load (the day's load is what is left). Renaming a crag replaces its name in the day's label too.
- A session's **date** is locked in the edit form: to move a session, delete it and log it again on the right day.

### Plan for the day (grades and rests)

An outdoor day on Today or Week carries a **plan**: the pitches to climb, in order, each with an **absolute grade, how many burns, and how long to rest afterwards**.

Tap the kind of day you're having — **Onsight**, **Project**, **Volume** or **Scout** — and the plan is generated from *your* grades, taken from the onsight and redpoint you recorded (if you've only recorded a redpoint, the onsight is estimated one number grade below it). An onsight day for a 7a+ onsight / 8a+ redpoint climber comes out as 6a → 6b+ → 7a → 7a+ → 7b (two burns) → 7a → 6b.

The rests are the part worth reading. On an onsight day the closing pitch gets a deliberately **short** rest — climbing it already pumped is the point, and it's the number most people get wrong when they're tired.

Everything is editable: the pencil opens the list, where you can change any grade, burn count or rest, add pitches and delete them. Once you've edited it by hand the plan is marked **Edited**, and regenerating asks before overwriting your version. Completed outdoor days show their plan read-only — like every past session, they can't be changed.

### Your onsight, from your log

If your outdoor log shows harder onsights than the one you declared, **Settings**
shows a card: *"Your log says onsight 7b"*. It lists the routes behind it — lead
routes you sent in one try the first time they appear in your log — and asks, for
each one, whether it really was **Onsight**, **Flash** or **Worked** (a route you had
tried on a day you never logged looks exactly like an onsight). It takes at least two
onsight or flash routes at that grade, on two different days or at two different
crags. **Confirm** updates your onsight; **Not my onsight** declines that grade for
good — the card stops asking about it (a harder one will still be proposed) and the
routes you marked *Worked* are remembered. A route you mark *Worked* is never counted
again. A route you logged as **onsight** or **flash** counts even if another route
with the same name at that spot came first (generic names like "Tiro 3" repeat). Nothing in your outdoor log is changed — to change a route's style
there, edit the session.

### Stats

The Outdoor page shows: per-spot breakdown, grade histogram, and session history. Tap any session to expand the routes you climbed that day. Send %, top grade, the per-spot and per-session top grades and the grade progression count only sends on lead; a route climbed on top-rope first and led later counts as a redpoint. The **Routes** list can be sorted by hardest grade or most recent, and collapses to the top 10 with a "Show all" toggle. Two charts track your **grade progression** (hardest send per month) and **monthly volume**.

---

### Undoing a completed crag day

**Undo completion** on a completed crag day asks first (*Mark as not done? Your routes stay logged.*) and then only un-ticks the day: the routes, tries and notes you logged stay. Tap **Log routes** to complete it again — the form opens with what you had logged. To delete a day's log for good, use the trash icon on the **Outdoor History** page (one crag at a time).

### Topo & charts (your own route report)

If you keep a route report of your crag days outside the app (the "quaderno": route drawings, the day's charts from your watch, beta), it can be copied into your account and opened from the app. A completed crag day it covers shows a **Topo & charts** button next to *Edit*, on the Today and Week pages: it opens the report full screen, on that day, and you scroll it inside. Close it to get back to the card. The same button is on the **Outdoor History** page, on each crag day the report covers. The report is the same page as outside the app — the app draws nothing itself — and it is private to your account. Days the report does not cover, and athletes without a report, see no button.

## 15. Weekly Report

The **Weekly Report** (Reports tab) gives you a snapshot of your training week:

- **Adherence**: How many planned sessions you completed vs. skipped
- **Load**: Total training load for the week (engine sessions + free sessions + supplementary). It counts what you **actually did**: if you skip exercises inside a guided session, only the ones you completed contribute, so a half-done session no longer shows as a full one. It is the same number as the **Load** on the Today and This Week bar.
- **Difficulty Distribution**: How exercises felt across the week (histogram of feedback)
- **Progression Table**: Which exercises progressed, regressed, or stayed flat — by their exercise name, with the unit: "+18 → +16 kg" is weight added to your body (hangs, weighted pull-ups), "30 → 32 kg" the bar or the implement ("kg per dumbbell" for a pair), "kg total" body + added weight, and a grade row shows the grade (boulder grades in your Font / V-scale preference). An increase is green; a decrease is shown in grey, not red — a deload or a performance block lowers loads on purpose.
- **Day by Day**: each day's sessions by the name you see on the Week page — your custom sessions by the name you gave them. A skipped session is listed by its own name (greyed), not as the easy recovery session that stands in for it.
- **Stimulus balance**: for finger strength, boulder power, endurance and complementary work, how many sessions you did this week and how many days since the last one before it. Your **custom sessions count** too, by what is in them (max hangs → finger strength, limit boulders → boulder power + fingers, threshold or ARC climbing → endurance, gym and treadmill work → complementary; warm-ups don't count), and so do your **crag days**: a day of routes counts as endurance, a day of bouldering as boulder power. A warning like "No Endurance training in 30 days" only appears when none of these happened.
- **Free Climbing Summary**: If you had free sessions — number of climbs, max grade, send rate, duration
- **Hardest sends**: your hardest boulder **sent** this week on each surface (Kilter, MoonBoard, spray wall, boulder wall…), with how many sends and your current limit target there. It counts the problems you logged in limit sessions (planned, custom or from the Coach) and the climbs of your free boulder sessions — each climb once. Grades follow your Font / V-scale preference.
- **Month at a glance**: A calendar heatmap at the bottom of the page. Trained days are green (darker = bigger load), and **respected rest days get their own soft green** — recovery counts as a win here, not an empty box. Skipped days stay neutral (no red, ever). Tap any day to open it.

**How to read it**:
- Adherence > 80% is great. Below 60% consistently means the plan might not match your real schedule — adjust your availability.
- Load should trend gradually upward within a phase, with drops during deload. Spikes > 10% week-over-week are a yellow flag.
- If most feedback is "Hard" or "Very Hard", loads will auto-decrease. If most is "Easy", they'll increase. A healthy distribution clusters around "OK".

---

## 16. Tabata Timer

The **Tabata** timer (in the More menu) is a standalone configurable interval timer — use it for any timed protocol, not just Tabata.

**Parameters** (all editable):
- Prepare time (default 10s)
- Work time (default 40s)
- Rest time (default 10s)
- Cycles per set (default 8)
- Sets (default 1)
- Rest between sets (default 60s)
- Cool down (default 0s)

The timer shows total time and intervals computed in real-time. During execution: animated progress ring, phase-colored backgrounds (teal for work, blue for rest), 3-2-1 countdown beeps, and voice encouragement. Expand mode gives you a fullscreen display with large font.

---

## 16b. The Coach (AI Chat)

The **Coach** (in the More menu, or from the card on Today) is a conversational training assistant that knows your plan and your history: your current phase and week, your assessment profile, your test baselines and current working loads, your recent sessions and outdoor logs, the notes you write on an exercise when you log it (last two weeks — "left elbow stiff on the last set" is read and taken into account), and your planned outdoor days and trips. It replies in the language you write in.

It can also pull **real weather** on demand (OpenWeatherMap): just ask. Say "here" (allow location access on the Coach page) for current conditions where you are, or name any crag/city and a day up to 5 ahead — "what conditions will I find at Berdorf on Sunday?" gets a real answer with a friction score and advice. It only checks the weather when your question needs it, and it never invents conditions: if it can't reach the provider it tells you so.

Since A275 it can also answer questions about a **specific time window** and about **daylight** — "what will it be like between 14:00 and 20:00?", "how much light is left?", "which way is the wind coming from?" — because the weather it receives now includes the day hour by hour (in 3-hour steps, in the crag's own local time), sunrise and sunset, and the wind's compass bearing. Those hours are read from the forecast, not estimated: if an hour isn't covered, the Coach says so rather than filling the gap.

Two ways to make it more personal:

- **Notes for your Coach** (Settings): anything it should always keep in mind — fears, schedule constraints, personal goals. It factors them into every answer.
- **Suggested questions**: tap a chip above the message box — they adapt to your week (outdoor day coming up, today's session, current phase).

**What it's good at:**

- "Where am I in my plan? How is it going?"
- "What did I do this week?"
- "I'm climbing outdoors today and it's hot — how should I adapt?"
- "I'm traveling without equipment — what can I do?"
- **"I'm at a regular gym today — build me a session."** The Coach composes a structured strength/antagonist session (warm-up → main blocks → optional core/prehab) from real catalog exercises, adapted to your current phase and the rest of your week. Every exercise that takes a weight always shows a kg field you can log into — even the first time (it just starts empty). For finger/hangboard and weighted pull-up work it pre-fills a starting weight derived from your test max; otherwise it shows your last-logged weight, and never an invented number. The composed session appears as a **card in the chat with one button, "Add to today & run"** — tap it and the Coach adds it to today as an off-plan session and opens the guided player so you can run and log it. It never touches your planned training: it drops into the first free slot of the day (evening, then morning, then lunch), and if all three are already taken it tells you the day is full instead of failing silently. (The AI only reads your request and picks the shape; a deterministic engine chooses the exercises and loads.) Ask it for an alternative when you don't feel like the planned session and it'll weigh what you want against what the plan needs. **Name specific muscles** ("chest, abs and triceps" / "just biceps") and the session is built around exactly those — no unrelated squats or rows padded in. You can also name a **movement** rather than a muscle: lock-offs, pull-ups, hangs, or **handstand work** each map to their own focus, so "45 minutes of lock-offs" gets you actual lock-offs and "handstand practice" gets the real progression — frog stand, wall walk-up, kick-ups, chest-to-wall toe pulls, shoulder shrugs and pike push-ups — rather than generic pulling. If you ask for **two sessions in one message** (e.g. one at the gym at lunch and another at home tonight), the Coach builds the sooner one and tells you so plainly, inviting you to ask again for the other — it never silently drops the second. Short follow-ups work too: if the Coach offers to build something and you answer **"yes"/"sì"** (or "create it", "redo it shorter"), that goes straight to the builder. The card **stays in your chat history** — reload the app and it's still there, button included. A limit-bouldering line on the card shows **today's limit target** (e.g. "limit 7A+–7B · Kilter") — the same one the player will show when you tap the button. A card composed for an earlier day is marked **"Composed for <date>"** and no longer offers "Add to today & run" — its loads were worked out for that day. Tap **Ask again for today** to send the same request again and get a fresh session for today. The chat is split by day (Today, Yesterday, date), and if a message fails to send, your text goes back into the box with a **Retry** button. The session honors the time you asked for (a 60-minute request composes ~60 minutes of work), and if some requested focus has no equipment-compatible exercises where you are, the Coach says so instead of quietly composing less.
- Training-science questions (grounded in the same literature the engine is built on)

**What it will NOT do:**

- **Modify your plan.** The Coach is suggest-only — it can recommend, but every change to your plan goes through the normal app flows (replan, feedback, session edit). The deterministic engine stays in charge.
- **Diagnose injuries.** If you report pain, it will tell you to stop and see a climbing-savvy physiotherapist — by design.
- **Give weight-loss or medical advice.** It redirects you to qualified professionals.

**Limits:** 30 messages per day, subscription required. Conversation history is preserved between visits.

---

## 17. Don't Overtrain — Trust the Process

The biggest risk for motivated climbers isn't under-training — it's doing too much.

**Key principles:**

- **Rest days are training days.** Adaptation happens during recovery, not during the session. The plan includes rest days for a reason.
- **Don't add sessions to "make up" for missed days.** The system already adapts. Adding volume on top of that creates load spikes — the primary injury risk factor.
- **Deload is not optional.** Your body needs a full deload week to consolidate gains. Skipping deload leads to plateau or injury.
- **Follow the phase.** If you're in Base phase and the climbing feels easy, that's correct. Adding limit bouldering because you're bored defeats the purpose of the phase.
- **Weekly volume increases should stay under 10%.** Keep an eye on your weekly report — if you're adding free sessions and supplementary work on top of the plan, you can exceed safe thresholds.
- **If you feel consistently beaten up**, check your feedback — are you being honest? Honest "Very Hard" feedback will trigger the system to reduce loads.

**Signs you might be overreaching:**
- Performance declining over 2+ weeks
- Sessions feeling consistently harder than expected
- Completing fewer sessions than usual
- General fatigue that doesn't resolve with a rest day

If this happens, give honest feedback ("Hard" / "Very Hard") and the closed-loop system will reduce your loads automatically. Consider taking an extra rest day or moving your deload forward.

---

## 18. Backup & Recovery

### Getting back in

Your account is tied to the email address you signed up with, and your training data lives on the server — not on the phone. If you reinstall the app, switch device, or the iOS PWA clears its local data, **sign in with the same email** and everything is there.

### Using the app on two devices

Your plan is saved on the server, and every change you make (done, skip, move, swap, add, edit an exercise) is checked against the latest version. If the plan changed on another device — or the app rebuilt your week after you changed your availability — since this screen loaded, the change is **not** saved over the newer plan: the week reloads and a message says *"The plan was updated — reloaded"*. Marking a session done or skipped (when it is still open in the latest plan) and saving an outdoor pitch plan are re-applied automatically; for anything else, check the reloaded week and redo the change.

> **Note (2026-08-02):** earlier versions of this guide described a `CLIMB-XXXX-XXXX` recovery code stored in Settings. That flow was replaced by email sign-in; B320 removed the last leftovers of it (the welcome-screen link and the page behind it). If you are locked out, sign in with your original email — or restore from the export file below.

### "I tap Sign in and nothing happens"

Sign-in is handled by an external service on `clerk.climbagent.app`. Some
networks never reach it: corporate Wi-Fi and VPNs that block unknown
subdomains, and privacy extensions whose blocklists match on `clerk`. When that
happens the sign-in page now says so instead of sitting blank (B339).

To confirm it is the network and not the app, open
`https://clerk.climbagent.app/v1/environment` in the same browser. If it returns
JSON, the block is elsewhere; if it fails, try mobile data, another browser, or
pausing the extension.

### Export / Import

In **Settings**, you can:
- **Export**: Download your full training state as a JSON file. Use this as a backup.
- **Import**: Upload a previously exported state to restore your data.

---

## 18b. Subscription & Free Trial

> **If billing is paused, none of this applies.** When **Settings → Subscription** reads **Free**, the app is free for everyone: nothing to pay, nothing to manage, no trial counting down, and no training action can lock. The rest of this section describes how it works when billing is switched back on.

Your first 15 days are a **free trial — no card required**. It starts automatically the moment you finish onboarding: you land on Today with the trial already running, nothing to click.

- While trialing, a banner shows how many days remain. If you haven't added a payment method, the banner offers **Add payment method** — it opens Stripe's secure billing portal.
- If the trial ends **without** a card on file, nothing is charged: access to training actions simply locks, and you can subscribe whenever you're ready. **Your training data is safe** — plans, history, and logs are all preserved.
- If the trial ends **with** a card on file, the subscription starts automatically. Cancel anytime from **Settings → Manage subscription**.
- The free trial is one per account. If yours has already ended, subscribing restarts access immediately (billed from day one).

---

## 19. Need Help?

- **Equipment requests**: If you have non-standard equipment you'd like integrated into your plan, email **[your email]** with details.
- **Bug reports**: Use the **What's Next** page to submit feedback, or email directly.
- **Feature requests**: Vote and comment on the **What's Next** page — your input shapes what gets built next.

---

*climb-agent is built on peer-reviewed climbing training science: Hörst, Lattice Training, Eva López, Tyler Nelson, and more. No bro-science. No guessing. Train better, not more.*

# D289-4 fase 2 — registrare il risultato del target (analisi, Fase 1)

Brief: A336 (punto b). **Solo analisi: niente implementato.** Tocca lo schema del log di feedback e, a seconda
dell'opzione, il closed loop: serve l'OK di Daniele prima di scrivere codice (protocollo dei moduli ad alto rischio).

## Il problema

A336 (fase 1) mostra il target del blocco in evidenza sotto la prescrizione (`session_note`, box «Target»). Ma il
risultato non si registra: dopo «Three-Attempt Comp» (1×6, target «6 blocchi un grado sopra il flash, max 3
tentativi») restano le pill di difficoltà e «Add note». «Chiusi 4/6» finisce, se va bene, nella nota libera
(`notes`, max 500 caratteri) e nessuno la legge in forma strutturata. La regola di A293 è «un target misurabile per
blocco tecnica/try-hard»: senza il risultato il cerchio non si chiude.

## Cosa esiste già (verificato nel codice)

| Meccanismo | Dove vive | Cosa registra | Chi lo legge |
|---|---|---|---|
| `notes` per esercizio (B156) | item di `actual.exercise_feedback_v1` | testo libero, troncato a 500 (`feedback.py` ≈ r. 562) | `athlete_context._athlete_notes` (A303), riassunto nel `feedback_log` |
| Misure A295 | stesso item: `last_set_reps`, `hang_margin`, `hang_held_s`, `target_reps` | numeri per la doppia progressione e i max hang | `progression_v1.apply_feedback`, `measured_feedback.sanitize_log_entry` |
| Misure tecnica A298 | stesso item: `sample_readjust` (scale `feet_readjust`), `fear_max` (`fall_ladder`) | un numero per drill, chiesto solo all'atleta testato (`attach_technique_measures`) | `bw_progression.apply_technique_measures` → scala tecnica in `user_state` (closed loop) |
| Limit log A296 | stesso item: `problems[]` `{grade, attempts 1-10, outcome sent\|high_point\|no_progress, sent_on_attempt?}` | problema per problema | `progression_v1` (passo del target limit), `limit_log` (`user_state.limit_log`), `key_sessions_v1` (sessione limit qualificante) |
| Target tecnica outdoor A329 | entry outdoor: `technique_target {metric, value 0-30, sample?}` | un numero per giornata in falesia | `key_sessions_v1._outdoor_technique_days` (credito della chiave tecnica) |
| Try-hard indoor | — | **niente**: la chiave `try_hard` è soddisfatta dalla **presenza** di un drill try-hard in una sessione fatta (`key_sessions_v1`, `session_delivers`) | — |
| Try-hard outdoor | note outdoor col formato `T1 M7 FALL +1` | conteggi SEND/FALL/TAKE/LET_GO | `athlete_context._tryhard` (solo lettura, «A296 will replace this») |

Il catalogo ha già, per `three_attempt_comp`, il campo testuale `measure`: «Sends / attempts; % of non-sends
ending in FALL versus TAKE + LET_GO» — la misura c'è, manca il posto dove scriverla.

## Dove potrebbe vivere il risultato — opzioni

### A. Campo di sola registrazione sull'item di feedback (consigliata come primo passo)

`target_result: {done: int, of: int}` (es. 4 su 6) sull'item di `exercise_feedback_v1`, chiesto **solo** quando la
riga ha un target (`session_note` / override A334 su categoria `technique`), con uno stepper «Sent __ / 6» accanto
alle pill. `of` precompilato dalle reps prescritte.

- **Schema**: `resolved_day_log_entry.v1.json` → `$defs.exerciseFeedback` (già `additionalProperties: true`: lo
  schema va aggiornato per documentarlo e validarne i limiti, non per farlo passare). `session_log_entry.v1.json` /
  `exercise_outcome.v1.json` non cambiano (non lo portano).
- **Backend**: `measured_feedback.sanitize_log_entry` (interi 0..30, `done ≤ of`; scarto + warning, mai 4xx, come
  A295/A298); `feedback.py` nessun altro cambio; `adaptive_replan.append_feedback_log` se lo si vuole nel riassunto
  dei 7 log; `athlete_context` (A293) per mostrarlo al coach: sostituisce davvero la lettura delle note `T1 M7…`.
- **Frontend**: `guided-exercise-step.tsx` (input), `app/(guided)/session-builder/[id]/play/page.tsx`
  (`ExerciseFeedbackCard`), `components/training/feedback-dialog.tsx` (segna-fatto senza player), `lib/feedback-items.ts`
  (item), `lib/guided-pending-feedback.ts` (coda offline: il campo deve sopravvivere al replay), `types.ts`
  (`GuidedExercise`), visualizzazione su sessione fatta (`exercise-card.tsx` / `session-card.tsx`, come la riga
  «Treadmill: …» di A332).
- **Closed loop**: **nessuno**. Né `progression_v1` né `closed_loop_v1` né `key_sessions_v1` lo leggono.
- **Test**: nuovo `test_<id>_target_result.py` (sanitize, round-trip del log, `athlete_context`), test vitest su
  input / item / coda offline / feedback-dialog; `test_a295_*` e `test_a298_*` da rileggere per i nomi di campo.
- **Pro**: zero rischio sul piano, dato vero subito, reversibile. **Contro**: il dato non cambia nulla finché un
  brief successivo non lo usa; un'altra misura accanto a quelle A295/A298.

### B. Riusare il limit log A296 (`problems[]`) per i drill try-hard

Il formato problema per problema (`grade`, `attempts`, `outcome`) è esattamente quello della Three-Attempt Comp.

- **Schema**: nessuno nuovo per l'item (`problems` esiste), ma `user_state.limit_log` riceverebbe righe non-limit:
  serve una `source`/`kind` nuova o un filtro, quindi **schema di `user_state` toccato**.
- **Closed loop**: **alto**. Oggi `problems` muove il target limit in `progression_v1` (passo, `qualifies`,
  `best_sent`) e `key_sessions_v1` conta le sessioni limit qualificanti: le righe try-hard (un grado **sopra il
  flash**, non al limite) andrebbero escluse esplicitamente in `progression_v1` e `key_sessions_v1`, altrimenti
  spostano il target limit. Moduli ad alto rischio (`progression_v1.py`).
- **Frontend**: `LimitProblemLogger` esiste già, ma va abilitato su righe non-limit (`log_problems` oggi viene solo
  da `limit_grade_target`).
- **Pro**: dato ricco, UI già fatta. **Contro**: confonde due stimoli diversi nello stesso log; il rischio di
  contaminare il target limit è concreto.

### C. Nuova misura tecnica A298 per i drill try-hard (scala try-hard)

Estendere `technique_measure_kind` con una misura `sends` per `three_attempt_comp` / `no_take_lead_onsight` e, se
si vuole, una scala try-hard in `bw_progression` (come `feet` / `falls`).

- **Schema**: item (`sends`), `user_state.bw_progression.technique.<ladder>` (nuova scala) → **schema di
  `user_state` toccato**; catalogo `bw_ladders.json` (`technique_ladders`).
- **Closed loop**: medio-alto: una scala nuova avanza/arretra in base al numero; il player la chiede solo
  all'atleta testato.
- **Pro**: coerente con feet/falls, stepper già esistente (`STEPPER_MEASURE_FIELD`). **Contro**: una scala try-hard
  va progettata (soglie, livelli) con il coach prima del codice; la «progression» del catalogo («send rate > 50 % →
  grado +1») è già una regola di closed loop da validare.

### D. Target strutturato sulla riga + credito della chiave try-hard solo con risultato (come A329 outdoor)

Il coach scrive il target in forma strutturata sulla riga custom (`target: {metric: sends, of: 6, grade_offset:
+1}`), il player chiede il risultato, e `key_sessions_v1` dà il credito `try_hard` solo con un risultato valido.

- **Schema**: `CustomSessionExerciseEntry` (models.py) + stored custom sessions + righe custom nel week plan;
  item di feedback; `key_status`.
- **Closed loop**: **alto** — cambia quando una chiave è soddisfatta (debito, proposte, riposizionamenti A294).
- **Pro**: chiude davvero il cerchio di A293. **Contro**: il più invasivo; oggi il target è testo libero scritto dal
  coach (climb-coach) — va cambiato anche il runbook di climb-coach.

## Confronto

| | Schema log | Schema user_state | Closed loop | Moduli alto rischio | Sforzo |
|---|---|---|---|---|---|
| A — campo di registrazione | sì (documentato) | no | nessuno | no | S |
| B — limit log | no (campo esiste) | sì (`limit_log`) | alto | `progression_v1`, `key_sessions_v1` | M |
| C — misura/scala A298 | sì | sì (`bw_progression`) | medio-alto | `bw_progression` (+ catalogo) | M |
| D — target strutturato + credito | sì | sì (custom, week plan) | alto | `key_sessions_v1`, custom models | L |

## Raccomandazione

**A adesso, D dopo, solo se il dato serve.** A registra il numero senza toccare il piano, è coerente con le misure
A295/A298 (stesso item, stessa sanitizzazione) e sostituisce la lettura a regex delle note `T1 M7…` in
`athlete_context`. Dopo 4-6 settimane di dati reali si decide con il coach se il credito `try_hard` deve dipendere
dal risultato (D) o se serve una scala (C). B è da scartare: mescola try-hard e limit nello stesso log e rischia di
spostare il target limit.

Domande per Daniele prima della fase 2:

1. Il risultato da registrare è sempre «X su N» (blocchi chiusi / tentativi) o servono metriche diverse per tipo di
   drill (scivolate di piede per la tecnica, come A329)?
2. Va chiesto anche sulle sessioni pianificate con nota fissata (A334) o solo sulle custom con target?
3. Il coach (climb-coach) deve leggerlo da `athlete_context` già alla prima versione?

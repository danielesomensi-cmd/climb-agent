# D291 — Carichi, varietà degli esercizi e cosa legge il coach (audit 2026-12-17)

Sola lettura. Dati: stato prod di Daniele e 16 settimane archiviate (17/08 → 16/12), 109 sessioni fatte
(67 custom, 42 del motore). I log sono stati rigiocati con il codice attuale su copie in memoria; nessuna
scrittura in prod. Richiesta di Daniele (17/12): «i carichi evolvono sempre in modo coerente? c'è
variabilità anche con le custom? il coach di Telegram legge la settimana precedente per garantire
variabilità e salita di carichi e difficoltà?»

**Esito in breve**
- **Carichi:** le regole sono applicate fedelmente (rigioco = working_loads finali uguali per 24/26 esercizi;
  le 2 differenze sono dati), ma alcune regole producono progressioni sbagliate (§1).
- **Varietà:** buona su core, tecnica e mobilità; stretta su trazione, gambe, cardio; i pranzi del motore sono
  copie; il segnale «usati troppo» che guida le custom è saturo (§2).
- **Coach:** vede la settimana scorsa solo come elenco di sessioni; esercizi in dettaglio solo 3 giorni;
  niente storico dei carichi non ancorati; tecnica e try-hard senza dati (§3).

I riferimenti `file:line` sono del 17/12 (main `1ae38157`): **ogni brief li riverifica nella fase 1.**
I numeri di carico sono dati di allenamento, non di salute; nessun dato Garmin qui.

---

## §1 Progressione dei carichi

### D291-01 — Carichi non caricabili su bilanciere e cavi (panca bloccata 4 sedute) · B · P1 · **STOP (`progression_v1`)**
- **Evidenza (verificata):** `bench_press` 18/11 prescritto 80 → «hard» → 78; 26/11, 03/12, 10/12 prescritto
  78, **usato 80** (78 non si carica con dischi standard), «hard» ogni volta, serie 3/5, 4/4 (5 reps su 6),
  4/4, 2/4; il prossimo torna sempre a 78. Sbloccata solo il 14/12, quando Daniele ha scelto da solo 75 (ok).
  Altri carichi non caricabili prescritti: back_squat 68 e 84, romanian_deadlift 70,5, triceps_cable_pushdown 25,5.
- **Causa:** la griglia esiste solo per i manubri (`measured_feedback.py:206`, `progression_v1.py:2675`
  `_dp_step_load`); bilanciere/cavi arrotondano a 0,5 kg (`progression_v1.py:509` `_round_half_step`).
  Nessuna regola per più «hard» consecutivi.
- **Fix proposto:** griglia per attrezzo (bilanciere: passo 2,5 kg sul totale, o 1,25 per lato se ci sono i
  dischi piccoli; cavi: passo della pila, default 2,5/5 kg; macchine idem), applicata sia alla prescrizione sia
  al passo di progressione; un «hard» scende **almeno di un passo della griglia** (mai arrotondato verso il
  carico di prima); 2 «hard» di fila sullo stesso carico → scendi di un altro passo o abbassa le serie.
  Valutare `used_external_load_kg` ≠ prescritto: la progressione parte dal carico usato (oggi sì?), verificare.
- **Test:** sequenza panca 80 hard → 77,5/75 (mai 78); hard ripetuto → scende ancora; manubri invariati (B409).

### D291-02 — Il carico non si riscala quando cambia lo schema di ripetizioni · B · P1 · **STOP (`progression_v1`)**
- **Evidenza:** gli 80 kg di panca nascono dalla custom del 22/10 (3×4, 5 reps all'ultima serie) e sono stati
  riproposti identici nella sessione del motore del 18/11 a **5×6** → hard. Prossimo rischio: back_squat 84 kg
  nato da un 3×5 «easy» (15/12) mentre `legs_maintenance` prescrive 5×6.
- **Causa:** `inject_targets` usa `next_external_load_kg` così com'è (`progression_v1.py:1872`); solo i carichi
  ancorati passano da `rep_factor`.
- **Fix proposto:** salvare nella voce working_loads lo schema (reps target) a cui il carico si riferisce e,
  quando la prescrizione ha un target di ripetizioni diverso, riscalare con la stessa tabella `rep_factor` degli
  ancorati (poi griglia D291-01). Voci vecchie senza schema: usare `dp_target_reps` se c'è.
- **Test:** 80 kg @4 reps → prescrizione a 6 reps ≈ 75; stesso schema = invariato.

### D291-03 — Gli accessori restano fermi con «ok» ripetuti · B · P2 · **STOP (`progression_v1`)**
- **Evidenza:** dal 05/10 106 log con carico: solo 11 hanno le reps dell'ultima serie, 74 sono «ok» o senza voto
  → carico fermo. dumbbell_fly 16 kg da agosto (12 sedute), hammer_curl 20 da novembre, face_pull 15 da
  settembre, edge_calf_raise 0 kg da 9 sedute. Sale solo con «easy» (B344).
- **Fix proposto:** «ok» con tutte le serie fatte per N sedute di fila (N=3) → un passo su (prima reps nel
  `dp_range`, poi carico). Decisione di metodo: chiedere a Daniele N e se vale per tutti gli accessori.
- **Test:** 3 «ok» complete → +1 passo; un «hard» azzera la serie.

### D291-04 — Serie incomplete trattate in modo incoerente · B · P2 · **STOP (`progression_v1`)**
- **Evidenza:** «easy» con serie incomplete e **senza** reps → +5% (pushdown 14/12, 3/4 serie → 25,5;
  single_leg_rdl 26/11, 2/3 → 22). «easy» con reps misurate e serie incomplete → fermo (overhead_press 30/10,
  dumbbell_bench_press 26/10). Chi dà più dati progredisce meno.
- **Causa:** `progression_v1.py:2768` (`sets_ok` usato sul ramo misurato) contro `:2798-2803` (ramo solo voto,
  ignora `sets_ok`).
- **Fix proposto:** una regola sola: serie incomplete = al massimo «hold» su entrambi i rami (salvo
  `completed:false` per scelta, già gestito da B413).

### D291-05 — Scala `push_horizontal` ferma dal 03/08 · B · P2 · (`bw_progression.py`, non STOP ma è chiamato da `apply_feedback`: analisi breve)
- **Evidenza (verificata):** `bw_progression.push_horizontal.last_session_date = 2026-08-03`; il ring_pushup del
  14/12 «easy» non l'ha mossa. La sessione prescrive ring_pushup 3×8 **senza** la dose della scala (che c'era il
  09/11 e il 18/11): il feedback cade in `fixed_dose` (`bw_progression.py:880`) e non si applica mai. Dopo
  120 giorni senza sedute la scala scende di un livello (`bw_progression.py:360`).
- **Fix proposto:** capire perché la riga ring_pushup del pranzo spinta ha perso `bw_ladder`/dose (resolver o
  template `upper_push_arms_lunch`); se l'esercizio è il livello corrente della famiglia, applicare il feedback
  anche senza contesto `engine`/`ladder`. Verificare le altre famiglie con lo stesso schema.
- **Test:** ring_pushup del pranzo spinta con «easy» → la scala si muove.

### D291-06 — `suitcase_carry` +25% con un solo «easy» · B · P3 · catalogo/`progression_v1`
- **Evidenza:** `total_load` (corpo + attrezzo): la percentuale sul totale porta l'attrezzo da 34 a 42,5 kg
  (`progression_v1.py:3066`, `exercises.json:4027`). Prescritto il 23/11, non fatto.
- **Fix proposto:** per i `total_load` il passo si calcola sull'attrezzo, non sul totale (o passo fisso).

### D291-07 — Log mai arrivati ai working_loads · dati · P3 · prod-write (dry run + OK di Daniele)
- leg_curl 40 kg «easy» del 30/11 (sostituzione aggiunta dal coach): nessuna voce in working_loads.
- Panca 70 kg del 09/11: corretta a mano dopo l'incidente B425 ma mai applicata, per questo il 18/11 si è
  ripartiti da 80 (vedi D291-02).
- single_leg_calf_raise 05/10: il log ha il peso corporeo come carico esterno (working_loads già a 0, ma un
  rigioco B413 lo riporterebbe). Correggere il log.

**Atteso, non difetti:** trazioni zavorrate e max hang al tetto strutturale da metà novembre (+31,5 / ~+30 kg):
il massimale ufficiale è del 24/09 (rinviato al 2027-01-19), per salire serve il retest o il margine registrato
(A302). RDL 64 → 100 kg (12/11) è una scelta di Daniele, seguita correttamente. Griglia 2 kg dei manubri
leggeri (B409): «hard» = −10/−11%, «easy» sulle alzate 6 → 8 = +33% — da sapere, non da cambiare ora.

---

## §2 Varietà degli esercizi

Ultime 8 settimane (61 sedute, 32 custom): core 16 esercizi distinti (ok), spinta 9 (bench_press e
dumbbell_fly nel 40% delle sedute di spinta), **trazione 3**, gambe 10 (bulgarian_split_squat in 8 sedute gambe
su 9), cardio 3 (treadmill_hiit_4x4 64%), tecnica 7 (no_readjust_drill 46%).

### D291-08 — «Varietà» di `athlete_context` è satura e non guida niente · A · P1 · nessun modulo STOP
- **Evidenza:** oggi segnala **15 gruppi** «usati troppo», compresi esercizi fissi per progressione
  (bench_press, split_squat, overhead_press, pullup_variants, gym_limit_bouldering); i gruppi sono grossolani
  (core_compression ne raggruppa 15). Finestra 3 settimane, soglia assoluta 3×
  (`backend/engine/athlete_context.py:128-131`, `:1070-1118`; filtro solo warm-up/mobilità `:1111-1112`).
- **Fix proposto:** escludere ancorati e blocchi «same movement» del motore; soglia relativa per categoria;
  stampare per categoria i 3 esercizi compatibili con l'attrezzatura **meno usati** (alternativa concreta).
  Il `--simulate` avvisa «stesso accessorio dell'ultima seduta dello stesso tipo».

### D291-09 — Pranzi del motore identici ogni volta · C · P2 · catalogo (passa dal resolver: verificare)
- **Evidenza:** `arms_shoulders_handstand_lunch` stessi 8 esercizi nelle ultime 4 volte (13/11 → 16/12);
  `upper_push_arms_lunch` 3/3 identico salvo un core. Voluto («the same movement every time», 7 template).
- **Fix proposto:** principale fisso (progressione), 1-2 accessori a rotazione **per fase** (tricipite, bicipite,
  monopodalico) con priorità per fase.

### D291-10 — Push-up fisso nell'antagonista: prescritto 14 volte, fatto 1 · C · P2 · catalogo
- **Evidenza:** il blocco `antagonist_prehab` mette `pushup` in ogni seduta di arrampicata
  (strength_long, limit_boulder_gym, route_endurance_gym…); gli accessori in coda alle sedute del motore sono
  completati circa al 50%.
- **Fix proposto:** `ab` dalla spinta a corpo libero (ring_pushup, pike_pushup, dip) o salto se c'è un pranzo
  di spinta entro 48 h.

### D291-11 — Core `ab` del motore: 2 esercizi per fase · A · P3 · **STOP (`resolve_session`)**
- **Evidenza:** Daniele ha i test validi, quindi i blocchi a rotazione ignorano lo storico
  (`resolve_session.py:938-950`); il tipo `ab` alterna 2 esercizi per fase (`phase_anchor.py:15-22`, `:755`);
  `ladder_pin` restringe ancora (`arms_shoulders_handstand_lunch.json:281,318`).
- **Fix proposto:** pool 3-4 per fase in `phase_anchor.select_from_pool`.

### D291-12 — La recency del resolver legge la prescrizione, non il fatto · B · P3 · **STOP (`resolve_session`)**
- **Evidenza:** `resolve_session.py:1202`: un push-up prescritto e saltato conta come fatto di recente.
- **Fix proposto:** usare gli `actual_exercises` completati. Basso valore finché D291-11 non c'è.

**Custom (nota per il coach, non un brief):** pallof / hollow / side_plank / dead_bug come core principale in 5
sedute custom su 12 nelle ultime 8 settimane, contro `athlete_plan.md:268` (solo attivazione). Sovrapposizioni
custom/motore entro 3 giorni: rare (7 coppie, es. copenhagen_dynamic 15 e 16/12). Esercizi compatibili mai
usati con valore reale: chinup, rematori, nordic, step-up, ring_dip/weighted_dip, emom/otm/linked boulders,
spray_wall_limit, 24 drill `tech_*` mai prescritti.

---

## §3 Cosa legge il coach di Telegram

Oggi `scripts/athlete_context.py` legge lo stato live + circa 120 giorni di `week_archive`
(`scripts/athlete_context.py:155-160`). «Ultimi 7 giorni» = solo nome/stato/stimoli delle sessioni
(`backend/engine/athlete_context.py:527-531`), settimana scorsa compresa. «Esercizi fatti» = **3 giorni**
(`RECENT_EXERCISES_DAYS = 3`, `:147`) con serie fatte/previste, kg e voto, **senza** ripetizioni, secondi, grado
(`:1145-1153`). Working load stampati solo per i 4 ancorati (`:1204`). Il wrapper del coach lancia
`tools/journal.py --days 7 --weeks 2` (`climb-coach/.claude/commands/custom-session.md:14`): 7 giorni con kg/grado
e voto solo se non «ok» (`tools/journal.py:176-195`), 2 settimane solo nomi.

### D291-13 — Storico per esercizio a 28 giorni + avviso STALLED · A · P1 · nessun modulo STOP
- **Fix proposto (`backend/engine/athlete_context.py` + script):** sezione «Storico per esercizio (28 gg)»: data,
  serie×reps/secondi, kg, grado, voto, prossimo working load di **tutti** gli esercizi con carico; flag `STALLED`
  (stesso carico ≥ 3 esposizioni) e `HARD_LOOP` (≥ 2 «hard» di fila sullo stesso carico, caso D291-01).
  Dettaglio «Esercizi fatti» da 3 a 7-14 giorni nel testo (il divieto di ripetere resta a 48 h).
  Ripetizioni e secondi nelle righe (oggi mancano: la doppia progressione non si può leggere).
- **Test:** sezione presente, STALLED su dati sintetici; nessun valore di salute nei test.

### D291-14 — Tecnica e try-hard alla cieca · A · P1 · nessun modulo STOP (decisione di Daniele sul formato)
- **Evidenza:** livelli PIEDI P2 / POSIZIONI Q1 / CADUTE «da valutare» fermi al 2026-10-04
  (`docs/training/athlete_plan.md:323`), non nello stato; nessun risultato target in 2 settimane; 0 tentativi
  try-hard nel formato; limit log 4 sedute di fila a 7B «nessun problema registrato». Un target di una custom
  passata è invisibile se manca il risultato (`athlete_context.py:687-689`).
- **Fix proposto:** livelli PIEDI/POSIZIONI/CADUTE nello stato, alimentati dai risultati target (A337); per ogni
  drill «ultimo target → risultato → prossimo», avviso quando il target non è stato misurato; avviso «al tetto
  senza evidenza da N giorni → chiedi il margine o il test» (forza, §1 atteso).

### D291-15 — Wrapper del coach: finestra corta e voto «ok» nascosto · coach (repo `~/Projects/climb-coach`) · P2
- **Fix proposto:** `climb-coach/.claude/commands/custom-session.md:14` → `journal.py --days 14`;
  `tools/journal.py` stampa ripetizioni/secondi e anche il voto «ok». Nessun deploy: è il repo locale del coach.

### D291-16 — Custom passata rimasta «planned» invisibile · B · P3
- **Evidenza:** la custom del 13/12 sera rimasta «planned» non compare in «Ultimi 7 giorni»
  (`athlete_context.py:530`). Mostrarla come «non fatta».

---

## Ordine consigliato

1. **D291-13 + D291-08** (solo `athlete_context`, nessun gate): il coach vede subito stalli e alternative.
2. **D291-01 + D291-02** insieme (stesso modulo, gate STOP): fase 1 di analisi → OK di Daniele → implementazione.
3. **D291-05** (scala push bloccata), **D291-04**, **D291-03** (quest'ultimo con la decisione di Daniele su N).
4. **D291-14** (tecnica/try-hard), **D291-15** (repo coach).
5. Catalogo: **D291-10**, **D291-09**; poi **D291-11/12** (gate STOP).
6. **D291-07** (correzioni dati in prod: dry run + OK).

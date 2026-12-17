---
description: Componi una sessione custom per Daniele (o "fammi un allenamento", "sessione su misura", "mettila nell'app") partendo dallo stato live — mai a memoria.
---

# /custom-session — sessione su misura per Daniele

Questa è la **fonte unica** delle regole per comporre le sessioni custom di Daniele.

- Le costanti (gap dita, blocchi dei test, tetto della tirata pesante) **non si ricopiano qui**: le stampa lo script, importandole da `backend/engine/athlete_context.py`.
- Il programma (obiettivo, limitatori, scale, try-hard, settimane tipo, tasche, progetto corrente) sta in `docs/training/athlete_plan.md`.
- Le scale (16 famiglie a corpo libero, PIEDI / POSIZIONI / CADUTE) e i protocolli (`limit_weak_style`, `template_warmup`, `outdoor_technique_day`, `pocket_warmup`) stanno in `backend/catalog/progressions/v1/bw_ladders.json` (C272).

Richiesta dell'utente: $ARGUMENTS

## 1. Leggi lo stato live, SEMPRE prima di proporre

```bash
source .venv/bin/activate && python scripts/athlete_context.py            # oggi
python scripts/athlete_context.py --date YYYY-MM-DD                        # se la sessione è per un altro giorno
```

- Legge Supabase in sola lettura, a ogni lancio, e stampa l'età dello stato.
- **«Recupero (Garmin)» (A331):** ultime 3 notti (sonno, HRV contro la banda personale, RHR, readiness) lette in sola lettura da `${HEALTH_VAULT_DIR:-~/Projects/health-vault}`, più i titoli dei «Completamento» delle ultime 48 h. Se manca: «dato non disponibile», il resto è invariato. Con l'avviso `RECOVERY_LOW` niente dita-hard né limit: proponi tecnica leggera o riposo. È un avviso, non un blocco, e il motore non lo usa. **Dati di salute: mai in un file del repo, in un commit, in un test o in un doc** (climb-agent è pubblico).
- Se fallisce, **ti fermi** e lo dici: non componi a memoria.
- Leggi anche `docs/training/athlete_plan.md` (almeno §2-§5). Il blocco «Note atleta» con i livelli delle scale e le tasche lo stampa già lo script.
- Leggi **«Ultimi 7 giorni»**: una sessione passata rimasta da fare compare come **«[non fatta]»** con gli stimoli previsti (A338): non è stata giocata, non contarla come fatta.
- Leggi la sezione **«Esercizi fatti negli ultimi 7 giorni»** (A314, 7 giorni dal A338): cosa ha fatto davvero (serie fatte/previste × ripetizioni o secondi, carico, grado, feedback; riscaldamento e defaticamento contati ma non stampati). La riga **«Da non ripetere oggi»** elenca gli accessori/core/prehab delle ultime 48 h: **non rimetterli** nella sessione nuova (mai lo stesso accessorio o core in giorni consecutivi), salvo richiesta esplicita di Daniele. Caso reale: `copenhagen_plank` composto a mano il 13 e il 14/10/2026, il secondo giorno 1 serie su 3. Il `--simulate` stampa `avviso: ripetizione: X fatto il D` per ogni riga della bozza già fatta nelle 48 h: alert, non blocco — se esce, cambia esercizio prima di mostrare la preview.
- Leggi **«Storico per esercizio (28 gg)»** (A338): ogni esercizio con carico (o grado) delle ultime 4 settimane, custom comprese — data, serie fatte/previste × ripetizioni o secondi, kg, voto — e il **prossimo carico** (per gli ancorati quello di «Carichi ancorati oggi», mai il working load grezzo). `STALLED` = stesso carico da ≥ 3 esposizioni: proponi un passo (prima ripetizioni, poi carico) o un'alternativa. `HARD_LOOP` = ≥ 2 «hard» di fila sullo stesso carico (la panca 78/80 kg di D291-01): **non riproporre quel carico**, scendi di un passo che si carichi davvero o togli una serie, e dillo nella preview.
- Leggi **«Tecnica e try-hard: ultimo target → risultato → prossimo»** (A338): per ogni drill con un target nelle 4 settimane, l'ultimo target, il risultato («fatti su N», `NON MISURATO`, o «sessione non fatta») e la prossima riga in piano. Con l'avviso `TARGET_NOT_MEASURED` **chiedi a Daniele il risultato** prima di scrivere il target successivo. «Drill fatti senza target» = tecnica alla cieca: la prossima volta mettici un target misurabile. I livelli PIEDI / POSIZIONI / CADUTE restano nelle «Note atleta».
- Avviso `AT_CEILING_NO_EVIDENCE` (A338): un esercizio ancorato è al tetto da ≥ 14 giorni senza misura registrata — chiedi il margine (ripetizioni dell'ultima serie per le trazioni, secondi in più per gli hang) o proponi il test; il tetto non sale da solo.
- Leggi la sezione **«Note dell'atleta sugli esercizi»** (A303): sono le note che Daniele scrive nel feedback (dolore, attrezzo diverso, orario, sensazioni). Tienine conto nella proposta e dillo se una nota cambia la scelta.
- Leggi la sezione **«Risultati target»** (A337): per ogni riga con un target, «fatti su N» registrati da Daniele nel player (es. `4/6 — target «6 blocchi un grado sopra il flash…»`), ultimi 14 giorni; «(interrotto)» = riga fermata prima dell'ultima serie, il risultato vale lo stesso. Tienine conto quando scrivi il target successivo del blocco tecnica/try-hard e dillo nella proposta; è solo un dato, il motore non lo usa.

## 2. Decidi COSA fare, prima del come

- **Sessioni chiave della settimana** (sezione dello script):
  - se manca uno stimolo chiave, proponi di farlo **dentro una sessione esistente** (per esempio 3 hang in testa al limit dello stesso giorno: dita prima, poi il limit), oppure **al posto** di una sessione a priorità più bassa;
  - mai aggiungere un giorno dita in più;
  - mai riportare debito dalle settimane passate: uno stimolo saltato la settimana scorsa è perso;
  - mai risolvere un conflitto togliendo la sessione chiave.
- **Guardie** (sezione «Guardie», giorno per giorno). Ogni riga deve rispettare:
  - `NO dita max` → niente hang massimali, limit, campus o tasche dure quel giorno. Lavoro dita solo se il giorno è **già** dita-hard e la riga va dentro quella seduta. La riga tiene conto anche dello spacing del replanner (sessioni dita-high entro `ceil(recovery_multiplier)` giorni, finger_maintenance compresa: le ripetute sono high), del cap hard della settimana e del deload. A327: una sessione dita **leggera** (≤ 50 %, mai a cedimento: ramp-up, dead hang alla sbarra, sub_max_capacity_hang, finger_aerobic_base; nello script `dita-leggere`) non mette `NO dita max` sui giorni vicini; vuole solo 6 h da qualunque altra sessione dita (mai mattina + pranzo) e al massimo 2 al giorno, alert `finger_low_gap`;
  - `NO tirata ≥85%` → niente trazione zavorrata pesante né front lever (finestra mobile di 7 giorni, giorni già pianificati compresi; vale anche il giorno prima di limit/strength_long);
  - `NO HIIT` → niente HIIT a pranzo meno di 24 h prima di una sessione max (dita-hard o trazione max; la power endurance non conta) o di un giorno in falesia (B405). Un 4x4 a pranzo il giorno prima di una max la sera (~30 h) va bene;
  - giorni hard della settimana rispetto al cap (in deload il cap può essere 0).
  - `AVVISO:` (A327, D288 R1/R2) → tetto di 3 giorni dita-hard a settimana (falesia dura compresa; le ripetute sub-max non contano, i tentativi da rotpunkt su corda sì), tetto di 2 giorni di max hang, blocco di falesia (dopo ≥ 2 giorni duri di fila: il giorno dopo riposo vero, quello dopo niente hard, dita solo dopo 72 h dalla fine dell'ultima giornata, cioè dalle 18:00). Sono **avvisi**, non `NO`: Daniele può scegliere di superarli, ma la proposta li rispetta e, se non può, lo dice nella preview. Il `--simulate` li stampa come alert `finger_hard_cap` / `max_hang_cap` / `crag_block`.
  - Avvisi `HIIT_ON_GUARD_DAY` / `WORK_RECURRENCE_PHASE_CHANGE`: le ricorrenze «Work —» di Daniele vanno riviste (spostate o rese Z2) e proposte a lui, non ignorate.
  - Avviso `STALE_CUSTOM_TAGS` (B395): una custom ancora da fare ha i tag salvati con regole vecchie (es. `finger` True→False), quindi guardie e spacing leggono un dato falso. Proponi a Daniele di riallinearla: `remove_session` + `add_custom_session` sulla stessa data/slot via `/api/replanner/events`, dry run prima (deve cambiare solo quel tag), poi scrittura con il suo OK.
- Uno stimolo chiave `NOT_DUE` (per esempio il limit in PE dentro il gap di 12 giorni) **non** si aggiunge.
- **Retest:** decide la retest policy (sezione «Retest»). Non si sposta e non si aggiunge un test a mano. Si riporta la riga «ufficiale / lavoro / prossimo test» (e le righe `RIFIUTATO` / `RINVIATO` / `rifiutato in settimana`, A320; `RICHIESTO il …`, B414). **Scadenza (B414):** la riga dice `massimale valido fino al …`, `PROROGATO al …`, `SCADE il …` (14 gg prima) o `SCADUTO il …`, con i warning `TEST_EXPIRING` / `TEST_EXPIRED`: a Daniele si propongono solo «fai il test» o «posticipa la scadenza». Un test scaduto resta il massimale: carichi ancorati, scale e rotazione continuano da lì, non si azzera niente.
  - Un retest si **rifiuta o si rinvia** solo con `POST /api/retest/decline` (A320): `{axis, kind: decline|postpone, until?, reason: fatigue|injury|illness|travel|schedule|not_needed|other, note?, trigger?, source: "coach"}` — prima `dry_run: true` (mostra `tests_removed`, `kept_user_owned_tests`, settimane rese stale), poi l'OK di Daniele, poi la scrittura. Il test rifiutato torna con un nuovo test, un trigger di altro tipo o due nuove sessioni misurate sopra il massimale; quello rinviato è dovuto dal giorno `until`, che deve venire **dopo** il giorno del test in sospeso (un rinvio non anticipa mai un test: altrimenti `422 invalid_until`). Un rifiuto chiude anche un rinvio attivo dello stesso asse (`replaced` lo mostra). Annullare: `DELETE /api/retest/decline/{axis}` (anche qui `?dry_run=true` prima): toglie anche il test che il rinvio aveva piazzato e lascia che la settimana originale lo rimetta. Un test già rifiutato non è più in programma: un secondo rifiuto dà `409 no_pending_retest`.
  - **Posticipare la scadenza (B414):** un rinvio proroga anche la validità del massimale fino al suo `until` (`valid_until`, `extended`); è ammesso anche senza test in sospeso (trigger `expiry`, per esempio dopo la fine del ciclo); al massimo 42 gg oltre la validità attuale per rinvio (`422 until_too_far`), ripetibile senza tetto (il nuovo sostituisce il vecchio, `previous_until`). Il bottone dell'app è `POST /api/retest/extend {weeks: 2|4|6, source: "coach", dry_run}`: dita e trazione allo stesso giorno, `weeks` dopo la validità più lontana (o da oggi, se è già scaduta). Dry run, OK di Daniele, scrittura. Alla scadenza non si spegne niente: scale, carichi ancorati, rotazione e coach restano attivi.
  - **Fare il test adesso (B414):** `POST /api/retest/request {axes?, source: "coach", dry_run}` — se il test è già nel piano non scrive niente e ne dà il giorno; a ciclo finito risponde `cycle_ended` (serve «Avvia nuovo ciclo»); altrimenti salva la richiesta (`kind: request`) e la policy mette il test dal giorno stesso nel primo giorno ammesso dalle guardie (72 h dita, 48 h trazione pesante, distanza 42 gg dall'ultimo test), in ogni fase tranne lo scarico. Annulla rifiuti e rinvii dell'asse; un rifiuto o un rinvio successivo la annulla. Dry run, OK di Daniele, scrittura.
  - **Mai** togliere o spostare un test modificando `week_plans` con `PUT /api/state`: non lascia nessun marker utente e la rigenerazione successiva lo rimette. Un test che Daniele toglie o sostituisce lui dal piano vale come rifiuto per quella settimana (non torna in un altro giorno; per riaverlo in quella settimana si rimette con un'aggiunta esplicita, che toglie il rifiuto).
- **Ogni sessione non di puro recupero** contiene un **blocco tecnica** (piedi o posizione, drill id + livello di scala) **oppure** un **blocco try-hard**, con **UN target misurabile** nelle note. I drill e la loro misura li stampa lo script («Libreria tecnica / try-hard»); il livello di scala corrente sta nelle «Note atleta». Esempi: «campione ≤1 aggiustamento», «hover 2 s 4/5», «non-send chiusi in FALL», «F2, paura ≤3». La tecnica va fatta da freschi, a inizio seduta, vicino al limite (flash..RP-2): mai dopo il limit, mai 6b+/6C.
- **La forza continua a progredire:** non togliere né ridurre finger_max, pulling_max e limit per far posto ad altro. Tecnica e try-hard sostituiscono volume.

## 3. Componi

1. **Carichi degli esercizi ancorati** (weighted_pullup, weighted_chinup, max_hang_5s/7s):
   - la sezione «Carichi ancorati oggi» vale **solo per lo schema che stampa** (serie×ripetizioni del catalogo, per esempio 4×3 trazioni, 5 hang);
   - con un altro schema (3×5, 3×2, 4 hang...) il carico è diverso: lancia la simulazione (§4) e prendi il numero dalla riga **«carico al play»**, che lo ricalcola sullo schema della bozza;
   - nota di calcolo nella riga, copiata dalla riga «carico al play» (o dalla sezione, se lo schema è lo stesso): «+X kg = Y% di Z kg (1RM/massimale), test gg/mm». Mai un numero che il player non prescriverebbe;
   - nel payload: `load_kg` = carico **aggiunto** ≥ 0 (per l'assistito 0 + nota) e `load_mode` lasciato `anchored`, così il player ricalcola il giorno in cui si gioca;
   - mai `working_loads` grezzi, mai il 2RM, mai «oppure».
2. **Gli anchor entrano in una custom solo se tutte e tre:**
   - (a) lo stimolo non è già fatto nella settimana;
   - (b) le guardie lo permettono;
   - (c) nessuna sessione di catalogo pianificata nella settimana porta lo stesso stimolo.
   Altrimenti la custom resta senza dita e senza tirata massimale.
3. **Per ogni riga** controlla nel catalogo (`backend/catalog/exercises/v1/exercises.json`) `description`, `cues`, `load_model` e `prescription_defaults`. Le tue note non li contraddicono. Calibra sul suo livello misurato: un esercizio a corpo libero a due braccia per lui è troppo facile, quindi lo rendi unilaterale, assistito o zavorrato.
4. **Solo id esistenti nel catalogo.** Dal C272 ci sono anche gli id con role `library` (drill tecnica / try-hard / tasche: `glued_feet_board`, `position_menu_3way`, `three_attempt_comp`, `fall_ladder`, `pocket_rampup_hangboard`…) e `ladder` (livelli delle scale a corpo libero): il motore non li sceglie mai da solo, ma in una custom si usano come qualsiasi altro id. Per un drill con `grade_ref` il grado lo calcola il player; la regola specifica (vincolo, target) va nelle `notes`.
5. **Più duro, in quest'ordine:** intensità (RIR 1-2) → densità → frequenza → volume. Mai a cedimento sulle dita, al massimo 1 blocco a RIR 1, domanda sul dolore (0-3 per zona) a fine seduta.
6. **Core e corpo libero dalla scala:** per ogni famiglia usa il **livello e la dose** della sezione «Scale corpo libero» dello script (seed in sola lettura: la dose che il ciclo chiuso darebbe dopo l'ultima seduta pulita — very_easy +3, easy +2, ok o senza voto +1 passo — oppure test L-sit). Se la riga dice «IN CIMA ALLA BANDA», proponi a Daniele il passo terminale o il livello successivo, non decidere da solo. «SOLO MANUALE» = livello lombare, solo se lo chiede lui. Atleta non testato o famiglia senza dati: dose del catalogo.
   - Il front lever solo senza tirata massimale nelle 24 h dopo.
   - `dead_bug`, `plank`, `plank_shoulder_tap`, `pallof_press`, `core_hollow_hold` al massimo come attivazione.
   - Budget: `toes_to_bar` **oppure** front lever, più rollout, più eventualmente copenhagen.
7. **Accessori a rotazione A/B:** guarda «Varietà» (A338): «usato troppo» = ≥ 3 volte **e** in ≥ 40 % delle sedute della sua categoria (trazione, spinta, gambe, core, tecnica, prehab, cardio) nelle ultime 3 settimane; gli esercizi fissi (ancorati, formati chiave come il limit, i «same movement» del motore come panca e squat) non sono mai «usati troppo». Ruota fuori gli usati troppo e prendi il sostituto dalle **«alternative meno usate»** della stessa categoria (compatibili con l'attrezzatura di casa o di una palestra, scale solo al livello corrente), verificando come sempre catalogo e livello (§3.3). Niente accessori/core della riga «Da non ripetere oggi» (§1). Il `--simulate` stampa `avviso: stesso accessorio dell'ultima seduta dello stesso tipo (…): X` quando un accessorio/core della bozza era già nell'ultima seduta con lo stesso focus (motore o custom): alert, non blocco — ruotalo prima di mostrare la preview, salvo una ragione da dire a Daniele.
8. **Struttura:**
   - riscaldamento specifico 10-12', con riscaldamento tasche prima di limit o outdoor (protocollo `pocket_warmup`: `hang_rampup_progressive` → `pocket_rampup_hangboard` bi/tridito destra → `single_finger_pocket_rampup` medio destro, piedi appoggiati);
   - 1-2 blocchi principali;
   - ≤ 2 accessori;
   - 3' di chiusura.
   Con falesia il giorno dopo si tagliano le serie, non l'intensità.
9. **Vincoli del payload** (`CustomSessionExerciseEntry`): ≤ 30 esercizi, `sets` 1-20, `reps` 1-100, `work_seconds` 1-3600, `load_kg` 0-200, `notes` ≤ 1000 caratteri (in italiano). Il catalogo resta in inglese.

## 4. Simula, mostra l'anteprima, aspetta l'OK

```bash
python scripts/athlete_context.py --simulate bozza.json --target-date YYYY-MM-DD --slot evening [--replace]
```

`bozza.json` = il body di `POST /api/custom-session` (`{"name": ..., "exercises": [...]}`), salvato nello scratchpad.

- Se una sessione **CHIAVE** viene declassata, cambi giorno o contenuto e risimuli. Non si scrive.
- Le righe `ALERT` dicono di chi è la chiave (B414): `— CHIAVE x` è della sessione segnalata, `— tocca CHIAVE x (data session_id)` è dell'altra sessione coinvolta (la bozza non porta quella chiave: è la sessione chiave vicina che subisce la guardia).
- Una collisione di slot si risolve con `--replace`, solo su una sessione non chiave e **mai su un test della retest policy**: toglierlo vale come rifiuto del test per quella settimana (A320, non torna in un altro giorno). La simulazione lo segnala (`TEST retest …` e l'avviso «toglierebbe un TEST della retest policy»): cambia slot o giorno; se Daniele vuole davvero saltare il test, si passa da `POST /api/retest/decline` (§2, «Retest»).
- Mostra a Daniele l'anteprima: righe, carichi con nota di calcolo, target misurabile, cosa cambia nel piano. **Aspetta l'OK esplicito**, anche se ha detto «mettila nell'app».

## 5. Scrivi (solo dopo l'OK)

1. `POST /api/custom-session` risponde **201**: non rilanciare, duplicheresti la sessione.
2. In una chiamata **separata**: `POST /api/replanner/events` con `remove_session` (se serve) + `add_custom_session`. Il router legge `custom_sessions` prima degli eventi. Mai `remove_session` su un test della retest policy (A320: è un rifiuto del test per la settimana).
3. Auth: Clerk prod (memoria `reference_prod_user_debug`). Il JWT dura circa 60 s: rigeneralo ogni circa 12 chiamate.
4. Mai `add_generated_session` per esercizi del catalogo. Mai usarlo per spostare un test. Un test non si sposta né si toglie con `PUT /api/state` sul `week_plans[<lunedì>]` (nessun marker utente: la rigenerazione lo rimette): si rifiuta o si rinvia con `POST /api/retest/decline` (dry run → OK di Daniele → scrittura). Solo se Daniele chiede di spostarlo (non di rifiutarlo): `move_session` via `/api/replanner/events`, dry run prima — il test spostato resta dove lo mette.
5. Rileggi il piano (rilancia lo script): le sessioni chiave ci sono ancora, la custom è dove deve essere.

## Errori già fatti (non ripeterli)

- 30/09: Minimum Edge Hang con zavorra. È a corpo libero sulla tacca minima.
- 02/10: bloccaggi a due braccia a corpo libero, troppo facili, e a braccio chiuso, che il catalogo vieta.
- 04/10: trazioni 4×3 a +45 kg = il suo 2RM. Il carico va solo da `anchored_load`.

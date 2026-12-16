# Piano di miglioramento — Daniele

> **Cos'è.** È il piano generale di Daniele verso l'8b, scritto per Claude Code: lo legge prima di comporre una sessione su misura (`/custom-session`).
> **Come si usa.** I dati del giorno (fase, massimali, carichi ancorati, sessioni chiave, guardie) **non stanno qui**: li stampa `python scripts/athlete_context.py`, che legge lo stato live. Questo file contiene le regole, il programma e i livelli delle scale.
> **Aggiornamento.** Lo aggiorna Claude, nello stesso brief o su richiesta di Daniele, quando un criterio di scala è raggiunto. Lo dice a Daniele e scrive la data.
> **Fonti.** Analisi del 2026-10-04: `TECH` (tecnica e try-hard), `BW` (corpo libero), `NIKITA` (progetto corrente), decisioni vincolanti in `docs/audit/D282_train_harder_phase1.md`. Le dosi senza una fonte pubblicata sono **ENGINEERING CONSTANT**.

Ultimo aggiornamento: 2026-10-05 (C272: scale corpo libero, libreria tecnica / try-hard e riscaldamento tasche nel catalogo; A298: scale a ciclo chiuso, righe custom `progress_mode: "ladder"`, PIEDI / CADUTE tracciate dagli aggiustamenti sul problema campione e dalla paura 0-10).

---

## 1. Obiettivo e limitatori

- **Obiettivo:** migliorare come scalatore, cioè chiudere l'**8b RP** oppure scalare l'**8a con margine**. Nell'engine c'è «8b RP entro il 2026-12-06». TECH propone un obiettivo a breve («un 8a chiuso in 1-3 sessioni») e l'8b in primavera 2027. È solo una proposta da fare a Daniele: la data **non si cambia senza il suo sì**.
- **Livello misurato** (i numeri del giorno li stampa lo script):
  - RP lead 8a+;
  - onsight reale 7b (Kalymnos 25-27/08: Blue Moon, Ataraxia e Meraki 7b a vista);
  - dita circa 1,49× il peso corporeo (max hang 7" su 20 mm, test del 24/09);
  - trazione circa 1,58× il peso corporeo (2RM, test del 24/09).
- **Limitatori dichiarati da Daniele, in ordine:**
  1. **tecnica di piedi**: precisione e pressione sugli appoggi piccoli;
  2. **posizionamento del corpo**: anche, flag, drop-knee, twist-lock, posizioni economiche;
  3. **try-hard**: spesso si ferma molto prima del 100%, sia per non voler cadere sia per mancanza di aggressività («rabbia»).
- **La forza continua a progredire**, anche se non è il limitatore principale. Questo prevale su NIKITA.json («solo mantenimento»): dita e trazione si allenano per diventare più forti, con i carichi ancorati e i tetti di B364. Tecnica e try-hard **sostituiscono volume**, non le chiavi di forza.

## 2. Forza: regole di progressione

**Massimale ufficiale e carico di lavoro sono due numeri diversi.**

| | Massimale ufficiale | Carico di lavoro |
|---|---|---|
| Da dove viene | `tests.*` / `baselines` | `working_loads` |
| Chi lo scrive | solo un test | il feedback |
| Cosa fa | definisce i tetti | si muove a passi di kg dentro i tetti |

Un'etichetta di feedback non tocca mai il massimale e non programma mai un test.

**Un'unica fonte per i carichi:** `anchored_load` (B364) per weighted_pullup, weighted_chinup, max_hang_5s e max_hang_7s. Lo script stampa il numero del giorno, già con tetto, pavimento, guardie, dolore e fatica (B413: niente più rampa di rientro sul tetto).
- **Mai** copiare `working_loads` grezzi.
- **Mai** usare il 2RM come carico (errore del 04/10: 4×3 a +45 kg).
- **Mai** scrivere «oppure» fra due carichi.

**Tetti** (ENGINEERING CONSTANT):
- **Trazione:** fascia di Prilepin e (r+2)RM:
  - 4×3 non oltre circa l'85% del 1RM;
  - per lavorare al 90% cambia lo schema (3-4×2): il tetto del 4×3 non sale.
- **Sospensioni:** il tetto è il carico che si tiene per (secondi prescritti + 3 s), con un tetto di fase:
  - SP e performance 0,95;
  - PE 0,90;
  - base 0,85;
  - deload: dal 13/11 (D288 R3 → A328) la sospensione del deload è il carico ancorato della fase precedente a intensità «hard» × 0,90, sotto il tetto dei 3 s di riserva (per Daniele 99 kg, +21, invece di 81); il vecchio 0,70 non vale più per le sospensioni. In deload il feedback non muove il carico di lavoro.
  Il 100% compare solo nei test.
- **Tetto da misura (A302):** i tetti si calcolano sul più alto fra il massimale ufficiale e quello implicito nell'ultima misura pulita. Sospensione: tenuta L con margine m secondi → L × (1 + 1,5% × m), con «>5» letto come 5", «3-5» come 3" e un tempo cronometrato fino a +6". Trazione: ultima serie lasciando una ripetizione → e1RM = L × f(ripetizioni + 1). La misura conta 28 giorni, solo contro il test in vigore, con tutte le serie fatte, senza dolore e senza etichetta hard. Il solo voto non alza mai il tetto. Il massimale ufficiale non si muove.

**Rientro dopo uno stacco (B413, 2026-11-04):** la rampa 0,90 / 0,95 sul tetto **non c'è più**, per tutti: dopo uno stacco di 14 giorni o più il tetto è già quello pieno di fase. Dal 07/11 (B414) non c'è più nemmeno il limite di 5 serie di max hang nelle prime 2 esposizioni: valgono le serie della seduta. Anche il limit non toglie più mezzo grado dopo uno stacco: il target è il grado in memoria.

Un esercizio fatto e **senza voto vale «ok»** e non abbassa mai la memoria: se il carico scritto è sotto quello che la memoria avrebbe proposto per quella seduta (senza i tagli temporanei), la voce resta com'era e si aggiorna solo la data.

**Passi delle etichette** (Daniele fa esattamente le ripetizioni prescritte, quindi «easy» è un segnale vero). Sempre dentro il tetto:

| Esercizio | very_easy | easy | ok | hard | very_hard |
|---|---|---|---|---|---|
| Trazione / chin-up zavorrati | +5 kg | +2,5 kg | tiene | −2,5% | −7,5% |
| Max hang | +4 kg | +2 kg | tiene | −2 kg | −4 kg |
| Accessori senza misura | +10% | +5% | — | — | — |

- **Limiti di escalation:** trazione ≤ +5 kg a seduta; dita ≤ +5% del massimale ufficiale in 7 giorni.
- **Tetto raggiunto + easy:** «sei al tetto: registra il margine (o le ripetizioni dell'ultima serie) e il tetto lo segue» (A302).
- **Custom (A302):** ogni riga con carico che non è una delle quattro ancorate (curl, RDL, wrist curl…) porta il carico di lavoro del giorno, come una sessione del motore; il kg salvato resta come riferimento. Una riga in modalità fissa tiene il kg scritto.

**Retest:** solo la retest policy programma i test (A289).
- **Scadenza (B414):** un test vale 90 giorni; alla scadenza non si spegne niente (scale, carichi ancorati, rotazione e coach restano attivi e progrediscono). Da 14 giorni prima l'app propone solo «Fai il test» (il test nel primo giorno ammesso dalle guardie, in ogni fase tranne lo scarico; a ciclo finito si avvia il ciclo nuovo, che parte dai test) o «Posticipa la scadenza». Il contesto lo dice con `SCADE il …` / `SCADUTO il …` / `PROROGATO al …`.
- **Distanza (A319):** 42 gg dopo ogni test, qualunque sia la confidenza (si calcola e si mostra, ma non sposta più nessuna data); 28 gg solo per il retest anticipato. Niente slittamento a fine SP: se la distanza tiene fuori la settimana di fine SP, quel test salta e il prossimo arriva col trigger successivo (inizio ciclo, o 12 settimane dall'ultimo test). Il retest anticipato invece prende anche la settimana di fine SP, se il suo primo giorno ci cade dentro.
- **Retest anticipato:** solo verso l'alto, misurato e due volte. Ultima serie di trazione con e1RM sopra il 1RM ufficiale, oppure sospensione tenuta oltre target+5 s al ≥90%.
- **Un solo giorno di test (A319):** con entrambi i test dovuti, sospensione in uno slot prima della trazione; se nessun giorno ha due slot, una sola seduta `test_max_hang_pullup` (sospensione massimale, poi il 2RM alla trazione dopo 5' di recupero, poi le misure secondarie). Mai due sere diverse: se neanche la combinata entra, la sospensione va da sola e la trazione aspetta. Lo stesso quando un test resta dove l'ho spostato (o dove lo tiene una rigenerazione «da domani»): l'altro entra in quel giorno, nello slot giusto, oppure aspetta.
- **Il 2RM vuole i pesi (A319):** test trazione e combinata solo dove ci sono trave/sbarra **e** pesi. Per Daniele: Bkl (lunedì sera) o casa, non Cocque (niente pesi).
- **Rifiutare o rinviare (A320):** un retest si rifiuta («non questo test») o si rinvia («non prima del…») solo con `POST /api/retest/decline` — dry run, OK di Daniele, scrittura — mai togliendolo da `week_plans[<lunedì>]` con `PUT /api/state` (nessun marker utente: la rigenerazione lo rimette). Il rifiutato torna con un nuovo test, un trigger di altro tipo (inizio del ciclo successivo, 12 settimane dall'ultimo test) o due nuove sedute misurate sopra il massimale; il rinviato è dovuto dalla data scelta, che viene sempre dopo il giorno del test (un rinvio non lo anticipa mai); un rifiuto chiude anche un rinvio in corso. **Posticipare la scadenza (B414):** il rinvio proroga anche la validità del massimale fino a quella data (2, 4 o 6 settimane, 4 di default, dita e trazione insieme, ripetibile; al massimo 42 gg oltre la validità per volta), anche senza un test in programma; alla scadenza non si spegne niente (scale, carichi ancorati, rotazione e coach restano attivi). Un test che tolgo o sostituisco io dal piano vale come rifiuto per quella settimana: non torna in un altro giorno; per riaverlo in quella settimana va rimesso con un'aggiunta esplicita (dall'app non si può: passa dal coach). Spostarlo invece lo tiene dove l'ho messo.
- **Blocchi:**
  - test dita entro 72 h da un giorno dita-hard;
  - test trazione entro 48 h da una seduta di tirata pesante;
  - very_hard negli ultimi 3 giorni;
  - fase performance o deload;
  - 10 giorni o meno prima di un viaggio.

**Esercizi principali fissi per fase** (A290). In SP: max_hang_7s su 20 mm mezza arcuata e weighted_pullup. Si progredisce il carico; ruotano solo accessori e core (A/B, mai lo stesso esercizio in due sedute consecutive dello stesso tipo).

**Tirata pesante:**
- al massimo 2 sedute a ≥85% in 7 giorni, chin-up compreso;
- niente trazione ≥85% e niente front lever nelle 24 h prima di limit o strength_long.

**Più duro, in quest'ordine:** intensità (RIR 1-2) → densità → frequenza → volume.
- Mai a cedimento sulle dita.
- Al massimo 1 blocco a RIR 1.
- Domanda sul dolore a fine seduta (scala 0-3 per zona):
  - **2** → −10% e **hang ≤ 85%** per 7 giorni;
  - **3** → 14 giorni con **tetto 0.80** e proposta di limitazione.
  - Vale per **tutto** il lavoro dita di quella zona, non solo per i 4 esercizi ancorati: hang non ancorati, tasche e intensità del limit compresi. Il dolore si applica prima del pavimento.

**Fatica:** 3 sedute hard in 14 giorni → pavimento più avviso.

### Dita a tasca e mono

- Sul **mono** usa il **medio della mano destra** (confermato l'11/10: il «medio sinistro» del 10/10 era un errore di trascrizione). Sempre con la **destra** tira molto **bidito e tridito**.
- **Riscaldamento specifico** prima di limit e outdoor (in testa alla seduta dita), protocollo `pocket_warmup` di `backend/catalog/progressions/v1/bw_ladders.json`:
  1. `hang_rampup_progressive` (riscaldamento dita generico);
  2. `pocket_rampup_hangboard`: 4 sospensioni da 10 s sulle tasche a **2 e 3 dita della trave**, piedi appoggiati, circa 50% → 60% → 70% → 80% del peso. Per lui: bidito e tridito con la **destra** (dove tira di più), poi la sinistra;
  3. `single_finger_pocket_rampup`: carico progressivo del **medio destro** in una tasca profonda della trave, **piedi sempre a terra o sulla sedia**, sforzo 3 → 4 → 5 → 6 su 10. Mai una sospensione libera su un dito, mai il mono della palestra.
  Le id del catalogo sono generiche (role `library`, mai scelte dal motore): le specifiche sue (dito, mano) vanno nelle `notes` della riga.
- **Lavoro su tasca solo submassimale e solo su una tasca di hangboard.** Mai un mono in palestra (il simulatore è un buco a 2 dita).
- **Sorvegliare puleggia e lombricali** di quelle dita. Un fastidio alla puleggia chiude la giornata. Circa 6 carichi veri del mono per giornata outdoor (ENGINEERING CONSTANT).

## 3. Tecnica: piedi e posizione

**Principi:**
- La tecnica si allena **vicino al limite**: da flash a RP-2. A 7b a vista gli errori di piede e di posizione escono solo lì.
- Il riscaldamento non è lo stimolo tecnico: `silent_feet_drill`, `foothold_stare`, `straight_arms` e `hip_rotation_drill` non contano mai per la chiave tecnica (servono ≥ 2 drill tecnici diversi oltre a questi).
- Mai 6b+/6C come blocco tecnico. Mai più volume come leva.
- **Una leva per volta:** piedi più piccoli → meno aggiustamenti → più ripido o posizione meno ovvia → fatica → roccia.
- Sempre **da freschi, a inizio seduta**: precisione e glued_feet mai dopo il limit.
- Circa 70% problemi nuovi o varianti, 30% ripetizione.

**Il modo preferito: il limit nello stile debole.**
- Nella chiave LIMIT, 4 problemi (o sezioni di 3-5 movimenti): 2 di potenza come sempre, e 2 scelti perché il crux è di **piedi** o di **posizione**, a RP-1/RP-2 (circa 7B+/7C).
- Sui 2 problemi tecnici vale un vincolo dichiarato prima di partire: «piede piazzato una volta sola» oppure «posizione X sul crux».
- La tecnica entra nel limit **senza aggiungere un giorno dita**.

**Drill nel catalogo.** Quelli marcati *(C272)* hanno role `library`: il motore non li sceglie mai, si compongono solo a mano (questo comando, il builder). Scale e protocolli completi in `backend/catalog/progressions/v1/bw_ladders.json` (`technique_ladders`, `protocols`); lo script li stampa nella sezione «Libreria tecnica / try-hard».

| Blocco | Id catalogo | Dose / note |
|---|---|---|
| Riscaldamento a costo zero | `silent_feet_drill`, `foothold_stare`, `straight_arms`, `hip_rotation_drill`, `flag_practice`, `small_feet_press_hold` *(C272)* | 3-4 boulder in salita fino a flash −1, un focus ciascuno (protocollo `template_warmup`) |
| Precisione di piedi (scala PIEDI) | `no_readjust_drill`, `sticky_feet`, `tech_hard_target`, `tech_five_step`, `tap_and_place`, `glued_feet_board` *(C272)* | 4 problemi × 2 giri a flash −1/flash; un aggiustamento = si ripete. glued_feet: 15-20' in apertura, piede staccato = tentativo annullato |
| Piedi al limite | `vertical_small_feet_limit` *(C272, dita-hard)* | 4-6 problemi verticali/5-15° col crux sui piedi, RP-1/RP-2: è la scelta «piedi» dei 2 problemi nello stile debole |
| Posizione (scala POSIZIONI) | `position_menu_3way` *(C272)*, `twist_lock_drill`, `flag_practice`, `tech_barn_door_2000`, `tech_hips_first`, `freeze_drill` | board 40-45° a 7A+/7B, ogni sezione in 3 modi (frontale, flag, twist/drop-knee), hover 2 s |
| Varianti / adattabilità | `variant_ladder_board` *(C272)*, `tech_contrast_bouldering`, `three_limb_drill`, `one_hand_climbing`, `tech_single_leg_climbing` | 3 problemi àncora a flash in 4 versioni, ordine mescolato; settimane alterne con il menu posizioni |
| Lead | `lead_technique_under_pump`, `rest_and_clip_drill`, `lead_precision_feet_above_bolt` *(C272)* | 1 regola tecnica dichiarata per via; riposi e rinvii; piede caricato 3 s |
| Progetto | `crux_sequence_rehearsal`, `commit_map` *(C272)* | sequenza piedi a corda tesa; mappa dei punti di impegno |
| Tallone | `heel_hook_specific_drill` | 2 settimane su prese grandi; stop al primo fastidio dietro il ginocchio |
| Lettura | `timed_route_preview` | Beta Forecast: 2' di lettura, sequenza ad alta voce, poi «previsto sì/no» |
| Pacing / lento | `slow_climbing`, `tech_smooth_is_fast` | deload: chiave tecnica a severità bassa |
| Limit | `limit_bouldering`, `board_limit_boulders`, `system_board_limit`, `spray_wall_limit` | il limit nello stile debole (protocollo `limit_weak_style`, vedi sopra) |
| Forza del piede | `toe_flexor_isometric`, `edge_calf_raise_bigtoe` *(C272)*, `single_leg_calf_raise` | 2 volte a settimana dopo una seduta qualsiasi |
| Benchmark | `technique_benchmark_test` *(C272)* | ogni 4 settimane: B1 piedi 25-30°, B2 posizione 40°, flash rate su 10. Non passa dalla retest policy e **non chiude la chiave tecnica** (è un test: il suo gruppo di recency è escluso) |

Conteggio per la chiave tecnica (A294): servono ≥ 2 drill tecnici diversi, esclusi i drill di riscaldamento e quelli try-hard (gruppo `technique_tryhard`).

**Tecnica da 8b:** riposi (kneebar, scuotere, scaricare le braccia), rinvio a braccio teso e anca dentro, ritmo costante sulla resistenza, link dal basso.
- Nelle settimane senza roccia: seduta lead in palestra con 1 regola tecnica dichiarata per via.
- Nel weekend outdoor: la regola si applica sulle vie di riscaldamento.

**Il weekend outdoor è la seduta tecnica principale:**
- riscaldamento con regola piedi (ogni piede caricato 3 s prima di muovere una mano);
- 1-2 onsight 7b-7c con Beta Forecast;
- il progetto con la mappa dei punti di impegno.

A Berdorf: volume verticale 7a-7c su piedi piccoli, scarpetta annotata, scivolate di piede per giro; solo **≥ 24 h dopo la pioggia**.

### Scale tracciate (livello corrente nel blocco note, §9)

- **PIEDI:**
  - P1: flash −1 con 1 piazzamento e 0 rumore (board 7A, verticale 7A+);
  - P2: la stessa regola a flash (7A+/7B), più glued_feet a 40°;
  - P3: la regola dentro il limit nello stile debole (RP-1/RP-2, piede tenuto al primo piazzamento sul crux);
  - P4: sotto fatica e su roccia (lead precision a OS, scivolate sul progetto).
  - **Avanza** con 2 sedute di fila a ≤ 1 aggiustamento sul problema campione. **Regredisce** con ≥ 3 aggiustamenti per 2 sedute.
- **POSIZIONI:**
  - Q1: board 40-45° a 7A+/7B con il menu a 3 versioni;
  - Q2: il menu sui crux di posizione del limit;
  - Q3: lead, rinvio a braccio teso e riposi trovati sotto pump;
  - Q4: posizione decisa a vista su roccia.
  - **Avanza** con hover di 2 s sul crux in ≥ 4 tentativi su 5 per 2 sedute (oppure regola lead rispettata su 2 vie su 2). **Regredisce** sotto il 50%.
- **CADUTE:**
  - F1: rinvio ai piedi;
  - F2: 1-2 m sopra il rinvio;
  - F3: caduta in movimento sul crux.
  - **Avanza** con paura ≤ 3 per 2 sedute. **Regredisce** dopo una caduta a paura ≥ 7.
  - Abilita il no-take da F2 e la caduta deliberata al punto di impegno da F3.

## 4. Try-hard

- **Routine fissa di 30-45 s** prima di ogni tentativo chiave (limit, gara, no-take, progetto): suole pulite → 2 respiri lenti → sequenza mimata → **una parola chiave** ad alta voce, scelta per quel crux («tallone basso», «prendilo») → «vado». Dal «vado» non si rinegozia fino al riposo successivo. Cambia la parola, non il rituale.
- **Budget di 5 tentativi per problema.** Un LET_GO (mollare) consuma un tentativo: mollare ha un costo. 3' tra i tentativi, 5' tra i problemi.
- **Regola «a oltranza»:** si scende solo cadendo in movimento. Power exhale sui movimenti duri. «One more move» solo dove la caduta è pulita sul materasso, mai sulle prese alte di Kilter/Moon, in uscita, capovolti o in torsione con una mano.
- **Nucleo settimanale** (tutte le fasi tranne il deload), un formato a scelta:
  - gara a 3 tentativi: 6-8 problemi appena sopra il flash, 2' di lettura, massimo 3 tentativi;
  - no-take: 2-3 vie da OS a OS+1, vietato chiedere corda, solo con fall ladder ≥ F2 e assicuratore abituale;
  - il limit con budget di tentativi.
  Nella settimana vanno anche le cadute (`fall_ladder` a 3 gradini, oppure `fall_practice`): fase intensiva per 4-6 settimane, poi 2-3 cadute a inizio di ogni giornata lead.
- **Id del catalogo (C272, role `library`):** `pre_attempt_routine`, `three_attempt_comp`, `no_take_lead_onsight`, `fall_ladder`, `commit_map`. Contano per la componente try-hard della settimana (A294), come `fall_practice`. `three_attempt_comp` (flash+1, cioè ≥ RP−2 per te) è **dita-hard per tutte le guardie** (gap 48 h, blocco 72 h del test, tetto per seduta: `stimulus.FINGER_HARD_LIBRARY_IDS`); non è un'esposizione limit_power.
- **Misura primaria = l'esito:** % di non-send chiusi in FALL rispetto a TAKE+LET_GO, più i movimenti provati dopo il punto in cui volevi fermarti. Lo sforzo 0-3 è secondario e facoltativo.
- **Se l'esito è piatto da 3 settimane:** grado −1 su gara e no-take, fall ladder giù di un gradino. Il problema è la paura, non la difficoltà. Né più volume né più grado.

## 5. Settimana tipo per fase

**Regole comuni:**
- almeno **2 giorni di riposo veri** (un pranzo Z2, HIIT o gambe non rompe il riposo — Daniele, 2026-11-13);
- nessuna settimana con più di 3 stimoli dita-hard, **l'outdoor duro compreso** (Daniele, 2026-11-13, D288 R1);
- il riscaldamento tecnico è ovunque e non costa tempo.

La chiave TECNICA della settimana si soddisfa con una di queste:
- limit nello stile debole;
- seduta tecnica su board ≥ 30' a flash o oltre;
- giornata outdoor con le regole tecniche;
- lead con regola tecnica sotto pump.

**Base.** Seduta tecnica su board di 75' (la chiave), più la chiave di forza della fase, più gara a 3 tentativi o lead con cadute e no-take, più outdoor. Riposo martedì e venerdì.

**Strength & Power** (settimana con roccia nel weekend):

| Giorno | Contenuto |
|---|---|
| Lun | LIMIT + TECNICA (dita-hard): glued_feet 15' in apertura, 4 problemi (2 potenza + 2 stile debole), budget 5 tentativi |
| Mar | riposo |
| Mer | FINGER_MAX + PULLING_MAX a casa, 60' (lunedì sera → mercoledì sera = 48 h) |
| Gio | facoltativo: tecnica corta 40' a flash/flash+1, senza problemi ≥ RP-2 (quindi non dita-hard), più forza del piede |
| Ven | riposo |
| Sab | outdoor tecnico: riscaldamento con regola piedi, cadute di mantenimento, progetto con mappa dei punti di impegno. È il try-hard della settimana |
| Dom | outdoor leggero (verticale 7a-7b, onsight con Beta Forecast) oppure riposo |

Senza roccia: giovedì lead in palestra (cadute 10', 2 vie con regola tecnica, no-take su 2-3 vie), sabato gara a 3 tentativi. La parte cadute + 2 vie è la sessione di catalogo `lead_tryhard_gym` (C276); il no-take resta da aggiungere a mano.

**Power Endurance.**
- Chiave tecnica: lead con regole tecniche sotto pump vero; nei 4×4, 1 regola tecnica per serie.
- Try-hard: limit nello stile debole quando lo chiede il gap di 12 giorni, altrimenti gara a 3 tentativi; no-take ogni settimana.
- Mantenimento dita: max_hang_7s per al massimo 3 serie all'85-90%, nella stessa seduta del limit quando c'è. Dal 29/11 (A333) è nel catalogo: `limit_boulder_gym` ha il blocco `finger_max_maintenance`, 3 × 7" al carico ancorato della fase, dopo la rampa e prima dei tentativi.

**Performance.**
- Chiave tecnica: outdoor o onsight in palestra con Beta Forecast a 1-2'. Niente drill nuovi, solo applicazione.
- Chiave progetto: mappa dei punti di impegno, routine, 2-3 cadute a inizio giornata. Le 2-3 cadute sono nel catalogo: `route_projecting_gym` apre con il blocco `falls_primer` (C276).
- Mantenimento dita (Daniele, 29/11: «trave controllata è importante per me»): come in PE, 3 × 7" `max_hang_7s` nel limit del mercoledì (A333, blocco `finger_max_maintenance` di `limit_boulder_gym`), carico ancorato di performance (90 %, tetto 95 %). Una custom con altre sospensioni max nella stessa settimana va contata: tetto 2 sedute max hang (A327).

**Deload.** Riscaldamento tecnico e 20' di `slow_climbing` / hover a flash −2. Niente try-hard e niente cadute oltre il mantenimento.
- Forma A328 (D288 R3, 13/11): stessi giorni di arrampicata di una settimana normale, serie × 0,5. Una seduta di tecnica (`technique_focus_gym`, drill a metà serie), un'esposizione dita (`deload_finger_touch`: 3 × 7" al carico di lavoro della fase −10 %, ≥ 3 s di riserva, nel primo giorno valido ≥ 48 h dopo l'ultimo giorno dita duro, mai negli ultimi 3 giorni), il resto arrampicata facile. Niente PE, test, cedimento, trazioni zavorrate. La settimana ridotta su trigger dentro il ciclo è solo un avviso (R3-b).

## 6. Corpo libero e core (scale BW)

Per un atleta col suo livello, un esercizio a corpo libero a due braccia è **troppo facile**: va reso unilaterale, assistito o zavorrato.

Le **16 scale** stanno in `backend/catalog/progressions/v1/bw_ladders.json` (livelli da 0, bande, passi, terminali, fonti). I livelli nuovi hanno role `ladder`: il motore non li sceglie ancora, si usano nelle custom. **Il livello attuale per famiglia lo stampa lo script** (sezione «Scale corpo libero»), calcolato in sola lettura:
1. dallo **storico** degli ultimi 120 giorni (60 per front lever e dragon flag, archivio compreso): il livello più alto fatto senza hard/very_hard, con dose = quella che il ciclo chiuso darebbe dopo l'ultima seduta pulita (ultima dose + i passi del suo voto, senza voto = ok; una riga senza voto non scende sotto una dose votata prima; dose ignota → la precedente) — B413, non più «ultima dose − 1 passo»;
2. altrimenti dal **test L-sit** (log `test_l_sit_hold` entro 90 giorni): target ≈ test/3 sul livello d'ingresso;
3. per un atleta non testato: nessun seed, dosi del catalogo.

**Ciclo chiuso (A298, B413).** Il livello vive nello stato (chiave bw_progression) e si muove col feedback: ok +1 passo, easy +2, very_easy +3, hard −1, very_hard −2 nella banda (mai salti di livello); **fatto senza voto = ok** (anche in cima alla banda e per la promozione), anche quando la seduta è solo segnata «fatta» senza feedback; la misura «reps pulite / secondi tenuti sulla serie più debole» fa da base, 2 very_hard di fila → livello giù, promozione dopo 1 seduta in cima alla banda (2 sui livelli a rischio; very_easy in cima promuove subito), deload congelato (−1 serie), in performance serie piene e crescita attiva ma i livelli appesi / di trazione pesante (front lever, T2B, wipers da L1) cambiano livello solo nel ciclo nuovo, livelli lombari solo a mano. Nelle sedute del motore la promozione è automatica; **nelle custom le righe di scala vanno scritte con `progress_mode: "ladder"`**: la dose la calcola l'app il giorno della seduta e la promozione arriva come proposta da confermare con un tap («Switch»). «fixed» solo per una dose volutamente diversa (non muove il livello, salvo una misura). Livello manuale: PUT /api/bw-progression/{family}. Il seed resta il punto di partenza finché il primo feedback non lo scrive.

| Famiglia | Livelli (dal più facile) | Partenza indicata da BW per Daniele |
|---|---|---|
| Compressione a terra | `tuck_l_sit` → `one_leg_l_sit` → `core_l_sit` → `straddle_l_sit` → `v_sit_45` → `v_sit` (terminale `weighted_l_sit`) | L-sit 60 s: `straddle_l_sit` 3×20 s. Dal V-sit serve `compression_pulses` nel blocco |
| L-sit alle parallele (C288) | `l_sit_bars` 10-30 s; a 3×30 s +2 kg (1 kg per caviglia) e si riparte da 20 s | L-sit 60 s: 3×30 s a corpo libero, poi 3×20 s +2 kg. Nei pranzi viene prima della scala a terra, dove la palestra ha le parallele fra gli attrezzi |
| Compressione appesi | `hanging_knee_raise` → `hanging_leg_raise_horizontal` (a 90°) → `knees_to_elbows` → `toes_to_bar` (`hanging_leg_raise` del catalogo arriva alla sbarra: conta come `toes_to_bar`) (poi eccentrica 3 s, 5 s, poi `weighted_hanging_leg_raise` +1 kg) | storico T2B: eccentrica, poi +1 kg alle caviglie |
| Rollout | `ab_wheel_rollout` → `ring_fallout` → `ab_wheel_rollout_standing_wall` → `ab_wheel_rollout_standing_eccentric` → `ab_wheel_rollout_standing` | `ring_fallout` 3×6 (anelli all'altezza del ginocchio). In piedi solo manuale (zona lombare) |
| Dragon flag (panca) | `bench_hip_lift` → `candlestick_hold` → `dragon_flag_tuck_negative` → `dragon_flag_tuck` → straddle neg. → straddle → neg. → `dragon_flag` | `dragon_flag_tuck_negative` 3×4 da 5 s al posto di `v_up` |
| Hollow / plank | `plank` → `rkc_plank` → `core_hollow_hold` → `hollow_rock` → `weighted_hollow_hold` | per lui solo riscaldamento; nei pranzi di catalogo l'hollow lascia il posto al suo core di scala (B413) |
| Front lever | `front_lever_tuck` → `front_lever_advanced_tuck` → `front_lever_one_leg` → `front_lever_straddle` → `front_lever_full` (poi `front_lever_raise`, `front_lever_row`; varianti `front_lever_raise_tuck`, `front_lever_negative`) | straddle 4×10 s. Conta come tirata pesante nelle guardie del contesto (2 per 7 gg; `bw_ladders.heavy_pull_exercise_ids`). **A mano:** mai nelle 24 h prima di limit/strength_long e lontano 48 h dal test trazione (la retest policy non lo conta). Nessuna zavorra |
| Laterale | `side_plank` → `copenhagen_short_lever` → `copenhagen_plank` → `copenhagen_dynamic` (terminale `weighted_side_plank`) | 2 sedute short lever 3×15 s, poi lunga 3×10 s |
| Catena posteriore | `arch_hold` → `back_extension` → `single_leg_back_extension` | obbligatoria con 2 esercizi di compressione in seduta |
| Anti-rotazione | `pallof_press_half_kneeling` → `pallof_press` → `pallof_press_standing_pause` | solo attivazione per lui, tranne nel pranzo HIIT (C289: con carico) |
| Rotazione | `lying_windshield_wiper` → `half_windshield_wiper` → `windshield_wipers` | 2-3×6-12 |
| Spinta orizzontale | `incline_pushup` → `pushup` → `ring_pushup` → `ring_pushup_rto` (terminale `weighted_pushup`) | `ring_pushup` 3×8 → RTO |
| Spinta verticale | `pike_pushup` → `elevated_pike_pushup` → `handstand_pushup_wall` | `elevated_pike_pushup` 3×5 |
| Dip | `ring_support_hold` → `dip` → `ring_dip` (poi `weighted_dip`) | — |
| Trazione a corpo libero | `pullup` → … → `one_arm_pullup` | **non per lui**: 2RM testato, la trazione resta `weighted_pullup` ancorato |
| Squat a una gamba | `box_pistol_squat` → `assisted_pistol_squat` → `shrimp_squat` → `pistol_squat` | — |
| Femorali | `slider_hamstring_curl` → `single_leg_slider_curl` → `nordic_curl_band_assisted` → `nordic_curl` | `nordic_curl` 2×4-8 |

**Budget per seduta:** al massimo `toes_to_bar` **oppure** front lever, più rollout oppure dragon flag, più eventualmente copenhagen. Non tutte le famiglie insieme. Con 2 esercizi di compressione serve un esercizio di catena posteriore (`back_extension`).

`dead_bug`, `plank`, `core_hollow_hold`, `pallof_press` e `plank_shoulder_tap` restano **solo come attivazione** e mai come blocco principale, quando esiste un'alternativa.

**Core dei pranzi di catalogo (B413, chiave di catalogo ladder_pin; C289).** Copenhagen in **un solo pranzo a settimana**, quello braccia. Braccia = laterale al suo livello + L-sit alle parallele (o rollout); gambe = woodchop al cavo 3×8 per lato + rollout (mai Copenhagen né L-sit: cade il giorno prima delle braccia); HIIT = rollout (o L-sit) + Pallof press 3×8 per lato con carico; spinta = L-sit + a settimane alterne rollout o woodchop. Mai livelli appesi, una famiglia per seduta. Con le scale che salgono i pranzi stimano 56-59' invece di 55': accettato da Daniele il 2026-11-04 («se scavalla di qualche minuto fa nulla»), tetto 60'.

## 7. Registro (cosa scrivere nelle note)

- **Per tentativo chiave** (limit, gara, no-take, progetto): `T1 M7 FALL +1`, cioè tentativo, punto più alto, esito ∈ SEND | FALL | TAKE | LET_GO e movimenti provati dopo lo «stop». Lo script conta gli esiti dalle note degli outdoor delle ultime 4 settimane, finché A296 non porta il limit log.
- **Per seduta tecnica:** un solo numero, gli aggiustamenti di piede su **1 problema campione** oppure l'hover x/5 sul crux, più il livello di scala.
- **Fall ladder:** gradino F1-F3, numero di cadute, paura massima 0-10 (una volta per seduta).
- **Outdoor / progetto:** scivolate di piede per giro, scarpetta usata, esito al punto di impegno.
- Nessuna debt card per un log mancante: solo per una chiave non fatta. I log passati non si toccano.

## 8. Progetti correnti — Cima Nikita (8a) e Isatis (7c+), Berdorf

Da ottobre 2026 i progetti attivi sono **due** (Daniele, 2026-10-17): **Cima Nikita** (sotto) e **Isatis 7c+**, progetto di rientro. La beta di Isatis e lo storico dei tentativi stanno nel workspace del coach (`~/Projects/climb-coach/progetti/`, locale, fuori da questo repo pubblico). Le regole sotto valgono per entrambi.

### Cima Nikita

È **un** progetto dentro il programma, non il suo asse. **Non si pianifica attorno alle giornate Nikita.** Non ci sono «settimane Nikita», né restrizioni di 72 h prima di Nikita, né un template settimanale dedicato. Le giornate outdoor seguono le regole outdoor generiche: outdoor-hard (tentativo ≥ RP−2 = giorno dita-hard) e condizioni (≥ 24 h dopo la pioggia).

- **Limitatori dichiarati su Nikita:** pressione sui **piedi piccoli** e la **testa**, cioè impegnarsi e provare fino in fondo.
- **Beta del 21/07:**

| Movimento | Cosa |
|---|---|
| M1 | incrocio al bidito |
| M2 | piede destro nel buco destro (di punta) |
| M3 | la sinistra aggiusta |
| M4 | piede sinistro basso al centro |
| M5 | piede destro |
| M6 | piede sinistro sul nottolino, spinta laterale |
| M7 | mono (medio destro) |
| M8 | piede sinistro aperto e basso, in contropressione («tiro e spingo») |
| M9 | chiusura |
| M10 | catena |

- **Sequenza piedi M2-M8** provata sulla via a corda tesa, col mono solo sfiorato. Suole pulite prima di ogni tentativo (zerbino alla base). A/B di scarpette: morbida da buco/spalmo contro rigida da tacca.
- **Registro per tentativo** (4 campi più il video): `T1 M7 piede R✓ I2 | T2 M8 mov R✓ I3`.
  - Punto più alto M1-M10 o spit.
  - Tipo di caduta: mov (in movimento) | mollato | piede | mano.
  - Routine fatta R✓/R✗.
  - Impegno I0-I3.
  Per lo script vale anche il formato generico `T1 M7 FALL +1`.
- **Sicurezza:**
  - circa 6 carichi veri del mono per giornata;
  - cadute «in lancio» solo con lo spit alla vita o sopra;
  - occhio alla caviglia in uscita da M8;
  - solo spazzole morbide;
  - segni di gesso tolti a fine giornata.

## 9. Blocco note per lo script

Il testo fra i due marcatori qui sotto è stampato da `scripts/athlete_context.py` in «Note atleta». Tienilo corto e aggiornato.

<!-- athlete-context:notes -->
Livelli scale (aggiornati 2026-10-04, partenza consigliata — da confermare alla prima seduta tracciata):
- PIEDI: P2 (flash 7A+/7B, 1 piazzamento, 0 rumore; glued_feet_board a 40°)
- POSIZIONI: Q1 (board 40-45° a 7A+/7B, menu a 3 versioni)
- CADUTE: da valutare (prima seduta di fall_practice: F1 → F2 se paura ≤3)
Limitatori: 1) piedi 2) posizione 3) try-hard. Ogni custom non di recupero ha un blocco tecnica o try-hard con UN target misurabile.
Forza: continua a progredire (carichi SOLO da anchored_load, mai working_loads grezzi, mai il 2RM).
Tasche: mono = medio DESTRO; bi/tridito con la DESTRA. Prima di limit/outdoor: pocket_rampup_hangboard (2-3 dita, destra prima) + single_finger_pocket_rampup (medio destro, piedi appoggiati); solo submassimale su trave, mai mono in palestra; attenzione a pulegge/lombricali.
Core: livello per famiglia nella sezione «Scale corpo libero» dello script (seed in sola lettura); niente dead_bug/plank/plank_shoulder_tap/pallof come blocco principale; front lever mai nelle 24 h prima di limit/strength_long.
Progetto corrente: Cima Nikita 8a (Berdorf) — NON si pianifica attorno a Nikita; registro «T1 M7 piede R✓ I2».
Berdorf: solo ≥24 h dopo la pioggia.
<!-- /athlete-context:notes -->

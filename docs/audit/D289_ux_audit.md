# D289 — Audit UX dell'app in produzione (2026-12-12)

Giro di sola lettura su **climbagent.app** con l'account di Daniele, viewport da 390 px (iframe sulla stessa
origine: la finestra Chrome non si stringeva). Schermate viste: /today, /week, /plan, /coach, menu More,
/reports/weekly, /settings, /outdoor, /session-builder, player guidato (sessione di domenica 13/12 aperta con
Start, che scrive solo nel localStorage del browser; la chiave è stata cancellata subito dopo). Nessuna scrittura
sul server.

Le proposte di D284 (ottobre) sono tutte entrate con A307–A311: qui c'è solo quello che si vede **oggi**.
Le cause indicate sono verificate nel codice.

## 1. Bug: testo sbagliato davanti all'atleta

| # | Dove | Cosa si vede | Causa | Fix | Tipo |
|---|---|---|---|---|---|
| U1 | /reports/weekly, «Day by Day» | `custom cs 7be1cd8c`, `regeneration easy` al posto dei nomi. Sabato: «custom cs 51b1b0cf + regeneration easy» mentre la Week mostra «Casa — trave + addominali» e «Technique Focus» saltata | `report_engine._build_days` (≈ riga 944) passa `s["session_id"]` crudo; il frontend fa `session_id.replace(/_/g, " ")` (`reports/weekly/page.tsx:347`). Lo stub di uno skip è `regeneration_easy`: B389 l'ha corretto nell'aderenza (`_skipped_session_id`) ma non qui | Il backend manda `name` (e per gli skip l'id/nome della sessione saltata via `_skipped_session_id`); il frontend mostra `name` | B, backend + 1 riga FE |
| U2 | Avvisi in /week (card e inline) | «…within 1 day(s) of **custom_cs_51b1b0cf** on 2026-12-12» | `guards_v1.py:362` usa `before[0]['session_id']` invece di `_label(before[0])` | `_label(...)`; test che nessun messaggio contenga `custom_cs_` | B, backend |
| U3 | Today vs Report | Today: «Load **294** / 535». Report della stessa settimana: «Total Load **191**», Actual 191 | `week-progress-bar.tsx:33` somma `session_load_score ?? estimated_load_score`; il report usa `effective_session_load` (`session_load_actual`, B312). Due definizioni dello stesso numero | Il backend espone il carico fatto (`weekly_load_summary.actual_load` o simile, calcolato con `effective_session_load`) e la barra lo legge invece di ricalcolarlo | B, backend + FE |

## 2. Testi e dati grezzi (sforzo piccolo, effetto grande)

- **Date ISO e «day(s)» negli avvisi**: «on 2026-12-13», «within 1 day(s)». Meglio «domenica 13», «il giorno dopo».
  Le frasi nascono in `guards_v1.py` e `key_sessions_v1.py`: o il backend manda anche campi strutturati e il
  frontend compone la frase, o un `_fmt_date()` lato backend (`Sun 13 Dec`).
- **Avvisi ripetuti in /week**: la card «2 alerts this week» e gli avvisi inline sulla card di domenica dicono la
  stessa cosa con lo stesso testo lungo (D284 #6 l'aveva tolto da /today, non da /week).
- **Enum crudi**: «warmup general», «warmup specific», «technique» sotto il nome esercizio nel player;
  «Discipline: lead» in Settings; nel report Progression «back squat», «max hang 7s» (id con spazi) e numeri senza
  unità (`30 → 32`: kg aggiunti? totali?).
- **Slot incoerenti**: «lunch» minuscolo accanto a «Morning», «Afternoon», «Evening».
- **Nomi delle custom con la data dentro**: «Casa — trave + addominali (sab 12/12 mattina)» va su 3 righe a 390 px
  e la data è già nella card. È il coach che li scrive così: regola nel runbook di climb-coach (nome corto, senza
  data), non codice qui.
- **Lingua mista**: interfaccia in inglese, nomi delle sessioni e cue del coach in italiano («4' facili: corsetta…»
  seguito da «Options: brisk walk…»). Per un'app personale l'italiano ovunque sarebbe più leggibile, ma è un
  lavoro grosso (i18n): da decidere, non da fare di riflesso.

## 3. Gerarchia e densità

- **/today con la giornata chiusa**: sopra c'è la card del giorno (2 sessioni fatte/saltate), sotto 5 blocchi che
  non chiedono niente — Performance, «Show outdoor conditions», «Ask your coach», «Your feedback adapts your
  training» (spiegone di onboarding, chiuso per dispositivo in localStorage), citazione, «Did you know?». Manca
  l'unica cosa utile la sera: **cosa c'è domani** (domenica: Boulder Forest, chiave tecnica, ~84 min, 2 avvisi).
  Proposta: con tutte le sessioni di oggi chiuse, una card «Domani» compatta subito sotto; il banner feedback
  sparisce da solo dopo N feedback dati (non per dispositivo).
- **Card dentro card** (/today e /week): il giorno è una card con bordo, ogni sessione un'altra card con bordo.
  A 390 px si perdono ~40 px di larghezza e i titoli vanno a capo 3–4 volte. Proposta: sessioni come righe
  separate da un divisore dentro la card del giorno, bordo solo sulla sessione attiva.
- **/week è lunga 4.700 px**: 7 giorni sempre espansi con tutte le card. Proposta: giorni passati compressi a una
  riga (nome · stato · durata), aperti al tap; oggi e i giorni futuri espansi.
- **«Regenerate Macrocycle» è il secondo elemento di /plan**, grande, subito sotto la timeline. È l'azione più
  invasiva dell'app: va in fondo alla pagina o in un menu ⋯, con il testo «completate preservate» nel dialog.
- **Timeline di /plan**: «Deload» spezzato in «Del / oad» (`macrocycle-timeline.tsx:162`, `break-words` su un
  segmento da 1 settimana). Etichetta abbreviata («DL») o ellissi.
- **Report**: il calo di carico è in rosso (`-11.1%`) anche quando è voluto (deload/performance); «Trained» e
  «Rest respected» nel calendario sono due verdi quasi uguali.

## 4. Player guidato

Buono dopo A307/B411 (prescrizione grande, Done/Skip fissi, «Next ·»). Due cose:

- **Il target misurabile è sepolto**: in «Three-Attempt Comp» l'obiettivo («6 blocchi un grado sopra il flash,
  7B/7B+, max 3 tentativi») sta nel corsivo grigio dentro «How to». La regola di A293 è proprio «un target
  misurabile» per blocco tecnica/try-hard: merita una riga «Target» in evidenza sotto la prescrizione.
- **Il risultato del target non si registra**: dopo il blocco ci sono solo le pill di difficoltà e «Add note».
  Un campo «chiusi X/6» (o scivolate di piede per la tecnica, come `technique_target` dell'outdoor, A329)
  chiuderebbe il cerchio con un dato vero invece di una nota libera. Da valutare con il coach (schema del log).

## 5. Piccoli

- Nessuna `not-found.tsx`: un URL sbagliato (es. `/reports`) dà la 404 bianca di Next dentro un'app scura.
- Scrollbar orizzontale visibile sotto le chip (coach, settings) su desktop; su iPhone non si vede.
- Coach nel menu More: va bene finché il coach vive su Telegram (climb-coach); da rivedere se torna centrale in app.

## 6. Proposta di brief

| Brief | Contenuto | File | Rischio | Sforzo |
|---|---|---|---|---|
| **D289-1 — testi del report e degli avvisi** (B) | U1, U2, date leggibili e «day(s)» negli avvisi, unità e nomi nella Progression | `report_engine.py`, `guards_v1.py`, `key_sessions_v1.py` (solo stringhe), `reports/weekly/page.tsx` | Basso (nessun modulo ad alto rischio; i test che confrontano le stringhe vanno aggiornati) | S |
| **D289-2 — un solo carico settimanale** (B) | U3: il backend dà il carico fatto, Today e Week lo leggono | `report_engine.py` / router week, `week-progress-bar.tsx` | Basso | S |
| **D289-3 — /today e /week più asciutte** (A) | card «Domani», banner feedback a soglia, sessioni come righe nel giorno, giorni passati compressi, avvisi una volta sola in /week, «Regenerate» in fondo a /plan, «Deload», enum crudi, not-found | `today/page.tsx`, `day-card.tsx`, `session-card.tsx`, `week/page.tsx`, `plan/page.tsx`, `macrocycle-timeline.tsx` | Solo frontend: branch + preview + OK | M |
| **D289-4 — target del blocco nel player** (A) | riga «Target» in evidenza; (fase 2, da decidere) campo risultato nel log | `guided-exercise-step.tsx`; fase 2 anche schema log → analisi prima | FE: preview; fase 2: alto | S / M |

Fuori da questo repo: nomi corti delle custom (runbook di climb-coach).

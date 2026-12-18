# A340 — Fase 1: analisi (sola lettura)

**Data:** 2026-12-18 · **Brief:** `docs/briefs/A340_mcp_connector.md` · **Stato:** approvata da Daniele il 2026-12-18 (primo STOP superato)

Metodo: esperimenti OAuth reali sull'istanza Clerk **dev** (poi riportata identica), spike eseguibili su SDK e percorso
interno, prove in memoria su una copia dello stato live (nessuna scrittura in produzione), due revisioni avversarie e una
di completezza. Dove un punto non è stato provato, è scritto.

## 0. Esito

Fattibile come descritto, senza nuovi segreti e senza toccare il motore. Il brief va corretto in alcuni punti (§10), il
più importante: **nelle scritture la protezione del passato non è nel motore, deve stare nel connettore**.

## 1. Formato dei token Clerk (S1)

Tutti JWT RS256, **stessa chiave** (`kid`). `oauth_jwt_access_tokens: true` su dev e prod.

| Token | `typ` | `cat` | Segni distintivi | REST oggi | REST con S1 |
|---|---|---|---|---|---|
| Sessione (browser) | `JWT` | `cl_B7d4PD111AAA` | `sid`, `sts`, `azp`; niente `aud` | accettato | accettato |
| Sessione nativa (runbook del coach) | `JWT` | `cl_B7d4PD111AAA` | come sopra, senza `azp` | accettato | accettato |
| Access token OAuth | `at+jwt` | — | `client_id`, `scope`, `jti`; 24 h | **accettato** | rifiutato |
| ID token OIDC | `JWT` | `cl_B7d4PD444AAA` | `aud`, `at_hash`, `sid` | **accettato** | rifiutato |

- **S1 è confermato e più largo del brief:** passa anche l'ID token. Rifiutare solo `typ: at+jwt` non basta.
- **Non è sfruttabile oggi in prod:** zero client OAuth (elenco normale e CIMD). Su un'istanza pulita con tutti i toggle
  spenti il client di Claude riceve `401 invalid_client`. Lo diventa appena esiste un client.
- Il fix tocca **solo** `backend/api/auth.py`: 97 rotte su 106 passano da lì, le altre 9 non leggono token Clerk.
- Regola: RS256, issuer derivato da `CLERK_JWKS_URL`, `exp/iat/iss/sub/sid` presenti, `typ` = `JWT`, `cat` di sessione,
  `sts` assente o `active`, nessuno tra `aud`, `client_id`, `scope`, `at_hash`. Niente allowlist su `azp` (romperebbe il
  runbook del coach). Provata su 39 forme di token: 0 errori (la regola attuale ne sbaglia 24). Nessun test esistente si
  rompe.
- **Controllo prima del deploy, fatto il 2026-12-18** su un token di sessione reale di produzione (account di Daniele,
  sessione poi revocata): stessa forma di dev (`cat`, `sts`, issuer), la regola lo accetta.

## 2. Verifica in Python

PyJWT + il client JWKS esistente. **Nessun `CLERK_SECRET_KEY` su Railway** (oggi non c'è: `docs/DEPLOYMENT.md:37` è
superato). Su `/mcp`: `typ` = `at+jwt`, issuer, `exp`, `aud` = `MCP_PUBLIC_URL`, `client_id` presente, niente `sid`, scope
richiesto. Provato su 47 forme: 0 errori e nessun token valido su entrambi i lati.

- Un access token JWT **non si revoca**: resta valido fino a 24 h. L'interruttore immediato è nostro (`MCP_ENABLED` e
  allowlist, controllati a ogni richiesta).
- JWKS irraggiungibile → 503, mai 401: un 401 spinge Claude a rifare il login. `PyJWKClientConnectionError` è una
  sottoclasse di `PyJWTError`, quindi va gestita a parte.

## 3. Registrazione di Claude su Clerk

**CIMD con soli client pre-registrati; DCR spenta, sempre** (con DCR accesa chiunque registra un client senza
credenziali: provato, 201). La configurazione sotto è stata provata su dev dall'inizio alla fine: consenso → token con
`aud` giusto → refresh che conserva `aud`. Claude non pre-registrato e VS Code vengono rifiutati; chiedere `email` dà
`invalid_scope`; senza `openid` non viene emesso nessun ID token.

Passi per Daniele (Fase 4, dopo S1 in prod), in Dashboard → OAuth applications:

1. *Settings*: Include Audience ON · formato access token JWT · Require PKCE ON · grace period del refresh token 30 s
   (oggi 0: una risposta persa scollega Claude).
2. *Applications* → Add → Pre-register CIMD client: `https://claude.ai/oauth/mcp-oauth-client-metadata`, scope solo
   `profile`. Lo stato dei metadati deve essere OK.
3. *Settings → Client onboarding*: Publish CIMD support ON + Client admission = *Pre-registered clients only*, salvati
   insieme. **Non** usare «Allow public clients to connect» nel wizard MCP: apre a qualsiasi client CIMD.

- Scope: `profile` (provato). Uno scope dedicato (`plan:manage`) sarebbe più stretto, ma si crea solo dalla dashboard e
  non è stato provato: resta una miglioria.
- Refresh: `offline_access` è già nei metadati e Clerk lo aggiunge da solo. Refresh token 10 anni, ruotato a ogni uso.
- `MCP_PUBLIC_URL` = URL scritto in Claude = `https://web-production-fb1e9.up.railway.app/mcp`, senza barra finale.

## 4. SDK

**`mcp==2.3.0`** (stabile, nessun avviso noto; il minimo 1.23.0 del brief è superato: il fix sull'audience è in 2.2.0).
Classe `MCPServer`, `TokenVerifier`, `AuthSettings(validate_token_resource=True)`,
`streamable_http_app(stateless_http=True, json_response=True)`. Aggiunge 8 pacchetti e non ne sposta nessuno.

- Seguire i docs **del tag v2.3.0**: il sito live descrive `main`, con opzioni che 2.3.0 non ha.
- Montaggio con `Route` esatte e costruzione dentro il `lifespan`. `Mount("/")` cambierebbe i 404/405 dell'API esistente.
- L'SDK serve solo `/.well-known/oauth-protected-resource/mcp`; il percorso radice va aggiunto a mano.
- `GET /mcp` autenticato apre uno stream infinito: rispondere 405 noi.
- `log_level="WARNING"`: altrimenti l'SDK accende i log INFO globali, con gli URL Supabase e gli id utente interi.
- Una configurazione sbagliata del connettore **non deve fermare l'API**: oggi, con `MCP_PUBLIC_URL` vuota, l'app non parte.
- `fastapi`, `starlette`, `uvicorn` e `pydantic` non sono pinnati: cambiare `requirements.txt` può aggiornarli al deploy.
  La spike passa su entrambe le versioni. Motivo in più per mandare S1 da solo.

## 5. Percorso interno

**Chiamata ASGI in-process** (`httpx.ASGITransport`), con una differenza dal brief: l'identità non è un header con un
segreto ma un oggetto Python in una chiave dello scope ASGI, letto come primo ramo di `deps.get_user_id`. Nessuna
richiesta HTTP può esprimerla: 12 tipi di tentativo su uvicorn reale, nessuno passato. Costo misurato in locale: +3 ms,
+18 ms con lo stato reale; latenza in prod non misurata.

- Chiamare direttamente le funzioni dei router è scartato: salta il controllo abbonamento (una scrittura è passata).
- Tool tutti `async`; mai tenere `user_write_lock` durante un `await` (deadlock riprodotto). Un lock per utente nel
  connettore, perché `GET /api/week` salva senza lock.
- Allowlist di **operazioni**, non di percorsi: `/events` trasporta anche `remove_session`, `mark_done`, ecc.

## 6. Dimensioni (R7: 6 000 caratteri)

| Tool | Endpoint grezzo | Proiettato (min / mediana / max) |
|---|---|---|
| `get_athlete_context` | — | 4 150 (3 276 col taglio attuale a 3 500) |
| `get_week` | 6–271 KB | 610 / 2 239 / 3 063 |
| `get_session` | 2–83 KB | 291 / 2 234 / 4 795 (massimo storico 5 394) |
| `get_history` 28 gg | 34 KB | 3 846 / 5 141 / 5 695 |
| `suggest_sessions` | 1–3 KB | 117 – 2 176 |

R7 regge. Solo `get_history` è stretto: il troncamento serve davvero nei mesi con molto outdoor (non misurato).
Il blocco atleta non contiene «ultimi 7 giorni» come dice il §4 del brief: va aggiunto dal connettore (+672 caratteri).
Nessun dato Garmin; contiene però le note libere dell'atleta e gli eventuali segnali di dolore. Va bene per Daniele, è da
decidere prima di aprire ad altri.

## 7. Dry run

- **quick-add** = `add_planned_session` (344 confronti), mai `add_generated_session`. L'anteprima via `/events` sbaglia
  però `key_status` in 9 casi su 258. Con un campo `dry_run` sull'endpoint è identica (129/129).
- **edit-exercise** non ha equivalente in `/events` e non ha dry run. Stessa soluzione.
- **move / skip / restore**: dry run fedele, ma la ripianificazione automatica di una chiave si vede **solo** in
  `would_auto_reschedule` (231/231 corretto). L'anteprima deve mostrarlo.
- Un dry run non scrive nulla. Il `GET` che lo precede sì, al massimo una volta (settimana stale o mai aperta).

## 8. `COACH_ATHLETE_CONTEXT`

Con il flag a `0`, `load_context` restituisce `None`. Si sposta il corpo in `build_context` (senza flag), usato dal
connettore con `max_chars=5000`; il coach resta identico.

## 9. Tabella finale dei tool di scrittura

Regole comuni, in un solo controllo su un `GET` fresco: piano non in pausa · ogni data ≥ oggi (mai prima della data del
server) · bersaglio trovato una volta sola con `(date, slot, session_ref)` · stato ammesso.

| Tool | Parametri | Note rispetto al brief |
|---|---|---|
| `move_session` | `from_date, from_slot, session_ref, to_date, to_slot` | Stessa settimana soltanto (il motore risponde 422). Slot d'arrivo libero: oggi il motore sovrascrive la sessione che c'è |
| `skip_session` | `date, slot, session_ref` | Mostra l'eventuale ripianificazione automatica |
| `restore_session` | `date, slot, session_ref` | Inviare **solo data + slot**: con `session_ref` il motore può cancellare dal registro una sessione fatta lo stesso giorno. Aggiunge `undo_auto_reschedule`, altrimenti restano due copie della chiave |
| `add_session` | `date, slot, session_id, place` (`home` o `gym_id`) | Id tra suggerite + supplementari; attrezzatura verificata sul luogo scelto, con l'elenco **espanso** del motore |
| `edit_exercise` | `date, slot, session_ref, exercise_id, position?, suggested_grade?, notes?, clear?` | Via `grade_scale` (permetterebbe un grado anche su un riscaldamento). `position` perché un esercizio può comparire due volte. Custom escluse |

Lettura: `get_week` restituisce sempre `slot`, nomi e id delle palestre e **non** `plan_revision`; `get_session` numera le
righe; `suggest_sessions` solo settimana corrente in v0 (l'endpoint legge sempre quella, qualunque data si chieda);
`get_history` usa anche `/api/outdoor/sessions`.

## 10. Correzioni al brief

1. **R3:** il motore non è la seconda linea. Rifiuta solo lo spostamento e la modifica di sessioni fatte/saltate; skip,
   restore, add e edit su un giorno passato, e skip/restore su una sessione fatta, rispondono 200 e scrivono.
2. **W3:** `base_revision` non lega la conferma all'anteprima: anteprima di A e conferma di B passa (provato). Serve un
   codice restituito dall'anteprima: hash di tool + argomenti + revisione.
3. **W3:** solo `code == "stale_plan"` vuol dire «rifai l'anteprima»; gli altri 409 (pausa, indice) hanno altri messaggi.
4. **R4:** `suggest-sessions` filtra per luogo e non guarda l'attrezzatura; quick-add accetta tutto. Il controllo lo fa il
   connettore.
5. **§1, contratto:** `edit_exercise` non è «un tap»: nessuna schermata dell'app chiama quell'endpoint.
6. **R1:** allowlist per operazione + una lettura di stato proiettata (palestre, pausa, fine ciclo).
7. **R8:** senza `today`, tra mezzanotte e l'una in Italia il server è ancora a ieri: obbligatorio nelle scritture.
8. **R9:** per l'SDK `destructiveHint: false` significa «solo aggiunte». Su move, skip, restore ed edit va `true`.
9. **R11 / criterio 5:** i log INFO non escono in prod. La riga per chiamata va a WARNING; «coach usage log vuoto» non
   prova nulla → test R2 + nessuna riga nuova in `coach_messages`.
10. **`week_offset`:** l'endpoint usa numeri di settimana da 1 e `0` = corrente. Offset −1 nella prima settimana di un
    ciclo restituisce la corrente: calcolare dal lunedì e verificare `start_date`.
11. **§6:** scope mancante → 403; utente fuori allowlist → errore del tool, mai 401; niente test sull'header interno.
    Immutabilità misurata sul piano salvato, escluso `resolved` delle sessioni passate mai segnate.
12. **Fase 4, hash:** includere `session_completion_log`, `feedback_log` e log outdoor, non solo i giorni del piano.
13. **Rollback:** spegnere i toggle non blocca un client pre-registrato. `MCP_ENABLED` via, poi eliminare Claude in Clerk.
14. **Account senza macrociclo:** controllo unico in testa a ogni tool (oggi `get_history` darebbe una storia vuota).

**Quando fare la prova reale:** il ciclo finisce il 2027-01-03 e tra il 18 e il 27 dicembre non ci sono sessioni in
programma. Gran parte dell'Appendice B ha senso solo con il ciclo nuovo, o aggiungendo prima una sessione.

**Limite di v0:** non c'è un tool per togliere una sessione appena aggiunta; si fa nell'app. Va scritto nel testo del tool.

## 11. Trovati per strada (fuori da A340)

- `POST /events` `mark_planned` con l'id dello stub cancella dal registro una sessione fatta lo stesso giorno. L'app manda
  proprio quell'id → candidato bugfix.
- `suggest-sessions` ignora la settimana della data richiesta, anche nell'app.
- `plan_revision.py:175` e `deps.py:479,485` scrivono l'id utente intero nei log (regola B285).
- Un guasto del database durante il login diventa 401 «Invalid token» e manda l'utente al login (`deps.py:199`).
- Il Clerk SDK del frontend (3.2.0) accetta un ID token come sessione: solo gusci di pagina, nessun dato.
- Scheda *quick-add*: un giorno già `done` resta `done` anche con una sessione nuova da fare.

## 12. Non verificato

Scope dedicato `plan:manage` · latenza in prod · backend Supabase nei test del
connettore · connettore aggiunto dall'app mobile (la documentazione descrive solo web e desktop, poi uso da mobile).

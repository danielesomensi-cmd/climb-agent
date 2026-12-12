# D290 — climb-agent come app nativa? Memo decisionale (2026-12-13)

Sola lettura: ricerca sul codice di climb-agent e di climbritz (l'altra app di Daniele, Capacitor, sull'App Store dal 2026-11-30) e sulle regole degli store. Domanda di Daniele: «ha senso pubblicare come app o no?».

**In breve:** no. Resta una PWA. Con un guscio nativo guadagneresti davvero una cosa sola: l'avviso di fine riposo quando il telefono è bloccato o sei in un'altra app. Non risulta che oggi ti manchi. Lo store non ha senso con la postura attuale.

---

### 1. Come funziona climbritz
- **Un solo codice per web e app.** È lo stesso Next.js 14 per web (Vercel) e app. Con `NEXT_PUBLIC_MOBILE=true` si ottiene un export statico in `out/`. Capacitor 8 lo copia nei progetti iOS e Android e lo serve dal pacchetto dell'app sotto l'hostname `app.climbritz.app` (origin iOS `capacitor://app.climbritz.app`, Android `https://app.climbritz.app`). Le API stanno su FastAPI/Railway.
- **Vincoli fissi del codice.** Niente route dinamiche, niente middleware o API route di Next, niente `next/image`, navigazione solo lato client. Clerk passa da `@clerk/clerk-react` e non da `@clerk/nextjs`, che è incompatibile con l'export statico. L'accesso è solo email+password, con login social e captcha spenti. Gli origin nativi sono sia in Clerk sia nel CORS, più `allowedRedirectProtocols=['capacitor:']`.
- **Perché è un'app.** Serve il BLE per la Kilter, che su iOS non esiste per il web. Usa anche i plugin haptics e keep-awake.
- **Una release, in 8 passi:**
  1. suite verdi;
  2. aumento del numero di build;
  3. commit e push;
  4. smoke test sull'iPhone vero con `devicectl`;
  5. `~/deploy_climbritz.sh N`, che fa build, cap sync, archive e upload in 5-10 minuti, più 10-45 minuti di elaborazione Apple;
  6. aggiunta della build al gruppo TestFlight "Public Beta";
  7. Android: `bundleRelease` e Play Console (create release → save → submit for review);
  8. tag e riga in PROJECT_STATUS.
- **Gratis, senza pagamenti in app** (3.1.1), con cancellazione account in app. È sull'App Store dal 30/11 (1.1.0 build 36, inviata il 29/11). Android è fermo in closed testing da giugno: per la produzione servono 12 tester per 14 giorni.

### 2. Cosa ci guadagneresti tu come atleta (verificato nel codice)

**Cosa la PWA fa già** (iOS recente, app sulla Home):
- **Schermo acceso** in guided, session builder, tabata, mobility e nel timer di recupero della free session (`useWakeLock`). Il lock si riprende al ritorno in primo piano (A286). Per le app installate funziona da iOS 18.4.
- **Beep sintetizzati con Web Audio.** L'audio si sblocca al primo tocco e riparte al ritorno in primo piano. Ci sono il 3-2-1 e il triplo beep di fine riposo, programmato sull'orologio audio (B397), più la voce «Go/Rest».
- **Tick aptico su iPhone** con il trucco dello switch nascosto (A247), ma solo dentro un tocco.
- **Timer sull'orologio reale.** Se lo schermo si spegne a metà riposo, il timer non perde tempo e non avanza da solo. Al ritorno mostra il ritardo e aspetta il tuo tap (B332).
- **Apertura offline a freddo** con il service worker (A245/B292) e installazione guidata (A260).
- **I dati non si perdono.** Le app sulla Home non subiscono la cancellazione dello storage dopo 7 giorni (WebKit, 2020) e lo stato è comunque su Supabase. L'argomento «niente perdita di localStorage» della voce di backlog non regge.

**Cosa iOS non dà al web e un guscio nativo sì:**
1. **Avviso di fine riposo con il telefono bloccato o in un'altra app.** Oggi JS e audio vengono sospesi: niente suono e niente avviso, lo scopri solo quando riguardi lo schermo.
   - Con il nativo basta una notifica locale programmata all'inizio del riposo. Arriva anche a schermo bloccato e offline, e probabilmente anche sul Garmin se le notifiche smart sono attive (da verificare).
   - Sul web l'unica strada è un Web Push mandato dal server a fine riposo. Servono chiavi VAPID, una tabella delle iscrizioni, uno scheduler su Railway che sopravviva ai deploy e la rete in palestra. Non vale la pena.
   - **È l'unico guadagno che conta.**
2. **Vibrazione a fine timer.** Su iOS `navigator.vibrate` non esiste e il tick dello switch vuole un tocco: a fine riposo su iPhone oggi c'è solo il suono. Con il nativo, `@capacitor/haptics` vibra direttamente dal timer.
3. **Beep con il silenzioso attivo senza fermare Spotify.** Web Audio rispetta il tasto silenzioso. `audioSession='playback'` lo aggira ma ferma la musica, per questo B397 l'ha scartato. Col nativo serve una configurazione AVAudioSession in Swift: il guscio da solo non basta.
4. **Countdown sulla schermata di blocco o nella Dynamic Island (Live Activity).** Solo nativo, con un'estensione Swift: è lavoro vero.

**Cosa non guadagni:** promemoria (c'è già il bot Telegram), installazione (per te è già fatta), HealthKit (va contro la regola «nessun dato di salute nel repo pubblico» e alza lo scrutinio in review).

Nel bug-inbox del coach e nelle lessons non c'è nessuna segnalazione «non ho sentito la fine del riposo a schermo bloccato». I problemi segnalati sui timer sono stati risolti tutti nel web (B405, B411, B397).

### 3. Costi e rischi

**Due modi di fare il guscio:**
- **(a) Guscio che carica il sito** (`server.url=https://climbagent.app`).
  - Pro: nessun refactor; ogni deploy web arriva da solo; CORS e Clerk sono già a posto, perché l'origin è proprio climbagent.app.
  - Contro: Capacitor scrive «not intended for use in production».
  - Contro: in WKWebView il service worker non c'è senza App-Bound Domains, che in climbritz bloccava il bridge di Capacitor (B021). Quindi probabilmente perdi l'apertura offline a freddo.
  - Contro: il login Google in una WebView è bloccato (`disallowed_useragent`). Se entri con Google ti serve email+password.
- **(b) Export statico come climbritz.** In climb-agent oggi lo bloccano:
  - `src/proxy.ts` (clerkMiddleware con `auth.protect`);
  - `/onboarding/welcome`, server component con `auth()` e `redirect`;
  - 6 route dinamiche con id a runtime;
  - `@clerk/nextjs` nel layout e `next/image` in 6 file.
  - In più ci sono le trappole Clerk/WebView di climbritz (B021 e B-AUTH-PERSIST), e in prod climb-agent ha **Google OAuth e captcha Turnstile al sign-up accesi**. L'ho verificato oggi su clerk.climbagent.app, mentre climbritz li ha spenti.
  - Sono settimane, non gli «1-2 giorni» del backlog.

**Doppio canale di aggiornamento.** In 60 giorni ci sono stati 74 commit su `frontend/` (62 sul ramo principale), in 17 giorni diversi. Con l'export statico, per restare allineati servirebbero circa 2 release native a settimana, altrimenti l'app resta indietro. Inoltre le build vecchie restano installate per mesi e il backend deve restare compatibile con loro (lezione A325). Oggi il service worker aggiorna tutti in un giorno.

**Cosa costano le release, dall'esperienza climbritz:**
- Da build 3 (29/05) a build 37 (13/12): oltre 30 upload in 6,5 mesi.
- Incidenti pagati:
  - **B021**, una notte su Clerk prod: origin_invalid, cookie SameSite, WKAppBoundDomains, captcha nella WebView;
  - circa 2 ore sulla firma (build 3) e keychain bloccato 3 volte;
  - build 17 uscita con un `out/` vecchio;
  - 403 per un contratto Apple non accettato;
  - un entitlement che rompeva l'archive (build 31);
  - **build 33 e 34 in crash all'avvio su iOS 27** (UIScene obbligatorio; il simulatore 26.4 non lo mostrava);
  - errore 90186 per la versione scritta fissa nello script (build 37);
  - **sign-up da iOS impossibile per tutti** finché non l'ha scoperto un utente reale;
  - link TestFlight pubblico morto perché le build non entravano nel gruppo;
  - tester Android fermi alla release del 17/10 fino al 29/11, perché gli AAB venivano caricati ma mai inviati in review.
- Costi ricorrenti: certificato Distribution annuale, password app-specific, contratti Apple, build TestFlight che scadono dopo 90 giorni, e un SDK all'anno che può rompere l'avvio.
- Soldi: Apple costa 99 USD/anno, già pagati per climbritz, e la quota Play è già pagata. **Il costo vero è il tempo.**

**Solo per lo store (opzione C):**
- **Pagamenti.**
  - Il checkout Stripe dentro l'app vuol dire rifiuto per la 3.1.1. La 3.1.3(b) chiede l'IAP anche per riconoscere un abbonamento comprato sul web.
  - UE: il link esterno richiede l'entitlement e costa il 15% (10% per i piccoli sviluppatori) dal 1/10/2026, con una scelta vincolante per 12 mesi.
  - USA: oggi i link sono ammessi (3.1.1(a)). La Ninth Circuit (11/12/2025) permette però ad Apple una commissione limitata ai costi, ancora da fissare, e la Corte Suprema discute il caso l'11/01/2027. Il quadro è instabile.
  - Con il guard fail-closed, un utente arrivato dallo store non avrebbe modo di pagare e resterebbe fuori. In pratica servono l'IAP oppure l'app gratis (`SUBSCRIPTION_ENFORCED=0`).
- **5.1.1(v), cancellazione account.** Oggi c'è solo «Reset & Restart»: `DELETE /api/state` azzera lo stato e i log outdoor, ma l'utente Clerk, i session_logs e la riga dell'abbonamento restano.
- **4.8, login.** Con Google attivo serve anche Sign in with Apple, oppure bisogna togliere Google.
- **5.1.2(i), AI di terzi.** Il coach manda dati personali ad Anthropic: serve un consenso esplicito.
- **4.2, funzionalità minima.** Un guscio sottile attorno al sito rischia il rifiuto.
- **Dati di salute.** Dolore e limitazioni finiscono nella categoria salute del privacy label, e i claim vanno tenuti sobri.
- **Android.** Per la produzione servono 12 tester per 14 giorni continui (account personali creati dopo il 13/11/2023). climbritz è fermo lì da 6 mesi.

### 4. Opzioni
- **A) Restare PWA.**
  - Lavoro: zero. Quello che iOS concede al web è già usato tutto.
  - Buchi che restano: fine riposo con il telefono bloccato o in un'altra app, vibrazione a fine timer, beep con il silenzioso attivo.
  - Mitigazione gratis: in palestra lasci l'app aperta (il wake lock tiene lo schermo acceso) e la suoneria attiva; se nel riposo usi il telefono, usi il timer dell'orologio.
- **B) Guscio solo per te, iOS, TestFlight interno** (nessuna review, build valide 90 giorni).
  - Come: Capacitor con `server.url` sul sito, 3 plugin (local-notifications, haptics, keep-awake) e SceneDelegate copiato da climbritz.
  - Lavoro: il guscio è circa mezza giornata. Il grosso è programmare e annullare bene la notifica in 7 timer (guided, custom rest, custom exercise, circuit, mobility, tabata, free-session rest), senza notifiche fantasma dopo un tap, una pausa o un reset. Stimo 2-4 giorni con prove sul telefono.
  - Poi quasi niente: il web non cambia, si ricompila solo per un nuovo SDK o plugin e ogni 90 giorni.
  - Rischi: l'apertura offline a freddo e il login Google.
- **C) Pubblicazione completa sugli store.** Tutto B, più l'export statico (o il rischio 4.2), la cancellazione account, Sign in with Apple, il consenso AI, la decisione sui pagamenti, il privacy label, la review, Android con i 12 tester e il doppio canale. Sono settimane, più costi ricorrenti, per un pubblico che oggi non c'è: 11 utenti esterni, 1 sola sessione completata, marketing in pausa.

### 5. Raccomandazione
**A.** Niente store e niente guscio per ora. climbritz è un'app perché senza BLE non funzionerebbe; climb-agent funziona già, e il nativo aggiunge un solo guadagno reale che finora non ti è mancato.

**Cosa mi farebbe cambiare idea:**
- **Verso B:** se nelle prossime 2 settimane ti capita almeno 3 volte di sforare un riposo perché il telefono era bloccato o eri in un'altra app. Segnalo nella bug-inbox del coach. In quel caso B, solo iOS, solo TestFlight interno, solo notifica locale di fine riposo più vibrazione.
- **Verso C:** solo se si riapre GTM-07 (un utente non-autore completa 3 sessioni in 14 giorni) **e** risulta che gli utenti iPhone si perdono all'installazione. Prima di C vanno decisi i pagamenti (gratis o IAP) e fatta una vera cancellazione account.

**A margine:** la voce «Capacitor Native Wrap» in `docs/ROADMAP_BACKLOG.md` va corretta: l'esperienza climbritz smentisce sia la stima di 1-2 giorni sia l'argomento del localStorage.

## Fonti

- firt.dev, iOS PWA Compatibility (aggiornato 13/10/2026): Vibration API non supportata; Screen Wake Lock 16.4, 18.4 per le PWA installate; Web Push e Badging 16.4 solo installate; Background Sync/Fetch e beforeinstallprompt non supportati — https://firt.dev/notes/pwa-ios/
- WebKit bug 254545, Wake Lock non funzionava nelle Home Screen Web App (aperto 2023; secondo fonti secondarie risolto in iOS 18.4) — https://bugs.webkit.org/show_bug.cgi?id=254545
- WebKit blog, Web Push for Web Apps on iOS and iPadOS (16/02/2023, iOS 16.4, solo app sulla Home) — https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/
- WebKit blog, Meet Declarative Web Push (2025, iOS 18.4) — https://webkit.org/?p=16535
- WebKit blog, Full Third-Party Cookie Blocking and More (24/03/2020): le app sulla Home hanno un proprio contatore e non si prevede la cancellazione dei dati first-party — https://webkit.org/blog/10218/full-third-party-cookie-blocking-and-more/
- WebKit bug 237322, Web Audio muto con il tasto silenzioso; MDN Audio Session API — https://bugs.webkit.org/show_bug.cgi?id=237322 , https://developer.mozilla.org/en-US/docs/Web/API/Audio_Session_API
- Apple App Review Guidelines (consultate il 13/12/2026): 3.1.1, 3.1.1(a) eccezione per lo storefront USA, 3.1.3(b), 4.2, 4.8, 5.1.1(v), 5.1.2(i) AI di terzi, 2.5.4, 1.4.1, 5.1.3 — https://developer.apple.com/app-store/review/guidelines/
- Ninth Circuit, Epic v. Apple n. 25-2935 (11/12/2025): oltraggio confermato, divieto totale di commissione annullato, commissione limitata ai costi da fissare dopo il rinvio — https://law.justia.com/cases/federal/appellate-courts/ca9/25-2935/25-2935-2025-12-11.html
- SCOTUSblog, Apple v. Epic n. 25-1311: certiorari concesso il 30/06/2026, limitato allo standard dell'oltraggio; discussione l'11/01/2027 — https://www.scotusblog.com/cases/case-files/apple-inc-v-epic-games-inc-2/ ; MacRumors 30/06/2026 — https://www.macrumors.com/2026/06/30/apple-epic-games-supreme-court/
- Apple Newsroom (18/08/2026): nuove condizioni UE dal 1/10/2026 — IAP 26%, pagamento alternativo 20%, link esterni 15% (10% per i programmi piccoli) — https://www.apple.com/newsroom/2026/08/apple-announces-changes-for-apps-in-the-european-union/
- Google Play Console Help: account personali creati dopo il 13/11/2023, closed test con almeno 12 tester per 14 giorni continui prima della produzione (consultato il 13/12/2026) — https://support.google.com/googleplay/android-developer/answer/14151465
- Apple Developer Program: 99 USD per anno di iscrizione — https://developer.apple.com/programs/enroll/
- Apple TestFlight: 100 tester interni, 10.000 esterni; i gruppi esterni richiedono la review — https://developer.apple.com/testflight/
- Capacitor config docs: server.url «not intended for use in production»; iosScheme non può essere http/https — https://capacitorjs.com/docs/config
- Capacitor Local Notifications: notifiche programmate sul dispositivo senza server — https://capacitorjs.com/docs/apis/local-notifications
- Google Developers Blog (giugno 2021): OAuth bloccato nelle WebView incorporate (WKWebView), errore disallowed_useragent — https://developers.googleblog.com/2021/06/upcoming-security-changes-to-googles-oauth-2.0-authorization-endpoint.html
- WebKit App-Bound Domains (2020) e Apple Developer Forums sui service worker in WKWebView — https://webkit.org/?p=10882 , https://developer.apple.com/forums/thread/773539
- Clerk FAPI pubblica /v1/environment, letta il 13/12/2026: clerk.climbagent.app ha social=['oauth_google'] e sign_up.captcha_enabled=True (Turnstile); clerk.climbritz.app non ha social né captcha
- Doc locali di climbritz: /Users/danielesomensi/Projects/climbritz/CLAUDE.md, PROJECT_STATUS.md, docs/STORE_RELEASE_RUNBOOK.md, docs/IOS_DEPLOY_RUNBOOK.md, docs/CLERK_CAPACITOR_AUTH.md, docs/archive/PROJECT_STATUS_HISTORY.md, capacitor.config.ts, next.config.js, package.json, ROADMAP_ACTIVE.md:78
- Doc locali di climb-agent: CLAUDE.md, PROJECT_BRIEF.md, docs/FRONTEND.md, docs/DEPLOYMENT.md, docs/ROADMAP_BACKLOG.md:261-270, docs/ROADMAP_CURRENT.md:159 (B397), docs/lessons.md:68, ~/Projects/climb-coach/bug-inbox.md

## Evidenza nel codice

- climb-agent frontend/src/lib/hooks/use-wake-lock.ts:29-76 — useWakeLock: richiede navigator.wakeLock('screen') e lo riprende su visibilitychange (fix A286)
- climb-agent frontend/src/app/(guided)/guided/[date]/[sessionId]/page.tsx:199 — wake lock per tutta la guided; righe 378-405: unlockAudio al primo touchstart e resume dell'AudioContext + buffer muto al ritorno in primo piano
- Wake lock usato anche in: app/(main)/tabata/page.tsx:415, app/(guided)/session-builder/[id]/play/page.tsx:280, components/mobility/MobilityFlowTimer.tsx:117, components/free-session/rest-timer.tsx:28
- climb-agent frontend/src/lib/beep.ts:68-80 — commento B397: «iOS has no navigator.vibrate and its switch-tick haptic needs a user gesture, which a timer callback is not: there the sound has to carry the cue»; restOverCue = vibrazione (solo Android) + 3 beep
- climb-agent frontend/src/lib/haptics.ts:13-25,95-98 — su iOS, al posto della vibrazione, tick aptico con un <input type=checkbox switch> nascosto; funziona solo dentro un gesto
- climb-agent frontend/src/components/guided/exercise-timer.tsx:69-75 (RESUME_GAP_MS) e 395-420 — un riposo scaduto mentre nessuno guardava diventa 'overdue' e aspetta un tap (B332); righe 543-556: al ritorno il tempo si ricalcola da Date.now()
- climb-agent frontend/src/components/session-play/custom-rest-timer.tsx:83-115 — avanzamento automatico solo se document.visibilityState === 'visible'
- climb-agent frontend/src/lib/voice-cues.ts:15-26 — voce con speechSynthesis (Go/Rest/Done)
- grep su frontend/src e backend: nessun riferimento a vapid / webpush / PushManager / showNotification; frontend/public/sw.template.js ascolta solo install/activate/message/fetch (righe 82, 109, 128, 297)
- climb-agent docs/ROADMAP_CURRENT.md:159 (B397) e docs/lessons.md:68 — navigator.audioSession='playback' scartato perché su iOS ferma la musica di altre app
- climb-agent frontend/src/proxy.ts — clerkMiddleware + auth.protect() sulle route non pubbliche: blocca l'export statico
- climb-agent frontend/src/app/onboarding/welcome/page.tsx:1-2,9,45-46 — server component con auth() da @clerk/nextjs/server e redirect() lato server
- climb-agent: route dinamiche con id a runtime — app/(guided)/guided/[date]/[sessionId], app/(guided)/session-builder/[id], app/(main)/session-builder/[id], app/(main)/session/[id], app/(main)/outdoor/[date] (più sign-in/sign-up catch-all)
- climb-agent frontend/src/app/layout.tsx:3,88 — ClerkProvider da @clerk/nextjs; next/image in 6 componenti (welcome-content, guided-exercise-step, CircuitTimer, custom-exercise-step, MobilityFlowTimer, PaywallHero)
- climb-agent frontend/src/lib/api.ts:1316-1323 — createCheckoutSession → /api/subscription/checkout (Stripe) e portal: un pagamento esterno dentro l'app iOS = 3.1.1
- climb-agent backend/api/routers/state.py:212-218 — DELETE /api/state riporta lo stato al template vuoto e cancella i log outdoor; non elimina utente Clerk, session_logs né abbonamento; UI 'Reset & Restart' in app/(main)/settings/page.tsx:494-501,1397-1399
- climb-agent backend/api/main.py:111-120 — il CORS ammette già https://climbagent.app (un guscio con server.url non richiede modifiche al backend)
- climb-agent git log dal 2026-10-14: 74 commit su frontend/ (62 first-parent su main), in 17 giorni distinti
- climb-agent docs/ROADMAP_BACKLOG.md:261-270 — voce 'Capacitor Native Wrap': stima 'Base wrap (1-2 days)' e 'no localStorage loss on iOS Safari'
- climbritz capacitor.config.ts:9-24 — hostname app.climbritz.app, androidScheme/iosScheme https, allowNavigation con gli host Clerk; next.config.js: output 'export' solo con NEXT_PUBLIC_MOBILE; package.json: @capacitor-community/bluetooth-le, @capacitor/haptics, @capacitor-community/keep-awake, @clerk/clerk-react

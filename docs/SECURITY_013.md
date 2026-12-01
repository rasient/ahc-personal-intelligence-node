# SECURITY 0.1.3 – webes felület

Hatókör: az új UI + a minimális backend-módosítás. A korábbi biztonsági jellemzők (SECURITY_012/0121/0122) változatlanok.

## Követelmény → megvalósítás → ellenőrzés
| Követelmény | Megvalósítás | Ellenőrzés (tényleg lefutott) |
|---|---|---|
| A frontend nem kerülheti meg a backend jogosultságait | az UI semmit nem dönt el; minden hívás `/v1`, a backend ellenőriz | böngészőteszt: az AI-token a `/v1/admin/actors`-ra 403-at kap az UI-tól függetlenül; menüelrejtés csak kényelmi |
| Nincs tartós token localStorage-ban | `state.js`: token csak memória; opcionális `sessionStorage` | e2e: localStorage/süti/IndexedDB üres, alapból sessionStorage is; Node-teszt: forráslint |
| Nincs automatikus érzékeny adat a service workerben | `sw.js`: csak `/ui/` + engedélylista; `/v1` kihagyva | e2e: Cache Storage tartalma = csak `/ui/...`, nincs `/v1/`; Node-teszt a SW forrásra |
| XSS | `h()` csak `textContent`; tilos `innerHTML`/`eval`; CSP `script-src 'self'`, nincs inline | e2e: `<img onerror>` és `<script>` payload szövegként jelenik meg, `window.__xss` nem állítódik; 0 CSP-sértés; Node-lint |
| CSRF | Bearer-fejléc, nincs süti; `credentials: "omit"` | tervezési érv + teszt a kliensforrásra |
| Jogosulatlan hozzáférés | változatlan backend; UI csak tokennel használható | pytest: `/v1/*` token nélkül 401 (harnessen) |
| Visszafordíthatatlan művelet megerősítéssel | `<dialog>` megerősítés; purge: pontos `PURGE:<id>` begépelés, a gomb addig tiltott | e2e: rossz szöveg ⇒ tiltott, pontos ⇒ engedélyezett |
| MI-következtetés vizuálisan elkülönül | szaggatott lila szegély, „MI-javaslat, nincs megerősítve”, figyelmeztetés | e2e + képernyőkép |
| Ne állítson többet a titkosításról/törlésről | `honesty.*` szövegek a Beállításokban, törlés/purge/mentés/export párbeszédekben | e2e ellenőrzi a szövegeket |
| Távoli elérés nem kapcsol be automatikusan | változatlan: `create_app` nem loopback hoston hibát dob | pytest forrásszintű ellenőrzés |
| Offline PWA nem ígér offline adatot | csak a héj gyorsítótárazott; a Beállítások szövege kimondja | e2e: offline újratöltés ⇒ a felület héja elindul (bejelentkező képernyő); a hálózati hibakezelés (`err.network`) kódban van, offline adatművelet böngészőben nem lett külön tesztelve |
| Nincs jogosulatlan végpont a CLI-korlátos műveletekhez | nincs új végpont | pytest: az `app.py` végpontkészlete azonos a 0.1.2.2-vel; nincs restore/reset/encrypt út |
| Azonos származás | `/ui/` ugyanaz a szerver; minden kérés relatív; CORS nincs | e2e: minden kérés azonos eredetű |

## Új válasz-fejlécek a `/ui/` alatt
`Content-Security-Policy` (default-src 'none'; script/style/img/connect/manifest/worker 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'),
`X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Permissions-Policy` (kamera/mikrofon/helyzet tiltva).

## A backend két módosítása (api/app.py)
1. `mount_ui(app)`.
2. A statikus `/ui/` GET/HEAD kérések nem fogyasztják az API sebességkorlát-vödrét. A Host-ellenőrzés **előbb** fut, és rájuk is érvényes. Az API-útvonalak korlátja változatlan (teszt: 130 gyors `/v1/health` ⇒ 429).
   Megjegyzés: a `Cache-Control: no-store` az `app.py` middleware-ben a `/ui/` válaszokra is rákerül (ez nem akadályozza a service worker saját gyorsítótárát).

## Nyitott / nem ellenőrzött biztonsági pontok
* A valódi FastAPI-réteget (az `app.py` middleware-jét, `mount`-ját) **nem futtattuk**; a böngészőtesztek a Starlette-harnessen futottak (azonos szolgáltatásréteg + azonos UI-mount, de tükrözött útvonaltábla).
* `sessionStorage` opció: a lapon futó bármely script olvashatja – ezért nincs bekapcsolva alapból; a szigorú CSP csökkenti, de nem zárja ki a kockázatot (pl. böngészőbővítmények).
* Nincs TLS: a token loopbackon, titkosítatlanul megy. Távoli használat előtt TLS-lezáró proxy kell (nem része a csomagnak).
* A 15 perces tétlenségi kijelentkezés **nem** lett böngészőben automatizáltan tesztelve (a kód ellenőrizhető: `main.js`, `IDLE_MS`).
* Nincs független akadálymentességi audit (axe/NVDA/VoiceOver nem futott); csak az e2e-ben szereplő szerkezeti ellenőrzések és kézi képernyőkép-átnézés.
* Windows / macOS / ARM böngészők: nem próbáltuk; csak Chromium (Linux x86_64).

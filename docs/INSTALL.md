# Telepítési útmutató

Követelmények: **Python 3.11+**, SQLite **FTS5**-tel (a hivatalos Python-telepítők tartalmazzák), pip.
Ellenőrzés a telepítés után: `ahc-node doctor`.

Az adatkönyvtár alapértelmezése (a forráskönyvtáron **kívül**, `AHC_DATA_DIR` vagy `--data-dir` felülírja):

| OS | Alapértelmezett adatkönyvtár |
|---|---|
| Linux | `$XDG_DATA_HOME/ahc` vagy `~/.local/share/ahc` |
| macOS | `~/Library/Application Support/AHC` |
| Windows | `%LOCALAPPDATA%\AHC` |

Az owner token az adatkönyvtárban lévő `owner.token` fájlba kerül (nem a Git-repóba, nem a konzolra).

## Linux (Debian/Ubuntu példa)

```bash
sudo apt install python3 python3-venv python3-pip
cd ahc-node
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ahc-node init
ahc-node serve                      # 127.0.0.1:8765
TOKEN=$(cat ~/.local/share/ahc/owner.token)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8765/v1/whoami
```
Ellenőrzés: `ls -l ~/.local/share/ahc/owner.token` → `-rw-------`.
*Állapot: a CLI és a service-réteg Linux x86_64 alatt tesztelve; a `serve`/REST élőben nem.*

## macOS

```bash
brew install python@3.12            # vagy python.org telepítő
cd ahc-node
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ahc-node init && ahc-node serve
```
Jogosultságok: POSIX módok (0700/0600), ugyanaz a kód, mint Linuxon.
*Állapot: macOS-en **nem** futtattuk.* ARM (Apple Silicon): a függőségek tiszta Python / hivatalos wheel-ek, de nem próbáltuk.

## Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
ahc-node init
ahc-node serve
$token = Get-Content "$env:LOCALAPPDATA\AHC\owner.token"
Invoke-RestMethod -Headers @{Authorization="Bearer $token"} http://127.0.0.1:8765/v1/whoami
```
Jogosultságok: a POSIX módok Windowson értelmetlenek, ezért a kód `icacls`-szel leveszi az örökölt ACL-t és csak
az aktuális felhasználónak ad hozzáférést. **Ezt Windowson nem futtattuk**; a teszt csak az `icacls`-hívás
összeállítását ellenőrzi egy helyettesítővel. Telepítés után futtasd: `ahc-node doctor` (figyelmeztet, ha az ACL
`Everyone`/`Users` csoportnak hozzáférést ad). Tartsd az adatkönyvtárat helyi NTFS köteten (nem hálózati/FAT/exFAT).

## Biztonsági mentés és visszaállítás

```bash
ahc-node backup                          # <adatkönyvtár>/backups/*.ahcbak
ahc-node verify-backup <archívum>        # ellenőrzés visszaállítás nélkül
# állítsd le a szervert!
ahc-node restore <archívum> --yes        # a régi DB: ahc.db.pre-restore-<időbélyeg>
```
A visszaállítás után a mentés *után* kiadott tokenek nem léteznek. Elveszett owner token: `ahc-node reset-owner-token`.

## Távoli elérés

Alapból tiltott. `ahc-node serve --host 0.0.0.0 --allow-remote` **TLS nélkül** indul; használj TLS-t lezáró
reverse proxyt, és állítsd be az `AHC_ALLOWED_HOSTS` változót (Host-fejléc ellenőrzés, DNS-rebinding védelem).


## Webes felület (0.1.3)

Az `ahc-node serve` után nyisd meg: **http://127.0.0.1:8765/ui/** (Chrome, Edge, Firefox, Safari – 0.1.3-ban csak Chromium/Linux lett kipróbálva).
Bejelentkezés: az `owner.token` fájl tartalmát másold a „Hozzáférési token” mezőbe (Linux: `~/.local/share/ahc/owner.token`, macOS: `~/Library/Application Support/AHC/owner.token`, Windows: `%LOCALAPPDATA%\AHC\owner.token`).
A böngésző **nem** ment tokent tartósan; „Megjegyzés erre a lapra” csak a lap bezárásáig él (sessionStorage).
Telepítés alkalmazásként (PWA): a böngésző „Telepítés/Hozzáadás a kezdőképernyőhöz” menüjével; offline csak a felület héja indul, adat nem érhető el.
Ne tedd ki a felületet hálózatra TLS nélkül (a távoli elérés alapból tiltott).

### Frontend- és böngészőtesztek futtatása (opcionális)
```bash
node --test tests/frontend/ui.test.mjs                 # Node 20+; nincs npm-függőség
# böngészős e2e: Node + `playwright` modul + Chromium szükséges (a TEST-ONLY Starlette-harnessen fut)
tests/browser/run_e2e.sh /tmp/ahc-e2e                  # Linux/macOS shell
```
A `playwright` modult a `NODE_PATH` alapján találja (alapértelmezés: `npm root -g`); ha a Chromium nem a Playwright saját példánya, a `chromium.launch()` hívást kell igazítani.

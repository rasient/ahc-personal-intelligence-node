# Windows 11 / Android 12 (HU) – kísérleti telepítés

Nem tesztelt fizikai platformok. Kizárólag tesztadatokkal. A telefon böngészője nem önálló AHC node, a Windows loopback API nem érhető el róla. Natív Android kliens még nincs.

## Windows
Python 3.11+ telepítése után bontsd ki a ZIP-et, PowerShellben lépj az ahc-node mappába:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\ahc-node.exe --data-dir "$env:LOCALAPPDATA\AHC-test" init
.\.venv\Scripts\ahc-node.exe --data-dir "$env:LOCALAPPDATA\AHC-test" doctor
.\.venv\Scripts\ahc-node.exe --data-dir "$env:LOCALAPPDATA\AHC-test" serve
```
Nyisd meg http://127.0.0.1:8765/ui/ és használd az init által jelzett tokenfájlt. Ne oszd meg a tokent. Ha lejárt, reset-owner-token. Helyi NTFS és lemeztitkosítás javasolt.

## Android (kísérleti, Termux)
Megbízható forrásból telepített Termuxban `pkg update`, `pkg install python clang rust openssl libffi pkg-config`. Másold át a ZIP-et, bontsd ki a Termux saját home könyvtárába (ne megosztott tárhelyen futtasd). `cd ahc-node`, `python -m venv .venv`, `. .venv/bin/activate`, `python -m pip install -e .`. A cryptography/pydantic-core fordítása meghiúsulhat; ez nincs ellenőrizve. Ha sikeres: `ahc-node --data-dir "$HOME/ahc-test" init`, majd ugyanazzal a data-dir opcióval `serve`. A telefon saját böngészőjében http://127.0.0.1:8765/ui/. Android háttérfolyamat-korlátok megszakíthatják a szervert.

## Két node összekötése
Mindkét felületen Devices / Own device card, a kártyák cseréje, ujjlenyomatok független ellenőrzése, PAIR:<fingerprint> mindkét oldalon. Privát LAN/VPN IP-ket ellenőrizd. Fogadó oldalon külön terminálban `ahc-node --data-dir <saját-adatkönyvtár> listen-sync --host <fogadó-IP> --allowed <küldő-IP> --confirmation LISTEN:<fogadó-IP>:<küldő-IP>` (Windows alatt a venv exe). A helyi token megadása után ellenőrizd a TLS ujjlenyomatot független csatornán. Küldő felületén add meg IP, 8766, pin, peer és memory ID, pontos CONNECT megerősítés. Fogadó Inboxban ellenőrizd a rekordot. Ctrl-C a fogadón a leállításhoz. Ne állíts be porttovábbítást, nyilvános tűzfalszabályt vagy admin API távoli bindot. Ha a LAN tűzfal blokkol, ne kapcsold ki a tűzfalat; maradj manuális titkosított csomagcserénél. Tailscale opcionális, nem tesztelt.

Restore előtt állíts le minden AHC folyamatot. Kulcskivezetés előtt mentsd a szükséges adatokat külön titkosított exportba. A teljes adatkönyvtár titkosítása továbbra is szükséges.

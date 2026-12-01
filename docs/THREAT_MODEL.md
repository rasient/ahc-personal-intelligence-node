# Fenyegetési modell

## Védendő értékek
Személyes memória- és döntésadatok (érzékenység 0–3), az audit napló épsége, a hitelesítő tokenek, a szereplők jogosultságai.

## Szereplők és feltevések
* **Tulajdonos (HUMAN, owner):** megbízható, az adatkönyvtár fizikai/OS-szintű hozzáférője.
* **AI szereplők:** korlátozott megbízhatóság; hibázhatnak vagy manipulálhatók (prompt injection). Ezért csak explicit grantot kapnak, és a szerver governance-szabályai kötik őket.
* **Más helyi OS-felhasználók / helyi folyamatok:** nem megbízhatók az adatkönyvtárhoz (fájljogosultság).
* **Hálózati támadó:** alapból nem éri el a szolgáltatást (loopback). Weboldalak a böngészőből próbálkozhatnak (DNS rebinding).

## Amit a rendszer kivéd (és hol)
| Fenyegetés | Védelem |
|---|---|
| AI önjogosultság-emelés | `admin:manage` AI-nak soha nem adható (kód + DB-adat esetén is elutasít); önmódosítás tiltott; csak a saját szintnél nem magasabb grant adható |
| AI alkotmányos döntés „átminősítése” | szerver számolja az osztályt, kliens csak szigoríthat; fail-closed kategóriatábla |
| AI által módosított emberi tartalom megerősítettnek látszik | AI-szerkesztés → `AI_MODIFIED`; megerősítés csak HUMAN |
| Lezárt döntés újraélesztése | állapotgép + DB-trigger háttér |
| Létezés kiszivárgása | clearance feletti elem „nem található” (404), a valós ok csak az auditban |
| Érzékeny adat az elutasítási auditban | az audit `detail` allow-list; csak okkód kerül be, tartalom/cím/keresés soha |
| FTS-szintaxis injektálás | minden keresőszó idézőjelben kerül az FTS5-be |
| DNS-rebinding / véletlen távoli kitettség | loopback alapértelmezés, Host-fejléc ellenőrzés, `--allow-remote` kell |
| Token-szivárgás | 256 bites CSPRNG token; az adatbázisban csak SHA-256 hash; a token 0600-s fájlban, `.gitignore`-ban |
| Párhuzamos írás → torzult lánc | `BEGIN IMMEDIATE` sorosítja az írókat |

## Az audit hash-lánc – mit jelent és mit nem
A lánc minden mezőt lefed (`actor_type`, `session_id` is), és az append-only triggerekkel együtt **manipuláció-jelző**:
a véletlen sérülést és az ügyetlen (egy-két sort érintő) módosítást észleli.

**Nem manipulációbiztos.** Aki az SQLite-fájlt írni tudja, kikapcsolhatja a triggereket, és újraszámolhatja a teljes láncot;
a csonkítás (a lánc végének levágása) önmagában nem észlelhető. Mitigáció: a `head` hash rendszeres kimentése a node által
**nem írható** helyre (`ahc-node verify-audit` / `GET /v1/audit/verify`), így a csonkítás és az újraírás kimutatható.
Kriptográfiai aláírás/külső időbélyegzés a későbbi csomagok feladata.

## Amit a rendszer NEM véd
* Teljes OS-kompromittálás, a tulajdonos fiókjának átvétele, memóriadump.
* A tulajdonos tokenjét ellopó folyamat (ugyanazon felhasználó alatt).
* Adatok titkosítása nyugalmi állapotban (nincs; ajánlott: OS-szintű lemeztitkosítás).
* Szolgáltatásmegtagadás (nincs rate limit; csak az azonosítatlan hibák auditja van korlátozva 1/mp-re).
* TLS: nincs; távoli használathoz TLS-proxy kell.
* A governance kulcsszavas/kategóriás besorolása heurisztika, nem szemantikai ítélet.
* Időzítéses oldalcsatornák (a token-összehasonlítás hash-alapú DB-keresés, nem konstans idejű).

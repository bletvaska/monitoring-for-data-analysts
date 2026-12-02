# Generátor senzorových dát

Prehráva vyčistený Intel Lab dataset ako „živý“ stream: každú minútu zapíše malý CSV súbor
do `raw/` v RustFS. Počas behu sa dajú zapínať poruchy, ktoré má monitoring odhaliť.

## Ako funguje

- **História a stream:** prvých `HISTORY_DAYS` dní datasetu (predvolene 14) sa nahrá dopredu do `raw/`
  ako história, v rovnakých minútových dávkach ako stream (zhruba 20 000 súborov, nahrávanie trvá
  pár minút). Časy sú posunuté tak, že história končí v momente spustenia.
  Zvyšok datasetu (zhruba 23 dní) generátor streamuje v reálnom čase, každú minútu jednu dávku.
  Históriu nahrá `python -m sensor_generator.history` (z koreňa labu `just history` alebo pri prvom `just up`).
- **Rýchlosť:** predvolene `SPEED=1`, reálny čas. Dá sa zmeniť aj za behu príkazom `speed`
  (napr. 24 = 1 hodina je 1 deň dát), čas pritom plynule pokračuje.
- **Slučka:** keď sa dataset minie, začne znova od začiatku a časy pokračujú ďalej
  (medzi koncom a začiatkom je medzera `LOOP_GAP_HOURS`). Generátor môže bežať neobmedzene.
- **Dva časy v každom riadku:**
  - `event_time` – čas merania (vždy v minulosti), používa sa na analýzu, grafy a baseline,
  - `ingested_at` – čas, keď dávka prišla do úložiska; podľa neho sú priečinky `ingest_date` a `ingest_hour`
    a používa sa na kontrolu, či a kedy dáta prišli. Je o 0 až 60 sekúnd neskôr ako `event_time`.
- **Pokračovanie po reštarte:** stav prehrávania je v `control/generator_state.json`.
  Po reštarte generátor pokračuje v rovnakej časovej osi; dáta za čas výpadku chýbajú,
  rovnako ako pri skutočnom výpadku.

## Výstup

```
sensors/                                   (bucket)
  raw/
    ingest_date=2026-12-07/
      ingest_hour=14/
        batch_20261207T140000Z.csv
        batch_20261207T140100Z.csv
  control/
    control.json                           (rýchlosť a poruchy)
    generator_state.json                   (stav prehrávania)
```

Priečinky sú podľa skutočného času zápisu. Súbory sa po zapísaní nemenia.

```
batch_id,event_time,ingested_at,moteid,temperature,humidity,light,voltage
20261207T140000Z,2026-12-07T13:59:22Z,2026-12-07T14:00:00Z,7,19.84,38.2,121.6,2.68
```

## Spustenie

Na VM generátor beží ako služba Docker Compose a ovláda sa z koreňa labu (`just up`, `just status`,
`just battery 7` …, pozri README labu). Pre vývoj a rýchly test bez RustFS:

```bash
just generator setup     # venv a závislosti
just generator test      # pár dávok do generator/output z datasetu v ./data
```

## Vstupný dataset

Predvolene pôvodný súbor Intel Lab `data.txt.gz` (oddelený medzerami, bez hlavičky), ktorý stiahne `just dataset`.
Špina v ňom zostáva zámerne: chýbajúce hodnoty sú v CSV prázdne, nezmyselné hodnoty a čísla senzorov
sa neopravujú. Vynechajú sa len riadky, ktoré sa nedajú prečítať alebo nemajú čas.

Funguje aj CSV alebo Parquet s hlavičkou (stĺpce `timestamp`, `moteid`, `temperature`, `humidity`,
`light`, `voltage`; ostatné sa ignorujú), napríklad vyčistená verzia datasetu.

## Poruchy

Ovládajú sa cez `control/control.json`; generátor ho číta pred každou dávkou,
takže zmena sa prejaví najneskôr do minúty. Z koreňa labu: `just status`, `just on battery --sensors 7 12`,
`just off`, `just speed 48`, alebo skratky `just battery`, `just dead`, `just partial` atď.

| Porucha | Čo robí | Parametre |
| --- | --- | --- |
| `dead_sensor` | senzory prestanú posielať merania | `--sensors` (predvolene 7) |
| `battery` | napätie klesne na 1,9–2,2 V, teplota skočí na 100–125 °C | `--sensors` (predvolene 7) |
| `partial` | tichá chyba: zapíše sa len časť riadkov | `--fraction` (predvolene 0.5) |
| `duplicate_batch` | dávka sa zapíše ešte raz ako `…_resend.csv`, potom sa porucha sama vypne | `--count` (predvolene 1) |
| `schema_change` | premenuje stĺpce | `--rename OLD=NEW` (predvolene `temperature=temp`) |
| `delay` | dávky sa zadržia a zapíšu sa naraz po vypnutí poruchy | – |

Poznámky:

- Zadržané dávky pri `delay` sú len v pamäti; reštart generátora ich zahodí.
- Ak sa `control.json` upraví presne v momente, keď generátor znižuje počítadlo pri `duplicate_batch`,
  jedna zo zmien sa môže prepísať. Pri ručnom prepínaní to v praxi nehrozí.

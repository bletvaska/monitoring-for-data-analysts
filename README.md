# Monitoring lab

Trvalo bežiace služby pre kurz monitoringu dát. Bežia na externom VM, účastníci sa k nim pripájajú
z Google Cloud Shell, kde majú vlastný Airflow.

| Služba | Port | Na čo slúži |
| --- | --- | --- |
| RustFS | 9000 (S3), 9001 (konzola) | surové dávky `raw/`, ovládanie generátora `control/` |
| PostgreSQL | 5432 | výsledky kontrol, anomálie, agregáty |
| Adminer | 8080 | webový SQL klient; prihlásenie účtom PostgreSQL, server `postgres` |
| Grafana | 3000 | dashboardy a alerty; zdroj dát „Monitoring“ je nastavený automaticky |
| generátor | – | každú minútu zapíše dávku meraní do `raw/` |

Všetko sa ovláda cez [just](https://github.com/casey/just) z tohto priečinka. `just` bez parametrov vypíše všetky príkazy.

## Prvé spustenie na VM

Potrebné: Docker s Compose pluginom, `just`, `python3`, `curl`.

Generátor prehráva **pôvodný Intel Lab dataset aj so špinou** (chýbajúce hodnoty, nezmyselné teploty
a vlhkosti, neplatné čísla senzorov), aby ho účastníci čistili v DAG-u. `just dataset` ho stiahne
do `./data` spolu s polohami senzorov (`mote_locs.txt`); spúšťa sa automaticky pred `just up`.

Prvých 14 dní datasetu sa pri prvom `just up` nahrá do `raw/` ako história, ktorá končí v momente
spustenia; zvyšok (zhruba 23 dní) sa streamuje v reálnom čase. Časy meraní sú tak vždy v minulosti
a históriu sa dá spracovať cez catchup v Airflow.

```bash
just setup        # vytvorí .env s náhodnými heslami
just check        # stiahne dataset, ak chýba, a overí konfiguráciu
just up           # dataset → služby → bucket → účty → generátor
just info               # prístupy lektora
just participant-info   # text s prístupmi pre účastníkov, na vloženie do chatu
just verify             # overí služby, generátor a práva účtov
```

`just verify` je dobré spustiť pred každým kurzom: skontroluje, či služby bežia, či generátor
zapisuje dávky a či účty majú presne tie práva, ktoré majú mať (vrátane toho, že účastník
neuvidí `control/`). Pri prvej chybe nekončí, vypíše výsledok každej kontroly.

Na VM treba povoliť porty 9000, 9001, 5432, 8080 a 3000 a v `.env` nastaviť `LAB_HOST` na verejnú adresu VM.
Heslá sú len v `.env`, ten necommituj.

## Účty

| Účet | RustFS | PostgreSQL | Grafana |
| --- | --- | --- | --- |
| `lektor` | koreňový účet | superpoužívateľ | admin |
| `generator` | čítanie a zápis `sensors/raw/` a `sensors/control/` | – | – |
| `grafana` | – | čítanie všetkých tabuliek | (zdroj dát) |
| `ucastnik` | čítanie `sensors/raw/`, bez prístupu ku `control/`, plné práva v bucketoch `u-*` | čítanie všetkého, vlastné schémy `u_*` | editor |

Účastníci majú jeden spoločný účet s jedným heslom. Každý si vytvorí bucket `u-priezvisko`,
schému `u_priezvisko` a priečinok v Grafane so svojím menom. `just accounts` účty vytvorí alebo
zosynchronizuje heslá s `.env`; spúšťa ho `just up` a dá sa spustiť kedykoľvek znova.

## Bežná práca

```bash
just ps                 # stav služieb
just logs generator     # logy generátora
just latest             # najnovšia dávka v raw/
just ls raw/ 20         # posledných 20 súborov
just psql               # konzola PostgreSQL
```

## Poruchy počas kurzu

```bash
just status             # čo je zapnuté
just battery 7 12       # slabá batéria na senzoroch 7 a 12
just dead 3             # mŕtvy senzor
just partial 0.5        # tichá chyba: len polovica riadkov
just duplicate          # jedna dávka dvakrát
just schema             # premenuje temperature na temp
just delay              # zadrží dávky; just off delay ich pustí naraz
just off                # vypne všetko
just speed 48           # zrýchli prehrávanie
```

Podrobnosti o generátore sú v [generator/README.md](generator/README.md).

## Údržba

```bash
just update             # nové verzie obrazov
just history            # zmaže raw/, nahrá históriu nanovo a spustí stream (pýta potvrdenie)
just destroy            # zmaže služby AJ dáta (pýta potvrdenie)
```

Poznámky:

- Mená a heslá správcu (`lektor`) si PostgreSQL a Grafana zapamätajú pri prvom štarte s prázdnymi dátami.
  Neskoršia zmena v `.env` sa do nich neprenesie; v RustFS áno.

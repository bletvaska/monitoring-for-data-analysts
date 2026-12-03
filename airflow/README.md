# Airflow – referenčné riešenie

DAG pre účastníkov. Beží v ich vlastnom Airflow (3.3.2) v Google Cloud Shell a pripája sa k RustFS
na VM rovnako ako DAG `weather_scraper` z kurzu Airflow: spojenie `rustfs` a knižnica boto3.
Netreba žiadnych providerov ani `pyarrow`, stačí `boto3` a `pandas`.

```
dags/
  constants.py         # spojenie, bucket so senzormi, vlastný bucket
  helpers.py           # get_storage() – pripojenie na RustFS, spoločné pre všetky DAG-y
  sensor_pipeline.py   # Extract Data → Clean Data → Publish Data
```

## Čo DAG robí

Beží každú celú hodinu a spracuje predchádzajúcu hodinu (beh o 14:00 spracuje 13:00–14:00):

1. **Extract Data** – spojí všetky dávky z `sensors/raw/ingest_date=…/ingest_hour=…/`
   do jedného súboru `u-…/staging/<dátum>/<hodina>/raw.parquet`. Ak za hodinu neprišla žiadna dávka, zlyhá.
2. **Clean Data** – vyčistí dáta presne ako notebook `sensor.data.ipynb` (čas, chýbajúce hodnoty,
   senzory 1–54, teplota 10–35 °C, vlhkosť 0–100 %) a zaloguje, koľko riadkov odstránil.
3. **Publish Data** – skopíruje výsledok do `u-…/clean/<dátum>/<hodina>.parquet` a ohlási Asset `sensors_clean`.

Opakovaný beh tej istej hodiny súbory prepíše, nezdvojí ich.

## Nastavenie v Cloud Shell

Príkaz so správnou adresou a heslom vypíše lektor cez `just participant-info`:

```bash
airflow connections add rustfs --conn-type generic --conn-schema http \
    --conn-host s3.DOMENA-LABU --conn-port 80 --conn-login ucastnik --conn-password HESLO
```

V `dags/constants.py` premenujte `BUCKET_NAME` na `MY_BUCKET` (aj v `weather_scraper`) a nastavte ho na svoj bucket (`u-` a priezvisko bez diakritiky)
a bucket si vytvorte v konzole RustFS (odkaz je na rozcestníku `http://DOMENA-LABU`). Potom skopírujte DAG-y do `$AIRFLOW_HOME/dags/`.

Ručné spustenie: DAG spracuje vždy celú hodinu **pred** logickým dátumom behu. Na hodinu
14:00–15:00 (UTC) teda zadajte logický dátum 15:00, z príkazového riadku:

```bash
airflow dags test sensor_pipeline 2026-12-07T15:00:00+00:00   # spracuje 14:00–15:00
```

alebo v UI cez *Trigger* s nastaveným logickým dátumom (pozor, formulár môže ukazovať miestny čas).
Pri spustení skriptu priamo cez `python sensor_pipeline.py` sa použije aktuálny čas, teda posledná
ukončená hodina; konkrétnu hodinu zadáte cez `main().test(logical_date=datetime(2026, 12, 7, 15))`.

## Overené

Na Airflow 3.3.2 s generátorom labu (simulované S3): 60 dávok, 90 352 riadkov dnu, 90 146 von;
opakovaný beh je idempotentný; hodina bez dávok zlyhá s hláškou `No data in sensors/raw/…`;
beh s logickým dátumom 10:00 spracuje hodinu 09:00–10:00 a výsledok uloží ako Parquet.

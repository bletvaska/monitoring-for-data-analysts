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
   do jedného súboru `u-…/staging/<dátum>/<hodina>/raw.csv.gz`. Ak za hodinu neprišla žiadna dávka, zlyhá.
2. **Clean Data** – vyčistí dáta presne ako notebook `sensor.data.ipynb` (čas, chýbajúce hodnoty,
   senzory 1–54, teplota 10–35 °C, vlhkosť 0–100 %) a zaloguje, koľko riadkov odstránil.
3. **Publish Data** – skopíruje výsledok do `u-…/clean/<dátum>/<hodina>.csv.gz` a ohlási Asset `sensors_clean`.

Opakovaný beh tej istej hodiny súbory prepíše, nezdvojí ich.

## Nastavenie v Cloud Shell

Príkaz so správnou adresou a heslom vypíše lektor cez `just participant-info`:

```bash
airflow connections add rustfs --conn-type generic --conn-schema http \
    --conn-host s3.DOMENA-LABU --conn-port 80 --conn-login ucastnik --conn-password HESLO
```

V `dags/constants.py` nastavte `BUCKET_NAME` na svoj bucket (`u-` a priezvisko bez diakritiky)
a bucket si vytvorte v konzole RustFS (odkaz je na rozcestníku `http://DOMENA-LABU`). Potom skopírujte DAG-y do `$AIRFLOW_HOME/dags/`.

Ručné spustenie z príkazového riadku (zadáva sa čas behu, spracuje sa hodina pred ním):

```bash
airflow dags test sensor_pipeline 2026-12-07T15:00:00+00:00   # spracuje 14:00–15:00
```

Ručné spustenie z UI (Trigger): ak parameter **Hour** necháte prázdny, spracuje sa posledná
ukončená hodina pred spustením. Konkrétnu hodinu zadáte v tvare `2026-12-07T14` (UTC). To isté
z príkazového riadku: `airflow dags test sensor_pipeline -c '{"hour": "2026-12-07T14"}'`.

## Overené

Na Airflow 3.3.2 s generátorom labu (simulované S3): 60 dávok, 90 352 riadkov dnu, 90 146 von;
opakovaný beh je idempotentný; hodina bez dávok zlyhá s hláškou `No data in sensors/raw/…`;
parameter `hour` spracuje zadanú hodinu a nesprávny formát odmietne ešte pred spustením.

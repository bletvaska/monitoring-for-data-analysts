# Monitoring lab – ovládanie všetkého z jedného miesta
# Prehľad príkazov: just

set dotenv-load
set shell := ["bash", "-euo", "pipefail", "-c"]

mod generator

compose := "docker compose"
gen := compose + " exec generator python -m sensor_generator.cli"
aws := compose + " --progress quiet run --rm -T aws"

# Zoznam príkazov
default:
    @just --list --unsorted --list-submodules

# --- Príprava ---------------------------------------------------------------

# Vytvorí .env s náhodnými heslami (existujúci .env nechá tak)
[group('príprava')]
setup:
    #!/usr/bin/env bash
    set -euo pipefail
    if [ -f .env ]; then echo ".env už existuje, nemením ho."; exit 0; fi
    python3 - <<'EOF'
    import re, secrets
    text = open(".env.example", encoding="utf-8").read()
    text = re.sub(r"change-me", lambda _: secrets.token_hex(16), text)
    open(".env", "w", encoding="utf-8").write(text)
    EOF
    chmod 600 .env
    echo "Vytvorený .env s náhodnými heslami. Dataset patrí do ${DATA_DIR:-./data}."

# Prístupy lektora (s heslami)
[group('príprava')]
info:
    #!/usr/bin/env bash
    set -euo pipefail
    url="${LAB_SCHEME:-http}://"
    echo "Rozcestník:      ${url}${LAB_DOMAIN}/  (aj http://${LAB_HOST}/)"
    echo "RustFS S3:       ${url}s3.${LAB_DOMAIN}   ${RUSTFS_ACCESS_KEY} / ${RUSTFS_SECRET_KEY}"
    echo "RustFS konzola:  ${url}s3.${LAB_DOMAIN}/rustfs/console/"
    echo "PostgreSQL:      ${LAB_HOST}:5432 / ${POSTGRES_DB}   ${POSTGRES_USER} / ${POSTGRES_PASSWORD}"
    echo "Adminer:         ${url}adminer.${LAB_DOMAIN}   (server postgres, účet PostgreSQL)"
    echo "Grafana:         ${url}grafana.${LAB_DOMAIN}   ${GRAFANA_ADMIN_USER} / ${GRAFANA_ADMIN_PASSWORD}"

# Text s prístupmi pre účastníkov (na vloženie do chatu kurzu)
[group('príprava')]
participant-info:
    #!/usr/bin/env bash
    set -euo pipefail
    url="${LAB_SCHEME:-http}://"
    cat <<EOF
    Prístupy do labu (spoločný účet pre všetkých)

    Rozcestník:   ${url}${LAB_DOMAIN}/  – odkazy na všetky služby
    Meno:  ${PARTICIPANT_USER}
    Heslo: ${PARTICIPANT_PASSWORD}

    RustFS        ${url}s3.${LAB_DOMAIN}/rustfs/console/
                  dáta zo senzorov: bucket ${BUCKET}, priečinok raw/ (iba na čítanie)
                  vlastný bucket: u-priezvisko (malé písmená bez diakritiky, napr. u-novak)
    Adminer       ${url}adminer.${LAB_DOMAIN}
                  systém PostgreSQL, server postgres, databáza ${POSTGRES_DB}
                  vlastná schéma: u_priezvisko (napr. u_novak)
    Grafana       ${url}grafana.${LAB_DOMAIN}
                  vlastný priečinok: Priezvisko Meno

    Z Cloud Shell:
    S3 endpoint   http://s3.${LAB_DOMAIN}  (access key = meno, secret key = heslo)
    PostgreSQL    ${LAB_HOST}:5432, databáza ${POSTGRES_DB}

    airflow connections add rustfs --conn-type generic --conn-schema http --conn-host s3.${LAB_DOMAIN} --conn-port 80 --conn-login ${PARTICIPANT_USER} --conn-password ${PARTICIPANT_PASSWORD}
    v dags/constants.py nastavte BUCKET_NAME = "u-priezvisko"
    EOF

# Vytvorí alebo aktualizuje účty generator, grafana a ucastnik (dá sa spustiť opakovane)
[group('príprava')]
accounts:
    {{ compose }} exec -T postgres psql -X -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
        -v grafana_user="$GRAFANA_DB_USER" -v grafana_password="$GRAFANA_DB_PASSWORD" \
        -v participant_user="$PARTICIPANT_USER" -v participant_password="$PARTICIPANT_PASSWORD" \
        < postgres/accounts.sql
    @echo "PostgreSQL: ${GRAFANA_DB_USER}, ${PARTICIPANT_USER}"
    {{ compose }} run --rm --no-deps -T \
        -e RUSTFS_ACCESS_KEY -e RUSTFS_SECRET_KEY -e BUCKET \
        -e GENERATOR_S3_USER -e GENERATOR_S3_SECRET \
        -e PARTICIPANT_USER -e PARTICIPANT_PASSWORD \
        -e GRAFANA_ADMIN_USER -e GRAFANA_ADMIN_PASSWORD \
        generator python /tools/accounts.py

# Stiahne pôvodný Intel Lab dataset a polohy senzorov, ak ešte nie sú v DATA_DIR
[group('príprava')]
dataset:
    #!/usr/bin/env bash
    set -euo pipefail
    dir="${DATA_DIR:-./data}"
    file="$dir/${DATASET_FILE:-data.txt.gz}"
    locs="$dir/mote_locs.txt"
    mkdir -p "$dir"
    download() {  # download URL TARGET – cez dočasný súbor, aby nezostal polovičný
        echo "Sťahujem $1"
        curl -fL --retry 3 --progress-bar -o "$2.part" "$1"
        mv "$2.part" "$2"
    }
    if [ -s "$file" ]; then
        echo "Dataset: $file"
    elif [[ "$file" == *.txt.gz ]]; then
        download "${DATASET_URL:-https://db.csail.mit.edu/labdata/data.txt.gz}" "$file"
    else
        echo "CHÝBA dataset $file (automaticky sa sťahuje len pôvodný *.txt.gz)" >&2
        exit 1
    fi
    [ -s "$locs" ] || download "${MOTE_LOCS_URL:-https://db.csail.mit.edu/labdata/mote_locs.txt}" "$locs"

# Vytvorí odkazy rozcestníka (homepage/config/services.yaml) z hodnôt v .env
[group('príprava')]
homepage:
    #!/usr/bin/env python3
    import os
    from string import Template
    for name in ("LAB_DOMAIN", "LAB_HOST"):
        if not os.environ.get(name):
            raise SystemExit(f"V .env chýba {name}")
    text = Template(open("homepage/services.template.yaml", encoding="utf-8").read()).substitute(
        scheme=os.environ.get("LAB_SCHEME") or "http",
        domain=os.environ["LAB_DOMAIN"],
        host=os.environ["LAB_HOST"],
        db=os.environ["POSTGRES_DB"],
        participant=os.environ["PARTICIPANT_USER"],
    )
    open("homepage/config/services.yaml", "w", encoding="utf-8").write(text)
    print("Rozcestník: homepage/config/services.yaml")

# Overí, či je compose.yaml, .env a dataset v poriadku
[group('príprava')]
check: dataset
    {{ compose }} config --quiet && echo "compose.yaml a .env sú v poriadku"

# Overí bežiaci lab: služby, generátor a práva účtov (spusti pred každým kurzom)
[group('príprava')]
verify:
    #!/usr/bin/env bash
    set -uo pipefail
    passed=0; failed=0
    # expect pass|fail "popis" príkaz… – spustí príkaz a porovná výsledok s očakávaním
    expect() {
        local want=$1 description=$2; shift 2
        local got=fail
        "$@" >/dev/null 2>&1 && got=pass
        if [ "$got" = "$want" ]; then
            printf '  OK     %s\n' "$description"; passed=$((passed + 1))
        else
            printf '  CHYBA  %s (očakávané: %s)\n' "$description" "$([ "$want" = pass ] && echo prejde || echo zlyhá)"
            failed=$((failed + 1))
        fi
    }
    as_participant() { {{ compose }} --progress quiet run --rm -T -e AWS_ACCESS_KEY_ID="$PARTICIPANT_USER" -e AWS_SECRET_ACCESS_KEY="$PARTICIPANT_PASSWORD" aws "$@"; }
    psql_as() {  # psql_as POUŽÍVATEĽ HESLO SQL – prihlásenie heslom, ako z Cloud Shell
        {{ compose }} exec -T -e PGPASSWORD="$2" postgres psql -h localhost -X -q -v ON_ERROR_STOP=1 -U "$1" -d "$POSTGRES_DB" -c "$3"
    }
    web() {  # web MENO [CESTA] [curl voľby…] – požiadavka cez Traefik, ako z prehliadača
        local host=$1 path=${2:-/}; shift; [ $# -gt 0 ] && shift
        curl -fsS -o /dev/null -H "Host: $host" "$@" "http://localhost$path"
    }
    grafana_login() { curl -fsS -o /dev/null -u "$1:$2" -H "Host: grafana.$LAB_DOMAIN" http://localhost/api/user; }
    s3_through_proxy() { curl -s -H "Host: s3.$LAB_DOMAIN" http://localhost/ | grep -q "<Error>"; }
    generator_fresh() {  # posledná dávka nie je staršia ako 3 minúty
        local key stamp
        key="$({{ aws }} s3 ls "s3://$BUCKET/raw/ingest_date=$(date -u +%F)/" --recursive | sort | tail -n 1 | awk '{print $4}')"
        stamp="$(sed -E 's/.*batch_([0-9]{8})T([0-9]{2})([0-9]{2})([0-9]{2})Z.*/\1 \2:\3:\4/' <<< "$key")"
        [ -n "$key" ] && [ $(( $(date -u +%s) - $(date -u -d "$stamp" +%s) )) -le 180 ]
    }
    test_bucket="u-verify-$$"

    echo "Služby"
    for service in traefik homepage rustfs postgres adminer grafana generator; do
        expect pass "$service beží" bash -c "{{ compose }} ps --status running --services | grep -qx $service"
    done
    expect pass "generátor zapísal dávku za posledné 3 minúty" generator_fresh

    echo "RustFS – účastník ($PARTICIPANT_USER)"
    expect pass "otvorí bucket sensors (ako konzola)" as_participant s3 ls "s3://$BUCKET/"
    expect pass "číta sensors/raw/" as_participant s3 ls "s3://$BUCKET/raw/"
    expect fail "nečíta sensors/control/" as_participant s3 cp "s3://$BUCKET/control/control.json" -
    expect fail "nezapíše do sensors/raw/" as_participant s3 cp /etc/hostname "s3://$BUCKET/raw/verify.txt"
    expect pass "vytvorí bucket $test_bucket" as_participant s3 mb "s3://$test_bucket"
    expect pass "zapíše do vlastného bucketu" as_participant s3 cp /etc/hostname "s3://$test_bucket/verify.txt"
    expect fail "nevytvorí bucket bez predpony u-" as_participant s3 mb "s3://verify-$$"
    as_participant s3 rb "s3://$test_bucket" --force >/dev/null 2>&1 || true
    {{ aws }} s3 rb "s3://verify-$$" >/dev/null 2>&1 || true

    echo "PostgreSQL"
    expect pass "účastník vytvorí vlastnú schému" psql_as "$PARTICIPANT_USER" "$PARTICIPANT_PASSWORD" \
        "CREATE SCHEMA u_verify; CREATE TABLE u_verify.t (x int); DROP SCHEMA u_verify CASCADE;"
    expect fail "účastník nevytvorí tabuľku v public" psql_as "$PARTICIPANT_USER" "$PARTICIPANT_PASSWORD" \
        "CREATE TABLE public.verify (x int); DROP TABLE public.verify;"
    expect pass "grafana sa prihlási" psql_as "$GRAFANA_DB_USER" "$GRAFANA_DB_PASSWORD" "SELECT 1"
    expect fail "grafana nič nevytvorí" psql_as "$GRAFANA_DB_USER" "$GRAFANA_DB_PASSWORD" \
        "CREATE SCHEMA verify_grafana; DROP SCHEMA verify_grafana;"

    echo "Webové rozhrania cez Traefik (port 80)"
    expect pass "rozcestník na $LAB_DOMAIN" web "$LAB_DOMAIN"
    expect pass "rozcestník na IP $LAB_HOST" web "$LAB_HOST"
    expect pass "Adminer na adminer.$LAB_DOMAIN" web "adminer.$LAB_DOMAIN"
    expect pass "konzola RustFS na s3.$LAB_DOMAIN/rustfs/console/" web "s3.$LAB_DOMAIN" /rustfs/console/
    expect pass "skratka console.$LAB_DOMAIN presmeruje" web "console.$LAB_DOMAIN" /
    expect pass "S3 API na s3.$LAB_DOMAIN" s3_through_proxy
    if [ "${LAB_SCHEME:-http}" = https ]; then
        expect pass "platný certifikát pre https://$LAB_DOMAIN" curl -fsS -o /dev/null "https://$LAB_DOMAIN/"
    fi

    echo "Grafana"
    expect pass "$GRAFANA_ADMIN_USER sa prihlási" grafana_login "$GRAFANA_ADMIN_USER" "$GRAFANA_ADMIN_PASSWORD"
    expect pass "$PARTICIPANT_USER sa prihlási" grafana_login "$PARTICIPANT_USER" "$PARTICIPANT_PASSWORD"

    echo
    if [ "$failed" -eq 0 ]; then echo "Všetko v poriadku ($passed kontrol)."; else echo "Zlyhalo $failed z $((passed + failed)) kontrol."; exit 1; fi

# --- Služby -----------------------------------------------------------------

# Spustí všetky služby (úložiská → bucket → účty → generátor)
[group('služby')]
up: dataset homepage
    {{ compose }} up -d --build --wait traefik homepage rustfs postgres adminer grafana
    @just bucket
    @just accounts
    {{ compose }} build generator
    {{ compose }} run --rm generator python -m sensor_generator.history --if-missing
    {{ compose }} up -d generator
    @just ps

# Zastaví služby (dáta zostanú)
[group('služby')]
down:
    {{ compose }} down

# Stav služieb
[group('služby')]
ps:
    {{ compose }} ps

# Logy, napr.: just logs generator
[group('služby')]
logs service="":
    {{ compose }} logs -f --tail 50 {{ service }}

# Reštartuje službu, napr.: just restart grafana
[group('služby')]
restart service:
    {{ compose }} restart {{ service }}

# Stiahne nové verzie obrazov a znova zostaví generátor
[group('služby')]
update:
    {{ compose }} pull traefik homepage rustfs postgres adminer grafana
    {{ compose }} build --pull generator
    @just up

# Zmaže všetky služby AJ DÁTA (RustFS, PostgreSQL, Grafana)
[group('služby')]
[confirm("Zmažú sa všetky dáta v RustFS, PostgreSQL a Grafane. Naozaj?")]
destroy:
    {{ compose }} down --volumes

# --- Úložiská ---------------------------------------------------------------

# Vytvorí bucket, ak ešte neexistuje (počká, kým RustFS nabehne)
[group('úložiská')]
bucket:
    #!/usr/bin/env bash
    set -euo pipefail
    for _ in $(seq 1 30); do
        {{ aws }} s3 ls >/dev/null 2>&1 && break
        sleep 2
    done
    if {{ aws }} s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
        echo "Bucket $BUCKET existuje"
    else
        {{ aws }} s3 mb "s3://$BUCKET"
    fi

# Posledné súbory v buckete, napr.: just ls raw/ 20
[group('úložiská')]
ls prefix="raw/" count="10":
    {{ aws }} s3 ls "s3://$BUCKET/{{ prefix }}" --recursive | sort | tail -n {{ count }}

# Vypíše obsah súboru z bucketu, napr.: just cat control/control.json
[group('úložiská')]
cat key:
    {{ aws }} s3 cp "s3://$BUCKET/{{ key }}" -

# Vypíše najnovšiu dávku z raw/
[group('úložiská')]
latest:
    #!/usr/bin/env bash
    set -euo pipefail
    key="$({{ aws }} s3 ls "s3://$BUCKET/raw/" --recursive | sort | tail -n 1 | awk '{print $4}')"
    echo "== $key"
    {{ aws }} s3 cp "s3://$BUCKET/$key" - | sed -n "1,10p"  # sed dočíta celý vstup; head by spôsobil broken pipe

# Konzola PostgreSQL
[group('úložiská')]
psql:
    {{ compose }} exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"

# --- Poruchy a rýchlosť generátora ------------------------------------------

# Stav porúch a rýchlosti
[group('poruchy')]
status:
    @{{ gen }} status

# Zapne poruchu, napr.: just on battery --sensors 7 12
[group('poruchy')]
on fault *args:
    @{{ gen }} on {{ fault }} {{ args }}

# Vypne poruchu (bez parametra všetky)
[group('poruchy')]
off fault="all":
    @{{ gen }} off {{ fault }}

# Zmení rýchlosť prehrávania (24 = 1 hodina je 1 deň dát)
[group('poruchy')]
speed value:
    @{{ gen }} speed {{ value }}

# Slabá batéria na senzoroch
[group('poruchy')]
battery +sensors="7":
    @just on battery --sensors {{ sensors }}

# Mŕtve senzory
[group('poruchy')]
dead +sensors="7":
    @just on dead_sensor --sensors {{ sensors }}

# Tichá chyba: zapíše sa len časť riadkov
[group('poruchy')]
partial fraction="0.5":
    @just on partial --fraction {{ fraction }}

# Duplicitná dávka (count-krát, potom sa vypne sama)
[group('poruchy')]
duplicate count="1":
    @just on duplicate_batch --count {{ count }}

# Zmena schémy, napr.: just schema temperature=temp
[group('poruchy')]
schema +renames="temperature=temp":
    @just on schema_change --rename {{ renames }}

# Omeškanie: dávky sa zadržia, kým poruchu nevypneš (just off delay)
[group('poruchy')]
delay:
    @just on delay

# Zmaže dáta zo senzorov, nahrá nanovo históriu a spustí stream od teraz
[group('poruchy')]
[confirm("Zmažú sa všetky dáta v sensors/raw/ a nahrá sa nová história. Účastníkom sa posunú hodiny. Pokračovať?")]
history:
    {{ compose }} build generator
    {{ compose }} stop generator
    {{ aws }} s3 rm "s3://$BUCKET/raw/" --recursive --only-show-errors
    {{ aws }} s3 rm "s3://$BUCKET/control/" --recursive --only-show-errors
    {{ compose }} run --rm generator python -m sensor_generator.history
    {{ compose }} up -d generator

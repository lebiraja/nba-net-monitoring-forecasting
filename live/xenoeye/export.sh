#!/usr/bin/env bash
set -u

EXP_DIR="/var/lib/xenoeye/exp"
FAIL_DIR="/var/lib/xenoeye/expfailed"

shopt -s nullglob
files=("${EXP_DIR}"/*.sql)
shopt -u nullglob

if [ "${#files[@]}" -eq 0 ]; then
    exit 0
fi

mkdir -p "${FAIL_DIR}"
err_file="$(mktemp /tmp/xe-psql-err.XXXXXX)"

if {
    echo "BEGIN;"
    cat "${files[@]}"
    echo "COMMIT;"
} | PGPASSWORD="${POSTGRES_PASSWORD}" psql -h timescaledb -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" -v ON_ERROR_STOP=1 >/dev/null 2>"${err_file}"; then
    rm -f "${files[@]}" "${err_file}"
    exit 0
else
    cat "${err_file}" >&2
    rm -f "${err_file}"
    mv -f "${files[@]}" "${FAIL_DIR}/"
    exit 1
fi

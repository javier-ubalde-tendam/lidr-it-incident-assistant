#!/bin/sh
# T059 Fase 1 (offline, sin OPENAI_API_KEY). Proyecto desechable fixture-i2d2-prov (puerto 55433).
# Los informes se escriben bajo reports/final (volumen ./reports) y se copian después a evidence/final.
export MSYS_NO_PATHCONV=1 POSTGRES_HOST_PORT=55433
unset OPENAI_API_KEY
P="docker compose -p fixture-i2d2-prov --profile test"
R=reports/final
mkdir -p $R/offline-1 $R/offline-2 $R/frontend $R/lint
$P build test ui-test > $R/build.log 2>&1; echo "exit=$?" >> $R/build.log
$P up -d db >> $R/build.log 2>&1
for n in 1 2; do
  $P run --rm --no-deps -e REPORTS_DIR=/reports/final/offline-$n \
    -e PYTEST_ADDOPTS="--junitxml=/reports/final/offline-$n/junit.xml" \
    test pytest -p no:cacheprovider -m "not provider" -q > $R/offline-$n/pytest.log 2>&1
  echo "exit=$?" >> $R/offline-$n/pytest.log
done
$P run --rm --no-deps -e REPORTS_DIR=/reports/final/frontend \
  -e PYTEST_ADDOPTS="--junitxml=/reports/final/frontend/junit.xml" \
  ui-test pytest -p no:cacheprovider -q > $R/frontend/pytest.log 2>&1
echo "exit=$?" >> $R/frontend/pytest.log
for s in test ui-test; do
  d=backend; [ $s = ui-test ] && d=frontend
  m="mypy"; [ $s = ui-test ] && m="mypy ."
  $P run --rm --no-deps $s ruff check . > $R/lint/ruff-check-$d.log 2>&1; echo "exit=$?" >> $R/lint/ruff-check-$d.log
  $P run --rm --no-deps $s ruff format --check . > $R/lint/ruff-format-$d.log 2>&1; echo "exit=$?" >> $R/lint/ruff-format-$d.log
  $P run --rm --no-deps $s sh -c "$m" > $R/lint/mypy-$d.log 2>&1; echo "exit=$?" >> $R/lint/mypy-$d.log
done
echo done > $R/PHASE1_DONE

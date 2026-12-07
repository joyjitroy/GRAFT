#!/bin/bash
cd "$(dirname "$0")/.."
rm -f state/events.jsonl results/*.csv
python3 bench/run_tests.py t1 t2 t3 t5
echo ALLDONE

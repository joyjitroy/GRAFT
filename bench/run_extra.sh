#!/bin/bash
cd "$(dirname "$0")/.."
python3 bench/run_tests.py t1g t3 t1poll
echo EXTRADONE

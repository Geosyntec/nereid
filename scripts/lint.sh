#!/usr/bin/env bash

set -e
set -x

mkdir -p .mypy_cache
mypy nereid/nereid
ruff format nereid --check --diff
ruff check nereid --diff

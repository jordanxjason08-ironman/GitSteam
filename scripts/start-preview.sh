#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
exec python3 -m backend --host 127.0.0.1 --port "${ATLAS_PREVIEW_PORT:-4183}"

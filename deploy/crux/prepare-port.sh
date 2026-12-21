#!/bin/bash
set -euo pipefail
exec bash "$(git rev-parse --show-toplevel)/deploy/crux-ports/prepare.sh" "$@"

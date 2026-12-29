#!/usr/bin/env bash
# Post-merge audit: check the commits a push added to the branch.
# Usage: audit-range.sh <previous-tip>     (github.event.before)
#
# The range is never guessed. A first push (previous tip all zeros, or none) is
# audited in full. A previous tip that no longer exists, as after a history
# replacement, fails the audit: checking only the newest commit would report
# success for commits nobody looked at.
set -euo pipefail

BEFORE=${1:-}
CHECK="$(dirname "$0")/check-commits.sh"

if [ -z "$BEFORE" ] || [[ "$BEFORE" =~ ^0+$ ]]; then
  exec bash "$CHECK" --root HEAD
fi
if ! git cat-file -e "$BEFORE^{commit}" 2>/dev/null; then
  echo "::error::the previous tip $BEFORE is not in this repository (history replaced?) — the pushed commits cannot be identified; audit them by hand"
  exit 2
fi
exec bash "$CHECK" "$BEFORE" HEAD

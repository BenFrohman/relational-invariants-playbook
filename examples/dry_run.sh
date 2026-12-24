#!/usr/bin/env bash
# 30-second offline dry run of GBS Playbook 08 // Sven: Relational Invariants.
# No network, no tokens, nothing published. Writes only into a temporary folder.
set -uo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
GATE="python3 scripts/invariant_gate.py"
STATUS=0

expect() {  # expect <expected-exit> <label> <cmd...>
  local want="$1" label="$2"; shift 2
  "$@" > "$WORK/out.txt" 2>&1
  local got=$?
  if [ "$got" = "$want" ]; then
    echo "  ok   $label (exit $got)"
  else
    echo "  FAIL $label (exit $got, expected $want)"; cat "$WORK/out.txt"; STATUS=1
  fi
}

echo "== 1. init: write a starter relational-invariant contract"
$GATE init "$WORK/contract.json"
expect 0 "starter contract validates" $GATE validate "$WORK/contract.json"
expect 0 "bundled contract validates" $GATE validate examples/contract.json

echo
echo "== 2. audit: clean two-cycle reflection loop"
$GATE audit examples/contract.json examples/trace_clean_pass.json
expect 0 "clean trace passes" $GATE audit examples/contract.json examples/trace_clean_pass.json

echo
echo "== 3. audit: failure-mode traces are caught"
for f in examples/trace_fail_*.json; do
  expect 1 "$(basename "$f") is rejected" $GATE audit examples/contract.json "$f"
  $GATE audit examples/contract.json "$f" | grep -E '^  - FAIL ' | sed 's/^/       /'
done

echo
echo "== 4. receipts are deterministic and verifiable"
$GATE audit examples/contract.json examples/trace_clean_pass.json --json --output "$WORK/r1.json"
$GATE audit examples/contract.json examples/trace_clean_pass.json --json --output "$WORK/r2.json"
if cmp -s "$WORK/r1.json" "$WORK/r2.json"; then echo "  ok   two runs produce byte-identical reports"; else echo "  FAIL reports differ"; STATUS=1; fi
expect 0 "receipt verifies" $GATE verify-receipt "$WORK/r1.json"
python3 - "$WORK/r1.json" <<'PY'
import json, sys
p = sys.argv[1]
r = json.load(open(p))
r["verdict"] = "fail" if r["verdict"] == "pass" else "pass"
json.dump(r, open(p, "w"))
PY
expect 1 "tampered report fails receipt check" $GATE verify-receipt "$WORK/r1.json"

echo
if [ "$STATUS" = 0 ]; then echo "Dry run complete: clean loop passed, every failure mode caught, receipts verified."; else echo "Dry run FAILED."; fi
exit "$STATUS"

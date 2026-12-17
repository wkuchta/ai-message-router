#!/usr/bin/env bash
set -euo pipefail
stage=stage2
source "$(dirname "$0")/trials.bash"
tag=qwen3:1.7b
run_phase BASE "$tag" en-v2 20 --fresh
run_phase QUOTED "$tag" quoted 20 --fresh
run_phase DISPATCH "$tag" dispatch 20 --fresh
winner=$(python3 scripts/selection.py "$dir" select)
echo "WINNER $winner" | tee "$dir/winner"
case "$winner" in
    BASE)     policy=en-v2 ;;
    QUOTED)   policy=quoted ;;
    DISPATCH) policy=dispatch ;;
    *) exit 2 ;;
esac
run_phase CHECK "$tag" "$policy" 15
run_phase HOLD "$tag" "$policy" 20 --unseen
if [[ $winner != BASE ]]; then
    run_phase CONTROL "$tag" en-v2 20 --unseen
fi
python3 scripts/selection.py "$dir" verify
echo "DONE winner=$winner"

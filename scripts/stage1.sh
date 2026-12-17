#!/usr/bin/env bash
set -euo pipefail
stage=stage1
source "$(dirname "$0")/trials.bash"
run_phase REF qwen3:1.7b en 15
run_phase MINI qwen3:1.7b en-v2 15
run_phase ALT qwen2.5:3b en-v2 15
run_phase INST qwen3:4b-instruct en-v2 15
# A single diagnostic request on the original 4B tag. Excluded from ranking.
run_phase CTRL qwen3:4b en-v2 1
winner=$(python3 scripts/metrics.py "$dir" select)
echo "WINNER $winner" | tee "$dir/winner"
case "$winner" in
    REF) run_phase FRESH qwen3:1.7b en 20 --fresh ;;
    MINI) run_phase FRESH qwen3:1.7b en-v2 20 --fresh ;;
    ALT) run_phase FRESH qwen2.5:3b en-v2 20 --fresh ;;
    INST) run_phase FRESH qwen3:4b-instruct en-v2 20 --fresh ;;
    *) exit 2 ;;
esac
if [[ $winner != REF ]]; then
    run_phase BASE qwen3:1.7b en 20 --fresh
fi
python3 scripts/metrics.py "$dir" verify
echo "DONE winner=$winner"

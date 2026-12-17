#!/usr/bin/env bash
# One local project, one model at a time. Only weights survive transitions.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ -z ${DOCKER_HOST:-} && $(docker context inspect --format '{{.Endpoints.docker.Host}}') == unix://* ]] || exit 2
root=$(docker info --format '{{.DockerRootDir}}')
for path in "$root" /var/lib/containerd; do
    if [[ -d $path ]]; then
        free=$(df -Pk "$path" | awk 'END {print $4}')
        (( free >= 12*1024*1024 )) || { echo "Za mało miejsca w $path"; exit 2; }
    fi
done
export API_PORT=18741 MAILPIT_PORT=18742
project="wskz-compare-$(cut -c1-12 /proc/sys/kernel/random/uuid)"
dc=(docker compose -p "$project" -f docker-compose.yml)
dir="reports/$project"
mkdir -p reports
mkdir "$dir"
echo "OUTPUT $dir"
phase=init
child=""
cleanup() {
    local rc=$?
    trap - EXIT INT TERM
    if [[ -n $child ]]; then kill "$child" 2>/dev/null || true; wait "$child" || true; fi
    if (( rc != 0 )); then
        "${dc[@]}" logs --no-color --tail=35 >"$dir/$phase.log" 2>&1 || true
    fi
    "${dc[@]}" down -v --timeout 10 || exit 2
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
memory() { awk '/^MemAvailable:/{print $2}' /proc/meminfo; }
guard() {
    local ram
    ram=$(memory)
    printf '%s\t%s\t%s\n' "$(date -Iseconds)" "$ram" "$(awk '/^SwapFree:/{print $2}' /proc/meminfo)" >>"$dir/$phase.host.tsv"
    if (( ram < 1024*1024 )); then echo 'MemAvailable < 1 GiB'; exit 2; fi
}
wait_ram() {
    local min=$1
    for _ in {1..20}; do
        if (( $(memory) >= min )); then return 0; fi
        sleep 3
    done
    return 1
}
start_model() {
    local variant=$1 ram=$2 need=4
    export MODEL="$3" ROUTER_POLICY="$variant" OLLAMA_MEMORY="$ram"
    [[ $ram != 4g ]] || need=5
    wait_ram "$((need*1024*1024))" || return 5
    echo "$phase init $(date -Iseconds) $MODEL $ROUTER_POLICY $ram"
    "${dc[@]}" config -q
    timeout 28m "${dc[@]}" up -d --build >"$dir/$phase.compose.log" 2>&1 &
    child=$!
    while kill -0 "$child" 2>/dev/null; do guard; sleep 2; done
    if ! wait "$child"; then child=""; tail -25 "$dir/$phase.compose.log"; exit 2; fi
    child=""
    local deadline=$((SECONDS+75))
    until curl -fsS --noproxy '*' --max-time 7 "http://127.0.0.1:$API_PORT/ready" -o "$dir/$phase.ready.json" 2>"$dir/$phase.err"; do
        (( SECONDS < deadline )) || { echo 'API timeout'; exit 2; }
        guard; sleep 2
    done
    curl -fsS --noproxy '*' --max-time 8 -o /dev/null "http://127.0.0.1:$API_PORT/api/v1/docs"
    cid=$("${dc[@]}" ps -q ollama)
    local bytes=$((need*1073741824-1073741824))
    local limits
    limits=$(docker inspect -f '{{.HostConfig.NanoCpus}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}}' "$cid")
    [[ "$limits" == "2000000000 $bytes $bytes" ]] || { echo "Unexpected limits: $limits"; exit 2; }
    echo "$phase $MODEL $ROUTER_POLICY $limits" >"$dir/$phase.env"
    "${dc[@]}" exec -T ollama ollama list >>"$dir/$phase.env"
    echo "$phase ready $(date -Iseconds)"
}
trial() {
    local offset=$1 count=$2 rc=0
    timeout 40m "${dc[@]}" exec -T api python benchmark.py --json --rows --offset "$offset" --limit "$count" >"$dir/$phase.json" &
    child=$!
    while kill -0 "$child" 2>/dev/null; do
        guard
        printf '%s\t%s\t' "$(date -Iseconds)" "$(memory)" >>"$dir/$phase.stats"
        docker stats --no-stream --format $'{{.CPUPerc}}\t{{.MemUsage}}' "$cid" >>"$dir/$phase.stats"
        sleep 1
    done
    wait "$child" || rc=$?
    child=""
    (( rc <= 1 )) || exit "$rc"
    docker inspect --format 'OOMKilled={{.State.OOMKilled}} restart_count={{.RestartCount}}' "$cid" >>"$dir/$phase.env"
    python3 - "$dir" "$phase" "$count" <<'PY'
import json,sys
from pathlib import Path
directory,label,count=sys.argv[1:]
d=json.loads((Path(directory)/(label+'.json')).read_text())
assert len(d['rows'])==int(count)
print(label, d['models'],d['correct_routes'],d['cases'],d['verified_mail'],d['api_ms'],[r['id'] for r in d['failures']],flush=True)
# Missing or late tool calls count against the model.
# If SMTP or the infrastructure failed, the comparison is no longer reliable.
if d['mail_errors'] or any(r['error'] and r['error'] not in ('API HTTP 502','API HTTP 504') for r in d['rows']):
    raise SystemExit(4)
PY
    "${dc[@]}" down --timeout 10
}
select_run() {
    python3 - "$dir" "$@" <<'PY'
import json,sys
from pathlib import Path
def score(label):
    record=json.loads((Path(sys.argv[1])/(label+'.json')).read_text())
    return record['passed'],-(record['api_ms']['median'] or float('inf'))
print(max(sys.argv[2:],key=score))
PY
}
phase=A
start_model pl 3g qwen3:1.7b
trial 0 25
phase=B
start_model pl-examples 3g qwen3:1.7b
trial 0 25
small=$(select_run A B)
policy=pl
if [[ $small == B ]]; then policy=pl-examples; fi
phase=C
winner=$small
if wait_ram "$((5*1024*1024))"; then
    start_model "$policy" 4g qwen3:4b
    trial 0 25
    winner=$(select_run "$small" C)
else
    echo 'Skipping C, available RAM below 5 GiB.' | tee "$dir/C.skipped"
fi
phase=EN
start_model en 3g qwen3:1.7b
trial 0 25
winner=$(select_run EN "$winner")
echo "$winner" | tee "$dir/winner"
phase=hold
if [[ $winner == C ]]; then
    start_model "$policy" 4g qwen3:4b
elif [[ $winner == EN ]]; then
    start_model en 3g qwen3:1.7b
else
    start_model "$policy" 3g qwen3:1.7b
fi
trial 25 75
python3 - "$dir" "$winner" <<'PY'
import json,sys
from pathlib import Path
from benchmark import combine
folder, winner = Path(sys.argv[1]), sys.argv[2]
def load(phase):
    return json.loads((folder/(phase+'.json')).read_text())
def config(phase):
    return (folder/(phase+'.env')).read_text().splitlines()[0].split()[1:]
if config(winner) != config('hold'):
    raise SystemExit('Różne konfiguracje testowe.')
result = combine(load(winner), load('hold'))
(folder/'full.json').write_text(json.dumps(result, indent=2, ensure_ascii=False))
print('full', result['correct_routes'], result['cases'], result['verified_mail'], result['api_ms'])
PY
echo "DONE winner=$winner"

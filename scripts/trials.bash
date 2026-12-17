#!/usr/bin/env bash
# Shared startup, resource guard and cleanup for stage1.sh and stage2.sh.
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
project="wskz-${stage:?}-$(cut -c1-12 /proc/sys/kernel/random/uuid)"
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
    "${dc[@]}" config -q || exit 2
    timeout 10m "${dc[@]}" up -d --build >"$dir/$phase.compose.log" 2>&1 &
    child=$!
    while kill -0 "$child" 2>/dev/null; do guard; sleep 2; done
    if ! wait "$child"; then child=""; tail -20 "$dir/$phase.compose.log"; return 6; fi
    child=""
    local deadline=$((SECONDS+75))
    until curl -fsS --noproxy '*' --max-time 7 "http://127.0.0.1:$API_PORT/ready" -o "$dir/$phase.ready.json" 2>"$dir/$phase.err"; do
        (( SECONDS < deadline )) || { echo 'API timeout'; exit 2; }
        guard; sleep 2
    done
    curl -fsS --noproxy '*' --max-time 8 -o /dev/null "http://127.0.0.1:$API_PORT/api/v1/docs" || exit 2
    cid=$("${dc[@]}" ps -q ollama) || exit 2
    local bytes=$((need*1073741824-1073741824))
    local limits
    limits=$(docker inspect -f '{{.HostConfig.NanoCpus}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}}' "$cid")
    [[ "$limits" == "2000000000 $bytes $bytes" ]] || { echo "Unexpected limits: $limits"; exit 2; }
    echo "$phase $MODEL $ROUTER_POLICY $limits" >"$dir/$phase.env"
    "${dc[@]}" exec -T ollama ollama list >>"$dir/$phase.env" || exit 2
    echo "$phase ready $(date -Iseconds)"
}
trial() {
    local count=$1 rc=0
    shift
    timeout 16m "${dc[@]}" exec -T api python benchmark.py --json --rows --limit "$count" --stop-on-errors 3 "$@" >"$dir/$phase.json" &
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
    "${dc[@]}" logs --no-color --no-log-prefix api >"$dir/$phase.api.log"
    python3 scripts/metrics.py "$dir" "$phase" "$count" | tee "$dir/$phase.metrics"
    "${dc[@]}" down --timeout 10
}
run_phase() {
    phase=$1
    local tag=$2 profile=$3 count=$4 mem=4g
    shift 4
    if [[ $tag == qwen3:1.7b ]]; then mem=3g; fi
    if start_model "$profile" "$mem" "$tag"; then
        trial "$count" "$@"
    else
        local rc=$?
        echo "SKIP $phase start error $rc" | tee "$dir/$phase.skipped"
        "${dc[@]}" logs --no-color --tail=25 >"$dir/$phase.log" 2>&1 || true
        "${dc[@]}" down --timeout 10
    fi
}

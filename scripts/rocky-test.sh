#!/usr/bin/env bash
# One isolated CPU trial. Run from a Linux Docker host, never over a remote Docker context.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
docker compose version
endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
if [[ $endpoint != unix://* || -n ${DOCKER_HOST:-} ]]; then
    echo "Wybierz lokalny kontekst Docker bez DOCKER_HOST." >&2
    exit 2
fi

export MODEL='qwen3:1.7b' OLLAMA_MEMORY=3g API_PORT=18741 MAILPIT_PORT=18742
project="wskz-test-$(cut -c1-12 /proc/sys/kernel/random/uuid)"
compose=(docker compose -p "$project" -f docker-compose.yml)
"${compose[@]}" config -q
memory_kib() { awk -v key="$1:" '$1==key {print $2}' /proc/meminfo; }
before=$(memory_kib MemAvailable)
if (( before < 4096 * 1024 )); then
    echo "Mniej niż 4 GiB dostępnej pamięci. Pomijam próbę na współdzielonym hoście." >&2
    exit 2
fi
root=$(docker info --format '{{.DockerRootDir}}')
paths=("$root")
if [[ -d /var/lib/containerd ]]; then paths+=(/var/lib/containerd); fi
for storage in "${paths[@]}"; do
    free_kib=$(df -Pk "$storage" | awk 'END {print $4}')
    if (( free_kib < 12 * 1024 * 1024 )); then
        echo "Mniej niż 12 GiB wolnego miejsca w $storage. Przerwano." >&2
        exit 2
    fi
done

dir="reports/$project"
mkdir -p reports
mkdir "$dir"
echo "Projekt $project. Raporty $dir"
cleanup() {
    local rc=$?
    trap - EXIT INT TERM
    if (( rc != 0 )); then
        "${compose[@]}" logs --no-color --tail=40 >"$dir/diagnostics.log" 2>&1 || true
    fi
    "${compose[@]}" down -v --timeout 10 || { echo "Sprawdź sprzątanie projektu $project" >&2; exit 2; }
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# Sample from the very start, including image extraction and loading model weights.
echo -e 'timestamp\tMemAvailableKiB\tSwapFreeKiB' >"$dir/startup.tsv"
start=$SECONDS
timeout 35m "${compose[@]}" up -d --build &
startup=$!
while kill -0 "$startup" 2>/dev/null; do
    available=$(memory_kib MemAvailable)
    printf '%s\t%s\t%s\n' "$(date -Iseconds)" "$available" "$(memory_kib SwapFree)" >>"$dir/startup.tsv"
    if (( available < 1024 * 1024 )); then
        echo "Mniej niż 1 GiB dostępnej pamięci przy starcie. Przerywam próbę." >&2
        kill "$startup" 2>/dev/null || true
        wait "$startup" || true
        exit 2
    fi
    sleep 1
done
wait "$startup"
url=http://127.0.0.1:$API_PORT
# Docker may accept TCP connections before Uvicorn starts. Only retry a read-only GET.
deadline=$((SECONDS + 75))
until curl -fsS --max-time 7 --noproxy '*' -o "$dir/ready.json" "$url/ready" 2>"$dir/ready.err"; do
    if (( SECONDS >= deadline )); then
        echo "API nie zgłosiło gotowości w wyznaczonym czasie." >&2
        cat "$dir/ready.err" >&2
        exit 2
    fi
    sleep 2
done
cat "$dir/ready.json"
echo
curl -fsS --noproxy '*' --max-time 8 -o /dev/null "$url/api/v1/docs"
cid=$("${compose[@]}" ps -q ollama)
limits=$(docker inspect -f '{{.HostConfig.NanoCpus}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}}' "$cid")
if [[ "$limits" != '2000000000 3221225472 3221225472' ]]; then
    echo "Nieoczekiwane limity Ollamy. Przerwano test." >&2
    exit 2
fi
{
    echo "ready_seconds=$((SECONDS-start))"
    echo "limits_nanoCPU_memory_memorySwap=$limits"
    echo "mem_available_before_kib=$before"
    awk 'NR>1 && (!min || $2<min) {min=$2} END {if (min) print "min_startup_MemAvailable_kib=" min}' "$dir/startup.tsv"
    "${compose[@]}" exec -T ollama ollama list
} | tee "$dir/environment.txt"
sample() {
    printf '%s\t%s\t%s\t' "$(date -Iseconds)" "$(memory_kib MemAvailable)" "$(memory_kib SwapFree)"
    docker stats --no-stream --format $'{{.CPUPerc}}\t{{.MemUsage}}' "$cid"
}
echo -e 'timestamp\tMemAvailableKiB\tSwapFreeKiB\tOllamaCPU\tOllamaRAM' >"$dir/resources.tsv"
sample >>"$dir/resources.tsv"
timeout 15m "${compose[@]}" exec -T api python benchmark.py --limit 25 --json >"$dir/result.json" &
trial=$!
while kill -0 "$trial" 2>/dev/null; do
    if (( $(memory_kib MemAvailable) < 1024 * 1024 )); then
        echo "Mniej niż 1 GiB dostępnej pamięci. Przerywam próbę." >&2
        kill "$trial" 2>/dev/null || true
        wait "$trial" || true
        exit 2
    fi
    sample >>"$dir/resources.tsv"
    sleep 1
done
status=0
wait "$trial" || status=$?
cat "$dir/result.json"
awk 'NR>1 && (!min || $2<min) {min=$2} END {print "min_MemAvailable_kib=" min}' "$dir/resources.tsv" | tee -a "$dir/environment.txt"
docker inspect --format 'OOMKilled={{.State.OOMKilled}} restart_count={{.RestartCount}}' "$cid" | tee -a "$dir/environment.txt"
exit "$status"

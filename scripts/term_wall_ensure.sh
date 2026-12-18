#!/usr/bin/env bash
set -euo pipefail

fail() {
    printf 'TERM_WALL=FAIL reason=%s\n' "$1"
    exit 1
}

case "${1-}" in
    ""|--print-url) ;;
    *) fail arguments ;;
esac
(( $# <= 1 )) || fail arguments

rule_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd) || fail rule_root
port=${TERM_WALL_PORT:-8218}
token_file=${TERM_WALL_TOKEN_FILE:-/data/hongzefu/robomme2/data/code/term_wall/token.txt}
session=${TERM_WALL_SESSION:-cc-term-wall}
log=${TERM_WALL_LOG:-${TMPDIR:-/tmp}/term_wall_${port}.log}
tmux_cmd=(tmux)
if [[ -n ${TERM_WALL_TMUX_SOCKET:-} ]]; then
    tmux_cmd+=(-L "$TERM_WALL_TMUX_SOCKET")
fi

listeners=$(ss -H -ltn "sport = :$port") || fail port_check
if [[ -z $listeners ]]; then
    if "${tmux_cmd[@]}" has-session -t "=$session" 2>/dev/null; then
        "${tmux_cmd[@]}" kill-session -t "=$session" || fail stale_session
    fi
    "${tmux_cmd[@]}" new-session -d -s "$session" bash -o pipefail -c \
        'python3 -I "$1" "$2" "$3" 2>&1 | tee -a -- "$4"' \
        term_wall "$rule_root/tools/term_wall/wall.py" "$port" "$token_file" "$log" \
        || fail tmux_start

    deadline=$((SECONDS + 10))
    while [[ -z $listeners ]]; do
        "${tmux_cmd[@]}" has-session -t "=$session" 2>/dev/null || fail wall_exited
        (( SECONDS < deadline )) || fail listen_timeout
        sleep 0.1
        listeners=$(ss -H -ltn "sport = :$port") || fail port_check
    done
fi

if [[ ${1-} == --print-url ]]; then
    host=$(hostname -f) || fail hostname
    token=$(<"$token_file") || fail token_file
    # 与终端墙读取口令时一样，去掉首尾空白。
    token=${token#"${token%%[![:space:]]*}"}
    token=${token%"${token##*[![:space:]]}"}
    printf 'TERM_WALL=OK url=http://%s:%s/%s/?pat=cc-\n' "$host" "$port" "$token"
fi

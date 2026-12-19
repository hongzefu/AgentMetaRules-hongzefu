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
if [[ $(uname -s) == Darwin ]]; then
    default_token_file=$HOME/.config/term_wall/token.txt
else
    default_token_file=/data/hongzefu/robomme2/data/code/term_wall/token.txt
fi
token_file=${TERM_WALL_TOKEN_FILE:-$default_token_file}
session=${TERM_WALL_SESSION:-cc-term-wall}
log=${TERM_WALL_LOG:-${TMPDIR:-/tmp}/term_wall_${port}.log}
tmux_cmd=(tmux)
if [[ -n ${TERM_WALL_TMUX_SOCKET:-} ]]; then
    tmux_cmd+=(-L "$TERM_WALL_TMUX_SOCKET")
fi

# Linux 用 iproute2 的 ss；macOS 没有 ss，改用 lsof（没人监听时退出码 1、无输出）。
port_listeners() {
    if command -v ss >/dev/null 2>&1; then
        ss -H -ltn "sport = :$port"
        return
    fi
    local out rc=0
    out=$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -t) || rc=$?
    if (( rc == 1 )) && [[ -z $out ]]; then
        return 0
    fi
    (( rc == 0 )) || return "$rc"
    printf '%s\n' "$out"
}

# macOS 默认口令文件不存在时，在本机生成一个随机口令（只本人可读，不进进程参数）。
if [[ -z ${TERM_WALL_TOKEN_FILE:-} && $(uname -s) == Darwin && ! -e $token_file ]]; then
    (
        umask 077
        mkdir -p -- "$(dirname -- "$token_file")" &&
            tmp=$(mktemp "$token_file.XXXXXX") &&
            python3 -I -c 'import secrets; print(secrets.token_urlsafe(24))' >"$tmp" &&
            mv -- "$tmp" "$token_file"
    ) || fail token_file
fi

listeners=$(port_listeners) || fail port_check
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
        listeners=$(port_listeners) || fail port_check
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

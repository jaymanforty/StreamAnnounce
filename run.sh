#!/bin/bash
set -euo pipefail

cd -- "$(dirname -- "$0")"

pid_file="bot.pid"
log_file="bot.log"

if [[ -f "$pid_file" ]]; then
    old_pid="$(<"$pid_file")"
    if [[ "$old_pid" =~ ^[0-9]+$ ]] && kill -0 "$old_pid" 2>/dev/null; then
        echo "StreamAnnounce is already running with PID $old_pid."
        exit 0
    fi
    rm -f -- "$pid_file"
fi

nohup "$PWD/venv/bin/python" -u "$PWD/run.py" \
    >> "$log_file" 2>&1 < /dev/null &
bot_pid=$!
echo "$bot_pid" > "$pid_file"
disown "$bot_pid" 2>/dev/null || true

sleep 1
if kill -0 "$bot_pid" 2>/dev/null; then
    echo "StreamAnnounce started with PID $bot_pid."
    echo "Logs: $PWD/$log_file"
else
    echo "StreamAnnounce failed to start. Check $PWD/$log_file." >&2
    exit 1
fi

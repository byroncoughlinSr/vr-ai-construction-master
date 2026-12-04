#!/bin/bash
# Stop what start_all.sh started: pm-mcp (:8765), the backend (uvicorn :8000) and
# the Vite dev server (:3001, only with DASHBOARD_DEV=1). Leaves the Docker backend
# and the stdio pm-mcp instances used by Claude Code / OpenWork alone.

echo "🛑 Stopping VR Construction..."

# start_all.sh traps TERM and shuts down its own children.
if pkill -TERM -f "^(/usr)?/bin/bash [^ ]*start_all\.sh" 2>/dev/null; then
    echo "   Signalled start_all.sh"
    for _ in $(seq 1 10); do
        pgrep -f "^(/usr)?/bin/bash [^ ]*start_all\.sh" >/dev/null || break
        sleep 0.5
    done
fi

# Fallback for anything left over (e.g. start_all.sh was killed hard).
pkill -TERM -f "uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload" 2>/dev/null
pkill -TERM -f "pm-mcp --transport streamable-http --port 8765" 2>/dev/null
pids=$(lsof -ti:3001 2>/dev/null); [ -n "$pids" ] && kill $pids 2>/dev/null
sleep 1

still=""
for port in 8000 8765 3001; do
    ss -ltn "sport = :$port" | grep -q LISTEN && still="$still $port"
done
if [ -n "$still" ]; then
    echo "⚠️  Still listening on:$still"
else
    echo "✅ Stopped (ports 8000, 8765 and 3001 are free)"
fi

#!/bin/bash
export PATH="/Users/aditya/.local/bin:/opt/homebrew/bin:$PATH"

echo ""
echo "╔══════════════════════════════╗"
echo "║        AU — Starting...      ║"
echo "╚══════════════════════════════╝"
echo ""

# Start Ollama if not running
if ! pgrep -x "ollama" &>/dev/null; then
    echo "🧠 Starting AU's brain (Ollama)..."
    brew services start ollama
    sleep 2
fi

# Register Study Model Pipe & Start AU In-App Studio Server (port 8765)
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="/Users/aditya/.local/share/uv/tools/open-webui/bin/python"
if [ ! -f "$PYTHON" ]; then
    PYTHON="python3"
fi
"$PYTHON" "$DIR/src/app/register_study_model.py" >/dev/null 2>&1 || true

# Start Open WebUI if not already on port 8080
if ! lsof -i :8080 &>/dev/null; then
    echo "🌐 Starting AU's interface (Open WebUI)..."
    nohup /Users/aditya/.local/bin/open-webui serve > ~/.offline-ai/webui.log 2>&1 &
    echo "⏳ Warming up... (15 seconds)"
    sleep 15
fi

# Start AU Studio Server if not already on port 8765
if ! lsof -i :8765 &>/dev/null; then
    echo "🎓 Starting AU In-App Study Studio (port 8765)..."
    nohup "$PYTHON" "$DIR/src/app/au_studio_server.py" 8765 > ~/.offline-ai/studio.log 2>&1 &
fi

echo "✅ AU is online!"
echo ""
echo "Opening AU in your browser → http://localhost:8080"
open http://localhost:8080

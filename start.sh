#!/usr/bin/env bash
# start.sh — start both FastAPI and Streamlit in development
set -e

echo "=== LeafIQ Enterprise ==="
echo ""

# Check .env exists
if [ ! -f .env ]; then
  cp .env.example .env
  echo "⚠  Created .env from template — edit DB and GROQ credentials before running."
  exit 1
fi

# Install deps
pip install -r requirements.txt --quiet

# Start FastAPI in background
uvicorn Backend.api.main:app --host 0.0.0.0 --port 8000 --reload &
API_PID=$!
echo "✅ FastAPI started (PID $API_PID) — http://localhost:8000/docs"

sleep 2

# Start Streamlit
streamlit run Frontend/app.py --server.port 8501 --server.address 0.0.0.0

# Cleanup on exit
kill $API_PID 2>/dev/null

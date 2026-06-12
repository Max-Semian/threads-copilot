#!/bin/sh
set -e

if [ "$SERVICE_TYPE" = "scheduler" ]; then
    echo "Starting scheduler worker..."
    exec python -m services.scheduler
elif [ "$SERVICE_TYPE" = "worker" ]; then
    if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
        echo "WARNING: TELEGRAM_BOT_TOKEN not set. Worker will idle. Set it in .env to enable the bot."
        exec sleep infinity
    else
        echo "Starting Telegram bot worker..."
        exec python -m bot.telegram_bot
    fi
else
    echo "Starting API server..."
    PORT="${PORT:-8000}"
    exec uvicorn main:app --host 0.0.0.0 --port "$PORT"
fi

ARG RADAR_PY_IMAGE=radar-py-ai:latest
FROM ${RADAR_PY_IMAGE}
USER root
RUN install -d -o 10001 -g 999 /priority-state && touch /priority-state/.keep
COPY ml /app/ml
COPY ml/priority_news_pilot/priority_news.py /app/ml/mvp_integration/priority_news.py
ENV ML_STATE_DIR=/priority-state PYTHONPATH=/app PYTHONUNBUFFERED=1
USER 10001:999
ENTRYPOINT ["/app/.venv/bin/python", "-m", "uvicorn", "ml.mvp_integration.priority_news:app", "--host", "0.0.0.0", "--port", "8000"]

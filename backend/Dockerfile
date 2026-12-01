# Backend image (T-1.4). Red Hat minimal Python image, numeric non-root user, hash-locked deps.
FROM registry.redhat.io/ubi9/python-314-minimal:latest

USER 0
RUN mkdir -p /app && chown 1001:0 /app
WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY --chown=1001:0 backend/ /app/backend/
COPY --chown=1001:0 agents/ /app/agents/
COPY --chown=1001:0 specs/03-agent-schemas/ /app/specs/03-agent-schemas/

USER 1001
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
CMD ["python", "-m", "backend.app.main"]

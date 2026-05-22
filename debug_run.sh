#!/bin/bash
docker run --rm -d --name qa_debug \
  --network ai_qa_intelligence_agent_default \
  --env-file /mnt/c/D/ai_qa_intelligence_agent/.env \
  -e QDRANT_URL=http://qdrant:6333 \
  -e QDRANT_PATH= \
  -e POSTGRES_URL=postgresql+asyncpg://postgres:password@postgres:5432/qa_intelligence \
  -e REDIS_URL=redis://redis:6379/0 \
  ai_qa_intelligence_agent-app \
  sh -c 'uvicorn app.main:app --host 0.0.0.0 --port 8000; echo "EXIT_CODE=$?"'

sleep 12
docker logs qa_debug 2>&1
docker rm -f qa_debug 2>/dev/null

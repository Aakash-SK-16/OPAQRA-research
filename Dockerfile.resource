FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

RUN pip install --no-cache-dir \
    fastapi \
    uvicorn \
    cryptography

COPY opaqra_core/ ./opaqra_core/

COPY services/__init__.py ./services/
COPY services/protected_hr.py ./services/
COPY services/resource_server.py ./services/
COPY services/secure_resource.py ./services/
COPY services/bounded_resource.py ./services/

RUN mkdir -p datasets .opaqra_lab

EXPOSE 8001

CMD ["python", "-m", "uvicorn", \
     "services.bounded_resource:app", \
     "--host", "0.0.0.0", \
     "--port", "8001"]

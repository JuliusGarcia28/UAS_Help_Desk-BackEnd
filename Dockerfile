# ===========================
# Imagen base
# ===========================
FROM python:3.12-slim

# Evita generar archivos .pyc y fuerza salida sin buffer
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# ===========================
# Instalar dependencias Python
# (psycopg-binary no requiere compilar nada)
# ===========================
COPY requirements.txt .

RUN pip install -r requirements.txt

# ===========================
# Copiar proyecto
# ===========================
COPY . .

# Archivos estáticos (admin de Django) servidos por WhiteNoise.
# SECRET_KEY temporal: solo se usa durante el build.
RUN SECRET_KEY=collectstatic-build python manage.py collectstatic --noinput

# Ejecutar como usuario sin privilegios
RUN useradd --create-home --uid 1000 appuser && chown -R appuser /app
USER appuser

# ===========================
# Puerto
# ===========================
EXPOSE 8000

# ===========================
# Ejecutar aplicación
# ===========================
ENV GUNICORN_WORKERS=3 \
    GUNICORN_TIMEOUT=120

#CMD gunicorn config.wsgi:application \
    #--bind 0.0.0.0:${PORT:-8000} \
    #--workers ${GUNICORN_WORKERS} \
    #--timeout ${GUNICORN_TIMEOUT} \
    #--access-logfile -

CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${GUNICORN_WORKERS} --timeout ${GUNICORN_TIMEOUT} --access-logfile -"]
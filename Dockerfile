FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY bot ./bot
RUN useradd --create-home --uid 1000 app && mkdir -p /app/data && chown app:app /app/data
USER app
CMD ["python", "-m", "bot"]

# Test image: docker build --target test -t booty-mamy-bot-test . && docker run --rm booty-mamy-bot-test
FROM base AS test
USER root
COPY requirements-dev.txt pytest.ini .env.example ./
RUN pip install -r requirements-dev.txt
COPY tests ./tests
COPY tools ./tools
COPY seed ./seed
USER app
CMD ["python", "-m", "pytest", "-v"]

# The default target is the bot itself
FROM base AS runtime

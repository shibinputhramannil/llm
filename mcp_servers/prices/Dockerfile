FROM python:3.14-slim
WORKDIR /app
COPY pyproject.toml ./
COPY prices_mcp ./prices_mcp
RUN pip install --no-cache-dir .
RUN useradd --create-home app
USER app
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --retries=10 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["python", "-m", "prices_mcp.server"]

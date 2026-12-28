FROM python:3.14-slim
WORKDIR /app
# Malayalam voices, pinned to one version and checked.
# The folder is made first, because --chmod would also apply to a folder that ADD makes.
RUN mkdir voices
ADD --chmod=644 --checksum=sha256:2e2687c43d0259d6586787c60707de4fd2e4bacb0006c6e1cc0eca35b69a7e9f \
  https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ml/ml_IN/meera/medium/ml_IN-meera-medium.onnx voices/
ADD --chmod=644 --checksum=sha256:8afdf194bf8867fe0e83801663611df083404abfbbc0fceffce2b6abb305603d \
  https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ml/ml_IN/meera/medium/ml_IN-meera-medium.onnx.json voices/
ADD --chmod=644 --checksum=sha256:c8757f68de367318b550f9aaf792fda42c38fb818e6969ca6698d7e6fe6f783e \
  https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ml/ml_IN/arjun/medium/ml_IN-arjun-medium.onnx voices/
ADD --chmod=644 --checksum=sha256:c75f0ad795462f6ac30a4461b46e0dce355794a329b19735ea57f270ef556a4b \
  https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ml/ml_IN/arjun/medium/ml_IN-arjun-medium.onnx.json voices/
COPY pyproject.toml ./
COPY tts ./tts
RUN pip install --no-cache-dir .
RUN useradd --create-home app
USER app
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --retries=10 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["uvicorn", "tts.main:app", "--host", "0.0.0.0", "--port", "8000"]

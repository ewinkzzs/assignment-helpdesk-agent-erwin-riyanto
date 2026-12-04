# Pola Sesi 14.2: FROM python -> WORKDIR -> COPY -> RUN pip -> CMD

# Python 3.12 = versi yang dipakai saat pengujian. Starter memakai 3.11, tapi numpy 2.5.x
# di requirements.txt tidak lagi menyediakan wheel untuk 3.11 sehingga build akan gagal.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# requirements.txt disalin lebih dulu agar layer instalasi di-cache:
# perubahan kode saja tidak memicu install ulang dependency.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Hanya kode aplikasi dan data yang masuk image (.env, tests, docs dikecualikan .dockerignore).
COPY app/ app/
COPY data/ data/

# Jalankan sebagai user biasa, bukan root.
RUN useradd --create-home --uid 1000 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

# --host 0.0.0.0 agar endpoint dapat diakses dari luar container.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

"""
Akses Gemini yang dipakai bersama oleh router.py dan rag.py.

Semua konfigurasi dibaca dari environment variable — tidak ada API key di kode.
Setiap kegagalan Gemini diubah menjadi LLMError, supaya main.py cukup menangkap
satu jenis error untuk kondisi "LLM gagal merespons".
"""

import logging
import os
import time
from functools import lru_cache

from google import genai
from google.genai import errors, types

CHAT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIM = int(os.getenv("GEMINI_EMBEDDING_DIM", "768"))
TIMEOUT_MS = int(os.getenv("GEMINI_TIMEOUT_MS", "30000"))
MAX_ATTEMPTS = int(os.getenv("GEMINI_MAX_ATTEMPTS", "3"))
RETRYABLE_CODES = {429, 500, 502, 503, 504}  # kuota sesaat & server Gemini sibuk

log = logging.getLogger("helpdesk.llm")


class LLMError(RuntimeError):
    """Gemini gagal merespons: key belum di-set, kuota habis, timeout, atau jawaban kosong."""


def _call_with_retry(action, what: str):
    """
    Jalankan panggilan Gemini; ulangi untuk error sementara (5xx/429) dengan jeda 1 dtk, 2 dtk, ...
    Error permanen (key salah, request tidak valid) langsung gagal tanpa diulang.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return action()
        except LLMError:
            raise
        except errors.APIError as error:
            retryable = getattr(error, "code", None) in RETRYABLE_CODES
            if not retryable or attempt == MAX_ATTEMPTS:
                raise LLMError(f"{what} gagal (HTTP {error.code}, percobaan {attempt}).") from error
            log.warning("%s: HTTP %s, ulangi (%d/%d)", what, error.code, attempt, MAX_ATTEMPTS)
            time.sleep(attempt)
        except Exception as error:  # jaringan putus, timeout
            if attempt == MAX_ATTEMPTS:
                raise LLMError(f"{what} gagal ({type(error).__name__}).") from error
            log.warning("%s: %s, ulangi (%d/%d)", what, type(error).__name__, attempt, MAX_ATTEMPTS)
            time.sleep(attempt)


@lru_cache(maxsize=1)
def get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise LLMError("GEMINI_API_KEY belum di-set. Salin .env.example menjadi .env lalu isi API key.")
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_MS))


def generate(prompt: str, *, system: str | None = None, temperature: float = 0.0,
             schema: types.Schema | None = None) -> str:
    """Panggil model chat. Dengan `schema`, jawaban dipaksa berupa JSON sesuai schema."""
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        thinking_config=types.ThinkingConfig(thinking_level="minimal"),
    )
    if schema is not None:
        config.response_mime_type = "application/json"
        config.response_schema = schema
    response = _call_with_retry(
        lambda: get_client().models.generate_content(model=CHAT_MODEL, contents=prompt, config=config),
        "Gemini generate",
    )
    text = (response.text or "").strip()
    if not text:
        raise LLMError("Gemini mengembalikan jawaban kosong.")
    return text


def embed(texts: list[str], task_type: str) -> list[list[float]]:
    """Embedding untuk banyak teks sekaligus dalam satu panggilan."""
    result = _call_with_retry(
        lambda: get_client().models.embed_content(
            model=EMBEDDING_MODEL,
            contents=texts,
            config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBEDDING_DIM),
        ),
        "Gemini embedding",
    )
    return [item.values for item in result.embeddings]

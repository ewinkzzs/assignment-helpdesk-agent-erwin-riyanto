"""
Entry point aplikasi FastAPI — IT Helpdesk Assistant.

Alur endpoint utama:
  1. Menerima pertanyaan/permintaan dari user
  2. Meneruskan ke router (router.py) untuk menentukan intent
  3. Router memanggil RAG (rag.py) atau tool (tools.py) sesuai intent
  4. Mengembalikan response terstruktur ke client

Semua response /ask — sukses maupun error — memakai bentuk yang sama:
  {"status": "success" | "error", "intent": "...", "data": {...}}
"""

import logging
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv

load_dotenv()  # baca .env saat dijalankan lokal; di Docker variabel datang dari --env-file

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, Field, field_validator  # noqa: E402

from app import rag  # noqa: E402
from app.llm import CHAT_MODEL, EMBEDDING_MODEL, LLMError  # noqa: E402
from app.router import handle_query  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("helpdesk")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Bangun index FAISS sekali saat startup. Tanpa API key, aplikasi gagal start dengan pesan jelas."""
    try:
        total = rag.build_index()
    except LLMError as error:
        log.error("Gagal membangun index FAISS saat startup: %s", error)
        raise SystemExit(1) from error
    log.info("Index FAISS siap: %d FAQ | chat=%s | embedding=%s", total, CHAT_MODEL, EMBEDDING_MODEL)
    yield


app = FastAPI(title="IT Helpdesk Assistant API", version="1.0.0", lifespan=lifespan)


class AskRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000,
                       examples=["Berapa jatah cuti tahunan karyawan tetap?"])

    @field_validator("query")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("query tidak boleh kosong")
        return value


class AskResponse(BaseModel):
    status: Literal["success", "error"]
    intent: Literal["faq", "ticket_status", "unknown"]
    data: dict


def error_response(code: int, message: str, intent: str = "unknown") -> JSONResponse:
    return JSONResponse(status_code=code,
                        content={"status": "error", "intent": intent, "data": {"message": message}})


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Body tidak valid (query kosong/terlalu panjang) tetap dijawab dengan format standar."""
    detail = "; ".join(err["msg"] for err in exc.errors())
    return error_response(422, f"Request tidak valid: {detail}")


@app.get("/health")
async def health():
    """Endpoint sederhana untuk memastikan service berjalan."""
    return {"status": "ok" if rag.is_ready() else "starting", "faq_indexed": rag._index.ntotal if rag.is_ready() else 0,
            "chat_model": CHAT_MODEL, "embedding_model": EMBEDDING_MODEL}


@app.post("/ask", response_model=AskResponse)
async def ask(request: AskRequest):
    """
    Endpoint utama. Menerima pertanyaan bebas dari user (bisa berupa
    pertanyaan informasi/kebijakan ATAU permintaan cek status tiket),
    lalu meneruskannya ke router untuk diproses.

    - LLM gagal merespons (kuota, jaringan, timeout) -> HTTP 503, status "error"
    - Intent tidak dikenali / di luar cakupan          -> HTTP 200, status "error", intent "unknown"
    - Error lain yang tidak terduga                     -> HTTP 500, status "error"
    """
    try:
        return await handle_query(request.query)
    except LLMError as error:
        log.warning("LLM gagal untuk query %r: %s", request.query, error)
        return error_response(503, "Layanan AI sedang tidak dapat merespons. Silakan coba lagi beberapa saat.")
    except Exception:
        log.exception("Error tidak terduga untuk query %r", request.query)
        return error_response(500, "Terjadi kesalahan internal pada server.")

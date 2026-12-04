"""
Unit test yang berjalan tanpa API key dan tanpa internet.
Menguji tool call, ekstraksi ticket_id, routing berbasis aturan, dan error handling API.

    pytest -q
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from google.genai import errors

from app import llm, main, router
from app.llm import LLMError
from app.tools import get_ticket_status


# --- tools.py -------------------------------------------------------------------

def test_ticket_found():
    result = get_ticket_status("TICKET-0005")
    assert result["found"] is True
    assert result["ticket_status"] == "Diproses"
    assert "employee_name" not in result  # data pribadi tidak dikembalikan


def test_ticket_not_found_does_not_crash():
    result = get_ticket_status("TICKET-0042")
    assert result["found"] is False
    assert "tidak ditemukan" in result["message"]


def test_ticket_exact_match_only():
    # TICKET-0001 tidak boleh ikut cocok dengan TICKET-0010..0015
    assert get_ticket_status("TICKET-0001")["subject"] == "Laptop tidak bisa menyala"


@pytest.mark.parametrize("bad", ["", None, "TICKET-12345", "0005", "TICKET-ABCD"])
def test_ticket_invalid_format(bad):
    result = get_ticket_status(bad)
    assert result["found"] is False
    assert "Format nomor tiket tidak valid" in result["message"]


# --- router.py: ekstraksi ticket_id ----------------------------------------------

@pytest.mark.parametrize("query, expected", [
    ("apa status tiket TICKET-0042 saya?", "TICKET-0042"),
    ("cek ticket-7 dong", "TICKET-0007"),
    ("status TICKET 12 gimana", "TICKET-0012"),
    ("tiket nomor 5 sudah selesai?", "TICKET-0005"),
    ("tiket #0003 progresnya?", "TICKET-0003"),
    ("cek TICKET-123456", "TICKET-123456"),
    ("tiket saya 3 hari lalu belum direspons", None),
    ("bagaimana cara membuat tiket laptop rusak?", None),
])
def test_extract_ticket_id(query, expected):
    assert router.extract_ticket_id(query) == expected


def test_ticket_id_routes_without_llm(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("LLM tidak boleh dipanggil bila nomor tiket sudah ada")
    monkeypatch.setattr(router, "generate", fail)
    assert asyncio.run(router.detect_intent("status TICKET-0001?")) == ("ticket_status", "rule")


# --- llm.py: retry untuk error sementara ----------------------------------------

def _server_error(code):
    return errors.APIError(code, {"error": {"code": code, "message": "simulasi", "status": "X"}})


def test_retry_recovers_from_transient_503(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise _server_error(503)
        return "ok"

    assert llm._call_with_retry(flaky, "uji") == "ok"
    assert len(calls) == 3


def test_retry_does_not_repeat_permanent_error(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []

    def bad_request():
        calls.append(1)
        raise _server_error(400)

    with pytest.raises(LLMError):
        llm._call_with_retry(bad_request, "uji")
    assert len(calls) == 1  # 400 tidak diulang


# --- main.py: error handling -------------------------------------------------------

client = TestClient(main.app)  # tanpa `with`: lifespan (build index) tidak dijalankan


def test_empty_query_returns_structured_422():
    response = client.post("/ask", json={"query": "   "})
    assert response.status_code == 422
    assert response.json()["status"] == "error"


def test_llm_failure_returns_structured_503(monkeypatch):
    async def broken(query):
        raise LLMError("simulasi kuota habis")
    monkeypatch.setattr(main, "handle_query", broken)
    response = client.post("/ask", json={"query": "berapa jatah cuti?"})
    assert response.status_code == 503
    assert response.json() == {
        "status": "error", "intent": "unknown",
        "data": {"message": "Layanan AI sedang tidak dapat merespons. Silakan coba lagi beberapa saat."},
    }

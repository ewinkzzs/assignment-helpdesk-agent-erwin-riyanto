"""
Router — menentukan apakah query user butuh RAG (informasi/kebijakan)
atau tool call (aksi spesifik, misal cek status tiket).

Pola ini mengikuti workflow router yang sudah dipelajari di Sesi 12.4:
  user input -> intent detection -> jika butuh data -> retrieval (RAG)
                                  -> jika butuh aksi -> tool call

Intent detection memakai dua lapis:
  1. Aturan (regex): query yang menyebut nomor tiket pasti 'ticket_status'.
     Cepat, gratis, dan tidak bisa salah tafsir.
  2. LLM (Gemini, output JSON ber-schema): untuk query tanpa nomor tiket,
     memilih 'faq', 'ticket_status', atau 'unknown' (di luar cakupan).
"""

import asyncio
import json
import re

from google.genai import types

from app.llm import generate
from app.rag import answer_from_knowledge_base
from app.tools import get_ticket_status

INTENTS = ["faq", "ticket_status", "unknown"]

# "TICKET-0042", "ticket 42", "ticket_0042", "TICKET#42"
TICKET_PATTERN = re.compile(r"\bticket[\s\-_#:]*0*(\d+)\b", re.IGNORECASE)
# "tiket 42", "tiket nomor 42", "tiket no. 0042", "tiket #42" — tapi bukan "tiket 3 hari lalu"
TIKET_PATTERN = re.compile(
    r"\btiket\s*(?:nomor|no\.?|#|:)?\s*#?0*(\d+)\b(?!\s*(?:hari|minggu|bulan|tahun|jam|menit))",
    re.IGNORECASE,
)

INTENT_SYSTEM = """Kamu adalah router untuk asisten helpdesk internal tim People & IT Operations.
Tentukan intent dari pesan karyawan, pilih tepat satu:

- faq: pertanyaan informasi, kebijakan, atau prosedur HR/IT secara umum. Termasuk cara
  membuat atau mengajukan tiket, cuti, password, VPN, perangkat, gaji, onboarding, jam kerja.
- ticket_status: karyawan ingin mengetahui status atau perkembangan tiket miliknya yang
  sudah ada, walaupun nomor tiketnya tidak disebutkan.
- unknown: di luar lingkup HR/IT perusahaan, obrolan umum, atau maksudnya tidak jelas.

Contoh:
"berapa jatah cuti saya?" -> faq
"gimana cara bikin tiket kalau laptop rusak?" -> faq
"tiket saya kemarin sudah diproses belum?" -> ticket_status
"siapa presiden pertama Indonesia?" -> unknown
"halo" -> unknown"""

INTENT_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={"intent": types.Schema(type=types.Type.STRING, enum=INTENTS)},
    required=["intent"],
)


def extract_ticket_id(query: str) -> str | None:
    """
    Ambil ticket_id dari teks query dan seragamkan ke format TICKET-XXXX.
    Nomor lebih dari 4 digit dikembalikan apa adanya supaya tool bisa
    menjelaskan bahwa formatnya tidak valid. Tanpa nomor -> None.
    """
    match = TICKET_PATTERN.search(query) or TIKET_PATTERN.search(query)
    if not match:
        return None
    digits = match.group(1)
    return f"TICKET-{int(digits):04d}" if len(digits) <= 4 else f"TICKET-{digits}"


async def detect_intent(query: str) -> tuple[str, str]:
    """
    Mengembalikan (intent, cara_deteksi). intent salah satu dari:
      - "faq"           -> pertanyaan informasi/kebijakan, arahkan ke RAG
      - "ticket_status" -> permintaan cek status tiket, arahkan ke tool call
      - "unknown"       -> di luar cakupan, tidak diproses
    """
    if extract_ticket_id(query):
        return "ticket_status", "rule"

    raw = await asyncio.to_thread(generate, f"Pesan karyawan: {query}",
                                  system=INTENT_SYSTEM, temperature=0.0, schema=INTENT_SCHEMA)
    try:
        intent = json.loads(raw).get("intent")
    except json.JSONDecodeError:
        intent = None
    return (intent if intent in INTENTS else "unknown"), "llm"


async def handle_query(query: str) -> dict:
    """
    Fungsi utama yang dipanggil oleh endpoint /ask.
    Menjalankan intent detection, lalu merutekan ke RAG atau tool call yang sesuai.
    """
    intent, routed_by = await detect_intent(query)

    if intent == "ticket_status":
        ticket_id = extract_ticket_id(query)
        if ticket_id is None:
            return {
                "status": "error",
                "intent": "ticket_status",
                "data": {
                    "routed_by": routed_by,
                    "found": False,
                    "ticket_id": None,
                    "message": "Sebutkan nomor tiket Anda dengan format TICKET-XXXX, contoh: "
                               "\"cek status TICKET-0005\".",
                },
            }
        return {
            "status": "success",
            "intent": "ticket_status",
            "data": {"routed_by": routed_by, **get_ticket_status(ticket_id)},
        }

    if intent == "faq":
        result = await answer_from_knowledge_base(query)
        return {"status": "success", "intent": "faq", "data": {"routed_by": routed_by, **result}}

    return {
        "status": "error",
        "intent": "unknown",
        "data": {
            "routed_by": routed_by,
            "message": "Maaf, saya hanya dapat membantu pertanyaan seputar kebijakan HR & IT "
                       "perusahaan serta pengecekan status tiket (format TICKET-XXXX).",
        },
    }

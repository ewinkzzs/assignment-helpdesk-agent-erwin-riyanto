"""
Modul Tools — fungsi-fungsi "aksi" yang dipanggil router ketika intent
BUKAN pertanyaan informasi/kebijakan, melainkan permintaan spesifik
yang butuh pengecekan data langsung (bukan retrieval semantik).

Pola ini mengikuti konsep Tool Integration di Sesi 12.3.
"""

import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

MOCK_TICKETS_PATH = Path(__file__).resolve().parent.parent / "data" / "mock_tickets.csv"
TICKET_ID_FORMAT = re.compile(r"^TICKET-\d{4}$")


@lru_cache(maxsize=1)
def _load_tickets() -> pd.DataFrame:
    """Muat data tiket sekali saja, diindeks per ticket_id."""
    df = pd.read_csv(MOCK_TICKETS_PATH, dtype=str)
    df["ticket_id"] = df["ticket_id"].str.strip().str.upper()
    return df.set_index("ticket_id")


def get_ticket_status(ticket_id: str | None) -> dict:
    """
    Mencari status tiket berdasarkan ticket_id pada data mock_tickets.csv.

    Pencocokan dilakukan persis (exact match), bukan "mengandung", supaya
    TICKET-0001 tidak ikut cocok dengan TICKET-0010. Hasil selalu berupa dict;
    tiket yang tidak ada atau format yang salah tidak pernah membuat aplikasi crash.
    Nama karyawan sengaja tidak dikembalikan karena endpoint belum punya autentikasi.
    """
    ticket_id = (ticket_id or "").strip().upper()

    if not TICKET_ID_FORMAT.match(ticket_id):
        return {
            "found": False,
            "ticket_id": ticket_id or None,
            "message": "Format nomor tiket tidak valid. Gunakan format TICKET-XXXX, contoh TICKET-0005.",
        }

    tickets = _load_tickets()
    if ticket_id not in tickets.index:
        return {
            "found": False,
            "ticket_id": ticket_id,
            "message": f"Tiket {ticket_id} tidak ditemukan. Periksa kembali nomor tiket Anda "
                       "atau hubungi IT Support.",
        }

    row = tickets.loc[ticket_id]
    return {
        "found": True,
        "ticket_id": ticket_id,
        "category": row["category"],
        "subject": row["subject"],
        "ticket_status": row["status"],
        "last_update": row["last_update"],
        "message": f"Tiket {ticket_id} ({row['subject']}) saat ini berstatus "
                   f"\"{row['status']}\", terakhir diperbarui {row['last_update']}.",
    }

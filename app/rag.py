"""
Modul RAG — mengubah knowledge base menjadi embedding, menyimpannya ke FAISS,
melakukan semantic search, lalu menghasilkan jawaban menggunakan LLM.

Alur ini serupa dengan yang sudah dibangun di Assignment 3 (Semantic Search &
LLM Application) dan Sesi 11 (Building a Simple RAG System) — di assignment ini,
alur tersebut dibungkus menjadi fungsi yang dipanggil oleh router.py.
"""

import asyncio
import hashlib
import os
from pathlib import Path

import faiss
import numpy as np
import pandas as pd

from app.llm import EMBEDDING_DIM, EMBEDDING_MODEL, embed, generate

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_BASE_PATH = ROOT / "data" / "it_helpdesk_knowledge_base.csv"
CACHE_DIR = ROOT / ".cache"

TOP_K = int(os.getenv("RAG_TOP_K", "3"))
# Batas cosine similarity minimum agar sebuah FAQ dianggap relevan.
# Nilai ini dikalibrasi dari pengujian (lihat README bagian "Kalibrasi ambang relevansi").
MIN_SCORE = float(os.getenv("RAG_MIN_SCORE", "0.71"))

# Index dibangun sekali saat startup aplikasi (lihat lifespan di main.py),
# bukan di setiap request.
_index: faiss.Index | None = None
_df: pd.DataFrame | None = None


def _normalize(vectors) -> np.ndarray:
    """L2-normalisasi supaya inner product FAISS = cosine similarity (rentang -1..1)."""
    array = np.asarray(vectors, dtype="float32")
    faiss.normalize_L2(array)
    return array


def _document_text(row: pd.Series) -> str:
    """Unit yang di-embed: kategori + pertanyaan + jawaban, agar konteksnya lengkap."""
    return f"Kategori: {row['category']}\nPertanyaan: {row['question']}\nJawaban: {row['answer']}"


def build_index() -> int:
    """
    Muat knowledge base, buat embedding seluruh FAQ dalam SATU panggilan API,
    lalu simpan ke FAISS IndexFlatIP. Embedding disimpan di .cache/ (kunci = isi CSV
    + model + dimensi) sehingga restart berikutnya tidak memanggil API lagi.
    Mengembalikan jumlah vektor di index.
    """
    global _index, _df

    df = pd.read_csv(KNOWLEDGE_BASE_PATH, dtype=str).fillna("")
    df["faq_id"] = "FAQ-" + df["faq_id"].str.strip().str.zfill(3)
    texts = df.apply(_document_text, axis=1).tolist()

    digest = hashlib.sha256(
        (KNOWLEDGE_BASE_PATH.read_bytes().hex() + EMBEDDING_MODEL + str(EMBEDDING_DIM)).encode()
    ).hexdigest()[:16]
    cache_file = CACHE_DIR / f"kb_embeddings_{digest}.npy"

    if cache_file.exists():
        vectors = np.load(cache_file)
    else:
        vectors = _normalize(embed(texts, task_type="RETRIEVAL_DOCUMENT"))
        CACHE_DIR.mkdir(exist_ok=True)
        np.save(cache_file, vectors)

    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    _index, _df = index, df
    return index.ntotal


def is_ready() -> bool:
    return _index is not None


def semantic_search(query: str, top_k: int = TOP_K) -> list[dict]:
    """Cari FAQ paling mirip dengan query. score = cosine similarity (makin besar makin relevan)."""
    if _index is None:
        raise RuntimeError("Index FAISS belum dibangun. Panggil build_index() saat startup.")
    query_vector = _normalize(embed([query], task_type="RETRIEVAL_QUERY"))
    scores, indices = _index.search(query_vector, top_k)
    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx < 0:
            continue
        row = _df.iloc[idx]
        results.append({
            "faq_id": row["faq_id"],
            "category": row["category"],
            "question": row["question"],
            "answer": row["answer"],
            "score": round(float(score), 4),
        })
    return results


def build_prompt(query: str, contexts: list[dict]) -> str:
    """Prompt dengan struktur Persona / Task / Context / Format."""
    context_block = "\n\n".join(
        f"[{c['faq_id']}] ({c['category']})\nPertanyaan: {c['question']}\nJawaban: {c['answer']}"
        for c in contexts
    )
    return f"""## Persona
Kamu adalah asisten helpdesk internal tim People & IT Operations yang ramah, ringkas, dan akurat.

## Task
Jawab pertanyaan karyawan HANYA berdasarkan potongan knowledge base pada bagian Context.
Jangan menambahkan kebijakan, angka, atau prosedur yang tidak tertulis di Context.

## Context
{context_block}

## Format
- Bahasa Indonesia, 1-3 kalimat, langsung ke inti jawaban.
- Akhiri dengan sumber dalam kurung siku, contoh: [FAQ-001].
- Jika Context tidak memuat jawabannya, katakan bahwa informasi tersebut belum tersedia
  di knowledge base dan sarankan karyawan membuat tiket ke IT Support atau menghubungi HR.

## Pertanyaan karyawan
{query}"""


async def answer_from_knowledge_base(query: str) -> dict:
    """
    Fungsi yang dipanggil router.py ketika intent = 'faq'.
    Menjalankan semantic search, menyusun prompt dengan context hasil retrieval,
    lalu memanggil LLM untuk menghasilkan jawaban.

    Bila tidak ada FAQ yang melewati MIN_SCORE, LLM tidak dipanggil sama sekali:
    sistem langsung menyatakan informasinya belum tersedia (mencegah jawaban karangan).
    """
    results = await asyncio.to_thread(semantic_search, query)
    relevant = [r for r in results if r["score"] >= MIN_SCORE]
    sources = [{k: r[k] for k in ("faq_id", "category", "question", "score")} for r in results]

    if not relevant:
        return {
            "grounded": False,
            "answer": "Maaf, informasi tersebut belum tersedia di knowledge base Helpdesk. "
                      "Silakan buat tiket ke IT Support atau hubungi tim HR untuk bantuan lebih lanjut.",
            "sources": sources,
        }

    answer = await asyncio.to_thread(generate, build_prompt(query, relevant), temperature=0.2)
    return {"grounded": True, "answer": answer, "sources": sources}

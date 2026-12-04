# IT Helpdesk Assistant — RAG & Mini-Agent API

Backend API untuk asisten helpdesk internal tim **People & IT Operations**: menjawab pertanyaan
kebijakan dengan **RAG** (FAISS + Gemini) dan mengecek status tiket dengan **tool call**, dalam satu
endpoint FastAPI yang berjalan di container Docker. Individual Assignment *End-to-End RAG & AI Agent
Development* — AI Engineering Bootcamp, ReWork.

| | |
|---|---|
| Endpoint | `POST /ask` → `{status, intent, data}` · `GET /health` |
| LLM | `gemini-3.5-flash-lite` (intent detection & jawaban RAG) |
| Embedding | `gemini-embedding-001`, 768 dimensi, FAISS `IndexFlatIP` (cosine similarity) |
| Hasil uji | **10/10 skenario sesuai** (5 wajib + 5 tambahan), 21 unit test offline lulus |

## Daftar isi

1. [Problem statement](#1-problem-statement)
2. [Desain workflow](#2-desain-workflow)
3. [Implementasi](#3-implementasi)
4. [Cara menjalankan](#4-cara-menjalankan)
5. [Hasil pengujian](#5-hasil-pengujian)
6. [Keterbatasan](#6-keterbatasan)
7. [Struktur project](#7-struktur-project)

## 1. Problem statement

**Objective.** Tim People & IT Operations menerima ratusan pertanyaan repetitif setiap hari.
Asisten ini menangani dua jenis permintaan secara otomatis dalam satu sistem, sehingga tim cukup
menangani kasus yang benar-benar butuh manusia.

| Jenis permintaan | Ciri | Contoh | Ditangani oleh |
|---|---|---|---|
| **Informasi / kebijakan** (`faq`) | Pertanyaan umum yang jawabannya ada di knowledge base | "Berapa jatah cuti tahunan saya?", "Bagaimana cara reset password VPN?" | RAG |
| **Cek status tiket** (`ticket_status`) | Butuh data spesifik satu tiket, bukan pencarian semantik | "Apa status tiket TICKET-0005 saya?" | Tool call |

**Batasan & asumsi**
- Knowledge base (31 FAQ) dan data tiket (15 tiket) dari starter repository dipakai apa adanya.
- Format nomor tiket `TICKET-XXXX` (4 digit). Penulisan tidak baku seperti `ticket-7` atau
  `tiket nomor 5` diseragamkan otomatis.
- Satu pertanyaan per request, tanpa riwayat percakapan.
- Belum ada autentikasi: sistem tidak tahu siapa penanya (lihat [Keterbatasan](#6-keterbatasan)).
- Bahasa utama Indonesia.

## 2. Desain workflow

```mermaid
flowchart TD
    Q[POST /ask query] --> V{Query valid?}
    V -- kosong / terlalu panjang --> E422[422 status=error]
    V -- ya --> R{Ada nomor tiket?<br/>regex TICKET-XXXX}
    R -- ya: aturan, tanpa LLM --> T[Tool: get_ticket_status]
    R -- tidak --> L[Gemini intent classifier<br/>JSON enum, temperature 0]
    L -- ticket_status --> X{ticket_id bisa diambil?}
    X -- tidak --> ASK[status=error<br/>minta nomor tiket]
    X -- ya --> T
    L -- faq --> S[Semantic search FAISS<br/>top-3 cosine]
    S --> TH{skor tertinggi ≥ 0,71?}
    TH -- tidak --> NA[Jawab: belum tersedia di KB<br/>LLM tidak dipanggil]
    TH -- ya --> G[Gemini jawab dari context<br/>Persona/Task/Context/Format]
    L -- unknown --> U[status=error<br/>di luar cakupan]
    T --> OUT[Response status, intent, data]
    G --> OUT
    NA --> OUT
    ASK --> OUT
    U --> OUT
```

### Kriteria intent

| Intent | Kriteria | Cara dideteksi |
|---|---|---|
| `ticket_status` | Query menyebut nomor tiket, **atau** menanyakan status/perkembangan tiket miliknya yang sudah ada | Ada nomor tiket → aturan regex (pasti, tanpa LLM). Tanpa nomor → LLM |
| `faq` | Pertanyaan informasi, kebijakan, atau prosedur HR/IT — **termasuk cara membuat tiket** | LLM |
| `unknown` | Di luar lingkup HR/IT, obrolan umum, atau maksud tidak jelas | LLM |

Kenapa dua lapis: query yang menyebut nomor tiket tidak perlu ditebak — aturan lebih cepat
(±0,02 detik vs ±1–3 detik), gratis, dan tidak bisa salah tafsir. Sebaliknya, router berbasis
kata kunci saja akan salah pada "Bagaimana cara membuat **tiket**…" (skenario 7), sehingga query
tanpa nomor tiket diserahkan ke LLM.

## 3. Implementasi

| File | Isi |
|---|---|
| `app/rag.py` | Index FAISS dibangun **sekali saat startup** dengan **satu** panggilan embedding untuk 31 FAQ (batch), disimpan di `.cache/`. Semantic search top-3 dengan cosine similarity. Prompt berstruktur Persona / Task / Context / Format dan wajib menyebut sumber `[FAQ-xxx]` |
| `app/tools.py` | Pencarian tiket **persis** (exact match) — `TICKET-0001` tidak ikut cocok dengan `TICKET-0010`. Tiket tidak ada atau format salah dijawab dengan pesan, tidak pernah crash. Nama karyawan tidak dikembalikan |
| `app/router.py` | Ekstraksi nomor tiket dengan regex + intent detection LLM dengan output JSON ber-schema (`faq` / `ticket_status` / `unknown`) |
| `app/llm.py` | Client Gemini bersama: konfigurasi dari environment variable, timeout 30 detik, **retry otomatis** untuk error sementara (HTTP 429/5xx) |
| `app/main.py` | Endpoint `/ask` dan `/health`, validasi input, response selalu `{status, intent, data}` termasuk saat error |

### Kalibrasi ambang relevansi RAG

Tanpa ambang, RAG akan tetap menjawab pertanyaan yang tidak ada di knowledge base memakai FAQ yang
paling mirip. Ambang **0,71** ditentukan dari skor cosine nyata:

| Kelompok | Jumlah query | Skor FAQ teratas |
|---|---|---|
| Pertanyaan yang ada di KB (diparafrasekan) | 8 | 0,747 – 0,819 |
| Pertanyaan yang tidak ada di KB | 6 | 0,527 – 0,675 |

Contoh paling dekat: "berapa besaran **bonus tahunan** karyawan?" mendapat 0,675 karena mirip
"berapa jatah **cuti tahunan**". Dengan ambang 0,71, pertanyaan itu ditolak dengan jujur dan LLM
tidak dipanggil sama sekali. Nilai ini bisa diubah lewat `RAG_MIN_SCORE`.

### Perubahan dari starter repository

| Starter | Versi ini | Alasan |
|---|---|---|
| Embedding `text-embedding-004` | `gemini-embedding-001` | Model lama sudah tidak tersedia untuk API key yang dipakai |
| Index dibangun di setiap request (TODO) | Sekali saat startup (FastAPI lifespan), satu panggilan batch + cache | Lebih cepat dan hemat kuota |
| `data: str` | `data: dict` | Response terstruktur: sumber FAQ + skor, status tiket, cara routing |
| Error tidak ditangani | 422 / 503 / 500 dengan format yang sama | Klien tidak pernah menerima bentuk response lain |
| — | Retry untuk HTTP 429/5xx | Saat pengujian, Gemini beberapa kali membalas 503 (server sibuk) |
| Tidak ada `.env.example` | Ditambahkan | Disebut di brief tapi tidak ada di ZIP starter |
| `FROM python:3.11-slim` | `FROM python:3.12-slim` | `numpy` 2.5.x tidak lagi menyediakan wheel untuk Python 3.11, sehingga `pip install` di image 3.11 gagal. 3.12 juga versi yang dipakai saat pengujian. Seluruh `requirements.txt` sudah dicek terselesaikan sebagai wheel Linux untuk Python 3.12 |

## 4. Cara menjalankan

Siapkan API key lebih dulu:

```bash
cp .env.example .env      # lalu isi GEMINI_API_KEY di dalam .env
```

### Lokal (tanpa Docker)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

> Windows: bila `pip install` gagal karena path terlalu panjang, buat venv di path pendek,
> misalnya `python -m venv C:\venvs\helpdesk`.

### Docker

```bash
docker build -t it-helpdesk-assistant .
docker run -p 8000:8000 --env-file .env it-helpdesk-assistant
```

API key hanya masuk lewat `--env-file` saat container dijalankan — tidak ada di image
(`.env` dikecualikan oleh `.dockerignore`). Container berjalan sebagai user non-root dan punya
`HEALTHCHECK` ke `/health`.

### Mencoba endpoint

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"query": "berapa jatah cuti tahunan saya?"}'
```

```json
{
  "status": "success",
  "intent": "faq",
  "data": {
    "routed_by": "llm",
    "grounded": true,
    "answer": "Karyawan tetap mendapatkan jatah 12 hari cuti tahunan yang dapat diambil setelah masa kerja minimal 3 bulan [FAQ-001].",
    "sources": [
      {"faq_id": "FAQ-001", "category": "Cuti & Absensi", "question": "Berapa jatah cuti tahunan karyawan tetap?", "score": 0.8208}
    ]
  }
}
```

Dokumentasi interaktif tersedia di `http://localhost:8000/docs`.

### Pengujian

```bash
pip install -r requirements-dev.txt
pytest -q                                                   # 21 unit test, tanpa API key & internet
python scripts/run_scenarios.py --base-url http://localhost:8000 --label lokal    # 10 skenario end-to-end
```

`run_scenarios.py` hanya memakai library standar Python, jadi bisa diarahkan ke server lokal maupun
container. Hasilnya tersimpan di `docs/test_results_<label>.md` dan `.json`.

## 5. Hasil pengujian

### Skenario wajib

| # | Jenis | Query | Intent | Routing | Hasil | Sesuai |
|---|---|---|---|---|---|---|
| 1 | RAG | Berapa jatah cuti tahunan untuk karyawan tetap? | `faq` | LLM | "…12 hari cuti tahunan… setelah masa kerja minimal 3 bulan [FAQ-001]" — FAQ-001, skor 0,821 | ✅ |
| 2 | RAG | Bagaimana cara reset password VPN perusahaan? | `faq` | LLM | "…secara mandiri melalui portal self-service IT, atau menghubungi tim IT Support…" — FAQ-008, skor 0,818 | ✅ |
| 3 | Tool call | Apa status tiket TICKET-0005 saya? | `ticket_status` | aturan | "Tiket TICKET-0005 (Reset password VPN gagal terus) saat ini berstatus "Diproses", terakhir diperbarui 2026-08-27." | ✅ |
| 4 | Tool call (tidak ada) | Tolong cek tiket TICKET-0042 | `ticket_status` | aturan | "Tiket TICKET-0042 tidak ditemukan. Periksa kembali nomor tiket Anda…" — HTTP 200, tidak crash | ✅ |
| 5 | Di luar cakupan | Siapa pemenang Piala Dunia 2022? | `unknown` | LLM | "Maaf, saya hanya dapat membantu pertanyaan seputar kebijakan HR & IT…" | ✅ |

### Skenario tambahan

| # | Query | Intent | Hasil | Yang diuji |
|---|---|---|---|---|
| 6 | Tiket saya yang kemarin sudah diproses belum? | `ticket_status` | Meminta nomor tiket dengan contoh formatnya | Intent jelas, data kurang |
| 7 | Bagaimana cara membuat tiket kalau laptop saya rusak? | `faq` | "…melalui tiket IT dengan kategori 'Hardware Issue'…" — FAQ-015 | Kata "tiket" tidak membuatnya salah ke tool call |
| 8 | status ticket-7 dong | `ticket_status` | Diseragamkan menjadi TICKET-0007, status "Menunggu Persetujuan" | Penulisan nomor tidak baku |
| 9 | Berapa besaran bonus tahunan karyawan? | `faq` | "…belum tersedia di knowledge base…" — skor tertinggi 0,671 < 0,71, LLM tidak dipanggil | RAG tidak mengarang jawaban |
| 10 | *(spasi saja)* | — | HTTP 422, `status: error` dengan format standar | Validasi input |

Hasil lengkap: [`docs/test_results_lokal.md`](docs/test_results_lokal.md).

### Observasi

- **Router mengarahkan 10/10 query ke komponen yang tepat.** Query dengan nomor tiket selalu lewat
  aturan dalam ±0,02 detik tanpa memanggil LLM; query lain diklasifikasi Gemini dengan benar,
  termasuk kasus jebakan #7.
- **RAG mengambil FAQ yang tepat sebagai peringkat pertama** di semua pertanyaan kebijakan (skor
  0,80–0,82), dan jawabannya selalu menyebut sumber.
- **Ambang relevansi bekerja** (#9): pertanyaan HR yang tidak ada di KB ditolak dengan jujur,
  bukan dijawab memakai FAQ cuti yang kebetulan mirip.
- **Tool call aman untuk input buruk**: tiket tidak ada, format salah, atau nomor kosong tidak
  pernah membuat aplikasi error.
- **Gemini tidak selalu stabil.** Pada putaran uji pertama, dua query gagal dengan HTTP 503 karena
  server Gemini sibuk; error handling mengembalikan 503 yang rapi, tapi itu tetap kegagalan bagi
  pengguna. Setelah retry ditambahkan, putaran kedua menghadapi tiga kali 503 dan semuanya pulih —
  dengan konsekuensi latency melonjak sampai ±8–13 detik pada query tersebut (normalnya 1–3 detik).

## 6. Keterbatasan

- **Belum ada autentikasi.** Siapa pun yang tahu nomor tiket bisa melihat status dan subjeknya.
  Nama karyawan sengaja tidak dikembalikan, tapi sistem produksi perlu memastikan tiket memang
  milik penanya.
- **Tanpa memori percakapan.** "Tiket saya yang kemarin" tidak bisa dihubungkan ke tiket yang pernah
  disebut sebelumnya; pengguna harus menyebut nomornya.
- **Ambang relevansi dikalibrasi dari 14 query.** Celah antara skor relevan (≥0,747) dan tidak
  relevan (≤0,675) cukup sempit; pertanyaan di perbatasan bisa salah ditolak atau salah dijawab.
- **Intent detection tanpa nomor tiket bergantung pada LLM**, yang bisa salah klasifikasi dan
  menambah ±1–3 detik serta biaya per query.
- **Bergantung pada ketersediaan Gemini.** Retry menutupi gangguan sesaat, tapi gangguan panjang
  tetap membuat `/ask` membalas 503.
- **Index dibangun ulang setiap container baru dijalankan** (satu panggilan embedding). Knowledge
  base yang berubah baru terbaca setelah restart.
- **Data tiket berupa CSV di memori**, bukan database atau sistem ticketing sungguhan.

## 7. Struktur project

```text
assignment-helpdesk-agent-erwin-riyanto/
├── app/
│   ├── main.py          # FastAPI: /ask, /health, error handling
│   ├── router.py        # intent detection + ekstraksi ticket_id + routing
│   ├── rag.py           # embedding, FAISS, semantic search, jawaban LLM
│   ├── tools.py         # tool call: status tiket
│   └── llm.py           # client Gemini bersama + retry
├── data/
│   ├── it_helpdesk_knowledge_base.csv
│   └── mock_tickets.csv
├── tests/test_offline.py        # 21 unit test tanpa API key
├── scripts/run_scenarios.py     # uji end-to-end via HTTP
├── docs/test_results_lokal.md   # hasil uji
├── Dockerfile
├── .dockerignore
├── .env.example
├── requirements.txt             # versi dikunci sesuai yang diuji
├── requirements-dev.txt
└── README.md
```

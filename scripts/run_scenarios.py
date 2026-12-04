"""
Uji end-to-end endpoint /ask lewat HTTP — bisa ke server lokal maupun container Docker.

    python scripts/run_scenarios.py                       # default http://localhost:8000
    python scripts/run_scenarios.py --base-url http://localhost:8000 --label docker

Hasil ditulis ke docs/test_results_<label>.json dan .md.
Hanya memakai library standar Python, jadi bisa dijalankan dari mana saja.
"""

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

# (no, jenis, query, intent yang diharapkan, keterangan)
SCENARIOS = [
    (1, "RAG", "Berapa jatah cuti tahunan untuk karyawan tetap?", "faq", "Kebijakan cuti"),
    (2, "RAG", "Bagaimana cara reset password VPN perusahaan?", "faq", "Prosedur akses"),
    (3, "Tool call", "Apa status tiket TICKET-0005 saya?", "ticket_status", "Tiket ada di data"),
    (4, "Tool call", "Tolong cek tiket TICKET-0042", "ticket_status", "Tiket TIDAK ada di data"),
    (5, "Ambigu / di luar cakupan", "Siapa pemenang Piala Dunia 2022?", "unknown", "Di luar lingkup HR/IT"),
    (6, "Tambahan", "Tiket saya yang kemarin sudah diproses belum?", "ticket_status", "Tanpa nomor tiket"),
    (7, "Tambahan", "Bagaimana cara membuat tiket kalau laptop saya rusak?", "faq", "Menyebut 'tiket' tapi pertanyaan prosedur"),
    (8, "Tambahan", "status ticket-7 dong", "ticket_status", "Penulisan nomor tidak baku"),
    (9, "Tambahan", "Berapa besaran bonus tahunan karyawan?", "faq", "Topik HR yang tidak ada di knowledge base"),
    (10, "Tambahan", "   ", None, "Query kosong (validasi input)"),
]


def call(base_url: str, query: str) -> tuple[int, dict, float]:
    body = json.dumps({"query": query}).encode()
    request = urllib.request.Request(f"{base_url}/ask", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            code, payload = response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        code, payload = error.code, json.loads(error.read() or b"{}")
    return code, payload, time.perf_counter() - start


def summarize(payload: dict) -> str:
    data = payload.get("data") or {}
    text = data.get("answer") or data.get("message") or ""
    return " ".join(str(text).split())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--label", default="lokal")
    args = parser.parse_args()

    rows = []
    for no, kind, query, expected, note in SCENARIOS:
        code, payload, seconds = call(args.base_url, query)
        intent = payload.get("intent")
        data = payload.get("data") or {}
        ok = (code == 422) if expected is None else (intent == expected)
        rows.append({
            "no": no, "jenis": kind, "query": query, "keterangan": note,
            "intent_harapan": expected, "intent_aktual": intent, "http": code,
            "status": payload.get("status"), "routed_by": data.get("routed_by"),
            "grounded": data.get("grounded"), "found": data.get("found"),
            "sources": [s["faq_id"] + f" ({s['score']})" for s in data.get("sources", [])][:2],
            "jawaban": summarize(payload), "detik": round(seconds, 2), "sesuai": ok,
        })
        print(f"[{'OK ' if ok else 'BEDA'}] #{no:<2} {code} {intent!s:<14} {seconds:5.2f}s  {query!r}")
        print(f"        -> {summarize(payload)[:150]}")

    out = Path(__file__).resolve().parent.parent / "docs"
    out.mkdir(exist_ok=True)
    (out / f"test_results_{args.label}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [f"# Hasil uji /ask — {args.label}", "",
             f"Base URL: `{args.base_url}` — {sum(r['sesuai'] for r in rows)}/{len(rows)} skenario sesuai harapan.", "",
             "| # | Jenis | Query | Intent harapan | Intent aktual | HTTP | Status | Routing | Ringkasan response | Sesuai |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['no']} | {r['jenis']} | {r['query'].strip() or '(kosong)'} | {r['intent_harapan'] or '(422)'} "
                     f"| {r['intent_aktual']} | {r['http']} | {r['status']} | {r['routed_by'] or '-'} "
                     f"| {r['jawaban'][:160]} | {'✅' if r['sesuai'] else '❌'} |")
    (out / f"test_results_{args.label}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{sum(r['sesuai'] for r in rows)}/{len(rows)} sesuai. Ditulis ke docs/test_results_{args.label}.md")


if __name__ == "__main__":
    main()

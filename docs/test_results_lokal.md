# Hasil uji /ask — lokal

Base URL: `http://127.0.0.1:8000` — 10/10 skenario sesuai harapan.

| # | Jenis | Query | Intent harapan | Intent aktual | HTTP | Status | Routing | Ringkasan response | Sesuai |
|---|---|---|---|---|---|---|---|---|---|
| 1 | RAG | Berapa jatah cuti tahunan untuk karyawan tetap? | faq | faq | 200 | success | llm | Karyawan tetap mendapatkan jatah 12 hari cuti tahunan yang dapat diambil setelah masa kerja minimal 3 bulan [FAQ-001]. | ✅ |
| 2 | RAG | Bagaimana cara reset password VPN perusahaan? | faq | faq | 200 | success | llm | Reset password VPN perusahaan dapat dilakukan secara mandiri melalui portal self-service IT, atau dengan menghubungi tim IT Support jika akun terkunci [FAQ-008] | ✅ |
| 3 | Tool call | Apa status tiket TICKET-0005 saya? | ticket_status | ticket_status | 200 | success | rule | Tiket TICKET-0005 (Reset password VPN gagal terus) saat ini berstatus "Diproses", terakhir diperbarui 2026-08-27. | ✅ |
| 4 | Tool call | Tolong cek tiket TICKET-0042 | ticket_status | ticket_status | 200 | success | rule | Tiket TICKET-0042 tidak ditemukan. Periksa kembali nomor tiket Anda atau hubungi IT Support. | ✅ |
| 5 | Ambigu / di luar cakupan | Siapa pemenang Piala Dunia 2022? | unknown | unknown | 200 | error | llm | Maaf, saya hanya dapat membantu pertanyaan seputar kebijakan HR & IT perusahaan serta pengecekan status tiket (format TICKET-XXXX). | ✅ |
| 6 | Tambahan | Tiket saya yang kemarin sudah diproses belum? | ticket_status | ticket_status | 200 | error | llm | Sebutkan nomor tiket Anda dengan format TICKET-XXXX, contoh: "cek status TICKET-0005". | ✅ |
| 7 | Tambahan | Bagaimana cara membuat tiket kalau laptop saya rusak? | faq | faq | 200 | success | llm | Laporkan kerusakan laptop melalui tiket IT dengan memilih kategori 'Hardware Issue' dan sertakan deskripsi masalah agar tim dapat memberikan unit pengganti seme | ✅ |
| 8 | Tambahan | status ticket-7 dong | ticket_status | ticket_status | 200 | success | rule | Tiket TICKET-0007 (Permintaan monitor eksternal) saat ini berstatus "Menunggu Persetujuan", terakhir diperbarui 2026-08-24. | ✅ |
| 9 | Tambahan | Berapa besaran bonus tahunan karyawan? | faq | faq | 200 | success | llm | Maaf, informasi tersebut belum tersedia di knowledge base Helpdesk. Silakan buat tiket ke IT Support atau hubungi tim HR untuk bantuan lebih lanjut. | ✅ |
| 10 | Tambahan | (kosong) | (422) | unknown | 422 | error | - | Request tidak valid: Value error, query tidak boleh kosong | ✅ |

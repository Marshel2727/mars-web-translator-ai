# Aturan Workspace — Mars Web Translator AI

## Wajib Setelah Setiap Perubahan Kode / Dokumen

Setelah menyelesaikan perubahan file di repositori ini:

1. **Jangan menjalankan `git commit` atau `git push` secara otomatis** kecuali pengguna memintanya secara eksplisit.
2. **Selalu sertakan perintah push ke GitHub** yang siap disalin (*copy-paste*) di akhir respons, menggunakan sintaks **Windows PowerShell** (pakai `;`, bukan `&&`).
3. **Sebutkan hanya file yang benar-benar diubah** pada `git add` — jangan gunakan `git add .` atau `git add -A` agar file sensitif (mis. `.env`) atau perubahan lain yang tidak terkait tidak ikut ter-commit.
4. **Sertakan pesan commit yang jelas** mengikuti format *conventional commit* (`feat:`, `fix:`, `perf:`, `docs:`, `refactor:`, `test:`, `chore:`).
5. Gunakan branch aktif saat ini (cek dengan `git branch --show-current` bila ragu; hindari force-push).

### Format Standar yang Diberikan ke Pengguna

```powershell
git status; git add <file-1> <file-2>; git commit -m "<tipe>(<scope>): <ringkasan perubahan>"; git push origin <nama-branch>
```

Jika repositori sedang memiliki banyak file hasil perubahan dalam satu sesi, kelompokkan daftar file per folder (`extension/`, `server/`) agar mudah diperiksa sebelum push.

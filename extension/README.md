# Mars Web Translator AI (Extension)

Ekstensi browser Manifest V3 berbasis **WXT + React + TypeScript + Tailwind CSS v4** untuk menerjemahkan halaman dokumentasi web dan subtitle video menggunakan backend FastAPI + Ollama lokal.

## Perintah Pengembangan

Jalankan perintah berikut dari dalam direktori `extension/`:

```powershell
# Instal dependensi
npm install

# Mode development dengan HMR & auto-reload browser
npm run dev

# Typecheck TypeScript
npm run compile

# Jalankan unit tests (Vitest)
npm test

# Build produksi untuk Chrome MV3 (output: .output/chrome-mv3)
npm run build

# Paketkan hasil build menjadi .zip siap distribusi
npm run zip
```

## Memuat Ekstensi di Chrome

1. Jalankan `npm run build`.
2. Buka `chrome://extensions` dan aktifkan **Developer mode**.
3. Klik **Load unpacked**, lalu pilih folder `extension/.output/chrome-mv3`.

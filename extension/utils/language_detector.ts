import type { LanguageDetectionResult } from './types';

const INDONESIAN_WORDS = new Set([
  'ada',
  'adalah',
  'agar',
  'akan',
  'aktifkan',
  'akun',
  'anda',
  'apa',
  'atau',
  'aturan',
  'baca',
  'bagaimana',
  'bagian',
  'bagi',
  'bagikan',
  'bahasa',
  'balasan',
  'bantuan',
  'baru',
  'batal',
  'belum',
  'beranda',
  'berhasil',
  'berikut',
  'berikutnya',
  'berkas',
  'bisa',
  'buat',
  'buka',
  'bukan',
  'cara',
  'cari',
  'catatan',
  'contoh',
  'daftar',
  'dalam',
  'dan',
  'dapat',
  'dari',
  'data',
  'datang',
  'dengan',
  'di',
  'dokumen',
  'fitur',
  'fungsi',
  'gagal',
  'halaman',
  'hanya',
  'hapus',
  'harus',
  'hasil',
  'ingin',
  'ini',
  'itu',
  'jalankan',
  'jika',
  'juga',
  'kami',
  'karena',
  'kasih',
  'ke',
  'keluar',
  'kembali',
  'kesalahan',
  'kirim',
  'kita',
  'komentar',
  'konfigurasi',
  'kontak',
  'lainnya',
  'lama',
  'langkah',
  'lanjutkan',
  'layanan',
  'lebih',
  'lihat',
  'masuk',
  'melakukan',
  'melalui',
  'membuat',
  'menampilkan',
  'mengatur',
  'menggunakan',
  'menghapus',
  'menuju',
  'menyimpan',
  'mereka',
  'mulai',
  'namun',
  'nilai',
  'nonaktifkan',
  'pada',
  'pastikan',
  'pencarian',
  'pengaturan',
  'pengguna',
  'perangkat',
  'perintah',
  'peringatan',
  'perlu',
  'perubahan',
  'pilihan',
  'pilih',
  'proses',
  'proyek',
  'salin',
  'saya',
  'sebagai',
  'sebelumnya',
  'sedang',
  'sehingga',
  'selamat',
  'selengkapnya',
  'selesai',
  'sembunyikan',
  'semua',
  'server',
  'setuju',
  'simpan',
  'sistem',
  'sudah',
  'tampilkan',
  'tautan',
  'telah',
  'tempel',
  'tentang',
  'tentukan',
  'terima',
  'terjemahan',
  'terjemahkan',
  'tersebut',
  'tersedia',
  'tetapi',
  'tidak',
  'tolak',
  'tombol',
  'tutup',
  'ubah',
  'unduh',
  'unggah',
  'untuk',
  'yang',
]);

const ENGLISH_WORDS = new Set([
  'about',
  'all',
  'also',
  'an',
  'and',
  'any',
  'are',
  'as',
  'at',
  'be',
  'before',
  'between',
  'both',
  'but',
  'by',
  'can',
  'each',
  'for',
  'from',
  'has',
  'have',
  'how',
  'if',
  'in',
  'into',
  'is',
  'it',
  'its',
  'may',
  'more',
  'must',
  'not',
  'of',
  'on',
  'only',
  'or',
  'other',
  'should',
  'some',
  'such',
  'than',
  'that',
  'the',
  'their',
  'then',
  'these',
  'this',
  'through',
  'to',
  'use',
  'using',
  'when',
  'where',
  'which',
  'while',
  'will',
  'with',
  'without',
  'would',
  'you',
  'your',
]);

const INDONESIAN_LANG_PREFIXES = ['id', 'id-id'];

export function normalizeWords(text: string): string[] {
  return String(text || '')
    .replace(/https?:\/\/\S+/gi, ' ')
    .replace(/`[^`]+`/g, ' ')
    .replace(/\{\{CODE_\d+\}\}/gi, ' ')
    .toLowerCase()
    .replace(/[^a-z\s-]/g, ' ')
    .split(/\s+/)
    .filter((word) => word.length >= 2);
}

export function isIndonesianPage(): boolean {
  if (typeof document === 'undefined') return false;
  const lang = document.documentElement?.lang?.trim().toLowerCase();

  if (!lang) return false;

  return INDONESIAN_LANG_PREFIXES.some((prefix) => lang === prefix || lang.startsWith(`${prefix}-`));
}

export function detectLanguage(text: string): LanguageDetectionResult {
  const words = normalizeWords(text);

  if (words.length < 3) {
    return {
      language: 'unknown',
      confidence: 0,
    };
  }

  const indonesianHits = words.filter((word) => INDONESIAN_WORDS.has(word)).length;
  const englishHits = words.filter((word) => ENGLISH_WORDS.has(word)).length;
  const indonesianScore = indonesianHits / words.length;
  const englishScore = englishHits / words.length;

  if (words.length === 3) {
    if (indonesianHits >= 2 && englishHits === 0) {
      return {
        language: 'id',
        confidence: indonesianScore,
      };
    }

    return {
      language: 'unknown',
      confidence: 0,
    };
  }

  if (indonesianHits >= 2 && indonesianScore >= 0.18 && indonesianScore > englishScore) {
    return {
      language: 'id',
      confidence: indonesianScore,
    };
  }

  if (englishHits >= 2 && englishScore >= 0.16 && englishScore > indonesianScore * 1.2) {
    return {
      language: 'en',
      confidence: englishScore,
    };
  }

  return {
    language: 'unknown',
    confidence: Math.max(indonesianScore, englishScore),
  };
}

export function shouldSkipTranslation(text: string): boolean {
  return detectLanguage(text).language === 'id';
}

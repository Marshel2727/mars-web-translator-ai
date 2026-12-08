import type { LanguageDetectionResult } from './types';

const INDONESIAN_WORDS = new Set([
  'ada',
  'adalah',
  'agar',
  'akan',
  'anda',
  'apa',
  'atau',
  'aturan',
  'bagaimana',
  'bagian',
  'bagi',
  'bahasa',
  'berikut',
  'berkas',
  'bisa',
  'cara',
  'contoh',
  'daftar',
  'dalam',
  'dan',
  'dari',
  'data',
  'dengan',
  'di',
  'fungsi',
  'halaman',
  'hasil',
  'ini',
  'itu',
  'jalankan',
  'jika',
  'juga',
  'karena',
  'ke',
  'kembali',
  'kesalahan',
  'konfigurasi',
  'langkah',
  'lebih',
  'melakukan',
  'melalui',
  'membuat',
  'menampilkan',
  'mengatur',
  'menggunakan',
  'menghapus',
  'menyimpan',
  'nilai',
  'pada',
  'pastikan',
  'pengguna',
  'perintah',
  'pilihan',
  'proses',
  'sebagai',
  'sistem',
  'sudah',
  'tersebut',
  'tersedia',
  'tidak',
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

  if (words.length < 4) {
    return {
      language: 'unknown',
      confidence: 0,
    };
  }

  const indonesianHits = words.filter((word) => INDONESIAN_WORDS.has(word)).length;
  const englishHits = words.filter((word) => ENGLISH_WORDS.has(word)).length;
  const indonesianScore = indonesianHits / words.length;
  const englishScore = englishHits / words.length;

  if (indonesianHits >= 2 && indonesianScore >= 0.18 && indonesianScore > englishScore * 1.35) {
    return {
      language: 'id',
      confidence: indonesianScore,
    };
  }

  if (englishHits >= 2 && englishScore >= 0.16 && englishScore > indonesianScore) {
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

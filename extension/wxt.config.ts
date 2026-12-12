import { defineConfig } from 'wxt';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  modules: ['@wxt-dev/module-react'],
  vite: () => ({
    plugins: [tailwindcss()],
  }),
  manifest: {
    name: 'Mars Web Translator AI',
    version: '1.2.0',
    description: 'Translate dokumentasi web menggunakan FastAPI dan Ollama lokal.',
    permissions: ['activeTab', 'scripting', 'storage', 'contextMenus', 'nativeMessaging'],
    host_permissions: [
      'http://127.0.0.1:8000/*',
      'http://localhost:8000/*',
      '<all_urls>',
    ],
    web_accessible_resources: [
      {
        resources: ['interceptor.js'],
        matches: ['<all_urls>'],
      },
    ],
  },
});
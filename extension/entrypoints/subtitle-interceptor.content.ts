import { defineContentScript } from 'wxt/utils/define-content-script';
import { installSubtitleInterceptor } from '~/lib/content/subtitle/interceptor_core';

export default defineContentScript({
  matches: ['<all_urls>'],
  runAt: 'document_start',
  world: 'MAIN',
  main() {
    installSubtitleInterceptor();
  },
});

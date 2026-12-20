import { defineUnlistedScript } from 'wxt/utils/define-unlisted-script';
import { installSubtitleInterceptor } from '~/lib/content/subtitle/interceptor_core';

export default defineUnlistedScript(() => {
  installSubtitleInterceptor();
});

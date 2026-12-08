import { registerBackgroundListeners } from '~/lib/background/worker_logic';

export default defineBackground(() => {
  registerBackgroundListeners();
});

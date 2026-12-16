/**
 * Mars Web Translator AI — Browser DevTools DOM & Protection Probe (Blok C)
 *
 * Cara pakai di Brave / Chrome DevTools Console (F12 -> Console):
 * 1. Buka situs target dengan terjemahan NONAKTIF (atau sebelum klik "Terjemahkan").
 * 2. Tempel seluruh isi file ini ke Console lalu tekan Enter.
 * 3. Jalankan: __marsProbe.startCold("WEB-1")
 * 4. Aktifkan terjemahan di popup ekstensi MarsTranslator (tunggu hingga viewport selesai).
 * 5. Jalankan: __marsProbe.finishCold()
 *    -> Otomatis menghitung:
 *       - translated_nodes (jumlah elemen/teks yang berubah diterjemahkan)
 *       - protected_code_blocks (jumlah <pre>/<code> yang 100% identik)
 *       - code_corruption_pct (% kerusakan blok kode)
 *       - ttft_cold_s (detik hingga teks viewport pertama berubah)
 *    -> Mengeluarkan objek JSON siap salin ke Artikel/eval_results/live_browser_e2e.json.
 * 6. Untuk warm_reload_ms: tekan F5 saat auto-translate aktif dan pantau durasi selesai
 *    di tab Network/Console ekstensi atau gunakan __marsProbe.markWarmDone(ms).
 */
(() => {
  const PROSE_SELECTOR = 'p, li, h1, h2, h3, h4, td, dd, blockquote, figcaption';
  const CODE_SELECTOR = 'pre, code';

  const state = {
    code: 'WEB-1',
    target: location.href,
    startTimeMs: 0,
    firstPaintMs: null,
    codeSnapshots: [],
    proseSnapshots: [],
    observer: null,
    lastResult: null,
  };

  function isInViewport(el) {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.top < window.innerHeight && r.bottom > 0;
  }

  function startCold(code = 'WEB-1') {
    if (state.observer) {
      state.observer.disconnect();
      state.observer = null;
    }

    state.code = code;
    state.target = location.href;
    state.startTimeMs = performance.now();
    state.firstPaintMs = null;

    state.codeSnapshots = Array.from(document.querySelectorAll(CODE_SELECTOR)).map((el, idx) => ({
      el,
      idx,
      tag: el.tagName,
      text: el.textContent ?? '',
    }));

    const proseEls = Array.from(document.querySelectorAll(PROSE_SELECTOR)).filter(
      (el) => !el.closest('pre, code, script, style, noscript')
    );
    state.proseSnapshots = proseEls.map((el) => ({
      el,
      origText: (el.textContent ?? '').trim(),
    }));

    state.observer = new MutationObserver((mutations) => {
      if (state.firstPaintMs !== null) return;
      for (const m of mutations) {
        const targetEl = m.target.nodeType === Node.TEXT_NODE ? m.target.parentElement : m.target;
        if (!targetEl || typeof targetEl.closest !== 'function') continue;
        if (targetEl.closest('pre, code, script, style')) continue;
        if (isInViewport(targetEl)) {
          state.firstPaintMs = (performance.now() - state.startTimeMs) / 1000;
          break;
        }
      }
    });

    state.observer.observe(document.body, {
      characterData: true,
      childList: true,
      subtree: true,
    });

    console.info(
      `[MarsProbe] Snapshot ${code} aktif (${state.codeSnapshots.length} blok <pre>/<code>, ${state.proseSnapshots.length} elemen prosa). Klik Terjemahkan sekarang.`
    );
  }

  function finishCold(warmReloadMs = null, uiSpaIntegrity = 'PASS') {
    if (state.observer) {
      state.observer.disconnect();
      state.observer = null;
    }

    const currentCodes = Array.from(document.querySelectorAll(CODE_SELECTOR));
    let protectedCount = 0;
    let corruptedCount = 0;
    const corruptedDetails = [];

    for (const snap of state.codeSnapshots) {
      const current = snap.el && snap.el.isConnected ? snap.el : currentCodes[snap.idx];
      if (!current) continue;
      if ((current.textContent ?? '') === snap.text) {
        protectedCount += 1;
      } else {
        corruptedCount += 1;
        corruptedDetails.push({
          idx: snap.idx,
          tag: snap.tag,
          before: snap.text.slice(0, 80),
          after: (current.textContent ?? '').slice(0, 80),
        });
      }
    }

    let translatedCount = 0;
    for (const item of state.proseSnapshots) {
      if (!item.origText) continue;
      const nowText = (item.el.textContent ?? '').trim();
      if (nowText && nowText !== item.origText) {
        translatedCount += 1;
      }
    }

    const totalChecked = protectedCount + corruptedCount;
    const corruptionPct =
      totalChecked > 0 ? Number(((corruptedCount / totalChecked) * 100).toFixed(2)) : 0.0;
    const ttftColdS =
      state.firstPaintMs !== null
        ? Number(state.firstPaintMs.toFixed(2))
        : translatedCount > 0 && state.startTimeMs > 0
          ? Number(((performance.now() - state.startTimeMs) / 1000).toFixed(2))
          : null;

    const result = {
      code: state.code,
      target: state.target,
      translated_nodes: translatedCount,
      protected_code_blocks: protectedCount,
      code_corruption_pct: corruptionPct,
      ttft_cold_s: ttftColdS,
      warm_reload_ms: warmReloadMs,
      ui_spa_integrity: uiSpaIntegrity,
      status: corruptionPct === 0 && translatedCount > 0 && uiSpaIntegrity === 'PASS' ? 'PASS' : 'CHECK',
    };
    state.lastResult = result;

    console.log('[MarsProbe] Hasil:', result);
    if (corruptedDetails.length > 0) {
      console.warn('[MarsProbe] Rincian blok kode berubah:', corruptedDetails);
    }
    console.log('[MarsProbe] JSON siap salin:\n' + JSON.stringify(result, null, 2));
    return result;
  }

  function markWarmDone(warmReloadMs) {
    const ms = Number(warmReloadMs);
    if (!Number.isFinite(ms) || ms < 0) {
      throw new Error('warmReloadMs harus berupa angka >= 0.');
    }
    const rounded = Number(ms.toFixed(1));
    if (state.lastResult) {
      state.lastResult.warm_reload_ms = rounded;
      console.log('[MarsProbe] JSON diperbarui (warm_reload_ms):\n' + JSON.stringify(state.lastResult, null, 2));
      return state.lastResult;
    }
    const summary = { code: state.code, target: location.href, warm_reload_ms: rounded };
    console.log('[MarsProbe] Warm reload dicatat:', summary);
    return summary;
  }

  window.__marsProbe = { startCold, finishCold, markWarmDone };
  console.info('[MarsProbe] Siap. Jalankan __marsProbe.startCold("WEB-1") sebelum menerjemahkan.');
})();

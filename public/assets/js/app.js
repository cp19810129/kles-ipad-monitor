(() => {
  'use strict';

  function initSkeleton() {
    document.documentElement.dataset.appState = 'v1-test-skeleton-ready';
    const statusEl = document.getElementById('app-status');
    if (statusEl) {
      statusEl.textContent = '本機前端骨架初始化完成（離線模式，未發出網路請求，尚未載入設備資料）。';
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSkeleton, { once: true });
  } else {
    initSkeleton();
  }
})();

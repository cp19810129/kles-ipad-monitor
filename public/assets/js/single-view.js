(() => {
  'use strict';

  globalThis.KLES_LOAD_SINGLE_VIEW = function loadSingleView(jsonUrl, onLoaded, onFailed) {
    fetch(`${jsonUrl}?t=${Date.now()}`, { cache: 'no-store' })
      .then((res) => {
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        return res.json();
      })
      .then((data) => onLoaded(data))
      .catch(() => onFailed());
  };
})();

(() => {
  'use strict';

  const EXPECTED_SCHEMA_VERSION = '1.0.0-mock';
  const EXPECTED_GROUP_SPECS = [
    { groupId: 'cart-1', kind: 'cart' },
    { groupId: 'cart-2', kind: 'cart' },
    { groupId: 'cart-3', kind: 'cart' },
    { groupId: 'cart-4', kind: 'cart' },
    { groupId: 'cart-5', kind: 'cart' },
    { groupId: 'cart-6', kind: 'cart' },
    { groupId: 'cart-7', kind: 'cart' },
    { groupId: 'admin', kind: 'admin' },
  ];
  const FORBIDDEN_RECORD_KEYS = [
    'chargingStatus',
    'serialNumber',
    'udid',
    'macAddress',
    'ipAddress',
    'jamfId',
  ];
  const ALLOWED_ADMIN_ROLES = new Set(['principal', 'director', 'staff']);
  const ISO_UTC_REGEX = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$/;
  const HEX_COLOR_REGEX = /^#[0-9A-Fa-f]{6}$/;
  const STUDENT_NUM_REGEX = /^\d{3}$/;
  const MOCK_ID_REGEX = /^MOCK-[A-Z0-9-]+$/;
  const EDGE_ID_PREFIX = 'MOCK-EDGE-';
  const TW_OFFSET_MS = 8 * 60 * 60 * 1000;

  function parseIsoUtcMs(value) {
    if (typeof value !== 'string') {
      return null;
    }
    const match = ISO_UTC_REGEX.exec(value);
    if (!match) {
      return null;
    }
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    const hour = Number(match[4]);
    const minute = Number(match[5]);
    const second = Number(match[6]);

    const ms = Date.UTC(year, month - 1, day, hour, minute, second);
    const check = new Date(ms);
    if (
      check.getUTCFullYear() !== year ||
      check.getUTCMonth() + 1 !== month ||
      check.getUTCDate() !== day ||
      check.getUTCHours() !== hour ||
      check.getUTCMinutes() !== minute ||
      check.getUTCSeconds() !== second
    ) {
      return null;
    }
    return ms;
  }

  function formatTaiwanTime(utcMs) {
    const tw = new Date(utcMs + TW_OFFSET_MS);
    const pad2 = (n) => String(n).padStart(2, '0');
    const datePart = `${tw.getUTCFullYear()}-${pad2(tw.getUTCMonth() + 1)}-${pad2(tw.getUTCDate())}`;
    const timePart = `${pad2(tw.getUTCHours())}:${pad2(tw.getUTCMinutes())}:${pad2(tw.getUTCSeconds())}`;
    return `${datePart} ${timePart}（UTC+8）`;
  }

  function validateDataset(dataset) {
    const errors = [];
    if (dataset === undefined || dataset === null) {
      return {
        ok: false,
        errors: ['找不到離線測試資料物件（public/assets/js/mock-devices.js 未載入或未定義）。'],
      };
    }
    if (typeof dataset !== 'object' || Array.isArray(dataset)) {
      return {
        ok: false,
        errors: ['測試資料根節點型別錯誤，必須為物件。'],
      };
    }

    if (dataset.schemaVersion !== EXPECTED_SCHEMA_VERSION) {
      errors.push(`schemaVersion 不符預期（收到：${String(dataset.schemaVersion)}）。`);
    }
    if (dataset.isMock !== true) {
      errors.push('isMock 必須為布林值 true，系統拒絕載入非虛構測試資料。');
    }

    const refMs = parseIsoUtcMs(dataset.referenceTime);
    if (refMs === null) {
      errors.push('referenceTime 不是合法的 ISO 8601 UTC 時間格式。');
    }

    if (!Array.isArray(dataset.groups) || dataset.groups.length !== EXPECTED_GROUP_SPECS.length) {
      errors.push(`groups 必須為固定 ${EXPECTED_GROUP_SPECS.length} 組群組定義。`);
    }
    if (!Array.isArray(dataset.devices) || dataset.devices.length === 0) {
      errors.push('devices 必須為非空設備陣列。');
    }

    if (errors.length > 0) {
      return { ok: false, errors };
    }

    const groupMap = new Map();
    for (let i = 0; i < EXPECTED_GROUP_SPECS.length; i += 1) {
      const expected = EXPECTED_GROUP_SPECS[i];
      const group = dataset.groups[i];
      if (!group || typeof group !== 'object' || Array.isArray(group)) {
        errors.push(`groups[${i}] 結構無效。`);
        continue;
      }
      if (group.groupId !== expected.groupId) {
        errors.push(`groups[${i}] 順序或代碼錯誤（預期 ${expected.groupId}，收到 ${String(group.groupId)}）。`);
      }
      if (group.kind !== expected.kind) {
        errors.push(`群組 ${expected.groupId} 之 kind 錯誤（預期 ${expected.kind}）。`);
      }
      if (typeof group.label !== 'string' || group.label.trim() === '') {
        errors.push(`群組 ${expected.groupId} 缺少有效名稱 label。`);
      }
      if (typeof group.color !== 'string' || !HEX_COLOR_REGEX.test(group.color)) {
        errors.push(`群組 ${expected.groupId} 色碼格式無效。`);
      }
      if (typeof group.expectedCount !== 'number' || !Number.isInteger(group.expectedCount) || group.expectedCount <= 0) {
        errors.push(`群組 ${expected.groupId} 之 expectedCount 無效。`);
      }
      groupMap.set(group.groupId, group);
    }

    if (errors.length > 0) {
      return { ok: false, errors };
    }

    const seenIds = new Set();
    const devicesByGroup = new Map();
    EXPECTED_GROUP_SPECS.forEach((spec) => {
      devicesByGroup.set(spec.groupId, []);
    });

    for (let i = 0; i < dataset.devices.length; i += 1) {
      const dev = dataset.devices[i];
      if (!dev || typeof dev !== 'object' || Array.isArray(dev)) {
        errors.push(`devices[${i}] 不是有效物件。`);
        if (errors.length >= 10) {
          break;
        }
        continue;
      }

      for (let k = 0; k < FORBIDDEN_RECORD_KEYS.length; k += 1) {
        if (Object.prototype.hasOwnProperty.call(dev, FORBIDDEN_RECORD_KEYS[k])) {
          errors.push(`devices[${i}] 含有禁止欄位 ${FORBIDDEN_RECORD_KEYS[k]}。`);
        }
      }

      if (dev.mockExclusionCandidate === true) {
        errors.push(`devices[${i}] 包含報廢排除候選標記，不得載入總覽基準。`);
      }

      const devId = dev.deviceId;
      if (typeof devId !== 'string' || !MOCK_ID_REGEX.test(devId)) {
        errors.push(`devices[${i}] 之 deviceId 格式不合法。`);
      } else if (devId.startsWith(EDGE_ID_PREFIX)) {
        errors.push(`devices[${i}] 包含異常測試前綴 ${EDGE_ID_PREFIX}，不得混入總覽基準。`);
      } else if (seenIds.has(devId)) {
        errors.push(`發現重複的 deviceId：${devId}。`);
      } else {
        seenIds.add(devId);
      }

      if (typeof dev.displayName !== 'string' || dev.displayName.trim() === '') {
        errors.push(`devices[${i}] 缺少有效 displayName。`);
      }

      const group = groupMap.get(dev.groupId);
      if (!group) {
        errors.push(`devices[${i}] 指向未知群組 ${String(dev.groupId)}。`);
      } else if (group.kind === 'cart') {
        if (typeof dev.studentNumber !== 'string' || !STUDENT_NUM_REGEX.test(dev.studentNumber)) {
          errors.push(`學生設備 ${String(devId)} 缺少合法三位數 studentNumber。`);
        }
        if (dev.adminRole !== null) {
          errors.push(`學生設備 ${String(devId)} 之 adminRole 必須為 null。`);
        }
      } else {
        if (dev.studentNumber !== null) {
          errors.push(`行政設備 ${String(devId)} 之 studentNumber 必須為 null。`);
        }
        if (!ALLOWED_ADMIN_ROLES.has(dev.adminRole)) {
          errors.push(`行政設備 ${String(devId)} 之 adminRole 無效。`);
        }
      }

      const batt = dev.batteryLevel;
      if (batt !== null) {
        if (typeof batt !== 'number' || !Number.isInteger(batt) || batt < 0 || batt > 100) {
          errors.push(`設備 ${String(devId)} 電量值無效（必須為 0–100 整數或 null）。`);
        }
      }

      const ts = dev.lastInventoryAt;
      if (ts === null) {
        if (batt !== null) {
          errors.push(`設備 ${String(devId)} 無回報時間，batteryLevel 必須同為 null。`);
        }
      } else {
        const tsMs = parseIsoUtcMs(ts);
        if (tsMs === null) {
          errors.push(`設備 ${String(devId)} 之 lastInventoryAt 時間格式無效。`);
        } else if (tsMs > refMs) {
          errors.push(`設備 ${String(devId)} 之 lastInventoryAt 晚於基準時間。`);
        }
      }

      if (group) {
        devicesByGroup.get(group.groupId).push(dev);
      }

      if (errors.length >= 10) {
        errors.push('（驗證錯誤過多，已中止後續逐筆檢查）');
        break;
      }
    }

    if (errors.length > 0) {
      return { ok: false, errors };
    }

    for (let i = 0; i < dataset.groups.length; i += 1) {
      const group = dataset.groups[i];
      const list = devicesByGroup.get(group.groupId) || [];
      if (list.length !== group.expectedCount) {
        errors.push(`群組 ${group.label} 設備筆數為 ${list.length}，與預期 ${group.expectedCount} 不符。`);
      }
    }

    if (errors.length > 0) {
      return { ok: false, errors };
    }

    return {
      ok: true,
      refMs,
      groups: dataset.groups,
      devices: dataset.devices,
      devicesByGroup,
    };
  }

  function computeBatteryStats(deviceList) {
    let validCount = 0;
    let batterySum = 0;
    let unknownBatteryCount = 0;
    let noReportTimeCount = 0;
    let overlapCount = 0;
    let zeroBatteryCount = 0;

    for (let i = 0; i < deviceList.length; i += 1) {
      const dev = deviceList[i];
      if (dev.batteryLevel === null) {
        unknownBatteryCount += 1;
      } else {
        validCount += 1;
        batterySum += dev.batteryLevel;
        if (dev.batteryLevel === 0) {
          zeroBatteryCount += 1;
        }
      }

      if (dev.lastInventoryAt === null) {
        noReportTimeCount += 1;
        if (dev.batteryLevel === null) {
          overlapCount += 1;
        }
      }
    }

    const averageValue = validCount > 0 ? batterySum / validCount : null;
    const averageText = averageValue !== null ? `${averageValue.toFixed(1)}%` : '無資料';

    return {
      totalCount: deviceList.length,
      validCount,
      batterySum,
      averageValue,
      averageText,
      unknownBatteryCount,
      noReportTimeCount,
      overlapCount,
      zeroBatteryCount,
    };
  }

  function computeStudentRangeText(deviceList) {
    const sorted = deviceList
      .map((dev) => dev.studentNumber)
      .sort((a, b) => Number(a) - Number(b));
    if (sorted.length === 0) {
      return '編號範圍：無資料';
    }
    return `學生編號：${sorted[0]}–${sorted[sorted.length - 1]}`;
  }

  function computeAdminRolesText(deviceList) {
    const counts = {
      principal: 0,
      director: 0,
      staff: 0,
    };
    for (let i = 0; i < deviceList.length; i += 1) {
      const role = deviceList[i].adminRole;
      if (Object.prototype.hasOwnProperty.call(counts, role)) {
        counts[role] += 1;
      }
    }
    return `校長 ${counts.principal}、主任 ${counts.director}、組長及其他行政 ${counts.staff}`;
  }

  function createStatItem(labelText, valueText, fieldName) {
    const wrapper = document.createElement('div');
    wrapper.className = 'stat-item';

    const dt = document.createElement('dt');
    dt.textContent = labelText;

    const dd = document.createElement('dd');
    dd.textContent = valueText;
    dd.dataset.field = fieldName;

    wrapper.append(dt, dd);
    return wrapper;
  }

  function buildGroupCard(group, deviceList) {
    const stats = computeBatteryStats(deviceList);
    const card = document.createElement('article');
    card.className = 'group-card';
    card.dataset.groupId = group.groupId;
    card.dataset.groupKind = group.kind;

    const header = document.createElement('header');
    header.className = 'group-card-header';
    header.style.setProperty('--group-bg', group.color);

    const kindTag = document.createElement('span');
    kindTag.className = 'group-kind-tag';
    kindTag.textContent = group.kind === 'cart' ? '學生平板車' : '行政專用・非實體車';

    const title = document.createElement('h3');
    title.className = 'group-card-title';
    title.dataset.field = 'label';
    title.textContent = group.label;

    const scopeDetail = document.createElement('p');
    scopeDetail.className = 'group-scope-detail';
    scopeDetail.dataset.field = 'scope-detail';
    scopeDetail.textContent =
      group.kind === 'cart'
        ? computeStudentRangeText(deviceList)
        : computeAdminRolesText(deviceList);

    header.append(kindTag, title, scopeDetail);

    if (group.kind === 'admin') {
      const adminNote = document.createElement('p');
      adminNote.className = 'group-card-note';
      adminNote.textContent = '非第 8 台平板車・不參與充電異常判斷';
      header.append(adminNote);
    } else if (group.groupId === 'cart-3') {
      const cart3Note = document.createElement('p');
      cart3Note.className = 'group-card-note';
      cart3Note.textContent = `有效基準 ${deviceList.length} 部（不含報廢排除候選）`;
      header.append(cart3Note);
    }

    const body = document.createElement('div');
    body.className = 'group-card-body';

    const batterySummary = document.createElement('div');
    batterySummary.className = 'battery-summary';

    const batteryRow = document.createElement('div');
    batteryRow.className = 'battery-summary-row';

    const batteryLabel = document.createElement('span');
    batteryLabel.className = 'battery-summary-label';
    batteryLabel.textContent = '平均電量';

    const batteryValue = document.createElement('span');
    batteryValue.className = 'battery-summary-value';
    batteryValue.dataset.field = 'average-battery';
    batteryValue.textContent = stats.averageText;

    batteryRow.append(batteryLabel, batteryValue);

    const barTrack = document.createElement('div');
    barTrack.className = 'battery-bar-track';
    barTrack.setAttribute('aria-hidden', 'true');

    const barFill = document.createElement('div');
    barFill.className = 'battery-bar-fill';
    const clampedPct =
      stats.averageValue !== null
        ? Math.max(0, Math.min(100, stats.averageValue))
        : 0;
    barFill.style.setProperty('--meter-width', `${clampedPct.toFixed(1)}%`);
    barTrack.append(barFill);

    batterySummary.append(batteryRow, barTrack);

    const statList = document.createElement('dl');
    statList.className = 'group-stats';
    statList.append(
      createStatItem('設備數', `${stats.totalCount} 部`, 'device-count'),
      createStatItem('有效電量', `${stats.validCount} 部`, 'valid-battery-count'),
      createStatItem('未知電量', `${stats.unknownBatteryCount} 部`, 'unknown-battery-count'),
      createStatItem('無回報時間', `${stats.noReportTimeCount} 部`, 'no-report-time-count')
    );

    body.append(batterySummary, statList);

    const footer = document.createElement('footer');
    footer.className = 'group-card-footer';

    const detailBtn = document.createElement('button');
    detailBtn.type = 'button';
    detailBtn.className = 'detail-btn';
    detailBtn.disabled = true;
    detailBtn.setAttribute('aria-disabled', 'true');
    detailBtn.textContent = '查看詳情（下一階段）';

    footer.append(detailBtn);
    card.append(header, body, footer);
    return card;
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) {
      el.textContent = value;
    }
  }

  function renderError(errors) {
    document.documentElement.dataset.appState = 'error';
    setText('reference-time-value', '無法取得（資料未載入或不合法）');

    const overviewEl = document.getElementById('overview-content');
    if (overviewEl) {
      overviewEl.hidden = true;
    }

    const cardsGrid = document.getElementById('group-cards-grid');
    if (cardsGrid) {
      cardsGrid.replaceChildren();
    }

    const metricIds = [
      'metric-cart-count',
      'metric-entry-count',
      'metric-student-count',
      'metric-student-range',
      'metric-admin-count',
      'metric-total-count',
      'metric-avg-battery',
      'metric-avg-battery-sub',
      'metric-valid-battery',
      'metric-valid-battery-sub',
      'metric-unknown-battery',
      'metric-no-report-time',
      'metric-no-report-time-sub',
      'app-status',
    ];
    metricIds.forEach((id) => setText(id, ''));

    const detailsList = document.getElementById('error-details');
    if (detailsList) {
      detailsList.replaceChildren();
      errors.forEach((msg) => {
        const li = document.createElement('li');
        li.textContent = msg;
        detailsList.append(li);
      });
    }

    const errorPanel = document.getElementById('error-panel');
    if (errorPanel) {
      errorPanel.hidden = false;
    }
  }

  function renderOverview(validated) {
    const { refMs, groups, devices, devicesByGroup } = validated;

    const cartGroups = groups.filter((g) => g.kind === 'cart');
    const studentDevices = devices.filter((d) => {
      const grp = groups.find((g) => g.groupId === d.groupId);
      return grp && grp.kind === 'cart';
    });
    const adminDevices = devices.filter((d) => {
      const grp = groups.find((g) => g.groupId === d.groupId);
      return grp && grp.kind === 'admin';
    });

    const overall = computeBatteryStats(devices);

    setText('reference-time-value', formatTaiwanTime(refMs));
    setText(
      'app-status',
      `已載入本機離線虛構測試資料（${devices.length} 部有效基準設備，未發出網路請求）。`
    );

    setText('metric-cart-count', `${cartGroups.length} 台`);
    setText('metric-entry-count', `${groups.length} 個`);
    setText('metric-student-count', `${studentDevices.length} 部`);
    setText('metric-student-range', computeStudentRangeText(studentDevices));
    setText('metric-admin-count', `${adminDevices.length} 部`);
    setText('metric-total-count', `${devices.length} 部`);

    setText('metric-avg-battery', overall.averageText);
    setText(
      'metric-avg-battery-sub',
      overall.validCount > 0
        ? `以 ${overall.validCount} 部有效電量計算（含 0% 共 ${overall.zeroBatteryCount} 部）`
        : '無有效電量資料，不以 0 代替未知'
    );
    setText('metric-valid-battery', `${overall.validCount} 部`);
    setText('metric-valid-battery-sub', `非 null 合法電量（含 0% 共 ${overall.zeroBatteryCount} 部）`);
    setText('metric-unknown-battery', `${overall.unknownBatteryCount} 部`);
    setText('metric-no-report-time', `${overall.noReportTimeCount} 部`);
    setText(
      'metric-no-report-time-sub',
      `其中 ${overall.overlapCount} 部與未知電量重疊`
    );

    const cardsGrid = document.getElementById('group-cards-grid');
    if (cardsGrid) {
      const fragment = document.createDocumentFragment();
      groups.forEach((group) => {
        const list = devicesByGroup.get(group.groupId) || [];
        fragment.append(buildGroupCard(group, list));
      });
      cardsGrid.replaceChildren(fragment);
    }

    const errorPanel = document.getElementById('error-panel');
    if (errorPanel) {
      errorPanel.hidden = true;
    }

    const overviewEl = document.getElementById('overview-content');
    if (overviewEl) {
      overviewEl.hidden = false;
    }

    document.documentElement.dataset.appState = 'ready';
  }

  function initApp() {
    const result = validateDataset(globalThis.KLES_MOCK_DEVICES_DATA);
    if (!result.ok) {
      renderError(result.errors);
      return;
    }
    renderOverview(result);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp, { once: true });
  } else {
    initApp();
  }
})();

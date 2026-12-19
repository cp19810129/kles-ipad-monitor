(() => {
  'use strict';

  const EXPECTED_MOCK_SCHEMA_VERSION = '1.0.0-mock';
  const EXPECTED_LIVE_SCHEMA_VERSION = '1.0.0-live';
  const LIVE_SNAPSHOT_SCRIPT_URL = './assets/js/live-snapshot.js';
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
  const ALLOWED_CART_ROUTES = new Set([
    'cart-1',
    'cart-2',
    'cart-3',
    'cart-4',
    'cart-5',
    'cart-6',
    'cart-7',
  ]);
  const ISO_UTC_REGEX = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$/;
  const HEX_COLOR_REGEX = /^#[0-9A-Fa-f]{6}$/;
  const STUDENT_NUM_REGEX = /^\d{3}$/;
  const MOCK_ID_REGEX = /^MOCK-[A-Z0-9-]+$/;
  const LIVE_ID_REGEX = /^KLES-[A-Z0-9-]+$/;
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

  function validateDataset(dataset, options = {}) {
    const singleGroupMode = Boolean(options.singleGroupMode);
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

    const schemaVer = dataset.schemaVersion;
    const isMockMode = schemaVer === EXPECTED_MOCK_SCHEMA_VERSION;
    const isLiveMode = schemaVer === EXPECTED_LIVE_SCHEMA_VERSION;

    if (!isMockMode && !isLiveMode) {
      errors.push(`schemaVersion 不符預期（收到：${String(schemaVer)}）。`);
    } else if (isMockMode && dataset.isMock !== true) {
      errors.push('1.0.0-mock 資料之 isMock 必須為布林值 true。');
    } else if (isLiveMode && dataset.isMock !== false) {
      errors.push('1.0.0-live 資料之 isMock 必須為布林值 false，拒絕混入測試標記。');
    }

    const refMs = parseIsoUtcMs(dataset.referenceTime);
    if (refMs === null) {
      errors.push('referenceTime 不是合法的 ISO 8601 UTC 時間格式。');
    }

    if (
      !Array.isArray(dataset.groups) ||
      (singleGroupMode ? dataset.groups.length !== 1 : dataset.groups.length !== EXPECTED_GROUP_SPECS.length)
    ) {
      errors.push(
        singleGroupMode
          ? 'groups 必須為單一群組定義。'
          : `groups 必須為固定 ${EXPECTED_GROUP_SPECS.length} 組群組定義。`
      );
    }
    if (!Array.isArray(dataset.devices) || (!singleGroupMode && dataset.devices.length === 0)) {
      errors.push(singleGroupMode ? 'devices 必須為設備陣列。' : 'devices 必須為非空設備陣列。');
    }

    if (errors.length > 0) {
      return { ok: false, errors };
    }

    const groupMap = new Map();
    const expectedGroupCount = singleGroupMode ? 1 : EXPECTED_GROUP_SPECS.length;
    for (let i = 0; i < expectedGroupCount; i += 1) {
      const group = dataset.groups[i];
      if (!group || typeof group !== 'object' || Array.isArray(group)) {
        errors.push(`groups[${i}] 結構無效。`);
        continue;
      }
      const expected = singleGroupMode
        ? EXPECTED_GROUP_SPECS.find((spec) => spec.groupId === group.groupId)
        : EXPECTED_GROUP_SPECS[i];
      if (!expected) {
        errors.push(`groups[${i}] 群組代碼無效（收到 ${String(group.groupId)}）。`);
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
    groupMap.forEach((_, gid) => {
      devicesByGroup.set(gid, []);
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
      if (isLiveMode) {
        if (typeof devId !== 'string' || !LIVE_ID_REGEX.test(devId) || devId.startsWith('MOCK-')) {
          errors.push(`devices[${i}] 之 live deviceId 格式不合法（須為 KLES-* 前綴且不得混入 MOCK-）。`);
        } else if (seenIds.has(devId)) {
          errors.push(`發現重複的 deviceId：${devId}。`);
        } else {
          seenIds.add(devId);
        }
      } else if (typeof devId !== 'string' || !MOCK_ID_REGEX.test(devId)) {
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
        const validStudentNum =
          typeof dev.studentNumber === 'string' && STUDENT_NUM_REGEX.test(dev.studentNumber);
        if (!validStudentNum && !(isLiveMode && dev.studentNumber === null)) {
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

    if (!isLiveMode) {
      for (let i = 0; i < dataset.groups.length; i += 1) {
        const group = dataset.groups[i];
        const list = devicesByGroup.get(group.groupId) || [];
        if (list.length !== group.expectedCount) {
          errors.push(`群組 ${group.label} 設備筆數為 ${list.length}，與預期 ${group.expectedCount} 不符。`);
        }
      }
    }

    if (errors.length > 0) {
      return { ok: false, errors };
    }

    return {
      ok: true,
      isLive: isLiveMode,
      refMs,
      groups: dataset.groups,
      devices: dataset.devices,
      devicesByGroup,
      rawDataset: dataset,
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

  function createAlertChip(text, modifierClass) {
    const chip = document.createElement('span');
    chip.className = `group-alert-chip ${modifierClass}`;
    chip.textContent = text;
    return chip;
  }

  function buildGroupCard(group, deviceList, groupAlertSummary, hasHistoryInput, historyIndexValid) {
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

    const alertRow = document.createElement('div');
    alertRow.className = 'group-alert-row';
    if (group.kind === 'cart') {
      alertRow.append(
        createAlertChip(
          `待檢查 ${groupAlertSummary.needsCheckCount}`,
          groupAlertSummary.needsCheckCount > 0 ? 'chip-warn' : 'chip-ok'
        ),
        createAlertChip(
          `危險 ${groupAlertSummary.criticalCount}`,
          groupAlertSummary.criticalCount > 0 ? 'chip-critical' : 'chip-neutral'
        ),
        createAlertChip(
          `偏低 ${groupAlertSummary.lowCount}`,
          groupAlertSummary.lowCount > 0 ? 'chip-low' : 'chip-neutral'
        ),
        createAlertChip(
          `久未 ${groupAlertSummary.staleCount}`,
          groupAlertSummary.staleCount > 0 ? 'chip-confirm' : 'chip-neutral'
        ),
        createAlertChip(
          `待確認 ${groupAlertSummary.needsDataConfirmCount}`,
          groupAlertSummary.needsDataConfirmCount > 0 ? 'chip-confirm' : 'chip-neutral'
        )
      );
      if (hasHistoryInput && !historyIndexValid) {
        alertRow.append(createAlertChip('歷史不可用', 'chip-critical'));
      } else {
        if (hasHistoryInput && groupAlertSummary.nightAlertCount > 0) {
          alertRow.append(createAlertChip(`夜充 ${groupAlertSummary.nightAlertCount}`, 'chip-history'));
        }
        if (hasHistoryInput && groupAlertSummary.continuousLowCount > 0) {
          alertRow.append(createAlertChip(`連低 ${groupAlertSummary.continuousLowCount}`, 'chip-history'));
        }
      }
    } else {
      alertRow.append(
        createAlertChip(
          `危險 ${groupAlertSummary.criticalCount}`,
          groupAlertSummary.criticalCount > 0 ? 'chip-critical' : 'chip-neutral'
        ),
        createAlertChip(
          `偏低 ${groupAlertSummary.lowCount}`,
          groupAlertSummary.lowCount > 0 ? 'chip-low' : 'chip-neutral'
        ),
        createAlertChip(
          `久未 ${groupAlertSummary.staleCount}`,
          groupAlertSummary.staleCount > 0 ? 'chip-confirm' : 'chip-neutral'
        ),
        createAlertChip(
          `待確認 ${groupAlertSummary.needsDataConfirmCount}`,
          groupAlertSummary.needsDataConfirmCount > 0 ? 'chip-confirm' : 'chip-neutral'
        ),
        createAlertChip('不列學生待檢查', 'chip-neutral')
      );
    }

    body.append(batterySummary, statList, alertRow);

    const footer = document.createElement('footer');
    footer.className = 'group-card-footer';

    const detailLink = document.createElement('a');
    detailLink.className = 'detail-link';
    detailLink.href =
      group.kind === 'cart'
        ? `?cart=${encodeURIComponent(group.groupId)}`
        : '?view=admin';
    detailLink.textContent = '查看詳情';
    footer.append(detailLink);

    card.append(header, body, footer);
    return card;
  }

  const SHELF_SLOTS = 16;
  const LOW_BATTERY_DISPLAY_CUTOFF = 50;
  const SVG_NS = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/');

  function formatTaiwanTimeCompact(utcMs) {
    const tw = new Date(utcMs + TW_OFFSET_MS);
    const pad2 = (n) => String(n).padStart(2, '0');
    const datePart = `${tw.getUTCFullYear()}-${pad2(tw.getUTCMonth() + 1)}-${pad2(tw.getUTCDate())}`;
    const timePart = `${pad2(tw.getUTCHours())}:${pad2(tw.getUTCMinutes())}:${pad2(tw.getUTCSeconds())}`;
    return `${datePart}\n${timePart}`;
  }

  const ADMIN_ROLE_SECTIONS = [
    { role: 'principal', title: '校長', prefix: '校長' },
    { role: 'director', title: '主任', prefix: '主任' },
    { role: 'staff', title: '組長及其他行政', prefix: '行政' },
  ];

  function createSvgEl(tag, attrs) {
    const el = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs).forEach((k) => {
      el.setAttribute(k, String(attrs[k]));
    });
    return el;
  }

  function createBatteryIconSvg(tier, batteryLevel) {
    const svg = createSvgEl('svg', {
      class: 'battery-icon-svg',
      viewBox: '0 0 38 20',
      width: '38',
      height: '20',
      'aria-hidden': 'true',
      focusable: 'false',
    });

    const strokeMap = {
      ok: '#166534',
      low: '#9a3412',
      critical: '#991b1b',
      unknown: '#5b21b6',
      unreported: '#5b21b6',
    };
    const fillMap = {
      ok: '#22c55e',
      low: '#f97316',
      critical: '#ef4444',
    };

    const strokeColor = strokeMap[tier] || '#5b21b6';
    const bodyFill = '#ffffff';
    const levelFill = fillMap[tier] || '#ef4444';

    svg.append(
      createSvgEl('rect', {
        x: 1.5,
        y: 2.5,
        width: 31,
        height: 15,
        rx: 2.5,
        fill: bodyFill,
        stroke: strokeColor,
        'stroke-width': 1.8,
        ...(tier === 'unknown' || tier === 'unreported' ? { 'stroke-dasharray': '3 2' } : {}),
      }),
      createSvgEl('rect', {
        x: 33.5,
        y: 6.5,
        width: 3,
        height: 7,
        rx: 1,
        fill: strokeColor,
      })
    );

    if (tier === 'unknown' || tier === 'unreported' || batteryLevel === null) {
      const qText = createSvgEl('text', {
        x: 17,
        y: 13.5,
        'text-anchor': 'middle',
        'font-size': '11',
        'font-weight': '800',
        fill: strokeColor,
      });
      qText.textContent = '?';
      svg.append(qText);
    } else {
      const maxInnerW = 26;
      const fillW = Math.max(0, Math.min(maxInnerW, (maxInnerW * batteryLevel) / 100));
      if (fillW > 0) {
        svg.append(
          createSvgEl('rect', {
            x: 4,
            y: 5,
            width: fillW.toFixed(1),
            height: 10,
            rx: 1.2,
            fill: levelFill,
          })
        );
      }
      if (tier === 'critical') {
        const warnText = createSvgEl('text', {
          x: 23,
          y: 13.5,
          'text-anchor': 'middle',
          'font-size': '10.5',
          'font-weight': '800',
          fill: '#991b1b',
        });
        warnText.textContent = '!';
        svg.append(warnText);
      }
    }

    return svg;
  }

  function createFlagBadge(text, modifierClass) {
    const badge = document.createElement('span');
    badge.className = `slot-flag-badge ${modifierClass}`;
    badge.textContent = text;
    return badge;
  }

  function buildDeviceSlot(device, alertEval, options = {}) {
    const {
      labelText = device.studentNumber,
      labelField = 'student-number',
    } = options;
    const cssTier = alertEval.isNoReport
      ? 'unreported'
      : alertEval.isUnknownBattery
      ? 'unknown'
      : alertEval.batteryTier;

    const slot = document.createElement('article');
    slot.className = `device-slot slot-${cssTier}${alertEval.isStale ? ' slot-stale' : ''}`;
    if (device.studentNumber !== null) {
      slot.dataset.studentNumber = device.studentNumber;
    }
    if (device.adminRole !== null) {
      slot.dataset.adminRole = device.adminRole;
    }
    slot.dataset.slotState = cssTier;
    slot.dataset.batteryTier = alertEval.batteryTier;
    slot.dataset.isStale = alertEval.isStale ? 'true' : 'false';
    slot.dataset.needsDataConfirm = alertEval.needsDataConfirm ? 'true' : 'false';
    slot.dataset.needsCheck = alertEval.needsCheck ? 'true' : 'false';
    slot.dataset.nightAlert = alertEval.nightAlert ? 'true' : 'false';
    slot.dataset.continuousLowAlert = alertEval.continuousLowAlert ? 'true' : 'false';
    slot.dataset.historyStatus = alertEval.history ? alertEval.history.status : '';

    const numEl = document.createElement('span');
    numEl.className = 'slot-number';
    numEl.dataset.field = labelField;
    numEl.textContent = labelText;

    const tagEl = document.createElement('span');
    tagEl.className = 'slot-status-tag';
    tagEl.dataset.field = 'status-tag';
    tagEl.textContent = alertEval.batteryLabel;

    const iconWrap = document.createElement('div');
    iconWrap.className = 'battery-icon-wrap';
    iconWrap.append(createBatteryIconSvg(cssTier, device.batteryLevel));

    const battEl = document.createElement('span');
    battEl.className = 'slot-battery-text';
    battEl.dataset.field = 'battery-level';
    battEl.textContent = alertEval.batteryText;

    const timeEl = document.createElement('span');
    timeEl.className = 'slot-time-text';
    timeEl.dataset.field = 'last-inventory-at';
    if (device.lastInventoryAt !== null) {
      const tsMs = parseIsoUtcMs(device.lastInventoryAt);
      if (tsMs !== null) {
        timeEl.textContent = formatTaiwanTimeCompact(tsMs);
        timeEl.title = `最後回報時間：${formatTaiwanTime(tsMs)}`;
      } else {
        timeEl.textContent = '無回報';
      }
    } else {
      timeEl.textContent = '無回報';
    }

    slot.append(numEl, tagEl, iconWrap, battEl, timeEl);

    const flagsWrap = document.createElement('div');
    flagsWrap.className = 'slot-flags-wrap';
    if (alertEval.isStale) {
      flagsWrap.append(createFlagBadge('很久沒回報（舊資料）', 'slot-flag-stale'));
    }
    if (alertEval.kind === 'cart') {
      if (alertEval.nightAlert) {
        flagsWrap.append(
          createFlagBadge(
            alertEval.nightDateTw ? `半夜沒充飽（${alertEval.nightDateTw}）` : '半夜沒充飽',
            'slot-flag-night'
          )
        );
      }
      if (alertEval.continuousLowAlert) {
        flagsWrap.append(createFlagBadge('連續低電量', 'slot-flag-continuous'));
      }
      if (alertEval.history && alertEval.history.status === 'history_unavailable') {
        flagsWrap.append(createFlagBadge('歷史不可用', 'slot-flag-unavailable'));
      }
    }
    if (flagsWrap.childElementCount > 0) {
      slot.append(flagsWrap);
    }

    return slot;
  }

  function buildEmptySlot(slotNumber) {
    const slot = document.createElement('div');
    slot.className = 'device-slot slot-empty';
    slot.dataset.slotState = 'empty';
    slot.dataset.slotIndex = String(slotNumber);

    const label = document.createElement('span');
    label.className = 'slot-empty-label';
    label.textContent = '空槽位';

    slot.append(label);
    return slot;
  }

  function buildShelfSection(
    titleText,
    metaText,
    devicesSlice,
    groupColor,
    startSlotIndex,
    alertResult
  ) {
    const section = document.createElement('section');
    section.className = 'shelf-section';
    section.dataset.shelfStart = String(startSlotIndex);

    const header = document.createElement('header');
    header.className = 'shelf-header';
    header.style.setProperty('--group-bg', groupColor);

    const title = document.createElement('h3');
    title.className = 'shelf-title';
    title.textContent = titleText;

    const meta = document.createElement('p');
    meta.className = 'shelf-meta';
    meta.textContent = metaText;

    header.append(title, meta);

    const grid = document.createElement('div');
    grid.className = 'shelf-grid';

    for (let i = 0; i < SHELF_SLOTS; i += 1) {
      if (i < devicesSlice.length) {
        const dev = devicesSlice[i];
        const alertEval = alertResult.byDeviceId.get(dev.deviceId);
        grid.append(buildDeviceSlot(dev, alertEval));
      } else {
        grid.append(buildEmptySlot(startSlotIndex + i));
      }
    }

    section.append(header, grid);
    return section;
  }

  function buildAdminRoleSection(roleSpec, roleDevices, groupColor, alertResult) {
    const section = document.createElement('section');
    section.className = 'shelf-section';
    section.dataset.adminRole = roleSpec.role;

    const header = document.createElement('header');
    header.className = 'shelf-header';
    header.style.setProperty('--group-bg', groupColor);

    const title = document.createElement('h3');
    title.className = 'shelf-title';
    title.textContent = roleSpec.title;

    const meta = document.createElement('p');
    meta.className = 'shelf-meta';
    meta.textContent = `${roleDevices.length} 部（台灣時間 UTC+8）`;

    header.append(title, meta);

    const grid = document.createElement('div');
    grid.className = 'admin-role-grid';

    roleDevices.forEach((dev, idx) => {
      const seqLabel = `${roleSpec.prefix}${String(idx + 1).padStart(2, '0')}`;
      const alertEval = alertResult.byDeviceId.get(dev.deviceId);
      grid.append(
        buildDeviceSlot(dev, alertEval, {
          labelText: seqLabel,
          labelField: 'admin-label',
        })
      );
    });

    section.append(header, grid);
    return section;
  }

  function resolveRoute(searchString) {
    if (!searchString) {
      return { ok: true, mode: 'overview', cartId: null };
    }

    const params = new URLSearchParams(searchString);
    const keys = Array.from(params.keys());
    if (keys.length !== 1) {
      return {
        ok: false,
        errors: ['查詢參數不合法：僅允許單一白名單參數 cart=cart-1..cart-7 或 view=admin，不可混合、重複或附加額外參數。'],
      };
    }

    const key = keys[0];
    if (key === 'view') {
      if (params.get('view') !== 'admin') {
        return {
          ok: false,
          errors: ['指定的檢視參數不在允許清單（僅允許 view=admin）內，系統已中止渲染。'],
        };
      }
      return { ok: true, mode: 'admin-detail', cartId: null };
    }

    if (key === 'cart') {
      const cartId = params.get('cart');
      if (cartId === 'admin') {
        return {
          ok: false,
          errors: ['行政專用非實體平板車，不支援 cart=admin 參數；請使用首頁「行政專用」入口或 view=admin 檢視。'],
        };
      }

      if (!ALLOWED_CART_ROUTES.has(cartId)) {
        return {
          ok: false,
          errors: ['指定的平板車代碼不在允許清單（cart-1 至 cart-7）內，系統已中止渲染。'],
        };
      }

      return { ok: true, mode: 'cart-detail', cartId };
    }

    return {
      ok: false,
      errors: ['查詢參數不合法：僅允許單一白名單參數 cart=cart-1..cart-7 或 view=admin。'],
    };
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) {
      el.textContent = value;
    }
  }

  function renderError(errors, options = {}) {
    const { showBackLink = false, refMs = null, heading = '無法顯示監控內容' } = options;

    document.documentElement.dataset.appState = 'error';
    document.documentElement.dataset.viewMode = 'error';
    document.title = '錯誤｜菓林國小平板車電量監控系統｜V1 TEST';

    setText(
      'reference-time-value',
      refMs !== null ? formatTaiwanTime(refMs) : '無法取得（資料未載入或不合法）'
    );
    setText('error-heading', heading);

    const overviewEl = document.getElementById('overview-content');
    if (overviewEl) {
      overviewEl.hidden = true;
    }

    const detailEl = document.getElementById('cart-detail-content');
    if (detailEl) {
      detailEl.hidden = true;
    }

    const adminEl = document.getElementById('admin-detail-content');
    if (adminEl) {
      adminEl.hidden = true;
    }

    const cardsGrid = document.getElementById('group-cards-grid');
    if (cardsGrid) {
      cardsGrid.replaceChildren();
    }

    const shelvesContainer = document.getElementById('device-shelves-container');
    if (shelvesContainer) {
      shelvesContainer.replaceChildren();
    }

    const adminRolesContainer = document.getElementById('admin-roles-container');
    if (adminRolesContainer) {
      adminRolesContainer.replaceChildren();
    }

    const inspectionContainers = [
      'overview-needs-check-list',
      'overview-data-confirm-list',
      'detail-needs-check-list',
      'detail-data-confirm-list',
    ];
    inspectionContainers.forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.replaceChildren();
      }
    });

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
      'overview-history-notice',
      'overview-inspection-summary-counts',
      'overview-inspection-notice',
      'overview-needs-check-list-count',
      'overview-data-confirm-list-count',
      'metric-needs-check',
      'metric-critical-battery',
      'metric-low-battery',
      'metric-stale-devices',
      'metric-unknown-noreport',
      'metric-data-confirm',
      'app-status',
      'cart-detail-title',
      'cart-detail-range',
      'cart-detail-note',
      'detail-app-status',
      'detail-avg-battery',
      'detail-avg-battery-sub',
      'detail-device-count',
      'detail-valid-battery',
      'detail-valid-battery-sub',
      'detail-unknown-battery',
      'detail-no-report-time',
      'detail-no-report-time-sub',
      'detail-needs-check',
      'detail-critical-count',
      'detail-low-count',
      'detail-stale-count',
      'detail-data-confirm',
      'detail-night-count',
      'detail-continuous-count',
      'detail-history-notice',
      'detail-inspection-summary-counts',
      'detail-inspection-notice',
      'detail-needs-check-list-count',
      'detail-data-confirm-list-count',
      'admin-detail-title',
      'admin-app-status',
      'admin-avg-battery',
      'admin-avg-battery-sub',
      'admin-device-count',
      'admin-valid-battery',
      'admin-valid-battery-sub',
      'admin-unknown-battery',
      'admin-no-report-time',
      'admin-no-report-time-sub',
      'admin-critical-count',
      'admin-low-count',
      'admin-stale-count',
      'admin-data-confirm',
    ];
    metricIds.forEach((id) => setText(id, ''));

    const historyBanner = document.getElementById('history-test-banner');
    if (historyBanner) {
      historyBanner.hidden = true;
    }

    const detailsList = document.getElementById('error-details');
    if (detailsList) {
      detailsList.replaceChildren();
      errors.forEach((msg) => {
        const li = document.createElement('li');
        li.textContent = msg;
        detailsList.append(li);
      });
    }

    const errorActions = document.getElementById('error-actions');
    if (errorActions) {
      errorActions.hidden = !showBackLink || document.body?.dataset?.viewMode === 'single';
    }

    const errorPanel = document.getElementById('error-panel');
    if (errorPanel) {
      errorPanel.hidden = false;
    }
  }

  function syncHistoryTestBanner(alertResult) {
    const banner = document.getElementById('history-test-banner');
    if (banner) {
      banner.hidden = !alertResult.hasHistoryInput;
    }
  }

  function buildInspectionReasons(alertEval) {
    const reasons = [];
    if (alertEval.needsCheck) {
      if (alertEval.batteryTier === 'critical') {
        reasons.push({ text: '電量危險（0–19%）', cls: 'reason-critical' });
      } else if (alertEval.batteryTier === 'low') {
        reasons.push({ text: '電量偏低（20–49%）', cls: 'reason-low' });
      }
      if (alertEval.nightAlert) {
        reasons.push({
          text: alertEval.nightDateTw ? `半夜沒充飽（${alertEval.nightDateTw}）` : '半夜沒充飽',
          cls: 'reason-history',
        });
      }
      if (alertEval.continuousLowAlert) {
        reasons.push({ text: '連續低電量', cls: 'reason-history' });
      }
      return reasons;
    }

    if (alertEval.isNoReport) {
      reasons.push({ text: '無回報', cls: 'reason-confirm' });
    } else if (alertEval.isUnknownBattery) {
      reasons.push({ text: '未知電量', cls: 'reason-confirm' });
    }
    if (alertEval.isStale) {
      reasons.push({ text: '很久沒回報（舊資料）', cls: 'reason-stale' });
    }
    return reasons;
  }

  function collectInspectionLists(cartGroups, devicesByGroup, alertResult) {
    const needsCheckItems = [];
    const dataConfirmItems = [];

    cartGroups.forEach((group) => {
      if (group.kind !== 'cart') {
        return;
      }
      const rawList = devicesByGroup.get(group.groupId) || [];
      const sorted = [...rawList].sort(
        (a, b) => Number(a.studentNumber) - Number(b.studentNumber)
      );

      sorted.forEach((dev, idx) => {
        const alertEval = alertResult.byDeviceId.get(dev.deviceId);
        if (!alertEval || alertEval.kind !== 'cart') {
          return;
        }
        const slotIndex = idx + 1;
        const slotLabel =
          slotIndex <= SHELF_SLOTS ? `上層第 ${slotIndex} 格` : `下層第 ${slotIndex} 格`;
        let timeText = '無回報';
        if (dev.lastInventoryAt !== null) {
          const tsMs = parseIsoUtcMs(dev.lastInventoryAt);
          if (tsMs !== null) {
            timeText = formatTaiwanTime(tsMs);
          }
        }
        const baseItem = {
          groupId: group.groupId,
          groupLabel: group.label,
          studentNumber: dev.studentNumber,
          slotIndex,
          slotLabel,
          batteryText: alertEval.batteryText,
          timeText,
          reasons: buildInspectionReasons(alertEval),
          isHistoryUnavailable:
            alertEval.history && alertEval.history.status === 'history_unavailable',
        };

        if (alertEval.needsCheck) {
          needsCheckItems.push(baseItem);
        } else if (alertEval.needsDataConfirm) {
          dataConfirmItems.push(baseItem);
        }
      });
    });

    return { needsCheckItems, dataConfirmItems };
  }

  function createInspectionCell(labelText, valueText, extraClass = '', fieldName = '') {
    const cell = document.createElement('div');
    cell.className = extraClass ? `inspection-cell ${extraClass}` : 'inspection-cell';

    const label = document.createElement('span');
    label.className = 'inspection-cell-label';
    label.textContent = labelText;

    const val = document.createElement('span');
    val.className = extraClass.includes('num')
      ? 'inspection-cell-value inspection-num'
      : 'inspection-cell-value';
    if (fieldName) {
      val.dataset.field = fieldName;
    }
    val.textContent = valueText;

    cell.append(label, val);
    return cell;
  }

  function buildInspectionRow(item, listType) {
    const row = document.createElement('article');
    row.className =
      listType === 'data-confirm'
        ? 'inspection-row inspection-row-confirm'
        : 'inspection-row';
    row.dataset.groupId = item.groupId;
    row.dataset.studentNumber = item.studentNumber;
    row.dataset.slotIndex = String(item.slotIndex);
    row.dataset.listType = listType;

    const reasonsCell = document.createElement('div');
    reasonsCell.className = 'inspection-cell inspection-cell-reasons';
    const reasonsLabel = document.createElement('span');
    reasonsLabel.className = 'inspection-cell-label';
    reasonsLabel.textContent = listType === 'data-confirm' ? '待確認原因（非充電異常）' : '警示原因';
    const reasonsWrap = document.createElement('div');
    reasonsWrap.className = 'inspection-reasons';
    reasonsWrap.dataset.field = 'reasons';
    item.reasons.forEach((r) => {
      const badge = document.createElement('span');
      badge.className = `inspection-reason-badge ${r.cls}`;
      badge.textContent = r.text;
      reasonsWrap.append(badge);
    });
    reasonsCell.append(reasonsLabel, reasonsWrap);

    row.append(
      createInspectionCell('平板車', item.groupLabel, '', 'group-label'),
      createInspectionCell('編號', item.studentNumber, 'inspection-cell-num', 'student-number'),
      createInspectionCell('實體槽位', item.slotLabel, '', 'slot-label'),
      createInspectionCell('電量', item.batteryText, 'inspection-cell-num', 'battery-level'),
      createInspectionCell('最後回報（UTC+8）', item.timeText, '', 'last-inventory-at'),
      reasonsCell
    );
    return row;
  }

  function renderInspectionPanel(ids, lists, alertResult) {
    const { needsCheckItems, dataConfirmItems } = lists;
    const { hasHistoryInput, historyIndexValid } = alertResult;

    setText(
      ids.summaryCountsId,
      `待檢查 ${needsCheckItems.length} 部｜資料待確認 ${dataConfirmItems.length} 部`
    );
    setText(ids.needsCheckCountId, `${needsCheckItems.length} 部`);
    setText(ids.dataConfirmCountId, `${dataConfirmItems.length} 部`);

    const noticeEl = document.getElementById(ids.noticeId);
    if (noticeEl) {
      noticeEl.className = 'inspection-notice';
      if (!hasHistoryInput) {
        noticeEl.classList.add('notice-warn');
        noticeEl.textContent =
          'V1 TEST 固定基準時間快照（非即時）：目前僅載入單時點資料，歷史資料不足，尚無法判斷半夜沒充飽／連續低電量（不視為充電正常）。';
      } else if (!historyIndexValid) {
        noticeEl.classList.add('notice-error');
        noticeEl.textContent =
          'V1 TEST 固定基準時間快照（非即時）：歷史輸入格式錯誤或含未知裝置 ID，歷史不可用；以下保留單時點電量／新鮮度清單。';
      } else {
        noticeEl.textContent =
          'V1 TEST 固定基準時間快照（非即時）：已套用獨立虛構歷史測試資料（單車與全校清單均已去重，且與資料待確認清單互斥）。';
      }
    }

    const checkEl = document.getElementById(ids.needsCheckListId);
    if (checkEl) {
      if (needsCheckItems.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'inspection-empty';
        empty.textContent = '目前可判定資料無待檢查項目';
        checkEl.replaceChildren(empty);
      } else {
        const frag = document.createDocumentFragment();
        needsCheckItems.forEach((item) => frag.append(buildInspectionRow(item, 'needs-check')));
        checkEl.replaceChildren(frag);
      }
    }

    const confirmEl = document.getElementById(ids.dataConfirmListId);
    if (confirmEl) {
      if (dataConfirmItems.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'inspection-empty';
        empty.textContent = '目前無資料待確認項目';
        confirmEl.replaceChildren(empty);
      } else {
        const frag = document.createDocumentFragment();
        dataConfirmItems.forEach((item) => frag.append(buildInspectionRow(item, 'data-confirm')));
        confirmEl.replaceChildren(frag);
      }
    }
  }

  function renderOverview(validated, alertResult) {
    const { isLive, refMs, groups, devices, devicesByGroup } = validated;
    const { studentSummary, groupSummaries, hasHistoryInput, historyIndexValid } =
      alertResult;

    syncHistoryTestBanner(alertResult);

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
      isLive
        ? `已載入 Jamf Pro 唯讀同步資料（共 ${devices.length} 部納管設備）。`
        : `已載入本機離線虛構測試資料（${devices.length} 部有效基準設備，未發出網路請求）。`
    );

    setText('metric-cart-count', `${cartGroups.length} 台`);
    setText('metric-entry-count', `${groups.length} 個`);
    setText('metric-student-count', `${studentDevices.length} 部`);
    setText(
      'metric-student-range',
      isLive ? '平板車 1 至 7 總數' : computeStudentRangeText(studentDevices)
    );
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

    setText(
      'overview-history-notice',
      !hasHistoryInput
        ? '目前僅載入單時點基準資料，歷史資料不足，尚無法判斷半夜沒充飽／連續低電量。'
        : !historyIndexValid
        ? '歷史測試輸入格式錯誤或含未知裝置 ID，已全域停用歷史推論（保留單時點電量分級與久未回報判定）。'
        : `已載入獨立虛構歷史測試資料（記憶體內推算，不影響原始 226 部基準）：半夜沒充飽 ${studentSummary.nightAlertCount} 部（已判定 ${studentSummary.nightJudgedCount} 部／未判定 ${studentSummary.nightInsufficientCount + studentSummary.nightUnavailableCount + studentSummary.nightExcludedQualityCount} 部）、連續低電量 ${studentSummary.continuousLowCount} 部（已判定 ${studentSummary.continuousJudgedCount} 部／未判定 ${studentSummary.continuousInsufficientCount + studentSummary.continuousUnavailableCount + studentSummary.continuousExcludedQualityCount} 部）。`
    );
    setText('metric-needs-check', `${studentSummary.needsCheckCount} 部`);
    setText('metric-critical-battery', `${studentSummary.criticalCount} 部`);
    setText('metric-low-battery', `${studentSummary.lowCount} 部`);
    setText('metric-stale-devices', `${studentSummary.staleCount} 部`);
    setText('metric-unknown-noreport', `${studentSummary.unknownOrNoReportCount} 部`);
    setText('metric-data-confirm', `${studentSummary.needsDataConfirmCount} 部`);

    const overviewInspectionLists = collectInspectionLists(
      cartGroups,
      devicesByGroup,
      alertResult
    );
    renderInspectionPanel(
      {
        summaryCountsId: 'overview-inspection-summary-counts',
        noticeId: 'overview-inspection-notice',
        needsCheckCountId: 'overview-needs-check-list-count',
        dataConfirmCountId: 'overview-data-confirm-list-count',
        needsCheckListId: 'overview-needs-check-list',
        dataConfirmListId: 'overview-data-confirm-list',
      },
      overviewInspectionLists,
      alertResult
    );

    const cardsGrid = document.getElementById('group-cards-grid');
    if (cardsGrid) {
      const fragment = document.createDocumentFragment();
      groups.forEach((group) => {
        const list = devicesByGroup.get(group.groupId) || [];
        const gSummary = groupSummaries.get(group.groupId);
        fragment.append(buildGroupCard(group, list, gSummary, hasHistoryInput, historyIndexValid));
      });
      cardsGrid.replaceChildren(fragment);
    }

    const errorPanel = document.getElementById('error-panel');
    if (errorPanel) {
      errorPanel.hidden = true;
    }

    const detailEl = document.getElementById('cart-detail-content');
    if (detailEl) {
      detailEl.hidden = true;
    }

    const adminEl = document.getElementById('admin-detail-content');
    if (adminEl) {
      adminEl.hidden = true;
    }

    const overviewEl = document.getElementById('overview-content');
    if (overviewEl) {
      overviewEl.hidden = false;
    }

    document.title = isLive
      ? '菓林國小平板車電量監控系統｜LIVE'
      : '菓林國小平板車電量監控系統｜V1 TEST';
    document.documentElement.dataset.viewMode = 'overview';
    document.documentElement.dataset.appState = 'ready';
  }

  function renderCartDetail(validated, cartId, alertResult) {
    const { isLive, refMs, groups, devicesByGroup } = validated;
    const group = groups.find((g) => g.groupId === cartId && g.kind === 'cart');
    if (!group) {
      renderError(['找不到指定的平板車群組定義。'], {
        showBackLink: true,
        refMs,
        heading: '無法顯示平板車明細：找不到指定群組',
      });
      return;
    }

    syncHistoryTestBanner(alertResult);
    const groupAlert = alertResult.groupSummaries.get(cartId);

    const rawList = devicesByGroup.get(cartId) || [];
    const sortedDevices = [...rawList].sort(
      (a, b) => Number(a.studentNumber) - Number(b.studentNumber)
    );
    const stats = computeBatteryStats(sortedDevices);

    setText('reference-time-value', formatTaiwanTime(refMs));
    setText(
      'detail-app-status',
      isLive
        ? `已載入 ${group.label} Jamf Pro 唯讀同步資料（共 ${sortedDevices.length} 部）。`
        : `已載入 ${group.label} 離線虛構測試資料（${sortedDevices.length} 部，未發出網路請求）。`
    );

    const heroCard = document.getElementById('cart-detail-header-card');
    if (heroCard) {
      heroCard.style.setProperty('--group-bg', group.color);
    }

    setText('cart-detail-title', group.label);
    setText('cart-detail-range', computeStudentRangeText(sortedDevices));

    const noteEl = document.getElementById('cart-detail-note');
    if (noteEl) {
      if (group.groupId === 'cart-3') {
        noteEl.textContent = `有效基準 ${sortedDevices.length} 部（不含報廢排除候選）`;
        noteEl.hidden = false;
      } else {
        noteEl.textContent = '';
        noteEl.hidden = true;
      }
    }

    setText('detail-avg-battery', stats.averageText);
    setText(
      'detail-avg-battery-sub',
      stats.validCount > 0
        ? `以 ${stats.validCount} 部有效電量計算（含 0% 共 ${stats.zeroBatteryCount} 部）`
        : '無有效電量資料，不以 0 代替未知'
    );
    setText('detail-device-count', `${stats.totalCount} 部`);
    setText('detail-valid-battery', `${stats.validCount} 部`);
    setText(
      'detail-valid-battery-sub',
      `非 null 合法電量（含 0% 共 ${stats.zeroBatteryCount} 部）`
    );
    setText('detail-unknown-battery', `${stats.unknownBatteryCount} 部`);
    setText('detail-no-report-time', `${stats.noReportTimeCount} 部`);
    setText(
      'detail-no-report-time-sub',
      `其中 ${stats.overlapCount} 部與未知電量重疊`
    );

    const { hasHistoryInput, historyIndexValid } = alertResult;
    setText('detail-needs-check', `${groupAlert.needsCheckCount} 部`);
    setText('detail-critical-count', `${groupAlert.criticalCount} 部`);
    setText('detail-low-count', `${groupAlert.lowCount} 部`);
    setText('detail-stale-count', `${groupAlert.staleCount} 部`);
    setText('detail-data-confirm', `${groupAlert.needsDataConfirmCount} 部`);
    setText(
      'detail-night-count',
      !hasHistoryInput
        ? '資料不足'
        : !historyIndexValid
        ? '歷史不可用'
        : groupAlert.nightJudgedCount === 0
        ? groupAlert.nightUnavailableCount > 0
          ? '歷史不可用'
          : '資料不足'
        : `${groupAlert.nightAlertCount} 部`
    );
    setText(
      'detail-continuous-count',
      !hasHistoryInput
        ? '資料不足'
        : !historyIndexValid
        ? '歷史不可用'
        : groupAlert.continuousJudgedCount === 0
        ? groupAlert.continuousUnavailableCount > 0
          ? '歷史不可用'
          : '資料不足'
        : `${groupAlert.continuousLowCount} 部`
    );
    setText(
      'detail-history-notice',
      !hasHistoryInput
        ? '歷史資料不足，尚無法判斷半夜沒充飽／連續低電量。'
        : !historyIndexValid
        ? '整份歷史輸入結構錯誤或含未知裝置 ID，本車已停用歷史推論（保留單時點電量分級與待檢查統計）。'
        : `獨立歷史測試：半夜沒充飽已判定 ${groupAlert.nightJudgedCount} 部（觸發 ${groupAlert.nightAlertCount} 部；不足 ${groupAlert.nightInsufficientCount}、不可用 ${groupAlert.nightUnavailableCount}、待確認排除 ${groupAlert.nightExcludedQualityCount}）；連續低電量已判定 ${groupAlert.continuousJudgedCount} 部（觸發 ${groupAlert.continuousLowCount} 部；不足 ${groupAlert.continuousInsufficientCount}、不可用 ${groupAlert.continuousUnavailableCount}、待確認排除 ${groupAlert.continuousExcludedQualityCount}）。`
    );

    const cartInspectionLists = collectInspectionLists([group], devicesByGroup, alertResult);
    renderInspectionPanel(
      {
        summaryCountsId: 'detail-inspection-summary-counts',
        noticeId: 'detail-inspection-notice',
        needsCheckCountId: 'detail-needs-check-list-count',
        dataConfirmCountId: 'detail-data-confirm-list-count',
        needsCheckListId: 'detail-needs-check-list',
        dataConfirmListId: 'detail-data-confirm-list',
      },
      cartInspectionLists,
      alertResult
    );

    const shelvesContainer = document.getElementById('device-shelves-container');
    if (shelvesContainer) {
      const upperSlice = sortedDevices.slice(0, SHELF_SLOTS);
      const lowerSlice = sortedDevices.slice(SHELF_SLOTS, SHELF_SLOTS * 2);
      const upperMeta = `${upperSlice.length} 台／共 ${SHELF_SLOTS} 格（台灣時間 UTC+8）`;
      const lowerEmpty = SHELF_SLOTS - lowerSlice.length;
      const lowerMeta =
        lowerEmpty > 0
          ? `${lowerSlice.length} 台 ＋ 保留 ${lowerEmpty} 空槽／共 ${SHELF_SLOTS} 格（台灣時間 UTC+8）`
          : `${lowerSlice.length} 台／共 ${SHELF_SLOTS} 格（台灣時間 UTC+8）`;

      const fragment = document.createDocumentFragment();
      fragment.append(
        buildShelfSection('上層（第 1–16 格）', upperMeta, upperSlice, group.color, 1, alertResult),
        buildShelfSection('下層（第 17–32 格）', lowerMeta, lowerSlice, group.color, 17, alertResult)
      );
      shelvesContainer.replaceChildren(fragment);
    }

    const errorPanel = document.getElementById('error-panel');
    if (errorPanel) {
      errorPanel.hidden = true;
    }

    const overviewEl = document.getElementById('overview-content');
    if (overviewEl) {
      overviewEl.hidden = true;
    }

    const adminEl = document.getElementById('admin-detail-content');
    if (adminEl) {
      adminEl.hidden = true;
    }

    const detailEl = document.getElementById('cart-detail-content');
    if (detailEl) {
      detailEl.hidden = false;
    }

    document.title = isLive
      ? `${group.label}｜菓林國小平板車電量監控系統｜LIVE`
      : `${group.label}｜菓林國小平板車電量監控系統｜V1 TEST`;
    document.documentElement.dataset.viewMode = 'cart-detail';
    document.documentElement.dataset.appState = 'ready';
  }

  function renderAdminDetail(validated, alertResult) {
    const { isLive, refMs, groups, devicesByGroup } = validated;
    const group = groups.find((g) => g.groupId === 'admin' && g.kind === 'admin');
    if (!group) {
      renderError(['找不到「行政專用」群組定義。'], {
        showBackLink: true,
        refMs,
        heading: '無法顯示行政專用明細：找不到群組定義',
      });
      return;
    }

    syncHistoryTestBanner(alertResult);
    const adminAlert = alertResult.adminSummary;

    const adminDevices = [...(devicesByGroup.get('admin') || [])].sort((a, b) =>
      a.deviceId < b.deviceId ? -1 : a.deviceId > b.deviceId ? 1 : 0
    );
    const stats = computeBatteryStats(adminDevices);

    setText('reference-time-value', formatTaiwanTime(refMs));
    setText(
      'admin-app-status',
      isLive
        ? `已載入 ${group.label} Jamf Pro 唯讀同步資料（共 ${adminDevices.length} 部）。`
        : `已載入 ${group.label} 離線虛構測試資料（${adminDevices.length} 部，未發出網路請求）。`
    );

    const heroCard = document.getElementById('admin-detail-header-card');
    if (heroCard) {
      heroCard.style.setProperty('--group-bg', group.color);
    }

    setText('admin-detail-title', group.label);
    setText('admin-avg-battery', stats.averageText);
    setText(
      'admin-avg-battery-sub',
      stats.validCount > 0
        ? `以 ${stats.validCount} 部有效電量計算（含 0% 共 ${stats.zeroBatteryCount} 部）`
        : '無有效電量資料，不以 0 代替未知'
    );
    setText('admin-device-count', `${stats.totalCount} 部`);
    setText('admin-valid-battery', `${stats.validCount} 部`);
    setText(
      'admin-valid-battery-sub',
      `非 null 合法電量（含 0% 共 ${stats.zeroBatteryCount} 部）`
    );
    setText('admin-unknown-battery', `${stats.unknownBatteryCount} 部`);
    setText('admin-no-report-time', `${stats.noReportTimeCount} 部`);
    setText(
      'admin-no-report-time-sub',
      `其中 ${stats.overlapCount} 部與未知電量重疊`
    );

    setText('admin-critical-count', `${adminAlert.criticalCount} 部`);
    setText('admin-low-count', `${adminAlert.lowCount} 部`);
    setText('admin-stale-count', `${adminAlert.staleCount} 部`);
    setText('admin-data-confirm', `${adminAlert.needsDataConfirmCount} 部`);

    const rolesContainer = document.getElementById('admin-roles-container');
    if (rolesContainer) {
      const fragment = document.createDocumentFragment();
      ADMIN_ROLE_SECTIONS.forEach((spec) => {
        const roleDevices = adminDevices.filter((d) => d.adminRole === spec.role);
        fragment.append(buildAdminRoleSection(spec, roleDevices, group.color, alertResult));
      });
      rolesContainer.replaceChildren(fragment);
    }

    const errorPanel = document.getElementById('error-panel');
    if (errorPanel) {
      errorPanel.hidden = true;
    }

    const overviewEl = document.getElementById('overview-content');
    if (overviewEl) {
      overviewEl.hidden = true;
    }

    const detailEl = document.getElementById('cart-detail-content');
    if (detailEl) {
      detailEl.hidden = true;
    }

    const adminEl = document.getElementById('admin-detail-content');
    if (adminEl) {
      adminEl.hidden = false;
    }

    document.title = isLive
      ? `${group.label}｜菓林國小平板車電量監控系統｜LIVE`
      : `${group.label}｜菓林國小平板車電量監控系統｜V1 TEST`;
    document.documentElement.dataset.viewMode = 'admin-detail';
    document.documentElement.dataset.appState = 'ready';
  }

  function applyLiveHeaderBadges(options = {}) {
    const { singleGroupLabel = null } = options;
    const statusBadge = document.querySelector('.status-badge');
    if (statusBadge) {
      statusBadge.textContent = 'LIVE｜Jamf Pro 唯讀同步資料';
    }
    const stageBadge = document.querySelector('.stage-badge');
    if (stageBadge) {
      stageBadge.hidden = true;
    }
    const subtitle = document.querySelector('.subtitle');
    if (subtitle) {
      subtitle.textContent = singleGroupLabel || '全校平板車與行政專用設備電量監控總覽';
    }
    const refLabel = document.querySelector('.reference-time-label');
    if (refLabel) {
      refLabel.textContent = '資料快照更新時間（台灣時間 UTC+8）：';
    }
    const refNote = document.querySelector('.reference-time-note');
    if (refNote) {
      refNote.textContent = '定時同步快照（非即時電量）';
    }
    const totalSub = document.querySelector('#overview-content .kpi-card-emphasis .kpi-sub');
    if (totalSub) {
      totalSub.textContent = '7 台車 ＋ 行政專用總數';
    }
    const footerText =
      document.getElementById('footer-status-text') ||
      document.querySelector('.site-footer p:first-child');
    if (footerText) {
      footerText.textContent = '菓林國小平板車電量監控系統（kles-ipad-monitor）｜Jamf Pro 唯讀同步版';
    }
  }

  function renderValidatedDataset(dataset, options = {}) {
    const singleGroupMode = Boolean(options.singleGroupMode);
    const result = validateDataset(dataset, { singleGroupMode });
    if (!result.ok) {
      renderError(result.errors, {
        showBackLink: false,
        refMs: null,
        heading: '無法顯示監控內容：資料未載入或不合法',
      });
      return;
    }

    if (result.isLive) {
      const singleGroupLabel = singleGroupMode ? result.groups[0].label : null;
      applyLiveHeaderBadges({ singleGroupLabel });
    }

    const alertsEngine = globalThis.KLES_ALERTS_ENGINE;
    if (!alertsEngine || typeof alertsEngine.evaluateDatasetAlerts !== 'function') {
      renderError(['找不到電量警示計算模組（public/assets/js/alerts.js）。'], {
        showBackLink: false,
        refMs: result.refMs,
        heading: '無法顯示監控內容：電量警示模組未載入',
      });
      return;
    }

    const alertResult = alertsEngine.evaluateDatasetAlerts(
      result.rawDataset,
      result.isLive ? undefined : globalThis.KLES_MOCK_HISTORY_INPUT
    );
    if (!alertResult || !alertResult.ok) {
      renderError(['電量警示計算模組執行失敗。'], {
        showBackLink: false,
        refMs: result.refMs,
        heading: '無法顯示監控內容：警示計算異常',
      });
      return;
    }

    if (singleGroupMode) {
      const singleGroup = result.groups[0];
      if (singleGroup.kind === 'cart') {
        renderCartDetail(result, singleGroup.groupId, alertResult);
      } else {
        renderAdminDetail(result, alertResult);
      }
      return;
    }

    const route = resolveRoute(window.location.search);
    if (!route.ok) {
      renderError(route.errors, {
        showBackLink: true,
        refMs: result.refMs,
        heading: '無法顯示明細：網址查詢參數無效',
      });
      return;
    }

    if (route.mode === 'cart-detail') {
      renderCartDetail(result, route.cartId, alertResult);
    } else if (route.mode === 'admin-detail') {
      renderAdminDetail(result, alertResult);
    } else {
      renderOverview(result, alertResult);
    }
  }

  function loadSingleViewJson(jsonUrl, onLoaded, onFailed) {
    if (typeof globalThis.KLES_LOAD_SINGLE_VIEW !== 'function') {
      onFailed();
      return;
    }
    globalThis.KLES_LOAD_SINGLE_VIEW(jsonUrl, onLoaded, onFailed);
  }

  function loadLiveSnapshotScript(onDone) {
    if (globalThis.KLES_LIVE_DEVICES_DATA) {
      onDone(true);
      return;
    }
    const script = document.createElement('script');
    script.src = `${LIVE_SNAPSHOT_SCRIPT_URL}?t=${Date.now()}`;
    script.async = false;
    script.onload = () => onDone(Boolean(globalThis.KLES_LIVE_DEVICES_DATA));
    script.onerror = () => onDone(false);
    document.head.appendChild(script);
  }

  function initApp() {
    const viewMode = document.body?.dataset?.viewMode;
    const viewJsonUrl = document.body?.dataset?.viewJson;
    if (viewMode === 'single' && viewJsonUrl) {
      loadSingleViewJson(
        viewJsonUrl,
        (data) => renderValidatedDataset(data, { singleGroupMode: true }),
        () => {
          renderError(['無法讀取群組專屬監控資料檔。'], {
            showBackLink: false,
            refMs: null,
            heading: '無法顯示監控內容：資料載入失敗',
          });
        }
      );
      return;
    }

    const params = new URLSearchParams(window.location.search);
    const forceLive = params.get('mode') === 'live';
    const isFileProtocol = window.location.protocol === 'file:';

    if (globalThis.KLES_LIVE_DEVICES_DATA) {
      renderValidatedDataset(globalThis.KLES_LIVE_DEVICES_DATA);
      return;
    }

    if (!isFileProtocol || forceLive) {
      loadLiveSnapshotScript((loaded) => {
        if (loaded && globalThis.KLES_LIVE_DEVICES_DATA) {
          renderValidatedDataset(globalThis.KLES_LIVE_DEVICES_DATA);
          return;
        }
        if (forceLive) {
          renderError(['無法讀取即時同步資料檔（./assets/js/live-snapshot.js）。'], {
            showBackLink: false,
            refMs: null,
            heading: '無法顯示監控內容：即時資料載入失敗',
          });
          return;
        }
        renderValidatedDataset(globalThis.KLES_MOCK_DEVICES_DATA);
      });
      return;
    }

    renderValidatedDataset(globalThis.KLES_MOCK_DEVICES_DATA);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp, { once: true });
  } else {
    initApp();
  }
})();

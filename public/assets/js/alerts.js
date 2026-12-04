// V1 TEST 離線電量分級與異常警示純計算模組（第 05-04B 步）
// 說明：本模組為純計算、零 I/O、零網路請求之離線邏輯，集中管理門檻常數；
// 門檻設計參考 cagoooo/ipad-battery-monitor（MIT）之公開規格概念，並加入本校保守資料品質保護，
// 由本專案獨立實作（未複製上游程式碼）。
(() => {
  'use strict';

  const TW_OFFSET_MS = 8 * 60 * 60 * 1000;
  const HOUR_MS = 60 * 60 * 1000;
  const DAY_MS = 24 * HOUR_MS;

  const THRESHOLDS = Object.freeze({
    criticalMaxInclusive: 19,
    lowMaxInclusive: 49,
    okMinInclusive: 50,
    staleStrictOverHours: 72,
    historyRetentionDays: 14,
    historyMaxSamples: 80,
    nightStartMinutesTw: 0,
    nightEndExclusiveMinutesTw: 7 * 60 + 30,
    nightLookbackStrictUnderHours: 20,
    nightTargetMinBattery: 80,
    nightRecoveryMinDelta: 2,
    continuousLowMinGapHours: 2,
    continuousLowMaxBatteryExclusive: 50,
    continuousLowToleranceDelta: 2,
  });

  const ISO_UTC_REGEX = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$/;

  function parseIsoUtcMs(value) {
    if (typeof value !== 'string') {
      return null;
    }
    const m = ISO_UTC_REGEX.exec(value);
    if (!m) {
      return null;
    }
    const year = Number(m[1]);
    const month = Number(m[2]);
    const day = Number(m[3]);
    const hour = Number(m[4]);
    const minute = Number(m[5]);
    const second = Number(m[6]);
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

  function formatTwDate(utcMs) {
    const tw = new Date(utcMs + TW_OFFSET_MS);
    const pad2 = (n) => String(n).padStart(2, '0');
    return `${tw.getUTCFullYear()}-${pad2(tw.getUTCMonth() + 1)}-${pad2(tw.getUTCDate())}`;
  }

  function getTwMinutesOfDay(utcMs) {
    const tw = new Date(utcMs + TW_OFFSET_MS);
    return tw.getUTCHours() * 60 + tw.getUTCMinutes() + tw.getUTCSeconds() / 60;
  }

  function isValidBatteryInt(val) {
    return typeof val === 'number' && Number.isInteger(val) && val >= 0 && val <= 100;
  }

  function classifyBatteryTier(batteryLevel, lastInventoryAt) {
    if (lastInventoryAt === null) {
      return {
        tier: 'unreported',
        label: '無回報',
        batteryText: '未知',
      };
    }
    if (batteryLevel === null) {
      return {
        tier: 'unknown',
        label: '未知',
        batteryText: '未知',
      };
    }
    if (batteryLevel <= THRESHOLDS.criticalMaxInclusive) {
      return {
        tier: 'critical',
        label: '電量危險',
        batteryText: `${batteryLevel}%`,
      };
    }
    if (batteryLevel <= THRESHOLDS.lowMaxInclusive) {
      return {
        tier: 'low',
        label: '電量偏低',
        batteryText: `${batteryLevel}%`,
      };
    }
    return {
      tier: 'ok',
      label: '≥50%',
      batteryText: `${batteryLevel}%`,
    };
  }

  function evaluateDeviceFreshness(device, refMs) {
    const isNoReport = device.lastInventoryAt === null;
    const isUnknownBattery = device.batteryLevel === null;
    let lastInventoryMs = null;
    let isStale = false;

    if (!isNoReport) {
      lastInventoryMs = parseIsoUtcMs(device.lastInventoryAt);
      if (lastInventoryMs !== null) {
        isStale = refMs - lastInventoryMs > THRESHOLDS.staleStrictOverHours * HOUR_MS;
      }
    }

    const needsDataConfirm = isNoReport || isUnknownBattery || isStale;
    return {
      isNoReport,
      isUnknownBattery,
      lastInventoryMs,
      isStale,
      needsDataConfirm,
    };
  }

  function evaluateStudentHistory(device, rawSamples, refMs, freshness) {
    if (freshness.needsDataConfirm) {
      return {
        status: 'excluded_data_quality',
        nightAlert: false,
        nightDateTw: null,
        nightStatus: 'excluded_data_quality',
        continuousLowAlert: false,
        continuousLowStatus: 'excluded_data_quality',
        reason: freshness.isStale ? '久未回報舊資料，不推斷歷史警示' : '缺少有效電量或回報時間，不推斷歷史警示',
      };
    }

    if (!Array.isArray(rawSamples) || rawSamples.length === 0) {
      return {
        status: 'insufficient_history',
        nightAlert: false,
        nightDateTw: null,
        nightStatus: 'insufficient',
        continuousLowAlert: false,
        continuousLowStatus: 'insufficient',
        reason: '歷史資料不足／未觀察到符合條件',
      };
    }

    // Validate all samples; any malformed/future/unknown-ID sample rejects this device's history
    const parsed = [];
    for (let i = 0; i < rawSamples.length; i += 1) {
      const s = rawSamples[i];
      if (!s || typeof s !== 'object' || Array.isArray(s)) {
        return {
          status: 'history_unavailable',
          nightAlert: false,
          nightDateTw: null,
          nightStatus: 'unavailable',
          continuousLowAlert: false,
          continuousLowStatus: 'unavailable',
          reason: '歷史不可用（樣本格式錯誤）',
        };
      }
      if (s.deviceId !== undefined && s.deviceId !== device.deviceId) {
        return {
          status: 'history_unavailable',
          nightAlert: false,
          nightDateTw: null,
          nightStatus: 'unavailable',
          continuousLowAlert: false,
          continuousLowStatus: 'unavailable',
          reason: '歷史不可用（設備識別碼不符）',
        };
      }
      const ms = parseIsoUtcMs(s.lastInventoryAt);
      if (ms === null || ms > refMs || !isValidBatteryInt(s.batteryLevel)) {
        return {
          status: 'history_unavailable',
          nightAlert: false,
          nightDateTw: null,
          nightStatus: 'unavailable',
          continuousLowAlert: false,
          continuousLowStatus: 'unavailable',
          reason: '歷史不可用（含非法電量或無效／未來時間）',
        };
      }
      parsed.push({ ms, batteryLevel: s.batteryLevel, lastInventoryAt: s.lastInventoryAt });
    }

    // Sort UTC ascending, deduplicate same timestamp & reject conflicting values
    parsed.sort((a, b) => a.ms - b.ms);
    const deduped = [];
    for (let i = 0; i < parsed.length; i += 1) {
      const cur = parsed[i];
      if (deduped.length > 0 && deduped[deduped.length - 1].ms === cur.ms) {
        if (deduped[deduped.length - 1].batteryLevel !== cur.batteryLevel) {
          return {
            status: 'history_unavailable',
            nightAlert: false,
            nightDateTw: null,
            nightStatus: 'unavailable',
            continuousLowAlert: false,
            continuousLowStatus: 'unavailable',
            reason: '歷史不可用（同時間點電量衝突）',
          };
        }
        continue;
      }
      deduped.push(cur);
    }

    // Retain within 14 days (inclusive) before refMs, then slice last 80 samples
    const minRetentionMs = refMs - THRESHOLDS.historyRetentionDays * DAY_MS;
    const retained = deduped.filter((s) => s.ms >= minRetentionMs && s.ms <= refMs);
    const windowed =
      retained.length > THRESHOLDS.historyMaxSamples
        ? retained.slice(retained.length - THRESHOLDS.historyMaxSamples)
        : retained;

    if (windowed.length === 0) {
      return {
        status: 'insufficient_history',
        nightAlert: false,
        nightDateTw: null,
        nightStatus: 'insufficient',
        continuousLowAlert: false,
        continuousLowStatus: 'insufficient',
        reason: '歷史資料不足／未觀察到符合條件',
      };
    }

    // Last valid sample must match current valid device state
    const lastSample = windowed[windowed.length - 1];
    if (
      lastSample.ms !== freshness.lastInventoryMs ||
      lastSample.batteryLevel !== device.batteryLevel
    ) {
      return {
        status: 'history_unavailable',
        nightAlert: false,
        nightDateTw: null,
        nightStatus: 'unavailable',
        continuousLowAlert: false,
        continuousLowStatus: 'unavailable',
        reason: '歷史不可用（最新歷史樣本與當前狀態不符）',
      };
    }

    // 1. Nighttime not charged: TW 00:00 (incl) to 07:30 (excl), strictly < 20h before refMs
    let nightIdx = -1;
    for (let i = windowed.length - 1; i >= 0; i -= 1) {
      const s = windowed[i];
      const ageMs = refMs - s.ms;
      if (ageMs >= THRESHOLDS.nightLookbackStrictUnderHours * HOUR_MS) {
        break;
      }
      const mins = getTwMinutesOfDay(s.ms);
      if (
        mins >= THRESHOLDS.nightStartMinutesTw &&
        mins < THRESHOLDS.nightEndExclusiveMinutesTw
      ) {
        nightIdx = i;
        break;
      }
    }

    let nightAlert = false;
    let nightDateTw = null;
    let nightStatus = 'insufficient';

    if (nightIdx !== -1 && nightIdx < windowed.length - 1) {
      const nightSample = windowed[nightIdx];
      if (nightSample.batteryLevel >= THRESHOLDS.nightTargetMinBattery) {
        nightStatus = 'not_triggered';
      } else {
        let minSoFar = nightSample.batteryLevel;
        let cleared = false;
        for (let i = nightIdx + 1; i < windowed.length; i += 1) {
          const curBatt = windowed[i].batteryLevel;
          if (
            curBatt >= THRESHOLDS.nightTargetMinBattery ||
            curBatt >= minSoFar + THRESHOLDS.nightRecoveryMinDelta
          ) {
            cleared = true;
            break;
          }
          if (curBatt < minSoFar) {
            minSoFar = curBatt;
          }
        }
        if (cleared) {
          nightStatus = 'not_triggered';
        } else {
          nightAlert = true;
          nightDateTw = formatTwDate(nightSample.ms);
          nightStatus = 'alert';
        }
      }
    }

    // 2. Continuous low battery: latest vs most recent prior sample >= 2h earlier
    let prevLowSample = null;
    const minGapMs = THRESHOLDS.continuousLowMinGapHours * HOUR_MS;
    for (let i = windowed.length - 2; i >= 0; i -= 1) {
      if (lastSample.ms - windowed[i].ms >= minGapMs) {
        prevLowSample = windowed[i];
        break;
      }
    }

    let continuousLowAlert = false;
    let continuousLowStatus = 'insufficient';
    if (prevLowSample !== null) {
      if (
        lastSample.batteryLevel < THRESHOLDS.continuousLowMaxBatteryExclusive &&
        prevLowSample.batteryLevel < THRESHOLDS.continuousLowMaxBatteryExclusive &&
        lastSample.batteryLevel <=
          prevLowSample.batteryLevel + THRESHOLDS.continuousLowToleranceDelta
      ) {
        continuousLowAlert = true;
        continuousLowStatus = 'alert';
      } else {
        continuousLowStatus = 'not_triggered';
      }
    }

    return {
      status: 'evaluated',
      sampleCount: windowed.length,
      nightAlert,
      nightDateTw,
      nightStatus,
      continuousLowAlert,
      continuousLowStatus,
      reason: null,
    };
  }

  function evaluateDevice(device, refMs, kind, historySamples) {
    const battery = classifyBatteryTier(device.batteryLevel, device.lastInventoryAt);
    const freshness = evaluateDeviceFreshness(device, refMs);

    let history = null;
    let needsCheck = false;

    if (kind === 'cart') {
      history = evaluateStudentHistory(device, historySamples, refMs, freshness);
      const hasBatteryIssue = battery.tier === 'critical' || battery.tier === 'low';
      const hasHistoryIssue = history.nightAlert || history.continuousLowAlert;
      needsCheck = !freshness.needsDataConfirm && (hasBatteryIssue || hasHistoryIssue);
    }

    return {
      deviceId: device.deviceId,
      kind,
      batteryTier: battery.tier,
      batteryLabel: battery.label,
      batteryText: battery.batteryText,
      isNoReport: freshness.isNoReport,
      isUnknownBattery: freshness.isUnknownBattery,
      isStale: freshness.isStale,
      needsDataConfirm: freshness.needsDataConfirm,
      history,
      nightAlert: history ? history.nightAlert : false,
      nightDateTw: history ? history.nightDateTw : null,
      continuousLowAlert: history ? history.continuousLowAlert : false,
      needsCheck,
    };
  }

  function buildHistoryIndex(historyInput, validDeviceIds) {
    const map = new Map();
    let globalInvalid = false;

    if (historyInput === undefined || historyInput === null) {
      return { ok: true, isEmpty: true, map };
    }

    const records = Array.isArray(historyInput)
      ? historyInput
      : typeof historyInput === 'object' && Array.isArray(historyInput.records)
        ? historyInput.records
        : null;

    if (records === null) {
      return { ok: false, isEmpty: false, map: new Map(), hadUnknownRecords: false };
    }

    for (let i = 0; i < records.length; i += 1) {
      const rec = records[i];
      if (!rec || typeof rec !== 'object' || Array.isArray(rec)) {
        globalInvalid = true;
        continue;
      }
      const did = rec.deviceId;
      if (typeof did !== 'string' || (validDeviceIds && !validDeviceIds.has(did))) {
        globalInvalid = true;
        continue;
      }
      if (!map.has(did)) {
        map.set(did, []);
      }
      map.get(did).push(rec);
    }

    if (globalInvalid) {
      return { ok: false, isEmpty: false, map: new Map(), hadUnknownRecords: true };
    }

    return { ok: true, isEmpty: records.length === 0, map, hadUnknownRecords: false };
  }

  function summarizeEvaluations(evaluations) {
    let totalCount = 0;
    let studentCount = 0;
    let adminCount = 0;
    let criticalCount = 0;
    let lowCount = 0;
    let okCount = 0;
    let unknownCount = 0;
    let noReportCount = 0;
    let unknownOrNoReportCount = 0;
    let staleCount = 0;
    let needsDataConfirmCount = 0;
    let needsCheckCount = 0;
    let nightAlertCount = 0;
    let continuousLowCount = 0;
    let insufficientHistoryCount = 0;
    let unavailableHistoryCount = 0;
    let nightJudgedCount = 0;
    let nightInsufficientCount = 0;
    let nightUnavailableCount = 0;
    let nightExcludedQualityCount = 0;
    let continuousJudgedCount = 0;
    let continuousInsufficientCount = 0;
    let continuousUnavailableCount = 0;
    let continuousExcludedQualityCount = 0;

    for (let i = 0; i < evaluations.length; i += 1) {
      const ev = evaluations[i];
      totalCount += 1;
      if (ev.kind === 'cart') {
        studentCount += 1;
      } else {
        adminCount += 1;
      }

      if (ev.batteryTier === 'critical') criticalCount += 1;
      else if (ev.batteryTier === 'low') lowCount += 1;
      else if (ev.batteryTier === 'ok') okCount += 1;
      else if (ev.batteryTier === 'unknown') unknownCount += 1;
      else if (ev.batteryTier === 'unreported') noReportCount += 1;

      if (ev.isUnknownBattery || ev.isNoReport) unknownOrNoReportCount += 1;
      if (ev.isStale) staleCount += 1;
      if (ev.needsDataConfirm) needsDataConfirmCount += 1;
      if (ev.needsCheck) needsCheckCount += 1;
      if (ev.nightAlert) nightAlertCount += 1;
      if (ev.continuousLowAlert) continuousLowCount += 1;

      if (ev.kind === 'cart' && ev.history) {
        if (ev.history.nightStatus === 'alert' || ev.history.nightStatus === 'not_triggered') {
          nightJudgedCount += 1;
        } else if (ev.history.nightStatus === 'insufficient') {
          nightInsufficientCount += 1;
        } else if (ev.history.nightStatus === 'unavailable') {
          nightUnavailableCount += 1;
        } else if (ev.history.nightStatus === 'excluded_data_quality') {
          nightExcludedQualityCount += 1;
        }

        if (
          ev.history.continuousLowStatus === 'alert' ||
          ev.history.continuousLowStatus === 'not_triggered'
        ) {
          continuousJudgedCount += 1;
        } else if (ev.history.continuousLowStatus === 'insufficient') {
          continuousInsufficientCount += 1;
        } else if (ev.history.continuousLowStatus === 'unavailable') {
          continuousUnavailableCount += 1;
        } else if (ev.history.continuousLowStatus === 'excluded_data_quality') {
          continuousExcludedQualityCount += 1;
        }

        if (
          ev.history.nightStatus === 'insufficient' ||
          ev.history.continuousLowStatus === 'insufficient'
        ) {
          insufficientHistoryCount += 1;
        }
        if (ev.history.status === 'history_unavailable') {
          unavailableHistoryCount += 1;
        }
      }
    }

    return {
      totalCount,
      studentCount,
      adminCount,
      criticalCount,
      lowCount,
      okCount,
      unknownCount,
      noReportCount,
      unknownOrNoReportCount,
      staleCount,
      needsDataConfirmCount,
      needsCheckCount,
      nightAlertCount,
      continuousLowCount,
      insufficientHistoryCount,
      unavailableHistoryCount,
      nightJudgedCount,
      nightInsufficientCount,
      nightUnavailableCount,
      nightExcludedQualityCount,
      continuousJudgedCount,
      continuousInsufficientCount,
      continuousUnavailableCount,
      continuousExcludedQualityCount,
    };
  }

  function evaluateDatasetAlerts(dataset, historyInput) {
    const refMs = parseIsoUtcMs(dataset.referenceTime);
    if (refMs === null) {
      return { ok: false, error: '基準時間無效，無法計算電量與異常警示。' };
    }

    const groupKindMap = new Map();
    dataset.groups.forEach((g) => groupKindMap.set(g.groupId, g.kind));

    const validIds = new Set(dataset.devices.map((d) => d.deviceId));
    const histIdx = buildHistoryIndex(historyInput, validIds);

    const byDeviceId = new Map();
    const byGroupId = new Map();
    dataset.groups.forEach((g) => byGroupId.set(g.groupId, []));

    const studentEvaluations = [];
    const adminEvaluations = [];

    for (let i = 0; i < dataset.devices.length; i += 1) {
      const dev = dataset.devices[i];
      const kind = groupKindMap.get(dev.groupId);
      let ev;
      if (kind === 'cart' && !histIdx.ok) {
        ev = evaluateDevice(dev, refMs, kind, null);
        ev = Object.freeze({
          ...ev,
          history: {
            status: 'history_unavailable',
            nightAlert: false,
            nightDateTw: null,
            nightStatus: 'unavailable',
            continuousLowAlert: false,
            continuousLowStatus: 'unavailable',
            reason: '整份歷史輸入結構錯誤或含未知裝置 ID，已停用全域歷史推論',
          },
          nightAlert: false,
          nightDateTw: null,
          continuousLowAlert: false,
        });
      } else {
        const samples = histIdx.map.get(dev.deviceId);
        ev = evaluateDevice(dev, refMs, kind, samples);
      }
      byDeviceId.set(dev.deviceId, ev);
      byGroupId.get(dev.groupId).push(ev);
      if (kind === 'cart') {
        studentEvaluations.push(ev);
      } else {
        adminEvaluations.push(ev);
      }
    }

    const groupSummaries = new Map();
    dataset.groups.forEach((g) => {
      groupSummaries.set(g.groupId, summarizeEvaluations(byGroupId.get(g.groupId)));
    });

    return {
      ok: true,
      refMs,
      hasHistoryInput: !histIdx.isEmpty,
      historyIndexValid: histIdx.ok,
      studentSummary: summarizeEvaluations(studentEvaluations),
      adminSummary: summarizeEvaluations(adminEvaluations),
      groupSummaries,
      byDeviceId,
    };
  }

  Object.defineProperty(globalThis, 'KLES_ALERTS_ENGINE', {
    value: Object.freeze({
      THRESHOLDS,
      parseIsoUtcMs,
      formatTwDate,
      classifyBatteryTier,
      evaluateDevice,
      evaluateDatasetAlerts,
      summarizeEvaluations,
    }),
    writable: false,
    enumerable: true,
    configurable: false,
  });
})();

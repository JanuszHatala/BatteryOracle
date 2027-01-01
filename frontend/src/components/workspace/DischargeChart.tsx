import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Card } from '../ui/Card';
import { useTheme } from '../ui/ThemeContext';
import { ZoomIn, ZoomOut, RotateCcw, ChevronLeft, ChevronRight } from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  ReferenceArea
} from 'recharts';

interface DischargePoint {
  timestamp: string | number;
  battery_level: number;
  is_screen_on?: boolean;
}

interface DischargeChartProps {
  data: DischargePoint[];
  title?: string;
  nightStartHour?: number;
  nightEndHour?: number;
  customNightStart?: string | null;
  customNightEnd?: string | null;
  customWindowStart?: string | null;
  customWindowEnd?: string | null;
  activeScope?: string;
  hideNightShadingToggle?: boolean;
}

export const DischargeChart: React.FC<DischargeChartProps> = ({
  data,
  title = 'Discharge Curve & Timeline',
  nightStartHour = 23,
  nightEndHour = 7,
  customNightStart,
  customNightEnd,
  customWindowStart,
  customWindowEnd,
  activeScope = 'all',
  hideNightShadingToggle = false
}) => {
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const [showNightShading, setShowNightShading] = useState(true);
  const [showScreenOffShading, setShowScreenOffShading] = useState(true);
  const [showCustomWindowShading, setShowCustomWindowShading] = useState(true);
  const [zoomRange, setZoomRange] = useState<{ start: number; end: number } | null>(null);
  const [refAreaLeft, setRefAreaLeft] = useState<number | null>(null);
  const [refAreaRight, setRefAreaRight] = useState<number | null>(null);

  useEffect(() => {
    setZoomRange(null);
    setRefAreaLeft(null);
    setRefAreaRight(null);
  }, [data]);

  const parseRangeBounds = (startStr?: string | null, endStr?: string | null) => {
    if (!startStr || !endStr) return null;
    const norm = (v: string) => (v.includes(' ') && !v.includes('T') ? v.replace(' ', 'T') : v);
    const d1 = new Date(norm(startStr));
    const d2 = new Date(norm(endStr));
    const s = d1.getTime();
    const e = d2.getTime();
    if (isNaN(s) || isNaN(e) || e <= s) return null;
    return {
      startMs: s,
      endMs: e,
      startHour: d1.getHours(),
      endHour: d2.getHours(),
      startHhmm: d1.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false }),
      endHhmm: d2.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
    };
  };

  const customBoundsMs = useMemo(
    () => parseRangeBounds(customNightStart, customNightEnd),
    [customNightStart, customNightEnd]
  );

  const customWindowBoundsMs = useMemo(
    () => parseRangeBounds(customWindowStart, customWindowEnd),
    [customWindowStart, customWindowEnd]
  );

  // Determine whether timeline spans multiple calendar days
  const spansMultipleDays = useMemo(() => {
    if (data.length < 2) return false;
    const first = new Date(data[0].timestamp);
    const last = new Date(data[data.length - 1].timestamp);
    if (isNaN(first.getTime()) || isNaN(last.getTime())) return false;
    return (
      first.toDateString() !== last.toDateString() ||
      last.getTime() - first.getTime() > 18 * 3600 * 1000
    );
  }, [data]);

  // Format timestamps with unique point index so ReferenceArea works across multi-day timelines
  const formattedData = useMemo(() => {
    const effStartHour = customBoundsMs ? customBoundsMs.startHour : nightStartHour;
    const effEndHour = customBoundsMs ? customBoundsMs.endHour : nightEndHour;

    return data.map((item, idx) => {
      let displayLabel = `${idx}`;
      let fullLabel = `${item.timestamp}`;
      let hour: number | null = null;
      let pointMs: number | null = null;

      if (typeof item.timestamp === 'string') {
        const d = new Date(item.timestamp);
        if (!isNaN(d.getTime())) {
          pointMs = d.getTime();
          hour = d.getHours();
          const hhmm = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
          const mmdd = `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
          displayLabel = spansMultipleDays ? `${mmdd} ${hhmm}` : hhmm;
          fullLabel = `${d.getFullYear()}-${mmdd} ${hhmm}`;
        } else {
          displayLabel = item.timestamp;
          fullLabel = item.timestamp;
          const m = item.timestamp.match(/(\d{1,2}):\d{2}/);
          if (m) hour = parseInt(m[1], 10);
        }
      } else if (typeof item.timestamp === 'number') {
        const ms = item.timestamp > 1e11 ? item.timestamp : item.timestamp * 1000;
        const d = new Date(ms);
        pointMs = d.getTime();
        hour = d.getHours();
        const hhmm = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
        const mmdd = `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
        displayLabel = spansMultipleDays ? `${mmdd} ${hhmm}` : hhmm;
        fullLabel = `${d.getFullYear()}-${mmdd} ${hhmm}`;
      }

      let isNightWindow = false;
      if (customBoundsMs && pointMs !== null) {
        isNightWindow = pointMs >= customBoundsMs.startMs && pointMs <= customBoundsMs.endMs;
      } else if (hour !== null) {
        if (effStartHour > effEndHour) {
          isNightWindow = hour >= effStartHour || hour < effEndHour;
        } else if (effStartHour < effEndHour) {
          isNightWindow = hour >= effStartHour && hour < effEndHour;
        }
      }

      const isScreenOff = item.is_screen_on === false;
      const isCustomWindow = Boolean(
        customWindowBoundsMs &&
          pointMs !== null &&
          pointMs >= customWindowBoundsMs.startMs &&
          pointMs <= customWindowBoundsMs.endMs
      );

      return {
        ...item,
        idx,
        pointMs,
        displayLabel,
        fullLabel,
        isNightWindow,
        isScreenOff,
        isCustomWindow
      };
    });
  }, [data, nightStartHour, nightEndHour, customBoundsMs, customWindowBoundsMs, spansMultipleDays]);

  // Find contiguous night intervals by unique point index
  const nightBands = useMemo(() => {
    const bands: { startIdx: number; endIdx: number }[] = [];
    let currentStartIdx: number | null = null;

    formattedData.forEach((pt, i) => {
      if (pt.isNightWindow && currentStartIdx === null) {
        currentStartIdx = i;
      } else if (!pt.isNightWindow && currentStartIdx !== null) {
        bands.push({ startIdx: currentStartIdx, endIdx: Math.max(currentStartIdx, i - 1) });
        currentStartIdx = null;
      }
    });

    if (currentStartIdx !== null && formattedData.length > 0) {
      bands.push({ startIdx: currentStartIdx, endIdx: formattedData.length - 1 });
    }

    return bands;
  }, [formattedData]);

  // Find contiguous screen-off intervals by unique point index (used in screen_off scope)
  const screenOffBands = useMemo(() => {
    if (activeScope !== 'screen_off') return [];
    const bands: { startIdx: number; endIdx: number }[] = [];
    let currentStartIdx: number | null = null;

    formattedData.forEach((pt, i) => {
      if (pt.isScreenOff && currentStartIdx === null) {
        currentStartIdx = i;
      } else if (!pt.isScreenOff && currentStartIdx !== null) {
        bands.push({ startIdx: currentStartIdx, endIdx: i });
        currentStartIdx = null;
      }
    });

    if (currentStartIdx !== null && formattedData.length > 0) {
      bands.push({ startIdx: currentStartIdx, endIdx: formattedData.length - 1 });
    }

    return bands;
  }, [formattedData, activeScope]);

  // Find contiguous custom-window interval by unique point index (used in custom scope)
  const customWindowBands = useMemo(() => {
    if (activeScope !== 'custom' || !customWindowBoundsMs) return [];
    const bands: { startIdx: number; endIdx: number }[] = [];
    let currentStartIdx: number | null = null;

    formattedData.forEach((pt, i) => {
      if (pt.isCustomWindow && currentStartIdx === null) {
        currentStartIdx = i;
      } else if (!pt.isCustomWindow && currentStartIdx !== null) {
        bands.push({ startIdx: currentStartIdx, endIdx: Math.max(currentStartIdx, i - 1) });
        currentStartIdx = null;
      }
    });

    if (currentStartIdx !== null && formattedData.length > 0) {
      bands.push({ startIdx: currentStartIdx, endIdx: formattedData.length - 1 });
    }

    return bands;
  }, [formattedData, activeScope, customWindowBoundsMs]);

  const totalPoints = formattedData.length;
  const effectiveStart = zoomRange ? Math.max(0, Math.min(zoomRange.start, Math.max(0, totalPoints - 1))) : 0;
  const effectiveEnd = zoomRange
    ? Math.max(effectiveStart, Math.min(zoomRange.end, Math.max(0, totalPoints - 1)))
    : Math.max(0, totalPoints - 1);
  const isZoomed = zoomRange !== null && (effectiveStart > 0 || effectiveEnd < totalPoints - 1);

  const visibleData = useMemo(
    () => formattedData.slice(effectiveStart, effectiveEnd + 1),
    [formattedData, effectiveStart, effectiveEnd]
  );

  const yDomain: [number, number] = useMemo(() => {
    if (!isZoomed || visibleData.length === 0) return [0, 100];
    let minVal = 100;
    let maxVal = 0;
    for (const pt of visibleData) {
      if (pt.battery_level < minVal) minVal = pt.battery_level;
      if (pt.battery_level > maxVal) maxVal = pt.battery_level;
    }
    const pad = Math.max(3, Math.round((maxVal - minVal) * 0.15));
    let low = Math.max(0, Math.floor((minVal - pad) / 5) * 5);
    let high = Math.min(100, Math.ceil((maxVal + pad) / 5) * 5);
    if (high - low < 10) {
      low = Math.max(0, low - 5);
      high = Math.min(100, low + 10);
      if (high - low < 10) low = Math.max(0, high - 10);
    }
    return [low, high];
  }, [isZoomed, visibleData]);

  const zoomStats = useMemo(() => {
    if (!isZoomed || visibleData.length < 2) return null;
    const first = visibleData[0];
    const last = visibleData[visibleData.length - 1];
    const delta = last.battery_level - first.battery_level;
    const durHrs =
      first.pointMs !== null && last.pointMs !== null && last.pointMs > first.pointMs
        ? (last.pointMs - first.pointMs) / 3_600_000
        : null;
    const rate = durHrs !== null && durHrs > 0.05 && delta < 0 ? Math.abs(delta) / durHrs : null;
    return {
      startLabel: first.displayLabel,
      endLabel: last.displayLabel,
      startPct: first.battery_level,
      endPct: last.battery_level,
      delta,
      durHrs,
      rate
    };
  }, [isZoomed, visibleData]);

  const handleZoomReset = useCallback(() => {
    setZoomRange(null);
    setRefAreaLeft(null);
    setRefAreaRight(null);
  }, []);

  const handleZoomIn = useCallback(() => {
    if (totalPoints < 6) return;
    const span = effectiveEnd - effectiveStart;
    if (span <= 4) return;
    const step = Math.max(1, Math.floor(span * 0.25));
    const nextStart = Math.min(effectiveStart + step, effectiveEnd - 4);
    const nextEnd = Math.max(effectiveEnd - step, nextStart + 4);
    setZoomRange({ start: nextStart, end: nextEnd });
  }, [totalPoints, effectiveStart, effectiveEnd]);

  const handleZoomOut = useCallback(() => {
    if (!isZoomed) return;
    const span = effectiveEnd - effectiveStart;
    const expand = Math.max(2, Math.floor(span * 0.5));
    const nextStart = Math.max(0, effectiveStart - expand);
    const nextEnd = Math.min(totalPoints - 1, effectiveEnd + expand);
    if (nextStart === 0 && nextEnd === totalPoints - 1) {
      setZoomRange(null);
    } else {
      setZoomRange({ start: nextStart, end: nextEnd });
    }
  }, [isZoomed, effectiveStart, effectiveEnd, totalPoints]);

  const handlePan = useCallback(
    (dir: -1 | 1) => {
      if (!isZoomed) return;
      const span = effectiveEnd - effectiveStart;
      const shift = Math.max(1, Math.floor(span * 0.25)) * dir;
      let nextStart = effectiveStart + shift;
      let nextEnd = effectiveEnd + shift;
      if (nextStart < 0) {
        nextStart = 0;
        nextEnd = Math.min(totalPoints - 1, span);
      } else if (nextEnd > totalPoints - 1) {
        nextEnd = totalPoints - 1;
        nextStart = Math.max(0, nextEnd - span);
      }
      setZoomRange({ start: nextStart, end: nextEnd });
    },
    [isZoomed, effectiveStart, effectiveEnd, totalPoints]
  );

  const handleChartMouseDown = useCallback((e: any) => {
    const idx = typeof e?.activeLabel === 'number' ? e.activeLabel : null;
    if (idx !== null) {
      setRefAreaLeft(idx);
      setRefAreaRight(idx);
    }
  }, []);

  const handleChartMouseMove = useCallback(
    (e: any) => {
      if (refAreaLeft === null) return;
      const idx = typeof e?.activeLabel === 'number' ? e.activeLabel : null;
      if (idx !== null) {
        setRefAreaRight(idx);
      }
    },
    [refAreaLeft]
  );

  const commitDragZoom = useCallback(() => {
    if (refAreaLeft !== null && refAreaRight !== null && Math.abs(refAreaRight - refAreaLeft) >= 2) {
      const s = Math.min(refAreaLeft, refAreaRight);
      const e = Math.max(refAreaLeft, refAreaRight);
      setZoomRange({ start: s, end: e });
    }
    setRefAreaLeft(null);
    setRefAreaRight(null);
  }, [refAreaLeft, refAreaRight]);

  const clipBands = useCallback(
    (bands: { startIdx: number; endIdx: number }[]) =>
      bands
        .map((b) => ({
          startIdx: Math.max(b.startIdx, effectiveStart),
          endIdx: Math.min(b.endIdx, effectiveEnd)
        }))
        .filter((b) => b.endIdx >= b.startIdx),
    [effectiveStart, effectiveEnd]
  );

  const visibleNightBands = useMemo(() => clipBands(nightBands), [clipBands, nightBands]);
  const visibleScreenOffBands = useMemo(() => clipBands(screenOffBands), [clipBands, screenOffBands]);
  const visibleCustomWindowBands = useMemo(() => clipBands(customWindowBands), [clipBands, customWindowBands]);

  if (!data || data.length === 0) {
    return (
      <Card className="p-6 text-center text-slate-400 text-sm">
        No discharge curve telemetry available for this report.
      </Card>
    );
  }

  const nightHoursText = customBoundsMs
    ? `${customBoundsMs.startHhmm}–${customBoundsMs.endHhmm}`
    : `${String(nightStartHour).padStart(2, '0')}:00–${String(nightEndHour).padStart(2, '0')}:00`;

  const isScreenOffMode = activeScope === 'screen_off';
  const isCustomMode = activeScope === 'custom' && Boolean(customWindowBoundsMs);
  const focusBand = isCustomMode
    ? customWindowBands[customWindowBands.length - 1]
    : !isScreenOffMode && !hideNightShadingToggle
      ? nightBands[nightBands.length - 1]
      : undefined;
  const isMatchingFocusBand = Boolean(
    focusBand && isZoomed && effectiveStart === focusBand.startIdx && effectiveEnd === focusBand.endIdx
  );
  const zoomBtnClass = isLight
    ? 'p-1 rounded border border-slate-300 bg-white hover:bg-slate-100 text-slate-600 disabled:opacity-35 disabled:cursor-not-allowed transition cursor-pointer'
    : 'p-1 rounded border border-slate-800 bg-slate-900/80 hover:bg-slate-800 text-slate-300 disabled:opacity-35 disabled:cursor-not-allowed transition cursor-pointer';

  return (
    <Card className="p-4 flex flex-col h-[340px] min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2 min-h-7">
        <h3 title={title} className="text-sm font-semibold text-slate-200 truncate min-w-0">{title}</h3>
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400 min-w-0 max-w-full">
          <span className="flex items-center gap-1.5 text-[11px] text-slate-300">
            <span className="w-2.5 h-0.5 bg-indigo-400 inline-block rounded" />
            <span>Battery %</span>
          </span>

          {/* Screen Off mode controls */}
          {isScreenOffMode ? (
            <label
              title="Toggle Screen-Off window shading"
              className={`flex items-center gap-1.5 cursor-pointer select-none transition-colors border px-2 py-0.5 rounded-md text-[11px] ${
              showScreenOffShading
                ? 'bg-sky-950/40 border-sky-500/50 text-sky-200 font-medium'
                : 'bg-slate-900/80 border-slate-800 text-slate-400 hover:text-slate-300'
            }`}>
              <input
                type="checkbox"
                checked={showScreenOffShading}
                onChange={(e) => setShowScreenOffShading(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950 text-sky-500 focus:ring-sky-500 w-3 h-3"
              />
              <span className={`w-2.5 h-2 rounded-xs border inline-block transition-opacity ${
                showScreenOffShading
                  ? 'bg-sky-500/40 border-sky-400/60 opacity-100'
                  : 'bg-slate-700/40 border-slate-600/40 opacity-40'
              }`} />
              <span>Screen-Off Shading</span>
            </label>
          ) : isCustomMode && customWindowBoundsMs ? (
            <label
              title={`Toggle Custom Window shading (${customWindowBoundsMs.startHhmm}–${customWindowBoundsMs.endHhmm})`}
              className={`flex items-center gap-1.5 cursor-pointer select-none transition-colors border px-2 py-0.5 rounded-md text-[11px] ${
              showCustomWindowShading
                ? 'bg-emerald-950/40 border-emerald-500/50 text-emerald-200 font-medium'
                : 'bg-slate-900/80 border-slate-800 text-slate-400 hover:text-slate-300'
            }`}>
              <input
                type="checkbox"
                checked={showCustomWindowShading}
                onChange={(e) => setShowCustomWindowShading(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950 text-emerald-500 focus:ring-emerald-500 w-3 h-3"
              />
              <span className={`w-2.5 h-2 rounded-xs border inline-block transition-opacity ${
                showCustomWindowShading
                  ? 'bg-emerald-500/40 border-emerald-400/60 opacity-100'
                  : 'bg-slate-700/40 border-slate-600/40 opacity-40'
              }`} />
              <span>Custom ({customWindowBoundsMs.startHhmm}–{customWindowBoundsMs.endHhmm})</span>
            </label>
          ) : !hideNightShadingToggle ? (
            /* Night shading toggle for Full Timeline and Custom Window */
            <label
              title={`Toggle Night Window shading (${nightHoursText})`}
              className={`flex items-center gap-1.5 cursor-pointer select-none transition-colors border px-2 py-0.5 rounded-md text-[11px] ${
              showNightShading
                ? 'bg-indigo-950/40 border-indigo-500/50 text-indigo-200 font-medium'
                : 'bg-slate-900/80 border-slate-800 text-slate-400 hover:text-slate-300'
            }`}>
              <input
                type="checkbox"
                checked={showNightShading}
                onChange={(e) => setShowNightShading(e.target.checked)}
                className="rounded border-slate-700 bg-slate-950 text-indigo-500 focus:ring-indigo-500 w-3 h-3"
              />
              <span className={`w-2.5 h-2 rounded-xs border inline-block transition-opacity ${
                showNightShading
                  ? 'bg-indigo-500/40 border-indigo-400/60 opacity-100'
                  : 'bg-slate-700/40 border-slate-600/40 opacity-40'
              }`} />
              <span>Night ({nightHoursText})</span>
            </label>
          ) : null}

          {totalPoints >= 6 && (
            <div className="flex flex-wrap items-center gap-1 max-w-full">
              {focusBand && !isMatchingFocusBand && focusBand.endIdx - focusBand.startIdx >= 2 && (
                <button
                  type="button"
                  onClick={() => setZoomRange({ start: focusBand.startIdx, end: focusBand.endIdx })}
                  title={isCustomMode ? 'Zoom directly to Custom Window' : `Zoom directly to Night Window (${nightHoursText})`}
                  className={`px-2 py-0.5 rounded border text-[11px] font-medium transition cursor-pointer ${
                    isLight
                      ? 'border-indigo-300 bg-indigo-50 hover:bg-indigo-100 text-indigo-700'
                      : 'border-indigo-500/40 bg-indigo-950/50 hover:bg-indigo-900/60 text-indigo-200'
                  }`}
                >
                  {isCustomMode ? 'Zoom Custom' : 'Zoom Night'}
                </button>
              )}
              {isZoomed && (
                <>
                  <button
                    type="button"
                    onClick={() => handlePan(-1)}
                    disabled={effectiveStart <= 0}
                    title="Pan earlier"
                    className={zoomBtnClass}
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handlePan(1)}
                    disabled={effectiveEnd >= totalPoints - 1}
                    title="Pan later"
                    className={zoomBtnClass}
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={handleZoomIn}
                disabled={effectiveEnd - effectiveStart <= 4}
                title="Zoom in"
                className={zoomBtnClass}
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={handleZoomOut}
                disabled={!isZoomed}
                title="Zoom out"
                className={zoomBtnClass}
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              {isZoomed && (
                <button
                  type="button"
                  onClick={handleZoomReset}
                  title="Reset zoom (or double-click chart)"
                  className={zoomBtnClass}
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      {zoomStats && (
        <div
          className={`flex items-center justify-between gap-2 px-2.5 py-1 mb-1.5 rounded-md text-[11px] border ${
            isLight
              ? 'bg-indigo-50/80 border-indigo-200 text-slate-700'
              : 'bg-indigo-950/35 border-indigo-500/30 text-slate-200'
          }`}
        >
          <span className="truncate">
            Zoomed: <strong>{zoomStats.startLabel}</strong> – <strong>{zoomStats.endLabel}</strong>
            {zoomStats.durHrs !== null ? ` (${zoomStats.durHrs.toFixed(1)}h)` : ''} · {zoomStats.startPct}% → {zoomStats.endPct}%
            {' '}({zoomStats.delta > 0 ? `+${zoomStats.delta}%` : `${zoomStats.delta}%`}
            {zoomStats.rate !== null ? ` · ${zoomStats.rate.toFixed(2)}%/hr` : ''})
          </span>
          <button
            type="button"
            onClick={handleZoomReset}
            className="text-indigo-400 hover:text-indigo-300 underline shrink-0 cursor-pointer"
          >
            Reset
          </button>
        </div>
      )}

      <div
        className="flex-1 w-full min-h-0 select-none cursor-crosshair"
        title="Drag across chart to zoom into a time range; double-click to reset"
        onDoubleClick={() => {
          if (isZoomed) handleZoomReset();
        }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={visibleData}
            margin={{ top: 10, right: 10, left: -20, bottom: 0 }}
            onMouseDown={handleChartMouseDown}
            onMouseMove={handleChartMouseMove}
            onMouseUp={commitDragZoom}
            onMouseLeave={() => {
              if (refAreaLeft !== null) commitDragZoom();
            }}
          >
            <CartesianGrid strokeDasharray="3 3" stroke={isLight ? '#e2e8f0' : '#334155'} opacity={0.6} />
            <XAxis
              dataKey="idx"
              type="number"
              domain={[effectiveStart, effectiveEnd]}
              allowDataOverflow
              tickFormatter={(idx: number) => formattedData[Math.round(idx)]?.displayLabel || ''}
              stroke="#64748b"
              fontSize={11}
              tickLine={false}
              minTickGap={28}
            />
            <YAxis
              stroke="#64748b"
              fontSize={11}
              domain={yDomain}
              tickLine={false}
              unit="%"
            />
            <Tooltip
              contentStyle={{
                backgroundColor: isLight ? '#ffffff' : '#0f172a',
                borderColor: isLight ? '#cbd5e1' : '#334155',
                borderRadius: '0.5rem',
                fontSize: '12px',
                color: isLight ? '#0f172a' : '#f8fafc'
              }}
              itemStyle={{ color: isLight ? '#0f172a' : '#f1f5f9' }}
              labelFormatter={(idx: any) => {
                const pt = formattedData[Number(idx)];
                if (!pt) return '';
                const screenTag = pt.isScreenOff ? ' • 📴 Screen Off' : ' • 📱 Screen On';
                const customTag = isCustomMode && pt.isCustomWindow ? ' • ⏱️ Custom Window' : '';
                const nightTag = !isCustomMode && pt.isNightWindow ? ' • 🌙 Night Window' : '';
                return `${pt.fullLabel}${screenTag}${customTag}${nightTag}`;
              }}
              formatter={(val: any) => [`${val}%`, 'Battery Level']}
              labelStyle={{ color: '#94a3b8', marginBottom: '4px' }}
            />

            {/* Screen-Off Shading Bands */}
            {isScreenOffMode && showScreenOffShading &&
              visibleScreenOffBands.map((band, idx) => (
                <ReferenceArea
                  key={`so-${idx}`}
                  x1={band.startIdx}
                  x2={band.endIdx}
                  fill="#0284c7"
                  fillOpacity={0.18}
                  stroke="#38bdf8"
                  strokeOpacity={0.4}
                  strokeDasharray="3 3"
                />
              ))}

            {/* Custom Window Shading Bands */}
            {isCustomMode && showCustomWindowShading &&
              visibleCustomWindowBands.map((band, idx) => (
                <ReferenceArea
                  key={`cw-${idx}`}
                  x1={band.startIdx}
                  x2={band.endIdx}
                  fill="#10b981"
                  fillOpacity={0.22}
                  stroke="#34d399"
                  strokeOpacity={0.55}
                  strokeDasharray="3 3"
                />
              ))}

            {/* Night Shading Bands (hidden in Night Drain, Screen-Off, or Custom Window scope) */}
            {!isScreenOffMode && !isCustomMode && !hideNightShadingToggle && showNightShading &&
              visibleNightBands.map((band, idx) => (
                <ReferenceArea
                  key={`nb-${idx}`}
                  x1={band.startIdx}
                  x2={band.endIdx}
                  fill="#6366f1"
                  fillOpacity={0.22}
                  stroke="#818cf8"
                  strokeOpacity={0.45}
                  strokeDasharray="3 3"
                />
              ))}

            {/* Active Drag-Select Zoom Highlight */}
            {refAreaLeft !== null && refAreaRight !== null && refAreaLeft !== refAreaRight && (
              <ReferenceArea
                x1={Math.min(refAreaLeft, refAreaRight)}
                x2={Math.max(refAreaLeft, refAreaRight)}
                fill="#38bdf8"
                fillOpacity={0.22}
                stroke="#38bdf8"
                strokeOpacity={0.75}
              />
            )}

            <Line
              type="monotone"
              dataKey="battery_level"
              stroke={isScreenOffMode ? '#38bdf8' : '#6366f1'}
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
              activeDot={{ r: 4, fill: isScreenOffMode ? '#7dd3fc' : '#818cf8' }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
};

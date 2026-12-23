import React, { useEffect, useState, useCallback } from 'react';
import { ScopeSelector, AnalysisScope } from './ScopeSelector';
import { KpiGrid } from './KpiGrid';
import { DischargeChart } from './DischargeChart';
import { TopConsumersChart } from './TopConsumersChart';
import { DiagnosisCard } from './DiagnosisCard';
import { ReportDetail, TelemetryResponse, ReportArtifact } from '../../types/api';
import { api } from '../../api/client';
import { Badge } from '../ui/Badge';
import { useDialog } from '../ui/DialogContext';
import { useTimezone } from '../ui/TimezoneContext';
import { formatBugreportTimestamp } from '../../utils/datetime';
import { Smartphone, Calendar, FileText, Cpu, Edit3, AlignLeft, AlertTriangle, Activity, Wifi, Radio, Clock, Battery } from 'lucide-react';
import { EditReportModal } from './EditReportModal';

function parseDeviceInfo(raw?: string | null): {
  model: string;
  build: string | null;
  capacity: string | null;
} {
  if (!raw) return { model: 'Android Device', build: null, capacity: null };
  const parts = raw.split('|').map((p) => p.trim()).filter(Boolean);
  const model = parts[0] || 'Android Device';
  let build: string | null = null;
  let capacity: string | null = null;
  for (const part of parts.slice(1)) {
    const lower = part.toLowerCase();
    if (lower.startsWith('build:')) {
      build = part.slice(6).trim();
    } else if (lower.startsWith('capacity:')) {
      const capStr = part.slice(9).trim();
      const numMatch = capStr.match(/^(\d+)\s*mAh$/i);
      capacity = numMatch ? `${Number(numMatch[1]).toLocaleString()} mAh` : capStr;
    }
  }
  return { model, build, capacity };
}

interface ReportWorkspaceProps {
  report: ReportDetail;
  onRefreshReport: () => void;
  nightStartHour?: number;
  nightEndHour?: number;
  activeScope?: AnalysisScope;
  onScopeChange?: (scope: AnalysisScope) => void;
  onCustomWindowChange?: (start?: string, end?: string) => void;
  onOpenInCanvas?: (artifactId?: number | null) => void;
  artifactRefreshNonce?: number;
}

export const ReportWorkspace: React.FC<ReportWorkspaceProps> = ({
  report,
  onRefreshReport,
  nightStartHour = 23,
  nightEndHour = 7,
  activeScope,
  onScopeChange,
  onCustomWindowChange,
  onOpenInCanvas,
  artifactRefreshNonce = 0
}) => {
  const { showError } = useDialog();
  const { formatDateTime, deviceTimezone } = useTimezone();
  const [internalScope, setInternalScope] = useState<AnalysisScope>('all');
  const scope = activeScope ?? internalScope;
  const setScope = onScopeChange ?? setInternalScope;

  const [customStart, setCustomStart] = useState<string | undefined>(undefined);
  const [customEnd, setCustomEnd] = useState<string | undefined>(undefined);
  const [telemetry, setTelemetry] = useState<TelemetryResponse | null>(null);
  const [isLoadingTelemetry, setIsLoadingTelemetry] = useState(false);
  const [isDiagnosing, setIsDiagnosing] = useState(false);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [artifacts, setArtifacts] = useState<ReportArtifact[]>([]);

  // Restore custom window state per report from localStorage (if saved)
  useEffect(() => {
    try {
      const raw = localStorage.getItem(`battery_oracle_custom_window_${report.id}`);
      if (raw) {
        const parsed = JSON.parse(raw);
        setCustomStart(parsed?.start || undefined);
        setCustomEnd(parsed?.end || undefined);
        return;
      }
    } catch {
      // ignore storage errors
    }
    setCustomStart(undefined);
    setCustomEnd(undefined);
  }, [report.id]);

  // Fetch versioned artifacts for this report (both One-Shot & Interactive)
  useEffect(() => {
    let active = true;
    api.listReportArtifacts(report.id)
      .then((res) => {
        if (active) setArtifacts(res.artifacts || []);
      })
      .catch(() => {
        if (active) setArtifacts([]);
      });
    return () => { active = false; };
  }, [report.id, artifactRefreshNonce]);

  useEffect(() => {
    onCustomWindowChange?.(customStart, customEnd);
  }, [customStart, customEnd, onCustomWindowChange]);

  // Load telemetry when report or scope changes
  const fetchTelemetry = useCallback(async (selectedScope: AnalysisScope, startIso?: string, endIso?: string) => {
    setIsLoadingTelemetry(true);
    try {
      const data = await api.getTelemetry(report.id, selectedScope, startIso, endIso);
      setTelemetry(data);
    } catch (err) {
      console.error('Failed to load telemetry slice:', err);
      showError(err, 'Loading Telemetry Slice');
    } finally {
      setIsLoadingTelemetry(false);
    }
  }, [report.id, showError]);

  useEffect(() => {
    if (scope === 'custom') {
      fetchTelemetry('custom', customStart, customEnd);
    } else {
      fetchTelemetry(scope);
    }
  }, [fetchTelemetry, scope, customStart, customEnd, nightStartHour, nightEndHour]);

  const handleScopeChange = (newScope: AnalysisScope) => {
    if (newScope === 'custom' && !customStart && !customEnd) {
      setCustomStart(telemetry?.session_bounds?.min_time || undefined);
      setCustomEnd(telemetry?.session_bounds?.max_time || undefined);
    }
    setScope(newScope);
  };

  const handleApplyCustomWindow = (startIso: string, endIso: string) => {
    setCustomStart(startIso);
    setCustomEnd(endIso);
    try {
      localStorage.setItem(
        `battery_oracle_custom_window_${report.id}`,
        JSON.stringify({ start: startIso, end: endIso })
      );
    } catch {
      // ignore storage errors
    }
    fetchTelemetry('custom', startIso, endIso);
  };

  const handleSaveNightWindow = async (startIso: string, endIso: string) => {
    try {
      await api.updateReport(report.id, {
        custom_night_start: startIso,
        custom_night_end: endIso
      });
      onRefreshReport();
      await fetchTelemetry(scope, customStart, customEnd);
    } catch (err) {
      showError(err, 'Saving Custom Night Window');
    }
  };

  const handleResetNightWindow = async () => {
    try {
      await api.updateReport(report.id, {
        reset_night_window: true
      });
      onRefreshReport();
      await fetchTelemetry(scope, customStart, customEnd);
    } catch (err) {
      showError(err, 'Resetting Night Window to Auto-Detected Bounds');
    }
  };

  const handleDiagnose = async () => {
    setIsDiagnosing(true);
    try {
      await api.diagnoseReport(
        report.id,
        scope,
        scope === 'custom' ? customStart : undefined,
        scope === 'custom' ? customEnd : undefined
      );
      onRefreshReport();
      await fetchTelemetry(scope, customStart, customEnd);
    } catch (err) {
      console.error('Diagnosis failed:', err);
      showError(err, 'Re-Running AI Diagnosis');
    } finally {
      setIsDiagnosing(false);
    }
  };

  const handleExportMarkdown = () => {
    const url = api.getExportReportUrl(report.id, scope);
    window.open(url, '_blank');
  };

  // Convert timeline to DischargePoint[]
  const dischargeData = (telemetry?.timeline || []).map((t) => ({
    timestamp: t.timestamp,
    battery_level: t.battery_level,
    is_screen_on: t.screen_state === 'on' ? true : (t.screen_state === 'off' ? false : undefined)
  }));

  const topDrainer = telemetry?.components && telemetry.components.length > 0 ? telemetry.components[0] : null;
  const deviceMeta = parseDeviceInfo(report.device_info);

  return (
    <div className="@container space-y-5 pb-12">
      {/* Compact Device Info & Metadata Header Card */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl px-4 py-3 shadow-sm">
        {/* Row 1: Title + Model Chip + Compact Edit/Note Actions */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0 flex-1">
            <div className="w-9 h-9 rounded-lg bg-indigo-600/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400 shrink-0">
              <Smartphone className="w-4 h-4" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  title={`Report ID #${report.id}`}
                  className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-slate-950 text-slate-400 border border-slate-800 shrink-0"
                >
                  #{report.id}
                </span>
                <h1 className="text-base font-semibold text-slate-100 leading-snug break-words">
                  {report.custom_name || report.filename}
                </h1>
                <span className="text-[11px] font-medium px-2 py-0.5 rounded-md bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 whitespace-nowrap">
                  {deviceMeta.model}
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {!report.description && (
              <button
                type="button"
                onClick={() => setIsEditModalOpen(true)}
                className="h-7 px-2 rounded-md text-[11px] font-medium text-indigo-400 hover:bg-indigo-500/10 border border-transparent hover:border-indigo-500/30 transition cursor-pointer"
                title="Add experiment notes"
              >
                + Note
              </button>
            )}
            <button
              type="button"
              onClick={() => setIsEditModalOpen(true)}
              className="h-7 w-7 rounded-md inline-flex items-center justify-center text-slate-400 hover:text-slate-100 bg-slate-800/70 hover:bg-slate-700 border border-slate-700/80 transition cursor-pointer"
              title="Edit report name and notes"
              aria-label="Edit report details"
            >
              <Edit3 className="w-3.5 h-3.5 text-indigo-400" />
            </button>
          </div>
        </div>

        {/* Row 2: Compact Specs, Timestamps & Filename Strip */}
        <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1 mt-2 pt-2 border-t border-slate-800/60 text-[11px] text-slate-400">
          {deviceMeta.build && (
            <span className="inline-flex items-center gap-1">
              <Cpu className="w-3 h-3 text-slate-500" />
              Build {deviceMeta.build}
            </span>
          )}
          {deviceMeta.capacity && (
            <span className="inline-flex items-center gap-1">
              <Battery className="w-3 h-3 text-emerald-400/80" />
              {deviceMeta.capacity}
            </span>
          )}
          {report.timestamp_str && (
            <span className="inline-flex items-center gap-1" title={`Captured: ${formatBugreportTimestamp(report.timestamp_str)}`}>
              <Calendar className="w-3 h-3 text-slate-500" />
              {formatBugreportTimestamp(report.timestamp_str)}
            </span>
          )}
          {report.created_at && (
            <span className="inline-flex items-center gap-1" title={`Imported (${deviceTimezone}): ${formatDateTime(report.created_at, { includeYear: true })}`}>
              <Clock className="w-3 h-3 text-slate-500" />
              Imported {formatDateTime(report.created_at, { includeYear: true })}
            </span>
          )}
          <span className="inline-flex items-center gap-1 text-slate-500 truncate max-w-[220px]" title={report.filename}>
            <FileText className="w-3 h-3 shrink-0" />
            <span className="truncate">{report.filename}</span>
          </span>
        </div>

        {/* Row 3: Notes (only shown when non-empty) */}
        {report.description && (
          <div className="mt-2 pt-2 border-t border-slate-800/60 flex items-start gap-2 text-xs text-slate-300">
            <AlignLeft className="w-3.5 h-3.5 text-indigo-400 shrink-0 mt-0.5" />
            <div className="flex-1 min-w-0 leading-relaxed italic text-slate-200">
              {report.description}
            </div>
            <button
              type="button"
              onClick={() => setIsEditModalOpen(true)}
              className="text-slate-500 hover:text-indigo-400 p-0.5 transition-colors shrink-0 cursor-pointer"
              title="Edit notes"
            >
              <Edit3 className="w-3 h-3" />
            </button>
          </div>
        )}
      </div>

      {/* Scope Selector */}
      <ScopeSelector
        currentScope={scope}
        onSelectScope={handleScopeChange}
        isLoading={isLoadingTelemetry}
        nightBounds={telemetry?.night_bounds}
        sessionBounds={telemetry?.session_bounds}
        customStart={customStart}
        customEnd={customEnd}
        onApplyCustomWindow={handleApplyCustomWindow}
        onSaveNightWindow={handleSaveNightWindow}
        onResetNightWindow={handleResetNightWindow}
      />

      {/* Data Integrity Warning (Stats Reset / Accounting Gap) */}
      {telemetry?.data_integrity_warning && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 flex items-start gap-2.5 text-xs text-amber-200">
          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
          <div className="leading-relaxed">
            <span className="font-semibold text-amber-300">
              {telemetry.window_forensics?.stats_reset_detected ? 'Post-Charge Stats Reset: ' : 'Partial Power Breakdown: '}
            </span>
            {telemetry.data_integrity_warning}
          </div>
        </div>
      )}

      {/* KPI Cards Grid */}
      {telemetry?.kpis ? (
        <KpiGrid
          kpis={telemetry.kpis}
          topConsumer={topDrainer}
          topConsumerUnit={telemetry?.window_forensics?.components_metric || 'mah'}
        />
      ) : (
        <div className="p-4 bg-slate-900/40 border border-slate-800 rounded-lg text-center text-sm text-slate-500">
          Loading KPI telemetry metrics...
        </div>
      )}

      {/* Standby Forensics Strip (Battery History 100% Window Rollups) */}
      {telemetry?.window_forensics && (
        telemetry.window_forensics.cpu_awake_pct != null ||
        telemetry.window_forensics.wifi_wakeups_total != null ||
        telemetry.window_forensics.wifi_unattributed_pct != null
      ) && (
        <div className="grid grid-cols-1 @[380px]:grid-cols-2 @[760px]:grid-cols-4 gap-2.5">
          <div
            className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 flex items-center justify-between gap-2"
            title={
              telemetry.window_forensics.cpu_awake_pct != null
                ? `CPU Awake: ${telemetry.window_forensics.cpu_awake_pct}% (${((telemetry.window_forensics.cpu_awake_minutes ?? 0) / 60).toFixed(1)} hrs / ${telemetry.window_forensics.cpu_awake_minutes ?? 0} mins)`
                : 'CPU Awake: N/A'
            }
          >
            <div className="flex items-center gap-2 min-w-0">
              <Activity className={`w-3.5 h-3.5 shrink-0 ${
                (telemetry.window_forensics.cpu_awake_pct ?? 0) > 25 && (scope === 'night' || scope === 'screen_off')
                  ? 'text-amber-400'
                  : 'text-emerald-400'
              }`} />
              <div className="min-w-0">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">CPU Awake</div>
                <div className="text-xs font-semibold text-slate-100 truncate">
                  {telemetry.window_forensics.cpu_awake_pct != null
                    ? `${telemetry.window_forensics.cpu_awake_pct}% (${((telemetry.window_forensics.cpu_awake_minutes ?? 0) / 60).toFixed(1)}h)`
                    : 'N/A'}
                </div>
              </div>
            </div>
          </div>

          <div
            className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 flex items-center justify-between gap-2"
            title={[
              ...(telemetry.window_forensics.top_wake_reasons?.slice(0, 3).map((r) => `${r.reason} (${r.count}x)`) || []),
              ...(telemetry.window_forensics.wifi_connected_pct != null
                ? [`Wi-Fi ON: ${telemetry.window_forensics.wifi_on_pct ?? 0}% (Connected: ${telemetry.window_forensics.wifi_connected_pct}%)`]
                : []),
              ...(telemetry.window_forensics.wifi_multicast_pct != null && telemetry.window_forensics.wifi_multicast_pct >= 25
                ? [`Wi-Fi Multicast Lock Held: ${telemetry.window_forensics.wifi_multicast_pct}% (${telemetry.window_forensics.wifi_multicast_minutes ?? 0}m)`]
                : []),
              ...(telemetry.window_forensics.wifi_multicast_locks_held?.length
                ? [`Multicast Lock Holders: ${telemetry.window_forensics.wifi_multicast_locks_held.map((l) => `${l.friendly} (${l.tag})`).join(', ')}`]
                : []),
              ...(telemetry.window_forensics.wlan_rx_wake_reasons?.total_rx_data_wake
                ? [`WLAN RX Wakes: ${telemetry.window_forensics.wlan_rx_wake_reasons.broadcast_multicast_pct}% broadcast/multicast (${telemetry.window_forensics.wlan_rx_wake_reasons.total_rx_data_wake.toLocaleString()} total)`]
                : []),
            ].join('\n') || undefined}
          >
            <div className="flex items-center gap-2 min-w-0">
              <Wifi className={`w-3.5 h-3.5 shrink-0 ${
                (telemetry.window_forensics.wifi_wakeups_per_hr ?? 0) >= 100 ? 'text-rose-400' : 'text-cyan-400'
              }`} />
              <div className="min-w-0">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">
                  {(telemetry.window_forensics.wifi_multicast_pct ?? 0) >= 25
                    ? `Wi-Fi Wakes · Mcast ${telemetry.window_forensics.wifi_multicast_pct}%`
                    : 'Wi-Fi Wakes · Aborts'}
                </div>
                <div className="text-xs font-semibold text-slate-100 truncate">
                  {telemetry.window_forensics.wifi_wakeups_per_hr != null
                    ? `${telemetry.window_forensics.wifi_wakeups_per_hr}/hr · ${telemetry.window_forensics.suspend_aborts_total ?? 0} aborts`
                    : 'N/A'}
                </div>
              </div>
            </div>
          </div>

          <div
            className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 flex items-center justify-between gap-2"
            title={
              (telemetry.window_forensics.cellular_off_pct ?? 0) >= 25
                ? `Cellular radio OFF (Airplane / SIM off): ${telemetry.window_forensics.cellular_off_pct}% (${telemetry.window_forensics.cellular_off_minutes ?? 0}m)`
                  + (telemetry.window_forensics.cell_high_tx_suppressed_count
                    ? ` · ${telemetry.window_forensics.cell_high_tx_suppressed_count} cell-TX artifacts suppressed while off`
                    : '')
                : undefined
            }
          >
            <div className="flex items-center gap-2 min-w-0">
              <Radio className="w-3.5 h-3.5 text-purple-400 shrink-0" />
              <div className="min-w-0">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">
                  {(telemetry.window_forensics.cellular_off_pct ?? 0) >= 25
                    ? 'Coulomb · Cell Radio'
                    : telemetry.window_forensics.coulomb_drop_mah != null
                    ? 'Coulomb · Cell TX'
                    : 'Cellular High-TX'}
                </div>
                <div className="text-xs font-semibold text-slate-100 truncate">
                  {(telemetry.window_forensics.cellular_off_pct ?? 0) >= 25
                    ? `${telemetry.window_forensics.coulomb_drop_mah != null ? `${telemetry.window_forensics.coulomb_drop_mah} mAh · ` : ''}Cell OFF ${telemetry.window_forensics.cellular_off_pct}%`
                    : telemetry.window_forensics.coulomb_drop_mah != null
                    ? `${telemetry.window_forensics.coulomb_drop_mah} mAh · ${telemetry.window_forensics.cell_high_tx_count ?? 0} tx`
                    : `${telemetry.window_forensics.cell_high_tx_count ?? 0} events`}
                </div>
              </div>
            </div>
          </div>

          <div
            className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 flex items-center justify-between gap-2"
            title={
              telemetry.window_forensics.wifi_unattributed_pct != null
                ? `Unattributed Wi-Fi wakes (empty [] bracket): ${telemetry.window_forensics.wifi_unattributed_pct}% (${telemetry.window_forensics.wifi_unattributed_count?.toLocaleString()} wakes)`
                : 'Unattributed Wi-Fi: N/A'
            }
          >
            <div className="flex items-center gap-2 min-w-0">
              <Wifi className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
              <div className="min-w-0">
                <div className="text-[10px] uppercase tracking-wider text-slate-400">Unattributed Wifi []</div>
                <div className="text-xs font-semibold text-slate-100 truncate">
                  {telemetry.window_forensics.wifi_unattributed_pct != null
                    ? `${telemetry.window_forensics.wifi_unattributed_pct}% (${telemetry.window_forensics.wifi_unattributed_count?.toLocaleString()})`
                    : 'N/A'}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Charts Grid: Discharge curve + Top energy drainers */}
      <div className="grid grid-cols-1 @[760px]:grid-cols-2 gap-4 @[640px]:gap-6">
        <DischargeChart
          data={dischargeData}
          nightStartHour={nightStartHour}
          nightEndHour={nightEndHour}
          customNightStart={telemetry?.night_bounds?.start || report.custom_night_start || null}
          customNightEnd={telemetry?.night_bounds?.end || report.custom_night_end || null}
          customWindowStart={scope === 'custom' ? (customStart || telemetry?.kpis?.start_time || null) : null}
          customWindowEnd={scope === 'custom' ? (customEnd || telemetry?.kpis?.end_time || null) : null}
          activeScope={scope}
        />
        <TopConsumersChart
          consumers={telemetry?.components || []}
          metric={telemetry?.window_forensics?.components_metric || 'mah'}
          statsResetWarning={
            telemetry?.window_forensics?.stats_reset_detected
              ? (telemetry?.data_integrity_warning || 'Android reset batterystats power counters after charging.')
              : null
          }
        />
      </div>

      {/* AI Diagnostic Summary Card */}
      <DiagnosisCard
        reportId={report.id}
        artifacts={artifacts}
        diagnosisMarkdown={
          report.analyses?.[scope]?.text ||
          (scope === 'all' ? report.initial_analysis : undefined)
        }
        analysisMode={report.analyses?.[scope]?.mode}
        artifactId={report.analyses?.[scope]?.artifact_id}
        artifactVersion={report.analyses?.[scope]?.version}
        isDiagnosing={isDiagnosing}
        onDiagnose={handleDiagnose}
        onExportMarkdown={handleExportMarkdown}
        onOpenInCanvas={onOpenInCanvas}
        onArtifactsChanged={onRefreshReport}
        scope={scope}
      />

      {/* Edit Report Name & Description Modal */}
      <EditReportModal
        isOpen={isEditModalOpen}
        onClose={() => setIsEditModalOpen(false)}
        report={report}
        onSaved={onRefreshReport}
      />
    </div>
  );
};

import React, { useState, useRef, useEffect, useCallback } from 'react';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Badge } from '../ui/Badge';
import { api } from '../../api/client';
import { AdbDeviceInfo, ReportDetail, UploadProgressEvent } from '../../types/api';
import {
  UploadCloud,
  FileArchive,
  AlertTriangle,
  Loader2,
  Globe,
  Terminal,
  CheckCircle2,
  Circle,
  Sparkles,
  RefreshCw,
  Usb,
  Smartphone
} from 'lucide-react';

interface UploadModalProps {
  isOpen: boolean;
  onClose: () => void;
  onUploadSuccess: (report: ReportDetail, autoDiagnosed: boolean) => void;
  defaultTimezone?: string;
  activeDeviceKey?: string;
  autoDiagnoseDefault?: boolean;
  onAutoDiagnoseChange?: (enabled: boolean) => void;
}

type ModalState = 'idle' | 'uploading' | 'completed' | 'error';

interface PhaseDef {
  id: string;
  label: string;
}

export const UploadModal: React.FC<UploadModalProps> = ({
  isOpen,
  onClose,
  onUploadSuccess,
  defaultTimezone = 'Europe/Warsaw',
  activeDeviceKey,
  autoDiagnoseDefault = false,
  onAutoDiagnoseChange
}) => {
  const [file, setFile] = useState<File | null>(null);
  const [reportName, setReportName] = useState<string>('');
  const [autoDiagnose, setAutoDiagnose] = useState(autoDiagnoseDefault);

  const [importMode, setImportMode] = useState<'upload' | 'adb'>('upload');
  const [adbDevices, setAdbDevices] = useState<AdbDeviceInfo[]>([]);
  const [selectedSerial, setSelectedSerial] = useState<string>('');
  const [checkingAdb, setCheckingAdb] = useState(false);
  const [adbFilename, setAdbFilename] = useState<string | null>(null);
  const [adbSizeMb, setAdbSizeMb] = useState<number | null>(null);
  const [activeCaptureJobId, setActiveCaptureJobId] = useState<string | null>(null);
  const [completedReport, setCompletedReport] = useState<ReportDetail | null>(null);
  const adbPollTimerRef = useRef<number | null>(null);
  const completionTimerRef = useRef<number | null>(null);
  const completionDispatchedRef = useRef(false);
  const onUploadSuccessRef = useRef(onUploadSuccess);
  const onCloseRef = useRef(onClose);
  const autoDiagnoseRef = useRef(autoDiagnose);
  onUploadSuccessRef.current = onUploadSuccess;
  onCloseRef.current = onClose;
  autoDiagnoseRef.current = autoDiagnose;

  const [modalState, setModalState] = useState<ModalState>('idle');
  const [currentPhase, setCurrentPhase] = useState<string>('unpacking');
  const [progress, setProgress] = useState<number>(0);
  const [phaseMessage, setPhaseMessage] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  const stopAdbPoll = useCallback(() => {
    if (adbPollTimerRef.current !== null) {
      window.clearInterval(adbPollTimerRef.current);
      adbPollTimerRef.current = null;
    }
  }, []);

  const checkAdbConnection = useCallback(async (attachRunning = false) => {
    setCheckingAdb(true);
    try {
      const st = await api.getAdbStatus(false);
      const online = (st?.devices || []).filter((d) => d.state === 'device');
      setAdbDevices(online);
      if (online.length > 0) {
        setSelectedSerial((prev) => (prev && online.some((d) => d.serial === prev) ? prev : online[0].serial));
        if (!file) {
          setImportMode('adb');
        }
      } else {
        setSelectedSerial('');
        setImportMode('upload');
      }
      if (attachRunning && st?.capture_job?.active) {
        setActiveCaptureJobId(st.capture_job.job_id || 'attached');
        setImportMode('adb');
        setModalState('uploading');
        setProgress(st.capture_job.pct || 2);
        setCurrentPhase(st.capture_job.phase || 'capturing');
        setPhaseMessage(st.capture_job.stage || 'Capturing bugreport on device...');
        setAdbFilename(st.capture_job.filename || null);
        setAdbSizeMb(st.capture_job.size_mb ?? null);
      }
    } catch {
      setAdbDevices([]);
    } finally {
      setCheckingAdb(false);
    }
  }, [file]);

  useEffect(() => {
    if (isOpen) {
      setAutoDiagnose(autoDiagnoseDefault);
      checkAdbConnection(true);
    } else {
      stopAdbPoll();
    }
  }, [isOpen, autoDiagnoseDefault, checkAdbConnection, stopAdbPoll]);

  useEffect(() => () => stopAdbPoll(), [stopAdbPoll]);

  const handleToggleAutoDiagnose = (checked: boolean) => {
    setAutoDiagnose(checked);
    if (onAutoDiagnoseChange) {
      onAutoDiagnoseChange(checked);
    }
  };

  const resetUploadState = useCallback(() => {
    stopAdbPoll();
    if (completionTimerRef.current !== null) {
      window.clearTimeout(completionTimerRef.current);
      completionTimerRef.current = null;
    }
    completionDispatchedRef.current = false;
    setActiveCaptureJobId(null);
    setCompletedReport(null);
    setModalState('idle');
    setProgress(0);
    setCurrentPhase(importMode === 'adb' ? 'capturing' : 'unpacking');
    setPhaseMessage('');
    setAdbFilename(null);
    setAdbSizeMb(null);
    setError(null);
  }, [importMode, stopAdbPoll]);

  const finishAndOpenReport = useCallback(
    (reportToOpen: ReportDetail | null) => {
      if (completionDispatchedRef.current) return;
      completionDispatchedRef.current = true;
      if (completionTimerRef.current !== null) {
        window.clearTimeout(completionTimerRef.current);
        completionTimerRef.current = null;
      }
      const diagnosed = autoDiagnoseRef.current;
      setFile(null);
      setReportName('');
      resetUploadState();
      if (reportToOpen) {
        onUploadSuccessRef.current(reportToOpen, diagnosed);
      }
      onCloseRef.current();
    },
    [resetUploadState]
  );

  const handleModalClose = () => {
    if (modalState === 'uploading') return;
    if (modalState === 'completed' && completedReport) {
      finishAndOpenReport(completedReport);
      return;
    }
    stopAdbPoll();
    resetUploadState();
    setFile(null);
    setReportName('');
    onClose();
  };

  const deriveDefaultReportName = (f: File) =>
    f.name.replace(/\.(zip|txt)$/i, '');

  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      setDragActive(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      const dropped = e.dataTransfer.files[0];
      if (dropped.name.endsWith('.zip') || dropped.name.endsWith('.txt')) {
        setFile(dropped);
        setReportName(deriveDefaultReportName(dropped));
        setError(null);
      } else {
        setError('Please drop a valid Android bugreport archive (.zip) or text file (.txt).');
      }
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const selected = e.target.files[0];
      setFile(selected);
      setReportName(deriveDefaultReportName(selected));
      setError(null);
    }
  };

  const handleCancel = () => {
    if (importMode === 'adb') {
      stopAdbPoll();
      resetUploadState();
      onClose();
      return;
    }
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    resetUploadState();
  };

  useEffect(() => {
    if (!isOpen || importMode !== 'adb' || modalState !== 'uploading' || !activeCaptureJobId) {
      stopAdbPoll();
      return;
    }

    let cancelled = false;
    let inFlight = false;

    const pollOnce = async () => {
      if (inFlight || cancelled) return;
      inFlight = true;
      try {
        const st = await api.getAdbStatus(false);
        if (cancelled) return;
        const job = st?.capture_job;
        if (!job || !job.job_id) return;
        if (activeCaptureJobId !== 'attached' && job.job_id !== activeCaptureJobId) {
          return;
        }
        if (typeof job.pct === 'number') {
          setProgress(job.pct);
        }
        if (job.phase) {
          setCurrentPhase(job.phase);
        }
        if (job.stage) {
          setPhaseMessage(job.stage);
        }
        if (job.filename) {
          setAdbFilename(job.filename);
        }
        if (typeof job.size_mb === 'number') {
          setAdbSizeMb(job.size_mb);
        }

        if (!job.active) {
          stopAdbPoll();
          if (job.error) {
            setModalState('error');
            setError(job.error);
          } else if (job.report_id) {
            // Fetch full report BEFORE switching modalState to 'completed',
            // otherwise the modalState dependency triggers cleanup and sets cancelled = true.
            try {
              const rep = await api.getReport(job.report_id);
              if (cancelled) return;
              completionDispatchedRef.current = false;
              setCompletedReport(rep);
              setCurrentPhase('completed');
              setProgress(100);
              setPhaseMessage('Import complete!');
              setModalState('completed');
            } catch (err: any) {
              if (cancelled) return;
              setModalState('error');
              setError(err?.message || 'Captured bugreport, but failed to load report details.');
            }
          } else {
            setModalState('error');
            setError('ADB capture finished without a report ID.');
          }
        }
      } catch {
        // transient poll error; retry on next tick
      } finally {
        inFlight = false;
      }
    };

    pollOnce();
    adbPollTimerRef.current = window.setInterval(pollOnce, 1000);
    return () => {
      cancelled = true;
      stopAdbPoll();
    };
  }, [isOpen, importMode, modalState, activeCaptureJobId, stopAdbPoll]);

  // Auto-open the imported report shortly after reaching completed state (decoupled from poll cleanup).
  useEffect(() => {
    if (!isOpen || modalState !== 'completed' || !completedReport) {
      return;
    }
    completionTimerRef.current = window.setTimeout(() => {
      finishAndOpenReport(completedReport);
    }, 600);
    return () => {
      if (completionTimerRef.current !== null) {
        window.clearTimeout(completionTimerRef.current);
        completionTimerRef.current = null;
      }
    };
  }, [isOpen, modalState, completedReport, finishAndOpenReport]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (importMode === 'adb') {
      if (adbDevices.length === 0) {
        setError('No ADB device connected.');
        return;
      }
      setActiveCaptureJobId(null);
      setModalState('uploading');
      setProgress(2);
      setCurrentPhase('capturing');
      setPhaseMessage('Starting bugreport capture on device (0%)...');
      setAdbFilename(null);
      setAdbSizeMb(null);
      setError(null);
      try {
        const job = await api.startAdbBugreportCapture({
          device_key: activeDeviceKey || undefined,
          serial: selectedSerial || undefined,
          custom_name: reportName.trim() || undefined,
          auto_diagnose: autoDiagnose
        });
        if (typeof job.pct === 'number') setProgress(job.pct);
        if (job.phase) setCurrentPhase(job.phase);
        if (job.stage) setPhaseMessage(job.stage);
        setActiveCaptureJobId(job.job_id || 'attached');
      } catch (err: any) {
        setModalState('error');
        setError(err?.message || 'Failed to start ADB bugreport capture.');
      }
      return;
    }

    if (!file) {
      setError('Please select a bugreport file to upload.');
      return;
    }

    setModalState('uploading');
    setProgress(5);
    setCurrentPhase('unpacking');
    setPhaseMessage('Preparing upload...');
    setError(null);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const report = await api.uploadReportStream(
        file,
        autoDiagnose,
        undefined,
        (event: UploadProgressEvent) => {
          if (event.phase) {
            setCurrentPhase(event.phase);
          }
          if (typeof event.progress === 'number') {
            setProgress(event.progress);
          }
          if (event.message) {
            setPhaseMessage(event.message);
          }
        },
        controller.signal,
        reportName
      );

      completionDispatchedRef.current = false;
      setCompletedReport(report);
      setModalState('completed');
      setProgress(100);
      setPhaseMessage('Import complete!');
    } catch (err: any) {
      if (err.name === 'AbortError' || err.message?.includes('aborted')) {
        resetUploadState();
        return;
      }
      setModalState('error');
      setError(err.message || 'Failed to upload bugreport.');
    } finally {
      abortControllerRef.current = null;
    }
  };

  // Phase steps definition based on importMode and autoDiagnose choice
  const phases: PhaseDef[] = [
    ...(importMode === 'adb'
      ? [
          { id: 'capturing', label: 'Capturing bugreport on device via ADB' },
          { id: 'pulling', label: 'Pulling bugreport archive over ADB' }
        ]
      : []),
    { id: 'unpacking', label: 'Unpacking bugreport archive' },
    { id: 'telemetry', label: 'Extracting system UIDs & batterystats' },
    { id: 'history', label: 'Parsing battery discharge timeline' },
    ...(autoDiagnose ? [{ id: 'ai_diagnose', label: 'Generating AI diagnostic plan' }] : []),
    { id: 'saving', label: 'Saving report to database' }
  ];

  const phaseOrder = [
    ...(importMode === 'adb' ? ['capturing', 'pulling'] : []),
    'unpacking',
    'telemetry',
    'history',
    ...(autoDiagnose ? ['ai_diagnose'] : []),
    'saving',
    'completed'
  ];

  const getStepStatus = (stepId: string) => {
    if (modalState === 'completed') return 'completed';
    const currentIdx = phaseOrder.indexOf(currentPhase);
    const stepIdx = phaseOrder.indexOf(stepId);

    if (modalState === 'error') {
      if (currentIdx === stepIdx) return 'error';
      return stepIdx < currentIdx ? 'completed' : 'pending';
    }

    if (stepIdx < currentIdx) return 'completed';
    if (stepIdx === currentIdx) return 'active';
    return 'pending';
  };

  const modalTitle =
    modalState === 'uploading'
      ? 'Importing Android Bugreport'
      : modalState === 'completed'
      ? 'Import Complete'
      : modalState === 'error'
      ? 'Import Failed'
      : 'Import Android Bugreport';

  const selectedAdbDevice = adbDevices.find((d) => d.serial === selectedSerial) || adbDevices[0] || null;

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleModalClose}
      title={modalTitle}
      maxWidth="lg"
      preventClose={modalState === 'uploading'}
      closeOnBackdropClick={false}
      closeOnEscape={modalState !== 'uploading'}
    >
      {modalState === 'idle' ? (
        <form onSubmit={handleSubmit} className="space-y-5">
          {/* Source Toggle when ADB is connected */}
          {adbDevices.length > 0 && (
            <div className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-slate-950/70 border border-slate-800">
              <button
                type="button"
                onClick={() => { setImportMode('adb'); setError(null); }}
                className={`flex items-center justify-center gap-2 py-2 px-3 rounded-lg text-xs font-semibold transition cursor-pointer ${
                  importMode === 'adb'
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/40 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200 border border-transparent'
                }`}
              >
                <span className="w-2 h-2 rounded-full bg-emerald-400 shrink-0" />
                <Usb className="w-3.5 h-3.5 shrink-0" />
                <span>Capture via ADB</span>
              </button>
              <button
                type="button"
                onClick={() => { setImportMode('upload'); setError(null); }}
                className={`flex items-center justify-center gap-2 py-2 px-3 rounded-lg text-xs font-semibold transition cursor-pointer ${
                  importMode === 'upload'
                    ? 'bg-indigo-500/15 text-indigo-300 border border-indigo-500/40 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200 border border-transparent'
                }`}
              >
                <UploadCloud className="w-3.5 h-3.5 shrink-0" />
                <span>Upload ZIP / TXT</span>
              </button>
            </div>
          )}

          {importMode === 'adb' && adbDevices.length > 0 ? (
            <>
              {/* Connected ADB Device Card */}
              <div className="rounded-xl border border-emerald-500/35 bg-emerald-950/15 p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div className="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
                      <Smartphone className="w-5 h-5" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-slate-100 truncate">
                        {selectedAdbDevice?.model || 'Android Device'}
                      </div>
                      <div className="text-xs font-mono text-emerald-300/90 truncate">
                        {selectedAdbDevice?.serial} · {selectedAdbDevice?.is_wireless ? 'Wireless ADB' : 'USB ADB'}
                      </div>
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => checkAdbConnection(false)}
                    disabled={checkingAdb}
                    title="Re-check connected ADB devices"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${checkingAdb ? 'animate-spin' : ''}`} />
                  </Button>
                </div>

                {adbDevices.length > 1 && (
                  <div className="space-y-1">
                    <label className="text-[11px] font-medium text-slate-400">Target ADB Device</label>
                    <select
                      value={selectedSerial}
                      onChange={(e) => setSelectedSerial(e.target.value)}
                      className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100"
                    >
                      {adbDevices.map((d) => (
                        <option key={d.serial} value={d.serial}>
                          {d.model ? `${d.model} (${d.serial})` : d.serial}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Captures a fresh bugreport archive directly from the connected device into your <code className="text-emerald-300 font-mono">bugreports/</code> folder and imports it with full progress tracking.
                </p>
              </div>

              {/* Optional Custom Report Name */}
              <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 space-y-1.5">
                <div className="h-5 flex items-center justify-between">
                  <label className="text-xs font-medium text-slate-300">
                    Report Name (optional)
                  </label>
                  <span className="text-[11px] text-slate-500">
                    Leave blank for auto-naming (Day N - YYYYMMDDHHMM)
                  </span>
                </div>
                <Input
                  value={reportName}
                  onChange={(e) => setReportName(e.target.value)}
                  placeholder="Auto-named if left blank..."
                  className="text-xs font-mono"
                />
              </div>
            </>
          ) : (
            <>
              {/* Dropzone */}
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-all ${
                  dragActive
                    ? 'border-emerald-500 bg-emerald-950/20'
                    : file
                    ? 'border-emerald-600/60 bg-slate-950/40'
                    : 'border-slate-800 hover:border-slate-700 bg-slate-950/20'
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".zip,.txt"
                  onChange={handleFileChange}
                  className="hidden"
                />

                <div className="flex flex-col items-center justify-center gap-3">
                  {file ? (
                    <>
                      <div className="w-12 h-12 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
                        <FileArchive className="w-6 h-6" />
                      </div>
                      <div>
                        <p className="text-sm font-semibold text-slate-100">{file.name}</p>
                        <p className="text-xs text-slate-400">{(file.size / (1024 * 1024)).toFixed(1)} MB</p>
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="w-12 h-12 rounded-xl bg-slate-800 flex items-center justify-center text-slate-400">
                        <UploadCloud className="w-6 h-6" />
                      </div>
                      <div>
                        <p className="text-sm font-medium text-slate-200">
                          Drag and drop your <code className="text-emerald-400 bg-emerald-950/50 px-1 py-0.5 rounded">bugreport-*.zip</code> here
                        </p>
                        <p className="text-xs text-slate-500 mt-1">or click to browse files from your computer (200MB max • ZIP, TXT)</p>
                      </div>
                    </>
                  )}
                </div>
              </div>

              {/* Report Name (visible once a file is selected) */}
              {file && (
                <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 space-y-1.5">
                  <div className="h-5 flex items-center justify-between">
                    <label className="text-xs font-medium text-slate-300">
                      Report Name
                    </label>
                    <span className="text-[11px] text-slate-500">
                      Auto-assigned from filename (editable)
                    </span>
                  </div>
                  <Input
                    value={reportName}
                    onChange={(e) => setReportName(e.target.value)}
                    placeholder={deriveDefaultReportName(file)}
                    className="text-xs font-mono"
                  />
                </div>
              )}
            </>
          )}

          {/* Options & Read-Only Timezone Info */}
          <div className="space-y-3 bg-slate-950/40 border border-slate-800/80 rounded-xl p-4">
            <div className="flex items-center justify-between border-b border-slate-800/60 pb-2.5">
              <span className="text-xs font-medium text-slate-400 flex items-center gap-1.5">
                <Globe className="w-3.5 h-3.5 text-indigo-400" />
                Configured Device Timezone (from Settings DB)
              </span>
              <Badge variant="scope" className="font-mono text-xs">
                {defaultTimezone}
              </Badge>
            </div>

            <label className="flex items-center gap-2.5 cursor-pointer pt-1">
              <input
                type="checkbox"
                checked={autoDiagnose}
                onChange={(e) => handleToggleAutoDiagnose(e.target.checked)}
                className="rounded border-slate-700 text-emerald-600 focus:ring-emerald-500 bg-slate-900"
              />
              <span className="text-xs text-slate-300 select-none">
                Generate AI diagnostic plan immediately upon import
              </span>
            </label>
          </div>

          {/* ADB Tip (only in file upload mode when no ADB device is active) */}
          {importMode === 'upload' && (
            <div className="p-3 bg-slate-900/70 border border-slate-800 rounded-xl text-xs text-slate-400 flex items-center gap-2">
              <Terminal className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>
                Tip: Connect Wireless/USB ADB in the Device Advisor to capture bugreports directly, or run <code className="bg-slate-950 px-1.5 py-0.5 rounded text-emerald-300 font-mono">adb bugreport bugreport.zip</code>.
              </span>
            </div>
          )}

          {error && (
            <div className="p-3 bg-rose-950/50 border border-rose-800/60 rounded-xl text-xs text-rose-300 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 text-rose-400 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {/* Submit Buttons */}
          <div className="flex items-center justify-end gap-3 pt-2">
            <Button type="button" variant="ghost" size="sm" onClick={handleModalClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={importMode === 'adb' ? adbDevices.length === 0 : !file}
            >
              <span>{importMode === 'adb' ? 'Capture & Import via ADB' : 'Import Bugreport'}</span>
            </Button>
          </div>
        </form>
      ) : (
        /* In-Progress / Completed / Error Dedicated View */
        <div className="space-y-6 py-1">
          {/* File / Device Header Card */}
          <div className="flex items-center justify-between bg-slate-950/50 border border-slate-800/80 rounded-xl p-4">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-10 h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
                {importMode === 'adb' ? <Usb className="w-5 h-5" /> : <FileArchive className="w-5 h-5" />}
              </div>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-slate-100 truncate">
                  {importMode === 'adb'
                    ? (adbFilename || selectedAdbDevice?.model || selectedAdbDevice?.serial || 'Live ADB Capture')
                    : file?.name}
                </p>
                <p className="text-xs text-slate-400">
                  {importMode === 'adb'
                    ? (adbSizeMb ? `${adbSizeMb} MB · ${selectedAdbDevice?.serial || 'ADB'}` : `Live ADB capture · ${selectedAdbDevice?.serial || ''}`)
                    : `${file ? (file.size / (1024 * 1024)).toFixed(1) : 0} MB`}
                </p>
              </div>
            </div>

            {autoDiagnose && (
              <Badge variant="scope" className="flex items-center gap-1 font-sans text-xs shrink-0">
                <Sparkles className="w-3 h-3 text-indigo-400" />
                AI Diagnostic
              </Badge>
            )}
          </div>

          {/* Progress Bar & Status Text */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs font-medium">
              <span className="text-slate-300">
                {modalState === 'error'
                  ? 'Import encountered an error'
                  : modalState === 'completed'
                  ? 'Import complete!'
                  : phaseMessage || 'Processing telemetry...'}
              </span>
              <span className="font-mono text-emerald-400 font-semibold">{progress}%</span>
            </div>

            <div className="h-2.5 w-full bg-slate-800/80 rounded-full overflow-hidden p-0.5 border border-slate-700/50">
              <div
                className={`h-full rounded-full transition-all duration-300 ease-out ${
                  modalState === 'error'
                    ? 'bg-rose-500'
                    : modalState === 'completed'
                    ? 'bg-emerald-500'
                    : 'bg-gradient-to-r from-emerald-500 to-indigo-500'
                }`}
                style={{ width: `${Math.max(5, Math.min(100, progress))}%` }}
              />
            </div>
          </div>

          {/* Phase Steps Checklist */}
          <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 space-y-3">
            <div className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">
              Import Pipeline
            </div>
            {phases.map((phase) => {
              const status = getStepStatus(phase.id);
              return (
                <div key={phase.id} className="flex items-center gap-3 text-xs">
                  {status === 'completed' ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                  ) : status === 'active' ? (
                    <Loader2 className="w-4 h-4 text-indigo-400 animate-spin shrink-0" />
                  ) : status === 'error' ? (
                    <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
                  ) : (
                    <Circle className="w-4 h-4 text-slate-600 shrink-0" />
                  )}

                  <span
                    className={`transition-colors ${
                      status === 'completed'
                        ? 'text-slate-300 font-medium'
                        : status === 'active'
                        ? 'text-slate-100 font-semibold'
                        : status === 'error'
                        ? 'text-rose-300 font-medium'
                        : 'text-slate-500'
                    }`}
                  >
                    {phase.label}
                  </span>
                </div>
              );
            })}
          </div>

          {/* Error Message */}
          {modalState === 'error' && error && (
            <div className="p-3 bg-rose-950/50 border border-rose-800/60 rounded-xl text-xs text-rose-300 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 text-rose-400 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {/* Actions */}
          <div className="flex items-center justify-end gap-3 pt-2">
            {modalState === 'uploading' && (
              <Button type="button" variant="ghost" size="sm" onClick={handleCancel}>
                Cancel
              </Button>
            )}

            {modalState === 'error' && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                onClick={resetUploadState}
                className="flex items-center gap-1.5"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Try Again</span>
              </Button>
            )}

            {modalState === 'completed' && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                onClick={() => finishAndOpenReport(completedReport)}
                className="flex items-center gap-1.5"
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>{completedReport ? 'Ready! Open Report' : 'Done · Close'}</span>
              </Button>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
};

import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  BatteryCharging,
  Bell,
  Mic,
  MicOff,
  Power,
  Radio,
  RefreshCw,
  Vibrate,
  Wifi,
  WifiOff,
  Zap,
} from 'lucide-react';
import { apiFetch } from '../services/api';
import { startBrowserMicRecording, type AudioRecorderHandle } from '../services/audioCapture';
import { useWebSocketChannel } from '../hooks/useWebSocket';
import { AppTopBar } from '../components/AppTopBar';
import type { WearableDevice } from '../types';

const LED_STYLE: Record<string, { bg: string; label: string; pulse?: boolean }> = {
  GREEN: { bg: 'bg-emerald-400 shadow-[0_0_16px_#34d399]', label: 'Green · Connected & Ready' },
  BLUE: { bg: 'bg-sky-400 shadow-[0_0_16px_#38bdf8]', label: 'Blue · Recording' },
  BLINKING_BLUE: { bg: 'bg-sky-400 shadow-[0_0_16px_#38bdf8]', label: 'Blinking Blue · Transmitting Audio', pulse: true },
  YELLOW: { bg: 'bg-amber-400 shadow-[0_0_16px_#fbbf24]', label: 'Yellow · Processing' },
  PURPLE: { bg: 'bg-purple-400 shadow-[0_0_16px_#c084fc]', label: 'Purple · Important Notification', pulse: true },
  RED: { bg: 'bg-red-500 shadow-[0_0_16px_#ef4444]', label: 'Red · Error or Disconnected' },
  WHITE: { bg: 'bg-slate-100 shadow-[0_0_14px_#f8fafc]', label: 'White · Charging' },
  OFF: { bg: 'bg-slate-700', label: 'Off · Powered Down' },
};

const VIBRATION_LABELS: Record<string, string> = {
  ONE_SHORT: '1 Short · Order Acknowledgement',
  TWO_SHORT: '2 Short · Order Ready',
  ONE_LONG: '1 Long · Important Alert',
  THREE_SHORT: '3 Short · Connection Issue',
};

export function WearableSimulatorApp() {
  const qc = useQueryClient();
  const [selectedCode, setSelectedCode] = useState('NEU-001');
  const [poweredOn, setPoweredOn] = useState(true);
  const [vibrating, setVibrating] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [isPaused, setIsPaused] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [waveBars, setWaveBars] = useState<number[]>(Array(20).fill(0.05));
  const [dspMethod, setDspMethod] = useState<'spectral_gate_vad' | 'none'>('spectral_gate_vad');
  const [benchResult, setBenchResult] = useState<any>(null);
  const [distanceProfile, setDistanceProfile] = useState('0.5m · Moderate Dining Room');
  const recorderRef = useRef<AudioRecorderHandle | null>(null);

  const devicesQ = useQuery({ queryKey: ['devices'], queryFn: () => apiFetch<WearableDevice[]>('/api/devices') });
  const logsQ = useQuery({
    queryKey: ['device-logs', selectedCode],
    queryFn: () => apiFetch<any[]>(`/api/devices/${selectedCode}/logs`),
  });

  const device = useMemo(
    () => (devicesQ.data || []).find((d) => d.device_code === selectedCode) || (devicesQ.data || [])[0] || null,
    [devicesQ.data, selectedCode]
  );

  const ws = useWebSocketChannel(
    'device',
    (msg) => {
      qc.invalidateQueries({ queryKey: ['devices'] });
      qc.invalidateQueries({ queryKey: ['device-logs', selectedCode] });
      if (msg.data?.vibration_pattern) {
        triggerVibrationAnim();
      }
    },
    `device_code=${selectedCode}`
  );

  function triggerVibrationAnim() {
    setVibrating(true);
    window.setTimeout(() => setVibrating(false), 850);
  }

  async function emitEvent(
    eventType: string,
    overrides: {
      connection_status?: string;
      led_state?: string;
      battery_percent?: number;
      is_charging?: boolean;
      vibration_pattern?: string;
      payload?: Record<string, any>;
    } = {}
  ) {
    if (!device) return;
    await apiFetch(`/api/devices/${device.device_code}/event`, {
      method: 'POST',
      body: JSON.stringify({
        device_code: device.device_code,
        event_type: eventType,
        ...overrides,
      }),
    });
    if (overrides.vibration_pattern) triggerVibrationAnim();
    await qc.invalidateQueries({ queryKey: ['devices'] });
    await qc.invalidateQueries({ queryKey: ['device-logs', selectedCode] });
  }

  async function handleStartMic() {
    try {
      const handle = await startBrowserMicRecording((lvl, bars) => {
        setMicLevel(lvl);
        setWaveBars(bars);
      });
      recorderRef.current = handle;
      setIsRecording(true);
      setIsPaused(false);
      await emitEvent('RECORDING_STARTED', { connection_status: 'RECORDING', led_state: 'BLUE' });
    } catch (err: any) {
      await emitEvent('MIC_PERMISSION_ERROR', {
        connection_status: 'ERROR',
        led_state: 'RED',
        vibration_pattern: 'THREE_SHORT',
        payload: { error: err.message },
      });
    }
  }

  async function handleStopMic(cancel = false) {
    setIsRecording(false);
    setIsPaused(false);
    if (!recorderRef.current) return;
    if (cancel) {
      recorderRef.current.cancel();
      recorderRef.current = null;
      await emitEvent('RECORDING_CANCELLED', { connection_status: 'CONNECTED', led_state: 'GREEN' });
      return;
    }
    const { wavBlob } = await recorderRef.current.stop();
    recorderRef.current = null;
    await emitEvent('AUDIO_TRANSMITTING', { connection_status: 'TRANSMITTING', led_state: 'BLINKING_BLUE' });

    const fd = new FormData();
    fd.append('file', wavBlob, 'wearable_sim.wav');
    fd.append('noise_suppression_method', dspMethod);
    fd.append('input_source', `wearable_sim_${selectedCode}`);
    fd.append('run_stt', 'true');
    const res = await apiFetch('/api/audio/process', { method: 'POST', body: fd });
    setBenchResult(res);
    await emitEvent('AUDIO_PROCESSED', {
      connection_status: 'CONNECTED',
      led_state: 'GREEN',
      vibration_pattern: 'ONE_SHORT',
      payload: { duration_ms: res.duration_ms, latency_ms: res.processing_latency_ms },
    });
  }

  useEffect(() => {
    return () => {
      recorderRef.current?.cancel();
    };
  }, []);

  const ledMeta = LED_STYLE[poweredOn ? device?.led_state || 'OFF' : 'OFF'] || LED_STYLE.OFF;

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-page)]">
      <AppTopBar
        title="NEUAURA One Wearable Simulator"
        subtitle={`Protocol WS: ${ws.status} · Hardware Target: ESP32-S3 Dual-MEMS`}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Realistic Physical Badge Representation */}
        <section className="lg:col-span-5 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 flex flex-col items-center gap-5">
          <div className="w-full flex items-center justify-between gap-2">
            <select
              aria-label="Select simulated device"
              value={selectedCode}
              onChange={(e) => setSelectedCode(e.target.value)}
              className="px-3 py-1.5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)] text-xs font-semibold"
            >
              {(devicesQ.data || []).map((d) => (
                <option key={d.id} value={d.device_code}>
                  {d.device_code} · {d.name}
                </option>
              ))}
            </select>
            <span className="text-[11px] font-mono text-[var(--text-muted)]">
              FW {device?.firmware_version || '1.0.0-sim'}
            </span>
          </div>

          {/* 60x40mm Graphite Chest Badge */}
          <div
            className={`relative w-56 h-80 rounded-[28px] bg-[#16191D] text-slate-100 p-5 flex flex-col justify-between shadow-2xl border border-slate-700/80 transition ${
              vibrating ? 'animate-vibrate ring-4 ring-purple-400/50' : ''
            }`}
          >
            {/* Dual front-facing MEMS microphone openings */}
            <div className="flex items-center justify-between px-4 pt-1">
              <div className="flex flex-col items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-full bg-slate-900 border border-slate-600" />
                <span className="text-[9px] tracking-widest text-slate-400">MIC L</span>
              </div>
              <div className="text-[10px] font-bold tracking-[0.22em] text-slate-300">NEUAURA</div>
              <div className="flex flex-col items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-full bg-slate-900 border border-slate-600" />
                <span className="text-[9px] tracking-widest text-slate-400">MIC R</span>
              </div>
            </div>

            {/* Horizontal RGB LED Strip */}
            <div className="space-y-1.5 text-center">
              <div
                aria-label={`Wearable LED state: ${ledMeta.label}`}
                className={`h-2.5 w-32 mx-auto rounded-full transition-all ${ledMeta.bg} ${
                  ledMeta.pulse ? 'animate-pulse' : ''
                }`}
              />
              <div className="text-[10px] text-slate-400">{ledMeta.label}</div>
            </div>

            {/* Central Physical Multifunction Button */}
            <div className="flex flex-col items-center gap-2">
              <button
                type="button"
                disabled={!poweredOn}
                onClick={() => (isRecording ? handleStopMic(false) : handleStartMic())}
                aria-label={isRecording ? 'Press multifunction button to stop recording' : 'Press multifunction button to start recording'}
                className={`w-20 h-20 rounded-full border-4 transition flex flex-col items-center justify-center gap-1 ${
                  isRecording
                    ? 'border-sky-400 bg-sky-500/20 text-sky-300'
                    : 'border-slate-600 bg-slate-800 hover:border-[#14B8A6] text-slate-200 disabled:opacity-40'
                }`}
              >
                {isRecording ? <MicOff className="w-6 h-6" /> : <Mic className="w-6 h-6" />}
                <span className="text-[9px] font-semibold uppercase tracking-wider">
                  {isRecording ? 'Stop' : 'Hold/Tap'}
                </span>
              </button>
              <div className="text-[10px] text-slate-400 font-mono">
                {device?.device_code || 'NEU-001'} · {poweredOn ? device?.connection_status : 'POWER_OFF'}
              </div>
            </div>

            {/* Bottom Battery & Audio Level */}
            <div className="space-y-1.5">
              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-[#14B8A6] transition-all"
                  style={{ width: `${Math.round(micLevel * 100)}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-[10px] text-slate-400">
                <span className="inline-flex items-center gap-1">
                  <BatteryCharging className="w-3 h-3 text-emerald-400" aria-hidden="true" />
                  {device?.battery_percent ?? 94}%
                </span>
                <span>{device?.assigned_waiter_name || 'Unpaired'}</span>
              </div>
            </div>
          </div>

          {device?.last_vibration && (
            <div className="w-full p-3 rounded-xl bg-[var(--bg-secondary)] text-xs flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 font-medium">
                <Vibrate className="w-4 h-4 text-purple-500" aria-hidden="true" />
                Last Haptic: {VIBRATION_LABELS[device.last_vibration] || device.last_vibration}
              </span>
              {device.last_notification && (
                <span className="text-[var(--text-muted)] truncate max-w-[180px]">{device.last_notification}</span>
              )}
            </div>
          )}
        </section>

        {/* Right Column: Controls, Audio DSP Lab & Event Log */}
        <div className="lg:col-span-7 space-y-5">
          {/* Device & Network Simulation Controls */}
          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
            <h2 className="text-base font-semibold m-0">Hardware State & Fault Simulation</h2>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <button
                type="button"
                onClick={() => {
                  const next = !poweredOn;
                  setPoweredOn(next);
                  emitEvent(next ? 'POWER_ON' : 'POWER_OFF', {
                    connection_status: next ? 'CONNECTED' : 'DISCONNECTED',
                    led_state: next ? 'GREEN' : 'OFF',
                  });
                }}
                className="p-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
              >
                <Power className="w-3.5 h-3.5" aria-hidden="true" /> {poweredOn ? 'Power Off' : 'Power On'}
              </button>

              <button
                type="button"
                onClick={() =>
                  emitEvent('WIFI_CONNECTED', { connection_status: 'CONNECTED', led_state: 'GREEN' })
                }
                className="p-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
              >
                <Wifi className="w-3.5 h-3.5 text-emerald-600" aria-hidden="true" /> Wi-Fi Connect
              </button>

              <button
                type="button"
                onClick={() =>
                  emitEvent('WIFI_DISCONNECTED', {
                    connection_status: 'DISCONNECTED',
                    led_state: 'RED',
                    vibration_pattern: 'THREE_SHORT',
                  })
                }
                className="p-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
              >
                <WifiOff className="w-3.5 h-3.5 text-red-600" aria-hidden="true" /> Wi-Fi Drop
              </button>

              <button
                type="button"
                onClick={() =>
                  emitEvent('LOW_BATTERY', { battery_percent: 12, led_state: 'RED', vibration_pattern: 'ONE_LONG' })
                }
                className="p-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
              >
                <Zap className="w-3.5 h-3.5 text-amber-600" aria-hidden="true" /> Low Battery (12%)
              </button>

              <button
                type="button"
                onClick={() =>
                  emitEvent('CHARGING', { is_charging: true, battery_percent: 98, led_state: 'WHITE' })
                }
                className="p-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
              >
                <BatteryCharging className="w-3.5 h-3.5" aria-hidden="true" /> Charging (White)
              </button>

              <button
                type="button"
                onClick={() =>
                  emitEvent('ORDER_READY_SIM', {
                    led_state: 'PURPLE',
                    vibration_pattern: 'TWO_SHORT',
                    payload: { message: 'Simulated Kitchen Ready Alert' },
                  })
                }
                className="p-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
              >
                <Bell className="w-3.5 h-3.5 text-purple-600" aria-hidden="true" /> Kitchen Ready Alert
              </button>

              <button
                type="button"
                onClick={() => {
                  if (isRecording) {
                    setIsPaused((p) => !p);
                    emitEvent(isPaused ? 'RECORDING_RESUMED' : 'RECORDING_PAUSED', {
                      led_state: isPaused ? 'BLUE' : 'YELLOW',
                    });
                  }
                }}
                className="p-2.5 rounded-xl border border-[var(--border-subtle)] text-xs font-medium inline-flex items-center gap-1.5"
              >
                <Radio className="w-3.5 h-3.5" aria-hidden="true" /> {isPaused ? 'Resume Rec' : 'Pause Rec'}
              </button>

              <button
                type="button"
                onClick={() =>
                  isRecording
                    ? handleStopMic(true)
                    : emitEvent('AUDIO_TX_FAILED', {
                        connection_status: 'ERROR',
                        led_state: 'RED',
                        vibration_pattern: 'THREE_SHORT',
                      })
                }
                className="p-2.5 rounded-xl border border-red-500/30 text-red-600 text-xs font-medium"
              >
                {isRecording ? 'Cancel Rec' : 'Sim TX Failure'}
              </button>
            </div>
          </section>

          {/* Audio Capture, Noise Suppression & Benchmarking Interface */}
          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold m-0 flex items-center gap-2">
                <Activity className="w-4 h-4 text-[#0F766E]" aria-hidden="true" /> Audio DSP & Noise Suppression Lab
              </h2>
              <div className="flex gap-2">
                <select
                  aria-label="Noise suppression method"
                  value={dspMethod}
                  onChange={(e) => setDspMethod(e.target.value as any)}
                  className="text-xs px-2 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                >
                  <option value="spectral_gate_vad">Spectral Gate + VAD</option>
                  <option value="none">Raw (No Suppression)</option>
                </select>
                <select
                  aria-label="Benchmarking distance and noise condition"
                  value={distanceProfile}
                  onChange={(e) => setDistanceProfile(e.target.value)}
                  className="text-xs px-2 py-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-page)]"
                >
                  <option>0.5m · Quiet Booth</option>
                  <option>0.5m · Moderate Dining Room</option>
                  <option>1.2m · High Ambient Clatter</option>
                </select>
              </div>
            </div>

            <div className="h-10 flex items-end gap-1 px-3 py-2 rounded-xl bg-[var(--bg-secondary)]" aria-hidden="true">
              {waveBars.map((b, i) => (
                <span key={i} className="flex-1 rounded bg-[#14B8A6]" style={{ height: `${Math.max(10, b * 100)}%` }} />
              ))}
            </div>

            {benchResult ? (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                <div className="p-2.5 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[10px] text-[var(--text-muted)]">Input / Duration</div>
                  <div className="font-semibold">{benchResult.duration_ms} ms</div>
                </div>
                <div className="p-2.5 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[10px] text-[var(--text-muted)]">RMS Level (Raw → Clean)</div>
                  <div className="font-semibold">{benchResult.rms_db_before} → {benchResult.rms_db_after} dB</div>
                </div>
                <div className="p-2.5 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[10px] text-[var(--text-muted)]">VAD Speech Segments</div>
                  <div className="font-semibold">{benchResult.speech_segments?.length || 0}</div>
                </div>
                <div className="p-2.5 rounded-xl bg-[var(--bg-secondary)]">
                  <div className="text-[10px] text-[var(--text-muted)]">DSP Latency</div>
                  <div className="font-semibold">{benchResult.processing_latency_ms} ms</div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-[var(--text-muted)] m-0">
                Tap the virtual badge button (Hold/Tap) to capture real laptop microphone audio through the 16kHz PCM DSP & VAD pipeline ({distanceProfile}).
              </p>
            )}
          </section>

          {/* Communication Event History */}
          <section className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold m-0">Device Communication Event History</h2>
              <button
                type="button"
                onClick={() => qc.invalidateQueries({ queryKey: ['device-logs', selectedCode] })}
                className="text-xs inline-flex items-center gap-1 px-2 py-1 rounded border border-[var(--border-subtle)]"
              >
                <RefreshCw className="w-3 h-3" aria-hidden="true" /> Refresh
              </button>
            </div>
            <div className="max-h-60 overflow-y-auto space-y-1.5">
              {(logsQ.data || []).map((log) => (
                <div key={log.id} className="text-xs p-2 rounded-lg bg-[var(--bg-secondary)] flex items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold font-mono">{log.event_type}</span>{' '}
                    <span className="text-[var(--text-muted)]">
                      LED: {log.led_state || '-'} · Haptic: {log.vibration_pattern || '-'}
                    </span>
                  </div>
                  <span className="text-[10px] text-[var(--text-muted)] shrink-0">
                    {new Date(log.created_at).toLocaleTimeString('en-IN')}
                  </span>
                </div>
              ))}
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}

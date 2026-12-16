/**
 * Browser Microphone Audio Capture -> 16kHz Mono PCM WAV + Live Analyser Levels
 * Clearly distinguishes real microphone input from simulated sample transcripts.
 */

export interface AudioRecorderHandle {
  stop: () => Promise<{ wavBlob: Blob; durationMs: number; sampleRate: number }>;
  cancel: () => void;
}

function encodeWavFromFloat32(samples: Float32Array, sampleRate: number): Blob {
  // Downsample to 16kHz mono PCM 16-bit
  const targetRate = 16000;
  const ratio = sampleRate / targetRate;
  const newLen = Math.max(1, Math.round(samples.length / ratio));
  const pcm = new Int16Array(newLen);
  for (let i = 0; i < newLen; i++) {
    const idx = Math.min(samples.length - 1, Math.floor(i * ratio));
    const s = Math.max(-1, Math.min(1, samples[idx]));
    pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }

  const buffer = new ArrayBuffer(44 + pcm.length * 2);
  const view = new DataView(buffer);
  const writeStr = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + pcm.length * 2, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, pcm.length * 2, true);

  let offset = 44;
  for (let i = 0; i < pcm.length; i++, offset += 2) {
    view.setInt16(offset, pcm[i], true);
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

export async function startBrowserMicRecording(
  onLevel?: (level0to1: number, bars: number[]) => void
): Promise<AudioRecorderHandle> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error('Microphone capture is not supported in this browser.');
  }
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  });

  let audioCtx: AudioContext | undefined;
  try {
    const context = new AudioContext();
    audioCtx = context;
    await context.resume();
    const source = context.createMediaStreamSource(stream);
    const analyser = context.createAnalyser();
    analyser.fftSize = 128;
    const processor = context.createScriptProcessor(4096, 1, 1);

    const chunks: Float32Array[] = [];
    const startTime = performance.now();
    let stopped = false;

    processor.onaudioprocess = (e) => {
      if (stopped) return;
      const input = e.inputBuffer.getChannelData(0);
      chunks.push(new Float32Array(input));
      if (onLevel) {
        let sum = 0;
        for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
        const rms = Math.sqrt(sum / input.length);
        const dataArray = new Uint8Array(analyser.frequencyBinCount);
        analyser.getByteFrequencyData(dataArray);
        const bars = Array.from(dataArray.slice(0, 20)).map((v) => Math.round((v / 255) * 100) / 100);
        onLevel(Math.min(1, rms * 5), bars);
      }
    };

    source.connect(analyser);
    analyser.connect(processor);
    processor.connect(context.destination);

    const cleanup = () => {
      stopped = true;
      processor.disconnect();
      analyser.disconnect();
      source.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      context.close().catch(() => {});
    };

    return {
      stop: async () => {
        const durationMs = Math.round(performance.now() - startTime);
        const sampleRate = context.sampleRate;
        cleanup();
        const totalLen = chunks.reduce((acc, c) => acc + c.length, 0);
        if (totalLen === 0) {
          throw new Error('No audio samples were captured. Check the microphone and try again.');
        }
        const merged = new Float32Array(totalLen);
        let pos = 0;
        for (const c of chunks) {
          merged.set(c, pos);
          pos += c.length;
        }
        const wavBlob = encodeWavFromFloat32(merged, sampleRate);
        return { wavBlob, durationMs, sampleRate };
      },
      cancel: () => {
        cleanup();
      },
    };
  } catch (error) {
    stream.getTracks().forEach((track) => track.stop());
    if (audioCtx && audioCtx.state !== 'closed') {
      await audioCtx.close().catch(() => {});
    }
    throw error;
  }
}

export function speakWithBrowserTTS(text: string, langCode: string, onEnd?: () => void) {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    onEnd?.();
    return;
  }
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  const langMap: Record<string, string> = {
    en: 'en-IN',
    te: 'te-IN',
    hi: 'hi-IN',
    'te-en': 'te-IN',
    'hi-en': 'hi-IN',
  };
  utter.lang = langMap[langCode] || langCode || 'en-IN';
  utter.onend = () => onEnd?.();
  utter.onerror = () => onEnd?.();
  window.speechSynthesis.speak(utter);
}

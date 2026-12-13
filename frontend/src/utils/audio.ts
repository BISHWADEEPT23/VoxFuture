/**
 * PCM16 audio encoding/decoding utilities, 24 kHz streaming player with
 * immediate interruption cancellation, and AudioWorklet microphone capture.
 */

export const INPUT_SAMPLE_RATE_HZ = 16000;
export const OUTPUT_SAMPLE_RATE_HZ = 24000;

export function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const sub = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode(...sub);
  }
  return btoa(binary);
}

export function base64ToInt16Array(base64: string): Int16Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Int16Array(bytes.buffer);
}

export function int16ToFloat32(int16: Int16Array): Float32Array {
  const float32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i += 1) {
    float32[i] = int16[i] < 0 ? int16[i] / 0x8000 : int16[i] / 0x7fff;
  }
  return float32;
}

/**
 * Queued PCM16 24 kHz mono player that supports instant cancellation on barge-in.
 */
export class Pcm24kPlayer {
  private ctx: AudioContext | null = null;
  private nextStartTime = 0;
  private activeSources = new Set<AudioBufferSourceNode>();

  private ensureContext(): AudioContext {
    if (!this.ctx || this.ctx.state === "closed") {
      this.ctx = new AudioContext({ sampleRate: OUTPUT_SAMPLE_RATE_HZ });
      this.nextStartTime = this.ctx.currentTime;
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  enqueueBase64Pcm16(base64: string, sampleRate = OUTPUT_SAMPLE_RATE_HZ): void {
    const ctx = this.ensureContext();
    const int16 = base64ToInt16Array(base64);
    if (int16.length === 0) return;

    const float32 = int16ToFloat32(int16);
    const buffer = ctx.createBuffer(1, float32.length, sampleRate);
    buffer.copyToChannel(float32, 0);

    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);

    const startAt = Math.max(ctx.currentTime, this.nextStartTime);
    source.start(startAt);
    this.nextStartTime = startAt + buffer.duration;
    this.activeSources.add(source);

    source.onended = () => {
      this.activeSources.delete(source);
    };
  }

  stopAndFlush(): void {
    for (const source of this.activeSources) {
      try {
        source.stop();
        source.disconnect();
      } catch {
        // Ignore already-stopped nodes.
      }
    }
    this.activeSources.clear();
    if (this.ctx && this.ctx.state !== "closed") {
      this.nextStartTime = this.ctx.currentTime;
    }
  }

  async close(): Promise<void> {
    this.stopAndFlush();
    if (this.ctx && this.ctx.state !== "closed") {
      await this.ctx.close();
    }
    this.ctx = null;
  }
}

export interface MicCaptureHandlers {
  onPcmChunk: (base64Pcm16: string, rms: number) => void;
  onError: (message: string) => void;
}

/**
 * AudioWorklet-based microphone capture producing 16 kHz PCM16 mono chunks.
 */
export class MicCaptureController {
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private running = false;

  async start(handlers: MicCaptureHandlers): Promise<void> {
    if (this.running) return;
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Microphone API is unavailable in this browser.");
    }

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    this.stream = stream;

    const ctx = new AudioContext();
    this.ctx = ctx;
    if (!ctx.audioWorklet) {
      await this.stop();
      throw new Error("AudioWorklet is not supported in this browser.");
    }

    await ctx.audioWorklet.addModule("/pcm-capture-processor.js");
    const source = ctx.createMediaStreamSource(stream);
    const worklet = new AudioWorkletNode(ctx, "pcm-capture-processor");

    worklet.port.onmessage = (event: MessageEvent) => {
      const payload = event.data as { type?: string; buffer?: ArrayBuffer; rms?: number };
      if (payload?.type === "pcm" && payload.buffer) {
        const b64 = arrayBufferToBase64(payload.buffer);
        handlers.onPcmChunk(b64, payload.rms ?? 0);
      }
    };

    source.connect(worklet);
    // Do NOT connect worklet to ctx.destination to prevent feedback echo.
    this.sourceNode = source;
    this.workletNode = worklet;
    this.running = true;
  }

  async stop(): Promise<void> {
    this.running = false;
    try {
      this.workletNode?.disconnect();
    } catch {
      // Ignore disconnect errors.
    }
    try {
      this.sourceNode?.disconnect();
    } catch {
      // Ignore disconnect errors.
    }
    this.workletNode = null;
    this.sourceNode = null;

    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.stop();
      }
      this.stream = null;
    }

    if (this.ctx && this.ctx.state !== "closed") {
      await this.ctx.close();
    }
    this.ctx = null;
  }

  isRunning(): boolean {
    return this.running;
  }
}

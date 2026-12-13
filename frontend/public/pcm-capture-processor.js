/**
 * AudioWorkletProcessor that downsamples microphone Float32 audio to
 * 16 kHz PCM16 little-endian mono chunks and emits simple RMS energy
 * for client-side Voice Activity Detection (VAD).
 */
class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetSampleRate = 16000;
    this.chunkSamples = 1600; // 100ms at 16 kHz
    this.buffer = new Int16Array(this.chunkSamples);
    this.writeIndex = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channelData = input[0];
    const ratio = sampleRate / this.targetSampleRate;

    let energySum = 0;
    for (let i = 0; i < channelData.length; i += 1) {
      energySum += channelData[i] * channelData[i];
    }
    const rms = Math.sqrt(energySum / channelData.length);

    // Linear-stepped downsampling from AudioContext sampleRate to 16 kHz.
    const outLength = Math.floor(channelData.length / ratio);
    for (let i = 0; i < outLength; i += 1) {
      const srcIdx = Math.min(channelData.length - 1, Math.floor(i * ratio));
      const sample = Math.max(-1, Math.min(1, channelData[srcIdx]));
      this.buffer[this.writeIndex] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
      this.writeIndex += 1;

      if (this.writeIndex >= this.chunkSamples) {
        const chunk = this.buffer.slice(0);
        this.port.postMessage(
          { type: "pcm", buffer: chunk.buffer, rms },
          [chunk.buffer],
        );
        this.writeIndex = 0;
      }
    }

    return true;
  }
}

registerProcessor("pcm-capture-processor", PcmCaptureProcessor);

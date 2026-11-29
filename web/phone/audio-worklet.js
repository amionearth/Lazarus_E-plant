class SproutPcmCapture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const config = options.processorOptions || {};
    this.targetRate = config.targetRate || 16000;
    this.chunkSamples = config.chunkSamples || 1280;
    this.phase = 0;
    this.previous = 0;
    this.hasPrevious = false;
    this.pending = [];
  }

  process(inputs, outputs) {
    // Keep the node alive without routing microphone audio back to the speaker.
    for (const channel of outputs[0] || []) channel.fill(0);
    const input = inputs[0]?.[0];
    if (!input || !input.length) return true;

    const step = sampleRate / this.targetRate;
    let index = 0;
    while (this.phase < input.length) {
      const leftIndex = Math.floor(this.phase);
      const fraction = this.phase - leftIndex;
      const left = leftIndex === 0 && this.hasPrevious ? this.previous : input[leftIndex] || 0;
      const right = input[Math.min(leftIndex + 1, input.length - 1)] || 0;
      this.pending.push(left + (right - left) * fraction);
      this.phase += step;
      index += 1;
    }
    this.phase -= input.length;
    this.previous = input[input.length - 1];
    this.hasPrevious = true;

    while (this.pending.length >= this.chunkSamples) {
      const pcm = new Int16Array(this.chunkSamples);
      for (let i = 0; i < this.chunkSamples; i += 1) {
        const sample = Math.max(-1, Math.min(1, this.pending[i]));
        pcm[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
      }
      this.pending.splice(0, this.chunkSamples);
      this.port.postMessage(pcm.buffer, [pcm.buffer]);
    }
    return true;
  }
}

registerProcessor("sprout-pcm-capture", SproutPcmCapture);

import { realtimeUrl } from "./api";

export interface RealtimeEvents {
  onFirstAudio: (ms: number) => void;
  onEnd: () => void;
  onError: (message: string) => void;
}

/** Sends text a word at a time, like a language model, and plays the audio as it arrives. */
export class RealtimeDemo {
  private socket?: WebSocket;
  private context = new AudioContext({ sampleRate: 24_000 });
  private playhead = 0;
  private stopped = false;
  private sources = new Set<AudioBufferSourceNode>();
  private leftover = new Uint8Array();

  constructor(private events: RealtimeEvents) {}

  async start(text: string, voice: string, speed: number) {
    await this.context.resume();
    const socket = new WebSocket(await realtimeUrl());
    if (this.stopped) return socket.close();
    this.socket = socket;
    socket.binaryType = "arraybuffer";
    let sentAt = 0;
    let first = true;
    socket.onopen = () => this.send({ type: "start", voice, speed });
    socket.onerror = () => this.fail("The realtime connection could not be opened.");
    socket.onmessage = async ({ data }) => {
      if (this.stopped) return;
      if (data instanceof ArrayBuffer) {
        if (first) {
          first = false;
          this.events.onFirstAudio(Math.round(performance.now() - sentAt));
        }
        return this.play(data);
      }
      const message = JSON.parse(data);
      if (message.type === "error") this.fail(message.message);
      if (message.type === "ready") {
        sentAt = performance.now();
        for (const word of text.split(/(?<=\s)/)) {
          if (this.stopped) return;
          this.send({ type: "text", utterance_id: "demo", text: word });
          await new Promise((resolve) => setTimeout(resolve, 15));
        }
        if (!this.stopped) this.send({ type: "flush", utterance_id: "demo" });
      }
      if (message.type === "audio_end") {
        const left = Math.max(0, this.playhead - this.context.currentTime);
        setTimeout(() => !this.stopped && this.finish(), left * 1000 + 50);
      }
    };
  }

  /** What an app does when the caller starts talking. */
  interrupt() {
    this.send({ type: "cancel" });
    this.finish();
  }

  private send(message: object) {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message));
  }
  private fail(message: string) {
    if (this.stopped) return;
    this.finish();
    this.events.onError(message);
  }
  private finish() {
    if (this.stopped) return;
    this.stopped = true;
    for (const source of this.sources) source.stop();
    this.send({ type: "close" });
    this.socket?.close();
    void this.context.close();
    this.events.onEnd();
  }
  private play(data: ArrayBuffer) {
    const bytes = new Uint8Array(this.leftover.length + data.byteLength);
    bytes.set(this.leftover);
    bytes.set(new Uint8Array(data), this.leftover.length);
    const even = bytes.length - (bytes.length % 2);
    this.leftover = bytes.slice(even);
    const pcm = new Int16Array(bytes.buffer, 0, even / 2);
    if (!pcm.length) return;
    const buffer = this.context.createBuffer(1, pcm.length, 24_000);
    buffer.copyToChannel(Float32Array.from(pcm, (v) => v / 32768), 0);
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.context.destination);
    source.onended = () => this.sources.delete(source);
    this.sources.add(source);
    this.playhead = Math.max(this.playhead, this.context.currentTime + 0.03);
    source.start(this.playhead);
    this.playhead += buffer.duration;
  }
}

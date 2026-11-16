// Audio helper functions for all RoomOS pages. 
// Summary: 
// RoomAudio.play(text, mode, volume) --> turn text into a chirp and play it
// RoomAudio.listen(onText, onLevel) --> call onText(text) for every chirp heard
// Both must be started from a button tap: browsers block audio until the user interacts.

const RoomAudio = (() => {
  let ctx = null;   // the browser's audio engine
  let ggwave = null;   // the data-over-sound library
  let instance = null; // one ggwave encoder/decoder

  // ggwave hands audio over as raw bytes; the browser wants 32-bit float samples.
  function convert(src, Type) {
    const buffer = new ArrayBuffer(src.byteLength);
    new src.constructor(buffer).set(src);
    return new Type(buffer);
  }

  // Start the audio engine and load ggwave. Runs once; later calls return immediately.
  async function init() {
    if (ctx) { if (ctx.state === "suspended") await ctx.resume(); return; }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    // Ask for 48000 samples per second (needed for ultrasound). Fall back if refused.
    try { ctx = new AudioCtx({ sampleRate: 48000 }); } catch (e) { ctx = new AudioCtx(); }
    if (ctx.state === "suspended") await ctx.resume();
    ggwave = await ggwave_factory();   // defined by ggwave.js
    if (ggwave.disableLog) ggwave.disableLog();
    const params = ggwave.getDefaultParameters();
    params.sampleRateInp = ctx.sampleRate; // what the mic gives us
    params.sampleRateOut = ctx.sampleRate; // what the speaker expects
    instance = ggwave.init(params);
  }

  // Turn text into a chirp and play it on the speaker.
  // Returns how long the chirp lasts, in seconds - duration
  async function play(text, mode = "AUDIBLE_NORMAL", volume = 50) {
    await init();
    const protocol = ggwave.ProtocolId["GGWAVE_PROTOCOL_" + mode];
    const bytes = ggwave.encode(instance, text, protocol, volume); // text -> sound samples
    const samples = convert(new Int8Array(bytes), Float32Array);

    // Put the samples in a buffer and play it once.
    const buffer = ctx.createBuffer(1, samples.length, ctx.sampleRate);
    buffer.getChannelData(0).set(samples);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination); // destination = the speaker
    source.start();

    return buffer.duration;
  }

  // Listen on the mic
  // Calls onText(text) for every decoded chirp
  // Calls onLevel(0..1) with the mic loudness
  async function listen(onText, onLevel) {
    await init();
    const stream = await navigator.mediaDevices.getUserMedia({
      // Turn off the phone's voice clean-up: it treats chirps as noise and removes them.
      audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    });
    const mic = ctx.createMediaStreamSource(stream);

    // The processor hands the mic sound in blocks of 4096 samples (about 12 times a second).
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = (event) => {
      const samples = event.inputBuffer.getChannelData(0);
      if (onLevel) {
        let peak = 0;
        for (let i = 0; i < samples.length; i++) peak = Math.max(peak, Math.abs(samples[i]));
        onLevel(peak);
      }

      // Feed every block to ggwave. It returns after the whole chirp has arrived.
      const result = ggwave.decode(instance, convert(new Float32Array(samples), Int8Array));
      if (result && result.length > 0) {
        const text = new TextDecoder("utf-8").decode(new Uint8Array(result));
        onText(text);
      }
    };

    // The processor only runs if it is connected to an output; mute it so nothing is played back.
    const mute = ctx.createGain();
    mute.gain.value = 0;
    mic.connect(processor);
    processor.connect(mute);
    mute.connect(ctx.destination);
    return { sampleRate: ctx.sampleRate, stop() { stream.getTracks().forEach((t) => t.stop()); processor.disconnect(); } };
  }

  return { play, listen, init };
})();
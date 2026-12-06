
const RoomOS = (() => {
  const STATES = ["PENDING", "MEMBER", "SUSPECT", "EXPIRED"];
  const IN_ROOM = new Set(["MEMBER", "SUSPECT"]);

  // One id per browser, kept across reloads so a reload is the same device.
  function deviceId() {
    const make = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");
    try {
      let id = localStorage.getItem("roomosDeviceId");
      if (!id) { id = make(); localStorage.setItem("roomosDeviceId", id); }
      return id;
    } catch (e) { return make(); }
  }

  async function join({ name = "", fake = false } = {}) {
    const me = deviceId();
    let token = null; 
    try { token = localStorage.getItem("roomosToken"); } catch (e) {}
    const listeners = {};
    const emit = (event, ...args) => (listeners[event] || []).forEach((fn) => { try { fn(...args); } catch (e) { console.error(e); } });
    const log = (text) => emit("log", text);

    let state = null;
    let members = [];
    let ws = null;
    let seq = 0;
    let period = 5;
    let mic = null;
    let closed = false;
    const pending = new Map(); 
    const pings = new Map();   

    //HTTP to the anchor 
    async function post(path, body, retry = true) {
      const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ deviceId: me,token,  ...body }) });
      if (res.status === 409 && retry && path !== "/api/hello") {
        log("anchor forgot us (restart?), saying hello again");
        await hello();
        return post(path, body, false);
      }
      if (!res.ok) throw new Error(res.status + " " + (await res.text()));
      const data = await res.json();
      if (data.token) { token = data.token; try { localStorage.setItem("roomosToken", token); } catch (e) {} }
      return data;
    }
    async function hello() {
      const reply = await post("/api/hello", { name });
      period = reply.period || period;
      setState(reply.state);
      return reply;
    }

    function setState(next) {
      if (!next || next === state) return;
      const was = state;
      state = next;
      emit("state", state, was);
    }

    //chirps
    async function onChirp(code) {
      try {
        const reply = await post("/api/proof", { code });
        emit("chirp", code, reply.result);
        setState(reply.state);
      } catch (err) { log("could not reach the anchor: " + err.message); }
    }

    //the room socket
    function connect() {
      if (closed || (ws && ws.readyState <= WebSocket.OPEN)) return;
      const url = (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/room";
      ws = new WebSocket(url);
      ws.onopen = () => ws.send(JSON.stringify({ type: "auth", deviceId: me, token }));
      ws.onmessage = (ev) => handle(JSON.parse(ev.data));
      ws.onerror = () => log("socket error");
      ws.onclose = (ev) => {
        log(`socket closed (${ev.code}${ev.reason ? " " + ev.reason : ""})`);
        for (const p of pending.values()) p.reject(new Error("socket closed"));
        pending.clear();
        if (!closed) setTimeout(connect, 1000);
      };
    }

    function handle(f) {
      switch (f.type) {
        case "welcome":
          setState(f.state);
          members = f.members;
          emit("members", members);
          log("room socket open, " + members.length + " in the room");
          break;
        case "state":
          setState(f.state);
          break;
        case "members": {
          members = f.members;
          if (f.event && f.event.kind === "joined") emit("memberJoined", { deviceId: f.event.deviceId, name: f.event.name });
          if (f.event && (f.event.kind === "dropped" || f.event.kind === "left")) emit("memberLeft", { deviceId: f.event.deviceId, name: f.event.name });
          emit("members", members);
          break;
        }
        case "message":
          emit("message", f);
          break;
        case "ack": {
          const p = pending.get(f.seq);
          if (p) { pending.delete(f.seq); p.resolve({ id: f.id, delivered: f.delivered, ts: f.ts }); }
          break;
        }
        case "pong": {
          const r = pings.get(f.t);
          if (r) { pings.delete(f.t); r(performance.now() - f.t); }
          break;
        }
        case "error": {
          log("anchor says: " + f.reason);
          if (f.seq !== undefined) { const p = pending.get(f.seq); if (p) { pending.delete(f.seq); p.reject(new Error(f.reason)); } }
          if (f.state) setState(f.state);
          break;
        }
      }
    }

    function sendFrame(to, body) {
      if (!ws || ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error("not connected to the room"));
      if (!IN_ROOM.has(state)) return Promise.reject(new Error("not in the room (" + state + ")"));
      const mySeq = ++seq;
      return new Promise((resolve, reject) => {
        pending.set(mySeq, { resolve, reject });
        ws.send(JSON.stringify({ type: "send", to, seq: mySeq, body }));
        setTimeout(() => { if (pending.delete(mySeq)) reject(new Error("no ack for seq " + mySeq)); }, 5000);
      });
    }

    //the join sequence
    if (fake) {
      const reply = await post("/api/fake", { name, state: "MEMBER" });
      log("registered by hand (no mic)");
      setState(reply.state);
    } else {
      mic = await RoomAudio.listen(onChirp, (level) => emit("level", level));
      await hello();
      log(`listening at ${mic.sampleRate} Hz; the room chirps every ${period} s`);
      // Fallback for when the socket is down: ask now and then what our state is.
      const poll = setInterval(async () => { if (closed) return clearInterval(poll); try { setState((await post("/api/status", {})).state); } catch (e) {} }, 2 * period * 1000);
    }
    connect();

    const room = {
      me: () => me,
      state: () => state,
      members: () => members.slice(),
      on(event, fn) { (listeners[event] = listeners[event] || []).push(fn); return room; },
      send: (body) => sendFrame("room", body),
      sendTo: (deviceId, body) => sendFrame(deviceId, body),
      ping() {
        if (!ws || ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error("not connected"));
        const t = performance.now();
        return new Promise((resolve) => { pings.set(t, resolve); ws.send(JSON.stringify({ type: "ping", t })); });
      },
      async leave() {
        closed = true;
        if (mic) mic.stop();
        if (ws) ws.close(1000, "leaving");
        try { await post("/api/leave", {}); } catch (e) {}
        setState("EXPIRED");
      },
    };
    return room;
  }

  return { join, deviceId, STATES };
})();
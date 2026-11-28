/* Lightweight Pusher v7 / Laravel Reverb WebSocket client for HosteDay Web App */

export class BrowserRealtimeClient {
  constructor({ onConnectionChange }) {
    this.onConnectionChange = onConnectionChange;
    this.wsUrl = "";
    this.ws = null;
    this.socketId = null;
    this.connected = false;
    this.manualClose = false;
    this.channels = new Map(); // channelName -> { listeners: Map<event, Set<fn>>, members: Map<id, info> }
    this.reconnectDelay = 1500;
    this.heartbeatTimer = null;
  }

  connect(baseWsUrl) {
    if (!baseWsUrl) return;
    const sep = baseWsUrl.includes("?") ? "&" : "?";
    this.wsUrl = `${baseWsUrl}${sep}protocol=7&client=hosteday-web&version=0.1.0&flash=false`;
    this.manualClose = false;
    this._openSocket();
  }

  disconnect() {
    this.manualClose = true;
    clearInterval(this.heartbeatTimer);
    if (this.ws) {
      this.ws.close(1000, "Client disconnect");
      this.ws = null;
    }
    this.connected = false;
    this.socketId = null;
    this.onConnectionChange(false);
  }

  _openSocket() {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    this.ws = new WebSocket(this.wsUrl);

    this.ws.onmessage = (msg) => this._handleMessage(msg.data);
    this.ws.onclose = () => {
      this.connected = false;
      this.socketId = null;
      clearInterval(this.heartbeatTimer);
      this.onConnectionChange(false);
      if (!this.manualClose) {
        setTimeout(() => this._openSocket(), this.reconnectDelay);
        this.reconnectDelay = Math.min(this.reconnectDelay * 2, 20000);
      }
    };
  }

  async _handleMessage(raw) {
    let frame;
    try {
      frame = JSON.parse(raw);
    } catch (_err) {
      return;
    }
    const rawEvent = frame.event || "";
    const event = rawEvent.startsWith("pusher_internal:")
      ? `pusher:${rawEvent.slice("pusher_internal:".length)}`
      : rawEvent;

    if (event === "pusher:connection_established") {
      const parsed = this._parseData(frame.data);
      this.socketId = parsed.socket_id || null;
      this.connected = true;
      this.reconnectDelay = 1500;
      this.onConnectionChange(true);
      this._startHeartbeat();
      for (const chName of this.channels.keys()) {
        await this._sendSubscribe(chName);
      }
      return;
    }

    if (event === "pusher:pong" || event === "pusher:error") {
      return;
    }

    const chName = frame.channel;
    if (!chName || !this.channels.has(chName)) return;

    const ch = this.channels.get(chName);
    const data = this._parseData(frame.data);

    // Track presence members
    if (chName.startsWith("presence-")) {
      if (event === "pusher:subscription_succeeded") {
        ch.members.clear();
        const presence = typeof data.presence === "string" ? this._parseData(data.presence) : (data.presence || data);
        const hash = typeof presence.hash === "string" ? this._parseData(presence.hash) : presence.hash;
        if (hash && typeof hash === "object") {
          for (const [id, info] of Object.entries(hash)) {
            ch.members.set(String(id), typeof info === "object" && info ? info : { id: String(id) });
          }
        }
      } else if (event === "pusher:member_added") {
        const id = data.id ?? data.user_id;
        if (id !== undefined && id !== null) {
          ch.members.set(String(id), data.info || { id: String(id) });
        }
      } else if (event === "pusher:member_removed") {
        const id = data.id ?? data.user_id;
        if (id !== undefined && id !== null) {
          ch.members.delete(String(id));
        }
      }
    }

    this._dispatch(ch, event, data, chName);
    if (event.startsWith(".")) {
      this._dispatch(ch, event.slice(1), data, chName);
    }
  }

  _dispatch(ch, eventName, data, chName) {
    const handlers = ch.listeners.get(eventName);
    if (!handlers) return;
    for (const fn of handlers) {
      fn({ channel: chName, event: eventName, data, members: new Map(ch.members) });
    }
  }

  _parseData(raw) {
    if (raw && typeof raw === "object") return raw;
    if (typeof raw === "string" && raw.trim()) {
      try {
        const parsed = JSON.parse(raw);
        return parsed && typeof parsed === "object" ? parsed : { message: raw };
      } catch (_err) {
        return { message: raw };
      }
    }
    return {};
  }

  _startHeartbeat() {
    clearInterval(this.heartbeatTimer);
    this.heartbeatTimer = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ event: "pusher:ping", data: {} }));
      }
    }, 55000);
  }

  async subscribe(channelName, eventHandlers = {}) {
    if (!this.channels.has(channelName)) {
      this.channels.set(channelName, { listeners: new Map(), members: new Map() });
    }
    const ch = this.channels.get(channelName);
    for (const [ev, fn] of Object.entries(eventHandlers)) {
      if (!ch.listeners.has(ev)) ch.listeners.set(ev, new Set());
      ch.listeners.get(ev).add(fn);
    }
    if (this.connected && this.socketId) {
      await this._sendSubscribe(channelName);
    }
  }

  unsubscribe(channelName) {
    if (!this.channels.has(channelName)) return;
    this.channels.delete(channelName);
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ event: "pusher:unsubscribe", data: { channel: channelName } }));
    }
  }

  async _sendSubscribe(channelName) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN || !this.socketId) return;
    const data = { channel: channelName };

    if (channelName.startsWith("private-") || channelName.startsWith("presence-")) {
      try {
        const resp = await fetch("/bff/realtime/auth", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ socket_id: this.socketId, channel_name: channelName }),
        });
        if (!resp.ok) return;
        const auth = await resp.json();
        data.auth = auth.auth;
        if (auth.channel_data !== undefined) {
          data.channel_data =
            typeof auth.channel_data === "string"
              ? auth.channel_data
              : JSON.stringify(auth.channel_data);
        }
      } catch (_err) {
        return;
      }
    }

    this.ws.send(JSON.stringify({ event: "pusher:subscribe", data }));
  }
}

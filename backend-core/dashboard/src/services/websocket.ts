import { ref } from 'vue'

const RECONNECT_MS = 5000
const MAX_RECONNECT_MS = 30000
const MAX_ATTEMPTS = 10
const HEARTBEAT_MS = 30000

/** The dashboard's connection to the backend's room socket (`VITE_WS_URL`). It shows whether the
 * backend is reachable ("Live updates on"), keeps the connection open with pings and reconnects
 * with a growing delay after it drops. */
export class WebSocketService {
  private ws: WebSocket | null = null
  private attempts = 0
  private heartbeat: number | null = null
  private reconnectTimer: number | null = null

  public connected = ref(false)
  public connecting = ref(false)

  /** @param url The socket's URL. */
  constructor(private url: string = import.meta.env.VITE_WS_URL) {}

  /** Open the socket. Resolves once it is open (or already was); rejects when it can't open. */
  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      if (this.connected.value || this.connecting.value) return resolve()
      this.connecting.value = true
      try {
        this.ws = new WebSocket(this.url)
      } catch (err) {
        this.connecting.value = false
        return reject(err)
      }
      this.ws.onopen = () => {
        this.connected.value = true
        this.connecting.value = false
        this.attempts = 0
        this.startHeartbeat()
        resolve()
      }
      this.ws.onmessage = event => {
        try {
          if (JSON.parse(event.data)?.type === 'ping') this.send({ type: 'pong' })
        } catch {
          /* not JSON: nothing to answer */
        }
      }
      this.ws.onclose = event => {
        this.connected.value = false
        this.connecting.value = false
        this.stopHeartbeat()
        if (!event.wasClean && this.attempts < MAX_ATTEMPTS) this.scheduleReconnect()
      }
      this.ws.onerror = err => {
        this.connecting.value = false
        reject(err)
      }
    })
  }

  /** Close the socket and stop reconnecting. */
  disconnect(): void {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer)
    this.reconnectTimer = null
    this.stopHeartbeat()
    this.ws?.close(1000, 'Client disconnect')
    this.ws = null
    this.connected.value = false
    this.connecting.value = false
  }

  /** Send `data` as JSON when connected. */
  private send(data: unknown): void {
    if (this.ws && this.connected.value) this.ws.send(JSON.stringify(data))
  }

  /** Ping every HEARTBEAT_MS so idle proxies keep the connection. */
  private startHeartbeat(): void {
    this.stopHeartbeat()
    this.heartbeat = window.setInterval(() => this.send({ type: 'ping', timestamp: new Date().toISOString() }), HEARTBEAT_MS)
  }

  /** Stop the pings. */
  private stopHeartbeat(): void {
    if (this.heartbeat) clearInterval(this.heartbeat)
    this.heartbeat = null
  }

  /** Try again after RECONNECT_MS, doubling with each attempt up to MAX_RECONNECT_MS. */
  private scheduleReconnect(): void {
    this.attempts++
    const delay = Math.min(RECONNECT_MS * 2 ** (this.attempts - 1), MAX_RECONNECT_MS)
    this.reconnectTimer = window.setTimeout(() => {
      this.connect().catch(() => undefined)
    }, delay)
  }
}

export const websocketService = new WebSocketService()

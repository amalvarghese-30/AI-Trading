import express from "express";
import fs from "fs";
import path from "path";
import pino from "pino";
import QRCode from "qrcode";
import makeWASocket, {
  DisconnectReason,
  fetchLatestBaileysVersion,
  useMultiFileAuthState,
} from "@whiskeysockets/baileys";

const PORT = Number(process.env.PORT || 3001);
const AUTH_DIR = process.env.AUTH_DIR || "/data/auth";
const CONFIG_FILE = path.join(AUTH_DIR, "stillworks_wa_config.json");
const API_BASE_URL = (process.env.API_BASE_URL || "http://api:8000").replace(/\/+$/, "");
const INTERNAL_TOKEN = process.env.WHATSAPP_INTERNAL_TOKEN || "";

const logger = pino({ level: process.env.LOG_LEVEL || "warn" });
const app = express();
app.use(express.json({ limit: "20mb" }));

// Runtime state
let sock = null;
let status = "DISCONNECTED"; // DISCONNECTED | CONNECTING | QR_READY | CONNECTED | LOGGED_OUT
let qrRaw = null;
let qrDataUrl = null;
let qrUpdatedAt = null;
let meJid = null;
let meName = null;
let lastError = null;
let lastSentAt = null;
let reconnectTimer = null;
let connecting = false;
let shouldReconnect = false;
let config = {
  target_group_jid: process.env.WHATSAPP_TARGET_GROUP_JID || "",
  target_group_name: "",
  notify_orders: true,
  notify_market_open: true,
  notify_market_close: true,
  notify_daily_pdf: true,
  commands_enabled: true,
};

function ensureAuthDir() {
  fs.mkdirSync(AUTH_DIR, { recursive: true });
}

function loadConfig() {
  ensureAuthDir();
  try {
    if (fs.existsSync(CONFIG_FILE)) {
      const saved = JSON.parse(fs.readFileSync(CONFIG_FILE, "utf-8"));
      config = { ...config, ...saved };
    }
  } catch (err) {
    logger.warn({ err: err?.message }, "Failed to load WA config");
  }
}

function saveConfig() {
  ensureAuthDir();
  try {
    fs.writeFileSync(CONFIG_FILE, JSON.stringify(config, null, 2), "utf-8");
  } catch (err) {
    logger.warn({ err: err?.message }, "Failed to save WA config");
  }
}

function hasSavedSession() {
  try {
    return fs.existsSync(path.join(AUTH_DIR, "creds.json"));
  } catch {
    return false;
  }
}

function checkInternalAuth(req, res, next) {
  if (!INTERNAL_TOKEN) return next();
  const tok = req.headers["x-wa-token"] || "";
  if (tok !== INTERNAL_TOKEN) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }
  return next();
}

function extractMessageText(msg) {
  const m = msg?.message;
  if (!m) return "";
  if (m.conversation) return m.conversation;
  if (m.extendedTextMessage?.text) return m.extendedTextMessage.text;
  if (m.imageMessage?.caption) return m.imageMessage.caption;
  if (m.documentMessage?.caption) return m.documentMessage.caption;
  return "";
}

async function handleIncomingCommand(msg) {
  try {
    if (!config.commands_enabled) return;
    if (!msg?.key?.remoteJid) return;
    const remoteJid = msg.key.remoteJid;
    if (!remoteJid.endsWith("@g.us")) return;
    // If target group is configured, only listen in that group
    if (config.target_group_jid && remoteJid !== config.target_group_jid) return;
    // Ignore bot's own messages unless user explicitly runs commands from self-linked phone in the group
    const text = extractMessageText(msg).trim();
    if (!text.startsWith("!")) return;

    const headers = { "content-type": "application/json" };
    if (INTERNAL_TOKEN) headers["x-wa-token"] = INTERNAL_TOKEN;

    const resp = await fetch(`${API_BASE_URL}/api/whatsapp/command`, {
      method: "POST",
      headers,
      body: JSON.stringify({
        group_jid: remoteJid,
        sender_jid: msg.key.participant || remoteJid,
        text,
        message_id: msg.key.id || null,
      }),
    });
    if (!resp.ok) return;
    const data = await resp.json();
    if (data?.reply_text && sock && status === "CONNECTED") {
      await sock.sendMessage(remoteJid, { text: data.reply_text }, { quoted: msg });
      lastSentAt = new Date().toISOString();
    }
    if (data?.pdf_base64 && sock && status === "CONNECTED") {
      const buf = Buffer.from(data.pdf_base64, "base64");
      await sock.sendMessage(remoteJid, {
        document: buf,
        mimetype: "application/pdf",
        fileName: data.pdf_filename || "StillWorks_EOD_Report.pdf",
        caption: data.pdf_caption || "📊 StillWorks Daily EOD Trading Report",
      });
      lastSentAt = new Date().toISOString();
    }
  } catch (err) {
    logger.warn({ err: err?.message }, "Command handling failed");
  }
}

async function startSocket({ resetAuth = false } = {}) {
  if (connecting) return;
  connecting = true;
  shouldReconnect = true;
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }

  try {
    ensureAuthDir();
    if (resetAuth) {
      try {
        if (sock) {
          sock.ev.removeAllListeners();
          sock.end?.();
          sock = null;
        }
      } catch {
        // ignore close errors
      }
      for (const entry of fs.readdirSync(AUTH_DIR)) {
        if (entry === "stillworks_wa_config.json") continue;
        fs.rmSync(path.join(AUTH_DIR, entry), { recursive: true, force: true });
      }
      qrRaw = null;
      qrDataUrl = null;
      meJid = null;
      meName = null;
    }

    status = "CONNECTING";
    lastError = null;
    const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
    let version = undefined;
    try {
      const fetched = await fetchLatestBaileysVersion();
      version = fetched.version;
    } catch {
      // fall back to built-in default
    }

    const nextSock = makeWASocket({
      version,
      auth: state,
      logger,
      printQRInTerminal: false,
      browser: ["StillWorks AI Trading", "Chrome", "120.0.0"],
      markOnlineOnConnect: false,
      syncFullHistory: false,
    });

    sock = nextSock;
    nextSock.ev.on("creds.update", saveCreds);

    nextSock.ev.on("connection.update", async (update) => {
      const { connection, lastDisconnect, qr } = update;
      if (qr) {
        qrRaw = qr;
        qrUpdatedAt = new Date().toISOString();
        try {
          qrDataUrl = await QRCode.toDataURL(qr, { margin: 2, width: 320 });
          status = "QR_READY";
        } catch (err) {
          lastError = `QR render error: ${err?.message}`;
        }
      }

      if (connection === "open") {
        status = "CONNECTED";
        qrRaw = null;
        qrDataUrl = null;
        lastError = null;
        meJid = nextSock.user?.id || null;
        meName = nextSock.user?.name || null;
      }

      if (connection === "close") {
        const code = lastDisconnect?.error?.output?.statusCode;
        const loggedOut = code === DisconnectReason.loggedOut;
        lastError = loggedOut ? "Logged out from WhatsApp" : `Disconnected (code=${code ?? "unknown"})`;
        if (loggedOut) {
          status = "LOGGED_OUT";
          shouldReconnect = false;
          meJid = null;
          meName = null;
          qrRaw = null;
          qrDataUrl = null;
        } else {
          status = "DISCONNECTED";
          if (shouldReconnect) {
            reconnectTimer = setTimeout(() => {
              connecting = false;
              void startSocket();
            }, 4000);
          }
        }
      }
    });

    nextSock.ev.on("messages.upsert", async (evt) => {
      if (evt.type !== "notify") return;
      for (const msg of evt.messages || []) {
        await handleIncomingCommand(msg);
      }
    });
  } catch (err) {
    status = "DISCONNECTED";
    lastError = err?.message || "Failed to initialize Baileys socket";
  } finally {
    connecting = false;
  }
}

app.get("/health", (_req, res) => {
  res.json({ ok: true, service: "stillworks-whatsapp", status });
});

app.get("/status", checkInternalAuth, (_req, res) => {
  res.json({
    ok: true,
    status,
    connected: status === "CONNECTED",
    has_saved_session: hasSavedSession(),
    qr_data_url: qrDataUrl,
    qr_updated_at: qrUpdatedAt,
    me_jid: meJid,
    me_name: meName,
    last_error: lastError,
    last_sent_at: lastSentAt,
    config,
  });
});

app.post("/connect", checkInternalAuth, async (req, res) => {
  const resetAuth = Boolean(req.body?.reset_auth);
  if (status === "CONNECTED" && !resetAuth) {
    return res.json({ ok: true, status, already_connected: true });
  }
  await startSocket({ resetAuth });
  // Give Baileys a brief moment to emit initial QR if fresh login
  await new Promise((r) => setTimeout(r, 1200));
  res.json({
    ok: true,
    status,
    qr_data_url: qrDataUrl,
    qr_updated_at: qrUpdatedAt,
    last_error: lastError,
  });
});

app.post("/logout", checkInternalAuth, async (_req, res) => {
  shouldReconnect = false;
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }
  try {
    if (sock) {
      await sock.logout();
    }
  } catch {
    // ignore logout error if socket already closed
  }
  try {
    if (sock) {
      sock.ev.removeAllListeners();
      sock.end?.();
      sock = null;
    }
  } catch {
    // ignore
  }
  ensureAuthDir();
  for (const entry of fs.readdirSync(AUTH_DIR)) {
    if (entry === "stillworks_wa_config.json") continue;
    fs.rmSync(path.join(AUTH_DIR, entry), { recursive: true, force: true });
  }
  status = "LOGGED_OUT";
  qrRaw = null;
  qrDataUrl = null;
  meJid = null;
  meName = null;
  res.json({ ok: true, status });
});

app.get("/groups", checkInternalAuth, async (_req, res) => {
  if (!sock || status !== "CONNECTED") {
    return res.status(409).json({ ok: false, error: "WhatsApp is not connected", groups: [] });
  }
  try {
    const raw = await sock.groupFetchAllParticipating();
    const groups = Object.values(raw || {})
      .map((g) => ({
        jid: g.id,
        name: g.subject || g.id,
        participants_count: Array.isArray(g.participants) ? g.participants.length : 0,
      }))
      .sort((a, b) => a.name.localeCompare(b.name));
    res.json({ ok: true, groups });
  } catch (err) {
    res.status(500).json({ ok: false, error: err?.message || "Failed to fetch groups", groups: [] });
  }
});

app.post("/config", checkInternalAuth, (req, res) => {
  const allowed = [
    "target_group_jid",
    "target_group_name",
    "notify_orders",
    "notify_market_open",
    "notify_market_close",
    "notify_daily_pdf",
    "commands_enabled",
  ];
  for (const k of allowed) {
    if (k in (req.body || {})) {
      config[k] = req.body[k];
    }
  }
  saveConfig();
  res.json({ ok: true, config });
});

app.post("/send-text", checkInternalAuth, async (req, res) => {
  const target = req.body?.to || config.target_group_jid;
  const text = String(req.body?.text || "").trim();
  if (!sock || status !== "CONNECTED") {
    return res.status(409).json({ ok: false, error: "WhatsApp is not connected" });
  }
  if (!target) {
    return res.status(400).json({ ok: false, error: "No target WhatsApp group configured" });
  }
  if (!text) {
    return res.status(400).json({ ok: false, error: "Message text is empty" });
  }
  try {
    const sent = await sock.sendMessage(target, { text });
    lastSentAt = new Date().toISOString();
    res.json({ ok: true, message_id: sent?.key?.id || null, to: target, sent_at: lastSentAt });
  } catch (err) {
    res.status(500).json({ ok: false, error: err?.message || "Failed to send message" });
  }
});

app.post("/send-document", checkInternalAuth, async (req, res) => {
  const target = req.body?.to || config.target_group_jid;
  const b64 = req.body?.document_base64;
  const fileName = req.body?.filename || "StillWorks_Daily_Report.pdf";
  const mimeType = req.body?.mimetype || "application/pdf";
  const caption = req.body?.caption || "";
  if (!sock || status !== "CONNECTED") {
    return res.status(409).json({ ok: false, error: "WhatsApp is not connected" });
  }
  if (!target) {
    return res.status(400).json({ ok: false, error: "No target WhatsApp group configured" });
  }
  if (!b64) {
    return res.status(400).json({ ok: false, error: "document_base64 is required" });
  }
  try {
    const buffer = Buffer.from(b64, "base64");
    const sent = await sock.sendMessage(target, {
      document: buffer,
      mimetype: mimeType,
      fileName,
      caption,
    });
    lastSentAt = new Date().toISOString();
    res.json({ ok: true, message_id: sent?.key?.id || null, to: target, filename: fileName, sent_at: lastSentAt });
  } catch (err) {
    res.status(500).json({ ok: false, error: err?.message || "Failed to send document" });
  }
});

loadConfig();
app.listen(PORT, "0.0.0.0", () => {
  console.log(`[stillworks-whatsapp] listening on :${PORT} (saved_session=${hasSavedSession()})`);
  if (hasSavedSession()) {
    void startSocket();
  }
});

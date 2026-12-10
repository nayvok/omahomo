const assert = require("assert")
const Model = require("../Model.js")

const nodes = [
  { name: "AUTO", label: "Auto", section: "auto", delay: 40 },
  { name: "nl", label: "🇳🇱 Нидерланды", section: "countries", delay: 20 },
  { name: "de", label: "🇩🇪 Германия", section: "countries", delay: 50 },
  { name: "w", label: "🇩🇪 Белый список 7a", section: "whitelist", delay: 0 },
  { name: "s", label: "🚀 Авто выбор", section: "service", delay: 0 },
]

assert.deepStrictEqual(Model.sortNodes(nodes).map(n => n.name), ["AUTO", "de", "nl", "w", "s"])
assert.deepStrictEqual(Model.filterNodes(nodes, "герм").map(n => n.name), ["de"])
assert.strictEqual(Model.formatDelay(0), "—")
assert.strictEqual(Model.formatDelay(42), "42 ms")
assert.strictEqual(Model.usedTraffic({ upload: 5, download: 7 }), 12)
assert.strictEqual(Model.sectionLabel("countries", (key, english) => english), "Countries")
console.log("model tests passed")

process.env.TZ = process.env.TZ || "UTC"

// Independent capture layers.
assert.deepStrictEqual(Model.layersOf({ system: true }), { socks: true, system: true, tun: false })
assert.strictEqual(Model.captureSummary({ socks: true, system: false, tun: false }, (k, e) => e), "SOCKS5/HTTP")
assert.strictEqual(Model.captureSummary({ socks: true, system: true, tun: false }, (k, e) => e), "System proxy")
assert.strictEqual(Model.captureSummary({ socks: true, system: false, tun: true }, (k, e) => e), "SOCKS5/HTTP + TUN")
assert.strictEqual(Model.captureSummary({ socks: true, system: true, tun: true }, (k, e) => e), "System proxy + TUN")
assert.strictEqual(Model.captureHint({ socks: true, system: false, tun: false }, 7890, (k, e) => k), "vpn.captureHintSocks")
assert.strictEqual(Model.captureHint({ socks: true, system: true, tun: false }, 7890, (k, e) => k), "vpn.captureHintSystem")
assert.strictEqual(Model.captureHint({ socks: true, system: false, tun: true }, 7890, (k, e) => k), "vpn.captureHintSocksTun")
assert.strictEqual(Model.captureHint({ socks: true, system: true, tun: true }, 7890, (k, e) => k), "vpn.captureHintAll")
assert.strictEqual(Model.captureHint({ system: true, tun: true }, 7890, (k, e) => k), "vpn.captureHintAll")
assert.strictEqual(Model.captureHint({ socks: false, system: false, tun: true }, 7890, (k, e) => k), "vpn.captureHintTun")
assert.strictEqual(Model.captureSummary({ socks: false, system: false, tun: true }, (k, e) => e), "TUN")
assert.strictEqual(Model.captureSummary({ socks: true, system: true, tun: false }, (k, e) => e), "System proxy")

// Manual profile nodes sort after countries and before whitelists.
const manualNodes = nodes.concat([{ name: "m", label: "Manual", section: "manual", delay: 0 }])
assert.deepStrictEqual(Model.sortNodes(manualNodes).map(n => n.name), ["AUTO", "de", "nl", "m", "w", "s"])
assert.strictEqual(Model.sectionLabel("manual", (key, english) => english), "Mine")

// Traffic units and profile lines.
assert.strictEqual(Model.formatBytes(1536), "1.5 KiB")
assert.strictEqual(Model.formatBytes(2199023255552), "2.0 TiB")
const sub = { kind: "subscription", node_count: 59, userinfo: { upload: 5, download: 7, total: 2199023255552, expire: 1811928959 } }
const fmt = (v, d) => d === undefined ? String(v) : Number(v).toFixed(d)
const usage = Model.profileUsageLine(sub, (key, english) => english, fmt)
assert.ok(usage.startsWith("12 B of 2.0 TiB"), usage)
assert.ok(usage.includes("2027"), usage)
assert.strictEqual(Model.profileUsageLine({ kind: "manual" }, (key, english) => english), "")
assert.strictEqual(
  Model.profileMetaLine(sub, (key, english) => english, fmt, undefined, n => n + " servers"),
  "59 servers · until 02.06.2027"
)

// Status precedence: checking -> installed -> error -> busy -> profile -> state.
assert.strictEqual(Model.statusTitle({ statusReady: false }, (k, e) => e), "Checking…")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: false, lastError: "x" }, (k, e) => e), "mihomo not installed")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "x" }, (k, e) => e), "VPN error")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "", busy: true }, (k, e) => e), "Working…")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "", busy: false }, (k, e) => e), "No profiles")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "", busy: false, profile: { id: "x" }, connected: true }, (k, e) => e), "Connected")

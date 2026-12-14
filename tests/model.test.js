const assert = require("assert")
const Model = require("../Model.js")

const nodes = [
  { name: "AUTO", label: "Auto", delay: 40 },
  { name: "nl", label: "🇳🇱 Нидерланды", delay: 20 },
  { name: "de", label: "🇩🇪 Германия", delay: 50 },
  { name: "w", label: "🇩🇪 Белый список 7a", delay: 0 },
  { name: "s", label: "🚀 Авто выбор", delay: 0 },
]

// The provider's order is meaningful: filtering must not re-sort it.
assert.deepStrictEqual(Model.filterNodes(nodes, "").map(n => n.name), ["AUTO", "nl", "de", "w", "s"])
assert.deepStrictEqual(Model.filterNodes(nodes, "герм").map(n => n.name), ["de"])
assert.strictEqual(Model.formatDelay(0), "—")
assert.strictEqual(Model.formatDelay(42), "42 ms")
assert.strictEqual(Model.usedTraffic({ upload: 5, download: 7 }), 12)
assert.strictEqual(Model.nodeProtocolLine({ type: "vless", network: "tcp", reality: true }), "VLESS · TCP · REALITY")
assert.strictEqual(Model.nodeProtocolLine({ type: "ss", network: "" }), "Shadowsocks")
assert.strictEqual(Model.nodeProtocolLine({ type: "trojan", tls: true }), "Trojan · TLS")
assert.strictEqual(Model.nodeProtocolLine({ kind: "auto" }), "")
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
const ru = (key, english) => key === "vpn.expires" ? "до %1" : english
assert.strictEqual(
  Model.profileMetaLine(sub, ru, fmt, undefined, n => n + " серверов"),
  "59 серверов · до 02.06.2027"
)

// Status precedence: checking -> installed -> error -> busy -> profile -> state.
assert.strictEqual(Model.statusTitle({ statusReady: false }, (k, e) => e), "Checking…")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: false, lastError: "x" }, (k, e) => e), "mihomo not installed")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "x" }, (k, e) => e), "VPN error")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "", busy: true }, (k, e) => e), "Working…")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "", busy: false }, (k, e) => e), "No profiles")
assert.strictEqual(Model.statusTitle({ statusReady: true, installed: true, lastError: "", busy: false, profile: { id: "x" }, connected: true }, (k, e) => e), "Connected")

// Quick routing rule builder and YAML insertion.
assert.deepStrictEqual(Model.routingRule("https://Example.com/path?q=1", "DIRECT"), {
  ok: true,
  rule: "DOMAIN-SUFFIX,example.com,DIRECT"
})
assert.deepStrictEqual(Model.routingRule("192.168.1.10:8080", "PROXY"), {
  ok: true,
  rule: "IP-CIDR,192.168.1.10/32,PROXY,no-resolve"
})
assert.deepStrictEqual(Model.routingRule("192.168.1.0/24", "DIRECT"), {
  ok: true,
  rule: "IP-CIDR,192.168.1.0/24,DIRECT,no-resolve"
})
assert.deepStrictEqual(Model.routingRule("fd00::/8", "DIRECT"), {
  ok: true,
  rule: "IP-CIDR6,fd00::/8,DIRECT,no-resolve"
})
assert.deepStrictEqual(Model.routingRule("::1", "REJECT"), {
  ok: true,
  rule: "IP-CIDR6,::1/128,REJECT,no-resolve"
})
assert.deepStrictEqual(Model.routingRule("*.example.com", "PROXY"), {
  ok: true,
  rule: "DOMAIN-SUFFIX,example.com,PROXY"
})
assert.deepStrictEqual(Model.routingRule("", "DIRECT"), { ok: false })
assert.deepStrictEqual(Model.routingRule("not a domain", "DIRECT"), { ok: false })
assert.deepStrictEqual(Model.routingRule("999.1.1.1", "DIRECT"), { ok: false })

const rulesYaml = "rules:\n  - DOMAIN-SUFFIX,old.test,DIRECT\n  - MATCH,PROXY\n"
assert.strictEqual(
  Model.insertRoutingRule(rulesYaml, "DOMAIN-SUFFIX,example.com,PROXY"),
  "rules:\n  - DOMAIN-SUFFIX,old.test,DIRECT\n  - DOMAIN-SUFFIX,example.com,PROXY\n  - MATCH,PROXY\n"
)
assert.strictEqual(
  Model.insertRoutingRule("rules:\n", "DOMAIN,example.com,DIRECT"),
  "rules:\n  - DOMAIN,example.com,DIRECT\n"
)
assert.strictEqual(
  Model.insertRoutingRule("", "MATCH,DIRECT"),
  "rules:\n  - MATCH,DIRECT\n"
)
assert.strictEqual(Model.routingNewlineIndent("rules:", 6), "  - ")
assert.strictEqual(Model.routingNewlineIndent("  - DOMAIN,a.test,DIRECT", 24), "  - ")
assert.strictEqual(Model.routingNewlineIndent("    proxies:", 12), "      - ")
assert.strictEqual(Model.routingNewlineIndent("    type: select", 16), "    ")
console.log("routing model tests passed")

assert.strictEqual(
  Model.formatRoutingRules("rules:\n- DOMAIN,a.test,DIRECT\n  - MATCH,PROXY\n"),
  "rules:\n  - DOMAIN,a.test,DIRECT\n  - MATCH,PROXY\n"
)
assert.strictEqual(Model.formatRoutingRules("rules:\n  - MATCH,PROXY\n"), "rules:\n  - MATCH,PROXY\n")
console.log("routing format tests passed")

// Routing templates, rule-set builder and detail filters.
assert.ok(Model.routingTemplate("global").includes("MATCH,PROXY"))
assert.ok(Model.routingTemplate("rule-sets").includes("rule-providers:"))
assert.ok(Model.routingTemplate("empty").includes("MATCH,PROXY"))
assert.strictEqual(Model.routingProviderName("ads"), true)
assert.strictEqual(Model.routingProviderName("bad name"), false)
assert.strictEqual(Model.routingProviderFormatFromUrl("https://e.test/a.mrs"), "mrs")
assert.strictEqual(Model.routingProviderFormatFromUrl("https://e.test/a.yaml?x=1"), "yaml")
assert.strictEqual(Model.routingProviderFormatFromUrl("https://e.test/a.txt"), "text")
const providerBlock = Model.routingProviderBlock({
  name: "ads", url: "https://e.test/ads.mrs", behavior: "domain",
  format: "mrs", interval_hours: 24, target: "REJECT"
})
assert.ok(providerBlock.includes("  ads:"))
assert.ok(providerBlock.includes("    interval: 86400"))
assert.ok(providerBlock.includes("    proxy: \"REJECT\""))
assert.strictEqual(Model.routingProviderBlock({
  name: "bad name", url: "https://e.test/a.mrs", behavior: "domain",
  format: "mrs", interval_hours: 24, target: "REJECT"
}), "")
const withProvider = Model.insertRoutingProvider("rules:\n  - MATCH,PROXY\n", providerBlock)
assert.ok(withProvider.startsWith("rule-providers:\n  ads:"))
assert.ok(withProvider.includes("rules:\n  - MATCH,PROXY"))
assert.ok(Model.routingProviderNameTaken(withProvider, "ads"))
assert.strictEqual(Model.routingProviderNameTaken(withProvider, "other"), false)
assert.strictEqual(Model.routingRuleMatches({ target: "DIRECT" }, "direct"), true)
assert.strictEqual(Model.routingRuleMatches({ target: "REJECT" }, "block"), true)
assert.strictEqual(Model.routingRuleMatches({ target: "PROXY" }, "proxy"), true)
assert.strictEqual(Model.routingRuleMatches({ target: "Streaming" }, "groups"), true)
assert.strictEqual(Model.routingRuleMatches({ target: "Streaming" }, "direct"), false)
console.log("routing creation tests passed")

// DNS presets, text fields and source labels.
assert.strictEqual(Model.dnsPresetServers("remote", "cloudflare")[0], "https://1.1.1.1/dns-query")
assert.strictEqual(Model.dnsPresetServers("remote", "yandex").length, 0)
assert.deepStrictEqual(Model.dnsPresetServers("direct", "system"), ["system"])
assert.deepStrictEqual(Model.dnsSplitServers("1.1.1.1, system  https://dns.google/dns-query"), [
  "1.1.1.1", "system", "https://dns.google/dns-query"
])
assert.strictEqual(Model.dnsServersText(["1.1.1.1", "8.8.8.8"]), "1.1.1.1, 8.8.8.8")
assert.strictEqual(Model.dnsPresetFor("remote", ["https://dns.google/dns-query"]), "google")
assert.strictEqual(Model.dnsPresetFor("remote", ["https://example.test/dns-query"]), "custom")
assert.strictEqual(Model.dnsSourceLabel("auto"), "Auto")
assert.strictEqual(Model.dnsSourceLabel("profile"), "Profile")
assert.strictEqual(Model.dnsSummary({ effective: "managed" }), "Omahomo")
assert.ok(Model.dnsWarningText("profile-dns-unusable").includes("disabled"))
assert.ok(Model.dnsWarningText("profile-dns-requires-rules").includes("Profile rules"))
assert.ok(Model.dnsWarningText("system-dns-tun").includes("TUN"))
console.log("dns model tests passed")

// Indented provider maps stay valid when a rule set is appended.
const fourSpace = "rule-providers:\n    ads:\n        type: http\n        behavior: domain\n        url: \"https://example.test/ads.mrs\"\n        path: \"./ruleset/ads.mrs\"\nrules:\n  - MATCH,PROXY\n"
const block = Model.routingProviderBlock({ name: "tracker", url: "https://example.test/t.mrs" })
const inserted = Model.insertRoutingProvider(fourSpace, block)
assert.ok(inserted.includes("\n    tracker:\n        type: http"), inserted)
assert.ok(Model.routingProviderNameTaken(inserted, "tracker"), inserted)
assert.strictEqual(Model.routingProviderNameTaken(inserted, "other"), false)
assert.strictEqual(Model.routingRule("1:2:3", "DIRECT").ok, false)
assert.strictEqual(Model.routingRule("2001:db8::1", "DIRECT").ok, true)
assert.strictEqual(Model.routingRule("2001:db8:1:2:3:4:5:6:7", "DIRECT").ok, false)
console.log("audit model tests passed")

// Host-owned sinks must not receive rich-text markup from untrusted names.
assert.strictEqual(Model.plainText("<b>NL</b> & co"), "b NL /b co")
assert.strictEqual(Model.plainText("a\u0007b\u009fc"), "a b c")
assert.strictEqual(Model.plainText("abcdef", 3), "abc")
assert.strictEqual(Model.plainText("Нидерланды"), "Нидерланды")
assert.strictEqual(Model.plainText(null), "")
assert.strictEqual(Model.plainText(undefined), "")
console.log("plain text model tests passed")

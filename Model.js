function intValue(value, fallback) {
  var number = Number(value)
  if (!isFinite(number)) number = parseInt(value, 10)
  if (!isFinite(number) || Math.abs(number) > 9007199254740991) return fallback
  return Math.trunc(number)
}

// Host-owned text sinks (tooltips, panel headers, hero cards) may render
// AutoText, where `<`, `>` and `&` start markup that can load a resource.
// Provider and server names are untrusted, so strip those characters and
// control codes before such a value leaves the plugin.
function plainText(value, limit) {
  var text = String(value === undefined || value === null ? "" : value)
  text = text.replace(/[\u0000-\u001f\u007f-\u009f]/g, " ")
  text = text.replace(/[<>&]/g, " ")
  text = text.replace(/\s+/g, " ").trim()
  var max = intValue(limit, 0)
  if (max > 0 && text.length > max) text = text.slice(0, max)
  return text
}

function filterNodes(nodes, query) {
  var list = Array.isArray(nodes) ? nodes : []
  var needle = String(query || "").trim().toLowerCase()
  if (needle === "") return list
  var result = []
  for (var i = 0; i < list.length; i++) {
    var node = list[i]
    if (!node) continue
    var haystack = (String(node.label || "") + " " + String(node.name || "")).toLowerCase()
    if (haystack.indexOf(needle) !== -1) result.push(node)
  }
  return result
}

function nodeIndex(nodes, name) {
  var list = Array.isArray(nodes) ? nodes : []
  for (var i = 0; i < list.length; i++) {
    if (list[i] && String(list[i].name) === String(name)) return i
  }
  return 0
}

function formatDelay(delay, fmt) {
  var f = typeof fmt === "function" ? fmt : function(v) { return String(v) }
  var value = intValue(delay, 0)
  return value > 0 ? f(value) + " ms" : "—"
}

function formatBytes(value, fmt) {
  var f = typeof fmt === "function" ? fmt : function(v, d) { return d === undefined ? String(v) : Number(v).toFixed(d) }
  var number = Number(value)
  if (!isFinite(number) || number <= 0) return ""
  if (number < 1024) return f(number, 0) + " B"
  if (number < 1024 ** 2) return f(number / 1024, 1) + " KiB"
  if (number < 1024 ** 3) return f(number / (1024 ** 2), 1) + " MiB"
  if (number < 1024 ** 4) return f(number / (1024 ** 3), number >= 10 * 1024 ** 3 ? 0 : 1) + " GiB"
  return f(number / (1024 ** 4), number >= 10 * 1024 ** 4 ? 0 : 1) + " TiB"
}

function usedTraffic(userinfo) {
  var info = userinfo || {}
  return intValue(info.upload, 0) + intValue(info.download, 0)
}

function captureLabel(mode, tr) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (mode === "system") return t("vpn.captureSystem", "System proxy")
  if (mode === "tun") return t("vpn.captureTun", "TUN")
  return t("vpn.captureSocks", "SOCKS5/HTTP")
}

function layersOf(layers) {
  var value = layers && typeof layers === "object" ? layers : {}
  var result = { socks: !!value.socks, system: !!value.system, tun: !!value.tun }
  if (result.system) result.socks = true
  return result
}

function captureSummary(layers, tr) {
  var value = layersOf(layers)
  // "System proxy" already implies the local listener, so the hero summary
  // hides SOCKS5 in that case to stay on one line.
  if (value.system && value.tun) return captureLabel("system", tr) + " + " + captureLabel("tun", tr)
  if (value.system) return captureLabel("system", tr)
  if (value.tun) return value.socks ? captureLabel("socks", tr) + " + " + captureLabel("tun", tr) : captureLabel("tun", tr)
  return captureLabel("socks", tr)
}

function captureHint(layers, port, tr) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  var value = layersOf(layers)
  var hint
  if (value.system && value.tun) {
    hint = t("vpn.captureHintAll", "All three modes on; the system proxy overlaps TUN")
  } else if (value.system) {
    hint = t("vpn.captureHintSystem", "System proxy; SOCKS5/HTTP on 127.0.0.1:%1")
  } else if (value.tun) {
    hint = value.socks
      ? t("vpn.captureHintSocksTun", "SOCKS5/HTTP for apps, TUN for the rest")
      : t("vpn.captureHintTun", "All traffic via TUN; local proxy off")
  } else {
    hint = t("vpn.captureHintSocks", "Apps set to 127.0.0.1:%1")
  }
  return hint.replace("%1", String(port || 7890))
}

function formatDate(date, locale) {
  if (!date || typeof date.getTime !== "function" || !isFinite(date.getTime())) return ""
  if (typeof Qt !== "undefined" && Qt.locale && locale) {
    try {
      return String(date.toLocaleDateString(Qt.locale(locale), "d MMMM yyyy"))
    } catch (error) {}
  }
  if (typeof Qt !== "undefined" && Qt.formatDate) return String(Qt.formatDate(date, "dd.MM.yyyy"))
  var day = ("0" + date.getDate()).slice(-2)
  var month = ("0" + (date.getMonth() + 1)).slice(-2)
  return day + "." + month + "." + date.getFullYear()
}

function usageText(profile, tr, fmt) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!profile || profile.kind !== "subscription") return ""
  var info = profile.userinfo || {}
  var used = usedTraffic(info)
  var total = intValue(info.total, 0)
  if (used <= 0 || total <= 0) return ""
  return t("vpn.usage", "%1 of %2")
    .replace("%1", formatBytes(used, fmt))
    .replace("%2", formatBytes(total, fmt))
}

function untilText(profile, tr, locale) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!profile || profile.kind !== "subscription") return ""
  var expire = intValue((profile.userinfo || {}).expire, 0)
  if (expire <= 0) return ""
  var stamp = formatDate(new Date(expire * 1000), locale)
  if (stamp === "") return ""
  return t("vpn.expires", "until %1").replace("%1", stamp)
}

function profileUsageLine(profile, tr, fmt, locale) {
  var parts = []
  var usage = usageText(profile, tr, fmt)
  if (usage !== "") parts.push(usage)
  var until = untilText(profile, tr, locale)
  if (until !== "") parts.push(until)
  return parts.join(" · ")
}

function profileMetaLine(profile, tr, fmt, locale, countFn) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!profile) return ""
  var count = intValue(profile.node_count, 0)
  var label = typeof countFn === "function" ? countFn(count) : (count + (count === 1 ? " server" : " servers"))
  var parts = [label]
  var until = untilText(profile, tr, locale)
  if (until !== "") parts.push(until)
  return parts.join(" · ")
}

function protocolType(type) {
  var value = String(type || "").toLowerCase()
  if (value === "vless") return "VLESS"
  if (value === "vmess") return "VMess"
  if (value === "trojan") return "Trojan"
  if (value === "ss") return "Shadowsocks"
  if (value === "hysteria2" || value === "hy2") return "Hysteria2"
  if (value === "tuic") return "TUIC"
  if (value === "wireguard") return "WireGuard"
  if (value === "socks5") return "SOCKS5"
  if (value === "http") return "HTTP"
  return value ? value.toUpperCase() : ""
}

function protocolNetwork(network) {
  var value = String(network || "").toLowerCase()
  if (value === "tcp") return "TCP"
  if (value === "ws") return "WS"
  if (value === "grpc") return "gRPC"
  if (value === "h2") return "HTTP/2"
  if (value === "quic") return "QUIC"
  return value ? value.toUpperCase() : ""
}

function nodeProtocolLine(node) {
  if (!node || node.kind === "auto") return ""
  var parts = []
  var type = protocolType(node.type)
  if (type !== "") parts.push(type)
  var network = protocolNetwork(node.network)
  if (network !== "") parts.push(network)
  if (node.reality) parts.push("REALITY")
  else if (node.tls) parts.push("TLS")
  return parts.join(" \u00b7 ")
}

function nodeTitle(node, tr) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!node) return t("vpn.auto", "Auto")
  if (node.kind === "auto") return t("vpn.auto", "Auto")
  return String(node.label || node.name || "")
}

function statusTitle(vpn, tr) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!vpn || !vpn.statusReady) return t("vpn.checking", "Checking…")
  if (!vpn.installed) return t("vpn.coreMissing", "mihomo not installed")
  if (vpn.lastError !== "") return t("vpn.error", "VPN error")
  if (vpn.busy) return t("vpn.working", "Working…")
  if (!vpn.profile) return t("vpn.noProfiles", "No profiles")
  if (vpn.connected) return t("vpn.connected", "Connected")
  return t("vpn.disconnected", "Disconnected")
}


// Build one native mihomo rule from a domain, IP or subnet.  The panel uses
// this for the "quick rule" form so a newcomer does not have to learn the
// rule syntax before adding a first rule.
function validIPv6(text) {
  var value = String(text || "")
  if (value.indexOf(":") === -1 || value.indexOf(":::") !== -1) return false
  var halves = value.split("::")
  if (halves.length > 2) return false
  var left = halves[0] === "" ? [] : halves[0].split(":")
  var right = halves.length === 2 && halves[1] !== "" ? halves[1].split(":") : []
  var groups = left.concat(right)
  if (groups.length === 0) return false
  for (var i = 0; i < groups.length; i++) {
    if (!/^[0-9A-Fa-f]{1,4}$/.test(groups[i])) return false
  }
  if (halves.length === 2) return groups.length < 8
  return groups.length === 8
}

function routingRule(value, target) {
  var action = String(target || "").toUpperCase()
  if (action !== "DIRECT" && action !== "PROXY" && action !== "REJECT") return { ok: false }
  var text = String(value || "").trim()
  if (text === "") return { ok: false }
  text = text.replace(/^[A-Za-z][A-Za-z0-9+.-]*:\/\//, "")
  if (text.indexOf("//") === 0) text = text.slice(2)
  if (text.indexOf("@") !== -1) text = text.slice(text.lastIndexOf("@") + 1)
  if (text === "") return { ok: false }

  var v4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:\/(\d{1,2}))?$/.exec(text)
  if (v4) {
    for (var i = 1; i <= 4; i++) {
      if (Number(v4[i]) > 255) return { ok: false }
    }
    var prefix = v4[5] === undefined ? 32 : Number(v4[5])
    if (prefix > 32) return { ok: false }
    return {
      ok: true,
      rule: "IP-CIDR," + v4[1] + "." + v4[2] + "." + v4[3] + "." + v4[4] + "/" + prefix + "," + action + ",no-resolve"
    }
  }

  if (text.charAt(0) === "[") {
    var bracket = text.indexOf("]")
    if (bracket > 0) text = text.slice(1, bracket)
  }
  var v6 = /^([0-9A-Fa-f:]+)(?:\/(\d{1,3}))?$/.exec(text)
  if (v6 && validIPv6(v6[1])) {
    var v6prefix = v6[2] === undefined ? 128 : Number(v6[2])
    if (v6prefix > 128) return { ok: false }
    return {
      ok: true,
      rule: "IP-CIDR6," + v6[1] + "/" + v6prefix + "," + action + ",no-resolve"
    }
  }

  var cut = text.search(/[\/?#]/)
  if (cut >= 0) text = text.slice(0, cut)
  var port = /^([^:]+):(\d{1,5})$/.exec(text)
  if (port) text = port[1]
  var late4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(text)
  if (late4) {
    for (var k = 1; k <= 4; k++) {
      if (Number(late4[k]) > 255) return { ok: false }
    }
    return {
      ok: true,
      rule: "IP-CIDR," + late4[1] + "." + late4[2] + "." + late4[3] + "." + late4[4] + "/32," + action + ",no-resolve"
    }
  }
  text = text.replace(/^\*\./, "").replace(/^\.+/, "").replace(/\.+$/, "").toLowerCase()
  if (text === "" || text.length > 253 || text.indexOf("..") !== -1) return { ok: false }
  if (!/^[A-Za-z0-9_](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?$/.test(text)) return { ok: false }
  var labels = text.split(".")
  for (var j = 0; j < labels.length; j++) {
    if (labels[j].length > 63 || /^-|-$/.test(labels[j])) return { ok: false }
  }
  return { ok: true, rule: "DOMAIN-SUFFIX," + text + "," + action }
}

// Insert a rule into the rules list, before a trailing MATCH.  Keeping MATCH
// last is what makes the generated list behave predictably.
function insertRoutingRule(yaml, rule) {
  var text = String(yaml || "").replace(/\r\n/g, "\n")
  var line = String(rule || "").trim()
  if (line === "" || line.indexOf("\n") !== -1) return text
  var trailing = text.charAt(text.length - 1) === "\n"
  var lines = text.split("\n")
  if (trailing) lines.pop()
  var rulesIndex = -1
  for (var i = 0; i < lines.length; i++) {
    if (/^rules:\s*$/.test(lines[i])) { rulesIndex = i; break }
  }
  if (rulesIndex === -1) {
    while (lines.length > 0 && lines[lines.length - 1].trim() === "") lines.pop()
    lines.push("rules:", "  - " + line)
    return lines.join("\n") + "\n"
  }
  var end = rulesIndex + 1
  var prefix = "  - "
  var foundItem = false
  for (i = rulesIndex + 1; i < lines.length; i++) {
    var item = /^(\s*)-\s+/.exec(lines[i])
    if (item) {
      if (!foundItem) { prefix = item[1] + "- "; foundItem = true }
      end = i + 1
      continue
    }
    if (lines[i].trim() === "" || /^\s*#/.test(lines[i])) continue
    break
  }
  var insertAt = end
  for (i = rulesIndex + 1; i < end; i++) {
    if (/^\s*-\s*MATCH(?:,|\s|$)/.test(lines[i])) { insertAt = i; break }
  }
  lines.splice(insertAt, 0, prefix + line)
  return lines.join("\n") + (trailing ? "\n" : "")
}


// Normalise the indentation of the rules list.  A hand-written rule often
// starts with "- " at column zero; mihomo accepts it, but the editor and the
// generated document look tidier with the same two-space indent.
function formatRoutingRules(yaml) {
  var text = String(yaml || "").replace(/\r\n/g, "\n")
  var lines = text.split("\n")
  var inRules = false
  var changed = false
  for (var i = 0; i < lines.length; i++) {
    if (/^rules:\s*$/.test(lines[i])) { inRules = true; continue }
    if (!inRules) continue
    var item = /^\s*-\s+(.+)$/.exec(lines[i])
    if (item) {
      var next = "  - " + item[1]
      if (next !== lines[i]) { lines[i] = next; changed = true }
      continue
    }
    if (lines[i].trim() === "" || /^\s*#/.test(lines[i])) continue
    break
  }
  return changed ? lines.join("\n") : text
}

// Starting documents for the routing editor.  Keep them small: the editor is
// still YAML, the templates only remove the "empty page" problem.
function routingTemplate(kind) {
  var name = String(kind || "global")
  if (name === "rule-sets") {
    return [
      "# Replace the example URL with a mihomo rule-set URL.",
      "rule-providers:",
      "  example:",
      "    type: http",
      "    behavior: domain",
      "    format: mrs",
      "    url: \"https://example.com/rules.mrs\"",
      "    path: \"./ruleset/example.mrs\"",
      "    interval: 86400",
      "    proxy: AUTO",
      "rules:",
      "  - RULE-SET,example,DIRECT",
      "  - MATCH,PROXY",
      ""
    ].join("\n")
  }
  if (name === "empty") return "rules:\n  - MATCH,PROXY\n"
  return "# All traffic uses the selected server.\nrules:\n  - MATCH,PROXY\n"
}

function routingProviderName(value) {
  return /^[A-Za-z0-9_-]{1,64}$/.test(String(value || ""))
}

function routingProviderNameTaken(yaml, name) {
  var wanted = String(name || "")
  if (wanted === "") return false
  var pattern = new RegExp("^\\s+" + wanted.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ":\\s*$")
  var lines = String(yaml || "").replace(/\r\n/g, "\n").split("\n")
  var inBlock = false
  for (var i = 0; i < lines.length; i++) {
    var line = lines[i]
    if (/^rule-providers:\s*$/.test(line)) {
      inBlock = true
      continue
    }
    if (inBlock && line !== "" && !/^\s/.test(line)) inBlock = false
    if (inBlock && pattern.test(line)) return true
  }
  return false
}

function routingProviderFormatFromUrl(url) {
  var value = String(url || "").split("?")[0].toLowerCase()
  if (/\.ya?ml$/.test(value)) return "yaml"
  if (/\.txt$/.test(value)) return "text"
  return "mrs"
}

function routingProviderBlock(fields) {
  var data = fields || {}
  var name = String(data.name || "")
  var behavior = String(data.behavior || "domain").toLowerCase()
  var format = String(data.format || "mrs").toLowerCase()
  var url = String(data.url || "")
  var target = String(data.target || "PROXY")
  var hours = intValue(data.interval_hours, 24)
  if (!routingProviderName(name) || url === "" || target === "") return ""
  if (["domain", "ipcidr", "classical"].indexOf(behavior) === -1) return ""
  if (["mrs", "yaml", "text"].indexOf(format) === -1) return ""
  hours = Math.max(1, Math.min(168, hours))
  var extension = format === "mrs" ? "mrs" : (format === "yaml" ? "yaml" : "txt")
  return [
    "  " + name + ":",
    "    type: http",
    "    behavior: " + behavior,
    "    format: " + format,
    "    url: " + JSON.stringify(url),
    "    path: " + JSON.stringify("./ruleset/" + name + "." + extension),
    "    interval: " + String(hours * 3600),
    "    proxy: " + JSON.stringify(target),
    ""
  ].join("\n")
}

// Insert a provider block before the next top-level key.  When the document
// has no rule-providers section, put it immediately before rules.
function insertRoutingProvider(yaml, block) {
  var text = String(yaml || "").replace(/\r\n/g, "\n")
  var snippet = String(block || "").replace(/\r\n/g, "\n")
  if (snippet === "") return text
  var trailing = text.charAt(text.length - 1) === "\n"
  var lines = text.split("\n")
  if (trailing) lines.pop()
  var header = -1
  for (var i = 0; i < lines.length; i++) {
    if (/^rule-providers:\s*$/.test(lines[i])) { header = i; break }
  }
  if (header !== -1) {
    var insertAt = lines.length
    var entryIndent = "  "
    var fieldIndent = "    "
    var entrySeen = false
    for (i = header + 1; i < lines.length; i++) {
      var existing = lines[i]
      if (existing.trim() === "") continue
      if (!/^\s/.test(existing)) { insertAt = i; break }
      var leading = (existing.match(/^\s+/) || ["  "])[0]
      if (!entrySeen) {
        entryIndent = leading
        entrySeen = true
      } else {
        fieldIndent = leading
        break
      }
    }
    // Follow the indentation the profile already uses; two-space defaults
    // would corrupt a four-space rule-providers map.
    if (entryIndent !== "  " || fieldIndent !== "    ") {
      snippet = snippet.split("\n").map(function(line) {
        var match = /^\s+/.exec(line)
        if (!match) return line
        var width = match[0].length
        if (width <= 2) return entryIndent + line.slice(width)
        return fieldIndent + line.slice(width)
      }).join("\n")
    }
    for (i = header + 1; i < lines.length; i++) {
      if (/^[A-Za-z][A-Za-z0-9_-]*:/.test(lines[i])) { insertAt = i; break }
    }
    lines.splice(insertAt, 0, snippet.replace(/\n$/, ""))
    return lines.join("\n") + (trailing ? "\n" : "")
  }
  var rules = -1
  for (i = 0; i < lines.length; i++) {
    if (/^rules:\s*$/.test(lines[i])) { rules = i; break }
  }
  var addition = ["rule-providers:", snippet.replace(/\n$/, "")]
  if (rules === -1) {
    while (lines.length > 0 && lines[lines.length - 1].trim() === "") lines.pop()
    lines = lines.concat(addition)
  } else {
    lines.splice(rules, 0, addition[0], addition[1])
  }
  return lines.join("\n") + "\n"
}

function routingRuleMatches(meta, filter) {
  var target = String((meta && meta.target) || "")
  var value = String(filter || "all")
  if (value === "all") return true
  if (value === "direct") return target === "DIRECT"
  if (value === "block") return target.indexOf("REJECT") === 0
  if (value === "proxy") return target === "PROXY" || target === "AUTO"
  if (value === "groups") {
    return target !== "DIRECT" && target.indexOf("REJECT") !== 0
      && target !== "PROXY" && target !== "AUTO"
  }
  return true
}

// The indentation a new line should get after Enter in the YAML editor.
function routingNewlineIndent(text, cursor) {
  var value = String(text || "")
  var pos = Math.max(0, Math.min(Number(cursor) || 0, value.length))
  var start = value.lastIndexOf("\n", pos - 1) + 1
  var line = value.slice(start, pos)
  var indent = (line.match(/^ */) || [""])[0]
  var trimmed = line.trim()
  if (trimmed === "rules:" || trimmed === "proxy-groups:") return "  - "
  if (trimmed === "proxies:") return indent + "  - "
  if (/^-\s/.test(trimmed) || trimmed === "-") return indent + "- "
  if (trimmed === "") return indent
  if (/:\s*$/.test(trimmed)) return indent + "  "
  return indent
}

// DNS presets are display helpers only. The backend validates every value
// again, so a stale entry or a hand-edited state cannot inject YAML.
var DNS_PRESETS = {
  remote: [
    { key: "cloudflare", label: "Cloudflare", servers: ["https://1.1.1.1/dns-query"] },
    { key: "google", label: "Google", servers: ["https://dns.google/dns-query"] },
    { key: "quad9", label: "Quad9", servers: ["https://dns.quad9.net/dns-query"] },
    { key: "adguard", label: "AdGuard", servers: ["https://dns.adguard-dns.com/dns-query"] }
  ],
  direct: [
    { key: "system", label: "System", servers: ["system"] },
    { key: "cloudflare", label: "Cloudflare", servers: ["https://1.1.1.1/dns-query"] },
    { key: "google", label: "Google", servers: ["https://dns.google/dns-query"] }
  ]
}

function dnsPresets(kind, t) {
  var list = DNS_PRESETS[String(kind)] || []
  var translate = typeof t === "function" ? t : function(key, fallback) { return fallback }
  var result = []
  for (var i = 0; i < list.length; i++) {
    var item = list[i]
    result.push({
      key: item.key,
      label: item.key === "system" ? translate("vpn.dnsSourceSystem", "System") : item.label,
      servers: item.servers.slice(0)
    })
  }
  return result
}

function dnsPresetServers(kind, key) {
  var list = DNS_PRESETS[String(kind)] || []
  for (var i = 0; i < list.length; i++) {
    if (list[i].key === String(key)) return list[i].servers.slice(0)
  }
  return []
}

function dnsServersText(servers) {
  var list = Array.isArray(servers) ? servers : []
  return list.join(", ")
}

function dnsSplitServers(text) {
  var parts = String(text || "").split(/[\s,]+/)
  var result = []
  for (var i = 0; i < parts.length; i++) {
    var value = parts[i].trim()
    if (value !== "") result.push(value)
  }
  return result
}

function dnsPresetFor(kind, servers) {
  var current = Array.isArray(servers) ? servers : []
  var list = DNS_PRESETS[String(kind)] || []
  for (var i = 0; i < list.length; i++) {
    if (list[i].servers.length !== current.length) continue
    var match = true
    for (var j = 0; j < current.length; j++) {
      if (list[i].servers[j] !== current[j]) {
        match = false
        break
      }
    }
    if (match) return list[i].key
  }
  return "custom"
}

function dnsSourceLabel(value, t) {
  var translate = typeof t === "function" ? t : function(key, fallback) { return fallback }
  var mode = String(value || "auto")
  if (mode === "profile") return translate("vpn.dnsSourceProfile", "Profile")
  if (mode === "managed") return translate("vpn.dnsSourceManaged", "Omahomo")
  if (mode === "system") return translate("vpn.dnsSourceSystem", "System")
  return translate("vpn.dnsSourceAuto", "Auto")
}

function dnsSummary(value, t) {
  var data = value && typeof value === "object" ? value : {}
  var translate = typeof t === "function" ? t : function(key, fallback) { return fallback }
  return dnsSourceLabel(data.effective || data.mode, translate)
}

function dnsWarningText(code, t) {
  var translate = typeof t === "function" ? t : function(key, fallback) { return fallback }
  if (String(code) === "profile-dns-unusable") {
    return translate("vpn.dnsProfileUnusable", "This profile has a dns: block but it is disabled or has no nameserver. Omahomo DNS is used instead.")
  }
  if (String(code) === "profile-dns-requires-rules") {
    return translate("vpn.dnsProfileRequiresRules", "Profile DNS is used only together with Profile rules. Omahomo DNS is used instead.")
  }
  if (String(code) === "system-dns-tun") {
    return translate("vpn.dnsSystemTun", "System DNS is used with TUN. If your resolver is only reachable outside the tunnel, domains may not resolve.")
  }
  return ""
}

if (typeof module !== "undefined") {
  module.exports = {
    intValue: intValue,
    plainText: plainText,
    filterNodes: filterNodes,
    nodeIndex: nodeIndex,
    formatDelay: formatDelay,
    formatBytes: formatBytes,
    usedTraffic: usedTraffic,
    captureLabel: captureLabel,
    layersOf: layersOf,
    captureSummary: captureSummary,
    captureHint: captureHint,
    formatDate: formatDate,
    usageText: usageText,
    untilText: untilText,
    profileUsageLine: profileUsageLine,
    profileMetaLine: profileMetaLine,
    protocolType: protocolType,
    protocolNetwork: protocolNetwork,
    nodeProtocolLine: nodeProtocolLine,
    nodeTitle: nodeTitle,
    statusTitle: statusTitle,
    routingRule: routingRule,
    insertRoutingRule: insertRoutingRule,
    formatRoutingRules: formatRoutingRules,
    routingNewlineIndent: routingNewlineIndent,
    routingTemplate: routingTemplate,
    routingProviderName: routingProviderName,
    routingProviderNameTaken: routingProviderNameTaken,
    routingProviderFormatFromUrl: routingProviderFormatFromUrl,
    routingProviderBlock: routingProviderBlock,
    insertRoutingProvider: insertRoutingProvider,
    routingRuleMatches: routingRuleMatches,
    dnsPresets: dnsPresets,
    dnsPresetServers: dnsPresetServers,
    dnsServersText: dnsServersText,
    dnsSplitServers: dnsSplitServers,
    dnsPresetFor: dnsPresetFor,
    dnsSourceLabel: dnsSourceLabel,
    dnsSummary: dnsSummary,
    dnsWarningText: dnsWarningText
  }
}

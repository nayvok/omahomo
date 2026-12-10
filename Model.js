function intValue(value, fallback) {
  var number = parseInt(value, 10)
  return isFinite(number) ? number : fallback
}

function sectionOrder(section) {
  if (section === "auto") return 0
  if (section === "countries") return 1
  if (section === "manual") return 2
  if (section === "whitelist") return 3
  return 4
}

function sortKey(label) {
  return String(label || "").replace(/^[^0-9A-Za-z\u0400-\u04FF]+/, "").toLowerCase()
}

function sortNodes(nodes, locale) {
  var list = Array.isArray(nodes) ? nodes.slice() : []
  return list.sort(function(a, b) {
    var orderA = sectionOrder(a.section)
    var orderB = sectionOrder(b.section)
    if (orderA !== orderB) return orderA - orderB
    var keyA = sortKey(a.label)
    var keyB = sortKey(b.label)
    try { return keyA.localeCompare(keyB, locale || undefined) } catch (error) { return keyA < keyB ? -1 : (keyA > keyB ? 1 : 0) }
  })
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

function sectionLabel(section, tr) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (section === "auto") return t("vpn.sectionAuto", "Auto")
  if (section === "countries") return t("vpn.sectionCountries", "Countries")
  if (section === "manual") return t("vpn.sectionManual", "Mine")
  if (section === "whitelist") return t("vpn.sectionWhitelist", "Whitelists")
  return t("vpn.sectionService", "Service")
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

function formatGiB(value, fmt) {
  var f = typeof fmt === "function" ? fmt : function(v, d) { return d === undefined ? String(v) : Number(v).toFixed(d) }
  var number = Number(value)
  if (!isFinite(number) || number <= 0) return ""
  if (number < 1024 ** 3) return f(number / (1024 ** 2), 1) + " MiB"
  return f(number / (1024 ** 3), number >= 10 * 1024 ** 3 ? 0 : 1) + " GiB"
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

function subscriptionLine(sub, tr, fmt, locale) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!sub) return ""
  var parts = []
  parts.push(String(sub.provider || "VPN"))
  if (sub.node_count) parts.push(String(sub.node_count))
  var info = sub.userinfo || {}
  var used = usedTraffic(info)
  var total = intValue(info.total, 0)
  if (used > 0 && total > 0) parts.push(formatBytes(used, fmt) + " / " + formatBytes(total, fmt))
  return parts.join(" · ")
}

function expiryLine(sub, tr, locale) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!sub) return ""
  var info = sub.userinfo || {}
  var expire = intValue(info.expire, 0)
  if (expire <= 0) return t("vpn.expiryUnknown", "no expiry")
  var date = new Date(expire * 1000)
  return t("vpn.expires", "until %1").replace("%1", String(Qt.formatDate(date, "dd.MM.yyyy")))
}

function formatUpdated(timestamp, locale) {
  var value = intValue(timestamp, 0)
  if (value <= 0) return ""
  return String(Qt.formatDateTime(new Date(value * 1000), "dd.MM.yyyy HH:mm"))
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
    hint = t("vpn.captureHintAll", "SOCKS5/HTTP, the system proxy and TUN are on; the system proxy overlaps with TUN")
  } else if (value.system) {
    hint = t("vpn.captureHintSystem", "Apps that honour the desktop proxy; SOCKS5/HTTP is also listening on 127.0.0.1:%1")
  } else if (value.tun) {
    hint = value.socks
      ? t("vpn.captureHintSocksTun", "SOCKS5/HTTP for apps that point at it, TUN for everything else")
      : t("vpn.captureHintTun", "All traffic through TUN; the local SOCKS5/HTTP listener is off")
  } else {
    hint = t("vpn.captureHintSocks", "Apps pointed at SOCKS5 or HTTP 127.0.0.1:%1")
  }
  return hint.replace("%1", String(port || ""))
}

function formatDate(date) {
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

function untilText(profile, tr) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!profile || profile.kind !== "subscription") return ""
  var expire = intValue((profile.userinfo || {}).expire, 0)
  if (expire <= 0) return ""
  return t("vpn.expires", "until %1").replace("%1", formatDate(new Date(expire * 1000)))
}

function profileUsageLine(profile, tr, fmt) {
  var parts = []
  var usage = usageText(profile, tr, fmt)
  if (usage !== "") parts.push(usage)
  var until = untilText(profile, tr)
  if (until !== "") parts.push(until)
  return parts.join(" · ")
}

function profileMetaLine(profile, tr, fmt, locale, countFn) {
  var t = typeof tr === "function" ? tr : function(key, english) { return english }
  if (!profile) return ""
  var count = intValue(profile.node_count, 0)
  var label = typeof countFn === "function" ? countFn(count) : (count + (count === 1 ? " server" : " servers"))
  var parts = [label]
  var until = untilText(profile, tr)
  if (until !== "") parts.push(until)
  return parts.join(" · ")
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

if (typeof module !== "undefined") {
  module.exports = {
    intValue: intValue,
    sortNodes: sortNodes,
    filterNodes: filterNodes,
    sectionLabel: sectionLabel,
    nodeIndex: nodeIndex,
    formatDelay: formatDelay,
    formatGiB: formatGiB,
    formatBytes: formatBytes,
    usedTraffic: usedTraffic,
    subscriptionLine: subscriptionLine,
    expiryLine: expiryLine,
    formatUpdated: formatUpdated,
    captureLabel: captureLabel,
    layersOf: layersOf,
    captureSummary: captureSummary,
    captureHint: captureHint,
    formatDate: formatDate,
    usageText: usageText,
    untilText: untilText,
    profileUsageLine: profileUsageLine,
    profileMetaLine: profileMetaLine,
    nodeTitle: nodeTitle,
    statusTitle: statusTitle
  }
}

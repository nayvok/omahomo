import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

Panel {
  id: root
  moduleName: "io.github.nayvok.omahomo"
  ipcTarget: "io.github.nayvok.omahomo"
  manageIpc: false

  // Bar widgets are instantiated once per monitor, so each one owns a small
  // state bridge. The Python helper behind it is shared through the filesystem
  // and the mihomo controller; polling is cheap and actions are idempotent.
  Service { id: vpnService; settings: root.settings }
  readonly property var vpn: vpnService

  Connections {
    target: vpnService
    function onRoutingDetailChanged() {
      if (root.routingDetailPendingId === "") return
      if (String(vpnService.routingDetailFor || "") !== root.routingDetailPendingId) return
      if (!vpnService.routingDetail) return
      root.routingDetailPendingId = ""
      root.page = 6
      root.focusContent()
    }
  }

  readonly property color foreground: root.barForeground
  readonly property color urgent: bar ? bar.urgent : Commons.Color.urgent
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property color accent: Commons.Color.accent
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property string cardFill: bar ? Style.hoverFillFor(bar.foreground, Commons.Color.accent) : "transparent"

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  // 0 = main, 1 = settings, 2 = profile details, 3 = add profile,
  // 4 = advanced settings, 5 = routing, 6 = routing profile details.
  // The panel is keyboard driven on the main page; the other pages focus
  // their fields directly.
  property int page: 0
  property bool cursorActive: false
  // 0 header, 1 modes, 2 server row, 3 server list
  property int focusSection: 0
  property int headerIndex: 0
  property int modeIndex: 0
  property int nodeCursor: 0
  property bool serverListOpen: false
  property string search: ""
  property string addDraft: ""
  property bool addFromMain: false
  property string detailsProfileId: ""
  property string detailsName: ""
  property string detailsYaml: ""
  property string detailsIntervalDraft: "6"
  property string detailsNotice: ""
  property string detailsSourceError: ""
  property string detailsSourceRequest: ""
  property bool detailsSourceQueued: false
  property bool detailsDirty: false
  property bool detailsYamlOpen: false
  property bool detailsDeletePrompt: false
  property string routingDraft: ""
  property bool routingPending: false
  property string portDraft: ""
  property string tunMtuDraft: "1500"
  property bool profilePending: false
  property string profileNotice: ""
  property string routingNotice: ""
  property string routingDetailId: ""
  property string routingDetailPendingId: ""
  property bool routingDetailDeletePrompt: false
  property bool routingDetailDirectOpen: false
  property bool routingDetailProxyOpen: false
  property bool routingDetailBlockOpen: false
  property int routingEditReturnPage: 5
  property string routingEditId: ""
  property string routingEditName: ""
  property bool routingEditGlobalProxy: true
  property string routingEditDirectSites: ""
  property string routingEditDirectIps: ""
  property string routingEditProxySites: ""
  property string routingEditProxyIps: ""
  property string routingEditBlockSites: ""
  property string routingEditBlockIps: ""
  property bool routingEditDirectOpen: false
  property bool routingEditProxyOpen: false
  property bool routingEditBlockOpen: false
  property bool routingEditPending: false
  property string routingEditError: ""
  property string captureNotice: ""
  property string hoveredProfile: ""
  property string hoveredRoute: ""
  property bool copied: false
  // Preview hooks for `omarchy agent look plugin --set`.
  property bool previewConnected: false
  property bool previewBusy: false
  property bool previewError: false
  property bool previewOff: false

  // The scroll bars sit in the panel's own padding instead of over the text.
  // Content width stays symmetric: the flickable reaches this far to the
  // right and its column subtracts the same amount.
  readonly property real scrollReach: Math.max(0, panel.padding - Style.space(4))

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function t(key, fallback) {
    var value = strings.t(key)
    return value === key ? fallback : value
  }

  // The inherited Panel.open()/close() names collide with the ShellIpc
  // methods of the same name in this component's scope, so drive the exposed
  // controller alias directly. Both the bar button and the IPC use these.
  function open() { root.controller.show() }
  function close() { root.controller.hide() }
  function toggle() { root.opened ? root.controller.hide() : root.controller.show() }

  // The bar and the panel hero use the same Nerd Font shield family as the
  // rest of the shell: outline when off, check when up, alert on failure.
  function vpnGlyph() {
    if (root.previewError || (vpn && vpn.lastError !== "")) return "󰻌"
    if (root.previewOff) return "󰦞"
    if (root.previewConnected || (vpn && vpn.connected)) return "󰕥"
    return "󰦞"
  }

  function serverCountLabel(count) {
    var value = strings.tn("vpn.serverCount", count)
    if (value === "vpn.serverCount") value = count === 1 ? "%1 server" : "%1 servers"
    return value.arg(Commons.I18n.formatNumber(count))
  }

  readonly property var serverModel: {
    if (!vpn) return []
    // Keep the provider's order: many subscriptions put their auto entry,
    // regions and whitelists where they want them, and that order is information.
    return Model.filterNodes(vpn.nodes, search)
  }
  readonly property var currentNode: {
    if (!vpn) return null
    for (var i = 0; i < vpn.nodes.length; i++) {
      if (vpn.nodes[i] && vpn.nodes[i].current) return vpn.nodes[i]
    }
    return vpn.nodes.length > 0 ? vpn.nodes[0] : null
  }
  readonly property string exitIp: vpn ? String(vpn.exitIp || "") : ""
  function profileDisplayName(profile) {
    if (!profile) return ""
    var name = String(profile.name || "")
    if (profile.kind === "manual" && (name === "" || name === "My servers" || name === "Мои серверы")) {
      return t("vpn.manualTitle", "My servers")
    }
    if (profile.kind === "local" && name === "Local config") return t("vpn.localProfile", "Local profile")
    return name || String(profile.provider || "")
  }

  function profileById(id) {
    if (!vpn || !Array.isArray(vpn.profiles)) return null
    for (var i = 0; i < vpn.profiles.length; i++) {
      if (String(vpn.profiles[i].id || "") === String(id || "")) return vpn.profiles[i]
    }
    return null
  }

  readonly property var detailProfile: profileById(detailsProfileId)

  function openProfileDetails(id) {
    var profile = profileById(id)
    if (!profile) return
    detailsProfileId = String(id || "")
    detailsName = root.profileDisplayName(profile)
    detailsIntervalDraft = String(profile.interval_hours || 6)
    detailsNotice = ""
    detailsDeletePrompt = false
    root.resetDetailsSource()
    page = 2
    // Only a local YAML profile has an editor. A managed subscription keeps
    // its source as an implementation detail; its details page shows traffic
    // and expiry instead.
    if (profile.kind === "local") Qt.callLater(function() { root.reloadProfileSource() })
  }

  function resetDetailsSource() {
    detailsYaml = ""
    detailsSourceError = ""
    detailsSourceRequest = ""
    detailsSourceQueued = false
    detailsDirty = false
    detailsYamlOpen = false
  }

  function reloadProfileSource() {
    if (detailsProfileId === "" || !vpn) return
    var content = contentItem()
    if (!content || !content.sourceProcess) return
    // Reopening the page while a read is still running must not kill it:
    // killing produced an empty result, which surfaced as a bogus YAML error.
    if (content.sourceProcess.running) {
      detailsSourceQueued = true
      return
    }
    detailsSourceQueued = false
    detailsSourceError = ""
    detailsSourceRequest = detailsProfileId
    content.sourceProcess.command = [vpn.helper, "profile", "source", detailsProfileId]
    content.sourceProcess.running = true
  }

  function saveDetailsName() {
    if (!vpn || !detailProfile || detailsName.trim() === "" || vpn.busy) return
    if (detailsName.trim() === root.profileDisplayName(detailProfile)) return
    vpn.renameProfile(detailsProfileId, detailsName.trim())
  }

  function saveDetailsYaml() {
    if (!vpn || !detailProfile || detailsDirty === false || vpn.busy) return
    if (detailProfile.kind !== "local") return
    vpn.setProfileSource(detailsProfileId, detailsYaml)
    // Keep the buffer dirty until the helper confirms the write; a failed save
    // must be retryable instead of looking successful.
  }

  function setDetailsAutoUpdate(value) {
    if (!vpn || !detailProfile || vpn.busy) return
    vpn.setProfileOptions(detailsProfileId, { auto_update: value === true })
  }

  function applyDetailsInterval() {
    if (!vpn || !detailProfile || vpn.busy) return
    var hours = parseInt(detailsIntervalDraft, 10)
    if (!isFinite(hours) || hours < 1 || hours > 168) {
      detailsNotice = t("vpn.updateIntervalInvalid", "Interval must be 1–168 hours")
      return
    }
    detailsNotice = ""
    vpn.setProfileOptions(detailsProfileId, { interval_hours: hours })
  }

  function openHomepage() {
    if (!detailProfile || !detailProfile.homepage) return
    Qt.openUrlExternally(String(detailProfile.homepage))
  }

  function detailSizeText(bytes) {
    var value = Number(bytes || 0)
    if (!isFinite(value) || value < 0) return ""
    var amount = value / (1024 * 1024 * 1024)
    var unit = root.t("vpn.unitGb", "GB")
    if (amount >= 1024) {
      amount = amount / 1024
      unit = root.t("vpn.unitTb", "TB")
    }
    var rounded = Math.round(amount * 10) / 10
    return Commons.I18n.formatNumber(rounded, rounded % 1 === 0 ? 0 : 1) + " " + unit
  }

  function detailTraffic() {
    if (!detailProfile || detailProfile.kind !== "subscription") return ""
    var info = detailProfile.userinfo || {}
    var total = Number(info.total || 0)
    if (!isFinite(total) || total <= 0) return ""
    var used = Number(info.download || 0) + Number(info.upload || 0)
    if (!isFinite(used) || used < 0) used = 0
    return root.t("vpn.trafficOf", "%1 of %2")
      .arg(root.detailSizeText(used))
      .arg(root.detailSizeText(total))
  }

  function detailExpiry() {
    if (!detailProfile || detailProfile.kind !== "subscription") return ""
    var info = detailProfile.userinfo || {}
    var expire = Number(info.expire || 0)
    if (!isFinite(expire) || expire <= 0) return ""
    var date = new Date(expire * 1000)
    try {
      return date.toLocaleDateString(Qt.locale(Commons.I18n.formatLocale), "d MMM yyyy")
    } catch (error) {
      return Qt.formatDate(date, "dd.MM.yyyy")
    }
  }

  function detailNodeCount() {
    if (!detailProfile || detailProfile.kind !== "subscription") return ""
    var count = parseInt(detailProfile.node_count, 10)
    if (!isFinite(count) || count <= 0) return ""
    return Commons.I18n.formatNumber(count)
  }

  function detailUpdated() {
    if (!detailProfile || detailProfile.kind !== "subscription") return ""
    var stamp = parseInt(detailProfile.updated_at, 10)
    if (!isFinite(stamp) || stamp <= 0) return ""
    var date = new Date(stamp * 1000)
    try {
      return date.toLocaleString(Qt.locale(Commons.I18n.formatLocale), "d MMM yyyy, HH:mm")
    } catch (error) {
      return Qt.formatDateTime(date, "dd.MM.yyyy HH:mm")
    }
  }

  readonly property string heroTitle: {
    if (!vpn) return t("vpn.title", "VPN")
    if (vpn.profile) return root.profileDisplayName(vpn.profile)
    return "Omahomo"
  }
  readonly property string heroMeta: {
    if (!vpn || !vpn.statusReady) return t("vpn.checking", "Checking…")
    if (!vpn.installed) return t("vpn.coreMissing", "mihomo not installed")
    if (vpn.lastError !== "") return t("vpn.error", "VPN error")
    if (vpn.busy) {
      if (vpn.actionName === "connect") return t("vpn.connecting", "Connecting…")
      if (vpn.actionName === "disconnect") return t("vpn.disconnecting", "Disconnecting…")
      if (vpn.actionName === "capture") return t("vpn.applying", "Applying…")
      return t("vpn.working", "Working…")
    }
    if (!vpn.profile) return t("vpn.noProfiles", "No profiles")
    return vpn.connected ? t("vpn.connected", "Connected") : t("vpn.disconnected", "Disconnected")
  }
  readonly property bool showError: !!vpn && vpn.lastError !== ""
  readonly property bool showCoreMissing: !!vpn && vpn.statusReady && !vpn.installed
  readonly property bool showNoProfiles: !!vpn && vpn.statusReady && vpn.installed && !vpn.hasProfiles && !vpn.busy
  readonly property bool showTunSetup: !!vpn && vpn.statusReady && vpn.installed && vpn.hasProfiles && !vpn.tunReady
  readonly property bool showServers: !!vpn && !!vpn.profile
  readonly property string usageLine: {
    if (!vpn || !vpn.profile) return ""
    return Model.profileUsageLine(vpn.profile, root.t, Commons.I18n.formatNumber, Commons.I18n.formatLocale)
  }
  readonly property real trafficRatio: {
    if (!vpn || !vpn.profile) return -1
    var info = vpn.profile.userinfo || {}
    var total = Number(info.total || 0)
    if (!isFinite(total) || total <= 0) return -1
    var used = Number(info.download || 0) + Number(info.upload || 0)
    if (!isFinite(used) || used < 0) used = 0
    return Math.max(0, Math.min(1, used / total))
  }
  readonly property string captureHintText: {
    if (root.captureNotice !== "") return root.captureNotice
    return vpn ? Model.captureHint(vpn.captureLayers, vpn.port, root.t) : ""
  }
  readonly property var modes: ["socks", "system", "tun"]

  function setHeaderCursor(index) {
    cursorActive = true
    focusSection = 0
    headerIndex = index
  }

  function setModeCursor(index) {
    cursorActive = true
    focusSection = 1
    modeIndex = Math.max(0, Math.min(2, index))
  }

  function setServerCursor() {
    cursorActive = true
    focusSection = 2
  }

  function contentItem() {
    return panel.loadedContent
  }

  function focusContent() {
    if (panel.loadedContent) panel.loadedContent.forceActiveFocus()
  }

  function openServerList() {
    if (!showServers) return
    if (!serverListOpen) {
      root.holdPanelHeight()
      serverListOpen = true
      nodeCursor = Model.nodeIndex(serverModel, vpn ? (vpn.selectedKind === "auto" ? "AUTO" : vpn.selected) : "AUTO")
      Qt.callLater(function() {
        var list = contentItem() ? contentItem().serverList : null
        if (list) list.positionViewAtIndex(nodeCursor, ListView.Contain)
      })
    }
    focusSection = 3
    focusContent()
  }

  function closeServerList() {
    root.holdPanelHeight()
    serverListOpen = false
    focusSection = 2
    focusContent()
  }

  // While the list expands or collapses, let the card follow its height
  // directly. The panel's own height animation would otherwise lag behind
  // the list and leave an empty strip at the bottom. It takes over again
  // once the list has settled.
  function holdPanelHeight() {
    if (panel) panel.heightLive = false
    listHeightTimer.restart()
  }

  Timer {
    id: listHeightTimer
    interval: 240
    onTriggered: if (panel) panel.heightLive = true
  }

  function activateCursor() {
    if (!vpn) return
    if (page === 1) return
    if (vpn.busy) {
      root.showCaptureNotice(t("vpn.busy", "Please wait…"))
      return
    }
    if (!cursorActive) {
      cursorActive = true
      focusSection = 0
      return
    }
    if (focusSection === 0) {
      if (headerIndex === 0) vpn.toggle()
      else page = 1
    } else if (focusSection === 1) {
      var layer = modes[modeIndex]
      if (layer === "tun" && !vpn.tunReady) root.showCaptureNotice(t("vpn.tunNotReady", "TUN access is not configured"))
      else if (!vpn.toggleCapture(layer)) root.showCaptureNotice(t("vpn.actionFailed", "Action failed"))
    } else if (focusSection === 2) {
      openServerList()
    } else if (focusSection === 3) {
      var node = serverModel[nodeCursor]
      if (node) vpn.selectNode(node.name)
    }
  }

  function moveCursor(dx, dy) {
    if (page === 1) return
    if (!vpn) return
    if (!cursorActive) {
      cursorActive = true
      focusSection = 0
      return
    }
    if (dy !== 0) {
      if (focusSection === 0) {
        if (dy > 0) focusSection = 1
      } else if (focusSection === 1) {
        if (dy < 0) focusSection = 0
        else if (showServers) focusSection = 2
      } else if (focusSection === 2) {
        if (dy < 0) focusSection = 1
        else if (serverListOpen) openServerList()
      } else if (focusSection === 3) {
        if (dy < 0 && nodeCursor <= 0) {
          focusSection = 2
          focusContent()
        } else if (dy < 0) {
          nodeCursor = Math.max(0, nodeCursor - 1)
        } else {
          nodeCursor = Math.min(serverModel.length - 1, nodeCursor + 1)
        }
      }
    }
    if (dx !== 0) {
      if (focusSection === 0) {
        headerIndex = Math.max(0, Math.min(1, headerIndex + dx))
      } else if (focusSection === 1) {
        modeIndex = Math.max(0, Math.min(2, modeIndex + dx))
      }
    }
  }

  function closeOrBack() {
    if (page === 3) {
      page = addFromMain ? 0 : 1
      addDraft = ""
      addFromMain = false
      focusContent()
    } else if (page === 7) {
      root.closeRoutingEditor()
    } else if (page === 6) {
      root.closeRoutingDetails()
    } else if (page === 4 || page === 5) {
      page = 1
      focusContent()
    } else if (page === 2) {
      page = 1
      detailsProfileId = ""
      root.resetDetailsSource()
      focusContent()
    } else if (page === 1) {
      page = 0
      focusContent()
    } else if (serverListOpen) {
      closeServerList()
    } else {
      root.close()
    }
  }

  function handleTextKey(text, modifiers) {
    if (!vpn || page !== 0) return
    if (modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) return
    if (text === "r" || text === "R") vpn.refresh()
    else if (text === "t" || text === "T") vpn.testAll()
    else if (text === "c" || text === "C") {
      if (exitIp !== "") {
        vpn.copyText(exitIp)
        copied = true
        copiedTimer.restart()
      }
    } else if (text === "d" || text === "D") vpn.disconnect()
    else if (text === "s" || text === "S") page = 1
    else if (text === "a" || text === "A") root.openAddPage(true)
    else if (text === "/") {
      if (!showServers) return
      root.openServerList()
      Qt.callLater(function() {
        if (panel.loadedContent) panel.loadedContent.searchField.forceActiveFocus()
      })
    }
  }

  function openAddPage(fromMain) {
    addDraft = ""
    addFromMain = fromMain === true
    page = 3
    Qt.callLater(function() {
      if (panel.loadedContent && panel.loadedContent.addInput) {
        panel.loadedContent.addInput.forceActiveFocus()
      }
    })
  }

  function addInputKind(text) {
    var value = String(text || "").trim()
    if (value === "") return "empty"
    var lines = value.split(/\r?\n/)
    var meaningful = []
    for (var i = 0; i < lines.length; i++) {
      var line = String(lines[i] || "").trim()
      if (line !== "" && line.charAt(0) !== "#") meaningful.push(line)
    }
    if (/(^|\n)\s*(proxies|mixed-port|port|socks-port|redir-port|tproxy-port|allow-lan|bind-address|mode|proxy-groups|proxy-providers|rules|dns|sniffer|rule-providers)\s*:/i.test(value)) return "yaml"
    if (meaningful.length === 1 && /^https?:\/\/\S+$/i.test(meaningful[0])) return "subscription"
    var count = 0
    var scheme = ""
    var known = ["vless", "vmess", "trojan", "ss", "hysteria2", "hy2", "tuic"]
    for (var j = 0; j < meaningful.length; j++) {
      var match = meaningful[j].match(/^([A-Za-z][A-Za-z0-9+.-]*):\/\//)
      if (!match) continue
      var candidate = match[1].toLowerCase()
      if (known.indexOf(candidate) >= 0) {
        count += 1
        scheme = candidate
      }
    }
    if (count === 1) return "server:" + scheme
    if (count > 1) return "servers:" + String(count)
    return "unknown"
  }

  function schemeLabel(scheme) {
    if (scheme === "vmess") return "VMess"
    if (scheme === "trojan") return "Trojan"
    if (scheme === "ss") return "Shadowsocks"
    if (scheme === "hysteria2" || scheme === "hy2") return "Hysteria2"
    if (scheme === "tuic") return "TUIC"
    return "VLESS"
  }

  function addKindLabel(text) {
    var kind = root.addInputKind(text)
    if (kind === "empty") return root.t("vpn.kindEmpty", "Paste a link or YAML")
    if (kind === "subscription") return root.t("vpn.kindSubscription", "Subscription")
    if (kind === "yaml") return root.t("vpn.kindYaml", "YAML profile")
    if (kind === "unknown") return root.t("vpn.kindUnknown", "Not recognised")
    if (kind.indexOf("server:") === 0) {
      return root.t("vpn.kindServer", "Server") + " · " + root.schemeLabel(kind.slice(7))
    }
    var count = parseInt(kind.slice(8), 10)
    return root.t("vpn.kindServers", "Servers") + " · " + Commons.I18n.formatNumber(isFinite(count) ? count : 0)
  }

  function submitAdd() {
    if (!vpn || addDraft.trim() === "" || vpn.busy) return
    profilePending = vpn.addAuto(addDraft)
  }

  function advancedSummary() {
    var port = vpn ? vpn.port : 7890
    return root.t("vpn.portShort", "Port") + " " + String(port)
  }

  readonly property var routingSuggestion: vpn && vpn.routingSuggestion ? vpn.routingSuggestion : ({})
  readonly property bool hasRoutingSuggestion: String(root.routingSuggestion.id || "") !== ""
  readonly property var routingDetail: vpn ? vpn.routingDetail : null
  readonly property var routingDetailProfile: root.routingProfileById(root.routingDetailId)

  function routingProfileById(id) {
    var items = vpn && Array.isArray(vpn.routingProfiles) ? vpn.routingProfiles : []
    var wanted = String(id || "")
    for (var i = 0; i < items.length; i++) {
      if (String(items[i].id || "") === wanted) return items[i]
    }
    return null
  }

  function routingSummary() {
    if (!vpn) return ""
    if (root.hasRoutingSuggestion) {
      return root.t("vpn.routingSuggested", "Suggested: %1").arg(String(root.routingSuggestion.name || ""))
    }
    if (vpn.routingSource === "provider") return root.t("vpn.routingFromYaml", "Rules from YAML")
    if (vpn.routingId === "builtin:direct") return root.t("vpn.routingDirect", "Direct")
    if (vpn.routingId !== "builtin:global") {
      var items = Array.isArray(vpn.routingProfiles) ? vpn.routingProfiles : []
      for (var i = 0; i < items.length; i++) {
        if (String(items[i].id || "") === String(vpn.routingId)) return String(items[i].name || "")
      }
    }
    return root.t("vpn.routingGlobal", "Through VPN")
  }

  function openRoutingDetails(id) {
    if (!vpn || String(id || "") === "") return
    routingDetailId = String(id || "")
    routingDetailPendingId = routingDetailId
    routingDetailDeletePrompt = false
    routingDetailDirectOpen = false
    routingDetailProxyOpen = false
    routingDetailBlockOpen = false
    vpn.loadRoutingDetail(routingDetailId)
  }

  function closeRoutingDetails() {
    page = 5
    routingDetailId = ""
    routingDetailPendingId = ""
    routingDetailDeletePrompt = false
    routingDetailDirectOpen = false
    routingDetailProxyOpen = false
    routingDetailBlockOpen = false
    root.focusContent()
  }

  function routingDetailCurrent() {
    if (!root.routingDetail || root.routingDetail.ok !== true) return null
    var profile = root.routingDetail.profile
    if (!profile || String(profile.id || "") !== String(root.routingDetailId)) return null
    return root.routingDetail
  }

  function routingDetailName() {
    var id = String(root.routingDetailId || "")
    if (id === "builtin:global") return root.t("vpn.routingGlobal", "Through VPN")
    if (id === "builtin:direct") return root.t("vpn.routingDirect", "Direct")
    var listed = root.routingProfileById(id)
    if (listed) return String(listed.name || "")
    var current = root.routingDetailCurrent()
    if (current && current.profile) return String(current.profile.name || "")
    return root.t("vpn.routingDetails", "Routing profile")
  }

  function routingDetailBuiltin() {
    return String(root.routingDetailId).indexOf("builtin:") === 0
  }

  function routingDetailMeta() {
    var id = String(root.routingDetailId || "")
    if (id === "builtin:global" || id === "builtin:direct") {
      return root.t("vpn.routingBuiltin", "Built-in profile")
    }
    var listed = root.routingProfileById(id)
    if (listed) return root.routingMeta(listed)
    var current = root.routingDetailCurrent()
    if (current && current.profile) return root.routingMeta(current.profile)
    return ""
  }

  function routingDetailUrl() {
    var listed = root.routingProfileById(root.routingDetailId)
    if (listed) return String(listed.url || "")
    var current = root.routingDetailCurrent()
    if (current && current.profile) return String(current.profile.url || "")
    return ""
  }

  function routingDetailGeo() {
    var current = root.routingDetailCurrent()
    return current && current.geo && typeof current.geo === "object" ? current.geo : null
  }

  function routingDetailGeoLine() {
    var geo = root.routingDetailGeo()
    if (!geo || !Array.isArray(geo.sources) || geo.sources.length === 0) return ""
    var parts = [geo.sources.join(" + ")]
    parts.push(root.t("vpn.routingGeoSets", "Rule sets: %1").arg(String(geo.sets || 0)))
    if (Number(geo.cached || 0) > 0) {
      parts.push(root.t("vpn.routingGeoCached", "%1 of %2 cached")
        .arg(String(geo.cached)).arg(String(geo.sets || 0)))
    } else {
      parts.push(root.t("vpn.routingGeoPending", "downloads on connect"))
    }
    return parts.join(" · ")
  }

  function routingDetailGeoWarnings() {
    var geo = root.routingDetailGeo()
    if (!geo || !Array.isArray(geo.warnings)) return []
    var lines = []
    for (var i = 0; i < geo.warnings.length; i++) {
      var warning = geo.warnings[i]
      if (!warning || typeof warning !== "object") continue
      var items = Array.isArray(warning.items) ? warning.items : []
      if (warning.code === "invalid_categories") {
        lines.push(root.t("vpn.routingGeoInvalid", "Invalid category names: %1. Fix the spelling or remove the prefix.")
          .arg(items.slice(0, 4).join(", ")))
      } else if (warning.code === "custom_url_ignored") {
        lines.push(root.t("vpn.routingGeoCustomUrl", "The profile’s own %1 URL is not used; MetaCubeX MRS files are used instead.")
          .arg(String(warning.kind || "")))
      } else if (warning.code === "roscom_fallback") {
        lines.push(root.t("vpn.routingGeoFallback", "%1 categories are not in RoscomVPN and fall back to MetaCubeX: %2")
          .arg(String(items.length)).arg(items.slice(0, 4).join(", ")))
      }
    }
    return lines
  }

  function routingDetailLoading() {
    if (root.routingDetailId === "") return false
    if (!root.routingDetail) return true
    if (root.routingDetail.ok !== true) return false
    var id = root.routingDetail.profile ? String(root.routingDetail.profile.id || "") : ""
    return id !== root.routingDetailId
  }

  function routingDetailError() {
    if (!root.routingDetail || root.routingDetail.ok !== false) return ""
    return root.vpn ? root.vpn.localizedError(String(root.routingDetail.error || "")) : String(root.routingDetail.error || "")
  }

  function routingDetailEditable() {
    return !!(root.routingDetailCurrent() && root.routingDetail.editable === true)
  }

  function routingDetailData() {
    var current = root.routingDetailCurrent()
    var data = current ? current.data : null
    return data && typeof data === "object" ? data : ({})
  }

  function routingDetailGlobalProxy() {
    return root.routingDetailData().GlobalProxy !== false
  }

  function routingDetailGroup(group) {
    var data = root.routingDetailData()
    var sites = []
    var ips = []
    if (group === "direct") {
      sites = Array.isArray(data.DirectSites) ? data.DirectSites : []
      ips = Array.isArray(data.DirectIp) ? data.DirectIp : []
    } else if (group === "proxy") {
      sites = Array.isArray(data.ProxySites) ? data.ProxySites : []
      ips = Array.isArray(data.ProxyIp) ? data.ProxyIp : []
    } else if (group === "block") {
      sites = Array.isArray(data.BlockSites) ? data.BlockSites : []
      ips = Array.isArray(data.BlockIp) ? data.BlockIp : []
    }
    var open = group === "direct" ? root.routingDetailDirectOpen
      : group === "proxy" ? root.routingDetailProxyOpen
      : root.routingDetailBlockOpen
    return { sites: sites, ips: ips, count: sites.length + ips.length, open: open }
  }

  function routingDetailListText(items) {
    var list = Array.isArray(items) ? items : []
    var limit = 120
    var text = list.slice(0, limit).join("\n")
    if (list.length > limit) {
      text += "\n" + root.t("vpn.routingMoreItems", "and %1 more").arg(String(list.length - limit))
    }
    return text
  }

  function toggleRoutingDetailGroup(group) {
    if (group === "direct") root.routingDetailDirectOpen = !root.routingDetailDirectOpen
    else if (group === "proxy") root.routingDetailProxyOpen = !root.routingDetailProxyOpen
    else if (group === "block") root.routingDetailBlockOpen = !root.routingDetailBlockOpen
  }

  function routingDetailHasRules() {
    return root.routingDetailGroup("direct").count + root.routingDetailGroup("proxy").count
      + root.routingDetailGroup("block").count > 0
  }

  function openRoutingEditor(id) {
    if (!vpn) return
    var profileId = String(id || "")
    routingEditError = ""
    routingEditPending = false
    routingEditId = profileId
    routingEditDirectOpen = false
    routingEditProxyOpen = false
    routingEditBlockOpen = false
    if (profileId === "") {
      routingEditReturnPage = 5
      routingEditName = root.t("vpn.routingNewName", "New profile")
      routingEditGlobalProxy = true
      routingEditDirectSites = ""
      routingEditDirectIps = ""
      routingEditProxySites = ""
      routingEditProxyIps = ""
      routingEditBlockSites = ""
      routingEditBlockIps = ""
    } else {
      if (!root.routingDetail || root.routingDetail.ok !== true || !root.routingDetailProfile) return
      routingEditReturnPage = 6
      var data = root.routingDetailData()
      routingEditName = String(root.routingDetailProfile.name || data.Name || "")
      routingEditGlobalProxy = data.GlobalProxy !== false
      routingEditDirectSites = (Array.isArray(data.DirectSites) ? data.DirectSites : []).join("\n")
      routingEditDirectIps = (Array.isArray(data.DirectIp) ? data.DirectIp : []).join("\n")
      routingEditProxySites = (Array.isArray(data.ProxySites) ? data.ProxySites : []).join("\n")
      routingEditProxyIps = (Array.isArray(data.ProxyIp) ? data.ProxyIp : []).join("\n")
      routingEditBlockSites = (Array.isArray(data.BlockSites) ? data.BlockSites : []).join("\n")
      routingEditBlockIps = (Array.isArray(data.BlockIp) ? data.BlockIp : []).join("\n")
    }
    page = 7
  }

  function closeRoutingEditor() {
    if (root.routingEditPending) return
    page = root.routingEditReturnPage
    if (root.page === 6) {
      if (root.routingDetailId !== "" && root.vpn) root.vpn.loadRoutingDetail(root.routingDetailId)
    } else {
      root.focusContent()
    }
  }

  function routingEditGroup(group) {
    var sites = []
    var ips = []
    var open = false
    if (group === "direct") {
      sites = root.ruleBucket(root.routingEditDirectSites + "\n" + root.routingEditDirectIps).sites
      ips = root.ruleBucket(root.routingEditDirectSites + "\n" + root.routingEditDirectIps).ips
      open = root.routingEditDirectOpen
    } else if (group === "proxy") {
      sites = root.ruleBucket(root.routingEditProxySites + "\n" + root.routingEditProxyIps).sites
      ips = root.ruleBucket(root.routingEditProxySites + "\n" + root.routingEditProxyIps).ips
      open = root.routingEditProxyOpen
    } else if (group === "block") {
      sites = root.ruleBucket(root.routingEditBlockSites + "\n" + root.routingEditBlockIps).sites
      ips = root.ruleBucket(root.routingEditBlockSites + "\n" + root.routingEditBlockIps).ips
      open = root.routingEditBlockOpen
    }
    return { sites: sites.length, ips: ips.length, count: sites.length + ips.length, open: open }
  }

  function toggleRoutingEditGroup(group) {
    if (group === "direct") root.routingEditDirectOpen = !root.routingEditDirectOpen
    else if (group === "proxy") root.routingEditProxyOpen = !root.routingEditProxyOpen
    else if (group === "block") root.routingEditBlockOpen = !root.routingEditBlockOpen
  }

  function routingEditPayload() {
    var payload = {}
    var existing = root.routingEditId !== "" && root.routingDetail && root.routingDetail.ok === true
      ? root.routingDetailData() : ({})
    for (var key in existing) payload[key] = existing[key]
    var direct = root.ruleBucket(root.routingEditDirectSites + "\n" + root.routingEditDirectIps)
    var proxy = root.ruleBucket(root.routingEditProxySites + "\n" + root.routingEditProxyIps)
    var block = root.ruleBucket(root.routingEditBlockSites + "\n" + root.routingEditBlockIps)
    payload.Name = root.routingEditName.trim()
    payload.GlobalProxy = root.routingEditGlobalProxy
    payload.LastUpdated = Math.floor(Date.now() / 1000)
    if (!payload.RouteOrder) payload.RouteOrder = "block-proxy-direct"
    payload.DirectSites = direct.sites
    payload.DirectIp = direct.ips
    payload.ProxySites = proxy.sites
    payload.ProxyIp = proxy.ips
    payload.BlockSites = block.sites
    payload.BlockIp = block.ips
    return payload
  }

  function saveRoutingEditor() {
    if (!vpn || vpn.busy || root.routingEditPending) return
    if (root.routingEditName.trim() === "") {
      routingEditError = root.t("vpn.routingCreateEmpty", "Enter a profile name")
      return
    }
    var payload = root.routingEditPayload()
    if (payload.DirectSites.length + payload.DirectIp.length + payload.ProxySites.length
        + payload.ProxyIp.length + payload.BlockSites.length + payload.BlockIp.length === 0) {
      routingEditError = root.t("vpn.routingCreateNoRules", "Add at least one rule")
      return
    }
    routingEditError = ""
    routingEditPending = vpn.saveRouting(root.routingEditId, JSON.stringify(payload))
    if (!routingEditPending) routingEditError = root.t("vpn.actionFailed", "Action failed")
  }

  function deleteRoutingDetail() {
    if (!vpn || root.routingDetailId === "") return
    var id = root.routingDetailId
    routingDetailDeletePrompt = false
    page = 5
    routingDetailId = ""
    vpn.removeRouting(id)
  }

  function routingOptionSelected(id) {
    return !!vpn && vpn.routingSource !== "provider" && String(vpn.routingId) === String(id)
  }

  function routingOptions() {
    var options = []
    options.push({
      id: "builtin:global",
      title: root.t("vpn.routingGlobal", "Through VPN"),
      subtitle: root.t("vpn.routingGlobalHint", "All traffic through the selected server.")
    })
    options.push({
      id: "builtin:direct",
      title: root.t("vpn.routingDirect", "Direct"),
      subtitle: root.t("vpn.routingDirectHint", "Traffic bypasses the VPN.")
    })
    var items = vpn && Array.isArray(vpn.routingProfiles) ? vpn.routingProfiles : []
    for (var i = 0; i < items.length; i++) {
      options.push({
        id: String(items[i].id || ""),
        title: String(items[i].name || ""),
        subtitle: root.routingMeta(items[i]),
        imported: true,
        url: String(items[i].url || "")
      })
    }
    return options
  }

  function applyRouting(id) {
    if (!vpn || vpn.busy || String(id) === "") return
    if (root.routingOptionSelected(id)) return
    vpn.setRoutingMode(String(id))
  }

  function deleteDetailsProfile() {
    if (!vpn || !detailProfile || vpn.busy) return
    var id = detailsProfileId
    detailsDeletePrompt = false
    page = 1
    detailsProfileId = ""
    root.resetDetailsSource()
    vpn.removeProfile(id)
  }

  function checkLabel(id) {
    var labels = {
      "mihomo": root.t("vpn.checkMihomo", "mihomo core"),
      "version": root.t("vpn.checkVersion", "Version"),
      "unit": root.t("vpn.checkUnit", "Service unit"),
      "unit_active": root.t("vpn.checkUnitActive", "Service active"),
      "controller": root.t("vpn.checkController", "Controller"),
      "caps": root.t("vpn.checkCaps", "TUN capabilities"),
      "tun": root.t("vpn.checkTun", "TUN interface"),
      "config": root.t("vpn.checkConfig", "Config"),
      "profile": root.t("vpn.checkProfile", "Profile"),
      "routing": root.t("vpn.checkRouting", "Routing"),
      "capture": root.t("vpn.checkCapture", "Capture"),
      "listener": root.t("vpn.checkListener", "Listener"),
      "config_valid": root.t("vpn.checkConfigValid", "Config check"),
      "system_proxy": root.t("vpn.checkSystemProxy", "System proxy"),
      "tun_caps": root.t("vpn.checkTunCaps", "TUN capabilities"),
      "tun_iface": root.t("vpn.checkTunIface", "TUN interface")
    }
    return labels[String(id)] || String(id || "")
  }

  function addRoutingDraft() {
    if (!vpn || routingDraft.trim() === "" || vpn.busy) return
    routingPending = vpn.addRouting(routingDraft)
  }

  function ruleBucket(text) {
    var parts = String(text || "").split(/[,\n]/)
    var result = { sites: [], ips: [] }
    for (var i = 0; i < parts.length; i++) {
      var value = String(parts[i] || "").trim().replace(/^[-*]\s*/, "")
      if (value === "") continue
      if (value.length > 320) value = value.slice(0, 320)
      var ipv4 = /^\d{1,3}(\.\d{1,3}){3}(\/\d{1,2})?$/.test(value)
      var ipv6 = /^[0-9a-f:]+(\/\d{1,3})?$/i.test(value)
      if (/^geoip:/i.test(value) || ipv4 || ipv6) {
        if (result.ips.indexOf(value) < 0) result.ips.push(value)
      } else if (result.sites.indexOf(value) < 0) {
        result.sites.push(value)
      }
      if (result.sites.length + result.ips.length >= 500) break
    }
    return result
  }

  function routingMeta(profile) {
    if (!profile) return ""
    var parts = []
    if (profile.source === "builtin") return root.t("vpn.routingBuiltin", "Built-in profile")
    if (profile.source === "subscription") {
      var source = root.t("vpn.routingFrom", "From subscription")
      if (profile.source_name) source += " · " + profile.source_name
      parts.push(source)
    } else if (String(profile.url || "") !== "") {
      parts.push(root.t("vpn.routingCustom", "By link"))
    } else {
      parts.push(root.t("vpn.routingManual", "Custom profile"))
    }
    if (profile.auto) parts.push(root.t("vpn.routingAuto", "auto"))
    if (profile.updated_at > 0) {
      var stamp = new Date(profile.updated_at * 1000)
      parts.push(root.t("vpn.routingUpdated", "updated %1").arg(stamp.toLocaleString(Qt.locale(Commons.I18n.formatLocale), "d MMM HH:mm")))
    }
    return parts.join(" · ")
  }

  function showCaptureNotice(text) {
    captureNotice = String(text || "")
    if (captureNotice !== "") captureNoticeTimer.restart()
  }

  function scrollSettings(delta) {
    if (root.page !== 1) return
    var content = contentItem()
    var flick = content ? content.settingsFlick : null
    if (!flick) return
    var maximum = Math.max(0, flick.contentHeight - flick.height)
    flick.contentY = Math.max(0, Math.min(maximum, flick.contentY + delta))
  }

  function applyPort() {
    if (!vpn) return
    var value = parseInt(portDraft, 10)
    if (!isFinite(value) || value < 1024 || value > 65535) {
      portError = t("vpn.portInvalid", "Port must be between 1024 and 65535")
      return
    }
    portError = ""
    vpn.setSetting("port", value)
  }

  property string portError: ""
  property string mtuError: ""

  function setTunStack(stack) {
    if (!vpn || vpn.busy) return
    vpn.setSetting("tun_stack", String(stack || ""))
  }

  function applyTunMtu() {
    if (!vpn) return
    var value = parseInt(tunMtuDraft, 10)
    if (!isFinite(value) || value < 1280 || value > 9000) {
      mtuError = t("vpn.tunMtuInvalid", "MTU must be between 1280 and 9000")
      return
    }
    mtuError = ""
    vpn.setSetting("tun_mtu", value)
  }

  Timer {
    id: copiedTimer
    interval: 1600
    onTriggered: root.copied = false
  }

  Timer {
    id: captureNoticeTimer
    interval: 2500
    onTriggered: root.captureNotice = ""
  }

  Timer {
    id: profileNoticeTimer
    interval: 6000
    onTriggered: root.profileNotice = ""
  }

  Timer {
    id: routingNoticeTimer
    interval: 5000
    onTriggered: root.routingNotice = ""
  }

  function showProfileNotice(text) {
    root.profileNotice = String(text || "")
    if (root.profileNotice !== "") profileNoticeTimer.restart()
  }

  function showRoutingNotice(text) {
    root.routingNotice = String(text || "")
    if (root.routingNotice !== "") routingNoticeTimer.restart()
  }

  onOpenedChanged: {
    if (vpn) vpn.panelOpen = opened
    if (opened) {
      cursorActive = false
      focusSection = 0
      headerIndex = 0
      modeIndex = 0
      if (vpn && vpn.captureLayers) {
        if (vpn.captureLayers.tun) modeIndex = 2
        else if (vpn.captureLayers.system) modeIndex = 1
      }
      page = 0
      serverListOpen = false
      search = ""
      addDraft = ""
      addFromMain = false
      detailsProfileId = ""
      root.resetDetailsSource()
      detailsDeletePrompt = false
      routingDraft = ""
      routingPending = false
      routingDetailId = ""
      routingDetailPendingId = ""
      routingDetailDeletePrompt = false
      routingDetailDirectOpen = false
      routingDetailProxyOpen = false
      routingDetailBlockOpen = false
      routingEditId = ""
      routingEditPending = false
      routingEditError = ""
      captureNotice = ""
      profileNotice = ""
      routingNotice = ""
      if (vpn) {
        vpn.refresh()
        Qt.callLater(root.maybeReconcileOnOpen)
      }
    } else {
      serverListOpen = false
      search = ""
    }
  }


  onPageChanged: {
    if (page !== 5 && page !== 6) routingDetailPendingId = ""
    if (page === 1) {
      routingDraft = ""
      portDraft = vpn ? String(vpn.port) : ""
      tunMtuDraft = vpn ? String(vpn.settingsState.tun_mtu || 1500) : "1500"
      portError = ""
      mtuError = ""
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.settingsFlick) {
          content.settingsFlick.contentY = 0
          content.settingsFlick.forceActiveFocus()
        }
      })
    } else if (page === 3) {
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.addFlick) {
          content.addFlick.contentY = 0
          if (content.addInput) content.addInput.forceActiveFocus()
        }
      })
    } else if (page === 4) {
      portDraft = vpn ? String(vpn.port) : ""
      tunMtuDraft = vpn ? String(vpn.settingsState.tun_mtu || 1500) : "1500"
      portError = ""
      mtuError = ""
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.advancedFlick) {
          content.advancedFlick.contentY = 0
          content.advancedFlick.forceActiveFocus()
        }
      })
    } else if (page === 5) {
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.routingFlick) {
          content.routingFlick.contentY = 0
          content.routingFlick.forceActiveFocus()
        }
      })
    } else if (page === 6) {
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.routingDetailsFlick) {
          content.routingDetailsFlick.contentY = 0
          content.routingDetailsFlick.forceActiveFocus()
        }
      })
    } else if (page === 7) {
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.routingEditorFlick) {
          content.routingEditorFlick.contentY = 0
          content.routingEditorFlick.forceActiveFocus()
        }
        if (content && content.routingEditNameField) {
          content.routingEditNameField.text = root.routingEditName
          content.routingEditDirectSitesField.text = root.routingEditDirectSites
          content.routingEditDirectIpsField.text = root.routingEditDirectIps
          content.routingEditProxySitesField.text = root.routingEditProxySites
          content.routingEditProxyIpsField.text = root.routingEditProxyIps
          content.routingEditBlockSitesField.text = root.routingEditBlockSites
          content.routingEditBlockIpsField.text = root.routingEditBlockIps
          content.routingEditNameField.forceActiveFocus()
        }
      })
    } else if (page === 2) {
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.detailsFlick) content.detailsFlick.contentY = 0
        focusContent()
      })
    } else {
      Qt.callLater(function() { focusContent() })
    }
  }

  function maybeReconcileOnOpen() {
    if (!root.opened || !root.vpn) return
    root.vpn.maybeScheduleReconcile()
  }

  Connections {
    target: root.vpn
    function onDesiredChanged() { root.maybeReconcileOnOpen() }
    function onProfileChanged() {
      if (root.page === 2 && root.detailsProfileId !== "") {
        var current = root.profileById(root.detailsProfileId)
        if (current) {
          if (!root.detailsDirty && current.kind === "local") root.reloadProfileSource()
        } else {
          root.page = 1
          root.detailsProfileId = ""
          root.resetDetailsSource()
        }
      }
      if (root.profilePending) {
        root.profilePending = false
        root.addDraft = ""
        root.addFromMain = false
        if (root.page === 3) root.page = 1
        if (!root.vpn.lastSummary) root.showProfileNotice(root.t("vpn.profileAdded", "Profile active"))
      }
    }
    function onBusyChanged() {
      if (root.profilePending && root.vpn && !root.vpn.busy) {
        root.profilePending = false
        if (root.page === 3 && root.vpn.lastError === "") root.page = 1
      }
      if (root.routingPending && root.vpn && !root.vpn.busy) {
        root.routingPending = false
        if (root.vpn.lastError === "") {
          root.routingDraft = ""
          root.showRoutingNotice(root.t("vpn.routingAdded", "Routing profile added"))
        }
      }
      if (root.routingEditPending && root.vpn && !root.vpn.busy) {
        root.routingEditPending = false
        if (root.vpn.lastError !== "") {
          root.routingEditError = root.vpn.errorText
          return
        }
        var savedId = root.routingEditId
        var summary = root.vpn.lastSummary
        if (savedId === "" && summary && summary.routing_added) savedId = String(summary.routing_added)
        root.showRoutingNotice(root.t("vpn.routingSaved", "Routing profile saved"))
        root.routingEditError = ""
        if (savedId !== "") root.openRoutingDetails(savedId)
        else {
          root.page = 5
          root.routingEditReturnPage = 5
          root.focusContent()
        }
      }
    }
    function onLastErrorChanged() {
      if (root.vpn.lastError === "") return
      // The banner already carries the error; drop any inline capture notice
      // so the same message is not repeated under the modes.
      root.captureNotice = ""
      if (root.profilePending) root.profilePending = false
    }
    function onLastSummaryChanged() {
      var summary = root.vpn.lastSummary
      if (!summary || typeof summary !== "object") return
      if (Array.isArray(summary.updated)) {
        var failed = Array.isArray(summary.failed) ? summary.failed.length : 0
        var refreshNotice = root.t("vpn.refreshSummary", "Updated %1, failed %2")
          .arg(Commons.I18n.formatNumber(summary.updated.length))
          .arg(Commons.I18n.formatNumber(failed))
        if (failed > 0 && Array.isArray(summary.failed) && summary.failed[0].error)
          refreshNotice += " — " + root.vpn.localizedError(String(summary.failed[0].error))
        root.showProfileNotice(refreshNotice)
      } else if (summary.kind === "links") {
        var errors = Array.isArray(summary.errors) ? summary.errors : []
        if ((summary.added || 0) === 0 && (summary.duplicates || 0) > 0) {
          root.showProfileNotice(root.t("vpn.linksDuplicate", "These servers are already added"))
          return
        }
        var notice = root.t("vpn.linksAdded", "Added %1, errors %2")
          .arg(Commons.I18n.formatNumber(summary.added || 0))
          .arg(Commons.I18n.formatNumber(errors.length))
        if (errors.length > 0) notice += " — " + root.vpn.localizedError(String(errors[0]))
        root.showProfileNotice(notice)
      } else if (summary.kind === "subscription" || summary.kind === "yaml") {
        root.showProfileNotice(root.t("vpn.profileAdded", "Profile active"))
      }
    }
  }

  ShellIpc {
    target: root.ipcTarget
    function open() { root.open() }
    function close() { root.close() }
    function toggle() { root.toggle() }
    function connect() { if (root.vpn) root.vpn.connect(); return "ok" }
    function disconnect() { if (root.vpn) root.vpn.disconnect(); return "ok" }
    function status() { return root.vpn ? root.vpn.tooltip : "" }
    function refresh() { if (root.vpn) root.vpn.refresh(); return "ok" }
    function doctor() { if (root.vpn) root.vpn.runDoctor(); return "ok" }
    function servers() {
      root.open()
      root.page = 0
      Qt.callLater(function() { root.openServerList() })
      return "ok"
    }
    function settingsPage() { root.open(); root.page = 1; return "ok" }
    function advancedPage() { root.open(); root.page = 4; return "ok" }
    function routingPage() { root.open(); root.page = 5; return "ok" }
    function routingDetailsPage(id: string): string {
      root.open()
      if (String(id || "") !== "") root.openRoutingDetails(String(id))
      return "ok"
    }
    function addPage() { root.open(); root.openAddPage(false); return "ok" }
    function activeProfileDetails() {
      root.open()
      if (root.vpn && root.vpn.profileId !== "") root.openProfileDetails(root.vpn.profileId)
      return "ok"
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.vpnGlyph()
    foreground: root.previewError || (root.vpn && root.vpn.lastError !== "") ? root.urgent : root.foreground
    tooltipText: root.vpn ? root.vpn.tooltip : root.t("vpn.title", "VPN")
    active: root.vpn ? root.vpn.lastError !== "" : false
    useActiveColor: false
    property real busyPulse: 1.0
    opacity: root.previewBusy || (root.vpn && root.vpn.busy) ? busyPulse : 1.0

    SequentialAnimation on busyPulse {
      running: (root.previewBusy || (root.vpn && root.vpn.busy)) && !Style.reduceMotion
      loops: Animation.Infinite
      NumberAnimation { to: 0.45; duration: Style.duration(520); easing.type: Easing.InOutSine }
      NumberAnimation { to: 1.0; duration: Style.duration(520); easing.type: Easing.InOutSine }
    }
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.RightButton) {
        if (root.vpn) root.vpn.toggle()
        else root.open()
      } else if (buttonCode === Qt.MiddleButton) {
        if (root.vpn) root.vpn.testAll()
        else root.open()
      } else {
        if (root.opened) root.close()
        else root.open()
      }
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(400))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(700))

    content: PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      implicitHeight: body.implicitHeight
      property alias serverList: serverList
      property alias settingsFlick: settingsFlick
      property alias advancedFlick: advancedFlick
      property alias routingFlick: routingFlick
      property alias routingDetailsFlick: routingDetailsFlick
      property alias routingEditorFlick: routingEditorFlick
      property alias addFlick: addFlick
      property alias detailsFlick: detailsFlick
      property alias sourceProcess: sourceProcess
      property alias searchField: searchField
      property alias addInput: addInput
      property alias detailsYamlField: detailsYamlField
      property alias detailsNameField: detailsNameField
      property alias detailsIntervalField: detailsIntervalField
      property alias tunMtuField: tunMtuField
      property alias routingField: routingField
      property alias routingEditNameField: routingEditNameField
      property alias routingEditDirectSitesField: routingEditDirectSitesField
      property alias routingEditDirectIpsField: routingEditDirectIpsField
      property alias routingEditProxySitesField: routingEditProxySitesField
      property alias routingEditProxyIpsField: routingEditProxyIpsField
      property alias routingEditBlockSitesField: routingEditBlockSitesField
      property alias routingEditBlockIpsField: routingEditBlockIpsField
      property alias portField: portField
      blocked: addInput.activeFocus
        || detailsYamlField.activeFocus || detailsNameField.activeFocus || detailsIntervalField.activeFocus
        || tunMtuField.activeFocus || routingField.activeFocus || portField.activeFocus || searchField.activeFocus
        || routingEditNameField.activeFocus
        || routingEditDirectSitesField.activeFocus || routingEditDirectIpsField.activeFocus
        || routingEditProxySitesField.activeFocus || routingEditProxyIpsField.activeFocus
        || routingEditBlockSitesField.activeFocus || routingEditBlockIpsField.activeFocus

      onMoveRequested: function(dx, dy) { root.moveCursor(dx, dy) }
      onActivateRequested: root.activateCursor()
      onCloseRequested: root.closeOrBack()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onTextKey: function(text, modifiers) { root.handleTextKey(text, modifiers) }

      Process {
        id: sourceProcess
        command: []
        stdout: StdioCollector { id: sourceOut; waitForEnd: true }
        stderr: StdioCollector { id: sourceErr; waitForEnd: true }
        onExited: function(exitCode) {
          var data = null
          try { data = JSON.parse(String(sourceOut.text || "")) } catch (error) { data = null }
          var current = root.detailsProfileId
          var requested = root.detailsSourceRequest
          var resultId = data && data.profile ? String(data.profile.id || "") : ""
          var ok = data && data.ok === true && typeof data.source === "string"
          // A result for a profile the page no longer shows is stale: ignore
          // it and read the current profile once the process is free.
          if (current !== "" && requested === current) {
            if (ok && resultId === current) {
              root.detailsYaml = data.source
              root.detailsDirty = false
              root.detailsSourceError = ""
            } else if (!ok && (resultId === "" || resultId === current)) {
              root.detailsSourceError = data && data.error
                ? root.vpn.localizedError(String(data.error))
                : root.t("vpn.sourceFailed", "Could not read the profile YAML")
            }
          }
          root.detailsSourceRequest = ""
          if (root.detailsSourceQueued && current !== "") {
            root.detailsSourceQueued = false
            Qt.callLater(function() { root.reloadProfileSource() })
          } else {
            root.detailsSourceQueued = false
          }
        }
      }

      Item {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        implicitHeight: root.page === 0
          ? mainFlick.height
          : root.page === 2 ? detailsFlick.height
          : root.page === 3 ? addFlick.height
          : root.page === 4 ? advancedFlick.height
          : root.page === 5 ? routingFlick.height
          : root.page === 6 ? routingDetailsFlick.height
          : root.page === 7 ? routingEditorFlick.height
          : settingsFlick.height

        Flickable {
          id: mainFlick
          visible: root.page === 0
          width: parent.width + root.scrollReach
          height: visible ? Math.min(mainColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: mainColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height

          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: mainColumn
            width: mainFlick.width - root.scrollReach
            spacing: Style.space(12)

          // ---------- Hero ----------
          PanelHero {
            width: parent.width
            title: root.heroTitle
            meta: root.heroMeta
            foreground: root.foreground
            fontFamily: root.fontFamily
            iconComponent: Component {
              Text {
                width: Style.font.display
                height: Style.font.display
                text: root.vpnGlyph()
                textFormat: Text.PlainText
                color: root.previewError || (root.vpn && root.vpn.lastError !== "") ? root.urgent : root.foreground
                opacity: root.previewBusy || (root.vpn && root.vpn.busy) ? 0.6 : 1.0
                font.family: root.fontFamily
                font.pixelSize: Style.font.display
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
              }
            }
            trailingControl: Component {
              RowLayout {
                spacing: Style.space(8)
                HeroButton {
                  id: gear
                  glyph: "󰒓"
                  tooltip: root.t("vpn.settings", "Settings")
                  fontFamily: root.fontFamily
                  hasCursor: root.cursorActive && root.focusSection === 0 && root.headerIndex === 1
                  Layout.alignment: Qt.AlignVCenter
                  onHovered: root.setHeaderCursor(1)
                  onClicked: root.page = 1
                }
                ToggleSwitch {
                  id: power
                  checked: root.vpn ? root.vpn.connected : false
                  busy: root.vpn ? root.vpn.busy : false
                  foreground: root.foreground
                  hasCursor: root.cursorActive && root.focusSection === 0 && root.headerIndex === 0
                  Layout.alignment: Qt.AlignVCenter
                  onHovered: function(on) { if (on) root.setHeaderCursor(0) }
                  onToggled: if (root.vpn) root.vpn.toggle()
                  PanelToolTip {
                    visible: power.containsMouse
                    text: root.vpn && root.vpn.connected ? root.t("vpn.disconnect", "Disconnect") : root.t("vpn.connect", "Connect")
                    fontFamily: root.fontFamily
                  }
                }
              }
            }
          }

          // ---------- Errors ----------
          Column {
            visible: root.showError
            width: parent.width
            spacing: Style.space(6)

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.vpn ? root.vpn.errorText : ""
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
              maximumLineCount: 3
              elide: Text.ElideRight
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Button {
                Layout.fillWidth: true
                text: root.t("vpn.openSettings", "Settings")
                iconText: "󰀪"
                foreground: root.urgent
                accent: root.urgent
                bordered: true
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                onClicked: root.page = 1
              }

              Button {
                Layout.fillWidth: true
                text: root.t("vpn.dismiss", "Dismiss")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                onClicked: if (root.vpn) root.vpn.dismissError()
              }
            }
          }

          // ---------- Core missing ----------
          Column {
            visible: root.showCoreMissing
            width: parent.width
            spacing: Style.space(6)

            Button {
              width: parent.width
              text: root.t("vpn.installCore", "Install mihomo")
              iconText: "󰇚"
              foreground: root.foreground
              fontFamily: root.fontFamily
              bordered: true
              verticalPadding: Style.space(9)
              onClicked: if (root.vpn) root.vpn.installCore()
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.coreMissingHint", "Install mihomo, then reopen the panel.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }
          }

          // ---------- Onboarding ----------
          Column {
            visible: root.showNoProfiles
            width: parent.width
            spacing: Style.space(6)

            Button {
              width: parent.width
              text: root.t("vpn.addProfile", "Add profile")
              iconText: "󰐕"
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              bordered: true
              verticalPadding: Style.space(9)
              onClicked: root.openAddPage(true)
            }
          }

          Button {
            visible: root.showTunSetup
            width: parent.width
            text: root.t("vpn.setupTun", "Set up TUN")
            iconText: "󰒘"
            foreground: root.foreground
            fontFamily: root.fontFamily
            bordered: true
            verticalPadding: Style.space(9)
            onClicked: if (root.vpn) root.vpn.openSetup()
          }

          // ---------- Statistics ----------
          PanelSeparator {
            visible: !!root.vpn && root.vpn.connected
            foreground: root.foreground
          }

          Column {
            visible: !!root.vpn && root.vpn.connected
            width: parent.width
            spacing: Style.space(6)

            StatRow {
              label: root.t("vpn.exitIp", "Exit IP").toUpperCase()
              value: root.exitIp !== "" ? root.exitIp : "—"
              valueColor: root.exitIp !== "" ? root.foreground : root.dim
              copyable: root.exitIp !== ""
              onCopyRequested: {
                if (!root.vpn || root.exitIp === "") return
                root.vpn.copyText(root.exitIp)
                root.copied = true
                copiedTimer.restart()
              }
            }
          }

          // ---------- Capture ----------
          PanelSeparator {
            foreground: root.foreground
          }

          Column {
            width: parent.width
            spacing: Style.space(6)

            PanelSectionHeader {
              text: root.t("vpn.modes", "Mode").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Row {
              width: parent.width
              spacing: Style.space(6)
              readonly property int count: 3
              readonly property real cellWidth: (width - spacing * (count - 1)) / count

              ModePill {
                captureLayer: "socks"
                slot: 0
                width: parent.cellWidth
              }
              ModePill {
                captureLayer: "system"
                slot: 1
                width: parent.cellWidth
              }
              ModePill {
                captureLayer: "tun"
                slot: 2
                width: parent.cellWidth
              }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.captureHintText
              color: root.captureNotice !== "" ? root.urgent : root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }
          }

          // ---------- Servers ----------
          PanelSeparator {
            visible: root.showServers
            foreground: root.foreground
          }

          Column {
            visible: root.showServers
            width: parent.width
            spacing: Style.space(6)

            RowLayout {
              width: parent.width
              spacing: Style.space(4)

              PanelSectionHeader {
                text: root.t("vpn.servers", "Servers").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
                Layout.alignment: Qt.AlignVCenter
              }

              Item { Layout.fillWidth: true; implicitHeight: 1 }

              Text {
                textFormat: Text.PlainText
                text: root.vpn ? root.serverCountLabel(root.vpn.nodeCount) : ""
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                Layout.alignment: Qt.AlignVCenter
              }

              PanelActionButton {
                iconText: "󰓅"
                tooltipText: root.vpn && root.vpn.testing ? root.t("vpn.testing", "Testing…") : root.t("vpn.testHint", "Test latency for every server")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                enabled: !!root.vpn && root.vpn.running && !root.vpn.busy
                opacity: enabled ? 1 : 0.55
                Layout.alignment: Qt.AlignVCenter
                onClicked: if (root.vpn) root.vpn.testAll()
              }

              PanelActionButton {
                visible: !!root.vpn && !!root.vpn.profile && root.vpn.profile.kind === "subscription"
                iconText: "󰑐"
                tooltipText: root.t("vpn.refreshHint", "Download the subscription again")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                enabled: !!root.vpn && !root.vpn.busy
                Layout.alignment: Qt.AlignVCenter
                onClicked: if (root.vpn) root.vpn.refreshProfile(root.vpn.profileId)
              }
            }

            ServerRow {
              width: parent.width
              node: root.currentNode
              interactive: !!root.vpn && root.vpn.mainGroupSelectable
              chevron: true
              expanded: root.serverListOpen
              labelOverride: root.vpn && root.vpn.selectedKind === "auto" && root.vpn.autoNow !== ""
                ? root.t("vpn.auto", "Auto") + " · " + String(root.vpn.autoNow).trim()
                : ""
              hasCursor: root.cursorActive && root.focusSection === 2
              onActivated: {
                root.cursorActive = true
                root.focusSection = 2
                if (root.serverListOpen) root.closeServerList()
                else root.openServerList()
              }
              onHoveredRow: root.setServerCursor()
            }

            // Search and the list open and close as one block. The block is
            // clipped while its height animates, and the list inside keeps its
            // full size, so collapsing never re-lays out every row frame by
            // frame and nothing below it jumps.
            Item {
              id: serverPanel
              width: parent.width + root.scrollReach
              visible: root.showServers && (root.serverListOpen || height > 0)
              height: root.showServers && root.serverListOpen
                ? searchField.implicitHeight + Style.space(12) + listHeight
                : 0
              clip: true

              readonly property real listHeight: {
                var count = root.serverModel.length
                if (count <= 0) return Style.space(38)
                var content = count * rowProbe.implicitHeight + Math.max(0, count - 1) * Style.space(3)
                return Math.max(Style.space(38), Math.min(content, Style.space(238)))
              }

              Behavior on height {
                // The card tracks this height directly while the list moves,
                // so this is the one animation driving the collapse.
                NumberAnimation {
                  duration: Style.duration(200)
                  easing.type: Easing.Bezier
                  easing.bezierCurve: Style.easeOut
                }
              }

              // Measures one server row without being part of the list.
              ServerRow {
                id: rowProbe
                width: parent.width
                visible: false
                node: ({ kind: "node", label: "Probe", type: "vless", network: "tcp", reality: true })
              }

              Column {
                width: serverPanel.width - root.scrollReach
                spacing: Style.space(12)

                TextField {
                  id: searchField
                  width: parent.width
                  text: root.search
                  placeholderText: root.t("vpn.search", "Search servers…")
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  onTextChanged: {
                    root.search = text
                    root.nodeCursor = 0
                  }
                  Keys.onDownPressed: function(event) {
                    root.focusSection = 3
                    root.focusContent()
                    event.accepted = true
                  }
                  Keys.onEscapePressed: function(event) {
                    root.closeServerList()
                    event.accepted = true
                  }
                  Keys.onReturnPressed: function(event) {
                    root.focusSection = 3
                    root.focusContent()
                    event.accepted = true
                  }
                }

                Item {
                  id: serverListClip
                  // The list reaches into the panel padding too, where its
                  // scroll bar sits; the rows inside keep the column width,
                  // so the list is inset the same on both sides as the text.
                  width: serverPanel.width
                  height: serverPanel.listHeight
                  clip: true

                  ListView {
                    id: serverList
                    anchors.top: parent.top
                    anchors.left: parent.left
                    width: parent.width
                    height: serverPanel.listHeight
                    model: root.serverModel
                    clip: true
                    spacing: Style.space(3)
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: root.serverListOpen && contentHeight > height
                    currentIndex: root.nodeCursor
                    ScrollBar.vertical: ScrollBar {
                      id: serverScroll
                      policy: ScrollBar.AsNeeded
                      width: Style.space(3)
                      padding: 0
                      contentItem: Rectangle {
                        radius: width / 2
                        color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
                      }
                      background: Rectangle { color: "transparent" }
                    }
                    onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                    onCountChanged: if (root.nodeCursor >= count) root.nodeCursor = Math.max(0, count - 1)

                    delegate: Item {
                      required property var modelData
                      required property int index
                      width: ListView.view.width - root.scrollReach
                      height: nodeRow.implicitHeight

                      ServerRow {
                        id: nodeRow
                        width: parent.width
                        node: modelData
                        interactive: !!root.vpn && root.vpn.mainGroupSelectable
                        hasCursor: root.cursorActive && root.focusSection === 3 && root.nodeCursor === index
                        onActivated: {
                          root.nodeCursor = index
                          if (root.vpn) root.vpn.selectNode(modelData.name)
                        }
                        onHoveredRow: {
                          root.cursorActive = true
                          root.focusSection = 3
                          root.nodeCursor = index
                        }
                      }
                    }
                  }

                  Text {
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: -root.scrollReach / 2
                    visible: root.serverModel.length === 0
                    textFormat: Text.PlainText
                    text: root.t("vpn.noServers", "No servers match")
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                  }
                }
              }
            }

            Text {
              visible: root.usageLine !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.usageLine
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              elide: Text.ElideRight
            }

            Rectangle {
              visible: root.trafficRatio >= 0
              width: parent.width
              height: Style.space(3)
              radius: height / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.12)

              Rectangle {
                width: parent.width * Math.max(0.02, root.trafficRatio)
                height: parent.height
                radius: parent.radius
                color: root.accent
              }
            }
          }
          }
        }

        // ---------- Settings ----------
        Flickable {
          id: settingsFlick
          visible: root.page === 1
          focus: root.page === 1
          width: parent.width + root.scrollReach
          height: visible ? Math.min(settingsColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: settingsColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              root.scrollSettings(settingsFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              root.scrollSettings(-settingsFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Home) {
              settingsFlick.contentY = 0
              event.accepted = true
            } else if (event.key === Qt.Key_End) {
              settingsFlick.contentY = Math.max(0, settingsFlick.contentHeight - settingsFlick.height)
              event.accepted = true
            }
          }
          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: settingsColumn
            width: settingsFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(settingsBack.implicitHeight, settingsTitle.implicitHeight)

              Button {
                id: settingsBack
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                onClicked: {
                  root.page = 0
                  root.focusContent()
                }
              }

              Text {
                id: settingsTitle
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: root.t("vpn.settings", "Settings").toUpperCase()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
              }
            }

            Column {
              visible: !!root.vpn && root.vpn.lastError !== ""
              width: parent.width
              spacing: Style.space(6)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn ? root.vpn.errorText : ""
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
              }

              Button {
                visible: !!root.vpn && root.vpn.lastError !== ""
                text: root.t("vpn.dismiss", "Dismiss")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.caption
                verticalPadding: Style.space(5)
                bordered: true
                onClicked: if (root.vpn) root.vpn.dismissError()
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(6)

              RowLayout {
                width: parent.width
                spacing: Style.space(4)

                PanelSectionHeader {
                  text: (root.vpn && root.vpn.profiles.length > 1
                    ? root.t("vpn.profiles", "Profiles")
                    : root.t("vpn.profile", "Profile")).toUpperCase()
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  Layout.alignment: Qt.AlignVCenter
                }

                Item { Layout.fillWidth: true; implicitHeight: 1 }

                PanelActionButton {
                  iconText: "󰑐"
                  tooltipText: root.t("vpn.refreshAll", "Refresh all")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  enabled: !!root.vpn && root.vpn.profiles.length > 0 && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  Layout.alignment: Qt.AlignVCenter
                  onClicked: {
                    root.profileNotice = ""
                    if (root.vpn) root.vpn.refreshAllProfiles()
                  }
                }
              }

              Text {
                visible: !root.vpn || root.vpn.profiles.length === 0
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.noProfilesHint", "Add a subscription, a server link or YAML.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
              }

              Column {
                width: parent.width
                spacing: Style.space(4)

                Repeater {
                  model: root.vpn ? root.vpn.profiles : []

                  delegate: CursorSurface {
                    id: profileRow
                    required property var modelData
                    width: parent ? parent.width : 0
                    implicitHeight: Math.max(Style.space(44), profileContent.implicitHeight + Style.space(12))
                    readonly property bool isActive: !!root.vpn && root.vpn.profileId === modelData.id
                    hasCursor: root.hoveredProfile === modelData.id
                    current: isActive
                    foreground: root.foreground

                    MouseArea {
                      anchors.fill: parent
                      hoverEnabled: true
                      cursorShape: Qt.PointingHandCursor
                      onContainsMouseChanged: {
                        if (containsMouse) root.hoveredProfile = modelData.id
                        else if (root.hoveredProfile === modelData.id) root.hoveredProfile = ""
                      }
                      onClicked: {
                        if (!root.vpn) return
                        if (root.vpn.busy) {
                          root.showProfileNotice(root.t("vpn.busy", "Please wait…"))
                          return
                        }
                        if (profileRow.isActive) root.openProfileDetails(modelData.id)
                        else root.vpn.setActiveProfile(modelData.id)
                      }
                    }

                    RowLayout {
                      id: profileContent
                      anchors.left: parent.left
                      anchors.leftMargin: Style.space(10)
                      anchors.right: parent.right
                      anchors.rightMargin: Style.space(4)
                      anchors.verticalCenter: parent.verticalCenter
                      spacing: Style.space(6)

                      Text {
                        Layout.preferredWidth: Style.space(12)
                        textFormat: Text.PlainText
                        text: profileRow.isActive ? "✓" : ""
                        color: profileRow.isActive ? root.foreground : root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        font.bold: true
                        Layout.alignment: Qt.AlignVCenter
                      }

                      Column {
                        Layout.fillWidth: true
                        spacing: Style.space(1)

                        Text {
                          width: parent.width
                          textFormat: Text.PlainText
                          text: root.profileDisplayName(modelData)
                          color: profileRow.isActive ? root.foreground : root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.bodySmall
                          font.bold: profileRow.isActive
                          elide: Text.ElideRight
                        }

                        Text {
                          width: parent.width
                          textFormat: Text.PlainText
                          text: Model.profileMetaLine(modelData, root.t, Commons.I18n.formatNumber, Commons.I18n.formatLocale, root.serverCountLabel)
                          color: root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                          elide: Text.ElideRight
                        }
                      }

                      PanelActionButton {
                        iconText: "󰏫"
                        tooltipText: root.t("vpn.profileDetails", "Profile details")
                        foreground: root.foreground
                        fontFamily: root.fontFamily
                        enabled: !!root.vpn && !root.vpn.busy
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.openProfileDetails(modelData.id)
                      }
                    }
                  }
                }
              }

              Button {
                width: parent.width
                text: root.vpn && root.vpn.adding
                  ? root.t("vpn.adding", "Adding…")
                  : root.t("vpn.addProfile", "Add profile")
                iconText: "󰐕"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(8)
                enabled: !(root.vpn && root.vpn.busy)
                opacity: enabled ? 1 : 0.55
                onClicked: root.openAddPage(false)
              }

              Text {
                visible: root.profileNotice !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.profileNotice
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.connection", "Connection").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              CursorSurface {
                id: routingSettingsRow
                width: parent.width
                implicitHeight: Math.max(Style.space(44), routingSettingsContent.implicitHeight + Style.space(12))
                foreground: root.foreground
                opacity: root.vpn && root.vpn.profiles.length > 0 ? 1 : 0.55

                MouseArea {
                  anchors.fill: parent
                  enabled: !!root.vpn && root.vpn.profiles.length > 0 && !root.vpn.busy
                  hoverEnabled: true
                  cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                  onClicked: {
                    root.page = 5
                    root.focusContent()
                  }
                }

                RowLayout {
                  id: routingSettingsContent
                  anchors.left: parent.left
                  anchors.leftMargin: Style.space(10)
                  anchors.right: parent.right
                  anchors.rightMargin: Style.space(6)
                  anchors.verticalCenter: parent.verticalCenter
                  spacing: Style.space(8)

                  Text {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    text: root.t("vpn.routing", "Routing")
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    elide: Text.ElideRight
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: root.routingSummary()
                    color: root.vpn && root.vpn.routingError !== ""
                      ? root.urgent
                      : (root.hasRoutingSuggestion ? root.accent : root.dim)
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    elide: Text.ElideRight
                    Layout.maximumWidth: Math.max(0, routingSettingsContent.width * 0.5)
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: "󰅂"
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }
                }
              }

              Toggle {
                width: parent.width
                label: root.t("vpn.connectAutomatically", "Connect automatically")
                checked: !!root.vpn && root.vpn.settingsState.connect_on_login === true
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                opacity: root.vpn && root.vpn.busy ? 0.6 : 1
                onClicked: {
                  if (!root.vpn || root.vpn.busy) return
                  root.vpn.setSetting("connect_on_login", !(root.vpn.settingsState.connect_on_login === true))
                }
              }
            }

            PanelSeparator { foreground: root.foreground }

            CursorSurface {
              id: advancedRow
              width: parent.width
              implicitHeight: Math.max(Style.space(44), advancedContent.implicitHeight + Style.space(12))
              foreground: root.foreground

              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                  root.page = 4
                  root.focusContent()
                }
              }

              RowLayout {
                id: advancedContent
                anchors.left: parent.left
                anchors.leftMargin: Style.space(10)
                anchors.right: parent.right
                anchors.rightMargin: Style.space(6)
                anchors.verticalCenter: parent.verticalCenter
                spacing: Style.space(8)

                Text {
                  textFormat: Text.PlainText
                  text: "󰒓"
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  Layout.alignment: Qt.AlignVCenter
                }

                Text {
                  Layout.fillWidth: true
                  textFormat: Text.PlainText
                  text: root.t("vpn.showAdvanced", "Advanced")
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  elide: Text.ElideRight
                  Layout.alignment: Qt.AlignVCenter
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.advancedSummary()
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  Layout.alignment: Qt.AlignVCenter
                }

                Text {
                  textFormat: Text.PlainText
                  text: "󰅂"
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  Layout.alignment: Qt.AlignVCenter
                }
              }
            }

          }
        }

        // ---------- Routing ----------
        Flickable {
          id: routingFlick
          visible: root.page === 5
          focus: root.page === 5
          width: parent.width + root.scrollReach
          height: visible ? Math.min(routingColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: routingColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              routingFlick.contentY = Math.min(
                Math.max(0, routingFlick.contentHeight - routingFlick.height),
                routingFlick.contentY + routingFlick.height * 0.8
              )
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              routingFlick.contentY = Math.max(0, routingFlick.contentY - routingFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              root.page = 1
              event.accepted = true
            }
          }
          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: routingColumn
            width: routingFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(routingBack.implicitHeight, routingTitle.implicitHeight)

              Button {
                id: routingBack
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                onClicked: {
                  root.page = 1
                  root.focusContent()
                }
              }

              Text {
                id: routingTitle
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: root.t("vpn.routing", "Routing").toUpperCase()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
              }
            }

            Column {
              visible: (!!root.vpn && root.vpn.lastError !== "") || (!!root.vpn && root.vpn.routingError !== "")
              width: parent.width
              spacing: Style.space(6)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn && root.vpn.lastError !== ""
                  ? root.vpn.errorText
                  : (root.vpn ? root.vpn.localizedError(root.vpn.routingError) : "")
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
              }

              Button {
                visible: !!root.vpn && root.vpn.lastError !== ""
                text: root.t("vpn.dismiss", "Dismiss")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.caption
                verticalPadding: Style.space(5)
                bordered: true
                onClicked: if (root.vpn) root.vpn.dismissError()
              }
            }

            Text {
              visible: !!root.vpn && root.vpn.routingSource === "provider"
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingFromYamlHint", "This profile carries its own groups and rules. Pick a routing profile below to apply its rules instead.")
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }

            Column {
              visible: root.hasRoutingSuggestion && !!root.vpn
              width: parent.width
              spacing: Style.space(6)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingSuggestionTitle", "The subscription offers “%1”")
                  .arg(String(root.routingSuggestion.name || ""))
                color: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  Layout.fillWidth: true
                  text: root.t("vpn.routingSwitchTo", "Switch to it")
                  foreground: root.accent
                  accent: root.accent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  enabled: !!root.vpn && !root.vpn.busy
                  onClicked: root.applyRouting(root.routingSuggestion.id)
                }

                Button {
                  Layout.fillWidth: true
                  text: root.t("vpn.routingKeep", "Keep current")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  enabled: !!root.vpn && !root.vpn.busy
                  onClicked: root.dismissRoutingSuggestion()
                }
              }
            }

            PanelSeparator { foreground: root.foreground }

            PanelSectionHeader {
              text: root.t("vpn.routingProfiles", "Routing profiles").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Column {
              width: parent.width
              spacing: Style.space(4)

              Repeater {
                model: root.routingOptions()

                delegate: CursorSurface {
                  id: routingOption
                  required property var modelData
                  width: parent ? parent.width : 0
                  implicitHeight: Math.max(Style.space(48), routingOptionContent.implicitHeight + Style.space(14))
                  current: root.routingOptionSelected(modelData.id)
                  foreground: root.foreground

                  MouseArea {
                    anchors.fill: parent
                    enabled: !!root.vpn && !root.vpn.busy
                    hoverEnabled: true
                    cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: root.applyRouting(routingOption.modelData.id)
                  }

                  RowLayout {
                    id: routingOptionContent
                    anchors.left: parent.left
                    anchors.leftMargin: Style.space(10)
                    anchors.right: parent.right
                    anchors.rightMargin: Style.space(4)
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Style.space(8)

                    Item {
                      Layout.preferredWidth: Style.space(16)
                      Layout.preferredHeight: Style.space(16)
                      Layout.alignment: Qt.AlignVCenter

                      Rectangle {
                        anchors.centerIn: parent
                        width: Style.space(16)
                        height: width
                        radius: width / 2
                        color: "transparent"
                        border.width: 1
                        border.color: root.routingOptionSelected(routingOption.modelData.id) ? root.accent : root.dim
                      }

                      Rectangle {
                        visible: root.routingOptionSelected(routingOption.modelData.id)
                        anchors.centerIn: parent
                        width: Style.space(8)
                        height: width
                        radius: width / 2
                        color: root.accent
                      }
                    }

                    Column {
                      Layout.fillWidth: true
                      spacing: Style.space(1)

                      Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: String(routingOption.modelData.title || "")
                        color: root.foreground
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        font.bold: root.routingOptionSelected(routingOption.modelData.id)
                        elide: Text.ElideRight
                      }

                      Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: String(routingOption.modelData.subtitle || "")
                        color: root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        elide: Text.ElideRight
                      }
                    }

                    PanelActionButton {
                      iconText: "󰒓"
                      tooltipText: root.t("vpn.routingSettings", "Profile settings")
                      foreground: root.foreground
                      fontFamily: root.fontFamily
                      enabled: !!root.vpn
                      Layout.alignment: Qt.AlignVCenter
                      onClicked: root.openRoutingDetails(routingOption.modelData.id)
                    }
                  }
                }
              }
            }

            PanelSeparator { foreground: root.foreground }

            InfoLabel {
              text: root.t("vpn.routingAddRules", "Add by link").toUpperCase()
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              TextField {
                id: routingField
                Layout.fillWidth: true
                Layout.fillHeight: true
                text: root.routingDraft
                placeholderText: root.t("vpn.routingAddPlaceholder", "https://…, incy://… or JSON")
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                onTextChanged: root.routingDraft = text
                Keys.onEscapePressed: function(event) {
                  root.page = 1
                  root.focusContent()
                  event.accepted = true
                }
                Keys.onReturnPressed: function(event) {
                  root.addRoutingDraft()
                  event.accepted = true
                }
              }

              Button {
                text: root.t("vpn.add", "Add")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                Layout.fillHeight: true
                Layout.alignment: Qt.AlignVCenter
                enabled: root.routingDraft.trim() !== "" && !(root.vpn && root.vpn.busy)
                opacity: enabled ? 1 : 0.55
                onClicked: root.addRoutingDraft()
              }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingAddHint", "A Happ/INCY routing link or JSON profile.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Button {
              width: parent.width
              text: root.t("vpn.routingCreate", "Create a profile")
              iconText: "󰐕"
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              bordered: true
              enabled: !!root.vpn && !root.vpn.busy
              opacity: enabled ? 1 : 0.55
              onClicked: root.openRoutingEditor("")
            }

            Text {
              visible: root.routingNotice !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingNotice
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            PanelSeparator { foreground: root.foreground }

            PanelSectionHeader {
              text: root.t("vpn.routingSubscription", "Subscription routing").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingSwitchHint", "What to do when a subscription sends a new routing profile.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(4)

              Repeater {
                model: [
                  { key: "ask", label: root.t("vpn.routingSwitchAsk", "Ask") },
                  { key: "auto", label: root.t("vpn.routingSwitchAuto", "Automatically") },
                  { key: "off", label: root.t("vpn.routingSwitchOff", "Don’t switch") }
                ]

                delegate: Button {
                  required property var modelData
                  Layout.fillWidth: true
                  text: modelData.label
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(6)
                  horizontalPadding: Style.space(2)
                  bordered: true
                  selected: !!root.vpn && String(root.vpn.routingSwitch || "auto") === modelData.key
                  enabled: !!root.vpn && !root.vpn.busy
                  onClicked: if (root.vpn) root.vpn.setRoutingSwitch(modelData.key)
                }
              }
            }
          }
        }

        // ---------- Routing profile details ----------
        Flickable {
          id: routingDetailsFlick
          visible: root.page === 6
          focus: root.page === 6
          width: parent.width + root.scrollReach
          height: visible ? Math.min(routingDetailsColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: routingDetailsColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              routingDetailsFlick.contentY = Math.min(
                Math.max(0, routingDetailsFlick.contentHeight - routingDetailsFlick.height),
                routingDetailsFlick.contentY + routingDetailsFlick.height * 0.8
              )
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              routingDetailsFlick.contentY = Math.max(0, routingDetailsFlick.contentY - routingDetailsFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              root.closeRoutingDetails()
              event.accepted = true
            }
          }
          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: routingDetailsColumn
            width: routingDetailsFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(routingDetailsBack.implicitHeight, routingDetailsTitle.implicitHeight)

              Button {
                id: routingDetailsBack
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                onClicked: root.closeRoutingDetails()
              }

              Text {
                id: routingDetailsTitle
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(0, parent.width - routingDetailsBack.implicitWidth - Style.space(12))
                textFormat: Text.PlainText
                text: root.routingDetailName().toUpperCase()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignRight
              }
            }

            Column {
              width: parent.width
              spacing: Style.space(6)
              visible: root.routingDetailError() !== ""

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingDetailError()
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
              }
            }

            PanelSeparator { foreground: root.foreground }

            RowLayout {
              width: parent.width
              spacing: Style.space(8)

              Text {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                text: root.routingDetailLoading()
                  ? root.t("vpn.loading", "Loading…")
                  : root.routingDetailMeta()
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                Layout.alignment: Qt.AlignVCenter
              }

              Text {
                visible: root.routingOptionSelected(root.routingDetailId)
                  && !root.routingDetailLoading()
                textFormat: Text.PlainText
                text: root.t("vpn.routingSelected", "Selected")
                color: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                Layout.alignment: Qt.AlignVCenter
              }
            }

            Text {
              visible: root.routingDetailGeoLine() !== "" && !root.routingDetailLoading()
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingDetailGeoLine()
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Column {
              visible: root.routingDetailGeoWarnings().length > 0 && !root.routingDetailLoading()
              width: parent.width
              spacing: Style.space(3)

              Repeater {
                model: root.routingDetailGeoWarnings()

                delegate: Text {
                  required property string modelData
                  width: parent ? parent.width : 0
                  textFormat: Text.PlainText
                  text: modelData
                  color: root.urgent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            Text {
              visible: !root.routingDetailBuiltin() && !root.routingDetailLoading()
                && !root.routingOptionSelected(root.routingDetailId)
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingPickHint", "Select this profile in the routing list to use it.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Column {
              visible: root.routingDetailBuiltin() && !root.routingDetailLoading()
              width: parent.width
              spacing: Style.space(8)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingDetailId === "builtin:direct"
                  ? root.t("vpn.routingDirectHint", "Traffic bypasses the VPN.")
                  : root.t("vpn.routingGlobalHint", "All traffic goes through the selected server.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
              }

              PanelSeparator { foreground: root.foreground }

              PanelSectionHeader {
                text: root.t("vpn.routingRules", "Rules").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingPrivateDirect", "Private and local addresses go direct.")
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingDetailId === "builtin:direct"
                  ? root.t("vpn.routingRestDirect", "Everything else goes direct.")
                  : root.t("vpn.routingRestProxy", "Everything else goes through VPN.")
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
              }
            }

            Column {
              visible: !root.routingDetailBuiltin() && !root.routingDetailLoading()
                && root.routingDetailError() === ""
              width: parent.width
              spacing: Style.space(8)

              PanelSectionHeader {
                text: root.t("vpn.routingRules", "Rules").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: (root.routingDetailGlobalProxy()
                  ? root.t("vpn.routingOtherProxy", "Everything else goes through VPN")
                  : root.t("vpn.routingOtherDirect", "Everything else goes direct"))
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Repeater {
                model: [
                  {
                    key: "direct",
                    label: root.t("vpn.routingDirect", "Direct"),
                    glyph: "󰁔",
                    color: root.foreground
                  },
                  {
                    key: "proxy",
                    label: root.t("vpn.routingProxy", "Through VPN"),
                    glyph: "󰖟",
                    color: root.accent
                  },
                  {
                    key: "block",
                    label: root.t("vpn.routingBlock", "Block"),
                    glyph: "󰜺",
                    color: root.urgent
                  }
                ]

                delegate: Column {
                  required property var modelData
                  width: routingDetailsColumn.width
                  spacing: Style.space(2)
                  readonly property var group: root.routingDetailGroup(modelData.key)

                  CursorSurface {
                    width: parent.width
                    implicitHeight: Math.max(Style.space(44), groupHeader.implicitHeight + Style.space(12))
                    foreground: root.foreground

                    MouseArea {
                      anchors.fill: parent
                      hoverEnabled: true
                      cursorShape: Qt.PointingHandCursor
                      onClicked: root.toggleRoutingDetailGroup(modelData.key)
                    }

                    RowLayout {
                      id: groupHeader
                      anchors.left: parent.left
                      anchors.leftMargin: Style.space(10)
                      anchors.right: parent.right
                      anchors.rightMargin: Style.space(8)
                      anchors.verticalCenter: parent.verticalCenter
                      spacing: Style.space(8)

                      Text {
                        textFormat: Text.PlainText
                        text: modelData.glyph
                        color: modelData.color
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        Layout.alignment: Qt.AlignVCenter
                      }

                      Text {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        text: modelData.label
                        color: root.foreground
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        elide: Text.ElideRight
                        Layout.alignment: Qt.AlignVCenter
                      }

                      Text {
                        textFormat: Text.PlainText
                        text: String(group.count)
                        color: modelData.color
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        Layout.alignment: Qt.AlignVCenter
                      }

                      Text {
                        textFormat: Text.PlainText
                        text: group.open ? "󰅃" : "󰅂"
                        color: root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        Layout.alignment: Qt.AlignVCenter
                      }
                    }
                  }

                  Column {
                    visible: group.open
                    width: parent.width - Style.space(12)
                    x: Style.space(6)
                    spacing: Style.space(4)

                    Text {
                      visible: group.sites.length > 0
                      textFormat: Text.PlainText
                      text: root.t("vpn.routingDomains", "Domains")
                      color: root.dim
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                    }

                    Text {
                      visible: group.sites.length > 0
                      width: parent.width
                      textFormat: Text.PlainText
                      text: root.routingDetailListText(group.sites)
                      color: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: Text.Wrap
                    }

                    Text {
                      visible: group.ips.length > 0
                      textFormat: Text.PlainText
                      text: root.t("vpn.routingIpAddresses", "IP addresses")
                      color: root.dim
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                    }

                    Text {
                      visible: group.ips.length > 0
                      width: parent.width
                      textFormat: Text.PlainText
                      text: root.routingDetailListText(group.ips)
                      color: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: Text.Wrap
                    }

                    Text {
                      visible: group.count === 0
                      textFormat: Text.PlainText
                      text: root.t("vpn.routingNoGroupRules", "No rules in this group.")
                      color: root.dim
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: Text.Wrap
                    }
                  }
                }
              }

              Text {
                visible: !root.routingDetailHasRules()
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingNoRules", "No rules in this profile.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            PanelSeparator {
              visible: !root.routingDetailLoading() && !root.routingDetailBuiltin()
              foreground: root.foreground
            }

            Button {
              visible: root.routingDetailEditable() && !root.routingDetailLoading()
              width: parent.width
              text: root.t("vpn.routingEdit", "Edit profile")
              iconText: "󰏫"
              foreground: root.accent
              accent: root.accent
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              bordered: true
              enabled: !!root.vpn && !root.vpn.busy
              onClicked: root.openRoutingEditor(root.routingDetailId)
            }

            Button {
              visible: root.routingDetailUrl() !== "" && !root.routingDetailLoading()
              width: parent.width
              text: root.t("vpn.routingRefresh", "Refresh profile")
              iconText: "󰑐"
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              bordered: true
              enabled: !!root.vpn && !root.vpn.busy
              onClicked: if (root.vpn) root.vpn.refreshRouting(root.routingDetailId)
            }

            Button {
              visible: !root.routingDetailBuiltin() && !root.routingDetailLoading()
                && root.routingDetailError() === ""
              width: parent.width
              text: root.t("vpn.routingDelete", "Delete profile")
              iconText: "󰆴"
              foreground: root.urgent
              accent: root.urgent
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              bordered: true
              enabled: !!root.vpn && !root.vpn.busy
              onClicked: root.routingDetailDeletePrompt = !root.routingDetailDeletePrompt
            }

            RowLayout {
              visible: root.routingDetailDeletePrompt
              width: parent.width
              spacing: Style.space(6)

              Text {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                text: root.t("vpn.confirmDeleteProfile", "Delete profile?")
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                Layout.alignment: Qt.AlignVCenter
              }

              Button {
                text: root.t("vpn.remove", "Remove")
                foreground: root.urgent
                accent: root.urgent
                fontFamily: root.fontFamily
                fontSize: Style.font.caption
                verticalPadding: Style.space(5)
                bordered: true
                Layout.alignment: Qt.AlignVCenter
                onClicked: root.deleteRoutingDetail()
              }

              Button {
                text: root.t("vpn.keep", "Keep")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.caption
                verticalPadding: Style.space(5)
                bordered: true
                Layout.alignment: Qt.AlignVCenter
                onClicked: root.routingDetailDeletePrompt = false
              }
            }
          }
        }

        // ---------- Routing profile editor ----------
        Flickable {
          id: routingEditorFlick
          visible: root.page === 7
          focus: root.page === 7
          width: parent.width + root.scrollReach
          height: visible ? Math.min(routingEditorColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: routingEditorColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              routingEditorFlick.contentY = Math.min(
                Math.max(0, routingEditorFlick.contentHeight - routingEditorFlick.height),
                routingEditorFlick.contentY + routingEditorFlick.height * 0.8
              )
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              routingEditorFlick.contentY = Math.max(0, routingEditorFlick.contentY - routingEditorFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              root.closeRoutingEditor()
              event.accepted = true
            }
          }
          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: routingEditorColumn
            width: routingEditorFlick.width - root.scrollReach
            spacing: Style.space(12)

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Button {
                text: root.t("vpn.cancel", "Cancel")
                iconText: "󰅖"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: !root.routingEditPending
                onClicked: root.closeRoutingEditor()
              }

              Item { Layout.fillWidth: true; implicitHeight: 1 }

              Button {
                text: root.routingEditPending
                  ? root.t("vpn.saving", "Saving…")
                  : root.t("vpn.save", "Save")
                foreground: root.accent
                accent: root.accent
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: !!root.vpn && !root.vpn.busy && !root.routingEditPending
                onClicked: root.saveRoutingEditor()
              }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingEditId === ""
                ? root.t("vpn.routingNewProfile", "New profile")
                : root.t("vpn.routingEditProfile", "Edit profile")
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.title
              font.bold: true
              elide: Text.ElideRight
            }

            Text {
              visible: root.routingEditError !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingEditError
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }

            PanelSeparator { foreground: root.foreground }

            PanelSectionHeader {
              text: root.t("vpn.routingMain", "Main").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            TextField {
              id: routingEditNameField
              width: parent.width
              text: root.routingEditName
              placeholderText: root.t("vpn.routingNamePlaceholder", "Profile name")
              foreground: root.foreground
              accent: root.accent
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              onTextChanged: root.routingEditName = text
              Keys.onReturnPressed: root.saveRoutingEditor()
            }

            Toggle {
              width: parent.width
              label: root.t("vpn.routingGlobalProxy", "Everything else through VPN")
              checked: root.routingEditGlobalProxy
              foreground: root.foreground
              fontFamily: root.fontFamily
              titleSize: Style.font.bodySmall
              onClicked: root.routingEditGlobalProxy = !root.routingEditGlobalProxy
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingEditGlobalProxy
                ? root.t("vpn.routingGlobalProxyHint", "Traffic without a matching rule goes through the selected server.")
                : root.t("vpn.routingGlobalDirectHint", "Traffic without a matching rule goes direct.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            PanelSeparator { foreground: root.foreground }

            PanelSectionHeader {
              text: root.t("vpn.routingRules", "Rules").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingEditorHint", "One rule per line. Domains support domain:, full:, keyword: and geosite:; IP lists support CIDR and geoip:.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            // Direct rules
            Column {
              width: parent.width
              spacing: Style.space(4)

              CursorSurface {
                width: parent.width
                implicitHeight: Math.max(Style.space(44), directHeader.implicitHeight + Style.space(12))
                foreground: root.foreground

                MouseArea {
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onClicked: root.toggleRoutingEditGroup("direct")
                }

                RowLayout {
                  id: directHeader
                  anchors.left: parent.left
                  anchors.leftMargin: Style.space(10)
                  anchors.right: parent.right
                  anchors.rightMargin: Style.space(8)
                  anchors.verticalCenter: parent.verticalCenter
                  spacing: Style.space(8)

                  Text {
                    textFormat: Text.PlainText
                    text: "󰁔"
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    text: root.t("vpn.routingDirect", "Direct")
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: String(root.routingEditGroup("direct").count)
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: root.routingEditDirectOpen ? "󰅃" : "󰅂"
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }
                }
              }

              Column {
                visible: root.routingEditDirectOpen
                width: parent.width
                spacing: Style.space(5)

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingDomains", "Domains")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(104)
                  color: "transparent"
                  borderSpec: Border.controlSpec(routingEditDirectSitesField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: routingEditDirectSitesField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: routingEditDirectSitesField
                      width: parent.width
                      text: root.routingEditDirectSites
                      placeholderText: "example.com\ngeosite:ru"
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.Wrap
                      selectByMouse: true
                      background: null
                      onTextChanged: root.routingEditDirectSites = text
                    }
                  }
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingIpAddresses", "IP addresses")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(78)
                  color: "transparent"
                  borderSpec: Border.controlSpec(routingEditDirectIpsField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: routingEditDirectIpsField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: routingEditDirectIpsField
                      width: parent.width
                      text: root.routingEditDirectIps
                      placeholderText: "10.0.0.0/8\ngeoip:ru"
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.Wrap
                      selectByMouse: true
                      background: null
                      onTextChanged: root.routingEditDirectIps = text
                    }
                  }
                }
              }
            }

            // Proxy rules
            Column {
              width: parent.width
              spacing: Style.space(4)

              CursorSurface {
                width: parent.width
                implicitHeight: Math.max(Style.space(44), proxyHeader.implicitHeight + Style.space(12))
                foreground: root.foreground

                MouseArea {
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onClicked: root.toggleRoutingEditGroup("proxy")
                }

                RowLayout {
                  id: proxyHeader
                  anchors.left: parent.left
                  anchors.leftMargin: Style.space(10)
                  anchors.right: parent.right
                  anchors.rightMargin: Style.space(8)
                  anchors.verticalCenter: parent.verticalCenter
                  spacing: Style.space(8)

                  Text {
                    textFormat: Text.PlainText
                    text: "󰖟"
                    color: root.accent
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    text: root.t("vpn.routingProxy", "Through VPN")
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: String(root.routingEditGroup("proxy").count)
                    color: root.accent
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: root.routingEditProxyOpen ? "󰅃" : "󰅂"
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }
                }
              }

              Column {
                visible: root.routingEditProxyOpen
                width: parent.width
                spacing: Style.space(5)

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingDomains", "Domains")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(104)
                  color: "transparent"
                  borderSpec: Border.controlSpec(routingEditProxySitesField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: routingEditProxySitesField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: routingEditProxySitesField
                      width: parent.width
                      text: root.routingEditProxySites
                      placeholderText: "example.com\ngeosite:youtube"
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.Wrap
                      selectByMouse: true
                      background: null
                      onTextChanged: root.routingEditProxySites = text
                    }
                  }
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingIpAddresses", "IP addresses")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(78)
                  color: "transparent"
                  borderSpec: Border.controlSpec(routingEditProxyIpsField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: routingEditProxyIpsField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: routingEditProxyIpsField
                      width: parent.width
                      text: root.routingEditProxyIps
                      placeholderText: "1.1.1.1\ngeoip:us"
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.Wrap
                      selectByMouse: true
                      background: null
                      onTextChanged: root.routingEditProxyIps = text
                    }
                  }
                }
              }
            }

            // Block rules
            Column {
              width: parent.width
              spacing: Style.space(4)

              CursorSurface {
                width: parent.width
                implicitHeight: Math.max(Style.space(44), blockHeader.implicitHeight + Style.space(12))
                foreground: root.foreground

                MouseArea {
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onClicked: root.toggleRoutingEditGroup("block")
                }

                RowLayout {
                  id: blockHeader
                  anchors.left: parent.left
                  anchors.leftMargin: Style.space(10)
                  anchors.right: parent.right
                  anchors.rightMargin: Style.space(8)
                  anchors.verticalCenter: parent.verticalCenter
                  spacing: Style.space(8)

                  Text {
                    textFormat: Text.PlainText
                    text: "󰜺"
                    color: root.urgent
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    text: root.t("vpn.routingBlock", "Block")
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: String(root.routingEditGroup("block").count)
                    color: root.urgent
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: root.routingEditBlockOpen ? "󰅃" : "󰅂"
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    Layout.alignment: Qt.AlignVCenter
                  }
                }
              }

              Column {
                visible: root.routingEditBlockOpen
                width: parent.width
                spacing: Style.space(5)

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingDomains", "Domains")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(104)
                  color: "transparent"
                  borderSpec: Border.controlSpec(routingEditBlockSitesField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: routingEditBlockSitesField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: routingEditBlockSitesField
                      width: parent.width
                      text: root.routingEditBlockSites
                      placeholderText: "ads.example.com\ngeosite:category-ads-all"
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.Wrap
                      selectByMouse: true
                      background: null
                      onTextChanged: root.routingEditBlockSites = text
                    }
                  }
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingIpAddresses", "IP addresses")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(78)
                  color: "transparent"
                  borderSpec: Border.controlSpec(routingEditBlockIpsField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: routingEditBlockIpsField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: routingEditBlockIpsField
                      width: parent.width
                      text: root.routingEditBlockIps
                      placeholderText: "203.0.113.0/24\ngeoip:cn"
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.Wrap
                      selectByMouse: true
                      background: null
                      onTextChanged: root.routingEditBlockIps = text
                    }
                  }
                }
              }
            }
          }
        }

        // ---------- Advanced ----------
        Flickable {
          id: advancedFlick
          visible: root.page === 4
          focus: root.page === 4
          width: parent.width + root.scrollReach
          height: visible ? Math.min(advancedColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: advancedColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              advancedFlick.contentY = Math.min(
                Math.max(0, advancedFlick.contentHeight - advancedFlick.height),
                advancedFlick.contentY + advancedFlick.height * 0.8
              )
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              advancedFlick.contentY = Math.max(0, advancedFlick.contentY - advancedFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              root.page = 1
              event.accepted = true
            }
          }
          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: advancedColumn
            width: advancedFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(advancedBack.implicitHeight, advancedTitle.implicitHeight)

              Button {
                id: advancedBack
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                onClicked: {
                  root.page = 1
                  root.focusContent()
                }
              }

              Text {
                id: advancedTitle
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: root.t("vpn.showAdvanced", "Advanced").toUpperCase()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(10)

              PanelSectionHeader {
                text: root.t("vpn.port", "Local port").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.portHint", "SOCKS5/HTTP on 127.0.0.1")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: portField
                  Layout.preferredWidth: Style.space(76)
                  Layout.fillHeight: true
                  text: root.portDraft
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: TextInput.AlignHCenter
                  verticalPadding: Style.space(7)
                  validator: IntValidator { bottom: 1024; top: 65535 }
                  onTextChanged: root.portDraft = text
                  Keys.onEscapePressed: function(event) {
                    root.page = 1
                    root.focusContent()
                    event.accepted = true
                  }
                  Keys.onReturnPressed: function(event) {
                    root.applyPort()
                    event.accepted = true
                  }
                }

                Button {
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  Layout.fillHeight: true
                  Layout.alignment: Qt.AlignVCenter
                  enabled: !(root.vpn && root.vpn.busy)
                  opacity: enabled ? 1 : 0.55
                  onClicked: root.applyPort()
                }

                Item { Layout.fillWidth: true; implicitHeight: 1 }
              }

              Text {
                visible: root.portError !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.portError
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              PanelSeparator { foreground: root.foreground }

              PanelSectionHeader {
                text: root.t("vpn.tunStack", "TUN stack").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(4)

                Repeater {
                  model: [
                    { key: "gvisor", label: "gVisor" },
                    { key: "mixed", label: "Mixed" },
                    { key: "system", label: "System" }
                  ]

                  delegate: Button {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.label
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.caption
                    verticalPadding: Style.space(6)
                    horizontalPadding: Style.space(2)
                    bordered: true
                    selected: !!root.vpn && String(root.vpn.settingsState.tun_stack || "gvisor") === modelData.key
                    enabled: !!root.vpn && !root.vpn.busy
                    onClicked: root.setTunStack(modelData.key)
                  }
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Text {
                  textFormat: Text.PlainText
                  text: "MTU"
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  Layout.alignment: Qt.AlignVCenter
                }

                TextField {
                  id: tunMtuField
                  Layout.preferredWidth: Style.space(76)
                  Layout.fillHeight: true
                  text: root.tunMtuDraft
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: TextInput.AlignHCenter
                  verticalPadding: Style.space(7)
                  validator: IntValidator { bottom: 1280; top: 9000 }
                  onTextChanged: root.tunMtuDraft = text
                  Keys.onReturnPressed: root.applyTunMtu()
                }

                Button {
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.vpn && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  onClicked: root.applyTunMtu()
                }

                Item { Layout.fillWidth: true; implicitHeight: 1 }
              }

              Text {
                visible: root.mtuError !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.mtuError
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              PanelSeparator { foreground: root.foreground }

              PanelSectionHeader {
                text: root.t("vpn.dnsAndTun", "DNS and TUN").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Toggle {
                width: parent.width
                label: root.t("vpn.providerDns", "Provider DNS")
                checked: !root.vpn || root.vpn.settingsState.use_provider_dns !== false
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                onClicked: if (root.vpn) root.vpn.setSetting("use_provider_dns", root.vpn.settingsState.use_provider_dns === false)
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.providerDnsHint", "Take DNS from the profile YAML. Turn it off to use Omahomo's own DNS.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Toggle {
                width: parent.width
                label: root.t("vpn.strictRoute", "Strict TUN route")
                checked: !root.vpn || root.vpn.settingsState.tun_strict_route !== false
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                onClicked: if (root.vpn) root.vpn.setSetting("tun_strict_route", root.vpn.settingsState.tun_strict_route === false)
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.strictRouteHint", "Keep traffic inside the TUN interface. Turning it off can leak traffic outside the tunnel.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Toggle {
                width: parent.width
                label: root.t("vpn.ipv6", "IPv6")
                checked: !root.vpn || root.vpn.settingsState.ipv6 !== false
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                onClicked: if (root.vpn) root.vpn.setSetting("ipv6", root.vpn.settingsState.ipv6 === false)
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.ipv6Hint", "Let mihomo use IPv6. Turn it off if your provider or network has no IPv6 support.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              PanelSeparator { foreground: root.foreground }

              Column {
                width: parent.width
                spacing: Style.space(6)

                PanelSectionHeader {
                  text: root.t("vpn.diagnostics", "Diagnostics").toUpperCase()
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                }

                RowLayout {
                  width: parent.width
                  spacing: Style.space(6)

                  Button {
                    Layout.fillWidth: true
                    text: root.vpn && root.vpn.busy && root.vpn.actionName === "doctor"
                      ? root.t("vpn.busy", "Please wait…")
                      : root.t("vpn.doctor", "Run diagnostics")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    enabled: !(root.vpn && root.vpn.busy)
                    opacity: enabled ? 1 : 0.55
                    onClicked: if (root.vpn) root.vpn.runDoctor()
                  }

                  Button {
                    visible: !!root.vpn && !!root.vpn.doctorResult
                    Layout.fillWidth: true
                    text: root.t("vpn.copyReport", "Copy report")
                    iconText: "󰆏"
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    onClicked: if (root.vpn) root.vpn.copyText(root.reportText())
                  }
                }

                Column {
                  width: parent.width
                  spacing: Style.space(3)
                  visible: !!root.vpn && !!root.vpn.doctorResult

                  Repeater {
                    model: root.vpn && root.vpn.doctorResult && Array.isArray(root.vpn.doctorResult.checks) ? root.vpn.doctorResult.checks : []

                    delegate: RowLayout {
                      required property var modelData
                      width: parent.width
                      spacing: Style.space(8)

                      Text {
                        textFormat: Text.PlainText
                        text: modelData.ok ? root.t("vpn.checkOk", "OK") : root.t("vpn.checkFail", "FAIL")
                        color: modelData.ok ? root.foreground : root.urgent
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        font.bold: true
                        Layout.preferredWidth: Style.space(48)
                        Layout.alignment: Qt.AlignTop
                      }

                      Text {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        text: root.checkLabel(modelData.id)
                        color: root.foreground
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        elide: Text.ElideRight
                        Layout.alignment: Qt.AlignTop
                      }

                      Text {
                        id: checkDetail
                        textFormat: Text.PlainText
                        text: String(modelData.detail || "")
                        color: root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignRight
                        Layout.preferredWidth: Math.max(0, parent.width * 0.42)
                        Layout.alignment: Qt.AlignTop

                        MouseArea {
                          id: checkDetailHover
                          anchors.fill: parent
                          hoverEnabled: true
                        }

                        PanelToolTip {
                          visible: checkDetailHover.containsMouse && checkDetail.text !== ""
                          text: checkDetail.text
                          fontFamily: root.fontFamily
                        }
                      }
                    }
                  }
                }
              }

            }
          }
        }

        // ---------- Add profile ----------
        Flickable {
          id: addFlick
          visible: root.page === 3
          focus: root.page === 3
          width: parent.width + root.scrollReach
          height: visible ? Math.min(addColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: addColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              addFlick.contentY = Math.min(
                Math.max(0, addFlick.contentHeight - addFlick.height),
                addFlick.contentY + addFlick.height * 0.8
              )
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              addFlick.contentY = Math.max(0, addFlick.contentY - addFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              root.page = root.addFromMain ? 0 : 1
              root.addFromMain = false
              event.accepted = true
            }
          }
          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: addColumn
            width: addFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(addBack.implicitHeight, addTitle.implicitHeight)

              Button {
                id: addBack
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                onClicked: {
                  root.page = root.addFromMain ? 0 : 1
                  root.addFromMain = false
                  root.focusContent()
                }
              }

              Text {
                id: addTitle
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: root.t("vpn.addProfile", "Add profile").toUpperCase()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
              }
            }

            Column {
              visible: !!root.vpn && root.vpn.lastError !== ""
              width: parent.width
              spacing: Style.space(6)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn ? root.vpn.errorText : ""
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
              }

              Button {
                text: root.t("vpn.dismiss", "Dismiss")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.caption
                verticalPadding: Style.space(5)
                bordered: true
                onClicked: if (root.vpn) root.vpn.dismissError()
              }
            }

            PanelSeparator { foreground: root.foreground }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.addHint", "A subscription, one or more server links, or a YAML profile.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            BorderSurface {
              width: parent.width
              height: Style.space(132)
              color: "transparent"
              borderSpec: Border.controlSpec(addInput.activeFocus ? "focus" : "normal", root.foreground, root.accent)
              radius: Style.cornerRadius

              TextArea {
                id: addInput
                anchors.fill: parent
                anchors.leftMargin: Style.space(10)
                anchors.rightMargin: Style.space(10)
                anchors.topMargin: Style.space(7)
                anchors.bottomMargin: Style.space(7)
                text: root.addDraft
                placeholderText: "https://…\n\nvless://…\nvmess://…\ntrojan://…\n\nproxies:"
                color: root.foreground
                selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                selectedTextColor: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: TextArea.Wrap
                selectByMouse: true
                background: null
                onTextChanged: root.addDraft = text
                Keys.onEscapePressed: function(event) {
                  root.page = root.addFromMain ? 0 : 1
                  root.addFromMain = false
                  root.focusContent()
                  event.accepted = true
                }
              }
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Rectangle {
                visible: root.addDraft.trim() !== ""
                height: Style.space(24)
                width: kindLabel.implicitWidth + Style.space(18)
                radius: height / 2
                color: {
                  var kind = root.addInputKind(root.addDraft)
                  if (kind === "unknown") return Qt.rgba(root.urgent.r, root.urgent.g, root.urgent.b, 0.14)
                  return Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.16)
                }

                Text {
                  id: kindLabel
                  anchors.centerIn: parent
                  textFormat: Text.PlainText
                  text: root.addKindLabel(root.addDraft)
                  color: root.addInputKind(root.addDraft) === "unknown" ? root.urgent : root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }
              }

              Item { Layout.fillWidth: true; implicitHeight: 1 }
            }

            Button {
              width: parent.width
              text: root.vpn && root.vpn.adding
                ? root.t("vpn.adding", "Adding…")
                : root.t("vpn.add", "Add")
              iconText: "󰐕"
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              bordered: true
              verticalPadding: Style.space(9)
              enabled: root.addDraft.trim() !== "" && !(root.vpn && root.vpn.busy)
              opacity: enabled ? 1 : 0.55
              onClicked: root.submitAdd()
            }
          }
        }


        Flickable {
          id: detailsFlick
          visible: root.page === 2
          focus: root.page === 2
          width: parent.width + root.scrollReach
          height: visible ? Math.min(detailsColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: detailsColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              detailsFlick.contentY = Math.min(
                Math.max(0, detailsFlick.contentHeight - detailsFlick.height),
                detailsFlick.contentY + detailsFlick.height * 0.8
              )
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              detailsFlick.contentY = Math.max(0, detailsFlick.contentY - detailsFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              root.page = 1
              event.accepted = true
            }
          }
          ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            padding: 0
            contentItem: Rectangle {
              radius: width / 2
              color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
            }
            background: Rectangle { color: "transparent" }
          }

          Column {
            id: detailsColumn
            width: detailsFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(detailsBack.implicitHeight, detailsTitle.implicitHeight)

              Button {
                id: detailsBack
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                onClicked: {
                  root.page = 1
                  root.detailsProfileId = ""
                  root.focusContent()
                }
              }

              Text {
                id: detailsTitle
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: root.detailProfile
                  ? root.profileDisplayName(root.detailProfile).toUpperCase()
                  : root.t("vpn.profile", "Profile").toUpperCase()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
                elide: Text.ElideRight
                width: Math.max(0, parent.width - detailsBack.implicitWidth - Style.space(12))
                horizontalAlignment: Text.AlignRight
              }
            }

            Column {
              width: parent.width
              spacing: Style.space(6)
              // Profile-page errors only: a VPN-wide error belongs on the
              // main page, not on top of an unrelated profile.
              visible: root.detailsNotice !== "" || root.detailsSourceError !== ""

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.detailsNotice !== "" ? root.detailsNotice : root.detailsSourceError
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
              }

              Button {
                text: root.t("vpn.dismiss", "Dismiss")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.caption
                verticalPadding: Style.space(5)
                bordered: true
                onClicked: {
                  root.detailsNotice = ""
                  root.detailsSourceError = ""
                }
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.profileName", "Name").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: detailsNameField
                  Layout.fillWidth: true
                  Layout.fillHeight: true
                  text: root.detailsName
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  onTextChanged: root.detailsName = text
                  Keys.onReturnPressed: root.saveDetailsName()
                }

                Button {
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.detailProfile && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  onClicked: root.saveDetailsName()
                }
              }
            }

            Column {
              width: parent.width
              spacing: Style.space(6)
              visible: root.detailTraffic() !== "" || root.detailExpiry() !== ""
                || root.detailNodeCount() !== "" || root.detailUpdated() !== ""

              PanelSectionHeader {
                text: root.t("vpn.subscription", "Subscription").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(8)
                visible: root.detailNodeCount() !== ""

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.servers", "Servers")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  Layout.alignment: Qt.AlignVCenter
                }

                Text {
                  Layout.fillWidth: true
                  textFormat: Text.PlainText
                  text: root.detailNodeCount()
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: Text.AlignRight
                  Layout.alignment: Qt.AlignVCenter
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(8)
                visible: root.detailTraffic() !== ""

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.traffic", "Traffic")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  Layout.alignment: Qt.AlignVCenter
                }

                Text {
                  Layout.fillWidth: true
                  textFormat: Text.PlainText
                  text: root.detailTraffic()
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: Text.AlignRight
                  elide: Text.ElideLeft
                  Layout.alignment: Qt.AlignVCenter
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(8)
                visible: root.detailExpiry() !== ""

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.expiresLabel", "Expires")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  Layout.alignment: Qt.AlignVCenter
                }

                Text {
                  Layout.fillWidth: true
                  textFormat: Text.PlainText
                  text: root.detailExpiry()
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: Text.AlignRight
                  elide: Text.ElideLeft
                  Layout.alignment: Qt.AlignVCenter
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(8)
                visible: root.detailUpdated() !== ""

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.updated", "Updated")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  Layout.alignment: Qt.AlignVCenter
                }

                Text {
                  Layout.fillWidth: true
                  textFormat: Text.PlainText
                  text: root.detailUpdated()
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: Text.AlignRight
                  Layout.alignment: Qt.AlignVCenter
                }
              }
            }

            Column {
              visible: !!root.detailProfile && root.detailProfile.kind === "subscription"
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.update", "Updates").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Toggle {
                width: parent.width
                label: root.t("vpn.autoUpdate", "Update automatically")
                checked: !!root.detailProfile && root.detailProfile.auto_update === true
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                onClicked: root.setDetailsAutoUpdate(!(root.detailProfile && root.detailProfile.auto_update === true))
              }

              RowLayout {
                visible: !!root.detailProfile && root.detailProfile.auto_update === true
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: detailsIntervalField
                  Layout.preferredWidth: Style.space(76)
                  Layout.fillHeight: true
                  text: root.detailsIntervalDraft
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: TextInput.AlignHCenter
                  verticalPadding: Style.space(7)
                  validator: IntValidator { bottom: 1; top: 168 }
                  onTextChanged: root.detailsIntervalDraft = text
                  Keys.onReturnPressed: root.applyDetailsInterval()
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.hours", "hours")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  Layout.alignment: Qt.AlignVCenter
                }

                Button {
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.detailProfile && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  onClicked: root.applyDetailsInterval()
                }

                Item { Layout.fillWidth: true; implicitHeight: 1 }
              }

              Button {
                width: parent.width
                text: root.t("vpn.refreshNow", "Refresh now")
                iconText: "󰑐"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                enabled: !!root.detailProfile && !root.vpn.busy
                opacity: enabled ? 1 : 0.55
                onClicked: if (root.vpn) root.vpn.refreshProfile(root.detailsProfileId)
              }

              Button {
                visible: !!root.detailProfile && String(root.detailProfile.homepage || "") !== ""
                text: root.t("vpn.openHomepage", "Open provider page")
                iconText: "󰏌"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                onClicked: root.openHomepage()
              }
            }

            PanelSeparator {
              foreground: root.foreground
              visible: !!root.detailProfile && root.detailProfile.kind === "subscription"
            }

            Column {
              visible: !!root.detailProfile && root.detailProfile.kind === "manual"
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.servers", "Servers").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Column {
                width: parent.width
                spacing: Style.space(2)

                Repeater {
                  model: root.detailProfile && Array.isArray(root.detailProfile.nodes) ? root.detailProfile.nodes : []

                  delegate: RowLayout {
                    id: detailNodeRow
                    required property var modelData
                    width: parent.width
                    spacing: Style.space(6)

                    Text {
                      Layout.fillWidth: true
                      textFormat: Text.PlainText
                      text: String(detailNodeRow.modelData.name || "")
                      color: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.bodySmall
                      elide: Text.ElideRight
                      Layout.alignment: Qt.AlignVCenter
                    }

                    PanelActionButton {
                      iconText: "󰆴"
                      tooltipText: root.t("vpn.removeNode", "Remove server")
                      foreground: root.foreground
                      hoverColor: root.urgent
                      fontFamily: root.fontFamily
                      enabled: !!root.vpn && !root.vpn.busy
                      Layout.alignment: Qt.AlignVCenter
                      onClicked: {
                        if (root.vpn) root.vpn.removeManualNode(root.detailsProfileId, detailNodeRow.modelData.id)
                      }
                    }
                  }
                }
              }
            }

            PanelSeparator {
              foreground: root.foreground
              visible: !!root.detailProfile
                && (root.detailProfile.kind === "manual" || root.detailProfile.kind === "local")
            }

            Column {
              width: parent.width
              spacing: Style.space(6)
              visible: !!root.detailProfile && root.detailProfile.kind === "local"

              Button {
                width: parent.width
                text: root.detailsYamlOpen
                  ? root.t("vpn.hideYaml", "Hide YAML")
                  : root.t("vpn.showYaml", "Show YAML")
                iconText: root.detailsYamlOpen ? "󰅃" : "󰅀"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                onClicked: root.detailsYamlOpen = !root.detailsYamlOpen
              }

              Column {
                visible: root.detailsYamlOpen
                width: parent.width
                spacing: Style.space(6)

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.yamlEditHint", "Saving replaces this profile's YAML. Ports, TUN and the controller stay managed by Omahomo.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(190)
                  color: "transparent"
                  borderSpec: Border.controlSpec(detailsYamlField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: detailsYamlField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: detailsYamlField
                      width: parent.width
                      text: root.detailsYaml
                      readOnly: false
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.NoWrap
                      selectByMouse: true
                      background: null
                      onTextChanged: {
                        if (root.detailsYaml !== text) {
                          root.detailsYaml = text
                          root.detailsDirty = true
                        }
                      }
                    }
                  }
                }

                RowLayout {
                  width: parent.width
                  spacing: Style.space(6)

                  Button {
                    visible: !!root.detailProfile && root.detailProfile.kind === "local"
                    text: root.vpn && root.vpn.busy ? root.t("vpn.busy", "Please wait…") : root.t("vpn.saveYaml", "Save YAML")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    enabled: root.detailsDirty && !root.vpn.busy
                    opacity: enabled ? 1 : 0.55
                    onClicked: root.saveDetailsYaml()
                  }

                  Button {
                    text: root.t("vpn.reloadYaml", "Reload")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    enabled: !root.vpn.busy
                    onClicked: root.reloadProfileSource()
                  }

                  Item { Layout.fillWidth: true; implicitHeight: 1 }
                }
              }
            }

            PanelSeparator {
              foreground: root.foreground
              visible: !!root.detailProfile
                && (root.detailProfile.kind === "manual" || root.detailProfile.kind === "local")
            }

            Column {
              width: parent.width
              spacing: Style.space(6)

              Button {
                width: parent.width
                text: root.t("vpn.deleteProfile", "Delete profile")
                iconText: "󰆴"
                foreground: root.urgent
                accent: root.urgent
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                enabled: !!root.detailProfile && !root.vpn.busy
                opacity: enabled ? 1 : 0.55
                onClicked: root.detailsDeletePrompt = !root.detailsDeletePrompt
              }

              RowLayout {
                visible: root.detailsDeletePrompt
                width: parent.width
                spacing: Style.space(6)

                Text {
                  Layout.fillWidth: true
                  textFormat: Text.PlainText
                  text: root.t("vpn.confirmDeleteProfile", "Delete profile?")
                  color: root.urgent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  wrapMode: Text.Wrap
                  Layout.alignment: Qt.AlignVCenter
                }

                Button {
                  text: root.t("vpn.remove", "Remove")
                  foreground: root.urgent
                  accent: root.urgent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  Layout.alignment: Qt.AlignVCenter
                  onClicked: root.deleteDetailsProfile()
                }

                Button {
                  text: root.t("vpn.keep", "Keep")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  Layout.alignment: Qt.AlignVCenter
                  onClicked: root.detailsDeletePrompt = false
                }
              }
            }
          }
        }

      }
    }
  }

  function reportText() {
    if (!vpn || !vpn.doctorResult) return ""
    var lines = ["Omahomo diagnostics", "profile: " + (vpn.profileName || "none"), "connected: " + (vpn.connected ? "yes" : "no"), "capture: " + Model.captureSummary(vpn.captureLayers, root.t)]
    var checks = Array.isArray(vpn.doctorResult.checks) ? vpn.doctorResult.checks : []
    for (var i = 0; i < checks.length; i++) {
      lines.push((checks[i].ok ? "OK   " : "FAIL ") + String(checks[i].id || "") + " — " + String(checks[i].detail || ""))
    }
    return lines.join("\n")
  }

  // ---------- Local components ----------

  component StatRow: RowLayout {
    id: stat
    property string label: ""
    property string value: ""
    property color valueColor: root.foreground
    property bool copyable: false
    signal copyRequested()

    width: parent ? parent.width : implicitWidth
    spacing: Style.space(8)

    InfoLabel {
      text: stat.label
      Layout.alignment: Qt.AlignBaseline
    }

    Item {
      Layout.fillWidth: true
      implicitHeight: 1
      Layout.alignment: Qt.AlignVCenter
    }

    DetailValue {
      text: stat.value
      color: stat.valueColor
      horizontalAlignment: Text.AlignRight
      Layout.alignment: Qt.AlignBaseline
      Layout.maximumWidth: Math.max(0, stat.width * 0.7)
      elide: Text.ElideRight

      MouseArea {
        id: valueMouse
        anchors.fill: parent
        enabled: stat.copyable
        hoverEnabled: enabled
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: stat.copyRequested()
      }

      PanelToolTip {
        visible: valueMouse.enabled && valueMouse.containsMouse
        text: root.t("vpn.copyExitIp", "Copy exit IP")
        fontFamily: root.fontFamily
      }
    }

    PanelActionButton {
      iconText: root.copied ? "󰄬" : "󰆏"
      tooltipText: root.copied ? root.t("vpn.copied", "Copied") : root.t("vpn.copyExitIp", "Copy exit IP")
      foreground: root.foreground
      fontFamily: root.fontFamily
      fontSize: Style.font.bodySmall
      opacity: stat.copyable ? 1 : 0
      enabled: stat.copyable
      Layout.alignment: Qt.AlignVCenter
      onClicked: stat.copyRequested()
    }
  }

  component InfoLabel: Text {
    textFormat: Text.PlainText
    color: root.dim
    font.family: root.fontFamily
    font.pixelSize: Style.font.caption
    font.bold: true
    font.letterSpacing: 1.0
  }

  component DetailValue: Text {
    textFormat: Text.PlainText
    color: root.foreground
    font.family: root.fontFamily
    font.pixelSize: Style.font.body
    font.bold: true
    elide: Text.ElideRight
  }

  component ModePill: Button {
    id: pill
    required property string captureLayer
    required property int slot

    readonly property bool unavailable: captureLayer === "tun" && root.vpn && !root.vpn.tunReady

    text: Model.captureLabel(pill.captureLayer, root.t)
    height: Style.space(32)
    fontSize: Style.font.bodySmall
    foreground: root.foreground
    fontFamily: root.fontFamily
    horizontalPadding: Style.spacing.controlPaddingX
    verticalPadding: Style.space(5)
    bordered: true
    selected: root.vpn ? root.vpn.layerShown(pill.captureLayer) : pill.captureLayer === "socks"
    enabled: !root.vpn || !root.vpn.busy
    opacity: unavailable ? 0.58 : (enabled ? 1.0 : 0.55)
    hasCursor: root.cursorActive && root.focusSection === 1 && root.modeIndex === pill.slot
    tooltipText: pill.captureLayer === "socks" ? root.t("vpn.modeTooltipSocks", "Local proxy for individual apps")
      : pill.captureLayer === "system" ? root.t("vpn.modeTooltipSystem", "System-wide proxy")
      : (unavailable ? root.t("vpn.setupHintShort", "Set up TUN access first") : root.t("vpn.modeTooltipTun", "Tunnel for all traffic"))
    onClicked: {
      if (!root.vpn) return
      root.modeIndex = pill.slot
      root.cursorActive = true
      root.focusSection = 1
      if (pill.captureLayer === "tun" && !root.vpn.tunReady) {
        root.showCaptureNotice(root.t("vpn.tunNotReady", "TUN access is not configured"))
      } else if (!root.vpn.toggleCapture(pill.captureLayer)) {
        root.showCaptureNotice(root.t("vpn.actionFailed", "Action failed"))
      }
    }
    onHovered: function(on) { if (on) root.setModeCursor(pill.slot) }
  }

  component ServerRow: CursorSurface {
    id: row
    required property var node
    property bool interactive: false
    property bool expanded: false
    property bool chevron: false
    property string labelOverride: ""
    signal activated()
    signal hoveredRow()

    hasCursor: false
    current: node ? !!node.current : false
    foreground: root.foreground
    fill: Style.hoverFillFor(root.foreground, Commons.Color.accent)
    currentFill: Style.selectedFillFor(root.foreground, Commons.Color.accent)
    implicitHeight: Math.max(serverText.implicitHeight, serverDelay.implicitHeight, serverChevron.implicitHeight) + Style.space(12)

    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      enabled: row.interactive
      cursorShape: Qt.PointingHandCursor
      onContainsMouseChanged: if (containsMouse && row.interactive) row.hoveredRow()
      onClicked: if (row.interactive) row.activated()
    }

    Column {
      id: serverText
      anchors.left: parent.left
      anchors.leftMargin: Style.space(10)
      anchors.verticalCenter: parent.verticalCenter
      width: Math.max(0, parent.width - Style.space(20) - serverDelay.width - serverChevron.width - Style.space(16))
      spacing: Style.space(1)

      Text {
        id: serverName
        width: parent.width
        textFormat: Text.PlainText
        text: row.labelOverride !== "" ? row.labelOverride : (row.node ? Model.nodeTitle(row.node, root.t) : "—")
        color: row.current ? root.foreground : root.dim
        font.family: root.fontFamily
        font.pixelSize: Style.font.bodySmall
        font.bold: row.current
        elide: Text.ElideRight
      }

      Text {
        id: serverProtocol
        visible: text !== ""
        width: parent.width
        textFormat: Text.PlainText
        text: row.node ? Model.nodeProtocolLine(row.node) : ""
        color: root.dim
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        elide: Text.ElideRight
      }
    }

    Text {
      id: serverDelay
      textFormat: Text.PlainText
      anchors.right: parent.right
      anchors.rightMargin: row.chevron
        ? Style.space(9) + serverChevron.implicitWidth + Style.space(8)
        : Style.space(9)
      anchors.verticalCenter: parent.verticalCenter
      text: row.node ? Model.formatDelay(row.node.delay, Commons.I18n.formatNumber) : "—"
      color: row.node && row.node.delay > 250 ? root.urgent : (row.node && row.node.delay > 0 ? root.dim : root.dim)
      font.family: root.fontFamily
      font.pixelSize: Style.font.caption
    }

    Text {
      id: serverChevron
      textFormat: Text.PlainText
      anchors.right: parent.right
      anchors.rightMargin: Style.space(9)
      anchors.verticalCenter: parent.verticalCenter
      text: row.expanded ? "󰅃" : "󰅀"
      visible: row.chevron
      width: row.chevron ? implicitWidth : 0
      color: root.dim
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
    }
  }
}

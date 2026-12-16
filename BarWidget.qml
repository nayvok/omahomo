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
  component BoundedOutput: SplitParser {
    id: parser
    property string text: ""
    property int limit: 4 * 1024 * 1024 + 65536
    property var process: null
    splitMarker: ""
    onRead: function(chunk) {
      if (parser.text.length + chunk.length > parser.limit) {
        parser.text = ""
        if (parser.process) parser.process.signal(9)
        return
      }
      parser.text += chunk
    }
  }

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
    function onRoutingStateChanged() {
      if (root.page !== 6 || root.routingDetailId === "") return
      if (!vpnService.hasRoutingId(root.routingDetailId)) root.closeRoutingDetails()
    }
    function onDnsStateChanged() {
      if (!root.dnsApplying) {
        if (!root.dnsDirty) root.dnsSyncDraft(false)
        return
      }
      root.dnsApplying = false
      root.dnsDirty = false
      root.dnsNoticeText = root.t("vpn.dnsApplied", "DNS settings applied")
      root.dnsSyncDraft(true)
    }
    function onLastErrorChanged() {
      if (!root.dnsApplying) return
      root.dnsApplying = false
      root.dnsError = root.vpn ? root.vpn.localizedError(root.vpn.lastError) : root.t("vpn.actionFailed", "Action failed")
    }
    function onDoctorResultChanged() {
      if (!root.doctorScrollPending || !root.vpn || !root.vpn.doctorResult) return
      root.doctorScrollPending = false
      Qt.callLater(function() { root.scrollToDiagnostics() })
    }
    function onBusyChanged() {
      if (vpnService.busy || !root.dnsApplying) return
      root.dnsApplying = false
      root.dnsDirty = false
      if (root.dnsError === "") {
        root.dnsNoticeText = root.t("vpn.dnsApplied", "DNS settings applied")
        root.dnsSyncDraft(true)
      }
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
  // 4 = advanced settings, 5 = routing, 6 = routing profile details,
  // 7 = routing profile editor, 8 = DNS.
  // The main page uses its own focusSection model; every other page uses one
  // flat list of stable cursor keys.
  property int page: 0
  property bool cursorActive: false
  property string pageCursorKey: ""
  // 0 header, 1 modes, 2 server row, 3 server list, 4 banner actions
  property int focusSection: 0
  property int headerIndex: 0
  property int modeIndex: 0
  property int nodeCursor: 0
  property int actionIndex: 0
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
  property string dnsModeDraft: "auto"
  property string dnsRemoteDraft: ""
  property string dnsDirectDraft: ""
  property bool dnsIpv6Draft: false
  property bool dnsDirty: false
  property bool dnsApplying: false
  property string dnsError: ""
  property string dnsNoticeText: ""
  property string dnsTestDomain: "example.com"
  property bool profilePending: false
  property string profileNotice: ""
  property string routingNotice: ""
  property string routingDetailId: ""
  property string routingDetailPendingId: ""
  property bool routingDetailDeletePrompt: false
  property bool routingRenameOpen: false
  property string routingRenameDraft: ""
  property string routingRenameError: ""
  property bool routingDetailRulesOpen: false
  property bool routingDetailProvidersOpen: false
  property bool routingDetailGroupsOpen: false
  property bool routingDetailConfigOpen: false
  property string routingRuleFilter: "all"
  property int routingRuleLimit: 200
  property string routingAutoIntervalDraft: "24"
  property string routingAutoNotice: ""
  property bool routingProviderOpen: false
  property string routingProviderName: ""
  property string routingProviderUrl: ""
  property string routingProviderBehavior: "domain"
  property string routingProviderFormat: "mrs"
  property string routingProviderInterval: "24"
  property string routingProviderTarget: "DIRECT"
  property string routingProviderError: ""
  property string routingProviderNotice: ""
  property string routingCheckNotice: ""
  property string routingCheckError: ""
  property bool routingCheckRunning: false
  property int routingEditReturnPage: 5
  property string routingEditId: ""
  property string routingEditName: ""
  property string routingEditYaml: ""
  property string routingEditSource: ""
  property bool routingEditPending: false
  property string routingEditError: ""
  property bool routingQuickOpen: false
  property string routingQuickDraft: ""
  property string routingQuickError: ""
  property string routingQuickNotice: ""
  property real routingDetailScrollY: 0
  property string routingDetailCursorKey: ""
  property bool routingDetailRestore: false
  property string captureNotice: ""
  property string hoveredProfile: ""
  property string hoveredRoute: ""
  property bool copied: false
  property bool doctorScrollPending: false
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
  readonly property bool exitIpFailed: vpn ? vpn.exitIpFailed === true : false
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
    var homepage = String(detailProfile.homepage)
    if (!/^https?:\/\//i.test(homepage)) return
    Qt.openUrlExternally(homepage)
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
    // PanelHero is a host-owned component; its internal Text may use
    // AutoText, so a provider-supplied profile name must not carry markup.
    if (vpn.profile) return Model.plainText(root.profileDisplayName(vpn.profile), 120)
    return "Omahomo"
  }
  readonly property string heroMeta: {
    if (!vpn || !vpn.statusReady) return t("vpn.checking", "Checking…")
    if (!vpn.installed) return t("vpn.coreMissing", "mihomo not installed")
    if (vpn.lastError !== "") return t("vpn.error", "VPN error")
    if (vpn.busy) {
      if (vpn.actionName === "connect" || vpn.actionName === "autoconnect") return t("vpn.connecting", "Connecting…")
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
  readonly property bool tunRequested: !!vpn
    && ((vpn.captureLayers && vpn.captureLayers.tun === true) || vpn.tunSetupPrompt === true)
  readonly property bool showTunSetup: !!vpn && vpn.statusReady && vpn.installed && vpn.hasProfiles
    && !vpn.tunReady && (root.tunRequested || vpn.tunOutdated)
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

  // The main page's banners are actions too: an error can offer "Set up
  // TUN" or "Install mihomo", and the core-missing / no-profile / TUN setup
  // prompts each carry one button. Keep them in one stable list so the arrow
  // keys reach them after the server row.
  function mainActionKeys() {
    var keys = []
    if (root.showError) {
      if (root.vpn && root.vpn.errorAction !== "") keys.push("main-error-action")
      keys.push("main-error-dismiss")
    }
    if (root.showCoreMissing) keys.push("main-install")
    if (root.showNoProfiles) keys.push("main-add")
    if (root.showTunSetup) keys.push("main-setup")
    return keys
  }

  function mainActionIndex(key) {
    return root.mainActionKeys().indexOf(key)
  }

  function activateMainAction() {
    var keys = root.mainActionKeys()
    if (keys.length === 0) return
    var key = keys[Math.max(0, Math.min(keys.length - 1, root.actionIndex))]
    if (key === "main-error-action") {
      root.runErrorAction()
    } else if (key === "main-error-dismiss") {
      if (root.vpn) root.vpn.dismissError()
    } else if (key === "main-install") {
      if (root.vpn && !root.vpn.installingCore) root.vpn.installCore()
    } else if (key === "main-add") {
      root.openAddPage(true)
    } else if (key === "main-setup") {
      if (root.vpn && !root.vpn.setupLaunching && !root.vpn.busy) {
        if (!root.vpn.tunCoreReady) root.vpn.installCore()
        else root.vpn.openSetup()
      }
    }
  }

  function activateCursor() {
    if (page !== 0) {
      root.activatePageCursor()
      return
    }
    if (!vpn) return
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
    } else if (focusSection === 4) {
      root.activateMainAction()
    } else if (focusSection === 1) {
      var layer = modes[modeIndex]
      if (layer === "tun" && !vpn.tunReady) {
        vpn.requestTunSetup()
        root.showCaptureNotice(t("vpn.tunNotReady", "TUN access is not configured"))
      } else if (!vpn.toggleCapture(layer)) {
        root.showCaptureNotice(t("vpn.actionFailed", "Action failed"))
      }
    } else if (focusSection === 2) {
      openServerList()
    } else if (focusSection === 3) {
      var node = serverModel[nodeCursor]
      if (node) vpn.selectNode(node.name)
    }
  }

  function moveCursor(dx, dy) {
    if (page !== 0) {
      root.movePageCursor(dx, dy)
      return
    }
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
        else if (root.mainActionKeys().length > 0) {
          focusSection = 4
          actionIndex = 0
        }
      } else if (focusSection === 2) {
        if (dy < 0) focusSection = 1
        else if (serverListOpen) openServerList()
        else if (root.mainActionKeys().length > 0) {
          focusSection = 4
          actionIndex = 0
        }
      } else if (focusSection === 4) {
        if (dy < 0) focusSection = showServers ? 2 : 1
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
      } else if (focusSection === 4) {
        var actions = root.mainActionKeys()
        if (actions.length > 0) {
          actionIndex = Math.max(0, Math.min(actions.length - 1, actionIndex + dx))
        }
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
    } else if (page === 4 || page === 5 || page === 8) {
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

  // ---------- Keyboard cursor on the settings pages ----------
  // Each key is stable across rebuilds, so a profile refresh or a routing
  // detail arriving late cannot move the cursor to another row.
  function pageCursorTargets() {
    var keys = []
    if (page === 1) {
      keys.push("settings-back")
      if (root.vpn && root.vpn.lastError !== "") {
        if (root.vpn.errorAction !== "") keys.push("settings-error-action")
        keys.push("settings-dismiss")
      }
      var profiles = root.vpn && Array.isArray(root.vpn.profiles) ? root.vpn.profiles : []
      if (profiles.length > 0) keys.push("settings-refresh")
      for (var i = 0; i < profiles.length; i++) {
        keys.push("settings-profile:" + String(profiles[i].id || ""))
      }
      keys.push("settings-add")
      if (profiles.length > 0) keys.push("settings-routing")
      keys.push("settings-dns")
      keys.push("settings-auto")
      keys.push("settings-advanced")
    } else if (page === 2) {
      keys.push("details-back")
      var detailsLocalError = root.detailsNotice !== "" || root.detailsSourceError !== ""
      var detailsGlobalError = !detailsLocalError && !!root.vpn && root.vpn.lastError !== ""
      if (detailsGlobalError && root.vpn.errorAction !== "") keys.push("details-error-action")
      if (detailsLocalError || detailsGlobalError) keys.push("details-dismiss")
      keys.push("details-name")
      keys.push("details-name-apply")
      var detail = root.detailProfile
      if (detail && detail.kind === "subscription") {
        keys.push("details-auto")
        if (detail.auto_update === true) {
          keys.push("details-interval")
          keys.push("details-interval-apply")
        }
        keys.push("details-refresh")
        if (String(detail.homepage || "") !== "") keys.push("details-home")
      }
      if (detail && detail.kind === "local") {
        keys.push("details-yaml-toggle")
        if (root.detailsYamlOpen) {
          keys.push("details-yaml")
          keys.push("details-yaml-save")
          keys.push("details-yaml-reload")
        }
      }
      if (detail) keys.push("details-delete")
      if (root.detailsDeletePrompt) {
        keys.push("details-delete-remove")
        keys.push("details-delete-keep")
      }
    } else if (page === 3) {
      keys.push("add-back")
      if (root.vpn && root.vpn.lastError !== "") keys.push("add-dismiss")
      keys.push("add-input")
      keys.push("add-submit")
    } else if (page === 4) {
      keys.push("advanced-back")
      keys.push("advanced-port")
      keys.push("advanced-port-apply")
      keys.push("advanced-tun:gvisor")
      keys.push("advanced-tun:mixed")
      keys.push("advanced-tun:system")
      keys.push("advanced-mtu")
      keys.push("advanced-mtu-apply")
      keys.push("advanced-strict")
      keys.push("advanced-ipv6")
      keys.push("advanced-doctor")
      if (root.vpn && root.vpn.doctorResult) keys.push("advanced-copy")
    } else if (page === 5) {
      keys.push("routing-back")
      if (root.vpn && root.vpn.lastError !== "") {
        if (root.vpn.errorAction !== "") keys.push("routing-error-action")
        keys.push("routing-error-dismiss")
      }
      var options = root.routingOptions()
      for (var j = 0; j < options.length; j++) {
        keys.push("routing-profile:" + String(options[j].id || ""))
      }
      keys.push("routing-link")
      keys.push("routing-add")
      keys.push("routing-create")
    } else if (page === 6) {
      keys.push("routing-detail-back")
      if (!root.routingDetailLoading()) {
        if (root.routingDetailUrl() !== "") {
          keys.push("routing-detail-auto")
          if (root.routingDetailAutoUpdate()) {
            keys.push("routing-detail-auto-interval")
            keys.push("routing-detail-auto-apply")
          }
        }
        keys.push("routing-detail-section:rules")
        if (root.routingDetailRulesOpen) {
          keys.push("routing-rule-filter:all")
          keys.push("routing-rule-filter:direct")
          keys.push("routing-rule-filter:proxy")
          keys.push("routing-rule-filter:block")
          keys.push("routing-rule-filter:groups")
          if (root.routingDetailRuleTotal() > root.routingDetailRuleRows().length) {
            keys.push("routing-detail-rules-more")
          }
        }
        if (root.routingDetailProviders().length > 0) {
          keys.push("routing-detail-section:providers")
          if (root.routingDetailProvidersOpen) keys.push("routing-detail-providers-refresh")
        }
        if (root.routingDetailGroups().length > 0) keys.push("routing-detail-section:groups")
        if (root.routingDetailConfigBlocks().length > 0) keys.push("routing-detail-section:config")
      }
      if (root.routingRenameOpen) {
        keys.push("routing-detail-rename-field")
        keys.push("routing-detail-rename-save")
        keys.push("routing-detail-rename-cancel")
      } else if (root.routingDetailDeletePrompt) {
        keys.push("routing-detail-remove")
        keys.push("routing-detail-keep")
      } else if (!root.routingDetailLoading()) {
        if (root.routingDetailEditable()) keys.push("routing-detail-edit")
        if (!root.routingDetailBuiltin() && root.routingDetailCurrent() !== null) {
          keys.push("routing-detail-rename")
        }
        if (root.routingDetailBuiltin() && root.routingDetailCustomized()) {
          keys.push("routing-detail-reset")
        }
        if (root.routingDetailUrl() !== "") keys.push("routing-detail-refresh")
        if (!root.routingDetailBuiltin() && root.routingDetailError() === "") {
          keys.push("routing-detail-delete")
        }
      }
    } else if (page === 7) {
      keys.push("editor-cancel")
      keys.push("editor-save")
      keys.push("editor-name")
      if (root.routingEditId === "") {
        keys.push("editor-template:global")
        keys.push("editor-template:rule-sets")
        keys.push("editor-template:empty")
      }
      keys.push("editor-quick-toggle")
      keys.push("editor-format")
      keys.push("editor-provider-toggle")
      keys.push("editor-check")
      if (root.routingProviderOpen) {
        keys.push("editor-provider-name")
        keys.push("editor-provider-url")
        keys.push("editor-provider-behavior:domain")
        keys.push("editor-provider-behavior:ipcidr")
        keys.push("editor-provider-behavior:classical")
        keys.push("editor-provider-format:mrs")
        keys.push("editor-provider-format:yaml")
        keys.push("editor-provider-format:text")
        keys.push("editor-provider-interval")
        keys.push("editor-provider-target")
        keys.push("editor-provider-add")
        keys.push("editor-provider-cancel")
      }
      if (root.routingQuickOpen) {
        keys.push("editor-quick")
        keys.push("editor-quick-direct")
        keys.push("editor-quick-proxy")
        keys.push("editor-quick-block")
      }
      keys.push("editor-yaml")
    } else if (page === 8) {
      keys.push("dns-back")
      keys.push("dns-source:auto")
      keys.push("dns-source:managed")
      keys.push("dns-source:system")
      if (root.dnsFormVisible()) {
        keys.push("dns-remote")
        var remotePresets = Model.dnsPresets("remote", root.t)
        for (var di = 0; di < remotePresets.length; di++) {
          keys.push("dns-remote-preset:" + remotePresets[di].key)
        }
        keys.push("dns-direct")
        var directPresets = Model.dnsPresets("direct", root.t)
        for (var dj = 0; dj < directPresets.length; dj++) {
          keys.push("dns-direct-preset:" + directPresets[dj].key)
        }
        keys.push("dns-ipv6")
      }
      keys.push("dns-apply")
      keys.push("dns-reset")
      if (root.vpn && root.vpn.connected && !root.dnsSystemVisible()) {
        keys.push("dns-test-domain")
        keys.push("dns-test")
        keys.push("dns-flush")
      }
    }
    return keys
  }

  function initialPageCursorKey() {
    var keys = root.pageCursorTargets()
    // Settings opens on the current profile, not on the refresh icon in the
    // section header; the icon is one step up on the cursor path.
    if (page === 1) {
      for (var p = 0; p < keys.length; p++) {
        if (keys[p].indexOf("settings-profile:") === 0) return keys[p]
      }
    }
    for (var i = 0; i < keys.length; i++) {
      if (keys[i].indexOf("-back") < 0 && keys[i] !== "editor-cancel") return keys[i]
    }
    return keys.length > 0 ? keys[0] : ""
  }

  function currentPageFlick() {
    var content = contentItem()
    if (!content) return null
    if (page === 1) return content.settingsFlick
    if (page === 2) return content.detailsFlick
    if (page === 3) return content.addFlick
    if (page === 4) return content.advancedFlick
    if (page === 5) return content.routingFlick
    if (page === 6) return content.routingDetailsFlick
    if (page === 7) return content.routingEditorFlick
    if (page === 8) return content.dnsFlick
    return content.mainFlick
  }

  function ensurePageCursorVisible(item) {
    if (!item) return
    var flick = root.currentPageFlick()
    if (!flick || flick.height <= 0 || flick.contentHeight <= flick.height) return
    var point = item.mapToItem(flick.contentItem, 0, 0)
    var margin = Style.space(12)
    var top = point.y
    var bottom = top + item.height
    var maxY = Math.max(0, flick.contentHeight - flick.height)
    if (top < flick.contentY + margin) {
      flick.contentY = Math.max(0, top - margin)
    } else if (bottom > flick.contentY + flick.height - margin) {
      flick.contentY = Math.min(maxY, bottom + margin - flick.height)
    }
  }

  function setPageCursorKey(key) {
    if (page === 0 || key === "") return
    pageCursorKey = String(key)
    cursorActive = true
  }

  function focusPageField(key, field) {
    if (!field) return
    pageCursorKey = String(key)
    cursorActive = false
    field.forceActiveFocus()
  }

  function leavePageField(key, item) {
    pageCursorKey = String(key)
    cursorActive = true
    root.focusContent()
    if (item) Qt.callLater(function() { root.ensurePageCursorVisible(item) })
  }

  function movePageCursor(dx, dy) {
    var keys = root.pageCursorTargets()
    if (keys.length === 0) return
    if (!cursorActive || pageCursorKey === "") {
      cursorActive = true
      pageCursorKey = root.initialPageCursorKey()
      return
    }
    if (dx !== 0) {
      root.movePageHorizontal(dx)
      return
    }
    var index = keys.indexOf(pageCursorKey)
    if (index < 0) index = 0
    if (dy > 0) index = Math.min(keys.length - 1, index + 1)
    else if (dy < 0) index = Math.max(0, index - 1)
    pageCursorKey = keys[index]
  }

  function movePageHorizontal(dx) {
    var key = pageCursorKey
    var prefix = ""
    var values = []
    if (key.indexOf("advanced-tun:") === 0) {
      prefix = "advanced-tun:"
      values = ["gvisor", "mixed", "system"]
    } else if (key.indexOf("dns-source:") === 0) {
      prefix = "dns-source:"
      values = ["auto", "managed", "system"]
    } else if (key.indexOf("dns-remote-preset:") === 0) {
      prefix = "dns-remote-preset:"
      var remotePresets = Model.dnsPresets("remote", root.t)
      for (var ri = 0; ri < remotePresets.length; ri++) values.push(remotePresets[ri].key)
    } else if (key.indexOf("dns-direct-preset:") === 0) {
      prefix = "dns-direct-preset:"
      var directPresets = Model.dnsPresets("direct", root.t)
      for (var di = 0; di < directPresets.length; di++) values.push(directPresets[di].key)
    } else if (key.indexOf("routing-profile:") === 0) {
      if (dx > 0) root.openRoutingDetails(key.slice("routing-profile:".length))
      return
    }
    if (prefix === "") return
    var index = values.indexOf(key.slice(prefix.length))
    if (index < 0) return
    index = Math.max(0, Math.min(values.length - 1, index + dx))
    pageCursorKey = prefix + values[index]
  }

  function activatePageCursor() {
    if (!cursorActive || pageCursorKey === "") {
      cursorActive = true
      pageCursorKey = root.initialPageCursorKey()
      return
    }
    var key = pageCursorKey
    var content = contentItem()
    if (key === "settings-back") {
      page = 0
    } else if (key === "settings-error-action") {
      root.runErrorAction()
    } else if (key === "settings-dismiss") {
      if (root.vpn) root.vpn.dismissError()
    } else if (key === "settings-refresh") {
      if (root.vpn && !root.vpn.busy) {
        root.profileNotice = ""
        root.vpn.refreshAllProfiles()
      }
    } else if (key.indexOf("settings-profile:") === 0) {
      var profileId = key.slice("settings-profile:".length)
      var profile = root.profileById(profileId)
      if (!profile || !root.vpn) return
      if (root.vpn.busy) {
        root.showProfileNotice(root.t("vpn.busy", "Please wait…"))
        return
      }
      if (String(root.vpn.profileId || "") === profileId) root.openProfileDetails(profileId)
      else root.vpn.setActiveProfile(profileId)
    } else if (key === "settings-add") {
      root.openAddPage(false)
    } else if (key === "settings-routing") {
      page = 5
    } else if (key === "settings-auto") {
      if (root.vpn && !root.vpn.busy) {
        root.vpn.setSetting("connect_on_login", !(root.vpn.settingsState.connect_on_login === true))
      }
    } else if (key === "settings-advanced") {
      page = 4
    } else if (key === "settings-dns") {
      root.openDnsPage()
    } else if (key === "add-back") {
      page = root.addFromMain ? 0 : 1
      root.addFromMain = false
      root.focusContent()
    } else if (key === "add-dismiss") {
      if (root.vpn) root.vpn.dismissError()
    } else if (key === "add-input") {
      root.focusPageField("add-input", content ? content.addInput : null)
    } else if (key === "add-submit") {
      root.submitAdd()
    } else if (key === "dns-back") {
      page = 1
      root.focusContent()
    } else if (key.indexOf("dns-source:") === 0) {
      root.dnsSetMode(key.slice("dns-source:".length))
    } else if (key.indexOf("dns-remote-preset:") === 0) {
      root.dnsSetPreset("remote", key.slice("dns-remote-preset:".length))
    } else if (key.indexOf("dns-direct-preset:") === 0) {
      root.dnsSetPreset("direct", key.slice("dns-direct-preset:".length))
    } else if (key === "dns-remote") {
      root.focusPageField(key, content ? content.dnsRemoteField : null)
    } else if (key === "dns-direct") {
      root.focusPageField(key, content ? content.dnsDirectField : null)
    } else if (key === "dns-ipv6") {
      root.dnsIpv6Draft = !root.dnsIpv6Draft
      root.dnsMarkDirty()
    } else if (key === "dns-apply") {
      root.dnsApply()
    } else if (key === "dns-reset") {
      root.dnsReset()
    } else if (key === "dns-test-domain") {
      root.focusPageField(key, content ? content.dnsTestField : null)
    } else if (key === "dns-test") {
      root.dnsTest()
    } else if (key === "dns-flush") {
      root.dnsFlush()
    } else if (key === "details-back") {
      page = 1
      root.detailsProfileId = ""
      root.resetDetailsSource()
      root.focusContent()
    } else if (key === "details-error-action") {
      root.runErrorAction()
    } else if (key === "details-dismiss") {
      if (root.detailsNotice !== "" || root.detailsSourceError !== "") {
        root.detailsNotice = ""
        root.detailsSourceError = ""
      } else if (root.vpn) {
        root.vpn.dismissError()
      }
    } else if (key === "details-name") {
      root.focusPageField(key, content ? content.detailsNameField : null)
    } else if (key === "details-name-apply") {
      root.saveDetailsName()
    } else if (key === "details-auto") {
      root.setDetailsAutoUpdate(!(root.detailProfile && root.detailProfile.auto_update === true))
    } else if (key === "details-interval") {
      root.focusPageField(key, content ? content.detailsIntervalField : null)
    } else if (key === "details-interval-apply") {
      root.applyDetailsInterval()
    } else if (key === "details-refresh") {
      if (root.vpn) root.vpn.refreshProfile(root.detailsProfileId)
    } else if (key === "details-home") {
      root.openHomepage()
    } else if (key === "details-yaml-toggle") {
      root.detailsYamlOpen = !root.detailsYamlOpen
    } else if (key === "details-yaml") {
      root.focusPageField(key, content ? content.detailsYamlField : null)
    } else if (key === "details-yaml-save") {
      root.saveDetailsYaml()
    } else if (key === "details-yaml-reload") {
      root.reloadProfileSource()
    } else if (key === "details-delete") {
      root.detailsDeletePrompt = !root.detailsDeletePrompt
    } else if (key === "details-delete-remove") {
      root.deleteDetailsProfile()
    } else if (key === "details-delete-keep") {
      root.detailsDeletePrompt = false
    } else if (key === "advanced-back") {
      page = 1
    } else if (key === "advanced-port") {
      root.focusPageField(key, content ? content.portField : null)
    } else if (key === "advanced-port-apply") {
      root.applyPort()
    } else if (key.indexOf("advanced-tun:") === 0) {
      root.setTunStack(key.slice("advanced-tun:".length))
    } else if (key === "advanced-mtu") {
      root.focusPageField(key, content ? content.tunMtuField : null)
    } else if (key === "advanced-mtu-apply") {
      root.applyTunMtu()
    } else if (key === "advanced-strict") {
      if (root.vpn && !root.vpn.busy) {
        root.vpn.setSetting("tun_strict_route", root.vpn.settingsState.tun_strict_route === false)
      }
    } else if (key === "advanced-ipv6") {
      if (root.vpn && !root.vpn.busy) root.vpn.setSetting("ipv6", root.vpn.settingsState.ipv6 === false)
    } else if (key === "advanced-doctor") {
      if (root.vpn && !root.vpn.busy) root.vpn.runDoctor()
    } else if (key === "advanced-copy") {
      if (root.vpn) root.vpn.copyText(root.reportText())
    } else if (key === "routing-back") {
      page = 1
    } else if (key === "routing-error-action") {
      root.runErrorAction()
    } else if (key === "routing-error-dismiss") {
      if (root.vpn) root.vpn.dismissError()
    } else if (key.indexOf("routing-profile:") === 0) {
      root.applyRouting(key.slice("routing-profile:".length))
    } else if (key === "routing-link") {
      root.focusPageField(key, content ? content.routingField : null)
    } else if (key === "routing-add") {
      root.addRoutingDraft()
    } else if (key === "routing-create") {
      root.openRoutingEditor("")
    } else if (key === "routing-detail-back") {
      root.closeRoutingDetails()
    } else if (key === "routing-detail-auto") {
      root.setRoutingAuto(!root.routingDetailAutoUpdate())
    } else if (key === "routing-detail-auto-interval") {
      root.focusPageField(key, content ? content.routingAutoIntervalField : null)
    } else if (key === "routing-detail-auto-apply") {
      root.applyRoutingInterval()
    } else if (key.indexOf("routing-rule-filter:") === 0) {
      root.setRoutingRuleFilter(key.slice("routing-rule-filter:".length))
    } else if (key === "routing-detail-rules-more") {
      root.showMoreRoutingRules()
    } else if (key.indexOf("routing-detail-section:") === 0) {
      root.toggleRoutingDetailSection(key.slice("routing-detail-section:".length))
    } else if (key === "routing-detail-providers-refresh") {
      if (root.vpn) root.vpn.refreshRoutingProviders(root.routingDetailId)
    } else if (key === "routing-detail-edit") {
      root.openRoutingEditor(root.routingDetailId)
    } else if (key === "routing-detail-rename") {
      root.openRoutingRename()
    } else if (key === "routing-detail-rename-field") {
      root.focusPageField(key, content ? content.routingRenameField : null)
    } else if (key === "routing-detail-rename-save") {
      root.saveRoutingRename()
    } else if (key === "routing-detail-rename-cancel") {
      root.closeRoutingRename()
    } else if (key === "routing-detail-reset") {
      if (root.vpn) root.vpn.resetRouting(root.routingDetailId)
    } else if (key === "routing-detail-refresh") {
      if (root.vpn) root.vpn.refreshRouting(root.routingDetailId)
    } else if (key === "routing-detail-delete") {
      root.routingDetailDeletePrompt = true
      root.pageCursorKey = "routing-detail-remove"
    } else if (key === "routing-detail-remove") {
      root.deleteRoutingDetail()
    } else if (key === "routing-detail-keep") {
      root.routingDetailDeletePrompt = false
      root.pageCursorKey = "routing-detail-delete"
    } else if (key === "editor-cancel") {
      root.closeRoutingEditor()
    } else if (key === "editor-save") {
      root.saveRoutingEditor()
    } else if (key === "editor-name") {
      root.focusPageField(key, content ? content.routingEditNameField : null)
    } else if (key.indexOf("editor-template:") === 0) {
      root.applyRoutingTemplate(key.slice("editor-template:".length))
    } else if (key === "editor-quick-toggle") {
      root.toggleRoutingQuick()
    } else if (key === "editor-format") {
      root.formatRoutingYaml()
    } else if (key === "editor-provider-toggle") {
      if (root.routingProviderOpen) root.closeRoutingProviderForm()
      else root.openRoutingProviderForm()
    } else if (key === "editor-check") {
      root.checkRoutingDraft()
    } else if (key === "editor-provider-name") {
      root.focusPageField(key, content ? content.routingProviderNameField : null)
    } else if (key === "editor-provider-url") {
      root.focusPageField(key, content ? content.routingProviderUrlField : null)
    } else if (key.indexOf("editor-provider-behavior:") === 0) {
      root.routingProviderBehavior = key.slice("editor-provider-behavior:".length)
    } else if (key.indexOf("editor-provider-format:") === 0) {
      root.routingProviderFormat = key.slice("editor-provider-format:".length)
    } else if (key === "editor-provider-interval") {
      root.focusPageField(key, content ? content.routingProviderIntervalField : null)
    } else if (key === "editor-provider-target") {
      root.focusPageField(key, content ? content.routingProviderTargetField : null)
    } else if (key === "editor-provider-add") {
      root.addRoutingProvider()
    } else if (key === "editor-provider-cancel") {
      root.closeRoutingProviderForm()
    } else if (key === "editor-quick") {
      root.focusPageField(key, content ? content.routingQuickField : null)
    } else if (key === "editor-quick-direct") {
      root.addRoutingQuick("DIRECT")
    } else if (key === "editor-quick-proxy") {
      root.addRoutingQuick("PROXY")
    } else if (key === "editor-quick-block") {
      root.addRoutingQuick("REJECT")
    } else if (key === "editor-yaml") {
      root.focusPageField(key, content ? content.routingEditYamlField : null)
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

  function dnsStateValue() {
    return root.vpn && root.vpn.dnsState && typeof root.vpn.dnsState === "object"
      ? root.vpn.dnsState
      : ({})
  }

  function dnsSyncDraft(force) {
    if (!force && root.dnsDirty) return
    var value = root.dnsStateValue()
    var mode = String(value.mode || "auto")
    root.dnsModeDraft = mode === "managed" || mode === "system" ? mode : "auto"
    root.dnsRemoteDraft = Model.dnsServersText(value.remote)
    root.dnsDirectDraft = Model.dnsServersText(value.direct)
    root.dnsIpv6Draft = value.ipv6 === true
    root.dnsDirty = false
    root.dnsError = ""
  }

  function dnsMarkDirty() {
    root.dnsDirty = true
    root.dnsError = ""
    root.dnsNoticeText = ""
    if (root.vpn) {
      root.vpn.dnsNotice = ""
      root.vpn.dnsTestResult = null
    }
  }

  function dnsEffective() {
    var mode = String(root.dnsModeDraft || "auto")
    if (mode === "auto") {
      return root.dnsStateValue().profile_has_dns === true ? "profile" : "managed"
    }
    return mode
  }

  function dnsFormVisible() {
    return root.dnsEffective() === "managed"
  }

  function dnsProfileVisible() {
    return root.dnsEffective() === "profile"
  }

  function dnsSystemVisible() {
    return root.dnsEffective() === "system"
  }

  function dnsListText(value) {
    var text = Model.dnsServersText(value)
    return text === "" ? "—" : text
  }

  function dnsDraftSummary() {
    return Model.dnsSummary({ effective: root.dnsEffective() }, root.t)
  }

  function dnsSetMode(mode) {
    var value = String(mode || "auto")
    if (value !== "auto" && value !== "managed" && value !== "system") return
    if (root.dnsModeDraft === value) return
    root.dnsModeDraft = value
    root.dnsMarkDirty()
  }

  function dnsSetPreset(kind, key) {
    var servers = Model.dnsPresetServers(kind, key)
    if (!servers || servers.length === 0) return
    if (kind === "remote") root.dnsRemoteDraft = Model.dnsServersText(servers)
    else if (kind === "direct") root.dnsDirectDraft = Model.dnsServersText(servers)
    root.dnsMarkDirty()
  }

  function dnsPayload() {
    return {
      mode: root.dnsModeDraft,
      remote: Model.dnsSplitServers(root.dnsRemoteDraft),
      direct: Model.dnsSplitServers(root.dnsDirectDraft),
      ipv6: root.dnsIpv6Draft
    }
  }

  function dnsApply() {
    if (!root.vpn || root.vpn.busy || !root.dnsDirty) return
    if (root.dnsEffective() === "managed"
        && (Model.dnsSplitServers(root.dnsRemoteDraft).length === 0
          || Model.dnsSplitServers(root.dnsDirectDraft).length === 0)) {
      root.dnsError = root.t("vpn.dnsServersRequired", "Add at least one DNS server for both VPN and direct traffic.")
      return
    }
    root.dnsError = ""
    root.dnsNoticeText = ""
    root.vpn.dnsNotice = ""
    root.vpn.dnsTestResult = null
    root.dnsApplying = true
    if (!root.vpn.setDns(root.dnsPayload())) {
      root.dnsApplying = false
      root.dnsError = root.t("vpn.busy", "Please wait…")
    }
  }

  function dnsReset() {
    if (!root.vpn || root.vpn.busy) return
    root.dnsError = ""
    root.dnsNoticeText = ""
    root.vpn.dnsNotice = ""
    root.vpn.dnsTestResult = null
    root.dnsApplying = true
    if (!root.vpn.resetDns()) {
      root.dnsApplying = false
      root.dnsError = root.t("vpn.busy", "Please wait…")
    }
  }

  function dnsTest() {
    if (!root.vpn || root.vpn.busy || root.dnsDirty || root.dnsApplying
        || root.dnsSystemVisible()) return
    root.dnsError = ""
    root.vpn.dnsNotice = ""
    root.vpn.testDns(root.dnsTestDomain)
  }

  function dnsFlush() {
    if (!root.vpn || root.vpn.busy || root.dnsDirty || root.dnsApplying
        || root.dnsSystemVisible()) return
    root.dnsError = ""
    root.vpn.flushDns()
  }

  function dnsSourceDescription() {
    var mode = root.dnsModeDraft
    if (mode === "managed") return root.t("vpn.dnsManagedHint", "Use the settings below even if the profile has its own DNS.")
    if (mode === "system") return root.t("vpn.dnsSystemHint", "Use the operating system resolver. TUN continues to capture traffic, but DNS is no longer hijacked.")
    return root.t("vpn.dnsAutoHint",
      "Use the profile DNS when Profile rules are active and it is usable; otherwise the settings below.")
  }

  function openDnsPage() {
    if (root.vpn) {
      root.vpn.dnsNotice = ""
      root.vpn.dnsTestResult = null
    }
    root.dnsSyncDraft(true)
    root.dnsNoticeText = ""
    root.page = 8
    root.focusContent()
  }

  readonly property var routingDetail: vpn ? vpn.routingDetail : null
  readonly property var routingDetailProfile: root.routingProfileById(root.routingDetailId)
  readonly property var dnsData: vpn && vpn.dnsState ? vpn.dnsState : ({})
  readonly property var dnsProfileData: root.dnsData.profile
    ? root.dnsData.profile
    : ({})
  readonly property var dnsTestData: vpn ? vpn.dnsTestResult : null

  function routingProfileById(id) {
    var items = vpn && Array.isArray(vpn.routingProfiles) ? vpn.routingProfiles : []
    var wanted = String(id || "")
    for (var i = 0; i < items.length; i++) {
      if (String(items[i].id || "") === wanted) return items[i]
    }
    return null
  }

  function routingBuiltinCustomName(id) {
    var state = vpn ? vpn.routingState : null
    var names = state && state.builtin_names && typeof state.builtin_names === "object"
      ? state.builtin_names : null
    if (!names) return ""
    return String(names[String(id || "")] || "")
  }

  function routingSummary() {
    if (!vpn) return ""
    if (vpn.routingSource === "provider") return root.t("vpn.routingProvider", "Profile rules")
    if (vpn.routingId === "builtin:lan") {
      return root.routingBuiltinCustomName("builtin:lan") || root.t("vpn.routingLan", "Bypass LAN")
    }
    if (vpn.routingId !== "builtin:global") {
      var items = Array.isArray(vpn.routingProfiles) ? vpn.routingProfiles : []
      for (var i = 0; i < items.length; i++) {
        if (String(items[i].id || "") === String(vpn.routingId)) return String(items[i].name || "")
      }
    }
    return root.routingBuiltinCustomName("builtin:global") || root.t("vpn.routingGlobal", "Global")
  }

  function openRoutingDetails(id) {
    if (!vpn || String(id || "") === "") return
    var wanted = String(id || "")
    if (!vpn.hasRoutingId(wanted)) {
      vpn.refresh()
      return
    }
    routingDetailId = wanted
    routingDetailPendingId = routingDetailId
    routingDetailDeletePrompt = false
    routingRenameOpen = false
    routingRenameDraft = ""
    routingRenameError = ""
    routingDetailRulesOpen = false
    routingDetailProvidersOpen = false
    routingDetailGroupsOpen = false
    routingDetailConfigOpen = false
    routingRuleFilter = "all"
    routingRuleLimit = 200
    routingAutoNotice = ""
    var listed = root.routingProfileById(wanted)
    routingAutoIntervalDraft = String((listed && listed.interval_hours) || 24)
    routingDetailRestore = false
    vpn.loadRoutingDetail(routingDetailId)
  }

  function closeRoutingDetails() {
    page = 5
    routingDetailId = ""
    routingDetailPendingId = ""
    routingDetailDeletePrompt = false
    routingRenameOpen = false
    routingRenameDraft = ""
    routingRenameError = ""
    routingDetailRulesOpen = false
    routingDetailProvidersOpen = false
    routingDetailGroupsOpen = false
    routingDetailConfigOpen = false
    routingRuleFilter = "all"
    routingRuleLimit = 200
    routingAutoNotice = ""
    routingDetailRestore = false
    if (vpn) vpn.clearRoutingDetail()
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
    if (id === "builtin:global" || id === "builtin:lan") {
      var custom = root.routingBuiltinCustomName(id)
      if (custom !== "") return custom
      var builtinDetail = root.routingDetailCurrent()
      if (builtinDetail && builtinDetail.customized === true && builtinDetail.profile) {
        return String(builtinDetail.profile.name || "")
      }
      return id === "builtin:lan"
        ? root.t("vpn.routingLan", "Bypass LAN")
        : root.t("vpn.routingGlobal", "Global")
    }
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
    if (id === "builtin:global" || id === "builtin:lan") {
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

  function routingDetailError() {
    var current = root.routingDetailCurrent()
    if (!current || !current.profile) {
      if (root.routingDetail && root.routingDetail.ok === false)
        return root.vpn ? root.vpn.localizedError(String(root.routingDetail.error || "")) : String(root.routingDetail.error || "")
      return ""
    }
    var message = String(current.profile.error || "")
    return message === "" ? "" : (root.vpn ? root.vpn.localizedError(message) : message)
  }

  function routingDetailLoading() {
    if (root.routingDetailId === "") return false
    if (!root.routingDetail) return true
    if (root.routingDetail.ok !== true) return false
    var id = root.routingDetail.profile ? String(root.routingDetail.profile.id || "") : ""
    return id !== root.routingDetailId
  }

  function routingDetailEditable() {
    return !!(root.routingDetailCurrent() && root.routingDetail.editable === true)
  }

  function routingDetailCustomized() {
    return !!(root.routingDetailCurrent() && root.routingDetail.customized === true)
  }

  function routingDetailRules() {
    var current = root.routingDetailCurrent()
    return current && Array.isArray(current.rules) ? current.rules : []
  }

  function routingDetailProviders() {
    var current = root.routingDetailCurrent()
    return current && Array.isArray(current.providers) ? current.providers : []
  }

  function routingDetailGroups() {
    var current = root.routingDetailCurrent()
    return current && Array.isArray(current.groups) ? current.groups : []
  }

  function routingDetailRulesets() {
    var current = root.routingDetailCurrent()
    return current && current.rulesets && typeof current.rulesets === "object" ? current.rulesets : ({})
  }

  function routingStamp(value) {
    var stamp = new Date(Number(value || 0) * 1000)
    if (!isFinite(stamp.getTime())) return ""
    return stamp.toLocaleString(Qt.locale(Commons.I18n.formatLocale), "d MMM HH:mm")
  }

  function routingDetailRuleMeta() {
    var current = root.routingDetailCurrent()
    return current && Array.isArray(current.rule_meta) ? current.rule_meta : []
  }

  function routingDetailRuleRows() {
    if (!root.routingDetailRulesOpen) return []
    var source = root.routingDetailRuleMeta()
    var result = []
    for (var i = 0; i < source.length; i++) {
      if (Model.routingRuleMatches(source[i], root.routingRuleFilter)) result.push(source[i])
    }
    return result.slice(0, Math.max(0, root.routingRuleLimit))
  }

  function routingDetailRuleTotal() {
    var source = root.routingDetailRuleMeta()
    var total = 0
    for (var i = 0; i < source.length; i++) {
      if (Model.routingRuleMatches(source[i], root.routingRuleFilter)) total += 1
    }
    return total
  }

  function setRoutingRuleFilter(value) {
    root.routingRuleFilter = String(value || "all")
    root.routingRuleLimit = 200
  }

  function showMoreRoutingRules() {
    root.routingRuleLimit += 200
  }

  function routingRuleCount(filter) {
    var source = root.routingDetailRuleMeta()
    var total = 0
    for (var i = 0; i < source.length; i++) {
      if (Model.routingRuleMatches(source[i], filter)) total += 1
    }
    return total
  }

  function routingRuleType(type) {
    var value = String(type || "")
    if (value.indexOf("PROCESS-") === 0) return "PROCESS"
    if (value.indexOf("DOMAIN-") === 0) return "DOMAIN"
    if (value === "IP-CIDR6") return "IP-CIDR"
    return value
  }

  function routingRuleFilters() {
    return [
      { key: "all", label: root.t("vpn.routingFilterAll", "All"), count: root.routingRuleCount("all") },
      { key: "direct", label: root.t("vpn.routingFilterDirect", "Direct"), count: root.routingRuleCount("direct") },
      { key: "proxy", label: root.t("vpn.routingFilterProxy", "VPN"), count: root.routingRuleCount("proxy") },
      { key: "block", label: root.t("vpn.routingFilterBlock", "Block"), count: root.routingRuleCount("block") },
      { key: "groups", label: root.t("vpn.routingFilterGroups", "Groups"), count: root.routingRuleCount("groups") }
    ]
  }

  function routingTargetColor(target) {
    var value = String(target || "")
    if (value.indexOf("REJECT") === 0) return root.urgent
    if (value === "DIRECT") return root.dim
    return root.accent
  }

  function routingDetailConfigBlocks() {
    var current = root.routingDetailCurrent()
    return current && Array.isArray(current.config_blocks) ? current.config_blocks : []
  }

  function routingConfigRows(group) {
    var source = root.routingDetailConfigBlocks()
    var result = []
    for (var i = 0; i < source.length; i++) {
      var status = String(source[i].status || "")
      var match = group === "other"
        ? (status === "ignored" || status === "unsupported")
        : status === group
      if (match) result.push(source[i])
    }
    return result
  }

  function routingConfigSummary() {
    var counts = { used: 0, managed: 0, other: 0 }
    var source = root.routingDetailConfigBlocks()
    for (var i = 0; i < source.length; i++) {
      var status = String(source[i].status || "")
      if (status === "used") counts.used += 1
      else if (status === "managed") counts.managed += 1
      else counts.other += 1
    }
    return root.t("vpn.routingConfigSummary", "%1 applied · %2 overridden · %3 not applied")
      .arg(String(counts.used)).arg(String(counts.managed)).arg(String(counts.other))
  }

  function routingConfigLabel(group) {
    if (group === "used") return root.t("vpn.routingConfigApplied", "Applied")
    if (group === "managed") return root.t("vpn.routingConfigManaged", "Set by Omahomo")
    return root.t("vpn.routingConfigNotApplied", "Not applied")
  }

  function routingConfigReason(reason) {
    var key = "vpn.routingReason_" + String(reason || "unknown")
    var fallback = {
      "rules": "Applied by this profile",
      "proxy-groups": "Applied by this profile",
      "rule-providers": "Applied by this profile",
      "port": "Omahomo opens the local listener",
      "lan": "LAN access stays off",
      "mode": "Routing chooses the mode",
      "log": "Logging stays at warning",
      "ipv6": "Controlled in Advanced",
      "performance": "Set by Omahomo",
      "process": "Required for process rules",
      "controller": "Local Unix socket only",
      "cache": "Selection cache is app-owned",
      "tun": "Configured in Advanced",
      "dns": "Configured on the DNS page",
      "groups": "PROXY and AUTO are owned by Omahomo",
      "sniffer": "Omahomo sniffer",
      "hosts": "Not imported from routing profiles",
      "proxies": "Servers come from the active profile",
      "proxy_providers": "Servers come from the active profile",
      "unsupported": "Not part of routing",
      "unknown": "Not supported by Omahomo"
    }
    return root.t(key, fallback[String(reason || "unknown")] || fallback.unknown)
  }

  function routingDetailRulesetsLine() {
    var summary = root.routingDetailRulesets()
    var sets = Number(summary.sets || 0)
    if (sets === 0) return ""
    var line = root.t("vpn.routingRuleSetsSummary", "sets: %1 · cached: %2")
      .arg(String(sets)).arg(String(Number(summary.cached || 0)))
    var next = Number(summary.next_update || 0)
    if (next > Date.now() / 1000) {
      line += " · " + root.t("vpn.routingNextShort", "next ≈ %1").arg(root.routingStamp(next))
    }
    return line
  }

  function routingProviderIntervalText(provider) {
    var interval = Number((provider && provider.interval) || 0)
    if (interval >= 86400 && interval % 86400 === 0)
      return root.t("vpn.routingProviderShortDays", "%1 d").arg(String(interval / 86400))
    if (interval > 0)
      return root.t("vpn.routingProviderShortHours", "%1 h").arg(String(Math.round(interval / 3600)))
    return ""
  }

  function routingProviderStatus(provider) {
    if (!provider) return ""
    if (!provider.cached) return root.t("vpn.routingProviderPending", "downloads on use")
    var parts = []
    if (Number(provider.updated_at || 0) > 0) parts.push(root.routingStamp(provider.updated_at))
    if (provider.stale && root.routingDetailProvidersSelected())
      parts.push(root.t("vpn.routingProviderStale", "overdue"))
    return parts.join(" · ")
  }

  function routingProviderSource(provider) {
    if (!provider) return ""
    return String(provider.source_label || provider.source_host || "")
  }

  function routingDetailProviderLine(provider) {
    if (!provider) return ""
    var parts = []
    var behavior = String(provider.behavior || "")
    var format = String(provider.format || "").toUpperCase()
    if (behavior !== "") parts.push(behavior)
    if (format !== "") parts.push(format)
    var interval = root.routingProviderIntervalText(provider)
    if (interval !== "") parts.push(interval)
    return parts.join(" · ")
  }

  function routingDetailProvidersSelected() {
    var summary = root.routingDetailRulesets()
    return summary.selected === true
  }

  function routingGroupLine(group) {
    if (!group) return ""
    var parts = [String(group.type || "select")]
    if (group.include_all) parts.push(root.t("vpn.routingGroupAllNodes", "all nodes"))
    else parts.push(root.t("vpn.routingGroupMembers", "members: %1").arg(String(Number(group.member_count || 0))))
    if (group.hidden) parts.push(root.t("vpn.routingGroupHidden", "hidden"))
    if (String(group.default_selected || "") !== "")
      parts.push(root.t("vpn.routingGroupDefault", "default: %1").arg(String(group.default_selected)))
    return parts.join(" · ")
  }

  function routingGroupTargets(group) {
    if (!group || !Array.isArray(group.proxies) || group.proxies.length === 0) return ""
    var limit = 4
    var parts = group.proxies.slice(0, limit)
    var text = parts.join(" · ")
    if (group.proxies.length > limit)
      text += " · " + root.t("vpn.routingMoreItems", "and %1 more").arg(String(group.proxies.length - limit))
    return text
  }

  function routingDetailAutoUpdate() {
    var current = root.routingDetailCurrent()
    return !!(current && current.profile && current.profile.auto_update === true)
  }

  function routingDetailInterval() {
    var current = root.routingDetailCurrent()
    return current && current.profile ? Number(current.profile.interval_hours || 24) : 24
  }

  function routingAutoCheckedLine() {
    var current = root.routingDetailCurrent()
    var checked = current && current.profile ? Number(current.profile.last_checked || 0) : 0
    if (checked <= 0) return root.t("vpn.routingAutoNever", "Not checked yet")
    return root.t("vpn.routingAutoChecked", "Checked %1").arg(root.routingStamp(checked))
  }

  function routingAutoNextLine() {
    var current = root.routingDetailCurrent()
    var next = current && current.profile ? Number(current.profile.next_check || 0) : 0
    if (next <= 0) return ""
    if (next * 1000 <= Date.now()) return root.t("vpn.routingAutoSoon", "next check soon")
    return root.t("vpn.routingAutoNext", "next ≈ %1").arg(root.routingStamp(next))
  }

  function setRoutingAuto(value) {
    if (!vpn || !root.routingDetailCurrent()) return
    root.routingAutoNotice = ""
    vpn.setRoutingOptions(root.routingDetailId, { auto_update: value === true })
  }

  function applyRoutingInterval() {
    if (!vpn || !root.routingDetailCurrent()) return
    var hours = parseInt(root.routingAutoIntervalDraft, 10)
    if (!isFinite(hours) || hours < 1 || hours > 168) {
      root.routingAutoNotice = root.t("vpn.updateIntervalInvalid", "Interval must be 1–168 hours")
      return
    }
    root.routingAutoNotice = ""
    vpn.setRoutingOptions(root.routingDetailId, { interval_hours: hours })
  }

  function toggleRoutingDetailSection(section) {
    if (section === "rules") root.routingDetailRulesOpen = !root.routingDetailRulesOpen
    else if (section === "providers") root.routingDetailProvidersOpen = !root.routingDetailProvidersOpen
    else if (section === "groups") root.routingDetailGroupsOpen = !root.routingDetailGroupsOpen
    else if (section === "config") root.routingDetailConfigOpen = !root.routingDetailConfigOpen
  }

  function openRoutingEditor(id) {
    if (!vpn) return
    var profileId = String(id || "")
    routingEditError = ""
    routingEditPending = false
    routingEditId = profileId
    routingQuickOpen = false
    routingQuickDraft = ""
    routingQuickError = ""
    routingQuickNotice = ""
    root.resetRoutingProviderForm()
    routingProviderNotice = ""
    routingCheckNotice = ""
    routingCheckError = ""
    routingCheckRunning = false
    routingDetailRestore = false
    routingRenameOpen = false
    routingRenameError = ""
    if (profileId === "") {
      routingEditReturnPage = 5
      routingEditName = ""
      routingEditYaml = "rules:\n  - MATCH,PROXY\n"
      routingEditSource = ""
    } else {
      var current = root.routingDetailCurrent()
      if (!current || !current.editable) return
      routingEditReturnPage = 6
      var details = root.contentItem()
      if (details && details.routingDetailsFlick) {
        routingDetailScrollY = details.routingDetailsFlick.contentY
        routingDetailCursorKey = root.cursorActive ? root.pageCursorKey : ""
        routingDetailRestore = true
      }
      routingEditName = root.routingDetailBuiltin()
        ? root.routingDetailName()
        : String(current.profile.name || "")
      routingEditYaml = String(current.yaml || "")
      routingEditSource = String(current.profile.url || "")
    }
    page = 7
  }

  function closeRoutingEditor() {
    if (root.routingEditPending) return
    page = root.routingEditReturnPage
    if (root.page === 5) {
      root.routingDetailRestore = false
      root.focusContent()
    }
  }

  function toggleRoutingQuick() {
    root.routingQuickOpen = !root.routingQuickOpen
    if (root.routingQuickOpen) root.routingProviderOpen = false
    root.routingQuickError = ""
    root.routingQuickNotice = ""
    if (!root.routingQuickOpen) {
      root.pageCursorKey = "editor-quick-toggle"
      root.cursorActive = true
      return
    }
    Qt.callLater(function() {
      var content = root.contentItem()
      if (content && content.routingQuickField) {
        root.focusPageField("editor-quick", content.routingQuickField)
      }
    })
  }

  function addRoutingQuick(target) {
    var built = Model.routingRule(root.routingQuickDraft, target)
    if (!built || built.ok !== true) {
      root.routingQuickError = root.t("vpn.routingQuickInvalid", "Enter a domain, IP or subnet")
      root.routingQuickNotice = ""
      return
    }
    var before = root.routingEditYaml
    var after = Model.insertRoutingRule(before, built.rule)
    if (after === before) {
      root.routingQuickError = root.t("vpn.routingQuickInvalid", "Enter a domain, IP or subnet")
      return
    }
    root.routingEditYaml = after
    root.routingQuickDraft = ""
    root.routingQuickError = ""
    root.routingQuickNotice = root.t("vpn.routingQuickAdded", "Rule added")
    var content = root.contentItem()
    if (content && content.routingEditYamlField) {
      content.routingEditYamlField.text = after
    }
    if (content && content.routingQuickField) {
      root.focusPageField("editor-quick", content.routingQuickField)
    }
  }

  function formatRoutingYaml() {
    var after = Model.formatRoutingRules(root.routingEditYaml)
    if (after === root.routingEditYaml) return
    root.routingEditYaml = after
    var content = root.contentItem()
    if (content && content.routingEditYamlField) content.routingEditYamlField.text = after
  }

  function setRoutingEditorYaml(value) {
    root.routingEditYaml = String(value || "")
    root.routingEditError = ""
    root.routingCheckNotice = ""
    root.routingCheckError = ""
    var content = root.contentItem()
    if (content && content.routingEditYamlField) content.routingEditYamlField.text = root.routingEditYaml
  }

  function applyRoutingTemplate(kind) {
    root.setRoutingEditorYaml(Model.routingTemplate(kind))
    root.routingQuickNotice = ""
  }

  function resetRoutingProviderForm() {
    root.routingProviderOpen = false
    root.routingProviderName = ""
    root.routingProviderUrl = ""
    root.routingProviderBehavior = "domain"
    root.routingProviderFormat = "mrs"
    root.routingProviderInterval = "24"
    root.routingProviderTarget = "DIRECT"
    root.routingProviderError = ""
  }

  function openRoutingProviderForm() {
    root.routingQuickOpen = false
    root.routingProviderOpen = true
    root.routingProviderError = ""
    root.routingProviderNotice = ""
    Qt.callLater(function() {
      var content = root.contentItem()
      if (content && content.routingProviderNameField) {
        root.focusPageField("editor-provider-name", content.routingProviderNameField)
        root.ensurePageCursorVisible(content.routingProviderNameField)
      }
    })
  }

  function closeRoutingProviderForm() {
    root.routingProviderOpen = false
    root.routingProviderError = ""
    root.focusContent()
    root.pageCursorKey = "editor-provider-toggle"
    root.cursorActive = true
  }

  function suggestRoutingProviderFormat() {
    var suggested = Model.routingProviderFormatFromUrl(root.routingProviderUrl)
    if (suggested !== "") root.routingProviderFormat = suggested
  }

  function addRoutingProvider() {
    var name = root.routingProviderName.trim()
    var url = root.routingProviderUrl.trim()
    var target = root.routingProviderTarget.trim()
    var hours = parseInt(root.routingProviderInterval, 10)
    if (!Model.routingProviderName(name)) {
      root.routingProviderError = root.t("vpn.routingProviderNameInvalid", "Use letters, digits, _ or - for the name")
      return
    }
    if (Model.routingProviderNameTaken(root.routingEditYaml, name)) {
      root.routingProviderError = root.t("vpn.routingProviderDuplicate", "This rule set already exists")
      return
    }
    if (!/^https:\/\/[^\s]+$/i.test(url)) {
      root.routingProviderError = root.t("vpn.routingProviderUrlInvalid", "Enter an HTTPS rule-set URL")
      return
    }
    if (!isFinite(hours) || hours < 1 || hours > 168) {
      root.routingProviderError = root.t("vpn.updateIntervalInvalid", "Interval must be 1–168 hours")
      return
    }
    if (target === "" || target.indexOf(",") !== -1 || target.indexOf("\n") !== -1) {
      root.routingProviderError = root.t("vpn.routingProviderTargetInvalid", "Enter one rule target")
      return
    }
    var block = Model.routingProviderBlock({
      name: name,
      url: url,
      behavior: root.routingProviderBehavior,
      format: root.routingProviderFormat,
      interval_hours: hours,
      target: target
    })
    if (block === "") {
      root.routingProviderError = root.t("vpn.routingProviderInvalid", "Check the rule-set fields")
      return
    }
    var before = root.routingEditYaml
    var after = Model.insertRoutingProvider(before, block)
    after = Model.insertRoutingRule(after, "RULE-SET," + name + "," + target)
    if (after === before) {
      root.routingProviderError = root.t("vpn.routingProviderInvalid", "Check the rule-set fields")
      return
    }
    root.setRoutingEditorYaml(after)
    root.resetRoutingProviderForm()
    root.routingProviderNotice = root.t("vpn.routingProviderAdded", "Rule set added")
    root.focusContent()
    root.pageCursorKey = "editor-provider-toggle"
    root.cursorActive = true
  }

  function routingCheckSummary(data) {
    var counts = data && data.counts ? data.counts : ({})
    return root.t("vpn.routingCheckOk", "OK · rules: %1 · sets: %2 · groups: %3")
      .arg(String(Number(counts.rules || 0)))
      .arg(String(Number(counts.providers || 0)))
      .arg(String(Number(counts.groups || 0)))
  }

  function checkRoutingDraft() {
    if (!root.vpn || root.routingCheckRunning) return
    var content = root.contentItem()
    if (!content || !content.routingValidateProcess) return
    root.routingCheckNotice = ""
    root.routingCheckError = ""
    root.routingCheckRunning = true
    content.routingValidateProcess.inputText = root.routingEditYaml
    content.routingValidateProcess.command = [root.vpn.helper, "routing", "validate", "--stdin"]
    // onStarted closes stdin later; Process remembers that across runs.
    content.routingValidateProcess.stdinEnabled = true
    content.routingValidateProcess.running = true
  }

  function saveRoutingEditor() {
    if (!vpn || vpn.busy || root.routingEditPending) return
    var name = root.routingEditName.trim()
    var yaml = Model.formatRoutingRules(root.routingEditYaml).trim()
    if (yaml !== root.routingEditYaml.trim()) {
      root.routingEditYaml = yaml
      var content = root.contentItem()
      if (content && content.routingEditYamlField) content.routingEditYamlField.text = yaml
    }
    if (name === "") {
      routingEditError = root.t("vpn.routingCreateEmpty", "Enter a profile name")
      return
    }
    if (yaml === "") {
      routingEditError = root.t("vpn.routingYamlEmpty", "Paste a mihomo routing YAML")
      return
    }
    routingEditError = ""
    routingEditPending = vpn.saveRouting(root.routingEditId, name, yaml)
    if (!routingEditPending) routingEditError = root.t("vpn.actionFailed", "Action failed")
  }

  function openRoutingRename() {
    var current = root.routingDetailCurrent()
    if (!current || root.routingDetailBuiltin() || root.routingDetailLoading()) return
    root.routingRenameDraft = String(root.routingDetailName() || "")
    root.routingRenameError = ""
    root.routingDetailDeletePrompt = false
    root.routingRenameOpen = true
    Qt.callLater(function() {
      var content = root.contentItem()
      if (content && content.routingRenameField) {
        root.focusPageField("routing-detail-rename-field", content.routingRenameField)
      }
    })
  }

  function closeRoutingRename() {
    root.routingRenameOpen = false
    root.routingRenameError = ""
    root.focusContent()
    root.pageCursorKey = "routing-detail-rename"
    root.cursorActive = true
  }

  function saveRoutingRename() {
    var name = root.routingRenameDraft.trim()
    if (name === "") {
      root.routingRenameError = root.t("vpn.routingCreateEmpty", "Enter a profile name")
      return
    }
    if (!root.vpn || root.vpn.busy) return
    root.routingRenameError = ""
    if (!root.vpn.renameRouting(root.routingDetailId, name)) {
      root.routingRenameError = root.t("vpn.actionFailed", "Action failed")
      return
    }
    root.routingRenameOpen = false
    root.focusContent()
    root.pageCursorKey = "routing-detail-rename"
    root.cursorActive = true
  }

  function deleteRoutingDetail() {
    if (!vpn || root.routingDetailId === "") return
    var id = root.routingDetailId
    routingDetailDeletePrompt = false
    routingRenameOpen = false
    page = 5
    routingDetailId = ""
    if (vpn) vpn.clearRoutingDetail()
    vpn.removeRouting(id)
  }

  function routingOptionSelected(id) {
    if (!vpn) return false
    if (String(id || "") === "provider") return vpn.routingSource === "provider"
    return vpn.routingSource !== "provider" && String(vpn.routingId) === String(id)
  }

  function routingOptions() {
    var options = []
    if (vpn && vpn.routingProviderAvailable) {
      options.push({
        id: "provider",
        title: root.t("vpn.routingProvider", "Profile rules"),
        subtitle: root.t("vpn.routingProviderHint", "Own groups, rules and DNS"),
        provider: true
      })
    }
    options.push({
      id: "builtin:global",
      title: root.routingBuiltinCustomName("builtin:global")
        || root.t("vpn.routingGlobal", "Global"),
      subtitle: root.t("vpn.routingGlobalHint", "All traffic through the VPN.")
    })
    options.push({
      id: "builtin:lan",
      title: root.routingBuiltinCustomName("builtin:lan")
        || root.t("vpn.routingLan", "Bypass LAN"),
      subtitle: root.t("vpn.routingLanHint", "Local addresses stay direct.")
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
    var wanted = String(id || "")
    if (!vpn || vpn.busy || wanted === "") return
    if (wanted === "provider") {
      if (root.routingOptionSelected(wanted)) return
      vpn.useProviderRouting()
      return
    }
    if (!vpn.hasRoutingId(wanted)) {
      vpn.refresh()
      return
    }
    if (root.routingOptionSelected(wanted)) return
    vpn.setRoutingMode(wanted)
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
      "config": root.t("vpn.checkConfig", "Config"),
      "config_valid": root.t("vpn.checkConfigValid", "Config check"),
      "profile": root.t("vpn.checkProfile", "Profile"),
      "routing": root.t("vpn.checkRouting", "Routing"),
      "capture": root.t("vpn.checkCapture", "Capture"),
      "controller": root.t("vpn.checkController", "Core"),
      "listener": root.t("vpn.checkListener", "Listener"),
      "system_proxy": root.t("vpn.checkSystemProxy", "System proxy"),
      "tun": root.t("vpn.checkTun", "TUN"),
      "tun_setup": root.t("vpn.checkTunSetup", "TUN service"),
      "dns": root.t("vpn.checkDns", "DNS")
    }
    return labels[String(id)] || String(id || "")
  }

  function checkStateName(item) {
    return String((item && item.state) || (item && item.ok ? "ok" : "fail"))
  }

  function checkStateText(item) {
    var state = root.checkStateName(item)
    if (state === "ok") return root.t("vpn.checkOk", "OK")
    if (state === "fail") return root.t("vpn.checkFail", "FAIL")
    if (state === "warn") return root.t("vpn.checkWarn", "!")
    return root.t("vpn.checkOff", "—")
  }

  function checkStateColor(item) {
    var state = root.checkStateName(item)
    if (state === "fail") return root.urgent
    if (state === "off") return root.dim
    return root.foreground
  }

  function checkHintText(item) {
    var hint = String((item && item.hint) || "")
    if (hint === "install-core") return root.t("vpn.errorInstallHint", "Omahomo installs mihomo from the AUR in a terminal window.")
    if (hint === "tun-setup") return root.t("vpn.errorTunHint", "TUN needs a one-time system setup. Omahomo asks for your password.")
    if (hint === "tun-outdated") return root.t("vpn.tunOutdatedHint", "The installed TUN service is from an older version. Run Set up TUN again; Omahomo asks for your password.")
    if (hint === "reconnect") return root.t("vpn.errorConnectHint", "Connect again to start the core with the current settings.")
    if (hint === "regenerate-config") return root.t("vpn.hintRegenerateConfig", "Reconnect to regenerate the configuration from the profile.")
    if (hint === "select-routing") return root.t("vpn.errorRoutingHint", "Check the routing profile, then try again.")
    if (hint === "enable-capture") return root.t("vpn.hintEnableCapture", "Enable SOCKS, the system proxy or TUN.")
    if (hint === "clear-system-proxy") return root.t("vpn.hintClearSystemProxy", "Reconnect and disconnect once to clear the system proxy.")
    if (hint === "add-profile") return root.t("vpn.errorAddHint", "Add a subscription, a server link or a YAML profile.")
    return ""
  }

  function doctorFailureCount() {
    var result = root.vpn ? root.vpn.doctorResult : null
    if (!result || !Array.isArray(result.checks)) return 0
    var count = Number(result.failures)
    if (!isFinite(count)) {
      count = 0
      for (var i = 0; i < result.checks.length; i++) {
        if (root.checkStateName(result.checks[i]) === "fail") count++
      }
    }
    return Math.max(0, count)
  }

  function doctorSummaryText() {
    var result = root.vpn ? root.vpn.doctorResult : null
    if (!result || !Array.isArray(result.checks)) return ""
    var failures = root.doctorFailureCount()
    var warnings = root.doctorWarnCount()
    if (failures === 0 && warnings === 0) return root.t("vpn.doctorNoIssues", "No problems found")
    if (failures === 0) return String(root.t("vpn.doctorWarnings", "Warnings: %1")).arg(warnings)
    return String(root.t("vpn.doctorIssues", "Issues found: %1")).arg(failures)
  }

  function doctorWarnCount() {
    var result = root.vpn ? root.vpn.doctorResult : null
    if (!result || !Array.isArray(result.checks)) return 0
    var count = 0
    for (var i = 0; i < result.checks.length; i++) {
      if (root.checkStateName(result.checks[i]) === "warn") count++
    }
    return count
  }

  function clearRoutingDraft() {
    root.routingDraft = ""
    var content = root.contentItem()
    if (content && content.routingField) content.routingField.text = ""
  }

  function addRoutingDraft() {
    if (!vpn || routingDraft.trim() === "" || vpn.busy) return
    routingPending = vpn.addRouting(routingDraft)
  }

  function routingMeta(profile) {
    if (!profile) return ""
    var parts = []
    if (profile.source === "builtin") return root.t("vpn.routingBuiltin", "Built-in profile")
    if (profile.source === "url") parts.push(root.t("vpn.routingCustom", "By link"))
    else parts.push(root.t("vpn.routingManual", "Custom profile"))
    if (profile.source === "url" && profile.auto_update === true) {
      parts.push(root.t("vpn.routingAutoEvery", "auto %1 h").arg(String(Number(profile.interval_hours || 24))))
    }
    if (Number(profile.updated_at || 0) > 0) {
      var stamp = new Date(Number(profile.updated_at) * 1000)
      parts.push(root.t("vpn.routingUpdated", "updated %1").arg(stamp.toLocaleString(Qt.locale(Commons.I18n.formatLocale), "d MMM HH:mm")))
    }
    return parts.join(" · ")
  }

  function showCaptureNotice(text) {
    captureNotice = String(text || "")
    if (captureNotice !== "") captureNoticeTimer.restart()
  }

  function openDiagnostics() {
    root.page = 4
    root.doctorScrollPending = true
    root.focusContent()
    if (root.vpn && !root.vpn.busy) root.vpn.runDoctor()
  }

  function scrollToDiagnostics() {
    var content = root.contentItem()
    var flick = content ? content.advancedFlick : null
    var section = content ? content.diagnosticsSection : null
    if (!flick || !section) return
    var maximum = Math.max(0, flick.contentHeight - flick.height)
    flick.contentY = Math.max(0, Math.min(maximum, section.y - Style.space(8)))
  }

  // Every error banner offers the step that can actually resolve the error;
  // navigation-only actions are used only when the fix lives on that page.
  function runErrorAction() {
    var action = root.vpn ? String(root.vpn.errorAction || "") : ""
    if (action === "" || !root.vpn) return
    if (action === "setup") {
      // Setup runs the helper too; dismissing first would open a second
      // process that races the mutation lock. The banner clears itself once
      // the condition is resolved.
      root.vpn.openSetup()
    } else if (action === "install") {
      root.vpn.installCore()
    } else if (action === "connect") {
      root.vpn.connect()
    } else if (action === "refresh") {
      if (root.vpn.profileId !== "") root.vpn.refreshProfile(root.vpn.profileId)
    } else if (action === "add-profile") {
      root.openAddPage(true)
    } else if (action === "profiles") {
      root.page = 1
      root.focusContent()
    } else if (action === "routing") {
      root.page = 5
      root.focusContent()
    } else if (action === "dns") {
      root.openDnsPage()
    } else if (action === "diagnostics") {
      root.openDiagnostics()
    }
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
      root.clearRoutingDraft()
      routingPending = false
      routingDetailId = ""
      routingDetailPendingId = ""
      routingRenameOpen = false
      routingRenameDraft = ""
      routingRenameError = ""
      routingDetailDeletePrompt = false
      routingDetailRulesOpen = false
      routingDetailProvidersOpen = false
      routingDetailGroupsOpen = false
      routingEditId = ""
      routingEditName = ""
      routingEditYaml = ""
      routingEditSource = ""
      routingEditPending = false
      routingEditError = ""
      routingQuickOpen = false
      routingQuickDraft = ""
      routingQuickError = ""
      routingQuickNotice = ""
      routingDetailRestore = false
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
      routingRenameOpen = false
      routingRenameDraft = ""
      routingRenameError = ""
      if (vpn) vpn.clearRoutingDetail()
    }
  }


  onPageChanged: {
    pageCursorKey = ""
    cursorActive = false
    if (page === 1 || page === 2 || page === 4 || page === 5 || page === 6) {
      pageCursorKey = root.initialPageCursorKey()
      cursorActive = pageCursorKey !== ""
    }
    if (page !== 5 && page !== 6) routingDetailPendingId = ""
    if (page === 1) {
      root.clearRoutingDraft()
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
      var restoreDetails = root.routingDetailRestore
      var savedY = root.routingDetailScrollY
      var savedKey = root.routingDetailCursorKey
      root.routingDetailRestore = false
      if (restoreDetails && savedKey !== "") {
        root.pageCursorKey = savedKey
        root.cursorActive = true
      }
      var detailsNow = contentItem()
      if (restoreDetails && detailsNow && detailsNow.routingDetailsFlick) {
        detailsNow.routingDetailsFlick.contentY = savedY
      }
      Qt.callLater(function() {
        var content = contentItem()
        if (!content || !content.routingDetailsFlick) return
        content.routingDetailsFlick.contentY = restoreDetails ? savedY : 0
        content.routingDetailsFlick.forceActiveFocus()
        if (restoreDetails && savedKey !== "") {
          root.pageCursorKey = savedKey
          root.cursorActive = true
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
          content.routingEditYamlField.text = root.routingEditYaml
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
        var routingSummary = root.vpn.lastSummary
        if ((routingSummary && routingSummary.routing_added) || root.vpn.lastError === "") {
          root.clearRoutingDraft()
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

  // Shell IPC stays read-only or panel-opening. Connecting and disconnecting
  // change the capture and stay behind the panel, so another process of the
  // same user cannot start or stop the VPN without a user action.
  ShellIpc {
    target: root.ipcTarget
    function open() { root.open() }
    function close() { root.close() }
    function toggle() { root.toggle() }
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
    function dnsPage() { root.open(); root.openDnsPage(); return "ok" }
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
      property alias mainFlick: mainFlick
      property alias serverList: serverList
      property alias settingsFlick: settingsFlick
      property alias advancedFlick: advancedFlick
      property alias diagnosticsSection: diagnosticsSection
      property alias routingFlick: routingFlick
      property alias routingDetailsFlick: routingDetailsFlick
      property alias routingEditorFlick: routingEditorFlick
      property alias dnsFlick: dnsFlick
      property alias addFlick: addFlick
      property alias detailsFlick: detailsFlick
      property alias sourceProcess: sourceProcess
      property alias searchField: searchField
      property alias addInput: addInput
      readonly property bool hovered: panelHover.hovered

      HoverHandler { id: panelHover }
      property alias detailsYamlField: detailsYamlField
      property alias detailsNameField: detailsNameField
      property alias detailsIntervalField: detailsIntervalField
      property alias tunMtuField: tunMtuField
      property alias routingField: routingField
      property alias routingRenameField: routingRenameField
      property alias routingAutoIntervalField: routingAutoIntervalField
      property alias routingEditNameField: routingEditNameField
      property alias routingEditYamlField: routingEditYamlField
      property alias routingQuickField: routingQuickField
      property alias routingProviderNameField: routingProviderNameField
      property alias routingProviderUrlField: routingProviderUrlField
      property alias routingProviderIntervalField: routingProviderIntervalField
      property alias routingProviderTargetField: routingProviderTargetField
      property alias routingValidateProcess: routingValidateProcess
      property alias portField: portField
      property alias dnsRemoteField: dnsRemoteField
      property alias dnsDirectField: dnsDirectField
      property alias dnsTestField: dnsTestField
      blocked: addInput.activeFocus
        || detailsYamlField.activeFocus || detailsNameField.activeFocus || detailsIntervalField.activeFocus
        || tunMtuField.activeFocus || routingField.activeFocus || portField.activeFocus || searchField.activeFocus
        || routingRenameField.activeFocus || routingAutoIntervalField.activeFocus
        || routingEditNameField.activeFocus || routingEditYamlField.activeFocus
        || routingQuickField.activeFocus
        || routingProviderNameField.activeFocus || routingProviderUrlField.activeFocus
        || routingProviderIntervalField.activeFocus || routingProviderTargetField.activeFocus
        || dnsRemoteField.activeFocus || dnsDirectField.activeFocus || dnsTestField.activeFocus

      onMoveRequested: function(dx, dy) { root.moveCursor(dx, dy) }
      onActivateRequested: root.activateCursor()
      onCloseRequested: root.closeOrBack()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onTextKey: function(text, modifiers) { root.handleTextKey(text, modifiers) }

      Process {
        id: routingValidateProcess
        property string inputText: ""
        stdinEnabled: true
        stdout: BoundedOutput { id: routingValidateOut; process: routingValidateProcess }
        stderr: BoundedOutput { id: routingValidateErr; process: routingValidateProcess; limit: 262144 }
        onStarted: {
          routingValidateOut.text = ""
          routingValidateErr.text = ""
          if (inputText !== "") {
            write(inputText)
            inputText = ""
          }
          stdinEnabled = false
        }
        onExited: function(exitCode) {
          root.routingCheckRunning = false
          var data = null
          try { data = JSON.parse(String(routingValidateOut.text || "")) } catch (error) { data = null }
          if (data && data.ok === true) {
            root.routingCheckError = ""
            root.routingCheckNotice = root.routingCheckSummary(data)
          } else {
            root.routingCheckNotice = ""
            var message = data && data.error
              ? String(data.error)
              : String(routingValidateErr.text || "").trim()
            root.routingCheckError = message || root.t("vpn.routingCheckFailed", "Check the YAML")
          }
        }
      }

      Process {
        id: sourceProcess
        command: []
        stdout: BoundedOutput { id: sourceOut; process: sourceProcess }
        onStarted: {
          sourceOut.text = ""
          sourceErr.text = ""
        }
        stderr: BoundedOutput { id: sourceErr; process: sourceProcess; limit: 262144 }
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
          : root.page === 8 ? dnsFlick.height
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

          ScrollBar.vertical: PanelScrollBar { flick: mainFlick }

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
              maximumLineCount: 4
              elide: Text.ElideRight
            }

            Text {
              visible: !!root.vpn && root.vpn.errorHint !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.vpn ? root.vpn.errorHint : ""
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Button {
                id: mainErrorAction
                Layout.fillWidth: true
                visible: !!root.vpn && root.vpn.errorAction !== ""
                text: root.vpn ? root.vpn.errorActionLabel : ""
                iconText: "󰁔"
                foreground: root.urgent
                accent: root.urgent
                bordered: true
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.focusSection === 4
                  && root.actionIndex === root.mainActionIndex("main-error-action")
                onHovered: function(on) {
                  if (on) {
                    root.cursorActive = true
                    root.focusSection = 4
                    root.actionIndex = Math.max(0, root.mainActionIndex("main-error-action"))
                  }
                }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(mainErrorAction)
                onClicked: root.runErrorAction()
                CursorRing { active: mainErrorAction.hasCursor }
              }

              Button {
                id: mainErrorDismiss
                Layout.fillWidth: true
                text: root.t("vpn.dismiss", "Dismiss")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                hasCursor: root.cursorActive && root.focusSection === 4
                  && root.actionIndex === root.mainActionIndex("main-error-dismiss")
                onHovered: function(on) {
                  if (on) {
                    root.cursorActive = true
                    root.focusSection = 4
                    root.actionIndex = Math.max(0, root.mainActionIndex("main-error-dismiss"))
                  }
                }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(mainErrorDismiss)
                onClicked: if (root.vpn) root.vpn.dismissError()
                CursorRing { active: mainErrorDismiss.hasCursor }
              }
            }
          }

          // ---------- Core missing ----------
          Column {
            visible: root.showCoreMissing
            width: parent.width
            spacing: Style.space(6)

            Button {
              id: mainInstall
              width: parent.width
              text: root.vpn && root.vpn.installingCore
                ? root.t("vpn.installingCore", "Installing…")
                : root.t("vpn.installCore", "Install mihomo")
              iconText: "󰇚"
              foreground: root.foreground
              fontFamily: root.fontFamily
              bordered: true
              verticalPadding: Style.space(9)
              enabled: !(root.vpn && root.vpn.installingCore)
              opacity: enabled ? 1 : 0.55
              hasCursor: root.cursorActive && root.focusSection === 4
                && root.actionIndex === root.mainActionIndex("main-install")
              onHovered: function(on) {
                if (on) {
                  root.cursorActive = true
                  root.focusSection = 4
                  root.actionIndex = Math.max(0, root.mainActionIndex("main-install"))
                }
              }
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(mainInstall)
              onClicked: if (root.vpn) root.vpn.installCore()
              CursorRing { active: mainInstall.hasCursor }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.coreMissingHint", "The panel updates automatically when the install finishes.")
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
              id: mainAdd
              width: parent.width
              text: root.t("vpn.addProfile", "Add profile")
              iconText: "󰐕"
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              bordered: true
              verticalPadding: Style.space(9)
              hasCursor: root.cursorActive && root.focusSection === 4
                && root.actionIndex === root.mainActionIndex("main-add")
              onHovered: function(on) {
                if (on) {
                  root.cursorActive = true
                  root.focusSection = 4
                  root.actionIndex = Math.max(0, root.mainActionIndex("main-add"))
                }
              }
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(mainAdd)
              onClicked: root.openAddPage(true)
              CursorRing { active: mainAdd.hasCursor }
            }
          }

          Column {
            visible: root.showTunSetup
            width: parent.width
            spacing: Style.space(6)

            Button {
              id: mainSetup
              width: parent.width
              text: root.vpn && root.vpn.installingCore
                ? root.t("vpn.installingCore", "Installing…")
                : (root.vpn && !root.vpn.tunCoreReady
                  ? root.t("vpn.installTunCore", "Install mihomo-bin")
                  : (root.vpn && root.vpn.setupLaunching
                    ? root.t("vpn.settingUpTun", "Setting up…")
                    : root.t("vpn.setupTun", "Set up TUN")))
              iconText: "󰒘"
              foreground: root.foreground
              fontFamily: root.fontFamily
              bordered: true
              verticalPadding: Style.space(9)
              enabled: !(root.vpn && (root.vpn.setupLaunching || root.vpn.installingCore || root.vpn.busy))
              opacity: enabled ? 1 : 0.55
              hasCursor: root.cursorActive && root.focusSection === 4
                && root.actionIndex === root.mainActionIndex("main-setup")
              onHovered: function(on) {
                if (on) {
                  root.cursorActive = true
                  root.focusSection = 4
                  root.actionIndex = Math.max(0, root.mainActionIndex("main-setup"))
                }
              }
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(mainSetup)
              onClicked: {
                if (!root.vpn) return
                if (!root.vpn.tunCoreReady) root.vpn.installCore()
                else root.vpn.openSetup()
              }
              CursorRing { active: mainSetup.hasCursor }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.vpn && !root.vpn.tunCoreReady
                ? root.t("vpn.tunCoreMissingHint", "TUN needs mihomo-bin from the package manager. Install it, then run Set up TUN.")
                : (root.vpn && root.vpn.tunOutdated
                  ? root.t("vpn.tunOutdatedHint", "The installed TUN service is from an older version. Run Set up TUN again; Omahomo asks for your password.")
                  : root.t("vpn.tunSetupHint", "TUN needs a one-time system setup. SOCKS and the system proxy work without it."))
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }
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

            Text {
              visible: root.vpn && root.vpn.connected && root.exitIpFailed
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.exitIpFailed", "Could not read the exit IP. Check the connection and the selected server.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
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
                  maximumLength: 128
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
                    ScrollBar.vertical: PanelScrollBar { flick: serverList }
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
          ScrollBar.vertical: PanelScrollBar { flick: settingsFlick }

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
                hasCursor: root.cursorActive && root.pageCursorKey === "settings-back"
                onHovered: function(on) { if (on) root.setPageCursorKey("settings-back") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(settingsBack)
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
                maximumLineCount: 4
                elide: Text.ElideRight
              }

              Text {
                visible: !!root.vpn && root.vpn.errorHint !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn ? root.vpn.errorHint : ""
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  id: settingsErrorAction
                  Layout.fillWidth: true
                  visible: !!root.vpn && root.vpn.errorAction !== ""
                  text: root.vpn ? root.vpn.errorActionLabel : ""
                  iconText: "󰁔"
                  foreground: root.urgent
                  accent: root.urgent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "settings-error-action"
                  onHovered: function(on) { if (on) root.setPageCursorKey("settings-error-action") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(settingsErrorAction)
                  onClicked: root.runErrorAction()
                  CursorRing { active: settingsErrorAction.hasCursor }
                }

                Button {
                  id: settingsDismiss
                  Layout.fillWidth: true
                  visible: !!root.vpn && root.vpn.lastError !== ""
                  text: root.t("vpn.dismiss", "Dismiss")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "settings-dismiss"
                  onHovered: function(on) { if (on) root.setPageCursorKey("settings-dismiss") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(settingsDismiss)
                  onClicked: if (root.vpn) root.vpn.dismissError()
                  CursorRing { active: settingsDismiss.hasCursor }
                }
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
                  id: settingsRefresh
                  iconText: "󰑐"
                  tooltipText: root.t("vpn.refreshAll", "Refresh all")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  enabled: !!root.vpn && root.vpn.profiles.length > 0 && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "settings-refresh"
                  Layout.alignment: Qt.AlignVCenter
                  onHovered: function(on) { if (on) root.setPageCursorKey("settings-refresh") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(settingsRefresh)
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
                    readonly property string cursorKey: "settings-profile:" + String(modelData.id || "")
                    hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
                    current: isActive
                    foreground: root.foreground
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(profileRow)

                    MouseArea {
                      anchors.fill: parent
                      hoverEnabled: true
                      cursorShape: Qt.PointingHandCursor
                      onContainsMouseChanged: {
                        if (containsMouse) {
                          root.hoveredProfile = modelData.id
                          root.setPageCursorKey(profileRow.cursorKey)
                        } else if (root.hoveredProfile === modelData.id) {
                          root.hoveredProfile = ""
                        }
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
                        iconText: "󰒓"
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
                id: settingsAdd
                width: parent.width
                text: root.vpn && root.vpn.adding
                  ? root.t("vpn.adding", "Adding…")
                  : root.t("vpn.addProfile", "Add profile")
                iconText: "󰐕"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                hasCursor: root.cursorActive && root.pageCursorKey === "settings-add"
                onHovered: function(on) { if (on) root.setPageCursorKey("settings-add") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(settingsAdd)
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
                hasCursor: root.cursorActive && root.pageCursorKey === "settings-routing"
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingSettingsRow)

                MouseArea {
                  anchors.fill: parent
                  enabled: !!root.vpn && root.vpn.profiles.length > 0 && !root.vpn.busy
                  hoverEnabled: true
                  cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                  onContainsMouseChanged: if (containsMouse) root.setPageCursorKey("settings-routing")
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
                    color: root.vpn && root.vpn.routingError !== "" ? root.urgent : root.dim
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

              CursorSurface {
                id: dnsSettingsRow
                width: parent.width
                implicitHeight: Math.max(Style.space(44), dnsSettingsContent.implicitHeight + Style.space(12))
                foreground: root.foreground
                hasCursor: root.cursorActive && root.pageCursorKey === "settings-dns"
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsSettingsRow)

                MouseArea {
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onContainsMouseChanged: if (containsMouse) root.setPageCursorKey("settings-dns")
                  onClicked: root.openDnsPage()
                }

                RowLayout {
                  id: dnsSettingsContent
                  anchors.left: parent.left
                  anchors.leftMargin: Style.space(10)
                  anchors.right: parent.right
                  anchors.rightMargin: Style.space(6)
                  anchors.verticalCenter: parent.verticalCenter
                  spacing: Style.space(8)

                  Text {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    text: root.t("vpn.dns", "DNS")
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    elide: Text.ElideRight
                    Layout.alignment: Qt.AlignVCenter
                  }

                  Text {
                    textFormat: Text.PlainText
                    text: Model.dnsSummary(root.dnsStateValue(), root.t)
                    color: root.dnsStateValue().warning ? root.urgent : root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    elide: Text.ElideRight
                    Layout.maximumWidth: Math.max(0, dnsSettingsContent.width * 0.55)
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
                id: settingsAuto
                width: parent.width
                label: root.t("vpn.connectAutomatically", "Connect automatically")
                checked: !!root.vpn && root.vpn.settingsState.connect_on_login === true
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                opacity: root.vpn && root.vpn.busy ? 0.6 : 1
                hasCursor: root.cursorActive && root.pageCursorKey === "settings-auto"
                onHovered: function(on) { if (on) root.setPageCursorKey("settings-auto") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(settingsAuto)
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
              hasCursor: root.cursorActive && root.pageCursorKey === "settings-advanced"
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedRow)

              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onContainsMouseChanged: if (containsMouse) root.setPageCursorKey("settings-advanced")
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
          ScrollBar.vertical: PanelScrollBar { flick: routingFlick }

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
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-back"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-back") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingBack)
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
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignRight
                width: Math.max(0, parent.width - routingBack.implicitWidth - Style.space(12))
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              id: routingErrorCard
              width: parent.width
              spacing: Style.space(6)
              visible: !!root.vpn && root.vpn.lastError !== ""

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn ? root.vpn.errorText : ""
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                maximumLineCount: 4
                elide: Text.ElideRight
              }

              Text {
                visible: !!root.vpn && root.vpn.errorHint !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn ? root.vpn.errorHint : ""
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  id: routingErrorAction
                  Layout.fillWidth: true
                  visible: !!root.vpn && root.vpn.errorAction !== ""
                  text: root.vpn ? root.vpn.errorActionLabel : ""
                  iconText: "󰁔"
                  foreground: root.urgent
                  accent: root.urgent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-error-action"
                  onHovered: function(on) { if (on) root.setPageCursorKey("routing-error-action") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingErrorAction)
                  onClicked: root.runErrorAction()
                  CursorRing { active: routingErrorAction.hasCursor }
                }

                Button {
                  id: routingErrorDismiss
                  Layout.fillWidth: true
                  text: root.t("vpn.dismiss", "Dismiss")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-error-dismiss"
                  onHovered: function(on) { if (on) root.setPageCursorKey("routing-error-dismiss") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingErrorDismiss)
                  onClicked: if (root.vpn) root.vpn.dismissError()
                  CursorRing { active: routingErrorDismiss.hasCursor }
                }
              }
            }

            PanelSectionHeader {
              text: root.t("vpn.routingSourceTitle", "Where rules come from").toUpperCase()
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
                  readonly property string cursorKey: "routing-profile:" + String(modelData.id || "")
                  hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
                  current: root.routingOptionSelected(modelData.id)
                  foreground: root.foreground
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingOption)

                  MouseArea {
                    anchors.fill: parent
                    enabled: !!root.vpn && !root.vpn.busy
                    hoverEnabled: true
                    cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onContainsMouseChanged: if (containsMouse) root.setPageCursorKey(routingOption.cursorKey)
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
                      visible: !modelData.provider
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

            Text {
              visible: !!root.vpn && root.vpn.routingProviderAvailable
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingPolicyNote",
                "Policies below use Omahomo routing and turn off the profile's own rules and DNS. Profile rules bring them back.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            PanelSeparator { foreground: root.foreground }

            PanelSectionHeader {
              text: root.t("vpn.routingAddProfile", "Add routing profile").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              TextField {
                id: routingField
                maximumLength: 4096
                Layout.fillWidth: true
                Layout.fillHeight: true
                text: root.routingDraft
                placeholderText: root.t("vpn.routingAddPlaceholder", "https://… (mihomo YAML)")
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-link"
                onTextChanged: root.routingDraft = text
                Keys.onEscapePressed: function(event) {
                  root.leavePageField("routing-link", routingField)
                  event.accepted = true
                }
                Keys.onReturnPressed: function(event) {
                  root.addRoutingDraft()
                  event.accepted = true
                }
              }

              Button {
                id: routingAdd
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
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-add"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-add") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingAdd)
                onClicked: root.addRoutingDraft()
              }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingAddHint", "Paste an HTTPS link to native mihomo YAML, or create a profile.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Button {
              id: routingCreate
              width: parent.width
              text: root.t("vpn.routingCreate", "Create a YAML profile")
              iconText: "󰐕"
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              bordered: true
              enabled: !!root.vpn && !root.vpn.busy
              opacity: enabled ? 1 : 0.55
              hasCursor: root.cursorActive && root.pageCursorKey === "routing-create"
              onHovered: function(on) { if (on) root.setPageCursorKey("routing-create") }
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingCreate)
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
          ScrollBar.vertical: PanelScrollBar { flick: routingDetailsFlick }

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
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-back"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-back") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailsBack)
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

            Text {
              visible: root.routingDetailError() !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingDetailError()
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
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
                visible: root.routingOptionSelected(root.routingDetailId) && !root.routingDetailLoading()
                textFormat: Text.PlainText
                text: root.t("vpn.routingSelected", "Selected")
                color: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                Layout.alignment: Qt.AlignVCenter
              }
            }

            // Background update of the YAML document itself.  Rule-set
            // intervals are separate and belong to mihomo.
            Column {
              visible: root.routingDetailUrl() !== "" && !root.routingDetailLoading()
              width: parent.width
              spacing: Style.space(6)

              Toggle {
                id: routingAutoToggle
                width: parent.width
                label: root.t("vpn.routingAutoUpdate", "Update this profile automatically")
                checked: root.routingDetailAutoUpdate()
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-auto"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-auto") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingAutoToggle)
                onClicked: root.setRoutingAuto(!root.routingDetailAutoUpdate())
              }

              RowLayout {
                visible: root.routingDetailAutoUpdate()
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: routingAutoIntervalField
                  maximumLength: 3
                  Layout.preferredWidth: Style.space(76)
                  Layout.fillHeight: true
                  text: root.routingAutoIntervalDraft
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: TextInput.AlignHCenter
                  verticalPadding: Style.space(7)
                  validator: IntValidator { bottom: 1; top: 168 }
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-auto-interval"
                  onTextChanged: root.routingAutoIntervalDraft = text
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("routing-detail-auto-interval", routingAutoIntervalField)
                    event.accepted = true
                  }
                  Keys.onReturnPressed: root.applyRoutingInterval()
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.hours", "h")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  Layout.alignment: Qt.AlignVCenter
                }

                Button {
                  id: routingAutoIntervalApply
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.vpn && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-auto-apply"
                  onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-auto-apply") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingAutoIntervalApply)
                  onClicked: root.applyRoutingInterval()
                }

                Item { Layout.fillWidth: true; implicitHeight: 1 }
              }

              Text {
                visible: root.routingAutoNotice !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingAutoNotice
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingAutoCheckedLine()
                  + (root.routingAutoNextLine() !== "" ? " · " + root.routingAutoNextLine() : "")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingAutoHint", "This refreshes the YAML profile. Rule sets are refreshed by mihomo on their own interval.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            Text {
              visible: !root.routingDetailLoading()
                && root.routingDetailCurrent() !== null
                && !root.routingOptionSelected(root.routingDetailId)
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingPickHint", "Select this profile in the routing list to use it.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            RoutingSection {
              id: routingDetailRulesSection
              title: root.t("vpn.routingRules", "Rules")
              count: root.routingDetailRuleMeta().length
              expanded: root.routingDetailRulesOpen
              cursorKey: "routing-detail-section:rules"
              hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
              onToggled: root.toggleRoutingDetailSection("rules")
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailRulesSection)

              Column {
                width: parent.width
                spacing: Style.space(6)

                Flow {
                  width: parent.width
                  spacing: Style.space(4)

                  Repeater {
                    model: root.routingRuleFilters()

                    delegate: Button {
                      id: routingFilterButton
                      required property var modelData
                      readonly property string filterKey: String(modelData.key || "all")
                      text: String(modelData.label || "") + " " + String(modelData.count || 0)
                      foreground: root.foreground
                      fontFamily: root.fontFamily
                      fontSize: Style.font.caption
                      verticalPadding: Style.space(4)
                      horizontalPadding: Style.space(5)
                      bordered: true
                      selected: root.routingRuleFilter === filterKey
                      hasCursor: root.cursorActive && root.pageCursorKey === "routing-rule-filter:" + filterKey
                      onHovered: function(on) {
                        if (on) root.setPageCursorKey("routing-rule-filter:" + filterKey)
                      }
                      onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingFilterButton)
                      onClicked: root.setRoutingRuleFilter(filterKey)
                    }
                  }
                }

                Repeater {
                  model: root.routingDetailRuleRows()

                  delegate: Column {
                    required property var modelData
                    readonly property string caption: {
                      var parts = []
                      if (String(modelData.provider_behavior || "") !== "")
                        parts.push(String(modelData.provider_behavior))
                      if (Array.isArray(modelData.options) && modelData.options.length > 0)
                        parts.push(modelData.options.join(", "))
                      return parts.join(" · ")
                    }
                    width: parent ? parent.width : 0
                    spacing: Style.space(1)

                    RowLayout {
                      width: parent.width
                      spacing: Style.space(6)

                      Text {
                        Layout.preferredWidth: Style.space(82)
                        textFormat: Text.PlainText
                        text: root.routingRuleType(modelData.type)
                        color: root.accent
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        font.bold: true
                        elide: Text.ElideRight
                      }

                      Text {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        text: String(modelData.payload || "")
                          || root.t("vpn.routingRuleMatch", "everything else")
                        color: root.foreground
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        elide: Text.ElideRight
                      }

                      Text {
                        Layout.maximumWidth: Style.space(132)
                        textFormat: Text.PlainText
                        text: String(modelData.target || "")
                        color: root.routingTargetColor(modelData.target)
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        font.bold: true
                        elide: Text.ElideLeft
                        horizontalAlignment: Text.AlignRight
                      }
                    }

                    Text {
                      visible: caption !== ""
                      width: parent.width
                      textFormat: Text.PlainText
                      text: caption
                      color: root.dim
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      elide: Text.ElideRight
                    }
                  }
                }

                Button {
                  id: routingDetailRulesMore
                  visible: root.routingDetailRuleTotal() > root.routingDetailRuleRows().length
                  width: parent.width
                  text: root.t("vpn.routingRulesMore", "Show more")
                    + " (" + String(root.routingDetailRuleRows().length)
                    + " / " + String(root.routingDetailRuleTotal()) + ")"
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-rules-more"
                  onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-rules-more") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailRulesMore)
                  onClicked: root.showMoreRoutingRules()
                }

                Text {
                  visible: root.routingDetailRuleRows().length === 0
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingNoRules", "No rules in this filter")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }
              }
            }

            // Rule providers
            RoutingSection {
              id: routingDetailProvidersSection
              visible: root.routingDetailProviders().length > 0
              title: root.t("vpn.routingRuleSets", "Rule sets")
              count: root.routingDetailProviders().length
              detail: root.routingDetailRulesetsLine()
              expanded: root.routingDetailProvidersOpen
              cursorKey: "routing-detail-section:providers"
              hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
              onToggled: root.toggleRoutingDetailSection("providers")
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailProvidersSection)

              Column {
                width: parent.width
                spacing: Style.space(8)

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingRuleSetsHint",
                    "MRS is a compact mihomo set: domain matches domains, ipcidr matches subnets, classical can mix rules.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                Repeater {
                  model: root.routingDetailProviders()

                  delegate: Column {
                    required property var modelData
                    width: parent ? parent.width : 0
                    spacing: Style.space(2)

                    RowLayout {
                      width: parent.width
                      spacing: Style.space(6)

                      Text {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        text: String(modelData.name || "")
                        color: root.foreground
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        font.bold: true
                        elide: Text.ElideRight
                      }

                      Text {
                        Layout.preferredWidth: Style.space(150)
                        textFormat: Text.PlainText
                        text: root.routingDetailProviderLine(modelData)
                        color: root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignRight
                      }
                    }

                    RowLayout {
                      width: parent.width
                      spacing: Style.space(6)

                      Text {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        text: root.routingProviderSource(modelData)
                        color: root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        elide: Text.ElideMiddle
                      }

                      Text {
                        textFormat: Text.PlainText
                        text: root.routingProviderStatus(modelData)
                        color: modelData.stale && root.routingDetailProvidersSelected()
                          ? root.urgent : root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        elide: Text.ElideRight
                      }
                    }
                  }
                }

                Text {
                  visible: !root.routingDetailProvidersSelected()
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingProvidersNeedSelection",
                    "Select this profile to refresh its rule sets.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                Button {
                  id: routingDetailProvidersRefresh
                  width: parent.width
                  text: root.t("vpn.routingRefreshProviders", "Refresh rule sets")
                  iconText: "󰑓"
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  enabled: !!root.vpn && !root.vpn.busy && root.routingDetailProvidersSelected()
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-providers-refresh"
                  onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-providers-refresh") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailProvidersRefresh)
                  onClicked: if (root.vpn) root.vpn.refreshRoutingProviders(root.routingDetailId)
                }
              }
            }

            // Proxy groups
            RoutingSection {
              id: routingDetailGroupsSection
              visible: root.routingDetailGroups().length > 0
              title: root.t("vpn.routingGroups", "Proxy groups")
              count: root.routingDetailGroups().length
              detail: root.t("vpn.routingGroupsAppOwned", "PROXY and AUTO are managed by Omahomo")
              expanded: root.routingDetailGroupsOpen
              cursorKey: "routing-detail-section:groups"
              hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
              onToggled: root.toggleRoutingDetailSection("groups")
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailGroupsSection)

              Column {
                width: parent.width
                spacing: Style.space(6)

                Repeater {
                  model: root.routingDetailGroups()

                  delegate: Column {
                    required property var modelData
                    width: parent ? parent.width : 0
                    spacing: Style.space(1)

                    Text {
                      width: parent.width
                      textFormat: Text.PlainText
                      text: String(modelData.name || "")
                      color: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.bodySmall
                      font.bold: true
                      elide: Text.ElideRight
                    }

                    Text {
                      width: parent.width
                      textFormat: Text.PlainText
                      text: root.routingGroupLine(modelData)
                      color: root.dim
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: Text.Wrap
                    }

                    Text {
                      visible: root.routingGroupTargets(modelData) !== ""
                      width: parent.width
                      textFormat: Text.PlainText
                      text: root.routingGroupTargets(modelData)
                      color: root.accent
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      elide: Text.ElideRight
                    }
                  }
                }

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingGroupsHint",
                    "These groups come from the profile. PROXY and AUTO are added by Omahomo and are not listed here.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            // Configuration blocks: what the YAML asks for and what Omahomo
            // actually lets it control.
            RoutingSection {
              id: routingDetailConfigSection
              visible: root.routingDetailConfigBlocks().length > 0
              title: root.t("vpn.routingConfig", "Config")
              count: root.routingDetailConfigBlocks().length
              detail: root.routingConfigSummary()
              expanded: root.routingDetailConfigOpen
              cursorKey: "routing-detail-section:config"
              hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
              onToggled: root.toggleRoutingDetailSection("config")
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailConfigSection)

              Column {
                width: parent.width
                spacing: Style.space(8)

                Repeater {
                  model: ["used", "managed", "other"]

                  delegate: Column {
                    required property string modelData
                    readonly property var statusRows: root.routingConfigRows(modelData)
                    width: parent ? parent.width : 0
                    spacing: Style.space(3)
                    visible: statusRows.length > 0

                    Text {
                      width: parent.width
                      textFormat: Text.PlainText
                      text: root.routingConfigLabel(modelData).toUpperCase()
                      color: modelData === "used" ? root.accent : root.dim
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      font.bold: true
                    }

                    Repeater {
                      model: statusRows

                      delegate: Column {
                        required property var modelData
                        width: parent ? parent.width : 0
                        spacing: Style.space(1)

                        RowLayout {
                          width: parent.width
                          spacing: Style.space(6)

                          Text {
                            Layout.fillWidth: true
                            textFormat: Text.PlainText
                            text: String(modelData.key || "")
                            color: root.foreground
                            font.family: root.fontFamily
                            font.pixelSize: Style.font.bodySmall
                            elide: Text.ElideRight
                          }

                          Text {
                            visible: String(modelData.summary || "") !== ""
                            textFormat: Text.PlainText
                            text: String(modelData.summary || "")
                            color: root.dim
                            font.family: root.fontFamily
                            font.pixelSize: Style.font.caption
                            elide: Text.ElideRight
                          }
                        }

                        Text {
                          width: parent.width
                          textFormat: Text.PlainText
                          text: root.routingConfigReason(modelData.reason)
                          color: root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                          wrapMode: Text.Wrap
                        }
                      }
                    }
                  }
                }

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.routingConfigHint",
                    "Only rules, groups and rule sets are applied. DNS, hosts, ports and TUN are set by Omahomo; DNS has its own page.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            PanelSeparator {
              foreground: root.foreground
              visible: !root.routingDetailLoading()
                && (root.routingDetailEditable() || root.routingDetailUrl() !== ""
                  || !root.routingDetailBuiltin())
            }

            Column {
              visible: root.routingRenameOpen
              width: parent.width
              spacing: Style.space(6)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingRenameHint", "The source and YAML stay unchanged.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              TextField {
                id: routingRenameField
                maximumLength: 120
                width: parent.width
                text: root.routingRenameDraft
                placeholderText: root.t("vpn.routingNamePlaceholder", "Profile name")
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-rename-field"
                onTextChanged: {
                  root.routingRenameDraft = text
                  root.routingRenameError = ""
                }
                Keys.onEscapePressed: function(event) {
                  root.closeRoutingRename()
                  event.accepted = true
                }
                Keys.onReturnPressed: function(event) {
                  root.saveRoutingRename()
                  event.accepted = true
                }
              }

              Text {
                visible: root.routingRenameError !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingRenameError
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  id: routingRenameSave
                  Layout.fillWidth: true
                  text: root.t("vpn.save", "Save")
                  foreground: root.accent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  enabled: !!root.vpn && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-rename-save"
                  onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-rename-save") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingRenameSave)
                  onClicked: root.saveRoutingRename()
                }

                Button {
                  id: routingRenameCancel
                  Layout.fillWidth: true
                  text: root.t("vpn.cancel", "Cancel")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-rename-cancel"
                  onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-rename-cancel") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingRenameCancel)
                  onClicked: root.closeRoutingRename()
                }
              }
            }

            RowLayout {
              visible: !root.routingRenameOpen
              width: parent.width
              spacing: Style.space(6)

              Button {
                id: routingDetailEdit
                visible: !root.routingDetailDeletePrompt && root.routingDetailEditable()
                  && !root.routingDetailLoading()
                Layout.fillWidth: true
                text: root.t("vpn.routingEdit", "Edit")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-edit"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-edit") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailEdit)
                onClicked: root.openRoutingEditor(root.routingDetailId)
              }

              Button {
                id: routingDetailReset
                visible: !root.routingDetailDeletePrompt && root.routingDetailBuiltin()
                  && root.routingDetailCustomized() && !root.routingDetailLoading()
                Layout.fillWidth: true
                text: root.t("vpn.routingReset", "Reset")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: !!root.vpn && !root.vpn.busy
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-reset"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-reset") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailReset)
                onClicked: if (root.vpn) root.vpn.resetRouting(root.routingDetailId)
              }

              Button {
                id: routingDetailRename
                visible: !root.routingDetailDeletePrompt && !root.routingDetailBuiltin()
                  && root.routingDetailCurrent() !== null && !root.routingDetailLoading()
                Layout.fillWidth: true
                text: root.t("vpn.routingRename", "Rename")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-rename"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-rename") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailRename)
                onClicked: root.openRoutingRename()
              }

              Button {
                id: routingDetailRefresh
                visible: !root.routingDetailDeletePrompt && root.routingDetailUrl() !== ""
                  && !root.routingDetailLoading()
                Layout.fillWidth: true
                text: root.t("vpn.routingRefresh", "Refresh from source")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: !!root.vpn && !root.vpn.busy
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-refresh"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-refresh") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailRefresh)
                onClicked: if (root.vpn) root.vpn.refreshRouting(root.routingDetailId)
              }

              Button {
                id: routingDetailDelete
                visible: !root.routingDetailDeletePrompt && !root.routingDetailBuiltin()
                  && !root.routingDetailLoading()
                Layout.fillWidth: true
                text: root.t("vpn.routingDelete", "Delete")
                foreground: root.urgent
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-delete"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-delete") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailDelete)
                onClicked: {
                  root.routingDetailDeletePrompt = true
                  root.pageCursorKey = "routing-detail-remove"
                }
              }

              Button {
                id: routingDetailRemove
                visible: root.routingDetailDeletePrompt
                Layout.fillWidth: true
                text: root.t("vpn.routingDeleteConfirm", "Delete profile")
                foreground: root.urgent
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-remove"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-remove") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailRemove)
                onClicked: root.deleteRoutingDetail()
              }

              Button {
                id: routingDetailKeep
                visible: root.routingDetailDeletePrompt
                Layout.fillWidth: true
                text: root.t("vpn.cancel", "Cancel")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "routing-detail-keep"
                onHovered: function(on) { if (on) root.setPageCursorKey("routing-detail-keep") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingDetailKeep)
                onClicked: {
                  root.routingDetailDeletePrompt = false
                  root.pageCursorKey = "routing-detail-delete"
                }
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
          ScrollBar.vertical: PanelScrollBar { flick: routingEditorFlick }

          Column {
            id: routingEditorColumn
            width: routingEditorFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(routingEditorCancel.implicitHeight, routingEditorSave.implicitHeight)

              Button {
                id: routingEditorCancel
                text: root.t("vpn.cancel", "Cancel")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-cancel"
                onHovered: function(on) { if (on) root.setPageCursorKey("editor-cancel") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingEditorCancel)
                onClicked: root.closeRoutingEditor()
              }

              Button {
                id: routingEditorSave
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: root.t("vpn.save", "Save")
                foreground: root.accent
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: !!root.vpn && !root.vpn.busy
                opacity: enabled ? 1 : 0.55
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-save"
                onHovered: function(on) { if (on) root.setPageCursorKey("editor-save") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingEditorSave)
                onClicked: root.saveRoutingEditor()
              }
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

            TextField {
              id: routingEditNameField
              maximumLength: 120
              width: parent.width
              text: root.routingEditName
              placeholderText: root.t("vpn.routingNamePlaceholder", "Profile name")
              foreground: root.foreground
              accent: root.accent
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              hasCursor: root.cursorActive && root.pageCursorKey === "editor-name"
              onTextChanged: {
                root.routingEditName = text
                root.routingEditError = ""
              }
              Keys.onEscapePressed: function(event) {
                root.leavePageField("editor-name", routingEditNameField)
                event.accepted = true
              }
              Keys.onReturnPressed: root.saveRoutingEditor()
            }

            Text {
              visible: root.routingEditSource !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingEditSource
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              elide: Text.ElideMiddle
            }

            Column {
              visible: root.routingEditId === ""
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.routingTemplate", "START FROM").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Repeater {
                  model: [
                    { key: "global" },
                    { key: "rule-sets" },
                    { key: "empty" }
                  ]

                  delegate: Button {
                    id: routingTemplateButton
                    required property var modelData
                    readonly property string templateKey: String(modelData.key || "global")
                    Layout.fillWidth: true
                    text: templateKey === "global"
                      ? root.t("vpn.routingTemplateGlobal", "Global")
                      : (templateKey === "rule-sets"
                        ? root.t("vpn.routingTemplateRuleSets", "Rule sets")
                        : root.t("vpn.routingTemplateEmpty", "Empty"))
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.caption
                    verticalPadding: Style.space(6)
                    horizontalPadding: Style.space(3)
                    bordered: true
                    hasCursor: root.cursorActive && root.pageCursorKey === "editor-template:" + templateKey
                    onHovered: function(on) {
                      if (on) root.setPageCursorKey("editor-template:" + templateKey)
                    }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingTemplateButton)
                    onClicked: root.applyRoutingTemplate(templateKey)
                  }
                }
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingTemplateHint", "The template replaces the current YAML.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            PanelSeparator { foreground: root.foreground }

            PanelSectionHeader {
              text: root.t("vpn.routingYamlTitle", "MIHOMO YAML")
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingEditorHint",
                "Native mihomo routing: rules, proxy-groups, rule-providers. DNS and hosts are ignored; Check YAML does not save.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Button {
                id: routingQuickToggle
                Layout.fillWidth: true
                text: root.routingQuickOpen
                  ? root.t("vpn.routingQuickHide", "Hide")
                  : root.t("vpn.routingQuickOpen", "Add a rule")
                iconText: root.routingQuickOpen ? "󰅃" : "󰐕"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-quick-toggle"
                onHovered: function(on) { if (on) root.setPageCursorKey("editor-quick-toggle") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingQuickToggle)
                onClicked: root.toggleRoutingQuick()
              }

              Button {
                id: routingFormatButton
                Layout.fillWidth: true
                text: root.t("vpn.routingFormat", "Format rules")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: root.routingEditYaml !== ""
                opacity: enabled ? 1 : 0.55
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-format"
                onHovered: function(on) { if (on) root.setPageCursorKey("editor-format") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingFormatButton)
                onClicked: root.formatRoutingYaml()
              }
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Button {
                id: routingProviderToggle
                Layout.fillWidth: true
                text: root.routingProviderOpen
                  ? root.t("vpn.routingQuickHide", "Hide")
                  : root.t("vpn.routingAddRuleSet", "Add a rule set")
                iconText: root.routingProviderOpen ? "󰅃" : "󰐕"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-toggle"
                onHovered: function(on) { if (on) root.setPageCursorKey("editor-provider-toggle") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingProviderToggle)
                onClicked: {
                  if (root.routingProviderOpen) root.closeRoutingProviderForm()
                  else root.openRoutingProviderForm()
                }
              }

              Button {
                id: routingCheckButton
                Layout.fillWidth: true
                text: root.routingCheckRunning
                  ? root.t("vpn.checking", "Checking…")
                  : root.t("vpn.routingCheck", "Check YAML")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: !root.routingCheckRunning
                opacity: enabled ? 1 : 0.55
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-check"
                onHovered: function(on) { if (on) root.setPageCursorKey("editor-check") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingCheckButton)
                onClicked: root.checkRoutingDraft()
              }
            }

            Text {
              visible: root.routingCheckNotice !== "" || root.routingCheckError !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingCheckError !== "" ? root.routingCheckError : root.routingCheckNotice
              color: root.routingCheckError !== "" ? root.urgent : root.accent
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Text {
              visible: root.routingProviderNotice !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.routingProviderNotice
              color: root.accent
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Column {
              visible: root.routingProviderOpen
              width: parent.width
              spacing: Style.space(6)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingRuleSetHint",
                  "Use the rule-set URL from the provider. MRS is compact; domain = domains, ipcidr = subnets, classical = mixed rules.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              TextField {
                id: routingProviderNameField
                maximumLength: 64
                width: parent.width
                text: root.routingProviderName
                placeholderText: root.t("vpn.routingProviderName", "Rule-set name, e.g. ads")
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-name"
                onTextChanged: {
                  root.routingProviderName = text
                  root.routingProviderError = ""
                }
                Keys.onEscapePressed: function(event) {
                  root.leavePageField("editor-provider-name", routingProviderNameField)
                  event.accepted = true
                }
              }

              TextField {
                id: routingProviderUrlField
                maximumLength: 2048
                width: parent.width
                text: root.routingProviderUrl
                placeholderText: root.t("vpn.routingProviderUrl", "https://…/rules.mrs")
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-url"
                onTextChanged: {
                  root.routingProviderUrl = text
                  root.routingProviderError = ""
                  root.suggestRoutingProviderFormat()
                }
                Keys.onEscapePressed: function(event) {
                  root.leavePageField("editor-provider-url", routingProviderUrlField)
                  event.accepted = true
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(4)

                Repeater {
                  model: [
                    { key: "domain", label: "Domain" },
                    { key: "ipcidr", label: "IP" },
                    { key: "classical", label: "Classical" }
                  ]

                  delegate: Button {
                    id: routingBehaviorButton
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.label
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.caption
                    verticalPadding: Style.space(5)
                    horizontalPadding: Style.space(2)
                    bordered: true
                    selected: root.routingProviderBehavior === modelData.key
                    hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-behavior:" + modelData.key
                    onHovered: function(on) {
                      if (on) root.setPageCursorKey("editor-provider-behavior:" + modelData.key)
                    }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingBehaviorButton)
                    onClicked: {
                      root.routingProviderBehavior = modelData.key
                      root.routingProviderError = ""
                    }
                  }
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(4)

                Repeater {
                  model: ["mrs", "yaml", "text"]

                  delegate: Button {
                    id: routingFormatChoice
                    required property string modelData
                    Layout.fillWidth: true
                    text: modelData.toUpperCase()
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.caption
                    verticalPadding: Style.space(5)
                    horizontalPadding: Style.space(2)
                    bordered: true
                    selected: root.routingProviderFormat === modelData
                    hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-format:" + modelData
                    onHovered: function(on) {
                      if (on) root.setPageCursorKey("editor-provider-format:" + modelData)
                    }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingFormatChoice)
                    onClicked: {
                      root.routingProviderFormat = modelData
                      root.routingProviderError = ""
                    }
                  }
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: routingProviderIntervalField
                  maximumLength: 6
                  Layout.preferredWidth: Style.space(64)
                  Layout.fillHeight: true
                  text: root.routingProviderInterval
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  horizontalAlignment: TextInput.AlignHCenter
                  verticalPadding: Style.space(7)
                  validator: IntValidator { bottom: 1; top: 168 }
                  hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-interval"
                  onTextChanged: {
                    root.routingProviderInterval = text
                    root.routingProviderError = ""
                  }
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("editor-provider-interval", routingProviderIntervalField)
                    event.accepted = true
                  }
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.t("vpn.hours", "h")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  Layout.alignment: Qt.AlignVCenter
                }

                TextField {
                  id: routingProviderTargetField
                  maximumLength: 120
                  Layout.fillWidth: true
                  Layout.fillHeight: true
                  text: root.routingProviderTarget
                  placeholderText: root.t("vpn.routingProviderTarget", "DIRECT, PROXY or a group name")
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-target"
                  onTextChanged: {
                    root.routingProviderTarget = text
                    root.routingProviderError = ""
                  }
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("editor-provider-target", routingProviderTargetField)
                    event.accepted = true
                  }
                  Keys.onReturnPressed: root.addRoutingProvider()
                }
              }

              Text {
                visible: root.routingProviderError !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingProviderError
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  id: routingProviderAdd
                  Layout.fillWidth: true
                  text: root.t("vpn.routingProviderAdd", "Add rule set")
                  foreground: root.accent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-add"
                  onHovered: function(on) { if (on) root.setPageCursorKey("editor-provider-add") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingProviderAdd)
                  onClicked: root.addRoutingProvider()
                }

                Button {
                  id: routingProviderCancel
                  Layout.fillWidth: true
                  text: root.t("vpn.cancel", "Cancel")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "editor-provider-cancel"
                  onHovered: function(on) { if (on) root.setPageCursorKey("editor-provider-cancel") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingProviderCancel)
                  onClicked: root.closeRoutingProviderForm()
                }
              }
            }

            Column {
              visible: root.routingQuickOpen
              width: parent.width
              spacing: Style.space(6)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingQuickHint", "Domain with subdomains, IP or subnet. The new rule is inserted before MATCH.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              TextField {
                id: routingQuickField
                maximumLength: 256
                width: parent.width
                text: root.routingQuickDraft
                placeholderText: root.t("vpn.routingQuickPlaceholder", "example.com or 192.168.1.0/24")
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.pageCursorKey === "editor-quick"
                onTextChanged: {
                  root.routingQuickDraft = text
                  root.routingQuickError = ""
                  root.routingQuickNotice = ""
                }
                Keys.onEscapePressed: function(event) {
                  root.leavePageField("editor-quick", routingQuickField)
                  event.accepted = true
                }
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  id: routingQuickDirect
                  Layout.fillWidth: true
                  text: root.t("vpn.routingQuickDirect", "Direct")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(6)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "editor-quick-direct"
                  onHovered: function(on) { if (on) root.setPageCursorKey("editor-quick-direct") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingQuickDirect)
                  onClicked: root.addRoutingQuick("DIRECT")
                }

                Button {
                  id: routingQuickProxy
                  Layout.fillWidth: true
                  text: root.t("vpn.routingQuickProxy", "Via VPN")
                  foreground: root.accent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(6)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "editor-quick-proxy"
                  onHovered: function(on) { if (on) root.setPageCursorKey("editor-quick-proxy") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingQuickProxy)
                  onClicked: root.addRoutingQuick("PROXY")
                }

                Button {
                  id: routingQuickBlock
                  Layout.fillWidth: true
                  text: root.t("vpn.routingQuickBlock", "Block")
                  foreground: root.urgent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(6)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "editor-quick-block"
                  onHovered: function(on) { if (on) root.setPageCursorKey("editor-quick-block") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(routingQuickBlock)
                  onClicked: root.addRoutingQuick("REJECT")
                }
              }

              Text {
                visible: root.routingQuickError !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingQuickError
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                visible: root.routingQuickNotice !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingQuickNotice
                color: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            BorderSurface {
              width: parent.width
              height: Style.space(420)
              color: "transparent"
              borderSpec: Border.controlSpec(routingEditYamlField.activeFocus ? "focus"
                : (root.cursorActive && root.pageCursorKey === "editor-yaml" ? "hover-cursor" : "normal"), root.foreground, root.accent)
              radius: Style.cornerRadius

              Flickable {
                anchors.fill: parent
                anchors.margins: Style.space(7)
                contentWidth: width
                contentHeight: routingEditYamlField.implicitHeight
                clip: true
                flickableDirection: Flickable.VerticalFlick
                interactive: contentHeight > height

                TextArea {
                  id: routingEditYamlField
                  width: parent.width
                  text: root.routingEditYaml
                  placeholderText: "rules:\n  - MATCH,PROXY"
                  color: root.foreground
                  selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                  selectedTextColor: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: TextArea.NoWrap
                  selectByMouse: true
                  background: null
                  Keys.onPressed: function(event) {
                    if (event.key === Qt.Key_Tab) {
                      routingEditYamlField.insert(routingEditYamlField.cursorPosition, "  ")
                      event.accepted = true
                    } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                      if (event.modifiers & Qt.ShiftModifier) return
                      var pos = routingEditYamlField.cursorPosition
                      var prefix = Model.routingNewlineIndent(routingEditYamlField.text, pos)
                      routingEditYamlField.insert(pos, "\n" + prefix)
                      event.accepted = true
                    }
                  }
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("editor-yaml", routingEditYamlField)
                    event.accepted = true
                  }
                  onTextChanged: {
                    if (text.length > 524288) {
                      text = text.slice(0, 524288)
                      return
                    }
                    root.routingEditYaml = text
                    root.routingEditError = ""
                    root.routingCheckNotice = ""
                    root.routingCheckError = ""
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
          ScrollBar.vertical: PanelScrollBar { flick: advancedFlick }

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
                hasCursor: root.cursorActive && root.pageCursorKey === "advanced-back"
                onHovered: function(on) { if (on) root.setPageCursorKey("advanced-back") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedBack)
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
                  maximumLength: 5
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
                  hasCursor: root.cursorActive && root.pageCursorKey === "advanced-port"
                  onTextChanged: root.portDraft = text
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("advanced-port", portField)
                    event.accepted = true
                  }
                  Keys.onReturnPressed: function(event) {
                    root.applyPort()
                    event.accepted = true
                  }
                }

                Button {
                  id: advancedPortApply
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
                  hasCursor: root.cursorActive && root.pageCursorKey === "advanced-port-apply"
                  onHovered: function(on) { if (on) root.setPageCursorKey("advanced-port-apply") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedPortApply)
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
                    id: tunStackButton
                    required property var modelData
                    readonly property string cursorKey: "advanced-tun:" + String(modelData.key || "")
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
                    hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
                    onHovered: function(on) { if (on) root.setPageCursorKey(cursorKey) }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(tunStackButton)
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
                  maximumLength: 5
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
                  hasCursor: root.cursorActive && root.pageCursorKey === "advanced-mtu"
                  onTextChanged: root.tunMtuDraft = text
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("advanced-mtu", tunMtuField)
                    event.accepted = true
                  }
                  Keys.onReturnPressed: root.applyTunMtu()
                }

                Button {
                  id: advancedMtuApply
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.vpn && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "advanced-mtu-apply"
                  onHovered: function(on) { if (on) root.setPageCursorKey("advanced-mtu-apply") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedMtuApply)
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
                text: root.t("vpn.tunAndIpv6", "TUN and IPv6").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Toggle {
                id: advancedStrict
                width: parent.width
                label: root.t("vpn.strictRoute", "Strict TUN route")
                checked: !root.vpn || root.vpn.settingsState.tun_strict_route !== false
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                hasCursor: root.cursorActive && root.pageCursorKey === "advanced-strict"
                onHovered: function(on) { if (on) root.setPageCursorKey("advanced-strict") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedStrict)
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
                id: advancedIpv6
                width: parent.width
                label: root.t("vpn.ipv6", "IPv6")
                checked: !root.vpn || root.vpn.settingsState.ipv6 !== false
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                hasCursor: root.cursorActive && root.pageCursorKey === "advanced-ipv6"
                onHovered: function(on) { if (on) root.setPageCursorKey("advanced-ipv6") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedIpv6)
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
                id: diagnosticsSection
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
                    id: advancedDoctor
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
                    hasCursor: root.cursorActive && root.pageCursorKey === "advanced-doctor"
                    onHovered: function(on) { if (on) root.setPageCursorKey("advanced-doctor") }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedDoctor)
                    onClicked: if (root.vpn) root.vpn.runDoctor()
                  }

                  Button {
                    id: advancedCopy
                    visible: !!root.vpn && !!root.vpn.doctorResult
                    Layout.fillWidth: true
                    text: root.t("vpn.copyReport", "Copy report")
                    iconText: "󰆏"
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    hasCursor: root.cursorActive && root.pageCursorKey === "advanced-copy"
                    onHovered: function(on) { if (on) root.setPageCursorKey("advanced-copy") }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(advancedCopy)
                    onClicked: if (root.vpn) root.vpn.copyText(root.reportText())
                  }
                }

                Text {
                  visible: !!root.vpn && !!root.vpn.doctorResult
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.doctorSummaryText()
                  color: root.doctorFailureCount() > 0 ? root.urgent : root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                Column {
                  width: parent.width
                  spacing: Style.space(4)
                  visible: !!root.vpn && !!root.vpn.doctorResult

                  Repeater {
                    model: root.vpn && root.vpn.doctorResult && Array.isArray(root.vpn.doctorResult.checks) ? root.vpn.doctorResult.checks : []

                    delegate: Column {
                      id: checkRow
                      required property var modelData
                      width: parent.width
                      spacing: Style.space(1)

                      RowLayout {
                        width: parent.width
                        spacing: Style.space(8)

                        Text {
                          textFormat: Text.PlainText
                          text: root.checkStateText(checkRow.modelData)
                          color: root.checkStateColor(checkRow.modelData)
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                          font.bold: true
                          Layout.preferredWidth: Style.space(34)
                          Layout.alignment: Qt.AlignTop
                        }

                        Text {
                          Layout.fillWidth: true
                          textFormat: Text.PlainText
                          text: root.checkLabel(checkRow.modelData.id)
                          color: root.foreground
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                          elide: Text.ElideRight
                          Layout.alignment: Qt.AlignTop
                        }

                        Text {
                          id: checkDetail
                          textFormat: Text.PlainText
                          text: String(checkRow.modelData.detail || "")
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

                      Text {
                        visible: text !== "" && (root.checkStateName(checkRow.modelData) === "fail"
                          || root.checkStateName(checkRow.modelData) === "warn")
                        width: parent.width - Style.space(42)
                        anchors.right: parent.right
                        textFormat: Text.PlainText
                        text: root.checkHintText(checkRow.modelData)
                        color: root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.caption
                        wrapMode: Text.Wrap
                      }
                    }
                  }
                }
              }

            }
          }
        }

        // ---------- DNS ----------
        Flickable {
          id: dnsFlick
          visible: root.page === 8
          focus: root.page === 8
          width: parent.width + root.scrollReach
          height: visible ? Math.min(dnsColumn.implicitHeight, Style.space(640)) : 0
          contentWidth: width
          contentHeight: dnsColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_PageDown) {
              dnsFlick.contentY = Math.min(
                Math.max(0, dnsFlick.contentHeight - dnsFlick.height),
                dnsFlick.contentY + dnsFlick.height * 0.8
              )
              event.accepted = true
            } else if (event.key === Qt.Key_PageUp) {
              dnsFlick.contentY = Math.max(0, dnsFlick.contentY - dnsFlick.height * 0.8)
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              root.page = 1
              event.accepted = true
            }
          }
          ScrollBar.vertical: PanelScrollBar { flick: dnsFlick }

          Column {
            id: dnsColumn
            width: dnsFlick.width - root.scrollReach
            spacing: Style.space(12)

            Item {
              width: parent.width
              implicitHeight: Math.max(dnsBack.implicitHeight, dnsTitle.implicitHeight)

              Button {
                id: dnsBack
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                hasCursor: root.cursorActive && root.pageCursorKey === "dns-back"
                onHovered: function(on) { if (on) root.setPageCursorKey("dns-back") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsBack)
                onClicked: {
                  root.page = 1
                  root.focusContent()
                }
              }

              Text {
                id: dnsTitle
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: root.t("vpn.dns", "DNS").toUpperCase()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(5)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsEffective", "Effective") + ": " + root.dnsDraftSummary()
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                font.bold: true
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                visible: String(root.dnsData.warning || "") !== "" && !root.dnsDirty
                textFormat: Text.PlainText
                text: Model.dnsWarningText(root.dnsData.warning, root.t)
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.dnsSourceDescription()
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                visible: !!root.vpn && root.vpn.routingSource !== "provider"
                  && String(root.vpn.routingId) === "builtin:lan"
                  && root.dnsEffective() === "managed"
                textFormat: Text.PlainText
                text: root.t("vpn.dnsLanBypassNote",
                  "Bypass LAN resolves every name through the system resolver; DNS via VPN is not used in this mode.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            PanelSectionHeader {
              text: root.t("vpn.dnsSource", "Source").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(4)

              Repeater {
                model: [
                  { key: "auto", label: root.t("vpn.dnsSourceAuto", "Auto") },
                  { key: "managed", label: root.t("vpn.dnsSourceManaged", "Omahomo") },
                  { key: "system", label: root.t("vpn.dnsSourceSystem", "System") }
                ]

                delegate: Button {
                  id: dnsSourceButton
                  required property var modelData
                  readonly property string cursorKey: "dns-source:" + String(modelData.key || "")
                  Layout.fillWidth: true
                  text: modelData.label
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(6)
                  horizontalPadding: Style.space(2)
                  bordered: true
                  selected: root.dnsModeDraft === modelData.key
                  hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
                  onHovered: function(on) { if (on) root.setPageCursorKey(cursorKey) }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsSourceButton)
                  onClicked: root.dnsSetMode(modelData.key)
                }
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(6)
              visible: root.dnsProfileVisible()

              PanelSectionHeader {
                text: root.t("vpn.dnsProfileTitle", "Profile DNS").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsProfileReadOnly", "This profile owns these values. Edit the profile to change them.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsProfileRequiresRulesNote",
                  "Profile DNS is used only while Profile rules are active.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsViaVpn", "Via VPN") + ": "
                  + root.dnsListText(root.dnsProfileData.remote)
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsDirect", "Direct") + ": "
                  + root.dnsListText(root.dnsProfileData.direct)
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            Column {
              width: parent.width
              spacing: Style.space(6)
              visible: root.dnsSystemVisible()

              PanelSectionHeader {
                text: root.t("vpn.dnsSystemTitle", "System DNS").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsSystemHint", "Use the operating system resolver. TUN continues to capture traffic, but DNS is no longer hijacked.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsSystemOmarchy", "Change the system resolver in Omarchy's Network panel (omarchy dns).")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            Column {
              width: parent.width
              spacing: Style.space(10)
              visible: root.dnsFormVisible()

              PanelSectionHeader {
                text: root.t("vpn.dnsViaVpn", "DNS via VPN").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsViaVpnHint", "Resolves sites that leave through the VPN. Queries go through the selected group.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Flow {
                width: parent.width
                spacing: Style.space(4)

                Repeater {
                  model: Model.dnsPresets("remote", root.t)

                  delegate: Button {
                    id: dnsRemotePreset
                    required property var modelData
                    readonly property string cursorKey: "dns-remote-preset:" + String(modelData.key || "")
                    text: modelData.label
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.caption
                    verticalPadding: Style.space(5)
                    horizontalPadding: Style.space(8)
                    bordered: true
                    selected: Model.dnsPresetFor("remote", Model.dnsSplitServers(root.dnsRemoteDraft)) === modelData.key
                    hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
                    onHovered: function(on) { if (on) root.setPageCursorKey(cursorKey) }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsRemotePreset)
                    onClicked: root.dnsSetPreset("remote", modelData.key)
                  }
                }
              }

              TextField {
                id: dnsRemoteField
                maximumLength: 2048
                width: parent.width
                text: root.dnsRemoteDraft
                placeholderText: "https://cloudflare-dns.com/dns-query"
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.pageCursorKey === "dns-remote"
                onTextChanged: {
                  if (text !== root.dnsRemoteDraft) {
                    root.dnsRemoteDraft = text
                    root.dnsMarkDirty()
                  }
                }
                Keys.onEscapePressed: function(event) {
                  root.leavePageField("dns-remote", dnsRemoteField)
                  event.accepted = true
                }
              }

              PanelSectionHeader {
                text: root.t("vpn.dnsDirect", "Direct DNS").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.dnsDirectHint", "Resolves destinations that stay outside the VPN. System uses the operating system resolver.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Flow {
                width: parent.width
                spacing: Style.space(4)

                Repeater {
                  model: Model.dnsPresets("direct", root.t)

                  delegate: Button {
                    id: dnsDirectPreset
                    required property var modelData
                    readonly property string cursorKey: "dns-direct-preset:" + String(modelData.key || "")
                    text: modelData.label
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.caption
                    verticalPadding: Style.space(5)
                    horizontalPadding: Style.space(8)
                    bordered: true
                    selected: Model.dnsPresetFor("direct", Model.dnsSplitServers(root.dnsDirectDraft)) === modelData.key
                    hasCursor: root.cursorActive && root.pageCursorKey === cursorKey
                    onHovered: function(on) { if (on) root.setPageCursorKey(cursorKey) }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsDirectPreset)
                    onClicked: root.dnsSetPreset("direct", modelData.key)
                  }
                }
              }

              TextField {
                id: dnsDirectField
                maximumLength: 2048
                width: parent.width
                text: root.dnsDirectDraft
                placeholderText: "system"
                foreground: root.foreground
                accent: root.accent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                hasCursor: root.cursorActive && root.pageCursorKey === "dns-direct"
                onTextChanged: {
                  if (text !== root.dnsDirectDraft) {
                    root.dnsDirectDraft = text
                    root.dnsMarkDirty()
                  }
                }
                Keys.onEscapePressed: function(event) {
                  root.leavePageField("dns-direct", dnsDirectField)
                  event.accepted = true
                }
              }

              Toggle {
                id: dnsIpv6Toggle
                width: parent.width
                label: root.t("vpn.dnsIpv6", "Resolve IPv6 (AAAA)")
                checked: root.dnsIpv6Draft
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                hasCursor: root.cursorActive && root.pageCursorKey === "dns-ipv6"
                onHovered: function(on) { if (on) root.setPageCursorKey("dns-ipv6") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsIpv6Toggle)
                onClicked: {
                  root.dnsIpv6Draft = !root.dnsIpv6Draft
                  root.dnsMarkDirty()
                }
              }
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Button {
                id: dnsApplyButton
                Layout.fillWidth: true
                text: root.dnsApplying
                  ? root.t("vpn.applying", "Applying…")
                  : root.t("vpn.apply", "Apply")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                enabled: !!root.vpn && !root.vpn.busy && root.dnsDirty
                opacity: enabled ? 1 : 0.55
                hasCursor: root.cursorActive && root.pageCursorKey === "dns-apply"
                onHovered: function(on) { if (on) root.setPageCursorKey("dns-apply") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsApplyButton)
                onClicked: root.dnsApply()
              }

              Button {
                id: dnsResetButton
                Layout.fillWidth: true
                text: root.t("vpn.reset", "Reset")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                enabled: !!root.vpn && !root.vpn.busy
                opacity: enabled ? 1 : 0.55
                hasCursor: root.cursorActive && root.pageCursorKey === "dns-reset"
                onHovered: function(on) { if (on) root.setPageCursorKey("dns-reset") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsResetButton)
                onClicked: root.dnsReset()
              }
            }

            Text {
              width: parent.width
              visible: root.dnsDirty && !root.dnsSystemVisible()
              textFormat: Text.PlainText
              text: root.t("vpn.dnsApplyFirst", "Apply the changes before testing DNS.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(6)
              visible: !root.dnsSystemVisible()

              PanelSectionHeader {
                text: root.t("vpn.dnsCheck", "Check DNS").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: dnsTestField
                  maximumLength: 253
                  Layout.fillWidth: true
                  text: root.dnsTestDomain
                  placeholderText: "example.com"
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  hasCursor: root.cursorActive && root.pageCursorKey === "dns-test-domain"
                  onTextChanged: {
                    if (text !== root.dnsTestDomain) root.dnsTestDomain = text
                  }
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("dns-test-domain", dnsTestField)
                    event.accepted = true
                  }
                  Keys.onReturnPressed: {
                    root.dnsTest()
                  }
                }

                Button {
                  id: dnsTestButton
                  text: root.t("vpn.dnsTest", "Test")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.vpn && root.vpn.connected && !root.vpn.busy
                    && !root.dnsDirty && !root.dnsApplying && !root.dnsSystemVisible()
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "dns-test"
                  onHovered: function(on) { if (on) root.setPageCursorKey("dns-test") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsTestButton)
                  onClicked: root.dnsTest()
                }

                Button {
                  id: dnsFlushButton
                  text: root.t("vpn.dnsFlush", "Flush")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.vpn && root.vpn.connected && !root.vpn.busy
                    && !root.dnsDirty && !root.dnsApplying && !root.dnsSystemVisible()
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "dns-flush"
                  onHovered: function(on) { if (on) root.setPageCursorKey("dns-flush") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(dnsFlushButton)
                  onClicked: root.dnsFlush()
                }
              }

              Column {
                width: parent.width
                spacing: Style.space(3)
                visible: root.dnsTestData !== null

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: (root.dnsTestData && root.dnsTestData.name
                    ? String(root.dnsTestData.name)
                    : "example.com") + " · "
                    + (root.dnsTestData && root.dnsTestData.type
                      ? String(root.dnsTestData.type)
                      : "A") + " · "
                    + (root.dnsTestData && root.dnsTestData.elapsed_ms !== undefined
                      ? String(root.dnsTestData.elapsed_ms) + " ms"
                      : "")
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  font.bold: true
                  wrapMode: Text.Wrap
                }

                Repeater {
                  model: root.dnsTestData && Array.isArray(root.dnsTestData.answers)
                    ? root.dnsTestData.answers
                    : []

                  delegate: Text {
                    required property var modelData
                    width: parent.width
                    textFormat: Text.PlainText
                    text: String(modelData.data || "")
                    color: modelData.data ? root.foreground : root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    elide: Text.ElideRight
                  }
                }
              }
            }

            Text {
              width: parent.width
              visible: root.dnsError !== ""
              textFormat: Text.PlainText
              text: root.dnsError
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Text {
              width: parent.width
              visible: root.dnsNoticeText !== "" || (!!root.vpn && root.vpn.dnsNotice !== "")
              textFormat: Text.PlainText
              text: root.dnsNoticeText !== "" ? root.dnsNoticeText : (root.vpn ? root.vpn.dnsNotice : "")
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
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
          ScrollBar.vertical: PanelScrollBar { flick: addFlick }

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
                hasCursor: root.cursorActive && root.pageCursorKey === "add-back"
                onHovered: function(on) { if (on) root.setPageCursorKey("add-back") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(addBack)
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
                id: addDismiss
                text: root.t("vpn.dismiss", "Dismiss")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.caption
                verticalPadding: Style.space(5)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "add-dismiss"
                onHovered: function(on) { if (on) root.setPageCursorKey("add-dismiss") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(addDismiss)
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
              borderSpec: Border.controlSpec(addInput.activeFocus ? "focus"
                : (root.cursorActive && root.pageCursorKey === "add-input" ? "hover-cursor" : "normal"), root.foreground, root.accent)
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
                onTextChanged: {
                  if (text.length > 1048576) {
                    text = text.slice(0, 1048576)
                    return
                  }
                  root.addDraft = text
                }
                Keys.onEscapePressed: function(event) {
                  root.leavePageField("add-input", addInput)
                  event.accepted = true
                }
              }
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Rectangle {
                visible: root.addDraft.trim() !== ""
                Layout.preferredHeight: Style.space(24)
                Layout.preferredWidth: kindLabel.implicitWidth + Style.space(18)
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
              id: addSubmit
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
              hasCursor: root.cursorActive && root.pageCursorKey === "add-submit"
              onHovered: function(on) { if (on) root.setPageCursorKey("add-submit") }
              onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(addSubmit)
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
          ScrollBar.vertical: PanelScrollBar { flick: detailsFlick }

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
                hasCursor: root.cursorActive && root.pageCursorKey === "details-back"
                onHovered: function(on) { if (on) root.setPageCursorKey("details-back") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsBack)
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
              id: detailsErrorCard
              width: parent.width
              spacing: Style.space(6)
              readonly property bool localError: root.detailsNotice !== "" || root.detailsSourceError !== ""
              readonly property bool globalError: !localError && !!root.vpn && root.vpn.lastError !== ""
              // A failed refresh or delete on this page sets the shared error.
              // Show it here too instead of leaving the page silent.
              visible: localError || globalError

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: parent.localError
                  ? (root.detailsNotice !== "" ? root.detailsNotice : root.detailsSourceError)
                  : (root.vpn ? root.vpn.errorText : "")
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
                maximumLineCount: 4
                elide: Text.ElideRight
              }

              Text {
                visible: parent.globalError && !!root.vpn && root.vpn.errorHint !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn ? root.vpn.errorHint : ""
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  id: detailsErrorAction
                  Layout.fillWidth: true
                  visible: detailsErrorCard.globalError && !!root.vpn && root.vpn.errorAction !== ""
                  text: root.vpn ? root.vpn.errorActionLabel : ""
                  iconText: "󰁔"
                  foreground: root.urgent
                  accent: root.urgent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-error-action"
                  onHovered: function(on) { if (on) root.setPageCursorKey("details-error-action") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsErrorAction)
                  onClicked: root.runErrorAction()
                  CursorRing { active: detailsErrorAction.hasCursor }
                }

                Button {
                  id: detailsDismiss
                  Layout.fillWidth: true
                  text: root.t("vpn.dismiss", "Dismiss")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-dismiss"
                  onHovered: function(on) { if (on) root.setPageCursorKey("details-dismiss") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsDismiss)
                  onClicked: {
                    if (root.detailsNotice !== "" || root.detailsSourceError !== "") {
                      root.detailsNotice = ""
                      root.detailsSourceError = ""
                    } else if (root.vpn) {
                      root.vpn.dismissError()
                    }
                  }
                  CursorRing { active: detailsDismiss.hasCursor }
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
                  maximumLength: 120
                  Layout.fillWidth: true
                  Layout.fillHeight: true
                  text: root.detailsName
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-name"
                  onTextChanged: root.detailsName = text
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("details-name", detailsNameField)
                    event.accepted = true
                  }
                  Keys.onReturnPressed: root.saveDetailsName()
                }

                Button {
                  id: detailsNameApply
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.detailProfile && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-name-apply"
                  onHovered: function(on) { if (on) root.setPageCursorKey("details-name-apply") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsNameApply)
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
                id: detailsAutoUpdate
                width: parent.width
                label: root.t("vpn.autoUpdate", "Update automatically")
                checked: !!root.detailProfile && root.detailProfile.auto_update === true
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                hasCursor: root.cursorActive && root.pageCursorKey === "details-auto"
                onHovered: function(on) { if (on) root.setPageCursorKey("details-auto") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsAutoUpdate)
                onClicked: root.setDetailsAutoUpdate(!(root.detailProfile && root.detailProfile.auto_update === true))
              }

              RowLayout {
                visible: !!root.detailProfile && root.detailProfile.auto_update === true
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: detailsIntervalField
                  maximumLength: 3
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
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-interval"
                  onTextChanged: root.detailsIntervalDraft = text
                  Keys.onEscapePressed: function(event) {
                    root.leavePageField("details-interval", detailsIntervalField)
                    event.accepted = true
                  }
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
                  id: detailsIntervalApply
                  text: root.t("vpn.apply", "Apply")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  enabled: !!root.detailProfile && !root.vpn.busy
                  opacity: enabled ? 1 : 0.55
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-interval-apply"
                  onHovered: function(on) { if (on) root.setPageCursorKey("details-interval-apply") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsIntervalApply)
                  onClicked: root.applyDetailsInterval()
                }

                Item { Layout.fillWidth: true; implicitHeight: 1 }
              }

              Button {
                id: detailsRefresh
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
                hasCursor: root.cursorActive && root.pageCursorKey === "details-refresh"
                onHovered: function(on) { if (on) root.setPageCursorKey("details-refresh") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsRefresh)
                onClicked: if (root.vpn) root.vpn.refreshProfile(root.detailsProfileId)
              }

              Button {
                id: detailsHome
                visible: !!root.detailProfile && String(root.detailProfile.homepage || "") !== ""
                text: root.t("vpn.openHomepage", "Open provider page")
                iconText: "󰏌"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                hasCursor: root.cursorActive && root.pageCursorKey === "details-home"
                onHovered: function(on) { if (on) root.setPageCursorKey("details-home") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsHome)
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
                id: detailsYamlToggle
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
                hasCursor: root.cursorActive && root.pageCursorKey === "details-yaml-toggle"
                onHovered: function(on) { if (on) root.setPageCursorKey("details-yaml-toggle") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsYamlToggle)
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
                  borderSpec: Border.controlSpec(detailsYamlField.activeFocus ? "focus"
                    : (root.cursorActive && root.pageCursorKey === "details-yaml" ? "hover-cursor" : "normal"), root.foreground, root.accent)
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
                      Keys.onEscapePressed: function(event) {
                        root.leavePageField("details-yaml", detailsYamlField)
                        event.accepted = true
                      }
                      onTextChanged: {
                        if (text.length > 4194304) {
                          text = text.slice(0, 4194304)
                          return
                        }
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
                    id: detailsYamlSave
                    visible: !!root.detailProfile && root.detailProfile.kind === "local"
                    text: root.vpn && root.vpn.busy ? root.t("vpn.busy", "Please wait…") : root.t("vpn.saveYaml", "Save YAML")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    enabled: root.detailsDirty && !root.vpn.busy
                    opacity: enabled ? 1 : 0.55
                    hasCursor: root.cursorActive && root.pageCursorKey === "details-yaml-save"
                    onHovered: function(on) { if (on) root.setPageCursorKey("details-yaml-save") }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsYamlSave)
                    onClicked: root.saveDetailsYaml()
                  }

                  Button {
                    id: detailsYamlReload
                    text: root.t("vpn.reloadYaml", "Reload")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    enabled: !root.vpn.busy
                    hasCursor: root.cursorActive && root.pageCursorKey === "details-yaml-reload"
                    onHovered: function(on) { if (on) root.setPageCursorKey("details-yaml-reload") }
                    onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsYamlReload)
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
                id: detailsDelete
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
                hasCursor: root.cursorActive && root.pageCursorKey === "details-delete"
                onHovered: function(on) { if (on) root.setPageCursorKey("details-delete") }
                onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsDelete)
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
                  id: detailsDeleteRemove
                  text: root.t("vpn.remove", "Remove")
                  foreground: root.urgent
                  accent: root.urgent
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  Layout.alignment: Qt.AlignVCenter
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-delete-remove"
                  onHovered: function(on) { if (on) root.setPageCursorKey("details-delete-remove") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsDeleteRemove)
                  onClicked: root.deleteDetailsProfile()
                }

                Button {
                  id: detailsDeleteKeep
                  text: root.t("vpn.keep", "Keep")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(5)
                  bordered: true
                  Layout.alignment: Qt.AlignVCenter
                  hasCursor: root.cursorActive && root.pageCursorKey === "details-delete-keep"
                  onHovered: function(on) { if (on) root.setPageCursorKey("details-delete-keep") }
                  onHasCursorChanged: if (hasCursor) root.ensurePageCursorVisible(detailsDeleteKeep)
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
    var checks = Array.isArray(vpn.doctorResult.checks) ? vpn.doctorResult.checks : []
    var lines = [
      "Omahomo diagnostics",
      "app: " + (root.t("vpn.title", "VPN")),
      "profile: " + (vpn.profileName || "none"),
      "connected: " + (vpn.connected ? "yes" : "no"),
      "capture: " + Model.captureSummary(vpn.captureLayers, root.t),
      "problems: " + root.doctorFailureCount(),
      "warnings: " + root.doctorWarnCount()
    ]
    for (var i = 0; i < checks.length; i++) {
      var state = root.checkStateName(checks[i])
      var mark = state === "ok" ? "OK  " : (state === "fail" ? "FAIL" : (state === "warn" ? "WARN" : "OFF "))
      lines.push(mark + " " + String(checks[i].id || "") + " — " + String(checks[i].detail || ""))
    }
    return lines.join("\n")
  }

  // ---------- Local components ----------

  // A thin scrollbar that only exists when the page can actually scroll. At
  // rest it fades out; hovering the panel, dragging it, or scrolling brings it
  // back. A page with nothing to scroll never draws one.
  // One collapsible card for the routing details.  The header stays inside the
  // same border as its content, so an expanded section never looks like a
  // detached list of raw lines.
  // A high-contrast outline for banner buttons. The theme's hover/cursor
  // fill is deliberately quiet, which is easy to miss on the error card's
  // tinted buttons; this ring makes the keyboard target obvious without
  // changing the button's own state logic.
  component CursorRing: Rectangle {
    id: ring
    property bool active: false
    anchors.fill: parent
    visible: active
    color: "transparent"
    radius: parent && parent.radius !== undefined ? parent.radius : Style.cornerRadius
    border.width: active ? Math.max(2, Style.normalBorderWidth + 1) : 0
    border.color: Commons.Color.accent
    z: 1000
  }

  component RoutingSection: CursorSurface {
    id: routingSection
    property string title: ""
    property int count: -1
    property string detail: ""
    property bool expanded: false
    property string cursorKey: ""
    signal toggled()

    width: parent ? parent.width : 0
    implicitHeight: sectionColumn.implicitHeight
    foreground: root.foreground
    bordered: true
    hasCursor: false
    default property alias sectionContent: sectionBody.data

    Column {
      id: sectionColumn
      width: parent.width
      spacing: 0

      Item {
        width: parent.width
        implicitHeight: Math.max(Style.space(44), sectionHeader.implicitHeight + Style.space(12))

        MouseArea {
          anchors.fill: parent
          hoverEnabled: true
          cursorShape: Qt.PointingHandCursor
          onContainsMouseChanged: {
            if (containsMouse && routingSection.cursorKey !== "")
              root.setPageCursorKey(routingSection.cursorKey)
          }
          onClicked: {
            if (routingSection.cursorKey !== "") root.setPageCursorKey(routingSection.cursorKey)
            routingSection.toggled()
          }
        }

        RowLayout {
          id: sectionHeader
          anchors.left: parent.left
          anchors.leftMargin: Style.space(10)
          anchors.right: parent.right
          anchors.rightMargin: Style.space(8)
          anchors.verticalCenter: parent.verticalCenter
          spacing: Style.space(8)

          Column {
            Layout.fillWidth: true
            spacing: Style.space(1)

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: routingSection.title
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              elide: Text.ElideRight
            }

            Text {
              visible: routingSection.detail !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: routingSection.detail
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              elide: Text.ElideRight
            }
          }

          Text {
            visible: routingSection.count >= 0
            textFormat: Text.PlainText
            text: String(routingSection.count)
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            Layout.alignment: Qt.AlignVCenter
          }

          Text {
            textFormat: Text.PlainText
            text: routingSection.expanded ? "󰅃" : "󰅂"
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            Layout.alignment: Qt.AlignVCenter
          }
        }
      }

      PanelSeparator {
        width: parent.width
        visible: routingSection.expanded
        foreground: root.foreground
      }

      Item {
        width: parent.width
        visible: routingSection.expanded
        implicitHeight: routingSection.expanded
          ? sectionBody.implicitHeight + Style.space(10)
          : 0

        Column {
          id: sectionBody
          x: Style.space(10)
          y: Style.space(8)
          width: parent.width - Style.space(20)
          spacing: Style.space(8)
        }
      }
    }
  }

  component PanelScrollBar: ScrollBar {
    id: bar
    property var flick

    policy: ScrollBar.AsNeeded
    width: Style.space(3)
    padding: 0
    visible: !!flick && flick.contentHeight > flick.height + 1
    opacity: visible && (hovered || active || (flick && flick.moving) || keyCatcher.hovered || flash.running) ? 1 : 0
    Behavior on opacity {
      NumberAnimation { duration: Style.duration(120); easing.type: Easing.OutCubic }
    }
    contentItem: Rectangle {
      radius: width / 2
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.4)
    }
    background: Rectangle { color: "transparent" }

    Timer { id: flash; interval: 900; repeat: false }
    Connections {
      target: bar.flick
      function onContentYChanged() { if (bar.visible) flash.restart() }
    }
  }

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
        root.vpn.requestTunSetup()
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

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

  readonly property color foreground: root.barForeground
  readonly property color urgent: bar ? bar.urgent : Commons.Color.urgent
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property color accent: Commons.Color.accent
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property string cardFill: bar ? Style.hoverFillFor(bar.foreground, Commons.Color.accent) : "transparent"

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  // 0 = main, 1 = settings. The panel is keyboard driven on the main page;
  // settings focuses its fields directly.
  property int page: 0
  property bool cursorActive: false
  // 0 header, 1 modes, 2 server row, 3 server list
  property int focusSection: 0
  property int headerIndex: 0
  property int modeIndex: 0
  property int nodeCursor: 0
  property bool serverListOpen: false
  property string search: ""
  property string addMode: "subscription"
  property string subscriptionDraft: ""
  property string vlessDraft: ""
  property string yamlDraft: ""
  property string yamlName: ""
  property bool advancedOpen: false
  property string detailsProfileId: ""
  property string detailsName: ""
  property string detailsYaml: ""
  property string detailsIntervalDraft: "6"
  property string detailsNotice: ""
  property bool detailsDirty: false
  property string routingDraft: ""
  property bool routingPending: false
  property string portDraft: ""
  property string tunMtuDraft: "1500"
  property bool profilePending: false
  property string removeProfilePrompt: ""
  property string expandedProfile: ""
  property string profileNotice: ""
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
    if (profile.kind === "manual") return t("vpn.manualTitle", String(profile.name || "My servers"))
    return String(profile.name || profile.provider || "")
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
    detailsName = String(profile.name || "")
    detailsIntervalDraft = String(profile.interval_hours || 6)
    detailsYaml = ""
    detailsNotice = ""
    detailsDirty = false
    page = 2
    var content = contentItem()
    if (!content || !content.sourceProcess) return
    if (content.sourceProcess.running) content.sourceProcess.running = false
    content.sourceProcess.command = [vpn.helper, "profile", "source", detailsProfileId]
    content.sourceProcess.running = true
  }

  function reloadProfileSource() {
    if (detailsProfileId === "" || !vpn) return
    var content = contentItem()
    if (!content || !content.sourceProcess) return
    if (content.sourceProcess.running) content.sourceProcess.running = false
    content.sourceProcess.command = [vpn.helper, "profile", "source", detailsProfileId]
    content.sourceProcess.running = true
  }

  function saveYamlDraft() {
    if (!vpn || yamlDraft.trim() === "") return
    profilePending = vpn.addYaml(yamlDraft, yamlName)
  }

  function saveDetailsName() {
    if (!vpn || !detailProfile || detailsName.trim() === "") return
    if (detailsName.trim() === String(detailProfile.name || "")) return
    vpn.renameProfile(detailsProfileId, detailsName.trim())
  }

  function saveDetailsYaml() {
    if (!vpn || !detailProfile || detailsDirty === false) return
    if (detailProfile.kind !== "local") return
    vpn.setProfileSource(detailsProfileId, detailsYaml)
    detailsDirty = false
  }

  function setDetailsMode(mode) {
    if (!vpn || !detailProfile) return
    vpn.setConfigMode(detailsProfileId, String(mode))
  }

  function setDetailsAutoUpdate(value) {
    if (!vpn || !detailProfile) return
    vpn.setProfileOptions(detailsProfileId, { auto_update: value === true })
  }

  function applyDetailsInterval() {
    if (!vpn || !detailProfile) return
    var hours = parseInt(detailsIntervalDraft, 10)
    if (!isFinite(hours) || hours < 1 || hours > 168) {
      detailsNotice = t("vpn.updateIntervalInvalid", "Interval must be 1–168 hours")
      return
    }
    vpn.setProfileOptions(detailsProfileId, { interval_hours: hours })
  }

  function openHomepage() {
    if (!detailProfile || !detailProfile.homepage) return
    Qt.openUrlExternally(String(detailProfile.homepage))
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
    if (page === 2) {
      page = 1
      detailsProfileId = ""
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
    else if (text === "a" || text === "A") root.openProfilesPage("subscription")
    else if (text === "/") {
      if (!showServers) return
      root.openServerList()
      Qt.callLater(function() {
        if (panel.loadedContent) panel.loadedContent.searchField.forceActiveFocus()
      })
    }
  }

  function openProfilesPage(field) {
    addMode = field === "vless" ? "vless" : field === "yaml" ? "yaml" : "subscription"
    page = 1
    removeProfilePrompt = ""
    focusAddField()
  }

  function focusAddField() {
    Qt.callLater(function() {
      if (!panel.loadedContent) return
      if (addMode === "vless" && panel.loadedContent.vlessField) panel.loadedContent.vlessField.forceActiveFocus()
      else if (addMode === "yaml" && panel.loadedContent.yamlField) panel.loadedContent.yamlField.forceActiveFocus()
      else if (panel.loadedContent.subscriptionField) panel.loadedContent.subscriptionField.forceActiveFocus()
    })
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

  function routingMeta(profile) {
    if (!profile) return ""
    var parts = []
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

  function routingDescription() {
    var id = vpn ? vpn.routingId : ""
    if (id === "builtin:direct") return root.t("vpn.routingDirectHint", "Traffic bypasses the VPN.")
    return root.t("vpn.routingGlobalHint", "All traffic through the selected server.")
  }

  function routingBuiltinSelected() {
    return vpn ? String(vpn.routingId).indexOf("builtin:") === 0 : true
  }

  function saveSubscription() {
    if (!vpn || subscriptionDraft.trim() === "" || vpn.busy) return
    profilePending = vpn.addSubscription(subscriptionDraft)
  }

  function saveVless() {
    if (!vpn || vlessDraft.trim() === "" || vpn.busy) return
    profilePending = vpn.addVless(vlessDraft)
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

  function setTunStack(stack) {
    if (!vpn || vpn.busy) return
    vpn.setSetting("tun_stack", String(stack || ""))
  }

  function applyTunMtu() {
    if (!vpn) return
    var value = parseInt(tunMtuDraft, 10)
    if (!isFinite(value) || value < 1280 || value > 9000) {
      showProfileNotice(t("vpn.tunMtuInvalid", "MTU must be between 1280 and 9000"))
      return
    }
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

  function showProfileNotice(text) {
    root.profileNotice = String(text || "")
    if (root.profileNotice !== "") profileNoticeTimer.restart()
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
      addMode = "subscription"
      subscriptionDraft = ""
      vlessDraft = ""
      yamlDraft = ""
      yamlName = ""
      routingDraft = ""
      routingPending = false
      removeProfilePrompt = ""
      expandedProfile = ""
      captureNotice = ""
      profileNotice = ""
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
    if (page === 1) {
      subscriptionDraft = ""
      vlessDraft = ""
      routingDraft = ""
      portDraft = vpn ? String(vpn.port) : ""
      tunMtuDraft = vpn ? String(vpn.settingsState.tun_mtu || 1500) : "1500"
      portError = ""
      removeProfilePrompt = ""
      Qt.callLater(function() {
        var content = contentItem()
        if (content && content.settingsFlick) {
          content.settingsFlick.contentY = 0
          content.settingsFlick.forceActiveFocus()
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
      if (root.profilePending) {
        root.profilePending = false
        root.subscriptionDraft = ""
        root.vlessDraft = ""
        root.yamlDraft = ""
        root.yamlName = ""
        if (root.page === 2 && root.detailsProfileId !== "") root.reloadProfileSource()
        if (!root.vpn.lastSummary) root.showProfileNotice(root.t("vpn.profileAdded", "Profile active"))
      }
    }
    function onBusyChanged() {
      if (root.routingPending && root.vpn && !root.vpn.busy) {
        root.routingPending = false
        if (root.vpn.lastError === "") {
          root.routingDraft = ""
          root.showProfileNotice(root.t("vpn.routingAdded", "Routing profile added"))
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
      } else if (summary.added !== undefined || Array.isArray(summary.errors)) {
        var errors = Array.isArray(summary.errors) ? summary.errors : []
        var notice = root.t("vpn.vlessAdded", "Added %1, errors %2")
          .arg(Commons.I18n.formatNumber(summary.added || 0))
          .arg(Commons.I18n.formatNumber(errors.length))
        if (errors.length > 0) notice += " — " + root.vpn.localizedError(String(errors[0]))
        root.showProfileNotice(notice)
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
      running: root.previewBusy || (root.vpn && root.vpn.busy)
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
      property alias detailsFlick: detailsFlick
      property alias sourceProcess: sourceProcess
      property alias searchField: searchField
      property alias subscriptionField: subscriptionField
      property alias vlessField: vlessField
      property alias yamlField: yamlField
      property alias detailsYamlField: detailsYamlField
      property alias detailsNameField: detailsNameField
      property alias detailsIntervalField: detailsIntervalField
      property alias tunMtuField: tunMtuField
      property alias routingField: routingField
      property alias portField: portField
      blocked: subscriptionField.activeFocus || vlessField.activeFocus || yamlField.activeFocus
        || detailsYamlField.activeFocus || detailsNameField.activeFocus || detailsIntervalField.activeFocus
        || tunMtuField.activeFocus || routingField.activeFocus || portField.activeFocus || searchField.activeFocus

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
          if (data && data.ok === true && typeof data.source === "string") {
            root.detailsYaml = data.source
            root.detailsDirty = false
          } else {
            root.detailsNotice = data && data.error
              ? root.vpn.localizedError(String(data.error))
              : root.t("vpn.sourceFailed", "Could not read the profile YAML")
          }
        }
      }

      Item {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        implicitHeight: root.page === 0
          ? mainColumn.implicitHeight
          : root.page === 2 ? detailsFlick.height : settingsFlick.height

        Column {
          id: mainColumn
          visible: root.page === 0
          width: parent.width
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

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              Button {
                Layout.fillWidth: true
                text: root.t("vpn.addSubscription", "Add subscription")
                iconText: "󰐕"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(9)
                onClicked: root.openProfilesPage("subscription")
              }

              Button {
                Layout.fillWidth: true
                text: root.t("vpn.addVless", "Add VLESS")
                iconText: "󰐕"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(9)
                onClicked: root.openProfilesPage("vless")
              }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.noProfilesHint", "Add a subscription or a VLESS link.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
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
                node: null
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
          }
          }

        // ---------- Settings ----------
        Flickable {
          id: settingsFlick
          visible: root.page === 1
          focus: root.page === 1
          // Reach into the panel padding on the right, where the scroll bar
          // sits just inside the frame. The column below gives that reach
          // back, so the text keeps the same margin on both sides whether
          // the page scrolls or not.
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
              root.scrollSettings(root.page === 1 ? settingsFlick.height * 0.8 : 0)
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
            id: settingsScroll
            policy: ScrollBar.AsNeeded
            width: Style.space(3)
            // A 3 px bar needs zero padding, or the stock paddings leave the
            // handle no room at all and it disappears.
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

            // ---------- Settings header ----------
            Item {
              width: parent.width
              implicitHeight: Math.max(backButton.implicitHeight, settingsTitle.implicitHeight)

              Button {
                id: backButton
                text: root.t("vpn.back", "Back")
                iconText: "󰁍"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                bordered: true
                verticalPadding: Style.space(6)
                onClicked: {
                  root.page = 0
                  focusContent()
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

            // ---------- Error banner ----------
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

            // ---------- Profiles ----------
            PanelSeparator {
              foreground: root.foreground
            }

            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.profiles", "Profiles").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Button {
                text: root.vpn && root.vpn.busy ? root.t("vpn.busy", "Please wait…") : root.t("vpn.refreshAll", "Refresh all")
                iconText: "󰑐"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                enabled: !!root.vpn && root.vpn.profiles.length > 0 && !root.vpn.busy
                opacity: enabled ? 1 : 0.55
                onClicked: {
                  root.profileNotice = ""
                  if (root.vpn) root.vpn.refreshAllProfiles()
                }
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

              Text {
                visible: !!root.vpn && root.vpn.profiles.length === 0
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.noProfilesHint", "Add a subscription or a VLESS link.")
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

                  delegate: Column {
                    id: profileCard
                    required property var modelData
                    width: parent.width
                    spacing: Style.space(4)

                    readonly property bool isActive: !!root.vpn && root.vpn.profileId === modelData.id
                    readonly property bool isManual: modelData.kind === "manual"
                    readonly property bool expanded: root.expandedProfile === modelData.id

                    CursorSurface {
                      id: profileRow
                      width: parent.width
                      implicitHeight: Math.max(Style.space(38), profileContent.implicitHeight + Style.space(12))
                      hasCursor: root.hoveredProfile === modelData.id
                      current: profileCard.isActive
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
                          if (!profileCard.isActive) {
                            root.expandedProfile = profileCard.isManual ? modelData.id : ""
                            root.vpn.setActiveProfile(modelData.id)
                          } else if (profileCard.isManual) {
                            root.expandedProfile = profileCard.expanded ? "" : modelData.id
                          }
                        }
                      }

                      Row {
                        id: profileContent
                        anchors.left: parent.left
                        anchors.leftMargin: Style.space(10)
                        anchors.right: profileActions.left
                        anchors.rightMargin: Style.space(4)
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Style.space(4)

                        Text {
                          width: Style.space(12)
                          textFormat: Text.PlainText
                          text: profileCard.isActive ? "✓" : ""
                          color: profileCard.isActive ? root.foreground : root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.bodySmall
                          font.bold: true
                        }

                        Column {
                          width: Math.max(0, parent.width - Style.space(12) - parent.spacing)
                          spacing: Style.space(2)

                          Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            text: root.profileDisplayName(modelData)
                            color: profileCard.isActive ? root.foreground : root.dim
                            font.family: root.fontFamily
                            font.pixelSize: Style.font.bodySmall
                            font.bold: profileCard.isActive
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
                      }

                      Row {
                        id: profileActions
                        anchors.right: parent.right
                        anchors.rightMargin: Style.space(6)
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Style.space(2)

                        Text {
                          visible: profileCard.isManual
                          textFormat: Text.PlainText
                          text: profileCard.expanded ? "󰅃" : "󰅀"
                          color: root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.bodySmall
                          anchors.verticalCenter: parent.verticalCenter
                        }

                        PanelActionButton {
                          iconText: "󰏫"
                          tooltipText: root.t("vpn.profileDetails", "Profile details")
                          foreground: root.foreground
                          fontFamily: root.fontFamily
                          enabled: !!root.vpn && !root.vpn.busy
                          onClicked: root.openProfileDetails(modelData.id)
                        }

                        PanelActionButton {
                          visible: modelData.kind === "subscription"
                          iconText: "󰑐"
                          tooltipText: root.t("vpn.refreshNow", "Refresh now")
                          foreground: root.foreground
                          fontFamily: root.fontFamily
                          enabled: !!root.vpn && !root.vpn.busy
                          onClicked: if (root.vpn) root.vpn.refreshProfile(modelData.id)
                        }

                        PanelActionButton {
                          iconText: "󰆴"
                          tooltipText: root.t("vpn.deleteProfile", "Delete profile")
                          foreground: root.foreground
                          hoverColor: root.urgent
                          fontFamily: root.fontFamily
                          enabled: !!root.vpn && !root.vpn.busy
                          onClicked: root.removeProfilePrompt = modelData.id
                        }
                      }
                    }

                    RowLayout {
                      visible: root.removeProfilePrompt === modelData.id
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
                        onClicked: {
                          root.removeProfilePrompt = ""
                          if (root.vpn) root.vpn.removeProfile(modelData.id)
                        }
                      }

                      Button {
                        text: root.t("vpn.keep", "Keep")
                        foreground: root.foreground
                        fontFamily: root.fontFamily
                        fontSize: Style.font.caption
                        verticalPadding: Style.space(5)
                        bordered: true
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.removeProfilePrompt = ""
                      }
                    }

                    Column {
                      visible: profileCard.isManual && profileCard.expanded && root.removeProfilePrompt !== modelData.id
                      width: parent.width
                      spacing: Style.space(2)

                      Repeater {
                        model: profileCard.modelData.nodes || []

                        delegate: Item {
                          id: manualNode
                          required property var modelData
                          width: parent ? parent.width : 0
                          implicitHeight: Math.max(manualNodeRow.implicitHeight, Style.space(24))
                          height: implicitHeight

                          RowLayout {
                            id: manualNodeRow
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.leftMargin: Style.space(26)
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: Style.space(6)

                            Text {
                              Layout.fillWidth: true
                              textFormat: Text.PlainText
                              text: String(manualNode.modelData.name || "")
                              color: root.dim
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
                                if (root.vpn) root.vpn.removeManualNode(profileCard.modelData.id, manualNode.modelData.id)
                              }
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
            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.addProfile", "Add profile").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(4)

                Button {
                  Layout.fillWidth: true
                  text: root.t("vpn.addSubscriptionTab", "Subscription")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  selected: root.addMode === "subscription"
                  enabled: !(root.vpn && root.vpn.busy)
                  onClicked: {
                    if (root.addMode === "subscription") return
                    root.addMode = "subscription"
                    root.focusAddField()
                  }
                }

                Button {
                  Layout.fillWidth: true
                  text: root.t("vpn.addVlessTab", "VLESS")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  selected: root.addMode === "vless"
                  enabled: !(root.vpn && root.vpn.busy)
                  onClicked: {
                    if (root.addMode === "vless") return
                    root.addMode = "vless"
                    root.focusAddField()
                  }
                }

                Button {
                  Layout.fillWidth: true
                  text: root.t("vpn.addYamlTab", "YAML")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(6)
                  bordered: true
                  selected: root.addMode === "yaml"
                  enabled: !(root.vpn && root.vpn.busy)
                  onClicked: {
                    if (root.addMode === "yaml") return
                    root.addMode = "yaml"
                    root.focusAddField()
                  }
                }
              }

              Text {
                visible: root.addMode === "subscription"
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.subscriptionHint", "Clash/Mihomo HTTPS link")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                visible: root.addMode === "subscription"
                width: parent.width
                spacing: Style.space(6)

                TextField {
                  id: subscriptionField
                  Layout.fillWidth: true
                  Layout.fillHeight: true
                  text: root.subscriptionDraft
                  placeholderText: "https://…"
                  password: true
                  foreground: root.foreground
                  accent: root.accent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  onTextChanged: root.subscriptionDraft = text
                  Keys.onEscapePressed: function(event) {
                    root.page = 0
                    focusContent()
                    event.accepted = true
                  }
                  Keys.onReturnPressed: function(event) {
                    root.saveSubscription()
                    event.accepted = true
                  }
                }

                Button {
                  text: root.vpn && root.vpn.subscribing ? root.t("vpn.busy", "Please wait…") : root.t("vpn.add", "Add")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  verticalPadding: Style.space(7)
                  bordered: true
                  Layout.fillHeight: true
                  Layout.alignment: Qt.AlignVCenter
                  enabled: root.subscriptionDraft.trim() !== "" && !(root.vpn && root.vpn.busy)
                  opacity: enabled ? 1 : 0.55
                  onClicked: root.saveSubscription()
                }
              }

              Column {
                visible: root.addMode === "vless"
                width: parent.width
                spacing: Style.space(6)

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.vlessHint", "One VLESS link per line.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(60)
                  color: "transparent"
                  borderSpec: Border.controlSpec(vlessField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  TextArea {
                    id: vlessField
                    anchors.fill: parent
                    anchors.leftMargin: Style.space(9)
                    anchors.rightMargin: Style.space(9)
                    anchors.topMargin: Style.space(5)
                    anchors.bottomMargin: Style.space(5)
                    text: root.vlessDraft
                    placeholderText: "vless://…"
                    color: root.foreground
                    selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                    selectedTextColor: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    wrapMode: TextArea.Wrap
                    selectByMouse: true
                    background: null
                    onTextChanged: root.vlessDraft = text
                    Keys.onEscapePressed: function(event) {
                      root.page = 0
                      focusContent()
                      event.accepted = true
                    }
                  }
                }

                RowLayout {
                  width: parent.width
                  spacing: Style.space(6)

                  Item { Layout.fillWidth: true; implicitHeight: 1 }

                  Button {
                    text: root.vpn && root.vpn.subscribing ? root.t("vpn.busy", "Please wait…") : root.t("vpn.addVless", "Add VLESS")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    enabled: root.vlessDraft.trim() !== "" && !(root.vpn && root.vpn.busy)
                    opacity: enabled ? 1 : 0.55
                    onClicked: root.saveVless()
                  }
                }
              }

              Column {
                visible: root.addMode === "yaml"
                width: parent.width
                spacing: Style.space(6)

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.yamlHint", "Paste a Clash/Mihomo YAML profile. A full profile keeps its own groups, rules and DNS.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                RowLayout {
                  width: parent.width
                  spacing: Style.space(6)

                  TextField {
                    id: yamlName
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: root.yamlName
                    placeholderText: root.t("vpn.profileNameOptional", "Name (optional)")
                    foreground: root.foreground
                    accent: root.accent
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    onTextChanged: root.yamlName = text
                  }
                }

                BorderSurface {
                  width: parent.width
                  height: Style.space(150)
                  color: "transparent"
                  borderSpec: Border.controlSpec(yamlField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
                  radius: Style.cornerRadius

                  Flickable {
                    anchors.fill: parent
                    anchors.margins: Style.space(7)
                    contentWidth: width
                    contentHeight: yamlField.implicitHeight
                    clip: true
                    flickableDirection: Flickable.VerticalFlick
                    interactive: contentHeight > height

                    TextArea {
                      id: yamlField
                      width: parent.width
                      text: root.yamlDraft
                      placeholderText: "proxies:\n  - name: …"
                      color: root.foreground
                      selectionColor: Style.selectionFillFor(root.foreground, root.accent)
                      selectedTextColor: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.caption
                      wrapMode: TextArea.NoWrap
                      selectByMouse: true
                      background: null
                      onTextChanged: root.yamlDraft = text
                      Keys.onEscapePressed: function(event) {
                        root.page = 0
                        focusContent()
                        event.accepted = true
                      }
                    }
                  }
                }

                RowLayout {
                  width: parent.width
                  spacing: Style.space(6)

                  Item { Layout.fillWidth: true; implicitHeight: 1 }

                  Button {
                    text: root.vpn && root.vpn.subscribing ? root.t("vpn.busy", "Please wait…") : root.t("vpn.addYaml", "Add YAML")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    verticalPadding: Style.space(7)
                    bordered: true
                    enabled: root.yamlDraft.trim() !== "" && !(root.vpn && root.vpn.busy)
                    opacity: enabled ? 1 : 0.55
                    onClicked: root.saveYamlDraft()
                  }
                }
              }
            }

            // ---------- Local port ----------
            PanelSeparator {
              foreground: root.foreground
            }

            Column {
              width: parent.width
              spacing: Style.space(6)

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
                    root.page = 0
                    focusContent()
                    event.accepted = true
                  }
                  Keys.onReturnPressed: function(event) {
                    root.applyPort()
                    event.accepted = true
                  }
                }

                Button {
                  id: applyButton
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
            }

            // ---------- On login ----------
            PanelSeparator {
              foreground: root.foreground
            }

            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.onLogin", "At system login").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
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

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.loginHint", "Uses the last profile, server and modes when the Omarchy session starts.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }

            // ---------- Routing ----------
            PanelSeparator {
              foreground: root.foreground
            }

            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.routing", "Routing").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                visible: !!root.vpn && root.vpn.routingSource === "provider"
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.routingProviderActive", "The subscription's own rules are used. Change this in the profile details.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                visible: !root.vpn || root.vpn.routingSource !== "provider"
                width: parent.width
                spacing: Style.space(4)

                Button {
                  Layout.fillWidth: true
                  text: root.t("vpn.routingGlobal", "Through VPN")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(6)
                  horizontalPadding: Style.space(2)
                  bordered: true
                  selected: !!root.vpn && root.vpn.routingId === "builtin:global"
                  enabled: !(root.vpn && root.vpn.busy)
                  onClicked: if (root.vpn) root.vpn.setRouting("builtin:global")
                }

                Button {
                  Layout.fillWidth: true
                  text: root.t("vpn.routingDirect", "Direct")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  verticalPadding: Style.space(6)
                  horizontalPadding: Style.space(2)
                  bordered: true
                  selected: !!root.vpn && root.vpn.routingId === "builtin:direct"
                  enabled: !(root.vpn && root.vpn.busy)
                  onClicked: if (root.vpn) root.vpn.setRouting("builtin:direct")
                }

              }

              Text {
                visible: (!root.vpn || root.vpn.routingSource !== "provider") && root.routingBuiltinSelected()
                width: parent.width
                textFormat: Text.PlainText
                text: root.routingDescription()
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              InfoLabel {
                visible: !!root.vpn && root.vpn.routingSource !== "provider" && root.vpn.routingProfiles.length > 0
                text: root.t("vpn.routingImported", "Imported").toUpperCase()
              }

              Column {
                visible: !!root.vpn && root.vpn.routingSource !== "provider" && root.vpn.routingProfiles.length > 0
                width: parent.width
                spacing: Style.space(2)

                Repeater {
                  model: root.vpn ? root.vpn.routingProfiles : []

                  delegate: CursorSurface {
                    id: routeRow
                    required property var modelData
                    width: parent ? parent.width : 0
                    implicitHeight: Math.max(Style.space(36), routeContent.implicitHeight + Style.space(10))
                    current: !!root.vpn && root.vpn.routingId === modelData.id
                    hasCursor: root.hoveredRoute === modelData.id
                    foreground: root.foreground

                    MouseArea {
                      anchors.fill: parent
                      hoverEnabled: true
                      cursorShape: Qt.PointingHandCursor
                      onContainsMouseChanged: {
                        if (containsMouse) root.hoveredRoute = modelData.id
                        else if (root.hoveredRoute === modelData.id) root.hoveredRoute = ""
                      }
                      onClicked: {
                        if (!root.vpn) return
                        if (root.vpn.busy) {
                          root.showProfileNotice(root.t("vpn.busy", "Please wait…"))
                          return
                        }
                        root.vpn.setRouting(modelData.id)
                      }
                    }

                    RowLayout {
                      id: routeContent
                      anchors.left: parent.left
                      anchors.leftMargin: Style.space(10)
                      anchors.right: parent.right
                      anchors.rightMargin: Style.space(4)
                      anchors.verticalCenter: parent.verticalCenter
                      spacing: Style.space(4)

                      Text {
                        Layout.preferredWidth: Style.space(12)
                        textFormat: Text.PlainText
                        text: root.vpn && root.vpn.routingId === routeRow.modelData.id ? "✓" : ""
                        color: root.foreground
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        font.bold: true
                      }

                      Column {
                        Layout.fillWidth: true
                        spacing: Style.space(1)

                        Text {
                          width: parent.width
                          textFormat: Text.PlainText
                          text: String(routeRow.modelData.name || "")
                          color: root.foreground
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.bodySmall
                          font.bold: !!root.vpn && root.vpn.routingId === routeRow.modelData.id
                          elide: Text.ElideRight
                        }

                        Text {
                          width: parent.width
                          textFormat: Text.PlainText
                          text: root.routingMeta(routeRow.modelData)
                          color: root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                          elide: Text.ElideRight
                        }
                      }

                      PanelActionButton {
                        visible: String(routeRow.modelData.url || "") !== ""
                        iconText: "󰑐"
                        tooltipText: root.t("vpn.routingRefresh", "Refresh profile")
                        foreground: root.foreground
                        fontFamily: root.fontFamily
                        enabled: !!root.vpn && !root.vpn.busy
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: if (root.vpn) root.vpn.refreshRouting(routeRow.modelData.id)
                      }

                      PanelActionButton {
                        iconText: "󰆴"
                        tooltipText: root.t("vpn.routingDelete", "Delete profile")
                        foreground: root.foreground
                        hoverColor: root.urgent
                        fontFamily: root.fontFamily
                        enabled: !!root.vpn && !root.vpn.busy
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: if (root.vpn) root.vpn.removeRouting(routeRow.modelData.id)
                      }
                    }
                  }
                }
              }

              Text {
                visible: !!root.vpn && root.vpn.routingError !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.vpn ? root.vpn.localizedError(root.vpn.routingError) : ""
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
              }

              Item { width: 1; height: Style.space(4) }

              InfoLabel {
                visible: !root.vpn || root.vpn.routingSource !== "provider"
                text: root.t("vpn.routingAddByLink", "Add by link").toUpperCase()
              }

              RowLayout {
                visible: !root.vpn || root.vpn.routingSource !== "provider"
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
                    root.page = 0
                    focusContent()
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

            }


            // ---------- Advanced ----------
            PanelSeparator {
              foreground: root.foreground
            }

            Column {
              width: parent.width
              spacing: Style.space(6)

              Button {
                width: parent.width
                text: root.advancedOpen
                  ? root.t("vpn.hideAdvanced", "Hide advanced")
                  : root.t("vpn.showAdvanced", "Advanced")
                iconText: root.advancedOpen ? "󰅃" : "󰅀"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(6)
                bordered: true
                onClicked: root.advancedOpen = !root.advancedOpen
              }

              Column {
                visible: root.advancedOpen
                width: parent.width
                spacing: Style.space(8)

                Text {
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.tunStack", "TUN stack").toUpperCase()
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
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
                  width: parent.width
                  textFormat: Text.PlainText
                  text: root.t("vpn.advancedHint", "Changing these settings restarts the core and briefly drops the connection.")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            // ---------- Diagnostics ----------
            PanelSeparator {
              foreground: root.foreground
            }

            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.diagnostics", "Diagnostics").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.t("vpn.diagnosticsHint", "Core, controller and TUN")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              RowLayout {
                width: parent.width
                spacing: Style.space(6)

                Button {
                  Layout.fillWidth: true
                  text: root.vpn && root.vpn.busy && root.vpn.actionName === "doctor" ? root.t("vpn.busy", "Please wait…") : root.t("vpn.doctor", "Run diagnostics")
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

            Text {
              visible: root.detailsNotice !== ""
              width: parent.width
              textFormat: Text.PlainText
              text: root.detailsNotice
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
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
              visible: !!root.detailProfile && root.detailProfile.kind !== "manual"
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.routing", "Routing").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Toggle {
                width: parent.width
                label: root.t("vpn.useProviderRules", "Use the subscription's own rules")
                checked: !!root.detailProfile && root.detailProfile.config_mode === "native"
                foreground: root.foreground
                fontFamily: root.fontFamily
                titleSize: Style.font.bodySmall
                opacity: root.vpn && root.vpn.busy ? 0.6 : 1
                onClicked: root.setDetailsMode(
                  root.detailProfile && root.detailProfile.config_mode === "native" ? "managed" : "native"
                )
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.detailProfile && root.detailProfile.config_mode === "native"
                  ? root.t("vpn.providerRulesOn", "The subscription's groups and rules are used. Omahomo still keeps ports, TUN and the controller safe.")
                  : root.t("vpn.providerRulesOff", "Omahomo uses its own simple rules: all traffic through the selected server, private networks direct.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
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

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(6)

              PanelSectionHeader {
                text: root.t("vpn.yaml", "YAML").toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.detailProfile && root.detailProfile.kind === "local"
                  ? root.t("vpn.yamlEditHint", "Editing this profile replaces its saved YAML. The app still forces ports, TUN and the controller.")
                  : root.t("vpn.yamlReadHint", "Read-only. Refreshing a subscription replaces this YAML; use a local profile to edit it.")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              BorderSurface {
                width: parent.width
                height: Style.space(210)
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
                    readOnly: !root.detailProfile || root.detailProfile.kind !== "local"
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
    implicitHeight: Math.max(serverName.implicitHeight, serverDelay.implicitHeight, serverChevron.implicitHeight) + Style.space(16)

    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      enabled: row.interactive
      cursorShape: Qt.PointingHandCursor
      onContainsMouseChanged: if (containsMouse && row.interactive) row.hoveredRow()
      onClicked: if (row.interactive) row.activated()
    }

    Text {
      id: serverName
      textFormat: Text.PlainText
      anchors.left: parent.left
      anchors.leftMargin: Style.space(10)
      anchors.verticalCenter: parent.verticalCenter
      width: Math.max(0, parent.width - Style.space(20) - serverDelay.width - serverChevron.width - Style.space(16))
      text: row.labelOverride !== "" ? row.labelOverride : (row.node ? Model.nodeTitle(row.node, root.t) : "—")
      color: row.current ? root.foreground : root.dim
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
      font.bold: row.current
      elide: Text.ElideRight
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

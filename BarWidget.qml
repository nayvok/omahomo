import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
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
  property string subscriptionDraft: ""
  property string vlessDraft: ""
  property string portDraft: ""
  property bool profilePending: false
  property string removeProfilePrompt: ""
  property string expandedProfile: ""
  property string profileNotice: ""
  property string captureNotice: ""
  property bool copied: false
  // Preview hooks for `omarchy agent look plugin --set`.
  property bool previewConnected: false
  property bool previewBusy: false
  property bool previewError: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function t(key, fallback) {
    var value = strings.t(key)
    return value === key ? fallback : value
  }

  function serverCountLabel(count) {
    var value = strings.tn("vpn.serverCount", count)
    if (value === "vpn.serverCount") value = count === 1 ? "%1 server" : "%1 servers"
    return value.arg(Commons.I18n.formatNumber(count))
  }

  readonly property var serverModel: {
    if (!vpn) return []
    return Model.sortNodes(Model.filterNodes(vpn.nodes, search), Commons.I18n.formatLocale)
  }
  readonly property var currentNode: {
    if (!vpn) return null
    for (var i = 0; i < vpn.nodes.length; i++) {
      if (vpn.nodes[i] && vpn.nodes[i].current) return vpn.nodes[i]
    }
    return vpn.nodes.length > 0 ? vpn.nodes[0] : null
  }
  readonly property var currentDelayNode: {
    if (!vpn) return currentNode
    if (vpn.selectedKind === "auto" && vpn.autoNow !== "") {
      for (var i = 0; i < vpn.nodes.length; i++) {
        if (vpn.nodes[i] && vpn.nodes[i].name === vpn.autoNow) return vpn.nodes[i]
      }
    }
    return currentNode
  }
  readonly property string currentDelay: currentDelayNode ? Model.formatDelay(currentDelayNode.delay, Commons.I18n.formatNumber) : "—"
  readonly property string exitIp: vpn ? String(vpn.exitIp || "") : ""
  function shortNodeLabel(value) {
    return String(value || "").replace(/\s*\([^)]*\)\s*$/, "").trim()
  }
  function profileDisplayName(profile) {
    if (!profile) return ""
    if (profile.kind === "manual") return t("vpn.manualTitle", String(profile.name || "My servers"))
    return String(profile.name || profile.provider || "")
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
    var status = vpn.connected ? t("vpn.connected", "Connected") : t("vpn.disconnected", "Disconnected")
    var summary = Model.captureSummary(vpn.captureLayers, root.t)
    return summary !== "" ? status + " · " + summary : status
  }
  readonly property bool showError: !!vpn && vpn.lastError !== ""
  readonly property bool showCoreMissing: !!vpn && vpn.statusReady && !vpn.installed
  readonly property bool showNoProfiles: !!vpn && vpn.statusReady && vpn.installed && !vpn.hasProfiles && !vpn.busy
  readonly property bool showTunSetup: !!vpn && !!(vpn.captureLayers && vpn.captureLayers.tun) && !vpn.tunReady
  readonly property bool showServers: !!vpn && !!vpn.profile
  readonly property string usageLine: {
    if (!vpn || !vpn.profile) return ""
    return Model.profileUsageLine(vpn.profile, root.t, Commons.I18n.formatNumber)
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
    if (!serverListOpen) {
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
    serverListOpen = false
    focusSection = 2
    focusContent()
  }

  function activateCursor() {
    if (!vpn) return
    if (page === 1) return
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
        else focusSection = 2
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
    if (page === 1) {
      page = 0
      focusContent()
    } else if (serverListOpen) {
      closeServerList()
    } else {
      root.close()
    }
  }

  function handleTextKey(text) {
    if (!vpn) return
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
      serverListOpen = true
      focusSection = 3
      Qt.callLater(function() {
        if (panel.loadedContent) panel.loadedContent.searchField.forceActiveFocus()
      })
    }
  }

  function openProfilesPage(field) {
    page = 1
    removeProfilePrompt = ""
    Qt.callLater(function() {
      if (!panel.loadedContent) return
      if (field === "vless" && panel.loadedContent.vlessField) panel.loadedContent.vlessField.forceActiveFocus()
      else if (panel.loadedContent.subscriptionField) panel.loadedContent.subscriptionField.forceActiveFocus()
    })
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
      subscriptionDraft = ""
      vlessDraft = ""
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
      portDraft = vpn ? String(vpn.port) : ""
      portError = ""
      removeProfilePrompt = ""
      profileNotice = ""
      Qt.callLater(function() { focusContent() })
    } else {
      Qt.callLater(function() { focusContent() })
    }
  }

  function maybeReconcileOnOpen() {
    if (!root.opened || !root.vpn) return
    if (root.vpn.desired && !root.vpn.connected && root.vpn.running && !root.vpn.busy) root.vpn.reconcile()
  }

  Connections {
    target: root.vpn
    function onDesiredChanged() { root.maybeReconcileOnOpen() }
    function onProfileChanged() {
      if (root.profilePending) {
        root.profilePending = false
        root.subscriptionDraft = ""
        root.vlessDraft = ""
        root.profileNotice = root.t("vpn.profileAdded", "Profile active")
      }
    }
    function onLastErrorChanged() {
      if (root.vpn.lastError === "") return
      if (root.vpn.actionName === "capture") root.showCaptureNotice(root.vpn.errorText)
      if (root.profilePending) root.profilePending = false
    }
    function onLastSummaryChanged() {
      var summary = root.vpn.lastSummary
      if (!summary || typeof summary !== "object") return
      if (Array.isArray(summary.updated)) {
        var failed = Array.isArray(summary.failed) ? summary.failed.length : 0
        root.profileNotice = root.t("vpn.refreshSummary", "Updated %1, failed %2")
          .arg(Commons.I18n.formatNumber(summary.updated.length))
          .arg(Commons.I18n.formatNumber(failed))
      } else if (summary.added !== undefined || Array.isArray(summary.errors)) {
        var errors = Array.isArray(summary.errors) ? summary.errors : []
        var notice = root.t("vpn.vlessAdded", "Added %1, errors %2")
          .arg(Commons.I18n.formatNumber(summary.added || 0))
          .arg(Commons.I18n.formatNumber(errors.length))
        if (errors.length > 0) notice += " — " + String(errors[0])
        root.profileNotice = notice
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
    function servers() { root.open(); root.serverListOpen = true; root.focusSection = 3; return "ok" }
    function settingsPage() { root.open(); root.page = 1; return "ok" }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    tooltipText: root.vpn ? root.vpn.tooltip : root.t("vpn.title", "VPN")
    active: root.vpn ? root.vpn.lastError !== "" : false
    useActiveColor: false
    iconComponent: Component {
      Item {
        VpnIcon {
          anchors.centerIn: parent
          iconSize: button.iconSize
          color: root.vpn && root.vpn.installed ? root.foreground : root.dim
          accent: root.accent
          urgent: root.urgent
          connected: root.previewConnected || (root.vpn ? root.vpn.connected : false)
          busy: root.previewBusy || (root.vpn ? root.vpn.busy : false)
          error: root.previewError || (root.vpn ? root.vpn.lastError !== "" : false)
        }
      }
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
      property alias searchField: searchField
      property alias subscriptionField: subscriptionField
      property alias portField: portField
      blocked: subscriptionField.activeFocus || portField.activeFocus || searchField.activeFocus

      onMoveRequested: function(dx, dy) { root.moveCursor(dx, dy) }
      onActivateRequested: root.activateCursor()
      onCloseRequested: root.closeOrBack()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onTextKey: function(text) { root.handleTextKey(text) }

      Item {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        implicitHeight: root.page === 0 ? mainColumn.implicitHeight : settingsFlick.height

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
              VpnIcon {
                iconSize: Style.font.display
                color: root.foreground
                accent: root.accent
                urgent: root.urgent
                connected: root.previewConnected || (root.vpn ? root.vpn.connected : false)
                busy: root.previewBusy || (root.vpn ? root.vpn.busy : false)
                error: root.previewError || (root.vpn ? root.vpn.lastError !== "" : false)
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

          // ---------- Onboarding / errors ----------
          Text {
            visible: root.showError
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

          Row {
            visible: root.showError
            width: parent.width
            spacing: Style.space(6)

            Button {
              width: (parent.width - Style.space(6)) / 2
              text: root.t("vpn.errorDetails", "Details")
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
              width: (parent.width - Style.space(6)) / 2
              text: root.t("vpn.dismiss", "Dismiss")
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              bordered: true
              onClicked: if (root.vpn) root.vpn.dismissError()
            }
          }

          Button {
            visible: root.showCoreMissing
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
            visible: root.showCoreMissing
            width: parent.width
            textFormat: Text.PlainText
            text: root.t("vpn.coreMissingHint", "mihomo is required. Install it, then reopen the panel.")
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            wrapMode: Text.Wrap
          }

          Row {
            visible: root.showNoProfiles
            width: parent.width
            spacing: Style.space(6)

            Button {
              width: (parent.width - Style.space(6)) / 2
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
              width: (parent.width - Style.space(6)) / 2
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
            visible: root.showNoProfiles
            width: parent.width
            textFormat: Text.PlainText
            text: root.t("vpn.noProfilesHint", "Add a subscription or a single VLESS link to start.")
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            wrapMode: Text.Wrap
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

          // ---------- Connection stats ----------
          Row {
            visible: !!root.vpn && root.vpn.connected
            width: parent.width
            spacing: Style.space(8)
            InfoLabel { text: root.t("vpn.exitIp", "Exit IP").toUpperCase() }
            Item { width: Math.max(0, parent.width - parent.children[0].width - parent.children[2].width - parent.children[3].width - Style.space(24)); height: 1 }
            DetailValue {
              text: root.exitIp !== "" ? root.exitIp : "—"
              color: root.foreground
            }
            PanelActionButton {
              visible: root.exitIp !== ""
              iconText: root.copied ? "󰄬" : "󰆏"
              tooltipText: root.copied ? root.t("vpn.reportCopied", "Copied") : root.t("vpn.copyExitIp", "Copy exit IP")
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              onClicked: {
                if (root.exitIp === "") return
                root.vpn.copyText(root.exitIp)
                root.copied = true
                copiedTimer.restart()
              }
            }
          }

          // ---------- Capture modes ----------
          PanelSeparator { foreground: root.foreground }
          PanelSectionHeader {
            text: root.t("vpn.modes", "Capture").toUpperCase()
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
            elide: Text.ElideRight
          }

          // ---------- Servers ----------
          PanelSeparator { visible: root.showServers; foreground: root.foreground }

          Item {
            visible: root.showServers
            width: parent.width
            implicitHeight: Math.max(serverHeader.implicitHeight, serverActions.implicitHeight)

            PanelSectionHeader {
              id: serverHeader
              text: root.t("vpn.servers", "Servers").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
              anchors.left: parent.left
              anchors.verticalCenter: parent.verticalCenter
            }

            Row {
              id: serverActions
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              spacing: Style.space(2)

              Text {
                textFormat: Text.PlainText
                text: root.vpn ? root.serverCountLabel(root.vpn.nodeCount) : ""
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                anchors.verticalCenter: parent.verticalCenter
              }
              PanelActionButton {
                iconText: "󰓅"
                tooltipText: root.vpn && root.vpn.testing ? root.t("vpn.testing", "Testing…") : root.t("vpn.testHint", "Test latency for every server")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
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
                onClicked: if (root.vpn) root.vpn.refreshProfile(root.vpn.profileId)
              }
            }
          }

          ServerRow {
            visible: root.showServers
            width: parent.width
            node: root.currentNode
            interactive: true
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

          TextField {
            id: searchField
            visible: root.showServers && root.serverListOpen
            width: parent.width
            text: root.search
            placeholderText: root.t("vpn.search", "Search servers…")
            foreground: root.foreground
            accent: root.accent
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            verticalPadding: Style.space(6)
            onTextChanged: root.search = text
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
            width: parent.width
            visible: root.showServers && (root.serverListOpen || height > 0)
            height: root.showServers && root.serverListOpen
              ? Math.max(Style.space(38), Math.min(serverList.contentHeight, Style.space(238)))
              : 0
            clip: true

            Behavior on height {
              NumberAnimation { duration: Style.duration(140); easing.type: Easing.OutCubic }
            }

            ListView {
              id: serverList
              anchors.fill: parent
              model: root.serverModel
              clip: true
              spacing: Style.space(3)
              boundsBehavior: Flickable.StopAtBounds
              interactive: contentHeight > height
              currentIndex: root.nodeCursor
              section.property: "section"
              section.criteria: ViewSection.FullString
              section.delegate: PanelSectionHeader {
                width: ListView.view.width
                text: Model.sectionLabel(section, root.t).toUpperCase()
                foreground: root.foreground
                fontFamily: root.fontFamily
                topPadding: Style.space(5)
                bottomPadding: Style.space(1)
              }
              ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
              onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
              onCountChanged: if (root.nodeCursor >= count) root.nodeCursor = Math.max(0, count - 1)

              delegate: Item {
                required property var modelData
                required property int index
                width: ListView.view.width
                height: nodeRow.implicitHeight

                ServerRow {
                  id: nodeRow
                  width: parent.width
                  node: modelData
                  interactive: true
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
              visible: root.serverModel.length === 0
              textFormat: Text.PlainText
              text: root.t("vpn.noServers", "No servers match")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
            }
          }

          // ---------- Profile footer ----------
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

        // ---------- Settings ----------
        Flickable {
          id: settingsFlick
          visible: root.page === 1
          width: parent.width
          height: visible ? Math.min(settingsColumn.implicitHeight, Style.space(640)) : 0
          contentHeight: settingsColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

          Column {
            id: settingsColumn
            width: settingsFlick.width
            spacing: Style.space(10)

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

            PanelSeparator { foreground: root.foreground }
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
              text: root.t("vpn.noProfilesHint", "Add a subscription or a single VLESS link to start.")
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
                    implicitHeight: profileContent.implicitHeight + Style.space(14)
                    current: profileCard.isActive
                    foreground: root.foreground
                    fill: Style.hoverFillFor(root.foreground, Commons.Color.accent)
                    currentFill: Style.selectedFillFor(root.foreground, Commons.Color.accent)

                    MouseArea {
                      anchors.fill: parent
                      hoverEnabled: true
                      cursorShape: Qt.PointingHandCursor
                      onClicked: {
                        if (!root.vpn) return
                        if (!profileCard.isActive) {
                          root.expandedProfile = profileCard.isManual ? modelData.id : ""
                          root.vpn.setActiveProfile(modelData.id)
                        } else if (profileCard.isManual) {
                          root.expandedProfile = profileCard.expanded ? "" : modelData.id
                        }
                      }
                    }

                    Column {
                      id: profileContent
                      anchors.left: parent.left
                      anchors.leftMargin: Style.space(10)
                      anchors.right: profileActions.left
                      anchors.rightMargin: Style.space(6)
                      anchors.verticalCenter: parent.verticalCenter
                      spacing: Style.space(2)

                      Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: (profileCard.isActive ? "✓ " : "") + root.profileDisplayName(modelData)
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

                    Row {
                      id: profileActions
                      anchors.right: parent.right
                      anchors.rightMargin: Style.space(6)
                      anchors.verticalCenter: parent.verticalCenter
                      spacing: Style.space(2)

                      Text {
                        visible: profileCard.isManual
                        text: profileCard.expanded ? "󰅃" : "󰅀"
                        color: root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.bodySmall
                        anchors.verticalCenter: parent.verticalCenter
                      }

                      PanelActionButton {
                        visible: modelData.kind === "subscription"
                        iconText: "󰑐"
                        tooltipText: root.t("vpn.refreshNow", "Refresh now")
                        foreground: root.foreground
                        fontFamily: root.fontFamily
                        fontSize: Style.font.bodySmall
                        enabled: !!root.vpn && !root.vpn.busy
                        onClicked: if (root.vpn) root.vpn.refreshProfile(modelData.id)
                      }

                      PanelActionButton {
                        iconText: "󰆴"
                        tooltipText: root.t("vpn.deleteProfile", "Delete profile")
                        foreground: root.urgent
                        hoverColor: root.urgent
                        fontFamily: root.fontFamily
                        fontSize: Style.font.bodySmall
                        enabled: !!root.vpn && !root.vpn.busy
                        onClicked: root.removeProfilePrompt = modelData.id
                      }
                    }
                  }

                  Row {
                    visible: root.removeProfilePrompt === modelData.id
                    width: parent.width
                    spacing: Style.space(6)

                    Text {
                      width: Math.max(0, parent.width - confirmDelete.width - cancelDelete.width - Style.space(12))
                      textFormat: Text.PlainText
                      text: root.t("vpn.confirmDeleteProfile", "Delete profile?")
                      color: root.urgent
                      font.family: root.fontFamily
                      font.pixelSize: Style.font.bodySmall
                      wrapMode: Text.Wrap
                      anchors.verticalCenter: parent.verticalCenter
                    }

                    Button {
                      id: confirmDelete
                      text: root.t("vpn.remove", "Remove")
                      foreground: root.urgent
                      accent: root.urgent
                      fontFamily: root.fontFamily
                      fontSize: Style.font.caption
                      verticalPadding: Style.space(5)
                      onClicked: {
                        root.removeProfilePrompt = ""
                        if (root.vpn) root.vpn.removeProfile(modelData.id)
                      }
                    }

                    Button {
                      id: cancelDelete
                      text: root.t("vpn.keep", "Keep")
                      foreground: root.foreground
                      fontFamily: root.fontFamily
                      fontSize: Style.font.caption
                      verticalPadding: Style.space(5)
                      bordered: true
                      onClicked: root.removeProfilePrompt = ""
                    }
                  }

                  Column {
                    visible: profileCard.isManual && profileCard.expanded
                    width: parent.width
                    spacing: Style.space(2)

                    Repeater {
                      model: profileCard.modelData.nodes || []

                      delegate: Item {
                        id: manualNode
                        required property var modelData
                        width: parent ? parent.width : 0
                        height: manualNodeRow.implicitHeight

                        Row {
                          id: manualNodeRow
                          width: parent.width
                          spacing: Style.space(6)

                          Text {
                            width: Math.max(0, parent.width - manualNodeRemove.width - Style.space(8))
                            textFormat: Text.PlainText
                            text: String(manualNode.modelData.name || "")
                            color: root.foreground
                            font.family: root.fontFamily
                            font.pixelSize: Style.font.bodySmall
                            elide: Text.ElideRight
                            anchors.verticalCenter: parent.verticalCenter
                          }

                          PanelActionButton {
                            id: manualNodeRemove
                            iconText: "󰆴"
                            tooltipText: root.t("vpn.removeNode", "Remove server")
                            foreground: root.urgent
                            hoverColor: root.urgent
                            fontFamily: root.fontFamily
                            fontSize: Style.font.caption
                            enabled: !!root.vpn && !root.vpn.busy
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

            PanelSectionHeader {
              text: root.t("vpn.addProfile", "Add profile").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.subscriptionHint", "Paste an HTTPS Clash/Mihomo subscription URL. It stays in a private local store.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            RowLayout {
              width: parent.width
              spacing: Style.space(6)

              TextField {
                id: subscriptionField
                Layout.fillWidth: true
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
                enabled: root.subscriptionDraft.trim() !== "" && !(root.vpn && root.vpn.busy)
                opacity: enabled ? 1 : 0.55
                onClicked: root.saveSubscription()
              }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.vlessHint", "One vless:// link per line.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            BorderSurface {
              width: parent.width
              height: Math.max(Style.space(62), vlessField.implicitHeight + Style.space(10))
              color: "transparent"
              borderSpec: Border.controlSpec(vlessField.activeFocus ? "focus" : "normal", root.foreground, root.accent)
              radius: Style.cornerRadius

              TextArea {
                id: vlessField
                anchors.fill: parent
                anchors.margins: 1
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

            Button {
              text: root.vpn && root.vpn.subscribing ? root.t("vpn.busy", "Please wait…") : root.t("vpn.addVless", "Add VLESS")
              foreground: root.foreground
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              verticalPadding: Style.space(7)
              enabled: root.vlessDraft.trim() !== "" && !(root.vpn && root.vpn.busy)
              opacity: enabled ? 1 : 0.55
              onClicked: root.saveVless()
            }

            PanelSeparator { foreground: root.foreground }
            PanelSectionHeader {
              text: root.t("vpn.connection", "Connection").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              textFormat: Text.PlainText
              text: root.t("vpn.port", "Local port")
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              font.bold: true
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.portHint", "Mixed SOCKS5 + HTTP port on 127.0.0.1")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Row {
              width: parent.width
              spacing: Style.space(8)

              TextField {
                id: portField
                width: Style.space(74)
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
                onClicked: root.applyPort()
              }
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

            Item {
              width: parent.width
              implicitHeight: loginRow.implicitHeight + Style.space(4)

              Row {
                id: loginRow
                width: parent.width
                spacing: Style.space(8)

                Column {
                  width: Math.max(0, parent.width - loginSwitch.width - Style.space(8))
                  spacing: Style.space(2)
                  anchors.verticalCenter: parent.verticalCenter

                  Text {
                    width: parent.width
                    textFormat: Text.PlainText
                    text: root.t("vpn.connectOnLogin", "Connect on login")
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    font.bold: true
                  }

                  Text {
                    width: parent.width
                    textFormat: Text.PlainText
                    text: root.t("vpn.connectOnLoginHint", "Bring the VPN up on login with the last profile and capture layers.")
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    wrapMode: Text.Wrap
                  }
                }

                ToggleSwitch {
                  id: loginSwitch
                  checked: !!root.vpn && root.vpn.settingsState.connect_on_login === true
                  busy: !!root.vpn && root.vpn.busy
                  interactive: false
                  foreground: root.foreground
                  anchors.verticalCenter: parent.verticalCenter
                }
              }

              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                  if (!root.vpn || root.vpn.busy) return
                  root.vpn.setSetting("connect_on_login", !(root.vpn.settingsState.connect_on_login === true))
                }
              }
            }

            PanelSeparator { foreground: root.foreground }
            PanelSectionHeader {
              text: root.t("vpn.routing", "Routing").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingRoscom", "RoscomVPN default")
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              font.bold: true
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.t("vpn.routingHint", "RU/BY direct, YouTube/Telegram/GitHub through the VPN, ads blocked.")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            PanelSeparator { foreground: root.foreground }
            PanelSectionHeader {
              text: "TUN"
              foreground: root.foreground
              fontFamily: root.fontFamily
            }
            Row {
              width: parent.width
              spacing: Style.space(8)
              Text {
                width: parent.width - tunButton.width - Style.space(8)
                textFormat: Text.PlainText
                text: root.vpn && root.vpn.tunReady ? root.t("vpn.checkOk", "OK") : root.t("vpn.setupHintShort", "TUN needs the system service with network capabilities.")
                color: root.vpn && root.vpn.tunReady ? root.foreground : root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.Wrap
              }
              Button {
                id: tunButton
                visible: !(root.vpn && root.vpn.tunReady)
                text: root.t("vpn.setupTun", "Set up TUN")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                bordered: true
                onClicked: if (root.vpn) root.vpn.openSetup()
              }
            }

            PanelSeparator { foreground: root.foreground }
            PanelSectionHeader {
              text: root.t("vpn.diagnostics", "Diagnostics").toUpperCase()
              foreground: root.foreground
              fontFamily: root.fontFamily
            }
            Row {
              width: parent.width
              spacing: Style.space(6)
              Button {
                text: root.vpn && root.vpn.busy && root.vpn.actionName === "doctor" ? root.t("vpn.busy", "Please wait…") : root.t("vpn.doctor", "Run diagnostics")
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                verticalPadding: Style.space(7)
                onClicked: if (root.vpn) root.vpn.runDoctor()
              }
              Button {
                visible: !!root.vpn && !!root.vpn.doctorResult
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
                delegate: Row {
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
                    width: Style.space(38)
                  }
                  Text {
                    width: parent.width - parent.children[0].width - parent.children[2].width - Style.space(16)
                    textFormat: Text.PlainText
                    text: String(modelData.id || "")
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    elide: Text.ElideRight
                  }
                  Text {
                    textFormat: Text.PlainText
                    text: String(modelData.detail || "")
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    elide: Text.ElideRight
                    width: Math.max(0, parent.width * 0.42)
                    horizontalAlignment: Text.AlignRight
                  }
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
    tooltipText: pill.captureLayer === "socks" ? root.t("vpn.modeTooltipSocks", "Local SOCKS5/HTTP proxy for apps that point at it")
      : pill.captureLayer === "system" ? root.t("vpn.modeTooltipSystem", "Desktop proxy via gsettings and environment")
      : (unavailable ? root.t("vpn.setupHintShort", "TUN needs the system service with network capabilities.") : root.t("vpn.modeTooltipTun", "Transparent tunnel for every app"))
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
      anchors.right: serverChevron.left
      anchors.rightMargin: Style.space(8)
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
      color: root.dim
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
    }
  }
}

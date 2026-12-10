import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons

// Shared state for every bar instance. The Python helper owns the mihomo
// lifecycle, the subscription and the OS proxy; this service only polls it and
// serialises the UI's actions.
Item {
  id: root

  property var settings: ({})
  property bool panelOpen: false
  property int refreshIntervalSec: intSetting("refreshIntervalSec", 5, 2, 60)
  onSettingsChanged: refreshIntervalSec = intSetting("refreshIntervalSec", 5, 2, 60)

  readonly property string helper: Qt.resolvedUrl("bin/omahomo").toString().replace(/^file:\/\//, "")

  property bool statusReady: false
  property var core: ({})
  property var connection: ({})
  property var subscription: null
  property string exitIp: ""
  property var nodes: []
  property var settingsState: ({})
  property string lastError: ""
  property int errorAt: 0
  property var doctorResult: null

  property bool busy: false
  property bool testing: false
  property string actionName: ""
  property bool subscribing: false
  property string pendingCapture: ""
  property bool refreshPending: false

  readonly property bool installed: !!core.installed
  readonly property bool running: !!core.running
  readonly property bool connected: !!(connection.enabled)
  readonly property bool desired: !!(connection.desired)
  property bool reconcileScheduled: false
  property string pendingLayer: ""
  property bool pendingValue: false
  readonly property var captureLayers: {
    var value = connection ? connection.capture : null
    if (value && typeof value === "object") return layersFrom(value)
    return layersForMode(String(settingsState.mode || "socks"))
  }
  readonly property var captureActive: {
    var value = connection ? connection.capture_active : null
    if (value && typeof value === "object") return layersFrom(value)
    return layersForMode("socks")
  }
  readonly property string capture: pendingCapture !== "" ? pendingCapture : primaryOf(captureLayers)
  readonly property string captureSummary: pendingCapture !== "" ? pendingCapture : captureSummaryOf(captureLayers)
  readonly property string mode: String(connection.mode || "rule")
  readonly property int port: intValue(connection.port, intValue(settingsState.port, 7890))
  readonly property bool tunReady: !!core.tun_caps
  readonly property bool tunIface: !!core.tun_iface
  readonly property string selected: String(connection.selected || settingsState.last_node || "AUTO")
  readonly property string selectedKind: String(connection.selected_kind || "auto")
  readonly property string autoNow: String(connection.auto_now || "")
  readonly property string provider: subscription ? String(subscription.provider || "VPN") : ""
  readonly property string errorText: localizedError(lastError)
  readonly property int nodeCount: subscription ? intValue(subscription.node_count, nodes.length) : nodes.length
  readonly property string statusTitle: {
    if (!statusReady) return root.t("vpn.checking")
    if (lastError !== "") return root.t("vpn.error")
    if (busy) return root.t("vpn.working")
    if (!installed) return root.t("vpn.coreMissing")
    if (!subscription) return root.t("vpn.noSubscription")
    if (connected) return selectedKind === "auto" && autoNow !== "" ? autoNow : (selected === "AUTO" ? root.t("vpn.auto") : selected)
    return root.t("vpn.disconnected")
  }
  readonly property string tooltip: {
    if (!statusReady) return root.t("vpn.checking")
    if (lastError !== "") return root.t("vpn.errorTooltip") + ": " + errorText
    if (busy) return root.t("vpn.working")
    if (!installed) return root.t("vpn.coreMissing")
    if (!subscription) return root.t("vpn.noSubscription")
    if (!connected) return root.t("vpn.disconnected") + " · " + provider
    var node = selectedKind === "auto" && autoNow !== "" ? root.t("vpn.auto") + " (" + autoNow + ")" : selected
    return node + " · " + captureLabel(capture)
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // Translate through the local catalog, with English fallbacks so the
  // service is useful before the panel's strings load.
  function t(key, fallback) {
    var value = strings.t(key)
    return value === key ? fallback : value
  }

  function intValue(value, fallback) {
    var number = parseInt(value, 10)
    return isFinite(number) ? number : fallback
  }

  function intSetting(key, fallback, low, high) {
    if (!settings || settings[key] === undefined || settings[key] === null) return fallback
    var number = parseInt(settings[key], 10)
    if (!isFinite(number)) return fallback
    return Math.max(low, Math.min(high, number))
  }

  function localizedError(text) {
    var value = String(text || "")
    if (value === "") return ""
    if (value.indexOf("TUN needs CAP_NET_ADMIN") !== -1 || value.indexOf("TUN could not be enabled") !== -1 || value.indexOf("TUN interface did not appear") !== -1) return t("vpn.tunNotReady", "TUN access is not configured")
    if (value.indexOf("mihomo is not installed") !== -1) return t("vpn.coreMissing", "mihomo not installed")
    if (value.indexOf("no subscription configured") !== -1) return t("vpn.noSubscription", "No subscription")
    if (value.indexOf("system proxy could not be enabled") !== -1) return t("vpn.systemProxyFailed", "System proxy could not be enabled")
    if (value.indexOf("subscription fetch failed") !== -1) return t("vpn.subscriptionFailed", "Subscription download failed")
    if (value.indexOf("subscription is larger") !== -1) return t("vpn.subscriptionFailed", "Subscription download failed")
    if (value.indexOf("unsupported subscription format") !== -1) return t("vpn.subscriptionFormatFailed", "Unsupported subscription format")
    return value
  }

  function captureLabel(value) {
    if (value === "system") return t("vpn.captureSystem", "System proxy")
    if (value === "tun") return "TUN"
    return "SOCKS5"
  }

  function layersFrom(value) {
    var result = ({ socks: false, system: false, tun: false })
    if (value && typeof value === "object") {
      result.socks = !!value.socks
      result.system = !!value.system
      result.tun = !!value.tun
    }
    if (result.system) result.socks = true
    return result
  }

  function layersForMode(mode) {
    if (String(mode) === "system") return ({ socks: true, system: true, tun: false })
    if (String(mode) === "tun") return ({ socks: true, system: false, tun: true })
    return ({ socks: true, system: false, tun: false })
  }

  function primaryOf(layers) {
    if (layers && layers.tun) return "tun"
    if (layers && layers.system) return "system"
    return "socks"
  }

  function captureSummaryOf(layers) {
    if (!layers) return "socks"
    var parts = []
    if (layers.socks) parts.push("socks")
    if (layers.system) parts.push("system")
    if (layers.tun) parts.push("tun")
    return parts.join("+")
  }

  function layerShown(layer) {
    if (pendingLayer === layer) return pendingValue
    return !!(captureLayers && captureLayers[layer])
  }

  function applyStatus(text) {
    var data = null
    try { data = JSON.parse(String(text || "")) } catch (error) { return false }
    if (!data || typeof data !== "object" || data.ok === false) {
      if (data && data.error) lastError = String(data.error).slice(0, 400)
      return false
    }
    statusReady = true
    core = data.core && typeof data.core === "object" ? data.core : ({})
    connection = data.connection && typeof data.connection === "object" ? data.connection : ({})
    if (!connection.enabled) exitIp = ""
    else if (connection.exit_ip) exitIp = String(connection.exit_ip)
    if (connection.desired && !connection.enabled && core.running && !busy && !reconcileScheduled) {
      reconcileScheduled = true
      reconcileTimer.restart()
    }
    subscription = data.subscription && typeof data.subscription === "object" ? data.subscription : null
    nodes = Array.isArray(data.nodes) ? data.nodes : []
    settingsState = data.settings && typeof data.settings === "object" ? data.settings : ({})
    lastError = String(data.error || "").slice(0, 400)
    errorAt = intValue(data.error_at, 0)
    return true
  }

  function refresh() {
    if (statusProcess.running) {
      refreshPending = true
      return
    }
    if (actionProcess.running) return
    statusProcess.command = [helper, "status"]
    statusProcess.running = true
  }

  function refreshExitIp() {
    if (exitIpProcess.running || busy || !connected || !panelOpen) return
    exitIpProcess.command = [helper, "exit-ip"]
    exitIpProcess.running = true
  }

  Timer {
    id: reconcileTimer
    interval: 1200
    onTriggered: {
      root.reconcileScheduled = false
      if (root.desired && !root.connected && root.core.running && !root.busy) root.reconcile()
    }
  }

  Timer {
    id: subscriptionPoll
    interval: 30 * 60 * 1000
    repeat: true
    running: root.panelOpen && root.installed && !!root.subscription && !root.busy
    onTriggered: root.maybeRefreshSubscription()
  }

  function maybeRefreshSubscription() {
    if (!subscription || busy) return
    var updated = intValue(subscription.updated_at, 0)
    var hours = Math.max(1, intValue(subscription.interval_hours, 6))
    if (updated > 0 && (Date.now() / 1000 - updated) >= hours * 3600) refreshSubscription()
  }

  Timer {
    id: exitIpPoll
    interval: 15000
    repeat: true
    running: root.connected && root.panelOpen && !root.busy
    triggeredOnStart: true
    onTriggered: root.refreshExitIp()
  }

  Process {
    id: exitIpProcess
    command: [root.helper, "exit-ip"]
    stdout: StdioCollector { id: exitIpOut; waitForEnd: true }
    stderr: StdioCollector { id: exitIpErr; waitForEnd: true }
    onExited: function(exitCode) {
      if (exitCode !== 0) return
      try {
        var data = JSON.parse(String(exitIpOut.text || ""))
        if (data && data.ok && data.ip) root.exitIp = String(data.ip)
      } catch (error) {}
    }
  }

  Timer {
    id: poll
    interval: Math.max(2, root.panelOpen ? Math.min(root.refreshIntervalSec, 3) : 15) * 1000
    repeat: true
    running: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  Process {
    id: statusProcess
    command: [root.helper, "status"]
    stdout: StdioCollector { id: statusOut; waitForEnd: true }
    stderr: StdioCollector { id: statusErr; waitForEnd: true }
    onExited: function(exitCode) {
      if (exitCode !== 0 && !root.applyStatus(statusOut.text)) {
        var message = String(statusErr.text || "").trim()
        if (message === "") message = root.t("vpn.statusFailed", "Status check failed")
        root.lastError = message.slice(0, 400)
      }
      if (!root.statusReady) {
        root.statusReady = true
        if (root.lastError === "") root.lastError = root.t("vpn.statusFailed", "Status check failed")
      }
      if (root.refreshPending) {
        root.refreshPending = false
        Qt.callLater(root.refresh)
      }
    }
  }

  function startAction(args, inputText, name) {
    if (actionProcess.running) return false
    actionName = name || ""
    busy = true
    if (name === "test") testing = true
    if (name === "subscription") subscribing = true
    actionProcess.inputText = inputText || ""
    actionProcess.command = [helper].concat(args)
    actionProcess.running = true
    return true
  }

  Process {
    id: actionProcess
    property string inputText: ""
    stdinEnabled: true
    stdout: StdioCollector { id: actionOut; waitForEnd: true }
    stderr: StdioCollector { id: actionErr; waitForEnd: true }
    onStarted: {
      if (inputText !== "") {
        write(inputText)
        inputText = ""
      }
    }
    onExited: function(exitCode) {
      root.busy = false
      root.testing = false
      root.subscribing = false
      root.pendingCapture = ""
      root.pendingLayer = ""
      var payload = null
      try { payload = JSON.parse(String(actionOut.text || "")) } catch (error) { payload = null }
      if (payload && typeof payload === "object") {
        if (payload.ok === false) {
          root.lastError = String(payload.error || root.t("vpn.actionFailed", "Action failed")).slice(0, 400)
        } else if (root.actionName === "doctor") {
          root.doctorResult = payload
        } else {
          root.applyStatus(actionOut.text)
        }
      } else if (exitCode !== 0) {
        var message = String(actionErr.text || "").trim()
        if (message === "") message = root.t("vpn.actionFailed", "Action failed")
        root.lastError = message.slice(0, 400)
      }
      root.actionName = ""
      root.refresh()
    }
  }

  function reconcile() {
    root.startAction(["reconcile"], "", "reconcile")
  }

  function connect() {
    if (busy || !installed || !subscription) return false
    return startAction(["connect"], "", "connect")
  }

  function disconnect() {
    if (busy) return false
    return startAction(["disconnect"], "", "disconnect")
  }

  function toggle() {
    if (connected) return disconnect()
    return connect()
  }

  function setCapture(value) {
    if (busy || (value !== "socks" && value !== "system" && value !== "tun")) return false
    if (value === "tun" && !tunReady) {
      lastError = t("vpn.tunNotReady", "TUN access is not configured")
      return false
    }
    pendingCapture = value
    var layers = value === "system" ? "socks,system" : (value === "tun" ? "socks,tun" : "socks")
    var started = startAction(["capture", "set", layers], "", "capture")
    if (!started) pendingCapture = ""
    return started
  }

  function toggleCapture(layer) {
    if (busy || String(layer) === "") return false
    if (layer === "tun" && !tunReady) {
      lastError = t("vpn.tunNotReady", "TUN access is not configured")
      return false
    }
    pendingLayer = String(layer)
    pendingValue = !layerShown(String(layer))
    var started = startAction(["capture", "toggle", String(layer)], "", "capture")
    if (!started) pendingLayer = ""
    return started
  }

  function selectNode(name) {
    var value = String(name || "")
    if (busy || value === "") return false
    return startAction(["select", value], "", "select")
  }

  function testAll() {
    if (busy || !running) return false
    return startAction(["test"], "", "test")
  }

  function setSubscription(url) {
    var value = String(url || "").trim()
    if (value === "" || busy || subscribing) return false
    return startAction(["subscription", "set", "--stdin"], value + "\n", "subscription")
  }

  function refreshSubscription() {
    if (busy || !subscription) return false
    return startAction(["subscription", "refresh"], "", "subscription")
  }

  function setSetting(key, value) {
    if (busy) return false
    return startAction(["setting", "set", String(key), String(value)], "", "setting")
  }

  function removeSubscription() {
    if (busy) return false
    return startAction(["subscription", "remove"], "", "subscription")
  }

  function dismissError() {
    if (busy) return false
    return startAction(["clear-error"], "", "dismiss")
  }

  function runDoctor() {
    if (busy) return false
    return startAction(["doctor"], "", "doctor")
  }

  function openSetup() {
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation", helper, "setup"])
  }

  function installCore() {
    Quickshell.execDetached([
      "omarchy-launch-floating-terminal-with-presentation",
      "bash",
      "-lc",
      "omarchy pkg aur add mihomo-bin clash-geoip"
    ])
  }

  function copyText(text) {
    var value = String(text || "")
    if (value === "") return
    Quickshell.execDetached(["bash", "-c", "printf %s " + Util.shellQuote(value) + " | wl-copy"])
  }

  Component.onCompleted: {
    refresh()
    Qt.callLater(function() { root.reconcile() })
  }
}

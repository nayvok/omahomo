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
  property var profile: null
  property var profiles: []
  property var routingState: ({})
  property string exitIp: ""
  property var nodes: []
  property var settingsState: ({})
  property string lastError: ""
  property int errorAt: 0
  property var doctorResult: null
  property var lastSummary: null
  property string lastSummaryAction: ""

  property bool busy: false
  property bool testing: false
  property string actionName: ""
  property bool subscribing: false
  property string pendingCapture: ""
  property bool refreshPending: false
  property bool autoconnectTried: false
  property bool autoconnectRunning: false
  property bool selectionRestored: false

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
  readonly property string capture: pendingCapture !== "" ? pendingCapture : primaryOf(captureLayers)
  readonly property string mode: String(connection.mode || "rule")
  readonly property int port: intValue(connection.port, intValue(settingsState.port, 7890))
  readonly property bool tunReady: !!core.tun_caps
  readonly property bool tunIface: !!core.tun_iface
  readonly property string selected: String(connection.selected || settingsState.last_node || "AUTO")
  readonly property string selectedKind: String(connection.selected_kind || "auto")
  readonly property string autoNow: String(connection.auto_now || "")
  readonly property string provider: profile ? String(profile.provider || profile.name || "VPN") : ""
  readonly property bool hasProfiles: profiles.length > 0
  readonly property var routingProfiles: routingState && Array.isArray(routingState.profiles) ? routingState.profiles : []
  readonly property string routingId: routingState ? String(routingState.selected || "") : ""
  readonly property string routingError: routingState ? String(routingState.error || "") : ""
  readonly property string profileId: profile ? String(profile.id || "") : ""
  readonly property string profileName: profile ? String(profile.name || profile.provider || "") : ""
  readonly property string providerLabel: {
    if (!profile) return ""
    if (profile.kind === "manual") return root.t("vpn.manualTitle", "My servers")
    return profileName || provider || "VPN"
  }
  readonly property string errorText: localizedError(lastError)
  readonly property int nodeCount: profile ? intValue(profile.node_count, nodes.length) : nodes.length
  readonly property string statusTitle: {
    if (!statusReady) return root.t("vpn.checking")
    if (!installed) return root.t("vpn.coreMissing")
    if (lastError !== "") return root.t("vpn.error")
    if (busy) return root.t("vpn.working")
    if (!profile) return root.t("vpn.noProfiles", "No profiles")
    if (connected) return selectedKind === "auto" && autoNow !== "" ? autoNow : (selected === "AUTO" ? root.t("vpn.auto") : selected)
    return root.t("vpn.disconnected")
  }
  readonly property string tooltip: {
    if (!statusReady) return root.t("vpn.checking")
    if (!installed) return root.t("vpn.coreMissing")
    if (lastError !== "") return root.t("vpn.errorTooltip") + ": " + errorText
    if (busy) return root.t("vpn.working")
    if (!profile) return root.t("vpn.noProfiles", "No profiles")
    if (!connected) return root.t("vpn.disconnected") + " · " + providerLabel
    var node = selectedKind === "auto" && autoNow !== "" ? String(autoNow) : (selected === "AUTO" ? root.t("vpn.auto") : selected)
    return node + " · " + providerLabel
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
    if (value.indexOf("routing profile") !== -1 || value.indexOf("routing download") !== -1 || value.indexOf("routing url") !== -1 || value.indexOf("routing deeplink") !== -1) return t("vpn.routingFailed", "Routing profile could not be loaded")
    if (value.indexOf("at least one capture layer") !== -1) return t("vpn.captureLast", "At least one mode must stay on")
    if (value.indexOf("the system proxy needs SOCKS5") !== -1) return t("vpn.captureLocked", "Turn off the system proxy first — it relies on SOCKS5")
    if (value.indexOf("no profiles configured") !== -1) return t("vpn.noProfiles", "No profiles")
    if (value.indexOf("unknown capture layer") !== -1) return t("vpn.actionFailed", "Action failed")
    if (value.indexOf("unknown node") !== -1) return t("vpn.nodeUnknown", "Server not found")
    return value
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

  function layerShown(layer) {
    if (pendingLayer === layer) return pendingValue
    return !!(captureLayers && captureLayers[layer])
  }

  function applyStatus(text) {
    var data = null
    try { data = JSON.parse(String(text || "")) } catch (error) { return false }
    if (!data || typeof data !== "object") return false
    if (data.ok === false) {
      if (data.error) lastError = String(data.error).slice(0, 400)
      return false
    }
    statusReady = true
    // Merge instead of replace: actions and older helpers can return partial
    // payloads, and a missing key must never wipe what we already know.
    if (data.core && typeof data.core === "object") core = data.core
    if (data.connection && typeof data.connection === "object") {
      connection = data.connection
      if (!connection.enabled) exitIp = ""
      else if (connection.exit_ip !== undefined) exitIp = String(connection.exit_ip)
    }
    if (data.subscription !== undefined) subscription = data.subscription && typeof data.subscription === "object" ? data.subscription : null
    if (data.profile !== undefined) profile = data.profile && typeof data.profile === "object" ? data.profile : null
    if (Array.isArray(data.profiles)) profiles = data.profiles
    if (Array.isArray(data.nodes)) nodes = data.nodes
    if (data.routing && typeof data.routing === "object") routingState = data.routing
    if (data.settings && typeof data.settings === "object") settingsState = data.settings
    if (data.error !== undefined) lastError = String(data.error || "").slice(0, 400)
    if (data.error_at !== undefined) errorAt = intValue(data.error_at, 0)
    if (!root.autoconnectTried) {
      root.autoconnectTried = true
      if (root.settingsState.connect_on_login === true && !root.connected && root.hasProfiles) {
        Qt.callLater(function() { root.startAutoconnect() })
      }
    }
    if (!root.selectionRestored) {
      var wantedNode = String(root.settingsState.last_node || "")
      var needsRestore = root.connected && wantedNode !== "" && wantedNode !== "AUTO"
        && String(root.connection.selected || "") !== wantedNode
      if (!needsRestore) root.selectionRestored = true
      else if (root.startAction(["restore-selection"], "", "select")) root.selectionRestored = true
    }
    return true
  }

  function maybeScheduleReconcile() {
    if (desired && !connected && running && !busy && !reconcileScheduled) {
      reconcileScheduled = true
      reconcileTimer.restart()
    }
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
    if (!profile || profile.kind !== "subscription" || busy) return
    var updated = intValue(profile.updated_at, 0)
    var hours = Math.max(1, intValue(profile.interval_hours, 6))
    if (updated > 0 && (Date.now() / 1000 - updated) >= hours * 3600) refreshProfile(profile.id)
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
      // Apply whatever the helper printed, regardless of the exit code: a
      // status document with ok:true is still usable, and a non-zero exit
      // usually carries an error document we already merged.
      var applied = root.applyStatus(statusOut.text)
      if (!applied) {
        var message = String(statusErr.text || "").trim()
        if (message === "") message = root.t("vpn.statusFailed", "Status check failed")
        root.lastError = message.slice(0, 400)
        root.statusReady = true
      } else {
        root.maybeScheduleReconcile()
      }
      if (root.refreshPending) {
        root.refreshPending = false
        Qt.callLater(function() { root.refresh() })
      }
    }
  }

  function startAction(args, inputText, name) {
    if (actionProcess.running) return false
    actionName = name || ""
    busy = true
    if (name === "test") testing = true
    if (name === "subscription" || name === "profile") subscribing = true
    actionProcess.inputText = inputText || ""
    actionProcess.command = [helper].concat(args)
    actionProcess.running = true
    return true
  }

  Process {
    id: autoconnectProcess
    command: [root.helper, "autoconnect", "--wait", "45"]
    stdout: StdioCollector { id: autoconnectOut; waitForEnd: true }
    stderr: StdioCollector { id: autoconnectErr; waitForEnd: true }
    onExited: function(exitCode) {
      root.autoconnectRunning = false
      var payload = null
      try { payload = JSON.parse(String(autoconnectOut.text || "")) } catch (error) { payload = null }
      if (payload && typeof payload === "object") {
        if (payload.ok === false) {
          if (!root.connected) root.lastError = String(payload.error || root.t("vpn.actionFailed", "Action failed")).slice(0, 400)
        } else {
          root.applyStatus(autoconnectOut.text)
        }
      }
      root.refresh()
    }
  }

  function startAutoconnect() {
    if (root.autoconnectRunning || actionProcess.running || !root.hasProfiles) return false
    root.autoconnectRunning = true
    autoconnectProcess.running = true
    return true
  }

  Timer {
    id: actionWatchdog
    interval: 180000
    running: actionProcess.running
    onTriggered: {
      if (!actionProcess.running) return
      actionProcess.running = false
      root.busy = false
      root.testing = false
      root.subscribing = false
      root.pendingCapture = ""
      root.pendingLayer = ""
      root.actionName = ""
      root.lastError = root.t("vpn.actionTimeout", "The action timed out. Try again")
      root.refresh()
    }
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
      // A command that reads stdin needs EOF; without this it waits forever
      // and leaves the whole panel busy. Commands that ignore stdin are fine.
      stdinEnabled = false
    }
    onExited: function(exitCode) {
      var payload = null
      try { payload = JSON.parse(String(actionOut.text || "")) } catch (error) { payload = null }
      var applied = false
      if (payload && typeof payload === "object") {
        if (payload.summary && typeof payload.summary === "object") {
          root.lastSummary = payload.summary
          root.lastSummaryAction = root.actionName
        }
        if (payload.ok === false) {
          root.lastError = String(payload.error || root.t("vpn.actionFailed", "Action failed")).slice(0, 400)
        } else if (root.actionName === "doctor") {
          root.doctorResult = payload
        } else {
          applied = root.applyStatus(actionOut.text)
        }
      } else if (exitCode !== 0) {
        var message = String(actionErr.text || "").trim()
        if (message === "") message = root.t("vpn.actionFailed", "Action failed")
        root.lastError = message.slice(0, 400)
      }
      // Apply first, then release busy/pending so the UI never shows a
      // half-applied state between the two.
      root.busy = false
      root.testing = false
      root.subscribing = false
      root.pendingCapture = ""
      root.pendingLayer = ""
      root.actionName = ""
      if (applied) root.maybeScheduleReconcile()
      root.refresh()
    }
  }

  function reconcile() {
    root.startAction(["reconcile"], "", "reconcile")
  }

  function connect() {
    if (busy || !installed || !profile) return false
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
    return addSubscription(url)
  }

  function addSubscription(url) {
    var value = String(url || "").trim()
    if (value === "" || busy || subscribing) return false
    return startAction(["profile", "add-url", "--stdin"], value + "\n", "profile")
  }

  function addVless(text) {
    var value = String(text || "").trim()
    if (value === "" || busy || subscribing) return false
    return startAction(["profile", "add-link", "--stdin"], value + "\n", "profile")
  }

  function setRouting(id) {
    var value = String(id || "")
    if (value === "" || busy) return false
    return startAction(["routing", "set", value], "", "routing")
  }

  function addRouting(value) {
    var text = String(value || "").trim()
    if (text === "" || busy) return false
    return startAction(["routing", "import", "--stdin"], text + "\n", "routing")
  }

  function removeRouting(id) {
    var value = String(id || "")
    if (value === "" || busy) return false
    return startAction(["routing", "remove", value], "", "routing")
  }

  function refreshRouting(id) {
    var value = String(id || "")
    if (value === "" || busy) return false
    return startAction(["routing", "refresh", value], "", "routing")
  }

  function setActiveProfile(id) {
    var value = String(id || "")
    if (value === "" || busy) return false
    return startAction(["profile", "use", value], "", "profile")
  }

  function removeProfile(id) {
    var value = String(id || "")
    if (value === "" || busy) return false
    return startAction(["profile", "remove", value], "", "profile")
  }

  function refreshProfile(id) {
    var value = String(id || "")
    if (value === "" || busy) return false
    return startAction(["profile", "refresh", value], "", "profile")
  }

  function refreshAllProfiles() {
    if (busy || profiles.length === 0) return false
    return startAction(["profile", "refresh-all"], "", "profile")
  }

  function removeManualNode(profileId, node) {
    if (busy || String(profileId || "") === "" || String(node || "") === "") return false
    return startAction(["profile", "remove-node", String(profileId), String(node)], "", "profile")
  }

  function refreshSubscription() {
    if (busy || !profile) return false
    return refreshProfile(profile.id)
  }

  function setSetting(key, value) {
    if (busy) return false
    return startAction(["setting", "set", String(key), String(value)], "", "setting")
  }

  function removeSubscription() {
    if (busy || !profile || profile.kind !== "subscription") return false
    return removeProfile(profile.id)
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

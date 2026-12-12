import QtQuick
import Quickshell
import Quickshell.Io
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
  property var routingDetail: null
  property string routingDetailFor: ""
  property string routingDetailRequest: ""
  property string routingDetailPending: ""
  property bool mainGroupSelectable: true
  property string exitIp: ""
  property var nodes: []
  property var settingsState: ({})
  property string lastError: ""
  property int errorAt: 0
  property var doctorResult: null
  property var lastSummary: null

  property bool busy: false
  property bool testing: false
  property string actionName: ""
  property bool subscribing: false
  property bool adding: false
  property bool refreshPending: false
  property bool autoconnectTried: false
  property bool autoconnectRunning: false
  property bool startupRefreshDone: false
  property bool latencyProbeRunning: false
  property string latencyProbeKey: ""
  property bool selectionRestored: false
  property string copyBuffer: ""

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
  readonly property string routingSource: routingState ? String(routingState.source || "managed") : "managed"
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
  readonly property string tooltip: {
    if (!statusReady) return root.t("vpn.checking")
    if (!installed) return root.t("vpn.coreMissing")
    if (lastError !== "") return root.t("vpn.errorTooltip") + ": " + errorText
    if (busy) return root.t("vpn.working")
    if (!profile) return root.t("vpn.noProfiles", "No profiles")
    if (!connected) return root.t("vpn.disconnected") + " · " + providerLabel
    var node = selectedKind === "auto" && autoNow !== "" ? String(autoNow) : (selected === "AUTO" ? root.t("vpn.auto") : selected)
    return root.compact(node, 64) + " · " + root.compact(providerLabel, 48)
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

  function compact(value, limit) {
    var text = String(value || "").replace(/\s+/g, " ").trim()
    return text.length > limit ? text.slice(0, limit - 1) + "…" : text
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
    if (value.indexOf("another omahomo command is running") !== -1) return t("vpn.busyCommand", "Another VPN action is already running")
    if (value.indexOf("subscription url must be http(s)") !== -1 || value.indexOf("subscription url must not embed credentials") !== -1) return t("vpn.subscriptionUrlFailed", "The subscription link must be HTTP(S)")
    if (value.indexOf("mihomo did not reload") !== -1) return t("vpn.coreRejected", "mihomo rejected the configuration")
    if (value.indexOf("command failed") !== -1) return t("vpn.actionFailed", "Action failed")
    if (value.indexOf("TUN needs CAP_NET_ADMIN") !== -1 || value.indexOf("TUN could not be enabled") !== -1 || value.indexOf("TUN interface did not appear") !== -1) return t("vpn.tunNotReady", "TUN access is not configured")
    if (value.indexOf("mihomo is not installed") !== -1) return t("vpn.coreMissing", "mihomo not installed")
    if (value.indexOf("mihomo is not running") !== -1) return t("vpn.coreNotRunning", "mihomo is not running")
    if (value.indexOf("mihomo rejected") !== -1) return t("vpn.coreRejected", "mihomo rejected the configuration")
    if (value.indexOf("no subscription configured") !== -1) return t("vpn.noSubscription", "No subscription")
    if (value.indexOf("system proxy could not be enabled") !== -1) return t("vpn.systemProxyFailed", "System proxy could not be enabled")
    if (value.indexOf("subscription fetch failed") !== -1 || value.indexOf("subscription returned HTTP") !== -1 || value.indexOf("subscription is larger") !== -1 || value.indexOf("subscription returned no content") !== -1 || value.indexOf("subscription proxy port") !== -1 || value.indexOf("redirected to an unsupported") !== -1) return t("vpn.subscriptionFailed", "Subscription download failed")
    if (value.indexOf("unsupported subscription format") !== -1) return t("vpn.subscriptionFormatFailed", "Unsupported subscription format")
    if (value.indexOf("subscription links") !== -1) return t("vpn.subscriptionLinksFailed", "The subscription has no servers this app can add")
    if (value.indexOf("subscription has too many servers") !== -1 || value.indexOf("profile has too many servers") !== -1) return t("vpn.subscriptionTooMany", "The subscription has too many servers")
    if (value.indexOf("profile server name is too long") !== -1 || value.indexOf("profile server name contains control") !== -1 || value.indexOf("duplicate server names") !== -1 || value.indexOf("reserved server name") !== -1 || value.indexOf("empty server name") !== -1) return t("vpn.subscriptionInvalid", "The subscription contains invalid server names")
    if (value.indexOf("unknown routing profile") !== -1) return t("vpn.routingUnknown", "Routing profile not found")
    if (value.indexOf("routing profile is not selected") !== -1) return t("vpn.routingNotSelected", "Select this routing profile first")
    if (value.indexOf("built-in routing cannot auto-update") !== -1) return t("vpn.routingNoAuto", "Built-in routing does not update from a link")
    if (value.indexOf("routing update interval is invalid") !== -1) return t("vpn.updateIntervalInvalid", "Interval must be 1–168 hours")
    if (value.indexOf("routing profile has no update url") !== -1) return t("vpn.routingNoUrl", "This routing profile has no update link")
    if (value.indexOf("routing profile has no rule providers") !== -1) return t("vpn.routingNoProviders", "This routing profile has no rule providers")
    if (value.indexOf("controller unavailable") !== -1) return t("vpn.coreUnavailable", "Connect first: the core is not running")
    if (value.indexOf("routing yaml") !== -1 || value.indexOf("routing rule") !== -1 || value.indexOf("routing proxy group") !== -1 || value.indexOf("routing rule provider") !== -1 || value.indexOf("routing download redirected") !== -1) return t("vpn.routingYamlInvalid", "Check the mihomo routing YAML")
    if (value.indexOf("routing profile") !== -1 || value.indexOf("routing download") !== -1 || value.indexOf("routing url") !== -1) return t("vpn.routingFailed", "Routing profile could not be loaded")
    if (value.indexOf("at least one capture layer") !== -1) return t("vpn.captureLast", "At least one mode must stay on")
    if (value.indexOf("the system proxy needs SOCKS5") !== -1) return t("vpn.captureLocked", "Turn off the system proxy first — it relies on SOCKS5")
    if (value.indexOf("no profiles configured") !== -1 || value.indexOf("no subscriptions configured") !== -1) return t("vpn.noProfiles", "No profiles")
    if (value.indexOf("unknown profile") !== -1) return t("vpn.profileUnknown", "Profile not found")
    if (value.indexOf("profile has no servers") !== -1) return t("vpn.profileNoServers", "This profile has no servers")
    if (value.indexOf("profile cache is missing") !== -1) return t("vpn.profileCacheMissing", "Profile data is missing; refresh it")
    if (value.indexOf("only subscriptions can be refreshed") !== -1) return t("vpn.subscriptionOnly", "Only subscriptions can be refreshed")
    if (value.indexOf("empty subscription") !== -1) return t("vpn.emptySubscription", "Paste a subscription link")
    if (value.indexOf("empty link") !== -1 || value.indexOf("empty input") !== -1) return t("vpn.emptyLink", "Paste a link or a YAML profile")
    if (value.indexOf("profile must be a Clash") !== -1 || value.indexOf("profile has no proxies") !== -1 || value.indexOf("profile is empty") !== -1 || value.indexOf("profile is larger") !== -1 || value.indexOf("proxy-providers are not supported") !== -1 || value.indexOf("profile has no servers") !== -1) return t("vpn.yamlInvalid", "Check the YAML profile")
    if (value.indexOf("native mode is unavailable") !== -1 || value.indexOf("native mode needs") !== -1 || value.indexOf("provider rules are unavailable") !== -1) return t("vpn.providerRulesUnavailable", "This profile cannot use its own rules")
    if (value.indexOf("only local profiles can be edited") !== -1) return t("vpn.localOnly", "Only local YAML profiles can be edited")
    if (value.indexOf("link input is too large") !== -1 || value.indexOf("link is too long") !== -1) return t("vpn.linksTooLarge", "The link input is too large")
    if (value.indexOf("too many links") !== -1 || value.indexOf("too many nodes") !== -1) return t("vpn.linksTooMany", "Too many links")
    if (value.indexOf("no valid links") !== -1 || value.indexOf("unsupported link type") !== -1 || value.indexOf("not a vless link") !== -1) return t("vpn.noValidLinks", "No valid server links")
    if (value.indexOf("neither a subscription") !== -1) return t("vpn.unknownInput", "Not a subscription, a server link or YAML")
    if (value.indexOf("invalid vless") !== -1 || value.indexOf("invalid vmess") !== -1 || value.indexOf("invalid ss") !== -1 || value.indexOf("invalid tuic") !== -1 || value.indexOf("invalid server") !== -1 || value.indexOf("missing server") !== -1 || value.indexOf("missing vless") !== -1 || value.indexOf("missing trojan") !== -1 || value.indexOf("missing hysteria2") !== -1 || value.indexOf("unsupported vless") !== -1 || value.indexOf("unsupported transport") !== -1 || value.indexOf("unsupported vmess") !== -1 || value.indexOf("unsupported trojan") !== -1 || value.indexOf("unsupported hysteria2") !== -1 || value.indexOf("unsupported tuic") !== -1 || value.indexOf("reality requires") !== -1 || value.indexOf("malformed percent") !== -1 || value.indexOf("malformed link") !== -1 || value.indexOf("too many alpn") !== -1 || value.indexOf("ss plugins") !== -1 || value.indexOf("credentials") !== -1 || value.indexOf("obfs") !== -1) return t("vpn.linkInvalid", "Check the server link")
    if (value.indexOf("not a manual profile") !== -1) return t("vpn.manualOnly", "Only the My servers profile can be edited")
    if (value.indexOf("built-in routing cannot be removed") !== -1) return t("vpn.builtinRouting", "Built-in routing cannot be removed")
    if (value.indexOf("port out of range") !== -1 || value.indexOf("Port must be") !== -1) return t("vpn.portInvalid", "Port must be between 1024 and 65535")
    if (value.indexOf("unknown setting") !== -1) return t("vpn.unknownSetting", "Unknown setting")
    if (value.indexOf("not connected") !== -1) return t("vpn.notConnected", "Not connected")
    if (value.indexOf("unknown capture") !== -1 || value.indexOf("unknown capture layer") !== -1) return t("vpn.actionFailed", "Action failed")
    if (value.indexOf("unknown node") !== -1) return t("vpn.nodeUnknown", "Server not found")
    if (value.indexOf("empty node name") !== -1) return t("vpn.nodeUnknown", "Server not found")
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

  // A status poll returns the same profile, node and routing documents every
  // few seconds. Assigning a fresh but identical value still emits the change
  // signal, which recreates every Repeater row and resets ListView scrolling.
  // Compare small JSON documents before assigning them.
  function sameValue(a, b) {
    try { return JSON.stringify(a) === JSON.stringify(b) } catch (error) { return false }
  }

  function applyStatus(text) {
    var data = null
    try { data = JSON.parse(String(text || "")) } catch (error) { return false }
    if (!data || typeof data !== "object") return false
    if (data.ok === false) {
      if (data.error) lastError = String(data.error).slice(0, 400)
      // A valid error document is still a successful status exchange. Do not
      // let the generic "status check failed" fallback overwrite its reason.
      statusReady = true
      return true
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
    if (data.subscription !== undefined) {
      var nextSubscription = data.subscription && typeof data.subscription === "object" ? data.subscription : null
      if (!sameValue(subscription, nextSubscription)) subscription = nextSubscription
    }
    if (data.profile !== undefined) {
      var nextProfile = data.profile && typeof data.profile === "object" ? data.profile : null
      if (!sameValue(profile, nextProfile)) profile = nextProfile
    }
    if (Array.isArray(data.profiles) && !sameValue(profiles, data.profiles)) profiles = data.profiles
    if (Array.isArray(data.nodes) && !sameValue(nodes, data.nodes)) nodes = data.nodes
    if (data.main_group_selectable !== undefined) mainGroupSelectable = data.main_group_selectable !== false
    if (data.routing && typeof data.routing === "object" && !sameValue(routingState, data.routing)) routingState = data.routing
    if (data.settings && typeof data.settings === "object" && !sameValue(settingsState, data.settings)) settingsState = data.settings
    if (data.error !== undefined) lastError = String(data.error || "").slice(0, 400)
    if (data.error_at !== undefined) errorAt = intValue(data.error_at, 0)
    if (!root.autoconnectTried) {
      root.autoconnectTried = true
      if (root.settingsState.connect_on_login === true && !root.connected && root.hasProfiles) {
        Qt.callLater(function() { root.startAutoconnect() })
      }
    }
    if (!root.startupRefreshDone) startupRefreshTimer.restart()
    if (root.panelOpen) latencyProbeTimer.restart()
    if (!root.selectionRestored) {
      var wantedNode = String(root.settingsState.last_node || "")
      var needsRestore = root.connected && wantedNode !== "" && wantedNode !== "AUTO"
        && String(root.connection.selected || "") !== wantedNode
      if (!needsRestore) {
        // Do not give up while the core is still coming up: the first status
        // can arrive before mihomo is connected, and the saved server must
        // still be restored once it is.
        if (root.connected || wantedNode === "" || wantedNode === "AUTO") root.selectionRestored = true
      } else if (root.startAction(["restore-selection"], "", "select")) {
        root.selectionRestored = true
      }
    }
    return true
  }

  function maybeScheduleReconcile() {
    if (desired && !connected && !busy && !reconcileScheduled) {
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
      if (root.desired && !root.connected && !root.busy) root.reconcile()
    }
  }

  Timer {
    id: subscriptionPoll
    // Runs even when the panel is closed; the helper checks the per-profile
    // interval and returns immediately when nothing is due.
    interval: 15 * 60 * 1000
    repeat: true
    running: root.installed && (root.hasProfiles || root.routingProfiles.length > 0)
    onTriggered: if (!root.autoconnectRunning) root.refreshDue(true)
  }

  Timer {
    id: startupRefreshTimer
    interval: 1500
    repeat: false
    onTriggered: root.maybeStartupRefresh()
  }

  Timer {
    id: latencyProbeTimer
    interval: 800
    repeat: false
    onTriggered: root.maybeProbeLatency()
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

  Process {
    id: routingDetailProcess
    command: [root.helper, "routing", "show"]
    stdout: StdioCollector { id: routingDetailOut; waitForEnd: true }
    stderr: StdioCollector { id: routingDetailErr; waitForEnd: true }
    onExited: function(exitCode) {
      var data = null
      try { data = JSON.parse(String(routingDetailOut.text || "")) } catch (error) { data = null }
      var requested = root.routingDetailRequest
      var wanted = root.routingDetailFor
      // An old request that finishes after the user opened another profile
      // must not paint its error (or its data) under the new profile.
      if (requested === wanted && requested !== "") {
        if (data && data.ok === true && data.profile && String(data.profile.id || "") === requested) {
          root.routingDetail = data
        } else if (data && data.ok === false) {
          root.routingDetail = { ok: false, error: String(data.error || "") }
        } else if (!data && exitCode !== 0) {
          root.routingDetail = { ok: false, error: String(routingDetailErr.text || "").trim() }
        }
      }
      if (root.routingDetailPending !== "") {
        var next = root.routingDetailPending
        root.routingDetailPending = ""
        Qt.callLater(function() { root.loadRoutingDetail(next) })
      }
    }
  }

  Timer {
    id: poll
    interval: Math.max(2, root.refreshIntervalSec) * 1000
    repeat: true
    running: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  Process {
    id: probeProcess
    command: [root.helper, "probe"]
    stdout: StdioCollector { id: probeOut; waitForEnd: true }
    stderr: StdioCollector { id: probeErr; waitForEnd: true }
    onExited: function(exitCode) {
      root.latencyProbeRunning = false
      var payload = null
      try { payload = JSON.parse(String(probeOut.text || "")) } catch (error) { payload = null }
      if (exitCode === 0 && payload && typeof payload === "object" && payload.ok !== false) {
        // Do not apply this snapshot wholesale: the user may have started a
        // connect or disconnect while the delay request was in flight. Ask for
        // fresh status instead, so the probe can never undo that action.
        root.refresh()
      } else {
        // Allow a later panel open or reconnect to try again.
        root.latencyProbeKey = ""
      }
    }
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
    if (name === "profile" || name === "routing" || name === "select" || name === "refresh-due") lastSummary = null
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
      if (!root.startupRefreshDone) startupRefreshTimer.restart()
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
      root.adding = false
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
        if (payload.summary && typeof payload.summary === "object" && root.actionName !== "refresh-due") {
          root.lastSummary = payload.summary
        }
        if (payload.ok === false) {
          var actionError = String(payload.error || "")
          // A row can outlive a profile for one status poll.  Treat that as a
          // stale UI, not a VPN failure: refresh the list instead of painting
          // an error banner that survives the next screen change.
          if (actionError.indexOf("unknown routing profile") !== -1
              || actionError.indexOf("routing profile is not selected") !== -1) {
            Qt.callLater(function() { root.refresh() })
          } else if (payload.code !== "busy" && root.actionName !== "refresh-due") {
            // Another bar instance winning the shared helper lock is transient;
            // do not paint the widget red for it.
            root.lastError = String(payload.error || root.t("vpn.actionFailed", "Action failed")).slice(0, 400)
          }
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
      var wasRouting = root.actionName === "routing" || root.actionName === "setting"
      var routingDueChanged = false
      if (root.actionName === "refresh-due" && payload && payload.summary
          && root.routingDetailFor !== "") {
        var routingIds = []
        if (Array.isArray(payload.summary.routing_updated))
          routingIds = routingIds.concat(payload.summary.routing_updated)
        if (Array.isArray(payload.summary.routing_checked))
          routingIds = routingIds.concat(payload.summary.routing_checked)
        if (Array.isArray(payload.summary.routing_failed)) {
          for (var failedIndex = 0; failedIndex < payload.summary.routing_failed.length; failedIndex++) {
            var failure = payload.summary.routing_failed[failedIndex]
            if (failure && failure.id) routingIds.push(String(failure.id))
          }
        }
        routingDueChanged = routingIds.indexOf(root.routingDetailFor) !== -1
      }
      root.busy = false
      root.testing = false
      root.subscribing = false
      root.adding = false
      root.pendingLayer = ""
      root.actionName = ""
      if (applied) root.maybeScheduleReconcile()
      if ((wasRouting || routingDueChanged) && root.routingDetailFor !== "") {
        root.loadRoutingDetail(root.routingDetailFor)
      }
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
    return startAction(["select", "--", value], "", "select")
  }

  function testAll() {
    if (busy || !running) return false
    return startAction(["test"], "", "test")
  }

  function addAuto(text) {
    var value = String(text || "")
    if (value.trim() === "" || busy || subscribing) return false
    var started = startAction(["profile", "add-auto", "--stdin"], value + "\n", "profile")
    if (started) adding = true
    return started
  }

  function setProfileSource(id, text) {
    var value = String(id || "")
    var body = String(text || "")
    if (value === "" || body.trim() === "" || busy) return false
    return startAction(["profile", "set-source", value, "--stdin"], body + "\n", "profile")
  }

  function renameProfile(id, name) {
    var value = String(id || "")
    if (value === "" || String(name || "").trim() === "" || busy) return false
    return startAction(["profile", "rename", value, String(name).trim()], "", "profile")
  }

  function setProfileOptions(id, options) {
    var value = String(id || "")
    if (value === "" || busy || !options || typeof options !== "object") return false
    return startAction(
      ["profile", "set-options", value, "--stdin"],
      JSON.stringify(options) + "\n",
      "profile"
    )
  }

  function setRoutingOptions(id, options) {
    var value = String(id || "")
    if (value === "" || busy || !options || typeof options !== "object") return false
    if (!hasRoutingId(value)) return false
    return startAction(
      ["routing", "set-options", value, "--stdin"],
      JSON.stringify(options) + "\n",
      "routing"
    )
  }

  function refreshDue(startup) {
    if (busy || !installed || (!hasProfiles && routingProfiles.length === 0)) return false
    var args = ["profile", "refresh-due"]
    if (startup === true) args.push("--startup")
    return startAction(args, "", "refresh-due")
  }

  function maybeStartupRefresh() {
    if (startupRefreshDone || !statusReady || !installed
        || (!hasProfiles && routingProfiles.length === 0)) return false
    // Let autoconnect finish first: starting a refresh would take the action
    // slot and make the login connect give up.
    if (busy || autoconnectRunning) return false
    if (!refreshDue(true)) return false
    startupRefreshDone = true
    return true
  }

  function maybeProbeLatency() {
    if (!panelOpen || !statusReady || !connected || busy || latencyProbeRunning) return false
    var key = String(selected) + "|" + String(selectedKind) + "|" + String(autoNow)
    if (key === latencyProbeKey) return false
    latencyProbeKey = key
    latencyProbeRunning = true
    probeProcess.running = true
    return true
  }

  onPanelOpenChanged: {
    if (!panelOpen) return
    // Measure again on every open: a number from an earlier session is not a
    // current latency, so it should never be shown as one. If a probe is
    // already in flight, that request is current enough.
    if (!latencyProbeRunning) latencyProbeKey = ""
    latencyProbeTimer.restart()
  }
  onBusyChanged: if (!busy) { startupRefreshTimer.restart(); latencyProbeTimer.restart() }
  onConnectedChanged: {
    if (connected && panelOpen) latencyProbeTimer.restart()
    else if (!connected) latencyProbeKey = ""
  }

  function hasRoutingId(id) {
    var value = String(id || "")
    if (value === "builtin:global" || value === "builtin:lan") return true
    if (value === "" || value.indexOf("builtin:") === 0) return false
    for (var i = 0; i < routingProfiles.length; i++) {
      if (String(routingProfiles[i].id || "") === value) return true
    }
    return false
  }

  function clearRoutingDetail() {
    routingDetailFor = ""
    routingDetailRequest = ""
    routingDetailPending = ""
    routingDetail = null
  }

  function setRoutingMode(value) {
    var mode = String(value || "")
    if (mode === "" || busy) return false
    if (!hasRoutingId(mode)) {
      root.refresh()
      return false
    }
    return startAction(["routing", "use", mode], "", "routing")
  }

  function addRouting(value, name) {
    var text = String(value || "").trim()
    if (text === "" || busy) return false
    var args = ["routing", "import", "--stdin"]
    var label = String(name || "").trim()
    if (label !== "") args.push("--name", label)
    return startAction(args, text + "\n", "routing")
  }

  function saveRouting(id, name, value) {
    var text = String(value || "").trim()
    var profileId = String(id || "")
    var label = String(name || "").trim()
    if (text === "" || busy) return false
    if (profileId === "") return addRouting(text, label)
    var args = ["routing", "edit", profileId, "--stdin"]
    if (label !== "") args.push("--name", label)
    return startAction(args, text + "\n", "routing")
  }

  function renameRouting(id, name) {
    var value = String(id || "")
    var label = String(name || "").trim()
    if (value === "" || label === "" || busy || !hasRoutingId(value)) return false
    return startAction(["routing", "rename", value, label], "", "routing")
  }

  function removeRouting(id) {
    var value = String(id || "")
    if (value === "" || busy || !hasRoutingId(value)) return false
    return startAction(["routing", "remove", value], "", "routing")
  }

  function refreshRouting(id) {
    var value = String(id || "")
    if (value === "" || busy || !hasRoutingId(value)) return false
    return startAction(["routing", "refresh", value], "", "routing")
  }

  function resetRouting(id) {
    var value = String(id || "")
    if (value === "" || busy || !hasRoutingId(value)) return false
    return startAction(["routing", "reset", value], "", "routing")
  }

  function refreshRoutingProviders(id) {
    var value = String(id || "")
    if (value === "" || busy || !hasRoutingId(value)) return false
    if (String(root.routingId || "") !== value) return false
    return startAction(["routing", "providers-refresh", value], "", "routing")
  }

  function loadRoutingDetail(id) {
    var value = String(id || "")
    if (value === "" || !hasRoutingId(value)) {
      clearRoutingDetail()
      return false
    }
    var previous = routingDetailFor
    routingDetailFor = value
    // Refreshing the same profile must not collapse the details page into its
    // loading state: keep the current document until the new one arrives.
    if (previous !== value) routingDetail = null
    if (routingDetailProcess.running) {
      routingDetailPending = value
      return true
    }
    routingDetailRequest = value
    routingDetailProcess.command = [helper, "routing", "show", value]
    routingDetailProcess.running = true
    return true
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

  function setSetting(key, value) {
    if (busy) return false
    return startAction(["setting", "set", String(key), String(value)], "", "setting")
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
      "omarchy pkg aur add mihomo-bin"
    ])
  }

  function copyText(text) {
    var value = String(text || "")
    if (value === "" || copyProcess.running) return
    copyBuffer = value
    copyProcess.running = true
  }

  // Copy through stdin instead of a shell: the report contains arbitrary
  // profile and server names, and a quoted `bash -c` is needless attack surface.
  Process {
    id: copyProcess
    command: ["wl-copy"]
    stdinEnabled: true
    onStarted: {
      if (root.copyBuffer !== "") write(root.copyBuffer)
      stdinEnabled = false
    }
    onExited: root.copyBuffer = ""
  }

  Component.onCompleted: {
    // Status decides whether a reconcile is needed; doing it here on every
    // monitor would race the same lock before the first status arrives.
    refresh()
  }
}

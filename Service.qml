import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import "Model.js" as Model

// Shared state for every bar instance. The Python helper owns the mihomo
// lifecycle, the subscription and the OS proxy; this service only polls it and
// serialises the UI's actions.
Item {
  id: root

  property var settings: ({})
  property bool panelOpen: false
  property int refreshIntervalSec: intSetting("refreshIntervalSec", 5, 2, 60)
  onSettingsChanged: refreshIntervalSec = intSetting("refreshIntervalSec", 5, 2, 60)

  readonly property string helper: decodeURIComponent(Qt.resolvedUrl("bin/omahomo").toString().replace(/^file:\/\//, ""))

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
  property bool exitIpFailed: false
  property var nodes: []
  property var settingsState: ({})
  property var dnsState: ({})
  property var dnsTestResult: null
  property string dnsNotice: ""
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
  property bool latencyFullProbePending: false
  property bool selectionRestored: false
  property bool selectionRestoreQueued: false
  property string copyBuffer: ""
  property bool errorLocal: false
  property int actionSerial: 0
  property int statusRequestSerial: -1
  property bool actionAborted: false
  property string exitIpKey: ""

  readonly property bool installed: !!core.installed
  property bool installingCore: false
  property bool setupLaunching: false
  property bool pendingTunEnable: false
  property bool pendingTunAction: false
  onInstalledChanged: {
    if (installed) {
      installingCore = false
      installWatchdog.stop()
    }
  }
  onTunCoreReadyChanged: {
    if (tunCoreReady) {
      installingCore = false
      installWatchdog.stop()
      if (setupLaunching) setupWatchdog.restart()
      if (tunSetupPrompt || pendingTunEnable) tunSetupPromptTimer.restart()
    }
  }
  onTunCapsChanged: root.settleTunSetupIfReady()
  onTunReadyChanged: {
    if (!tunReady) return
    setupLaunching = false
    setupWatchdog.stop()
    if (root.settleTunSetupIfReady()) return
    // The unit is configured but the active service does not carry its
    // capabilities yet. Keep the original request bounded by the prompt
    // timer; a capability change after it expires must not enable TUN.
    if (tunSetupPrompt || pendingTunEnable) tunSetupPromptTimer.restart()
  }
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
  // TUN works when the current process carries the capabilities OR the
  // service is installed and enabled, but never through an outdated unit.
  readonly property bool tunOutdated: core.unit_outdated === true
  readonly property bool tunCoreReady: !!core.tun_core
  readonly property bool tunCaps: !!core.tun_caps
  readonly property bool tunReady: !root.tunOutdated && (!!core.tun_caps || !!core.unit_enabled)
  readonly property bool tunIface: !!core.tun_iface
  readonly property string selected: String(connection.selected || settingsState.last_node || "AUTO")
  readonly property string selectedKind: String(connection.selected_kind || "auto")
  readonly property string autoNow: String(connection.auto_now || "")
  readonly property string provider: profile ? String(profile.provider || profile.name || "VPN") : ""
  readonly property bool hasProfiles: profiles.length > 0
  readonly property var routingProfiles: routingState && Array.isArray(routingState.profiles) ? routingState.profiles : []
  readonly property string routingId: routingState ? String(routingState.selected || "") : ""
  readonly property string routingSource: routingState ? String(routingState.source || "managed") : "managed"
  readonly property bool routingProviderAvailable: routingState
    ? routingState.provider_available === true
    : false
  readonly property string routingError: routingState ? String(routingState.error || "") : ""
  readonly property string profileId: profile ? String(profile.id || "") : ""
  readonly property string profileName: profile ? String(profile.name || profile.provider || "") : ""
  readonly property string providerLabel: {
    if (!profile) return ""
    if (profile.kind === "manual") return root.t("vpn.manualTitle", "My servers")
    return profileName || provider || "VPN"
  }
  readonly property string errorText: localizedError(lastError)
  readonly property var errorInfo: describeError(lastError)
  readonly property string errorAction: errorInfo.action
  readonly property string errorActionLabel: errorInfo.label
  readonly property string errorHint: errorInfo.hint
  property bool tunSetupPrompt: false
  readonly property int nodeCount: profile ? intValue(profile.node_count, nodes.length) : nodes.length
  readonly property string tooltip: {
    if (!statusReady) return root.t("vpn.checking")
    if (!installed) return root.t("vpn.coreMissing")
    if (lastError !== "") return root.t("vpn.errorTooltip") + ": " + root.plain(errorText, 160)
    if (busy) return root.t("vpn.working")
    if (!profile) return root.t("vpn.noProfiles", "No profiles")
    if (!connected) return root.t("vpn.disconnected") + " · " + root.plain(providerLabel, 48)
    var node = selectedKind === "auto" && autoNow !== "" ? String(autoNow) : (selected === "AUTO" ? root.t("vpn.auto") : selected)
    return root.plain(node, 64) + " · " + root.plain(providerLabel, 48)
  }

  // The bar tooltip and panel headers are rendered by Omarchy components
  // whose Text format this plugin cannot set. Provider titles and server
  // names are untrusted, so strip markup before handing them over.
  function plain(value, limit) {
    return Model.plainText(value, limit)
  }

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
    if (value.indexOf("service is outdated") !== -1) return t("vpn.tunOutdated", "The TUN service needs to be set up again")
    if (value.indexOf("TUN needs CAP_NET_ADMIN") !== -1) return t("vpn.tunNotReady", "TUN access is not configured")
    if (value.indexOf("TUN could not be enabled") !== -1 || value.indexOf("TUN interface did not appear") !== -1) return t("vpn.tunEnableFailed", "Could not enable TUN")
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
    if (value.indexOf("dns ") !== -1 || value.indexOf("unknown dns") !== -1) return t("vpn.dnsInvalid", "Check the DNS settings")
    if (value.indexOf("unknown setting") !== -1) return t("vpn.unknownSetting", "Unknown setting")
    if (value.indexOf("not connected") !== -1) return t("vpn.notConnected", "Not connected")
    if (value.indexOf("unknown capture") !== -1 || value.indexOf("unknown capture layer") !== -1) return t("vpn.actionFailed", "Action failed")
    if (value.indexOf("unknown node") !== -1) return t("vpn.nodeUnknown", "Server not found")
    if (value.indexOf("empty node name") !== -1) return t("vpn.nodeUnknown", "Server not found")
    return value
  }

  // A persisted error can outlive the condition that produced it (mihomo was
  // installed, a profile was added, TUN was set up). Hide it once status
  // proves the cause is gone.
  function errorIsResolved(text) {
    var value = String(text || "")
    if (value.indexOf("mihomo is not installed") !== -1) return root.installed
    if (value.indexOf("mihomo is not running") !== -1) return root.running
    if (value.indexOf("controller unavailable") !== -1) return root.running
    if (value.indexOf("no profiles") !== -1 || value.indexOf("no subscriptions") !== -1) return root.hasProfiles
    if (value.indexOf("service is outdated") !== -1
        || value.indexOf("TUN needs CAP_NET_ADMIN") !== -1) {
      return root.tunReady && (!root.captureLayers.tun || root.tunIface)
    }
    return false
  }

  // Describe an error with a concrete next step. A generic "open settings"
  // button only repeated the same message on another page, so an action is
  // offered only when it can actually change the outcome.
  function describeError(text) {
    var value = String(text || "")
    function info(action, labelKey, labelFallback, hintKey, hintFallback) {
      return {
        message: localizedError(value),
        action: action,
        label: action === "" ? "" : t(labelKey, labelFallback),
        hint: t(hintKey, hintFallback)
      }
    }
    if (value === "") return { message: "", action: "", label: "", hint: "" }
    if (value.indexOf("another omahomo command is running") !== -1
        || value === t("vpn.busyCommand", "Another VPN action is already running")) {
      return info("", "", "", "vpn.errorBusyHint", "Wait for the current action to finish.")
    }
    if (value.indexOf("service is outdated") !== -1) {
      return info("setup", "vpn.setupTun", "Set up TUN", "vpn.tunOutdatedHint",
        "The installed TUN service is from an older version. Run Set up TUN again; Omahomo asks for your password.")
    }
    if (value.indexOf("TUN needs CAP_NET_ADMIN") !== -1
        || value === t("vpn.tunNotReady", "TUN access is not configured")) {
      return info("setup", "vpn.setupTun", "Set up TUN", "vpn.errorTunHint",
        "TUN needs a one-time system setup. Omahomo asks for your password.")
    }
    if (value.indexOf("TUN could not be enabled") !== -1
        || value.indexOf("TUN interface did not appear") !== -1) {
      if (root.tunReady) {
        return info("diagnostics", "vpn.doctor", "Run diagnostics", "vpn.errorTunRuntimeHint",
          "The TUN service is set up, but enabling TUN failed. Run diagnostics or try choosing TUN again.")
      }
      return info("setup", "vpn.setupTun", "Set up TUN", "vpn.errorTunHint",
        "TUN needs a one-time system setup. Omahomo asks for your password.")
    }
    if (value.indexOf("mihomo is not installed") !== -1
        || value === t("vpn.coreMissing", "mihomo not installed")) {
      return info("install", "vpn.installCore", "Install mihomo", "vpn.errorInstallHint",
        "Omahomo installs mihomo from the AUR in a terminal window.")
    }
    if (value.indexOf("mihomo is not running") !== -1
        || value.indexOf("controller unavailable") !== -1
        || value.indexOf("system proxy could not be enabled") !== -1) {
      return info("connect", "vpn.connect", "Connect", "vpn.errorConnectHint",
        "Connect again to start the core with the current settings.")
    }
    if (value.indexOf("subscription fetch failed") !== -1
        || value.indexOf("subscription returned HTTP") !== -1
        || value.indexOf("subscription is larger") !== -1
        || value.indexOf("subscription returned no content") !== -1
        || value.indexOf("subscription proxy port") !== -1
        || value.indexOf("redirected to an unsupported") !== -1
        || value.indexOf("unsupported subscription format") !== -1
        || value.indexOf("subscription links") !== -1
        || value.indexOf("subscription has too many servers") !== -1
        || value.indexOf("profile cache is missing") !== -1) {
      if (root.profile && String(root.profile.kind || "") !== "subscription") {
        return info("profiles", "vpn.openProfiles", "Open profiles", "vpn.errorProfilesHint",
          "Open the profile details and check its servers.")
      }
      return info("refresh", "vpn.routingRefresh", "Refresh profile", "vpn.errorRefreshHint",
        "Check the subscription link and your network, then refresh the profile.")
    }
    if (value.indexOf("no profiles configured") !== -1
        || value.indexOf("no subscriptions configured") !== -1
        || value.indexOf("no subscription configured") !== -1
        || value.indexOf("empty subscription") !== -1
        || value.indexOf("empty link") !== -1
        || value.indexOf("empty input") !== -1
        || value.indexOf("no valid links") !== -1
        || value.indexOf("unsupported link type") !== -1
        || value.indexOf("neither a subscription") !== -1
        || value.indexOf("link input is too large") !== -1
        || value.indexOf("too many links") !== -1
        || value.indexOf("invalid vless") !== -1
        || value.indexOf("invalid vmess") !== -1
        || value.indexOf("invalid ss") !== -1
        || value.indexOf("invalid tuic") !== -1
        || value.indexOf("invalid server") !== -1
        || value.indexOf("malformed link") !== -1) {
      return info("add-profile", "vpn.addProfile", "Add profile", "vpn.errorAddHint",
        "Add a subscription, a server link or a YAML profile.")
    }
    if (value.indexOf("unknown profile") !== -1
        || value.indexOf("profile has no servers") !== -1
        || value.indexOf("profile is empty") !== -1
        || value.indexOf("profile has no proxies") !== -1) {
      return info("profiles", "vpn.openProfiles", "Open profiles", "vpn.errorProfilesHint",
        "Open the profile details and check its servers.")
    }
    if (value.indexOf("routing") !== -1) {
      return info("routing", "vpn.openRouting", "Open routing", "vpn.errorRoutingHint",
        "Check the routing profile, then try again.")
    }
    if (value.indexOf("dns ") === 0 || value.indexOf("unknown dns") !== -1) {
      return info("dns", "vpn.openDns", "Open DNS", "vpn.errorDnsHint",
        "Open DNS settings, check the servers and apply them again.")
    }
    if (value === t("vpn.actionTimeout", "The action timed out. Try again")) {
      return info("diagnostics", "vpn.doctor", "Run diagnostics", "vpn.errorGenericHint",
        "Run diagnostics to see which part did not answer.")
    }
    return info("diagnostics", "vpn.doctor", "Run diagnostics", "vpn.errorGenericHint",
      "Run diagnostics to see which part failed.")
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
      if (data.error && !root.errorIsResolved(String(data.error))) {
        lastError = String(data.error).slice(0, 400)
        errorLocal = false
      }
      // A valid error document is still a successful status exchange. Do not
      // let the generic "status check failed" fallback overwrite its reason.
      statusReady = true
      return true
    }
    statusReady = true
    // Merge instead of replace: actions and older helpers can return partial
    // payloads, and a missing key must never wipe what we already know.
    if (data.core && typeof data.core === "object" && !sameValue(core, data.core)) core = data.core
    if (data.connection && typeof data.connection === "object"
        && !sameValue(connection, data.connection)) {
      var connectedBefore = !!(connection && connection.enabled)
      var selectedBefore = connection && connection.selected !== undefined ? String(connection.selected) : ""
      var autoBefore = connection && connection.auto_now !== undefined ? String(connection.auto_now) : ""
      connection = data.connection
      var selectedNow = connection.selected !== undefined ? String(connection.selected) : ""
      var autoNow = connection.auto_now !== undefined ? String(connection.auto_now) : ""
      if (!connection.enabled) {
        exitIp = ""
        exitIpFailed = false
      } else if (!connectedBefore || selectedNow !== selectedBefore || autoNow !== autoBefore) {
        // The cached address belongs to the previous server.
        exitIp = ""
        exitIpFailed = false
      } else if (connection.exit_ip !== undefined) {
        exitIp = String(connection.exit_ip)
        if (exitIp !== "") exitIpFailed = false
      }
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
    if (data.dns && typeof data.dns === "object" && !sameValue(dnsState, data.dns)) dnsState = data.dns
    if (data.error !== undefined) {
      var incomingError = String(data.error || "").slice(0, 400)
      if (incomingError !== "" && !root.errorIsResolved(incomingError)) {
        lastError = incomingError
        errorLocal = false
      } else if (incomingError !== "" || !root.errorLocal) {
        // Either the cause is already fixed (installed, connected, TUN ready)
        // or a local transport failure has no persisted helper error to clear.
        lastError = ""
        errorLocal = false
      }
    }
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
      } else if (!root.selectionRestoreQueued) {
        root.selectionRestoreQueued = true
        Qt.callLater(function() {
          root.selectionRestoreQueued = false
          if (root.selectionRestored || root.busy || !root.connected) return
          root.startAction(["restore-selection"], "", "select")
        })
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
    if (actionProcess.running || busy) return
    statusRequestSerial = actionSerial
    statusProcess.command = [helper, "status"]
    statusProcess.running = true
  }

  function refreshExitIp() {
    if (exitIpProcess.running || busy || !connected || !panelOpen) return
    exitIpKey = root.selected + "|" + root.autoNow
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

  Timer {
    id: exitIpTimeout
    interval: 20000
    running: exitIpProcess.running
    onTriggered: {
      if (!exitIpProcess.running) return
      exitIpProcess.running = false
      if (root.connected) {
        root.exitIp = ""
        root.exitIpFailed = true
      }
    }
  }

  Process {
    id: exitIpProcess
    command: [root.helper, "exit-ip"]
    stdout: BoundedOutput { id: exitIpOut; process: exitIpProcess }
    onStarted: {
      exitIpOut.text = ""
      exitIpErr.text = ""
    }
    stderr: BoundedOutput { id: exitIpErr; process: exitIpProcess; limit: 262144 }
    onExited: function(exitCode) {
      var data = null
      try { data = JSON.parse(String(exitIpOut.text || "")) } catch (error) { data = null }
      if (!root.connected) {
        root.exitIp = ""
        root.exitIpFailed = false
        return
      }
      if (root.exitIpKey !== root.selected + "|" + root.autoNow) return
      if (exitCode === 0 && data && data.ok && data.ip) {
        root.exitIp = String(data.ip)
        root.exitIpFailed = false
      } else {
        // Never keep an address from the previous route: it would look like
        // the selected server is still working.
        root.exitIp = ""
        root.exitIpFailed = true
      }
    }
  }

  Timer {
    id: routingDetailTimeout
    interval: 20000
    running: routingDetailProcess.running
    onTriggered: {
      if (!routingDetailProcess.running) return
      routingDetailProcess.running = false
      root.routingDetailPending = ""
      if (root.routingDetailFor !== "") {
        root.routingDetail = {
          ok: false,
          error: root.t("vpn.actionTimeout", "The action timed out. Try again")
        }
      }
    }
  }

  Process {
    id: routingDetailProcess
    command: [root.helper, "routing", "show"]
    stdout: BoundedOutput { id: routingDetailOut; process: routingDetailProcess }
    onStarted: {
      routingDetailOut.text = ""
      routingDetailErr.text = ""
    }
    stderr: BoundedOutput { id: routingDetailErr; process: routingDetailProcess; limit: 262144 }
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

  Timer {
    id: probeTimeout
    interval: 20000
    running: probeProcess.running
    onTriggered: {
      if (!probeProcess.running) return
      probeProcess.running = false
      root.latencyProbeRunning = false
      root.latencyProbeKey = ""
    }
  }

  Process {
    id: probeProcess
    command: [root.helper, "probe"]
    stdout: BoundedOutput { id: probeOut; process: probeProcess }
    onStarted: {
      probeOut.text = ""
      probeErr.text = ""
    }
    stderr: BoundedOutput { id: probeErr; process: probeProcess; limit: 262144 }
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
    stdout: BoundedOutput { id: statusOut; process: statusProcess }
    stderr: BoundedOutput { id: statusErr; process: statusProcess; limit: 262144 }
    onStarted: {
      statusOut.text = ""
      statusErr.text = ""
    }
    onExited: function(exitCode) {
      // A status snapshotted before an action started must not overwrite the
      // action's result (for example, resurrect a just-dismissed error). The
      // action returns a fresh status document and the next poll follows.
      if (root.busy || root.statusRequestSerial !== root.actionSerial) {
        if (root.refreshPending) {
          root.refreshPending = false
          Qt.callLater(function() { root.refresh() })
        }
        return
      }
      // Apply whatever the helper printed, regardless of the exit code: a
      // status document with ok:true is still usable, and a non-zero exit
      // usually carries an error document we already merged.
      var applied = root.applyStatus(statusOut.text)
      if (!applied) {
        var message = String(statusErr.text || "").trim()
        if (message === "") message = root.t("vpn.statusFailed", "Status check failed")
        root.lastError = message.slice(0, 400)
        // A status transport failure is transient: the next successful poll
        // must clear it, unlike an action error that is waiting to be read.
        root.errorLocal = false
        root.errorAt = Math.floor(Date.now() / 1000)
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
    if (busy || actionProcess.running) return false
    actionSerial += 1
    actionName = name || ""
    if (name !== "doctor") doctorResult = null
    if (name === "profile" || name === "routing" || name === "select" || name === "refresh-due") lastSummary = null
    busy = true
    if (name === "test") testing = true
    if (name === "subscription" || name === "profile") subscribing = true
    actionProcess.inputText = inputText || ""
    actionProcess.command = [helper].concat(args)
    // onStarted closes stdin after writing; Process keeps that state between
    // runs in Quickshell, so every new run has to open it again first.
    actionProcess.stdinEnabled = true
    actionProcess.running = true
    return true
  }

  Process {
    id: autoconnectProcess
    command: [root.helper, "autoconnect", "--wait", "45"]
    stdout: BoundedOutput { id: autoconnectOut; process: autoconnectProcess }
    onStarted: {
      autoconnectOut.text = ""
      autoconnectErr.text = ""
    }
    stderr: BoundedOutput { id: autoconnectErr; process: autoconnectProcess; limit: 262144 }
    onExited: function(exitCode) {
      root.autoconnectRunning = false
      var payload = null
      try { payload = JSON.parse(String(autoconnectOut.text || "")) } catch (error) { payload = null }
      if (payload && typeof payload === "object") {
        if (payload.ok === false) {
          if (!root.connected) {
            root.lastError = String(payload.error || root.t("vpn.actionFailed", "Action failed")).slice(0, 400)
            root.errorLocal = true
            root.errorAt = Math.floor(Date.now() / 1000)
          }
        } else {
          root.applyStatus(autoconnectOut.text)
        }
      }
      root.autoconnectRunning = false
      root.busy = false
      root.actionName = ""
      autoconnectWatchdog.stop()
      root.refresh()
      if (!root.startupRefreshDone) startupRefreshTimer.restart()
    }
  }

  function startAutoconnect() {
    if (busy || root.autoconnectRunning || actionProcess.running || !root.hasProfiles) return false
    root.autoconnectRunning = true
    root.busy = true
    root.actionName = "autoconnect"
    autoconnectWatchdog.restart()
    autoconnectProcess.running = true
    return true
  }

  Timer {
    id: autoconnectWatchdog
    interval: 60000
    onTriggered: {
      if (!root.autoconnectRunning) return
      autoconnectProcess.running = false
      root.autoconnectRunning = false
      root.busy = false
      root.actionName = ""
      if (!root.connected) {
        root.lastError = root.t("vpn.actionTimeout", "The action timed out. Try again")
        root.errorLocal = true
        root.errorAt = Math.floor(Date.now() / 1000)
      }
      root.refresh()
    }
  }

  Timer {
    id: actionWatchdog
    interval: 180000
    running: actionProcess.running
    onTriggered: {
      if (!actionProcess.running) return
      // Stop the process but keep the panel busy until onExited arrives: the
      // old exit handler must not apply its payload over a newer action.
      root.actionAborted = true
      actionProcess.running = false
      root.lastError = root.t("vpn.actionTimeout", "The action timed out. Try again")
      root.errorLocal = true
      root.errorAt = Math.floor(Date.now() / 1000)
      actionCleanupTimer.restart()
    }
  }

  Timer {
    id: actionCleanupTimer
    interval: 3000
    onTriggered: {
      if (!root.busy) return
      root.settlePendingTunAction(false)
      root.busy = false
      root.testing = false
      root.subscribing = false
      root.adding = false
      root.pendingLayer = ""
      root.actionName = ""
      root.actionAborted = false
      root.refresh()
    }
  }

  Process {
    id: actionProcess
    property string inputText: ""
    stdinEnabled: true
    stdout: BoundedOutput { id: actionOut; process: actionProcess }
    stderr: BoundedOutput { id: actionErr; process: actionProcess; limit: 262144 }
    onStarted: {
      actionOut.text = ""
      actionErr.text = ""
      if (inputText !== "") {
        write(inputText)
        inputText = ""
      }
      // A command that reads stdin needs EOF; without this it waits forever
      // and leaves the whole panel busy. Commands that ignore stdin are fine.
      stdinEnabled = false
    }
    onExited: function(exitCode) {
      var aborted = root.actionAborted
      root.actionAborted = false
      actionCleanupTimer.stop()
      if (aborted) {
        root.settlePendingTunAction(false)
        root.busy = false
        root.testing = false
        root.subscribing = false
        root.adding = false
        root.pendingLayer = ""
        root.actionName = ""
        root.refresh()
        return
      }
      var payload = null
      try { payload = JSON.parse(String(actionOut.text || "")) } catch (error) { payload = null }
      var applied = false
      if (payload && typeof payload === "object") {
        if (payload.summary && typeof payload.summary === "object" && root.actionName !== "refresh-due") {
          root.lastSummary = payload.summary
        }
        if (root.actionName === "doctor" && Array.isArray(payload.checks)) {
          // A report that finds problems is still a successful diagnostics
          // run: show the checks instead of a generic error banner.
          root.doctorResult = payload
        } else if (payload.ok === false) {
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
            root.errorLocal = false
            root.errorAt = Math.floor(Date.now() / 1000)
          }
        } else if (root.actionName === "doctor") {
          root.doctorResult = payload
        } else if (root.actionName === "dns-test") {
          root.dnsTestResult = payload.dns_test && typeof payload.dns_test === "object"
            ? payload.dns_test
            : null
          root.dnsNotice = ""
        } else if (root.actionName === "dns-flush") {
          root.dnsNotice = root.t("vpn.dnsFlushed", "DNS cache cleared")
          root.dnsTestResult = null
        } else {
          applied = root.applyStatus(actionOut.text)
        }
      } else if (exitCode !== 0) {
        var message = String(actionErr.text || "").trim()
        if (message === "") message = root.t("vpn.actionFailed", "Action failed")
        root.lastError = message.slice(0, 400)
        root.errorLocal = true
        root.errorAt = Math.floor(Date.now() / 1000)
      }
      root.settlePendingTunAction(exitCode === 0 && payload && typeof payload === "object"
        && payload.ok !== false)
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
      var refreshedActive = false
      if (payload && typeof payload === "object" && payload.ok !== false
          && (root.actionName === "profile" || root.actionName === "refresh-due")) {
        var activeId = root.profileId
        var summary = payload.summary && typeof payload.summary === "object" ? payload.summary : null
        var failedActive = false
        if (summary && Array.isArray(summary.failed)) {
          for (var failedActiveIndex = 0; failedActiveIndex < summary.failed.length; failedActiveIndex++) {
            var failedItem = summary.failed[failedActiveIndex]
            var failedId = failedItem && typeof failedItem === "object"
              ? String(failedItem.id || "")
              : String(failedItem || "")
            if (failedId !== "" && failedId === activeId) failedActive = true
          }
        }
        if (activeId !== "" && !failedActive) {
          if (summary && Array.isArray(summary.updated)) {
            for (var updatedIndex = 0; updatedIndex < summary.updated.length; updatedIndex++) {
              if (String(summary.updated[updatedIndex]) === activeId) refreshedActive = true
            }
          }
          if (!refreshedActive && payload.refreshed !== undefined && payload.not_modified !== true
              && String(payload.refreshed) === activeId) refreshedActive = true
        }
      }
      root.busy = false
      root.testing = false
      root.subscribing = false
      root.adding = false
      root.pendingLayer = ""
      root.actionName = ""
      if (refreshedActive) {
        // The active config was replaced: every delay history entry and the
        // exit address now describe the previous node set.
        root.latencyFullProbePending = true
        root.latencyProbeKey = ""
        root.exitIp = ""
        root.exitIpFailed = false
        if (root.panelOpen) {
          root.refreshExitIp()
          latencyProbeTimer.restart()
        }
      }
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

  function requestTunSetup() {
    // TUN is a disabled feature, not a failure: surface the one-time setup
    // instead of painting the widget red. The prompt expires so a SOCKS-only
    // user is not left with a permanent setup card.
    pendingTunEnable = true
    tunSetupPrompt = true
    tunSetupPromptTimer.restart()
    return false
  }

  Timer {
    id: tunSetupPromptTimer
    interval: 60000
    onTriggered: {
      if (root.setupLaunching || root.installingCore) {
        restart()
        return
      }
      root.tunSetupPrompt = false
      root.pendingTunEnable = false
    }
  }

  function applyCaptureLayers(layers) {
    if (busy) return false
    var value = layers || {}
    var names = []
    if (value.socks) names.push("socks")
    if (value.system) names.push("system")
    if (value.tun) names.push("tun")
    if (names.length === 0) return false
    if (value.tun && !tunReady) {
      requestTunSetup()
      return false
    }
    return startAction(["capture", "set", names.join(",")], "", "capture")
  }

  function enablePendingTun() {
    if (!pendingTunEnable || busy || !tunReady) return
    if (desired && !tunCaps) return
    tunSetupPrompt = false
    setupLaunching = false
    setupWatchdog.stop()
    tunSetupPromptTimer.stop()
    if (captureLayers && captureLayers.tun === true) {
      pendingTunEnable = false
      return
    }
    pendingTunEnable = false
    pendingTunAction = true
    var layers = layersFrom(captureLayers)
    layers.tun = true
    if (!applyCaptureLayers(layers)) {
      pendingTunAction = false
      pendingTunEnable = true
    }
  }

  function settleTunSetupIfReady() {
    if (!tunReady || (desired && !tunCaps)) return false
    tunSetupPrompt = false
    setupLaunching = false
    setupWatchdog.stop()
    tunSetupPromptTimer.stop()
    root.enablePendingTun()
    return true
  }

  function settlePendingTunAction(success) {
    if (!pendingTunAction) return
    pendingTunAction = false
    if (!success) pendingTunEnable = false
  }

  function toggleCapture(layer) {
    if (busy || String(layer) === "") return false
    if (layer === "tun" && !tunReady) {
      // Not an error: TUN simply needs a one-time system setup.
      requestTunSetup()
      return false
    }
    var currentValue = !!(captureLayers && captureLayers[layer])
    pendingLayer = String(layer)
    pendingValue = !currentValue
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
    return startAction(["profile", "rename", "--", value, String(name).trim()], "", "profile")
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
    if (root.latencyFullProbePending) {
      // A subscription refresh replaces every node, so the old delay history
      // is gone. Test the whole list once instead of leaving every row blank.
      var started = root.testAll()
      if (started) root.latencyFullProbePending = false
      return started
    }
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
  onBusyChanged: if (!busy) {
    root.enablePendingTun()
    startupRefreshTimer.restart()
    latencyProbeTimer.restart()
  }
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
    if (mode === "provider") return useProviderRouting()
    if (!hasRoutingId(mode)) {
      root.refresh()
      return false
    }
    return startAction(["routing", "use", mode], "", "routing")
  }

  function useProviderRouting() {
    if (busy || !installed || !hasProfiles) return false
    return startAction(["routing", "use", "provider"], "", "routing")
  }

  function addRouting(value, name) {
    var text = String(value || "").trim()
    if (text === "" || busy) return false
    var args = ["routing", "import", "--stdin"]
    var label = String(name || "").trim()
    if (label !== "") args.push("--name=" + label)
    return startAction(args, text + "\n", "routing")
  }

  function saveRouting(id, name, value) {
    var text = String(value || "").trim()
    var profileId = String(id || "")
    var label = String(name || "").trim()
    if (text === "" || busy) return false
    if (profileId === "") return addRouting(text, label)
    var args = ["routing", "edit", profileId, "--stdin"]
    if (label !== "") args.push("--name=" + label)
    return startAction(args, text + "\n", "routing")
  }

  function renameRouting(id, name) {
    var value = String(id || "")
    var label = String(name || "").trim()
    if (value === "" || label === "" || busy || !hasRoutingId(value)) return false
    return startAction(["routing", "rename", "--", value, label], "", "routing")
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

  function setDns(payload) {
    if (busy) return false
    return startAction(
      ["dns", "set", "--stdin"],
      JSON.stringify(payload && typeof payload === "object" ? payload : {}) + "\n",
      "dns"
    )
  }

  function resetDns() {
    if (busy) return false
    return startAction(["dns", "reset"], "", "dns")
  }

  function testDns(name) {
    if (busy) return false
    root.dnsTestResult = null
    root.dnsNotice = ""
    return startAction(["dns", "test", "--", String(name || "example.com")], "", "dns-test")
  }

  function flushDns() {
    if (busy) return false
    root.dnsNotice = ""
    return startAction(["dns", "flush"], "", "dns-flush")
  }

  function dismissError() {
    if (busy) return false
    lastError = ""
    errorLocal = false
    errorAt = 0
    return startAction(["clear-error"], "", "dismiss")
  }

  function runDoctor() {
    if (busy) return false
    return startAction(["doctor"], "", "doctor")
  }

  // The Omarchy terminal launcher joins its argv with `$*`, so splitting a
  // command across several arguments lets the shell re-tokenise it (for
  // example `bash -lc omarchy pkg ...` runs `omarchy` with no arguments).
  // Pass one command string, and quote anything dynamic inside it.
  function launchInTerminal(command) {
    Quickshell.execDetached([
      "omarchy-launch-floating-terminal-with-presentation",
      String(command || "")
    ])
  }

  function openSetup() {
    if (setupLaunching || busy) return
    if ((captureLayers && captureLayers.tun === true) || tunSetupPrompt) pendingTunEnable = true
    setupLaunching = true
    setupWatchdog.restart()
    tunSetupPromptTimer.restart()
    root.launchInTerminal(Commons.Util.shellQuote(helper) + " setup --install-core")
  }

  Timer {
    id: setupWatchdog
    interval: 180000
    onTriggered: {
      root.setupLaunching = false
      if (!root.tunReady) root.pendingTunEnable = false
    }
  }

  function installCore() {
    if (installingCore) return
    installingCore = true
    installWatchdog.restart()
    root.launchInTerminal("bash -lc " + Commons.Util.shellQuote("omarchy pkg aur add mihomo-bin"))
  }

  Timer {
    id: installWatchdog
    // The AUR build can take minutes. Keep the button disabled so a second
    // click cannot start a parallel package build, but allow a retry when the
    // terminal reported a failure.
    interval: 3 * 60 * 1000
    onTriggered: root.installingCore = false
  }

  function copyText(text) {
    var value = String(text || "")
    if (value === "" || copyProcess.running) return
    copyBuffer = value
    copyProcess.stdinEnabled = true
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

}

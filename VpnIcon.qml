import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons

// The VPN mark: a shield with a lightning bolt. The bolt fills with the theme
// accent only while a tunnel is up, and reveals top-down when connecting so
// the bar icon answers a click instead of just swapping colour.
Item {
  id: root

  property real iconSize: Style.font.icon
  property color color: Commons.Color.foreground
  property color accent: Commons.Color.accent
  property color urgent: Commons.Color.urgent
  property bool connected: false
  property bool busy: false
  property bool error: false

  width: iconSize
  height: iconSize
  implicitWidth: iconSize
  implicitHeight: iconSize

  readonly property real strokeWidth: Math.max(1, iconSize * 0.08)
  readonly property real dotSize: Math.max(2, iconSize * 0.22)
  property real reveal: connected ? 1.0 : 0.0
  readonly property bool showErrorBadge: error && iconSize >= 15

  Behavior on reveal {
    NumberAnimation {
      duration: Style.duration(root.connected ? 180 : 120)
      easing.type: Easing.Bezier
      easing.bezierCurve: Style.easeOut
    }
  }

  // Shield outline.
  Shape {
    anchors.fill: parent
    antialiasing: true
    layer.enabled: true
    layer.samples: 4
    opacity: root.error ? 0.8 : (root.connected ? 1.0 : 0.55)

    ShapePath {
      fillColor: "transparent"
      strokeColor: root.color
      strokeWidth: root.strokeWidth
      capStyle: ShapePath.RoundCap
      joinStyle: ShapePath.RoundJoin
      startX: root.width * 0.5
      startY: root.height * 0.075

      PathLine { x: root.width * 0.82; y: root.height * 0.19 }
      PathLine { x: root.width * 0.82; y: root.height * 0.46 }
      PathCubic {
        control1X: root.width * 0.82
        control1Y: root.height * 0.68
        control2X: root.width * 0.71
        control2Y: root.height * 0.85
        x: root.width * 0.50
        y: root.height * 0.94
      }
      PathCubic {
        control1X: root.width * 0.29
        control1Y: root.height * 0.85
        control2X: root.width * 0.18
        control2Y: root.height * 0.68
        x: root.width * 0.18
        y: root.height * 0.46
      }
      PathLine { x: root.width * 0.18; y: root.height * 0.19 }
      PathLine { x: root.width * 0.50; y: root.height * 0.075 }
    }
  }

  // Bolt. Clipped from the top so connecting feels like the mark powers up.
  Item {
    id: boltClip
    width: root.width
    height: root.height * root.reveal
    anchors.top: parent.top
    clip: true
    visible: root.reveal > 0.001

    Shape {
      width: root.width
      height: root.height
      antialiasing: true
      layer.enabled: true
      layer.samples: 4

      ShapePath {
        fillColor: root.accent
        strokeColor: root.accent
        strokeWidth: 0.01
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin
        startX: root.width * 0.545
        startY: root.height * 0.29
        PathLine { x: root.width * 0.36; y: root.height * 0.53 }
        PathLine { x: root.width * 0.48; y: root.height * 0.53 }
        PathLine { x: root.width * 0.455; y: root.height * 0.71 }
        PathLine { x: root.width * 0.64; y: root.height * 0.47 }
        PathLine { x: root.width * 0.52; y: root.height * 0.47 }
        PathLine { x: root.width * 0.545; y: root.height * 0.29 }
      }
    }
  }

  // Status dot. Pulse only while an action is actually in flight.
  property real pulse: 1.0

  SequentialAnimation {
    running: root.busy && !root.error
    loops: Animation.Infinite
    NumberAnimation { target: root; property: "pulse"; to: 0.35; duration: Style.duration(520); easing.type: Easing.InOutSine }
    NumberAnimation { target: root; property: "pulse"; to: 1.0; duration: Style.duration(520); easing.type: Easing.InOutSine }
  }

  Rectangle {
    visible: root.error || root.connected || root.busy
    width: root.dotSize
    height: root.dotSize
    radius: width / 2
    color: root.error ? root.urgent : root.accent
    opacity: root.busy && !root.error ? root.pulse : 1.0
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    anchors.rightMargin: -Math.max(1, root.iconSize * 0.04)
    anchors.bottomMargin: -Math.max(1, root.iconSize * 0.04)

    Behavior on opacity {
      NumberAnimation { duration: Style.duration(120); easing.type: Easing.OutCubic }
    }
  }

  // A tiny "!" at hero sizes; the bar keeps the dot alone so it stays legible.
  Text {
    visible: root.showErrorBadge
    text: "!"
    color: Commons.Color.background
    font.family: Style.font.family
    font.pixelSize: Math.max(6, root.dotSize * 0.82)
    font.bold: true
    anchors.centerIn: parent
    anchors.horizontalCenterOffset: root.iconSize * 0.40
    anchors.verticalCenterOffset: root.iconSize * 0.40
  }
}

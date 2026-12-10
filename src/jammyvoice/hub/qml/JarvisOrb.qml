// The orb: a ring of 72 ticks around a glowing core, with two thin arcs that turn while Jarvis
// thinks. Listening lights the ticks with your voice; speaking swells the core with Jarvis's.
import QtQuick
import QtQuick.Shapes
import QtQuick.Effects

Item {
    id: orb
    property string mode: "idle"
    property real mic: 0
    property real out: 0
    property bool reduced: false
    property real size: 220

    readonly property color cyan: "#4FD8FF"
    readonly property color azure: "#2E7BFF"
    readonly property color ember: "#FF6B5E"
    readonly property color dim: "#1E2A40"
    readonly property color haze: "#7C8BA6"

    width: size
    height: size

    readonly property bool live: ["listening", "followup", "thinking", "speaking", "confirming", "countdown"].indexOf(mode) >= 0
    readonly property bool off: mode === "offline" || mode === "error"
    readonly property color accent: mode === "muted" || off ? ember : cyan

    // smoothed meters: they answer the sound and never loop on their own
    property real lm: Math.min(1, mic * 4)
    property real lo: Math.min(1, out * 3)
    Behavior on lm { NumberAnimation { duration: 80 } }
    Behavior on lo { NumberAnimation { duration: 80 } }

    property real breath: 0
    SequentialAnimation on breath {
        running: !orb.reduced && !orb.live
        loops: Animation.Infinite
        NumberAnimation { to: 1; duration: 2600; easing.type: Easing.InOutSine }
        NumberAnimation { to: 0; duration: 2600; easing.type: Easing.InOutSine }
    }
    property real sweep: 0
    NumberAnimation on sweep {
        from: 0; to: 360; duration: orb.mode === "thinking" ? 1300 : 24000
        loops: Animation.Infinite
        running: !orb.reduced && (orb.mode === "thinking" || orb.mode === "idle" || orb.mode === "speaking")
    }

    // ---------- halo ----------
    Shape {
        anchors.fill: parent
        opacity: orb.off ? 0.15 : (orb.live ? 0.55 + orb.lo * 0.4 : 0.30 + orb.breath * 0.15)
        Behavior on opacity { NumberAnimation { duration: orb.reduced ? 0 : 300 } }
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: orb.width / 2; centerY: orb.height / 2
                centerRadius: orb.width / 2
                focalX: centerX; focalY: centerY
                GradientStop { position: 0.0; color: Qt.rgba(0.31, 0.85, 1.0, 0.35) }
                GradientStop { position: 0.45; color: Qt.rgba(0.18, 0.48, 1.0, 0.12) }
                GradientStop { position: 1.0; color: "transparent" }
            }
            PathAngleArc { centerX: orb.width / 2; centerY: orb.height / 2; radiusX: orb.width / 2; radiusY: orb.height / 2; startAngle: 0; sweepAngle: 360 }
        }
    }

    // ---------- ticks ----------
    function lit(i) {
        var n = 72
        switch (orb.mode) {
        case "listening":
        case "followup": {
            var k = Math.max(2, Math.round(orb.lm * n))
            return i < k ? 1 : 0
        }
        case "speaking": {
            var m = Math.round(orb.lo * n / 2)
            return (i <= m || n - i <= m) ? 1 : 0
        }
        case "thinking": {
            var head = Math.floor(orb.sweep / 5) % n
            var d = (head - i + n) % n
            return d < 12 ? 1 - d / 12 : 0
        }
        case "confirming":
        case "countdown":
            return i % 6 === 0 ? 1 : 0
        }
        return 0
    }

    Repeater {
        model: 72
        Item {
            required property int index
            width: orb.width
            height: orb.height
            rotation: index * 5
            readonly property bool major: index % 6 === 0
            readonly property real l: orb.lit(index)
            Rectangle {
                x: (parent.width - width) / 2
                y: orb.size * 0.06
                width: major ? 2.5 : 1.6
                height: major ? orb.size * 0.055 : orb.size * 0.035
                radius: width / 2
                antialiasing: true
                color: l > 0 ? orb.accent : (major ? orb.haze : orb.dim)
                opacity: l > 0 ? 0.35 + l * 0.65 : (major ? 0.35 + orb.breath * 0.2 : 0.9)
            }
        }
    }

    // ---------- arcs ----------
    Shape {
        anchors.fill: parent
        rotation: orb.sweep
        opacity: orb.off ? 0.2 : (orb.mode === "thinking" ? 0.95 : 0.45)
        Behavior on opacity { NumberAnimation { duration: orb.reduced ? 0 : 250 } }
        ShapePath {
            strokeColor: orb.accent; strokeWidth: 1.5; fillColor: "transparent"; capStyle: ShapePath.RoundCap
            PathAngleArc { centerX: orb.width / 2; centerY: orb.height / 2; radiusX: orb.size * 0.36; radiusY: orb.size * 0.36; startAngle: 0; sweepAngle: 70 }
        }
        ShapePath {
            strokeColor: orb.azure; strokeWidth: 1.5; fillColor: "transparent"; capStyle: ShapePath.RoundCap
            PathAngleArc { centerX: orb.width / 2; centerY: orb.height / 2; radiusX: orb.size * 0.36; radiusY: orb.size * 0.36; startAngle: 180; sweepAngle: 40 }
        }
    }
    Shape {
        anchors.fill: parent
        rotation: -orb.sweep * 0.6
        opacity: orb.off ? 0.15 : 0.3
        ShapePath {
            strokeColor: orb.cyan; strokeWidth: 1; fillColor: "transparent"; dashPattern: [1, 6]
            PathAngleArc { centerX: orb.width / 2; centerY: orb.height / 2; radiusX: orb.size * 0.31; radiusY: orb.size * 0.31; startAngle: 0; sweepAngle: 360 }
        }
    }

    // ---------- core ----------
    Item {
        id: coreBox
        anchors.centerIn: parent
        width: orb.size * 0.42
        height: width
        scale: orb.mode === "speaking" ? 1 + orb.lo * 0.16 : (orb.live ? 1.0 : 0.96 + orb.breath * 0.04)
        Behavior on scale { enabled: !orb.reduced; NumberAnimation { duration: 110 } }

        Rectangle {
            id: core
            anchors.fill: parent
            radius: width / 2
            antialiasing: true
            gradient: Gradient {
                GradientStop { position: 0.0; color: orb.off ? "#2A1A22" : "#12305A" }
                GradientStop { position: 1.0; color: "#08111F" }
            }
            border.width: 1
            border.color: Qt.rgba(0.47, 0.78, 1.0, orb.off ? 0.1 : 0.35)
            visible: false
        }
        MultiEffect {
            source: core
            anchors.fill: core
            shadowEnabled: true
            shadowColor: orb.accent
            shadowBlur: 1.0
            shadowOpacity: orb.off ? 0.15 : (orb.live ? 0.55 + orb.lo * 0.45 : 0.30 + orb.breath * 0.2)
            shadowHorizontalOffset: 0
            shadowVerticalOffset: 0
            autoPaddingEnabled: true
        }
        Rectangle {  // the pupil
            anchors.centerIn: parent
            width: parent.width * (orb.mode === "speaking" ? 0.30 + orb.lo * 0.18 : orb.live ? 0.26 : 0.20)
            height: width
            radius: width / 2
            antialiasing: true
            color: orb.accent
            opacity: orb.off ? 0.35 : (orb.live ? 0.95 : 0.55 + orb.breath * 0.35)
            Behavior on width { enabled: !orb.reduced; NumberAnimation { duration: 140 } }
        }
    }
}

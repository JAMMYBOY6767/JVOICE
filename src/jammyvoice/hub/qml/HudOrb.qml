// Jarvis, in the middle of the screen. From the outside in:
//   the day      a 24-hour ring, midnight at the top: the bright part has passed, amber dots are
//                your timers and reminders at the time they're due
//   the voice    a dashed ring that fills from the top: your voice while listening, his while speaking
//   the thinking two arcs that turn, fast while he works something out
//   the core
// At rest it only steps slowly, so it costs next to nothing beside the voice models.
import QtQuick
import QtQuick.Shapes

Item {
    id: orb
    property string mode: "idle"
    property real mic: 0
    property real out: 0
    property bool reduced: false
    property bool awake: true        // false when nobody can see it: then nothing moves
    property var now: new Date()
    property var tasks: []
    property real size: 330
    property bool small: size < 150  // docked: just the core and the voice
    signal clicked()

    width: size; height: size
    readonly property real r: size / 2
    readonly property bool live: ["listening", "followup", "thinking", "speaking", "confirming", "countdown"].indexOf(mode) >= 0
    readonly property bool off: mode === "offline" || mode === "error"
    readonly property bool asking: mode === "confirming" || mode === "countdown"
    readonly property color accent: off || mode === "muted" ? Theme.ember : asking ? Theme.amber : Theme.cyan
    readonly property real dayPart: (now.getHours() * 60 + now.getMinutes()) / 1440

    property real voice: mode === "speaking" ? Theme.meter(out) : (mode === "listening" || mode === "followup") ? Theme.meter(mic) : 0
    Behavior on voice { NumberAnimation { duration: 90 } }

    property real turn: 0
    NumberAnimation on turn {
        running: orb.awake && !orb.reduced && (orb.mode === "thinking" || orb.mode === "starting")
        from: 0; to: 360; duration: 2200; loops: Animation.Infinite
    }
    Timer {   // at rest: ten small steps a second
        running: orb.awake && !orb.reduced && !orb.off && orb.mode !== "thinking" && orb.mode !== "starting"
        interval: 100; repeat: true
        onTriggered: orb.turn = (orb.turn + (orb.live ? 1.2 : 0.35)) % 360
    }

    component Ring: ShapePath {
        property real at: 1
        property real from: 0
        property real sweep: 360
        property bool dashed: false
        strokeStyle: dashed ? ShapePath.DashLine : ShapePath.SolidLine
        fillColor: "transparent"; strokeWidth: 1; strokeColor: Theme.line; capStyle: ShapePath.FlatCap
        PathAngleArc { centerX: orb.r; centerY: orb.r; radiusX: orb.r * at; radiusY: orb.r * at; startAngle: from - 90; sweepAngle: sweep }
    }

    // ---------- glow ----------
    Shape {
        anchors.fill: parent
        opacity: orb.off ? 0.35 : 0.7 + orb.voice * 0.3
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: orb.r; centerY: orb.r; focalX: centerX; focalY: centerY; centerRadius: orb.r * 0.92
                GradientStop { position: 0.0; color: Qt.rgba(orb.accent.r, orb.accent.g, orb.accent.b, 0.34) }
                GradientStop { position: 0.45; color: Qt.rgba(0.12, 0.40, 1.0, 0.16) }
                GradientStop { position: 1.0; color: "transparent" }
            }
            PathAngleArc { centerX: orb.r; centerY: orb.r; radiusX: orb.r * 0.92; radiusY: orb.r * 0.92; sweepAngle: 360 }
        }
    }

    // ---------- the day ----------
    Item {
        anchors.fill: parent
        visible: !orb.small
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            Ring { at: 0.985; strokeColor: Theme.faint }
            Ring { at: 0.90; strokeColor: Theme.line; strokeWidth: 1.2 }
            Ring { at: 0.942; strokeWidth: orb.r * 0.05; strokeColor: Qt.rgba(46 / 255, 123 / 255, 1, 0.34); sweep: Math.max(0.5, orb.dayPart * 360) }
        }
        Repeater {
            model: 24
            Item {
                required property int index
                anchors.fill: parent
                rotation: index * 15
                Rectangle {
                    readonly property bool quarter: parent.index % 6 === 0
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: orb.r * 0.015
                    width: quarter ? 2 : 1
                    height: orb.r * (quarter ? 0.085 : 0.045)
                    antialiasing: true
                    color: quarter ? Theme.cyan : Theme.line
                }
            }
        }
        Repeater {   // 6, 12 and 18: enough to read it as a day
            model: [6, 12, 18]
            Text {
                required property int modelData
                readonly property real a: modelData * 15 * Math.PI / 180
                x: orb.r + Math.sin(a) * orb.r * 0.83 - width / 2
                y: orb.r - Math.cos(a) * orb.r * 0.83 - height / 2
                text: modelData
                font.family: Theme.num; font.pixelSize: Theme.type(11); color: Theme.haze
            }
        }
        Item {   // now
            anchors.fill: parent
            rotation: orb.dayPart * 360
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                y: -orb.r * 0.01
                width: 3; height: orb.r * 0.12; radius: 1.5; antialiasing: true
                color: Theme.frost
            }
        }
        Repeater {   // what's due in the next 24 hours
            model: orb.tasks
            Item {
                id: due
                required property var modelData
                readonly property date at: new Date(modelData.due)
                readonly property real away: at.getTime() - orb.now.getTime()
                anchors.fill: parent
                visible: away > -60000 && away < 86400000
                rotation: (at.getHours() * 60 + at.getMinutes()) / 4
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: orb.r * 0.058 - height / 2
                    width: Math.max(8, orb.r * 0.06); height: width; radius: width / 2; antialiasing: true
                    color: Theme.amber
                    Accessible.role: Accessible.StaticText
                    Accessible.name: tip.text
                    HoverHandler { id: over }
                    Rectangle {
                        visible: over.hovered
                        rotation: -due.rotation
                        anchors.centerIn: parent
                        anchors.verticalCenterOffset: 0
                        width: tip.implicitWidth + 20; height: 26
                        color: Theme.deep; border.color: Theme.amber; border.width: 1
                        z: 5
                        Text {
                            id: tip
                            anchors.centerIn: parent
                            text: Qt.formatTime(due.at, "HH:mm") + "  " + (due.modelData.text || (due.modelData.kind === "timer" ? "Timer" : "Reminder"))
                            font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.frost
                        }
                    }
                }
            }
        }
    }

    // ---------- the voice ----------
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        Ring { at: orb.small ? 0.94 : 0.73; strokeWidth: orb.r * 0.055; strokeColor: Theme.faint; dashed: true; dashPattern: [0.32, 0.42] }
    }
    Shape {   // both ways from the top, so it opens like a pair of hands
        anchors.fill: parent
        visible: orb.voice > 0.02 || orb.asking
        Ring { at: orb.small ? 0.94 : 0.73; strokeWidth: orb.r * 0.055; strokeColor: orb.accent; dashed: true; dashPattern: [0.32, 0.42]; sweep: orb.asking ? 180 : orb.voice * 180 }
        Ring { at: orb.small ? 0.94 : 0.73; strokeWidth: orb.r * 0.055; strokeColor: orb.accent; dashed: true; dashPattern: [0.32, 0.42]; sweep: orb.asking ? -180 : -orb.voice * 180 }
    }

    // ---------- the thinking ----------
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        rotation: orb.turn
        opacity: orb.off ? 0.35 : 1
        Ring { at: 0.60; strokeWidth: 2.5; strokeColor: orb.accent; sweep: orb.mode === "thinking" ? 130 : 74 }
        Ring { at: 0.60; strokeWidth: 2.5; strokeColor: Theme.azure; from: 180; sweep: 46 }
        Ring { at: 0.645; strokeWidth: 1; strokeColor: Theme.line; from: 40; sweep: 250 }
    }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        rotation: -orb.turn * 2
        opacity: orb.off ? 0.3 : 0.9
        Ring { at: 0.525; strokeWidth: orb.r * 0.028; strokeColor: Theme.line; dashed: true; dashPattern: [2.6, 1.1]; sweep: 300 }
    }

    // ---------- the core ----------
    Shape {
        id: core
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        scale: 1 + orb.voice * 0.09
        ShapePath {
            strokeColor: orb.accent; strokeWidth: 1.5
            fillGradient: RadialGradient {
                centerX: orb.r; centerY: orb.r; focalX: centerX; focalY: centerY; centerRadius: orb.r * 0.43
                GradientStop { position: 0.0; color: orb.off ? "#4A2130" : "#D5F0FF" }
                GradientStop { position: 0.22; color: orb.accent }
                GradientStop { position: 0.44; color: orb.off ? "#23101C" : "#12489E" }
                GradientStop { position: 1.0; color: "#04102B" }
            }
            PathAngleArc { centerX: orb.r; centerY: orb.r; radiusX: orb.r * 0.43; radiusY: orb.r * 0.43; sweepAngle: 360 }
        }
        Ring { at: 0.30; strokeColor: Qt.rgba(orb.accent.r, orb.accent.g, orb.accent.b, 0.6) }
        Ring { at: 0.365; strokeWidth: orb.r * 0.04; strokeColor: Qt.rgba(0.36, 0.78, 1, 0.35); dashed: true; dashPattern: [0.5, 1.0] }
    }

    MouseArea {
        anchors.centerIn: parent
        width: parent.width * (orb.small ? 1 : 0.86); height: width
        cursorShape: Qt.PointingHandCursor
        onClicked: orb.clicked()
        Accessible.role: Accessible.Button
        Accessible.name: orb.live ? "Stop Jarvis" : "Type to Jarvis"
        Accessible.onPressAction: orb.clicked()
    }
}

// What Jarvis can open, fanned out like the blades of a dial round the microphone switch. Each blade says
// its line to Jarvis, exactly as if you had, so his safety rules still apply. A lit blade is on; press it
// again to switch it off.
import QtQuick
import QtQuick.Shapes

Item {
    id: dial
    objectName: "launcher"
    readonly property var blades: [
        { id: "holodeck", label: "Holodeck", say: "open the holodeck", off: "close the holodeck" },
        { id: "hand_camera", label: "Hand camera", say: "open the hand camera", off: "hand camera off" },
        { id: "hands", label: "Hand mouse", say: "hand control on", off: "hand control off" },
        { id: "news", label: "Headlines", say: "what's the news" },
        { id: "map", label: "Knowledge", say: "open the knowledge universe" },
        { id: "game", label: "Play a game", say: "start a random game" }
    ]
    readonly property real cx: Theme.px(62)
    readonly property real cy: height / 2
    readonly property real r1: Theme.px(62)
    readonly property real r2: Theme.px(176)
    readonly property real step: 27
    readonly property real first: -step * blades.length / 2
    width: cx + r2 + 2
    height: r2 * 2

    function on(id) { return hub.running.some(function (r) { return r.id === id }) }

    Shape {   // the rings the blades hang from
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath { strokeColor: Theme.line; strokeWidth: 1.2; fillColor: "transparent"
            PathAngleArc { centerX: dial.cx; centerY: dial.cy; radiusX: dial.r1 - Theme.px(7); radiusY: radiusX; sweepAngle: 360 } }
        ShapePath { strokeColor: Theme.faint; strokeWidth: Theme.px(4); fillColor: "transparent"; strokeStyle: ShapePath.DashLine; dashPattern: [0.6, 1.2]
            PathAngleArc { centerX: dial.cx; centerY: dial.cy; radiusX: dial.r1 - Theme.px(13); radiusY: radiusX; sweepAngle: 360 } }
    }

    Repeater {
        model: dial.blades
        Shape {
            id: blade
            required property var modelData
            required property int index
            readonly property real a0: dial.first + index * dial.step + 1.2
            readonly property real sweep: dial.step - 2.4
            readonly property real mid: (a0 + sweep / 2) * Math.PI / 180
            readonly property bool lit: dial.on(modelData.id)
            readonly property bool hot: over.hovered || activeFocus
            anchors.fill: parent
            containsMode: Shape.FillContains
            enabled: hub.linked
            opacity: enabled ? 1 : 0.45
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: lit ? "Turn off " + modelData.label : modelData.label
            Accessible.onPressAction: go()
            Keys.onReturnPressed: go()
            Keys.onSpacePressed: go()
            function go() { hub.submit(lit && modelData.off ? modelData.off : modelData.say) }
            HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: blade.go() }

            ShapePath {
                strokeColor: blade.activeFocus ? Theme.frost : blade.lit || blade.hot ? Theme.cyan : Theme.line
                strokeWidth: blade.activeFocus ? 2 : 1
                fillColor: blade.lit ? Qt.rgba(0.36, 0.78, 1, 0.34) : blade.hot ? Qt.rgba(0.18, 0.48, 1, 0.38) : Qt.rgba(0.07, 0.22, 0.52, 0.42)
                startX: dial.cx + dial.r1 * Math.cos(blade.a0 * Math.PI / 180); startY: dial.cy + dial.r1 * Math.sin(blade.a0 * Math.PI / 180)
                PathAngleArc { moveToStart: false; centerX: dial.cx; centerY: dial.cy; radiusX: dial.r1; radiusY: dial.r1; startAngle: blade.a0; sweepAngle: blade.sweep }
                PathAngleArc { moveToStart: false; centerX: dial.cx; centerY: dial.cy; radiusX: dial.r2; radiusY: dial.r2; startAngle: blade.a0 + blade.sweep; sweepAngle: -blade.sweep }
                PathLine { x: dial.cx + dial.r1 * Math.cos(blade.a0 * Math.PI / 180); y: dial.cy + dial.r1 * Math.sin(blade.a0 * Math.PI / 180) }
            }
            Text {
                readonly property real at: (dial.r1 + dial.r2) / 2 + Theme.px(4)
                x: dial.cx + Math.cos(blade.mid) * at - width / 2
                y: dial.cy + Math.sin(blade.mid) * at - height / 2
                rotation: blade.mid * 180 / Math.PI
                text: blade.modelData.label
                font.family: Theme.ui; font.pixelSize: Theme.type(13); font.weight: Font.DemiBold
                color: blade.lit || blade.hot ? Theme.frost : "#B9D8FF"
            }
        }
    }

    HudButton {
        readonly property bool muted: hub.state === "muted"
        width: Theme.px(74); height: width
        x: dial.cx - width / 2; y: dial.cy - height / 2
        enabled: hub.linked
        glyph: muted ? "\uF781" : "\uE720"
        text: muted ? "Turn the microphone on" : "Turn the microphone off"
        tone: muted ? Theme.ember : Theme.azure
        onClicked: ctl.mute(!muted)
    }
}

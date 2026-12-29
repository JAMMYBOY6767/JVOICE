// Pick a colour from a rainbow strip.
import QtQuick
import QtQuick.Controls.Basic

Slider {
    id: s
    property color shown: "#5CC8FF"
    signal picked(string value)
    function hex(h) {
        const c = Qt.hsla(h, 1, 0.66, 1)
        return "#" + [c.r, c.g, c.b].map(v => Math.round(v * 255).toString(16).padStart(2, "0")).join("").toUpperCase()
    }
    from: 0; to: 0.999; stepSize: 0.01
    value: Math.max(0, shown.hslHue)
    onMoved: s.picked(hex(value))
    background: Rectangle {
        x: s.leftPadding; y: s.topPadding + s.availableHeight / 2 - height / 2
        width: s.availableWidth; height: 10; radius: 5
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: Qt.hsla(0, 1, 0.66, 1) }
            GradientStop { position: 0.17; color: Qt.hsla(0.17, 1, 0.66, 1) }
            GradientStop { position: 0.33; color: Qt.hsla(0.33, 1, 0.66, 1) }
            GradientStop { position: 0.5; color: Qt.hsla(0.5, 1, 0.66, 1) }
            GradientStop { position: 0.67; color: Qt.hsla(0.67, 1, 0.66, 1) }
            GradientStop { position: 0.83; color: Qt.hsla(0.83, 1, 0.66, 1) }
            GradientStop { position: 1.0; color: Qt.hsla(0.999, 1, 0.66, 1) }
        }
    }
    handle: Rectangle {
        x: s.leftPadding + s.visualPosition * (s.availableWidth - width)
        y: s.topPadding + s.availableHeight / 2 - height / 2
        width: 22; height: 22; radius: 11
        color: s.shown
        border.width: s.visualFocus ? 4 : 3
        border.color: Theme.frost
    }
}

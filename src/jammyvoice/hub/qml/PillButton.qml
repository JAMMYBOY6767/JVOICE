import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: b
    property color tone: Theme.cyan
    property bool solid: false
    implicitWidth: label.implicitWidth + 32
    implicitHeight: 34
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    opacity: enabled ? 1 : 0.4
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: 4
        color: b.solid ? (b.down ? Qt.darker(b.tone, 1.25) : b.tone) : Qt.rgba(b.tone.r, b.tone.g, b.tone.b, b.down ? 0.28 : b.hovered ? 0.18 : 0.08)
        border.width: b.visualFocus ? 2 : 1
        border.color: b.visualFocus ? Theme.frost : b.tone
    }
    contentItem: Text {
        id: label
        text: b.text; font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold
        color: b.solid ? Theme.abyss : b.tone
        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
    }
}

// A round HUD button with an icon; its name shows when you point at it or tab to it.
import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: b
    property string glyph
    property bool current: false
    property int tally: 0
    property color tone: current ? Theme.cyan : Theme.azure
    implicitWidth: Theme.px(40); implicitHeight: implicitWidth
    focusPolicy: Qt.StrongFocus
    Accessible.name: text
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Item {
        Rectangle {
            anchors.fill: parent; radius: width / 2; antialiasing: true
            color: Qt.rgba(b.tone.r, b.tone.g, b.tone.b, b.current ? 0.30 : b.down ? 0.35 : b.hovered ? 0.24 : 0.10)
            border.width: b.visualFocus ? 2 : 1.2
            border.color: b.visualFocus ? Theme.frost : b.tone
        }
        Rectangle {
            anchors.centerIn: parent; width: parent.width - 8; height: width; radius: width / 2; antialiasing: true
            color: "transparent"; border.width: 1; border.color: Qt.rgba(b.tone.r, b.tone.g, b.tone.b, 0.35)
        }
        Rectangle {
            visible: b.tally > 0
            anchors { right: parent.right; top: parent.top; margins: -3 }
            width: Math.max(17, count.implicitWidth + 8); height: 17; radius: 8.5; color: Theme.amber
            Text { id: count; anchors.centerIn: parent; text: b.tally; font.family: Theme.num; font.pixelSize: 11; color: Theme.abyss }
        }
        Text {
            visible: b.hovered || b.visualFocus
            anchors { bottom: parent.top; bottomMargin: 6; horizontalCenter: parent.horizontalCenter }
            text: b.text; font.family: Theme.ui; font.pixelSize: Theme.small + 1; color: Theme.frost
            style: Text.Outline; styleColor: Theme.abyss
        }
    }
    contentItem: Text {
        text: b.glyph; font.family: Theme.icons; font.pixelSize: b.width * 0.38
        color: b.current || b.hovered ? Theme.frost : Theme.cyan
        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
    }
}

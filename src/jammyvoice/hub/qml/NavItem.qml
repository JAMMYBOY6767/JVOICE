// One entry in the sidebar. A bar on the left marks the page you're on.
import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: b
    property bool current: false
    property string badge: ""
    implicitHeight: 38
    implicitWidth: 168
    focusPolicy: Qt.StrongFocus
    Accessible.name: text

    background: Rectangle {
        radius: 9
        color: b.current ? Theme.glassHi : (b.hovered ? Qt.rgba(1, 1, 1, 0.04) : "transparent")
        border.width: b.visualFocus ? 1 : 0
        border.color: Theme.cyan
        Rectangle {
            visible: b.current
            width: 3; height: 16; radius: 1.5
            anchors.verticalCenter: parent.verticalCenter
            x: 0
            color: Theme.cyan
        }
    }
    contentItem: Item {
        Text {
            anchors.verticalCenter: parent.verticalCenter
            x: 14
            text: b.text
            font.family: Theme.ui
            font.pixelSize: Theme.body
            font.weight: b.current ? Font.DemiBold : Font.Normal
            color: b.current ? Theme.frost : Theme.haze
        }
        Rectangle {
            visible: b.badge !== ""
            anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
            width: Math.max(20, badgeText.implicitWidth + 10); height: 18; radius: 9
            color: Qt.rgba(79 / 255, 216 / 255, 1, 0.16)
            Text {
                id: badgeText
                anchors.centerIn: parent
                text: b.badge
                font.family: Theme.num
                font.pixelSize: 11
                color: Theme.cyan
            }
        }
    }
}

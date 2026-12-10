// An on/off switch in the app's colours.
import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: sw
    focusPolicy: Qt.StrongFocus
    leftPadding: 0
    indicator: Rectangle {
        implicitWidth: 44
        implicitHeight: 24
        x: sw.width - width
        y: (sw.height - height) / 2
        radius: 12
        color: sw.checked ? Theme.cyan : Qt.rgba(1, 1, 1, 0.08)
        border.width: sw.visualFocus ? 2 : 1
        border.color: sw.visualFocus ? Theme.frost : (sw.checked ? Theme.cyan : Theme.edgeHi)
        Rectangle {
            x: sw.checked ? parent.width - width - 3 : 3
            anchors.verticalCenter: parent.verticalCenter
            width: 18; height: 18; radius: 9
            color: sw.checked ? Theme.abyss : Theme.haze
            Behavior on x { NumberAnimation { duration: 120 } }
        }
    }
    contentItem: Text {
        text: sw.text
        rightPadding: sw.indicator.width + 12
        verticalAlignment: Text.AlignVCenter
        font.family: Theme.ui
        font.pixelSize: Theme.body
        color: Theme.frost
    }
}

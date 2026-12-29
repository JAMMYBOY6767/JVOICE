// The quiet outlined button used in Settings.
import QtQuick
import QtQuick.Controls.Basic

Button {
    id: b
    focusPolicy: Qt.StrongFocus
    leftPadding: 18; rightPadding: 18
    implicitHeight: 36
    contentItem: Text { text: b.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; opacity: b.enabled ? 1 : 0.5 }
    background: Rectangle { radius: 4; color: b.down ? Qt.rgba(1, 1, 1, 0.08) : b.hovered ? Qt.rgba(1, 1, 1, 0.04) : "transparent"; border.width: b.visualFocus ? 2 : 1; border.color: b.visualFocus ? Theme.cyan : Theme.edgeHi }
}

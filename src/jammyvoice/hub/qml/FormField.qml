// A one-line text box in Settings.
import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: f
    font.family: Theme.ui; font.pixelSize: Theme.body
    color: Theme.frost; placeholderTextColor: Theme.haze
    selectionColor: Theme.line; selectedTextColor: Theme.frost
    selectByMouse: true
    background: Rectangle { radius: 8; color: Qt.rgba(1, 1, 1, 0.04); border.width: f.activeFocus ? 2 : 1; border.color: f.activeFocus ? Theme.cyan : Theme.edge }
}

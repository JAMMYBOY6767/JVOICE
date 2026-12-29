// Typing to Jarvis from another app: its own small window, because the compact orb never takes the
// keyboard. The app you were in gets it back before the request runs.
import QtQuick
import QtQuick.Window

Window {
    id: box
    objectName: "typeBox"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
    color: "transparent"
    title: "Type to Jarvis"
    width: 400; height: 56
    visible: false
    onVisibleChanged: if (visible) { field.text = ""; field.forceActiveFocus() }
    onActiveChanged: if (!active && visible) ctl.closeTyping(false)   // clicked away: put it away, leave focus be

    Glass {
        anchors.fill: parent
        cut: 12
        fill: Theme.lo(Qt.rgba(2 / 255, 8 / 255, 24 / 255, 0.96))
        edge: Theme.line
        TextInput {
            id: field
            objectName: "typeField"
            anchors { left: parent.left; right: hint.left; verticalCenter: parent.verticalCenter; leftMargin: 20; rightMargin: 12 }
            color: Theme.frost; selectionColor: Theme.line; selectedTextColor: Theme.frost
            font.family: Theme.ui; font.pixelSize: 16
            clip: true; maximumLength: 500
            Accessible.role: Accessible.EditableText
            Accessible.name: "Type to Jarvis"
            Text { anchors.verticalCenter: parent.verticalCenter; visible: field.text === ""; text: "Type to Jarvis"; color: Theme.haze; font: field.font }
            Keys.onReturnPressed: ctl.submitTyped(field.text)
            Keys.onEnterPressed: ctl.submitTyped(field.text)
            Keys.onEscapePressed: ctl.closeTyping(true)
        }
        Text {
            id: hint
            anchors { right: parent.right; rightMargin: 18; verticalCenter: parent.verticalCenter }
            text: field.text === "" ? "Esc" : "Enter"
            color: field.text === "" ? Theme.haze : Theme.cyan
            font.family: Theme.num; font.pixelSize: 13
        }
    }
}

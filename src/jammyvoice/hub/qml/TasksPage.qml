// What's running, and the timers and reminders to come.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Glass {
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 22
        spacing: 12
        Text { text: "Tasks"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
        Text { text: "Running now"; font.family: Theme.ui; font.pixelSize: Theme.lead; font.weight: Font.DemiBold; color: Theme.frost; Layout.topMargin: 6 }
        Text { visible: hub.running.length === 0; text: "Nothing running in the background."; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze }
        Repeater {
            model: hub.running
            Text { required property var modelData; text: modelData.name + (modelData.detail ? ": " + modelData.detail : ""); font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.cyan }
        }
        Text { text: "Timers and reminders"; font.family: Theme.ui; font.pixelSize: Theme.lead; font.weight: Font.DemiBold; color: Theme.frost; Layout.topMargin: 14 }
        Text { visible: hub.tasks.length === 0; text: "None set. Say “remind me at 6 to…” or “set a timer for 10 minutes”."; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 8
            model: hub.tasks
            delegate: Rectangle {
                required property var modelData
                width: ListView.view.width
                height: 52
                radius: 4
                color: Qt.rgba(1, 1, 1, 0.03)
                border.width: 1
                border.color: Theme.edge
                readonly property date due: new Date(modelData.due)
                Text { x: 16; anchors.verticalCenter: parent.verticalCenter; text: Qt.formatTime(due, "HH:mm"); font.family: Theme.num; font.pixelSize: Theme.lead; color: Theme.cyan }
                Column {
                    x: 86; anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 100
                    Text { text: modelData.text || (modelData.kind === "timer" ? "Timer" : "Reminder"); width: parent.width; elide: Text.ElideRight; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost }
                    Text { text: (modelData.kind === "timer" ? "Timer, " : "Reminder, ") + Qt.formatDate(due, "ddd d MMM"); font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                }
            }
        }
    }
}

// Settings > Health: is everything working, and how to fix what isn't. Works even when Jarvis has crashed.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Flickable {
    id: tab
    contentHeight: col.implicitHeight + 20
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}

    ColumnLayout {
        id: col
        width: Math.min(tab.width - 16, 760)
        spacing: 10

        RowLayout {
            Layout.topMargin: 6
            Layout.fillWidth: true
            spacing: 16
            PillButton {
                text: health.running ? "Checking…" : health.rows.length ? "Check again" : "Check everything"
                solid: true
                enabled: !health.running
                onClicked: health.run()
            }
            Text {
                Layout.fillWidth: true
                text: health.running ? "This can take up to 20 seconds." : health.summary
                font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold
                color: health.running ? Theme.haze : health.ok ? Theme.cyan : Theme.ember
            }
        }
        FormHint { text: "Checks NVIDIA, your key, the AI models, his voice, the microphone and the speaker. It changes nothing." }

        Repeater {
            model: health.rows
            Rectangle {
                id: card
                required property var modelData
                Layout.fillWidth: true
                Layout.preferredHeight: lines.implicitHeight + (modelData.ok ? 14 : 24)
                opacity: health.running ? 0.5 : 1
                radius: 4
                color: modelData.ok ? "transparent" : Qt.rgba(1, 1, 1, 0.04)
                border.width: modelData.ok ? 0 : 1
                border.color: Theme.ember
                Text {
                    id: mark
                    x: 12; anchors.verticalCenter: parent.verticalCenter
                    text: card.modelData.ok ? "\uE73E" : "\uE7BA"
                    font.family: Theme.icons; font.pixelSize: 16
                    color: card.modelData.ok ? Theme.cyan : Theme.ember
                    Accessible.name: card.modelData.ok ? "Working" : "Problem"
                }
                Column {
                    id: lines
                    anchors { left: mark.right; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 14; rightMargin: 12 }
                    spacing: 4
                    Text { width: parent.width; text: card.modelData.what; textFormat: Text.PlainText; wrapMode: Text.Wrap; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost }
                    Text { visible: text !== ""; width: parent.width; text: card.modelData.fix; textFormat: Text.PlainText; wrapMode: Text.Wrap; font.family: Theme.ui; font.pixelSize: Theme.small + 1; color: Theme.haze }
                }
            }
        }

        RowLayout {
            Layout.topMargin: 8
            visible: health.rows.length > 0 && !health.ok
            spacing: 10
            FormButton { text: "Edit config file"; onClicked: advanced.editConfig() }
            FormButton { text: "Open logs folder"; onClicked: advanced.openLogs() }
        }
    }
}

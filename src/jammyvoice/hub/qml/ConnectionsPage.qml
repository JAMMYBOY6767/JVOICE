// What Jarvis can reach right now.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Glass {
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 22
        spacing: 14
        Text { text: "Connections"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
        Text { text: "What Jarvis can reach right now. Add MCP servers in Settings, under Advanced."; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze }
        GridLayout {
            Layout.fillWidth: true
            columns: width > 800 ? 3 : 2
            columnSpacing: 12
            rowSpacing: 12
            Repeater {
                model: hub.integrations.concat(hub.phones.map(function (p) { return { id: "phone:" + p, name: p, ok: true, detail: "Jammy Mobile, connected" } }))
                Rectangle {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 84
                    radius: 4
                    color: Qt.rgba(1, 1, 1, 0.03)
                    border.width: 1
                    border.color: modelData.ok ? Theme.hi(Qt.rgba(79 / 255, 216 / 255, 1, 0.28)) : Theme.edge
                    Rectangle { x: 16; y: 20; width: 8; height: 8; radius: 4; color: modelData.ok ? Theme.cyan : Theme.haze }
                    Column {
                        x: 34; y: 14
                        width: parent.width - 48
                        spacing: 4
                        Text { text: modelData.name; font.family: Theme.ui; font.pixelSize: Theme.body + 1; font.weight: Font.DemiBold; color: Theme.frost }
                        Text { text: modelData.detail; width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                    }
                }
            }
        }
        Item { Layout.fillHeight: true }
    }
}

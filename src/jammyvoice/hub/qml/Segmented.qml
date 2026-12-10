// A row of pills, one of which is chosen. options: [[value, label, enabled], ...]
import QtQuick
import QtQuick.Controls.Basic

Item {
    id: seg
    property var options: []
    property string value: ""
    property color accent: Theme.cyan
    property int pillWidth: 108
    signal picked(string value)
    implicitWidth: pills.implicitWidth
    implicitHeight: 30
    width: implicitWidth
    height: 30

    // the track behind the pills
    Rectangle {
        anchors.fill: parent
        radius: 15
        color: Qt.rgba(1, 1, 1, 0.03)
        border.width: 1
        border.color: Theme.edge
    }

    Row {
    id: pills
    Repeater {
        model: seg.options
        AbstractButton {
            id: pill
            required property var modelData
            required property int index
            readonly property bool chosen: seg.value === modelData[0]
            readonly property bool usable: modelData.length < 3 || modelData[2] !== false
            enabled: usable
            width: seg.pillWidth
            height: 30
            focusPolicy: Qt.StrongFocus
            Accessible.name: modelData[1]
            Accessible.role: Accessible.RadioButton
            Accessible.checked: chosen
            onClicked: if (!chosen) seg.picked(modelData[0])
            background: Rectangle {
                radius: 15
                color: pill.chosen ? seg.accent : (pill.hovered && pill.usable ? Qt.rgba(1, 1, 1, 0.06) : "transparent")
                border.width: pill.visualFocus ? 2 : 0
                border.color: Theme.frost
            }
            contentItem: Text {
                text: pill.modelData[1]
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                font.family: Theme.ui
                font.pixelSize: Theme.small + 1
                font.weight: pill.chosen ? Font.DemiBold : Font.Normal
                color: pill.chosen ? Theme.abyss : pill.usable ? Theme.frost : Qt.rgba(124 / 255, 139 / 255, 166 / 255, 0.45)
            }
        }
    }
    }
}

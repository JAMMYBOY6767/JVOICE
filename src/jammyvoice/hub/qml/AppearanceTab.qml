// Settings > Appearance: the window's colours and movement. It changes as you pick.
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

        FormSection { text: "Theme"; Layout.topMargin: 6 }
        GridLayout {
            Layout.fillWidth: true
            columns: 4
            columnSpacing: 10; rowSpacing: 10
            Repeater {
                model: look.themes
                AbstractButton {
                    id: card
                    required property var modelData
                    readonly property bool chosen: look.theme === modelData.id
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.preferredHeight: 62
                    focusPolicy: Qt.StrongFocus
                    Accessible.name: modelData.name
                    Accessible.role: Accessible.RadioButton
                    Accessible.checked: chosen
                    onClicked: look.setTheme(modelData.id)
                    background: Rectangle {
                        radius: 4
                        color: card.chosen ? Qt.rgba(1, 1, 1, 0.07) : card.hovered ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(1, 1, 1, 0.02)
                        border.width: card.visualFocus ? 2 : 1
                        border.color: card.visualFocus ? Theme.frost : card.chosen ? Theme.cyan : Theme.edge
                    }
                    contentItem: Item {
                        Rectangle {   // a little orb in the theme's own two colours
                            id: dot
                            x: 12; anchors.verticalCenter: parent.verticalCenter
                            width: 30; height: 30; radius: 15
                            color: "transparent"
                            border.width: 3; border.color: card.modelData.frame
                            Rectangle { anchors.centerIn: parent; width: 14; height: 14; radius: 7; color: card.modelData.accent }
                        }
                        Text {
                            anchors { left: dot.right; leftMargin: 10; right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                            text: card.modelData.name; elide: Text.ElideRight
                            font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: card.chosen ? Font.DemiBold : Font.Normal
                            color: Theme.frost
                        }
                    }
                }
            }
        }

        FormSection { text: "Your own colours" }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            FormLabel { text: "Main colour" }
            HueSlider { Layout.fillWidth: true; shown: look.accent; Accessible.name: "Main colour"; onPicked: function (v) { look.setAccent(v) } }
            ColourCode { id: mainCode; Layout.preferredWidth: 150; shown: look.accent; Accessible.name: "Main colour code"; apply: function (code) { return look.setAccent(code) } }
        }
        FormHint { text: mainCode.wrong ? "That isn't a colour code. It should look like #5CC8FF." : "The orb, buttons and anything lit up."; color: mainCode.wrong ? Theme.ember : Theme.haze }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            FormLabel { text: "Second colour" }
            HueSlider { Layout.fillWidth: true; shown: look.frame; Accessible.name: "Second colour"; onPicked: function (v) { look.setFrame(v) } }
            ColourCode { id: secondCode; Layout.preferredWidth: 150; shown: look.frame; Accessible.name: "Second colour code"; apply: function (code) { return look.setFrame(code) } }
        }
        FormHint { text: secondCode.wrong ? "That isn't a colour code. It should look like #5CC8FF." : "The frame, panels and the glow behind everything."; color: secondCode.wrong ? Theme.ember : Theme.haze }
        FormHint {
            text: "Paste a colour code like #5CC8FF from anywhere. Very dark colours are brightened a little so you can still read things."
        }

        FormSection { text: "Background" }
        Segmented {
            pillWidth: 130
            value: look.backdrop
            options: [["tinted", "Tinted"], ["black", "Black"]]
            onPicked: function (v) { look.setBackdrop(v) }
        }

        FormSection { text: "Animations" }
        Segmented {
            pillWidth: 130
            value: look.motion
            options: [["windows", "Same as Windows"], ["on", "On"], ["off", "Off"]]
            onPicked: function (v) { look.setMotion(v) }
        }
        FormHint { text: "Turning them off is a little lighter on the processor." }

        FormButton {
            Layout.topMargin: 14
            text: "Reset colours"
            enabled: look.theme !== "arc" || look.backdrop !== "tinted"
            onClicked: look.reset()
        }
    }
}

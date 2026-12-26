// Settings: each change applies at once and is saved to config.yaml by Jarvis.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Glass {
    id: page
    readonly property var s: hub.settings
    readonly property bool ready: s.speed !== undefined

    component Section: Text {
        Layout.topMargin: 18
        font.family: Theme.display
        font.pixelSize: Theme.lead
        font.weight: Font.DemiBold
        color: Theme.frost
    }
    component Hint: Text {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        font.family: Theme.ui
        font.pixelSize: Theme.small + 1
        color: Theme.haze
    }
    component Label: Text {
        Layout.preferredWidth: 170
        font.family: Theme.ui
        font.pixelSize: Theme.body
        color: Theme.frost
    }

    // one "how he talks" slider, 0 to 100
    component Manner: RowLayout {
        id: row
        required property string key
        required property string label
        required property string low
        required property string high
        Layout.fillWidth: true
        spacing: 12
        Label {
            text: row.label
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            Slider {
                id: level
                Layout.fillWidth: true
                from: 0; to: 100; stepSize: 5
                enabled: page.ready
                value: page.s[row.key] !== undefined ? page.s[row.key] : 50
                onMoved: levelSave.restart()
                Accessible.name: row.label
                background: Rectangle {
                    x: level.leftPadding; y: level.topPadding + level.availableHeight / 2 - height / 2
                    width: level.availableWidth; height: 4; radius: 2
                    color: Qt.rgba(1, 1, 1, 0.08)
                    Rectangle { width: level.visualPosition * parent.width; height: parent.height; radius: 2; color: Theme.cyan }
                }
                handle: Rectangle {
                    x: level.leftPadding + level.visualPosition * (level.availableWidth - width)
                    y: level.topPadding + level.availableHeight / 2 - height / 2
                    width: 18; height: 18; radius: 9
                    color: Theme.frost
                    border.width: level.visualFocus ? 3 : 0
                    border.color: Theme.cyan
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 6; Layout.rightMargin: 6
                Text { text: row.low; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                Item { Layout.fillWidth: true }
                Text { text: row.high; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
            }
        }
        Text { text: Math.round(level.value) + "%"; font.family: Theme.num; font.pixelSize: Theme.body; color: Theme.cyan; Layout.preferredWidth: 52 }
        Timer { id: levelSave; interval: 350; onTriggered: hub.setSetting(row.key, Math.round(level.value)) }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: 22
        contentHeight: col.implicitHeight + 20
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}

        ColumnLayout {
            id: col
            width: Math.min(flick.width - 16, 760)
            spacing: 10

            Text { text: "Settings"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
            Hint { text: "Changes take effect straight away and Jarvis keeps them for next time." }
            Hint { visible: !hub.linked; text: "Jarvis isn't connected, so settings can't be changed right now."; color: Theme.ember }

            // ---------- voice ----------
            Section { text: "Voice" }
            Toggle {
                Layout.fillWidth: true
                text: "Speak answers out loud"
                enabled: page.ready
                checked: page.s.speak === true
                onToggled: hub.setSetting("speak", checked)
            }
            Hint { text: "When off, answers only appear on screen." }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                spacing: 12
                Label { text: "Speaking speed" }
                Slider {
                    id: speed
                    Layout.fillWidth: true
                    from: 0.5; to: 2.0; stepSize: 0.05
                    enabled: page.ready
                    value: page.ready ? page.s.speed : 1.0
                    onMoved: speedSave.restart()
                    Accessible.name: "Speaking speed"
                    background: Rectangle {
                        x: speed.leftPadding; y: speed.topPadding + speed.availableHeight / 2 - height / 2
                        width: speed.availableWidth; height: 4; radius: 2
                        color: Qt.rgba(1, 1, 1, 0.08)
                        Rectangle { width: speed.visualPosition * parent.width; height: parent.height; radius: 2; color: Theme.cyan }
                    }
                    handle: Rectangle {
                        x: speed.leftPadding + speed.visualPosition * (speed.availableWidth - width)
                        y: speed.topPadding + speed.availableHeight / 2 - height / 2
                        width: 18; height: 18; radius: 9
                        color: Theme.frost
                        border.width: speed.visualFocus ? 3 : 0
                        border.color: Theme.cyan
                    }
                }
                Text { text: speed.value.toFixed(2) + "×"; font.family: Theme.num; font.pixelSize: Theme.body; color: Theme.cyan; Layout.preferredWidth: 52 }
                Timer { id: speedSave; interval: 350; onTriggered: hub.setSetting("speed", Math.round(speed.value * 100) / 100) }
            }

            // ---------- how he talks ----------
            Section { text: "Personality" }
            Hint { text: "How Jarvis talks. You'll hear it from his next reply." }
            Manner { key: "humour"; label: "Humour"; low: "All business"; high: "Comedian" }
            Manner { key: "sarcasm"; label: "Sarcasm"; low: "Sincere"; high: "Merciless" }
            Manner { key: "sophistication"; label: "Sophistication"; low: "Plain English"; high: "Royal butler" }
            Manner { key: "sir"; label: "Says “sir”"; low: "Never"; high: "Every time" }

            Text { Layout.topMargin: 10; text: "Hearing"; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost }
            Hint { text: "How Jarvis turns your voice into words. Faster means a shorter wait; more accurate gets names right more often." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Repeater {
                    model: [["fast", "Fastest", "About 0.25 s per request"],
                            ["balanced", "Balanced", "About 0.8 s"],
                            ["accurate", "Most accurate", "About 1.7 s, best with names"]]
                    AbstractButton {
                        id: hb
                        required property var modelData
                        readonly property bool chosen: page.s.hearing === modelData[0]
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1  // equal thirds
                        Layout.preferredHeight: 64
                        enabled: page.ready && hub.busySetting === ""
                        focusPolicy: Qt.StrongFocus
                        Accessible.name: modelData[1]
                        onClicked: if (!chosen) hub.setSetting("hearing", modelData[0])
                        background: Rectangle {
                            radius: 4
                            color: hb.chosen ? Qt.rgba(79 / 255, 216 / 255, 1, 0.12) : (hb.hovered ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(1, 1, 1, 0.02))
                            border.width: hb.visualFocus ? 2 : 1
                            border.color: hb.chosen ? Theme.cyan : hb.visualFocus ? Theme.frost : Theme.edge
                        }
                        contentItem: Column {
                            leftPadding: 12; topPadding: 10
                            spacing: 3
                            Text { text: hb.modelData[1]; font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: hb.chosen ? Theme.cyan : Theme.frost }
                            Text { text: hb.modelData[2]; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                        }
                    }
                }
            }
            Hint { visible: hub.busySetting === "hearing"; text: "Loading the new speech model. This takes a few seconds."; color: Theme.cyan }

            // ---------- sound ----------
            Section { text: "Sound" }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Label { text: "Microphone" }
                DarkCombo {
                    id: micBox
                    Layout.fillWidth: true
                    enabled: page.ready
                    model: ["Windows default"].concat(page.s.inputs || [])
                    currentIndex: page.s.input ? Math.max(0, model.indexOf(page.s.input)) : 0
                    onActivated: function (i) { hub.setSetting("input", i === 0 ? null : model[i]) }
                    Accessible.name: "Microphone"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Label { text: "Speaker" }
                DarkCombo {
                    id: spkBox
                    Layout.fillWidth: true
                    enabled: page.ready
                    model: ["Windows default"].concat(page.s.outputs || [])
                    currentIndex: page.s.output ? Math.max(0, model.indexOf(page.s.output)) : 0
                    onActivated: function (i) { hub.setSetting("output", i === 0 ? null : model[i]) }
                    Accessible.name: "Speaker"
                }
                Button {
                    id: testBtn
                    text: "Test"
                    enabled: page.ready
                    onClicked: hub.testSpeaker()
                    Accessible.name: "Test the speaker"
                    contentItem: Text { text: testBtn.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { implicitWidth: 72; implicitHeight: 36; radius: 4; color: testBtn.down ? Qt.rgba(1, 1, 1, 0.08) : "transparent"; border.width: testBtn.visualFocus ? 2 : 1; border.color: testBtn.visualFocus ? Theme.cyan : Theme.edgeHi }
                }
            }

            // ---------- weather ----------
            Section { text: "Weather" }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Label { text: "Home town" }
                TextField {
                    id: town
                    Layout.fillWidth: true
                    enabled: page.ready
                    text: page.s.home || ""
                    placeholderText: "e.g. Manchester"
                    font.family: Theme.ui; font.pixelSize: Theme.body
                    color: Theme.frost; placeholderTextColor: Theme.haze
                    onEditingFinished: if (text !== (page.s.home || "")) hub.setSetting("home", text)
                    Accessible.name: "Home town for the weather"
                    background: Rectangle { radius: 8; color: Qt.rgba(1, 1, 1, 0.04); border.width: town.activeFocus ? 2 : 1; border.color: town.activeFocus ? Theme.cyan : Theme.edge }
                }
            }
            Hint { text: "What “what's the weather” means when you don't name a place." }

            // ---------- spotify ----------
            Section { text: "Spotify" }
            Hint { text: page.s.spotify_connected ? "Your Spotify account is connected." : "Your Spotify account isn't connected. Sign in from the full settings below." }
            Segmented {
                pillWidth: 168
                enabled: page.ready
                value: page.s.spotify_control || ""
                options: [["spicetify", "The Spotify app"], ["web", "Your account"], ["search", "Just open searches"]]
                onPicked: function (v) { hub.setSetting("spotify_control", v) }
            }
            Hint { text: "How Jarvis plays music on this PC: through the Spotify app (needs its extension), through your account, or by opening a search for you to press play." }

            // ---------- holodeck ----------
            Section { text: "Holodeck" }
            Hint { text: page.s.sketchfab_key_set ? "Your Sketchfab key is saved. Say “show me” and a thing, in the Holodeck, to bring up a 3D model." : "To show real 3D models, Jarvis needs a free Sketchfab key: sign in at sketchfab.com, open Settings > Password & API, copy the API token and paste it here." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Label { text: "Sketchfab key" }
                TextField {
                    id: sfKey
                    Layout.fillWidth: true
                    enabled: page.ready
                    echoMode: TextInput.Password
                    placeholderText: page.s.sketchfab_key_set ? "Saved. Paste a new one to replace it" : "Paste your API token"
                    font.family: Theme.ui; font.pixelSize: Theme.body
                    color: Theme.frost; placeholderTextColor: Theme.haze
                    onAccepted: saveKey.clicked()
                    Accessible.name: "Sketchfab key"
                    background: Rectangle { radius: 8; color: Qt.rgba(1, 1, 1, 0.04); border.width: sfKey.activeFocus ? 2 : 1; border.color: sfKey.activeFocus ? Theme.cyan : Theme.edge }
                }
                Button {
                    id: saveKey
                    text: "Save key"
                    enabled: page.ready && sfKey.text.length > 0
                    onClicked: { hub.setSetting("sketchfab_key", sfKey.text); sfKey.text = "" }
                    Accessible.name: "Save the Sketchfab key"
                    contentItem: Text { text: saveKey.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; opacity: saveKey.enabled ? 1 : 0.5 }
                    background: Rectangle { implicitWidth: 92; implicitHeight: 36; radius: 4; color: saveKey.down ? Qt.rgba(1, 1, 1, 0.08) : "transparent"; border.width: saveKey.visualFocus ? 2 : 1; border.color: saveKey.visualFocus ? Theme.cyan : Theme.edgeHi }
                }
                Button {
                    id: clearKey
                    text: "Remove"
                    visible: page.s.sketchfab_key_set === true
                    enabled: page.ready
                    onClicked: hub.setSetting("sketchfab_key", "")
                    Accessible.name: "Remove the Sketchfab key"
                    contentItem: Text { text: clearKey.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { implicitWidth: 80; implicitHeight: 36; radius: 4; color: clearKey.down ? Qt.rgba(1, 1, 1, 0.08) : "transparent"; border.width: clearKey.visualFocus ? 2 : 1; border.color: clearKey.visualFocus ? Theme.cyan : Theme.edgeHi }
                }
            }
            Hint { text: "The key stays on this PC, in the .env file. It's only used to download models from Sketchfab." }

            // ---------- windows ----------
            Section { text: "Windows" }
            Toggle {
                Layout.fillWidth: true
                text: "Start Jarvis when Windows starts"
                visible: page.s.startup !== null && page.s.startup !== undefined
                checked: page.s.startup === true
                onToggled: hub.setSetting("startup", checked)
            }

            // ---------- the rest ----------
            Section { text: "More" }
            Hint { text: "Spotify sign-in, MCP connections, the Spotify extension and what Jarvis remembers are in the full settings window." }
            Button {
                id: moreBtn
                text: "Open full settings"
                enabled: hub.linked
                onClicked: hub.openSettings()
                contentItem: Text { text: moreBtn.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                background: Rectangle { implicitWidth: 170; implicitHeight: 36; radius: 4; color: moreBtn.down ? Qt.rgba(1, 1, 1, 0.08) : "transparent"; border.width: moreBtn.visualFocus ? 2 : 1; border.color: moreBtn.visualFocus ? Theme.cyan : Theme.edgeHi }
            }
        }
    }
}

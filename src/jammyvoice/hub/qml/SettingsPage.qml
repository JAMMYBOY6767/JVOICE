// Settings: each change applies at once and is saved to config.yaml by Jarvis.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Glass {
    id: page
    property string tab: "general"
    readonly property var s: hub.settings
    readonly property bool ready: s.speed !== undefined

    // one "how he talks" slider, 0 to 100
    component Manner: RowLayout {
        id: row
        required property string key
        required property string label
        required property string low
        required property string high
        Layout.fillWidth: true
        spacing: 12
        FormLabel {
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

    RowLayout {
        id: head
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 22; rightMargin: 60 }
        spacing: 24
        Text { text: "Settings"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
        Segmented {
            pillWidth: 118
            value: page.tab
            options: [["general", "General"], ["appearance", "Appearance"], ["memories", "Memories"], ["advanced", "Advanced"], ["health", "Health"]]
            onPicked: function (v) { page.tab = v }
        }
        Item { Layout.fillWidth: true }
    }
    AppearanceTab { anchors.fill: flick; visible: page.tab === "appearance" }
    AdvancedTab { anchors.fill: flick; visible: page.tab === "advanced" }
    MemoriesTab { anchors.fill: flick; visible: page.tab === "memories" }
    HealthTab { anchors.fill: flick; visible: page.tab === "health" }

    Flickable {
        id: flick
        visible: page.tab === "general"
        anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: parent.bottom; margins: 22; topMargin: 14 }
        contentHeight: col.implicitHeight + 20
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}

        ColumnLayout {
            id: col
            width: Math.min(flick.width - 16, 760)
            spacing: 10

            FormHint { text: "Changes take effect straight away and Jarvis keeps them for next time." }
            FormHint { visible: !hub.linked; text: "Jarvis isn't connected, so settings can't be changed right now."; color: Theme.ember }

            // ---------- voice ----------
            FormSection { text: "Voice" }
            Toggle {
                Layout.fillWidth: true
                text: "Speak answers out loud"
                enabled: page.ready
                checked: page.s.speak === true
                onToggled: hub.setSetting("speak", checked)
            }
            FormHint { text: "When off, answers only appear on screen." }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                spacing: 12
                FormLabel { text: "Speaking speed" }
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
            FormSection { text: "Personality" }
            FormHint { text: "How Jarvis talks. You'll hear it from his next reply." }
            Manner { key: "humour"; label: "Humour"; low: "All business"; high: "Comedian" }
            Manner { key: "sarcasm"; label: "Sarcasm"; low: "Sincere"; high: "Merciless" }
            Manner { key: "sophistication"; label: "Sophistication"; low: "Plain English"; high: "Royal butler" }
            Manner { key: "sir"; label: "Says “sir”"; low: "Never"; high: "Every time" }

            Text { Layout.topMargin: 10; text: "Hearing"; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost }
            FormHint { text: "How Jarvis turns your voice into words. Faster means a shorter wait; more accurate gets names right more often." }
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
                            color: hb.chosen ? Theme.hi(Qt.rgba(79 / 255, 216 / 255, 1, 0.12)) : (hb.hovered ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(1, 1, 1, 0.02))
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
            FormHint { visible: hub.busySetting === "hearing"; text: "Loading the new speech model. This takes a few seconds."; color: Theme.cyan }

            // ---------- sound ----------
            FormSection { text: "Sound" }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                FormLabel { text: "Microphone" }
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
                FormLabel { text: "" }
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 6
                    radius: 3; color: Qt.rgba(1, 1, 1, 0.08)
                    Accessible.name: "Microphone level"
                    Rectangle { width: parent.width * Math.min(1, advanced.level); height: parent.height; radius: 3; color: advanced.level > 0.92 ? Theme.ember : Theme.cyan }
                    Timer { interval: 60; repeat: true; running: flick.visible && page.visible && page.ready; onTriggered: advanced.pollLevel() }
                }
            }
            FormHint { text: "Say something. If the bar moves, he can hear you." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                FormLabel { text: "Speaker" }
                DarkCombo {
                    id: spkBox
                    Layout.fillWidth: true
                    enabled: page.ready
                    model: ["Windows default"].concat(page.s.outputs || [])
                    currentIndex: page.s.output ? Math.max(0, model.indexOf(page.s.output)) : 0
                    onActivated: function (i) { hub.setSetting("output", i === 0 ? null : model[i]) }
                    Accessible.name: "Speaker"
                }
                FormButton {
                    id: testBtn
                    text: "Test"
                    enabled: page.ready
                    onClicked: hub.testSpeaker()
                    Accessible.name: "Test the speaker"
                }
            }

            // ---------- weather ----------
            FormSection { text: "Weather" }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                FormLabel { text: "Home town" }
                FormField {
                    id: town
                    Layout.fillWidth: true
                    enabled: page.ready
                    text: page.s.home || ""
                    placeholderText: "e.g. Manchester"
                    onEditingFinished: if (text !== (page.s.home || "")) hub.setSetting("home", text)
                    Accessible.name: "Home town for the weather"
                }
            }
            FormHint { text: "What “what's the weather” means when you don't name a place." }

            // ---------- spotify ----------
            FormSection { text: "Spotify" }
            FormHint { text: page.s.spotify_connected ? "Your Spotify account is connected." : "Your Spotify account isn't connected. Sign in under Advanced." }
            Segmented {
                pillWidth: 168
                enabled: page.ready
                value: page.s.spotify_control || ""
                options: [["spicetify", "The Spotify app"], ["web", "Your account"], ["search", "Just open searches"]]
                onPicked: function (v) { hub.setSetting("spotify_control", v) }
            }
            FormHint { text: "How Jarvis plays music on this PC: through the Spotify app (needs its extension), through your account, or by opening a search for you to press play." }

            // ---------- holodeck ----------
            FormSection { text: "Holodeck" }
            FormHint { text: page.s.sketchfab_key_set ? "Your Sketchfab key is saved. Say “show me” and a thing, in the Holodeck, to bring up a 3D model." : "To show real 3D models, Jarvis needs a free Sketchfab key: sign in at sketchfab.com, open Settings > Password & API, copy the API token and paste it here." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                FormLabel { text: "Sketchfab key" }
                FormField {
                    id: sfKey
                    Layout.fillWidth: true
                    enabled: page.ready
                    echoMode: TextInput.Password
                    placeholderText: page.s.sketchfab_key_set ? "Saved. Paste a new one to replace it" : "Paste your API token"
                    onAccepted: saveKey.clicked()
                    Accessible.name: "Sketchfab key"
                }
                FormButton {
                    id: saveKey
                    text: "Save key"
                    enabled: page.ready && sfKey.text.length > 0
                    onClicked: { hub.setSetting("sketchfab_key", sfKey.text); sfKey.text = "" }
                    Accessible.name: "Save the Sketchfab key"
                }
                FormButton {
                    id: clearKey
                    text: "Remove"
                    visible: page.s.sketchfab_key_set === true
                    enabled: page.ready
                    onClicked: hub.setSetting("sketchfab_key", "")
                    Accessible.name: "Remove the Sketchfab key"
                }
            }
            FormHint { text: "The key stays on this PC, in the .env file. It's only used to download models from Sketchfab." }

            // ---------- server ----------
            FormSection { text: "Server alerts" }
            FormHint { text: page.s.server_name ? "Jarvis checks " + page.s.server_name + " every minute while this PC is awake, and tells your phone if it goes down or comes back." : "Jarvis can watch your home server from this PC and tell your phone if it goes down. Type its name in Tailscale, like jserver." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                FormLabel { text: "Server name" }
                FormField {
                    id: srvName
                    objectName: "ServerName"
                    Layout.fillWidth: true
                    enabled: page.ready
                    placeholderText: page.s.server_name || "jserver"
                    onAccepted: saveServer.clicked()
                    Accessible.name: "Server name"
                }
                FormButton {
                    id: saveServer
                    text: "Save name"
                    enabled: page.ready && srvName.text.length > 0
                    onClicked: { hub.setSetting("server_name", srvName.text); srvName.text = "" }
                    Accessible.name: "Save the server name"
                }
                FormButton {
                    text: "Stop watching"
                    visible: !!page.s.server_name
                    enabled: page.ready
                    onClicked: hub.setSetting("server_name", "")
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                visible: !!page.s.server_name && !!page.s.alert_topic
                FormLabel { text: "Phone code" }
                FormField {
                    Layout.fillWidth: true
                    readOnly: true
                    selectByMouse: true
                    text: page.s.alert_topic || ""
                    Accessible.name: "Phone alert code"
                }
                FormButton {
                    text: "Send a test"
                    enabled: page.ready
                    onClicked: hub.setSetting("alert_test", true)
                    Accessible.name: "Send a test alert to your phone"
                }
            }
            FormHint {
                visible: !!page.s.server_name && !!page.s.alert_topic
                text: "On your phone, install the free ntfy app, tap +, and type this code as the topic. Keep it to yourself: anyone who has it can read your alerts and send you fake ones."
            }

            FormHint {
                visible: !!page.s.server_name
                text: page.s.server_login ? "Jarvis can log in to " + page.s.server_name + " as " + page.s.server_login + ". He can check what's wrong, restart Jarvis there and keep his backups there, nothing else, and he asks before a restart. After an update, he may ask you to run this command there again." : page.s.server_setup ? "Paste this command into a terminal on " + page.s.server_name + " and press Enter. It prints a login name: type that below." : "To let Jarvis find out what's wrong on " + page.s.server_name + ", he needs a key to it. The key only lets him check things, restart Jarvis there and keep his backups there."
            }
            FormButton {
                text: "Make the key"
                visible: !!page.s.server_name && !page.s.server_setup
                enabled: page.ready
                onClicked: hub.setSetting("server_key", true)
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                visible: !!page.s.server_name && !!page.s.server_setup
                FormLabel { text: "Server command" }
                FormField {
                    id: srvCommand
                    Layout.fillWidth: true
                    readOnly: true
                    text: page.s.server_setup || ""
                    onTextChanged: cursorPosition = 0
                    Accessible.name: "Command to run on the server"
                }
                FormButton {
                    text: "Copy"
                    onClicked: { srvCommand.selectAll(); srvCommand.copy() }
                    Accessible.name: "Copy the server command"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                visible: !!page.s.server_name && !!page.s.server_setup
                FormLabel { text: "Login name" }
                FormField {
                    id: srvLogin
                    Layout.fillWidth: true
                    enabled: page.ready
                    placeholderText: page.s.server_login || "The name the command printed"
                    onAccepted: tryLogin.clicked()
                    Accessible.name: "Login name on the server"
                }
                FormButton {
                    id: tryLogin
                    text: "Connect"
                    enabled: page.ready && srvLogin.text.length > 0
                    onClicked: { hub.setSetting("server_login", srvLogin.text); srvLogin.text = "" }
                    Accessible.name: "Connect to the server"
                }
            }

            // ---------- backups ----------
            FormSection { text: "Backups"; visible: !!page.s.server_login }
            FormHint {
                visible: !!page.s.server_login
                text: !page.s.backup_code ? "Jarvis can keep an encrypted copy of his memories, settings and keys on " + page.s.server_name + ", made every night. If this PC breaks, you can put it all back." : (page.s.backup_last ? "Last backed up " + page.s.backup_last + ". " : "Not backed up yet. ") + "He does it every night, or as soon as he can after."
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                visible: !!page.s.server_login
                FormLabel { text: "Recovery code"; visible: !!page.s.backup_code }
                FormField {
                    Layout.fillWidth: true
                    visible: !!page.s.backup_code
                    readOnly: true
                    text: page.s.backup_code || ""
                    Accessible.name: "Backup recovery code"
                }
                FormButton {
                    text: page.s.backup_code ? "Back up now" : "Turn on backups"
                    enabled: page.ready
                    onClicked: hub.setSetting("backup_now", true)
                }
            }
            FormHint {
                visible: !!page.s.server_login && !!page.s.backup_code
                text: "Write this code down and keep it somewhere that isn't this PC. Without it nobody can open the backups, not even you."
            }

            // ---------- windows ----------
            FormSection { text: "Windows" }
            Toggle {
                Layout.fillWidth: true
                text: "Start Jarvis when Windows starts"
                visible: page.s.startup !== null && page.s.startup !== undefined
                checked: page.s.startup === true
                onToggled: hub.setSetting("startup", checked)
            }
        }
    }
}

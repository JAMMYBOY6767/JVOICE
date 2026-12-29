// Settings > Advanced: Spotify sign-in, MCP servers, what Jarvis remembers, and his files.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Flickable {
    id: tab
    property string opened: ""     // the server whose tools are showing
    property string removing: ""   // the server waiting for a second click
    readonly property var i: advanced.info
    contentHeight: col.implicitHeight + 20
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}

    Timer { interval: 1000; running: tab.visible && hub.linked; repeat: true; triggeredOnStart: true; onTriggered: advanced.refresh() }
    Timer { id: removeTimer; interval: 4000; onTriggered: tab.removing = "" }

    component Note: FormHint {
        required property string about
        readonly property var n: advanced.notes[about]
        visible: n.text !== ""
        text: n.text
        color: n.bad ? Theme.ember : Theme.cyan
    }

    ColumnLayout {
        id: col
        width: Math.min(tab.width - 16, 760)
        spacing: 10
        enabled: hub.linked

        // ---------- spotify ----------
        FormSection { text: "Spotify account"; Layout.topMargin: 6 }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            FormLabel { text: "Client ID" }
            FormField {
                id: clientId
                Layout.fillWidth: true
                maximumLength: 64
                text: tab.i.spotify_id || ""
                placeholderText: "From developer.spotify.com"
                Accessible.name: "Spotify client ID"
                onAccepted: advanced.connectSpotify(text)
            }
            FormButton {
                text: advanced.busy === "spotify" ? "Waiting…" : tab.i.spotify_connected ? "Reconnect" : "Connect"
                enabled: advanced.busy === ""
                onClicked: advanced.connectSpotify(clientId.text)
            }
        }
        FormHint {
            text: tab.i.spotify_connected ? "Connected. Say “play” and a song name."
                : "Sign in once. Playing needs Spotify Premium. In your app on developer.spotify.com, add this Redirect URI: " + (tab.i.redirect_uri || "")
        }
        Note { about: "spotify" }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 12
            FormLabel { text: "Spotify app extension" }
            FormHint {
                text: tab.i.ext_connected ? "Connected." : tab.i.ext_installed ? "Installed. It connects while Spotify is open." : "Not installed. Needs Spicetify. Spotify restarts once."
            }
            FormButton {
                text: tab.i.ext_installed ? "Reinstall" : "Install"
                enabled: advanced.busy === ""
                onClicked: advanced.installExtension()
            }
        }
        Note { about: "install" }

        // ---------- MCP ----------
        FormSection { text: "MCP servers" }
        FormHint { text: "Each server adds its tools to Jarvis. A tool asks you first unless you let it run on its own. What a server sends back is never taken as an instruction." }
        Repeater {
            model: advanced.servers
            Rectangle {
                id: card
                required property var modelData
                readonly property bool open: tab.opened === modelData.name
                Layout.fillWidth: true
                Layout.preferredHeight: inner.implicitHeight + 24
                radius: 4
                color: Qt.rgba(1, 1, 1, 0.03)
                border.width: 1; border.color: Theme.edge
                ColumnLayout {
                    id: inner
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Rectangle { Layout.preferredWidth: 8; Layout.preferredHeight: 8; radius: 4; color: card.modelData.bad ? Theme.ember : card.modelData.ok ? Theme.cyan : Theme.haze }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Text { text: card.modelData.name; font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: Theme.frost }
                            Text { Layout.fillWidth: true; text: card.modelData.target; textFormat: Text.PlainText; elide: Text.ElideRight; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                            Text { Layout.fillWidth: true; text: card.modelData.status; textFormat: Text.PlainText; wrapMode: Text.Wrap; font.family: Theme.ui; font.pixelSize: Theme.small; color: card.modelData.bad ? Theme.ember : Theme.haze }
                        }
                        FormButton {
                            visible: card.modelData.tools.length > 0
                            text: card.open ? "Hide tools" : "Tools (" + card.modelData.tools.length + ")"
                            Accessible.name: text + ", " + card.modelData.name
                            onClicked: tab.opened = card.open ? "" : card.modelData.name
                        }
                        FormButton {
                            text: tab.removing === card.modelData.name ? "Click again to remove" : "Remove"
                            enabled: advanced.busy !== "mcp"
                            Accessible.name: text + ", " + card.modelData.name
                            onClicked: {
                                if (tab.removing === card.modelData.name) { tab.removing = ""; advanced.removeServer(card.modelData.name) }
                                else { tab.removing = card.modelData.name; removeTimer.restart() }
                            }
                        }
                    }
                    Repeater {
                        model: card.open ? card.modelData.tools : []
                        RowLayout {
                            id: tool
                            required property var modelData
                            Layout.fillWidth: true
                            Text { Layout.fillWidth: true; text: tool.modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight; font.family: Theme.ui; font.pixelSize: Theme.small + 1; color: Theme.frost }
                            Segmented {
                                pillWidth: 96
                                value: tool.modelData["class"]
                                accent: value === "SAFE" ? Theme.cyan : value === "CONFIRM" ? Theme.amber : Theme.ember
                                options: [["SAFE", "On its own"], ["CONFIRM", "Asks first"], ["BLOCKED", "Never"]]
                                onPicked: function (v) { advanced.setToolClass(card.modelData.name, tool.modelData.name, v) }
                            }
                        }
                    }
                }
            }
        }
        FormHint { visible: advanced.servers.length === 0; text: "No servers yet." }

        Text { Layout.topMargin: 6; text: "Add a server"; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            FormField { id: newName; Layout.preferredWidth: 170; placeholderText: "Name"; Accessible.name: "New server name"; onAccepted: newTarget.forceActiveFocus() }
            FormField { id: newTarget; Layout.fillWidth: true; placeholderText: "Command or URL"; Accessible.name: "New server command or URL"; onAccepted: tab.add() }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            FormField { id: newKeys; Layout.fillWidth: true; placeholderText: "Names of keys it needs from .env (optional)"; Accessible.name: "Names of keys from the .env file"; onAccepted: tab.add() }
            FormButton { text: "Add"; enabled: advanced.busy !== "mcp"; onClicked: tab.add() }
        }
        FormHint { text: "Type only a key's name here, never the key itself." }
        Note { about: "mcp" }
        RowLayout {
            spacing: 10
            PillButton {
                text: advanced.dirty ? "Save and reconnect" : "Reconnect"
                solid: advanced.dirty
                enabled: advanced.busy === ""
                onClicked: if ((newName.text.trim() === "" && newTarget.text.trim() === "") || tab.add()) advanced.saveServers()   // one typed in but not added is meant too
            }
            FormButton { visible: advanced.dirty; text: "Undo changes"; enabled: advanced.busy !== "mcp"; onClicked: advanced.undoServers() }
        }

        // ---------- memory ----------
        FormSection { text: "Memory" }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            FormHint {
                readonly property int n: tab.i.memory_count || 0
                text: n === 0 ? "Jarvis isn't remembering anything." : n === 1 ? "Jarvis remembers 1 thing about you." : "Jarvis remembers " + n + " things about you."
            }
            FormButton {
                id: forget
                property bool sure: false
                visible: (tab.i.memory_count || 0) > 0
                text: sure ? "Click again to forget it all" : "Forget everything"
                onClicked: { if (sure) advanced.forgetAll(); else forgetTimer.restart(); sure = !sure }
                Timer { id: forgetTimer; interval: 4000; onTriggered: forget.sure = false }
            }
        }

        // ---------- files ----------
        FormSection { text: "Files" }
        RowLayout {
            spacing: 10
            FormButton { text: "Edit config file"; onClicked: advanced.editConfig() }
            FormButton { text: "Open logs folder"; onClicked: advanced.openLogs() }
        }
        FormHint { text: "Restart Jarvis after editing the config file." }
    }

    function add() {
        if (!advanced.addServer(newName.text, newTarget.text, newKeys.text)) return false
        newName.text = ""; newTarget.text = ""; newKeys.text = ""
        return true
    }
}

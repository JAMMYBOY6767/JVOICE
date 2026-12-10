// Permissions: what Jarvis may do on its own, what needs your yes, and what it never does.
// Tightening applies at once. Loosening asks you first. Locked tools can't be loosened at all.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Glass {
    id: page
    readonly property var rank: ({ "BLOCKED": 0, "CONFIRM": 1, "SAFE": 2 })
    readonly property var words: ({ "SAFE": "On its own", "CONFIRM": "Asks first", "BLOCKED": "Never" })
    property string klass: ""

    function cap(t) { return t.replace(/^./, function (c) { return c.toUpperCase() }) }
    function nice(tool) {
        var m = /^mcp__(.+?)__(.+)$/.exec(tool)  // an MCP tool: "Blender: generate 3d"
        return m ? cap(m[1].replace(/_/g, " ")) + ": " + m[2].replace(/_/g, " ") : cap(tool.replace(/_/g, " "))
    }

    function pick(p, level) {
        if (rank[level] > rank[p["class"]]) {  // looser: say what it means first
            ask.tool = p.tool
            ask.about = p.about
            ask.level = level
            ask.open()
        } else {
            hub.setPermission(p.tool, level)
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 22
        spacing: 12

        Text { text: "Permissions"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
        Text {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: "Choose what Jarvis may do on its own and what needs your yes first. Installing software, running programs, shutting down and pairing a phone always ask. Deleting files and sending messages are never allowed."
            font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze
        }
        RowLayout {
            spacing: 10
            TextField {
                id: search
                Layout.preferredWidth: 240
                placeholderText: "Find a tool"
                font.family: Theme.ui
                font.pixelSize: Theme.body
                color: Theme.frost
                placeholderTextColor: Theme.haze
                Accessible.name: "Find a tool"
                background: Rectangle { radius: 8; color: Qt.rgba(1, 1, 1, 0.04); border.width: search.activeFocus ? 2 : 1; border.color: search.activeFocus ? Theme.cyan : Theme.edge }
            }
            Segmented {
                value: page.klass
                pillWidth: 96
                options: [["", "All"], ["CONFIRM", "Asks first"], ["SAFE", "On its own"], ["BLOCKED", "Never"]]
                onPicked: function (v) { page.klass = v }
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 0
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            model: hub.permissions.filter(function (p) {
                var q = search.text.toLowerCase().replace(/ /g, "_")
                return (page.klass === "" || p["class"] === page.klass)
                    && (q === "" || p.tool.indexOf(q) >= 0 || p.about.toLowerCase().indexOf(search.text.toLowerCase()) >= 0)
            })
            delegate: Item {
                id: row
                required property var modelData
                readonly property string lock: modelData.lock || ""
                width: ListView.view.width
                height: 58
                Column {
                    x: 4
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - levels.width - 24
                    spacing: 3
                    Text { text: page.nice(row.modelData.tool); font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: Theme.frost }
                    Text {
                        width: parent.width
                        elide: Text.ElideRight
                        text: row.lock === "ask" ? "Always asks first, for safety. " + row.modelData.about
                            : row.lock === "never" ? "Never allowed, for safety."
                            : row.lock === "mcp" ? "From an MCP server: set it in the full settings, under Connections."
                            : row.modelData.about
                        font.family: Theme.ui; font.pixelSize: Theme.small
                        color: row.lock !== "" ? Theme.amber : Theme.haze
                    }
                }
                Segmented {
                    id: levels
                    anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                    pillWidth: 96
                    enabled: hub.linked && row.lock !== "mcp"
                    opacity: enabled ? 1 : 0.5
                    value: row.modelData["class"]
                    accent: value === "SAFE" ? Theme.cyan : value === "CONFIRM" ? Theme.amber : Theme.ember
                    options: [["SAFE", "On its own", row.lock === ""],
                              ["CONFIRM", "Asks first", row.lock === "" || row.lock === "ask"],
                              ["BLOCKED", "Never", row.lock !== "mcp"]]
                    onPicked: function (v) { page.pick(row.modelData, v) }
                }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.edge }
            }
        }
        Text {
            visible: list.count === 0
            text: hub.linked ? "No tools match." : "Jarvis isn't connected."
            font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze
        }
    }

    // ---------- "are you sure?" before Jarvis gets more freedom ----------
    Popup {
        id: ask
        property string tool: ""
        property string about: ""
        property string level: ""
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(460, page.width - 40)
        modal: true
        focus: true
        padding: 24
        Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.55) }
        background: Rectangle { radius: 16; color: Theme.deep; border.width: 1; border.color: Theme.edgeHi }
        contentItem: ColumnLayout {
            spacing: 14
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: ask.level === "SAFE" ? "Let Jarvis use “" + page.nice(ask.tool) + "” without asking?"
                                           : "Allow “" + page.nice(ask.tool) + "” again, asking you first each time?"
                font.family: Theme.display; font.pixelSize: Theme.lead; font.weight: Font.DemiBold; color: Theme.frost
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: ask.about + (ask.level === "SAFE" ? "\n\nJarvis will do this straight away whenever it decides to, including after reading a web page or file. You can change it back here at any time." : "")
                font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 10
                Button {
                    id: cancelBtn
                    text: "Cancel"
                    focus: true
                    onClicked: ask.close()
                    contentItem: Text { text: cancelBtn.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { implicitWidth: 96; implicitHeight: 36; radius: 18; color: "transparent"; border.width: cancelBtn.visualFocus ? 2 : 1; border.color: cancelBtn.visualFocus ? Theme.cyan : Theme.edgeHi }
                }
                Button {
                    id: allowBtn
                    text: ask.level === "SAFE" ? "Let it run on its own" : "Ask me first"
                    onClicked: { hub.setPermission(ask.tool, ask.level); ask.close() }
                    contentItem: Text { text: allowBtn.text; font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: Theme.abyss; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { implicitWidth: 170; implicitHeight: 36; radius: 18; color: allowBtn.down ? Theme.azure : Theme.cyan; border.width: allowBtn.visualFocus ? 2 : 0; border.color: Theme.frost }
                }
            }
        }
    }
}

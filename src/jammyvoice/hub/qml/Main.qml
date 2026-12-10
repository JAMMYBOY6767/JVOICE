// JammyHub: the home for Jarvis. Tokens and layout: docs/superpowers/specs/2026-12-10-jarvis-desktop-app-design.md
import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Shapes

Window {
    id: win
    objectName: "main"
    width: 1180
    height: 760
    minimumWidth: 720
    minimumHeight: 520
    visible: false
    color: Theme.abyss
    title: "Jarvis"

    readonly property string st: hub.state
    readonly property bool busy: ["listening", "followup", "thinking", "speaking", "confirming", "countdown"].indexOf(st) >= 0
    readonly property bool wide: width >= 1080
    property int page: 0
    property var now: new Date()

    Timer { interval: 1000; running: true; repeat: true; onTriggered: win.now = new Date() }

    onClosing: function (close) { close.accepted = false; ctl.hideMain() }

    Shortcut { sequences: ["Ctrl+L", "/"]; onActivated: { win.page = 0; input.forceActiveFocus() } }
    Shortcut { sequence: "Escape"; enabled: win.busy; onActivated: hub.stop() }
    Shortcut { sequence: "Ctrl+1"; onActivated: win.page = 0 }
    Shortcut { sequence: "Ctrl+2"; onActivated: win.page = 1 }
    Shortcut { sequence: "Ctrl+3"; onActivated: win.page = 2 }
    Shortcut { sequence: "Ctrl+4"; onActivated: win.page = 3 }
    Shortcut { sequence: "Ctrl+5"; onActivated: win.page = 4 }

    // ---------- backdrop: a deep field with a cool glow behind the orb, for the glass to sit on ----------
    Shape {
        anchors.fill: parent
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: win.width * 0.48; centerY: win.height * 0.18
                centerRadius: Math.max(win.width, win.height) * 0.75
                focalX: centerX; focalY: centerY
                GradientStop { position: 0.0; color: "#0F2244" }
                GradientStop { position: 0.55; color: "#080F1D" }
                GradientStop { position: 1.0; color: Theme.abyss }
            }
            PathRectangle { x: 0; y: 0; width: win.width; height: win.height }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 14

        // ---------- sidebar ----------
        ColumnLayout {
            Layout.preferredWidth: 180
            Layout.fillHeight: true
            spacing: 4

            Row {
                Layout.leftMargin: 6
                Layout.bottomMargin: 18
                Layout.topMargin: 4
                spacing: 10
                JarvisOrb { size: 34; mode: hub.state; reduced: true; mic: 0; out: 0 }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    Text { text: "Jarvis"; font.family: Theme.display; font.pixelSize: Theme.lead; font.weight: Font.DemiBold; color: Theme.frost }
                    Text { text: Theme.word(hub.state); font.family: Theme.ui; font.pixelSize: Theme.small; color: hub.linked ? Theme.cyan : Theme.ember }
                }
            }
            NavItem { text: "Home"; current: win.page === 0; onClicked: win.page = 0 }
            NavItem { text: "Activity"; current: win.page === 1; onClicked: win.page = 1; badge: hub.feedModel.count > 0 ? String(hub.feedModel.count) : "" }
            NavItem { text: "Connections"; current: win.page === 2; onClicked: { win.page = 2; hub.refresh() } }
            NavItem {
                text: "Tasks"; current: win.page === 3
                badge: (hub.running.length + hub.tasks.length) > 0 ? String(hub.running.length + hub.tasks.length) : ""
                onClicked: { win.page = 3; hub.refresh() }
            }
            NavItem { text: "Permissions"; current: win.page === 4; onClicked: { win.page = 4; hub.refresh() } }
            Item { Layout.fillHeight: true }
            NavItem { text: "Settings"; onClicked: hub.openSettings(); enabled: hub.linked; opacity: enabled ? 1 : 0.4 }
            NavItem { text: "Compact orb"; onClicked: ctl.toggleCompact() }
        }

        // ---------- pages ----------
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: win.page

            // ===== Home =====
            RowLayout {
                spacing: 14
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 10

                    // orb and the line under it
                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: chat.count > 0 ? 300 : Math.max(380, win.height * 0.55)
                        Behavior on Layout.preferredHeight { enabled: !hub.reducedMotion; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }

                        JarvisOrb {
                            id: bigOrb
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: 6
                            size: chat.count > 0 ? 170 : 220
                            Behavior on size { enabled: !hub.reducedMotion; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                            mode: hub.state
                            mic: hub.micLevel
                            out: hub.outLevel
                            reduced: hub.reducedMotion
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: win.busy ? hub.stop() : input.forceActiveFocus()
                                Accessible.name: win.busy ? "Stop Jarvis" : "Type to Jarvis"
                            }
                        }
                        Column {
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.top: bigOrb.bottom
                            anchors.topMargin: 8
                            spacing: 4
                            // ambient: the clock while Jarvis stands by
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                visible: hub.linked && !win.busy
                                text: Qt.formatTime(win.now, "HH:mm")
                                font.family: Theme.num
                                font.weight: Font.Light
                                font.pixelSize: chat.count > 0 ? 44 : Theme.hero
                                color: Theme.frost
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                visible: hub.linked && !win.busy
                                text: Qt.formatDate(win.now, "dddd d MMMM")
                                font.family: Theme.ui
                                font.pixelSize: Theme.lead
                                color: Theme.haze
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                visible: hub.linked && win.busy
                                text: Theme.word(hub.state)
                                font.family: Theme.display
                                font.pixelSize: Theme.title
                                color: win.busy ? Theme.cyan : Theme.frost
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: Math.min(560, win.width * 0.5)
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.Wrap
                                maximumLineCount: 2
                                elide: Text.ElideRight
                                visible: hub.linked
                                text: hub.tutorial !== "" ? "Watching your screen: " + hub.tutorial
                                    : hub.state === "listening" && hub.heard === "" ? "Go ahead"
                                    : hub.state === "muted" ? "Microphone off. Unmute from the tray."
                                    : (win.busy && hub.heard !== "") ? "“" + hub.heard + "”"
                                    : chat.count === 0 ? "Say “Hey Jarvis”, or type below" : ""
                                font.family: Theme.ui
                                font.pixelSize: Theme.body
                                color: Theme.haze
                            }
                            // not connected: say why, and offer to start Jarvis
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                visible: !hub.linked
                                text: hub.problem
                                font.family: Theme.ui
                                font.pixelSize: Theme.lead
                                color: Theme.frost
                            }
                            Button {
                                id: startBtn
                                anchors.horizontalCenter: parent.horizontalCenter
                                visible: !hub.linked && hub.problem.indexOf("isn't running") >= 0
                                text: "Start Jarvis"
                                onClicked: hub.startJarvis()
                                font.family: Theme.ui
                                font.pixelSize: Theme.body
                                contentItem: Text { text: startBtn.text; font: startBtn.font; color: Theme.abyss; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                background: Rectangle { implicitWidth: 140; implicitHeight: 36; radius: 18; color: startBtn.down ? Theme.azure : Theme.cyan }
                            }
                        }
                    }

                    // the conversation
                    ChatView {
                        id: chat
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.leftMargin: 8
                        Layout.rightMargin: 8
                        model: hub.chatModel
                        reduced: hub.reducedMotion
                    }

                    // yes / cancel, when Jarvis asks
                    Glass {
                        Layout.fillWidth: true
                        Layout.preferredHeight: confirmCol.implicitHeight + 28
                        visible: hub.confirmText !== ""
                        border.color: Qt.rgba(1, 199 / 255, 100 / 255, 0.45)
                        RowLayout {
                            id: confirmCol
                            anchors.fill: parent
                            anchors.margins: 14
                            spacing: 12
                            Text {
                                Layout.fillWidth: true
                                text: hub.confirmText
                                wrapMode: Text.Wrap
                                font.family: Theme.ui
                                font.pixelSize: Theme.body + 1
                                color: Theme.frost
                            }
                            Button {
                                id: yesBtn
                                text: "Yes, go ahead"
                                onClicked: hub.answer(true)
                                contentItem: Text { text: yesBtn.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.abyss; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                background: Rectangle { implicitWidth: 130; implicitHeight: 34; radius: 17; color: yesBtn.down ? "#E8B050" : Theme.amber }
                            }
                            Button {
                                id: noBtn
                                text: "Cancel"
                                onClicked: hub.answer(false)
                                contentItem: Text { text: noBtn.text; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                background: Rectangle { implicitWidth: 96; implicitHeight: 34; radius: 17; color: "transparent"; border.width: 1; border.color: Theme.edgeHi }
                            }
                        }
                    }

                    // type to Jarvis
                    Glass {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 52
                        radius: 26
                        border.color: input.activeFocus ? Theme.edgeHi : Theme.edge
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 20
                            anchors.rightMargin: 8
                            spacing: 8
                            TextField {
                                id: input
                                Layout.fillWidth: true
                                placeholderText: hub.linked ? "Ask Jarvis anything" : "Jarvis isn't connected"
                                enabled: hub.linked
                                font.family: Theme.ui
                                font.pixelSize: Theme.body + 1
                                color: Theme.frost
                                placeholderTextColor: Theme.haze
                                selectByMouse: true
                                background: Item {}
                                Accessible.name: "Message to Jarvis"
                                onAccepted: if (hub.submit(text)) { text = ""; chat.pinned = true }
                            }
                            Button {
                                id: actBtn
                                readonly property bool stopping: win.busy
                                text: stopping ? "Stop" : "Send"
                                enabled: hub.linked && (stopping || input.text.trim() !== "")
                                onClicked: stopping ? hub.stop() : input.accepted()
                                Accessible.name: stopping ? "Stop Jarvis" : "Send"
                                contentItem: Text { text: actBtn.text; font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: actBtn.stopping ? Theme.frost : Theme.abyss; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                background: Rectangle {
                                    implicitWidth: 78; implicitHeight: 36; radius: 18
                                    color: actBtn.stopping ? Qt.rgba(1, 107 / 255, 94 / 255, actBtn.down ? 0.5 : 0.3) : (actBtn.down ? Theme.azure : Theme.cyan)
                                    opacity: actBtn.enabled ? 1 : 0.35
                                }
                            }
                        }
                    }
                }

                // live activity, on wide windows
                Glass {
                    visible: win.wide
                    Layout.preferredWidth: 300
                    Layout.fillHeight: true
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 10
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Activity"; font.family: Theme.display; font.pixelSize: Theme.lead; font.weight: Font.DemiBold; color: Theme.frost; Layout.fillWidth: true }
                            Text { text: hub.lastLatency !== "" ? "Last answer " + hub.lastLatency : ""; font.family: Theme.num; font.pixelSize: Theme.small; color: Theme.haze }
                        }
                        Repeater {
                            model: hub.running
                            Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredHeight: 44
                                radius: 10
                                color: Qt.rgba(79 / 255, 216 / 255, 1, 0.08)
                                border.width: 1
                                border.color: Qt.rgba(79 / 255, 216 / 255, 1, 0.25)
                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    x: 12
                                    width: parent.width - 24
                                    Text { text: modelData.name; font.family: Theme.ui; font.pixelSize: Theme.small + 1; font.weight: Font.DemiBold; color: Theme.cyan }
                                    Text { text: modelData.detail; width: parent.width; elide: Text.ElideRight; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                                }
                            }
                        }
                        FeedView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            model: hub.feedModel
                        }
                        Text {
                            visible: hub.feedModel.count === 0
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: "What Jarvis does shows up here: apps opened, songs played, answers and how long they took."
                            font.family: Theme.ui
                            font.pixelSize: Theme.small
                            color: Theme.haze
                        }
                    }
                }
            }

            // ===== Activity =====
            Glass {
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 22
                    spacing: 14
                    Text { text: "Activity"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
                    Text {
                        text: hub.lastLatency !== "" ? "The last answer took " + hub.lastLatency + ", from the end of your request to the end of the reply." : "Nothing yet since the app connected."
                        font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze
                    }
                    FeedView { Layout.fillWidth: true; Layout.fillHeight: true; model: hub.feedModel }
                }
            }

            // ===== Connections =====
            Glass {
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 22
                    spacing: 14
                    Text { text: "Connections"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
                    Text { text: "What Jarvis can reach right now. Add MCP servers in Settings."; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: win.width > 1000 ? 3 : 2
                        columnSpacing: 12
                        rowSpacing: 12
                        Repeater {
                            model: hub.integrations.concat(hub.phones.map(function (p) { return { id: "phone:" + p, name: p, ok: true, detail: "Jammy Mobile, connected" } }))
                            Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredHeight: 84
                                radius: 12
                                color: Qt.rgba(1, 1, 1, 0.03)
                                border.width: 1
                                border.color: modelData.ok ? Qt.rgba(79 / 255, 216 / 255, 1, 0.28) : Theme.edge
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

            // ===== Tasks =====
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
                            radius: 10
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

            // ===== Permissions =====
            Glass {
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 22
                    spacing: 12
                    Text { text: "Permissions"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: "What Jarvis may do on its own, what needs your yes first, and what it never does."
                        font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze
                    }
                    RowLayout {
                        spacing: 8
                        TextField {
                            id: permSearch
                            Layout.preferredWidth: 260
                            placeholderText: "Find a tool"
                            font.family: Theme.ui
                            font.pixelSize: Theme.body
                            color: Theme.frost
                            placeholderTextColor: Theme.haze
                            background: Rectangle { radius: 8; color: Qt.rgba(1, 1, 1, 0.04); border.width: 1; border.color: permSearch.activeFocus ? Theme.edgeHi : Theme.edge }
                        }
                        Repeater {
                            model: [["", "All"], ["CONFIRM", "Asks first"], ["SAFE", "On its own"], ["BLOCKED", "Never"]]
                            Button {
                                id: fb
                                required property var modelData
                                checkable: true
                                checked: permList.klass === modelData[0]
                                onClicked: permList.klass = modelData[0]
                                text: modelData[1]
                                contentItem: Text { text: fb.text; font.family: Theme.ui; font.pixelSize: Theme.small + 1; color: fb.checked ? Theme.abyss : Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                background: Rectangle { implicitWidth: 92; implicitHeight: 30; radius: 15; color: fb.checked ? Theme.cyan : "transparent"; border.width: 1; border.color: fb.checked ? Theme.cyan : Theme.edgeHi }
                            }
                        }
                    }
                    ListView {
                        id: permList
                        property string klass: ""
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 2
                        ScrollBar.vertical: ScrollBar {}
                        model: hub.permissions.filter(function (p) {
                            var q = permSearch.text.toLowerCase()
                            return (klass === "" || p["class"] === klass) && (q === "" || p.tool.indexOf(q) >= 0 || p.about.toLowerCase().indexOf(q) >= 0)
                        })
                        delegate: Item {
                            required property var modelData
                            width: ListView.view.width
                            height: 46
                            Text { x: 4; y: 6; text: modelData.tool.replace(/_/g, " "); font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: Theme.frost }
                            Text { x: 4; y: 26; width: parent.width - 140; elide: Text.ElideRight; text: modelData.about; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                            Rectangle {
                                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                                width: 108; height: 24; radius: 12
                                readonly property string k: modelData["class"]
                                color: k === "SAFE" ? Qt.rgba(79 / 255, 216 / 255, 1, 0.12) : k === "CONFIRM" ? Qt.rgba(1, 199 / 255, 100 / 255, 0.14) : Qt.rgba(1, 107 / 255, 94 / 255, 0.14)
                                Text {
                                    anchors.centerIn: parent
                                    text: parent.k === "SAFE" ? "On its own" : parent.k === "CONFIRM" ? "Asks first" : "Never"
                                    font.family: Theme.ui; font.pixelSize: Theme.small
                                    color: parent.k === "SAFE" ? Theme.cyan : parent.k === "CONFIRM" ? Theme.amber : Theme.ember
                                }
                            }
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.edge }
                        }
                    }
                }
            }
        }
    }
}

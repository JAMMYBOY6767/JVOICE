// Jarvis's one window: a visor around the orb. Everything on it is a real reading or a real control.
// Spec: docs/superpowers/specs/2026-12-23-one-app-hud-design.md. Laid out for 1366 x 768 and scaled from there.
import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic

Window {
    id: win
    objectName: "main"
    width: 1280
    height: 700
    minimumWidth: 1000
    minimumHeight: 600
    visible: false
    color: Theme.abyss
    title: "Jarvis"

    readonly property real u: Math.max(0.74, Math.min(2, Math.min(width / 1366, height / 700)))
    Binding { target: Theme; property: "u"; value: win.u }
    Binding { target: Theme; property: "accent"; value: look.accent }
    Binding { target: Theme; property: "frame"; value: look.frame }
    Binding { target: Theme; property: "black"; value: look.backdrop === "black" }

    readonly property string st: hub.state
    readonly property bool busy: ["listening", "followup", "thinking", "speaking", "confirming", "countdown"].indexOf(st) >= 0
    readonly property bool awake: visible && visibility !== Window.Minimized && (active || busy || st === "starting")
    property int page: -1   // -1: the orb. Otherwise one of `pages`
    readonly property bool open: page >= 0
    property var now: new Date()
    readonly property var pages: [
        { name: "Activity", glyph: "\uE9D9" }, { name: "Tasks", glyph: "\uE823" }, { name: "Connections", glyph: "\uE71B" },
        { name: "Permissions", glyph: "\uE72E" }, { name: "Settings", glyph: "\uE713" }
    ]
    readonly property real leftCol: Theme.px(70)
    readonly property real rightCol: Theme.px(318)
    readonly property real bodyBottom: height - Theme.px(146)

    function show(i) {
        page = page === i ? -1 : i
        if (page === 4) hub.loadSettings()
        else if (page >= 0) hub.refresh()
    }
    function checkHealth() { settings_.tab = "health"; page = 4; health.run() }
    function focusInput() { input.forceActiveFocus() }

    Connections {   // a question that needs your yes is never behind a page
        target: hub
        function onChanged() { if (hub.confirmText !== "" && win.open) win.page = -1 }
    }
    Timer { interval: 1000; running: win.visible; repeat: true; triggeredOnStart: true; onTriggered: win.now = new Date() }

    onClosing: function (close) { close.accepted = false; ctl.showCompact() }

    Shortcut { sequences: ["Ctrl+L", "/"]; enabled: !win.open; onActivated: win.focusInput() }
    Shortcut { sequence: "Escape"; onActivated: win.busy ? hub.stop() : win.open ? win.page = -1 : win.visibility === Window.FullScreen ? ctl.toggleFullScreen() : undefined }
    Shortcut { sequence: "F11"; onActivated: ctl.toggleFullScreen() }
    Shortcut { sequence: "Ctrl+1"; onActivated: win.page = -1 }
    Shortcut { sequence: "Ctrl+2"; onActivated: win.show(0) }
    Shortcut { sequence: "Ctrl+3"; onActivated: win.show(1) }
    Shortcut { sequence: "Ctrl+4"; onActivated: win.show(2) }
    Shortcut { sequence: "Ctrl+5"; onActivated: win.show(3) }
    Shortcut { sequence: "Ctrl+,"; onActivated: win.show(4) }

    HudFrame { id: frame; anchors.fill: parent; orbX: win.width * 0.5; orbY: Theme.px(272) }

    // ---------- the top edge: time and date ----------
    Text {
        x: win.width * 0.33 - width / 2; y: Theme.px(7)
        text: Qt.formatTime(win.now, "HH:mm")
        font.family: Theme.num; font.pixelSize: Theme.type(22); color: Theme.frost
    }
    Text {
        x: win.width * 0.67 - width / 2; y: Theme.px(12)
        text: Qt.formatDate(win.now, "dddd d MMMM")
        font.family: Theme.num; font.pixelSize: Theme.type(16); color: Theme.frost
    }

    // ---------- the two voices ----------
    LevelRuler {
        x: Theme.px(24); y: Theme.px(96); height: win.bodyBottom - y + Theme.px(20)
        label: "You"; level: st === "listening" || st === "followup" ? Theme.meter(hub.micLevel) : 0
        readonly property string st: win.st
    }
    LevelRuler {
        x: win.width - width - Theme.px(24); y: Theme.px(96); height: win.bodyBottom - y + Theme.px(20)
        label: "Jarvis"; mirrored: true; level: win.st === "speaking" ? Theme.meter(hub.outLevel) : 0
    }

    // ---------- left: the weather, and what Jarvis can open ----------
    WeatherBlock {
        x: win.leftCol; y: Theme.px(86)
        width: Theme.px(230)
        onSetTown: { settings_.tab = "general"; win.page = 4; hub.loadSettings() }
    }
    Launcher {
        id: launcher
        x: win.leftCol - Theme.px(8)
        y: win.bodyBottom - height + Theme.px(34)
    }

    // ---------- the orb ----------
    HudOrb {
        id: orb
        size: win.open ? Theme.px(92) : Theme.px(372)
        x: (win.open ? win.width / 2 : frame.orbX) - size / 2
        y: win.open ? Theme.px(4) : frame.orbY - size / 2
        Behavior on size { enabled: !hub.reducedMotion; NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
        Behavior on x { enabled: !hub.reducedMotion && orb.settled; NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: !hub.reducedMotion && orb.settled; NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
        property bool settled: false
        Timer { running: true; interval: 500; onTriggered: orb.settled = true }
        mode: hub.state; mic: hub.micLevel; out: hub.outLevel
        reduced: hub.reducedMotion; awake: win.awake
        now: win.now; tasks: hub.tasks
        onClicked: win.busy ? hub.stop() : win.open ? win.page = -1 : win.focusInput()
    }

    // what he's doing, and the line he heard or is saying
    Column {
        visible: !win.open
        width: Theme.px(560)
        x: frame.orbX - width / 2
        y: frame.orbY + Theme.px(192)
        spacing: Theme.px(3)
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: hub.micLost && win.st !== "error" ? "No microphone" : Theme.word(win.st)
            font.family: Theme.display; font.pixelSize: Theme.type(22)
            color: hub.micLost || win.st === "muted" || win.st === "error" || win.st === "offline" ? Theme.ember : hub.confirmText !== "" ? Theme.amber : win.busy ? Theme.cyan : Theme.frost
        }
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
            text: !hub.linked ? hub.problem
                : hub.confirmText !== "" ? hub.confirmText
                : hub.micLost ? "It's unplugged. Trying again every 2 seconds. You can still type."
                : win.st === "listening" && hub.heard === "" ? "Go ahead"
                : win.st === "speaking" && hub.reply !== "" ? hub.reply
                : win.busy && hub.heard !== "" ? "“" + hub.heard + "”"
                : hub.tutorial !== "" ? "Watching your screen: " + hub.tutorial
                : hub.brainDown && !win.busy ? "NVIDIA, which does his thinking, isn't answering. Simple commands still work."
                : win.st === "muted" ? "He can't hear you. You can still type."
                : hub.hint
            font.family: Theme.ui; font.pixelSize: Theme.type(14)
            color: win.busy || !hub.linked ? Theme.frost : Theme.haze
        }
        PillButton {   // his brain's away, or he's crashed
            visible: hub.confirmText === "" && !win.busy && (hub.brainDown || win.st === "error")
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Check what's wrong"
            onClicked: win.checkHealth()
        }
        Row {   // yes or cancel, when he asks
            visible: hub.confirmText !== ""
            anchors.horizontalCenter: parent.horizontalCenter
            topPadding: Theme.px(4)
            spacing: 12
            PillButton { text: "Yes, go ahead"; tone: Theme.amber; solid: true; onClicked: hub.answer(true) }
            PillButton { text: "Cancel"; tone: Theme.amber; onClicked: hub.answer(false) }
        }
    }

    // ---------- right: what was said, and what's playing ----------
    ColumnLayout {
        visible: !win.open
        x: win.width - width - Theme.px(62); y: Theme.px(86)
        width: win.rightCol
        height: win.bodyBottom - y - Theme.px(8)
        spacing: 10
        Glass {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Transcript {
                id: log
                anchors { fill: parent; leftMargin: 14; rightMargin: 6; topMargin: 14; bottomMargin: 14 }
                model: hub.chatModel
                reduced: hub.reducedMotion
            }
            Text {
                visible: log.count === 0
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 18 }
                wrapMode: Text.Wrap
                text: "What you and Jarvis say appears here. Try “what can you do?”"
                font.family: Theme.ui; font.pixelSize: Theme.small + 1; color: Theme.haze
            }
        }
        NowPlaying { Layout.fillWidth: true }
    }

    // ---------- a page, in place of the orb and the log ----------
    Item {
        id: sheet
        visible: win.open
        x: win.leftCol + Theme.px(270); y: Theme.px(104)
        width: win.width - x - Theme.px(62)
        height: win.bodyBottom - y - Theme.px(8)
        StackLayout {
            anchors.fill: parent
            currentIndex: Math.max(0, win.page)
            ActivityPage {}
            TasksPage {}
            ConnectionsPage {}
            PermissionsPage {}
            SettingsPage { id: settings_ }
        }
        AbstractButton {
            id: closePage
            anchors { right: parent.right; top: parent.top; margins: 10 }
            width: 36; height: 36
            focusPolicy: Qt.StrongFocus
            Accessible.name: "Close this page"
            onClicked: win.page = -1
            background: Rectangle { radius: 4; color: closePage.hovered ? Theme.glassHi : "transparent"; border.width: closePage.visualFocus ? 2 : 0; border.color: Theme.cyan }
            contentItem: Text { text: "\uE711"; font.family: Theme.icons; font.pixelSize: 14; color: Theme.frost; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        }
    }

    // ---------- lower right: the pages ----------
    Row {
        id: pageRow
        anchors { right: parent.right; rightMargin: Theme.px(62); bottom: parent.bottom; bottomMargin: Theme.px(74) }
        spacing: Theme.px(8)
        Repeater {
            model: win.pages
            HudButton {
                required property var modelData
                required property int index
                text: modelData.name; glyph: modelData.glyph
                current: win.page === index
                tally: index === 1 ? hub.tasks.length : 0
                onClicked: win.show(index)
            }
        }
        HudButton { text: "Compact orb"; glyph: "\uE73F"; onClicked: ctl.showCompact() }
    }

    // ---------- the console: type to him, and how this PC is doing ----------
    Item {
        id: console_
        width: win.width * 0.40
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Theme.px(8)
        height: Theme.px(100)

        Rectangle {
            id: box
            width: parent.width; height: Theme.px(42)
            color: Theme.lo(Qt.rgba(2 / 255, 8 / 255, 24 / 255, 0.85))
            border.width: input.activeFocus ? 1.5 : 1
            border.color: input.activeFocus ? Theme.cyan : Theme.line
            TextField {
                id: input
                anchors { left: parent.left; right: act.left; verticalCenter: parent.verticalCenter; leftMargin: 6; rightMargin: 6 }
                enabled: hub.linked
                placeholderText: hub.linked ? "Ask or tell Jarvis something" : win.st === "starting" ? "Ready in a moment" : "Not connected"
                font.family: Theme.ui; font.pixelSize: Theme.type(15)
                color: Theme.frost; placeholderTextColor: Theme.haze
                selectionColor: Theme.line; selectedTextColor: Theme.frost
                selectByMouse: true; maximumLength: 500
                background: Item {}
                Accessible.name: "Message to Jarvis"
                onAccepted: if (hub.submit(text)) { text = ""; log.pinned = true }
            }
            PillButton {
                id: act
                anchors { right: parent.right; rightMargin: 5; verticalCenter: parent.verticalCenter }
                height: parent.height - 10
                readonly property bool stopping: win.busy && input.text.trim() === ""
                text: stopping ? "Stop" : "Send"
                tone: stopping ? Theme.ember : Theme.cyan
                solid: !stopping
                enabled: hub.linked && (stopping || input.text.trim() !== "")
                onClicked: stopping ? hub.stop() : input.accepted()
            }
        }
        Row {
            id: gauges
            readonly property var v: vitals.now
            readonly property int n: v.battery >= 0 ? 4 : 3
            anchors { left: parent.left; right: parent.right; top: box.bottom; topMargin: Theme.px(12) }
            spacing: Theme.px(22)
            readonly property real each: (width - spacing * (n - 1)) / n
            visible: v.cpu !== undefined
            Gauge { width: gauges.each; label: "Processor"; value: Math.round(gauges.v.cpu || 0) + "%"; part: (gauges.v.cpu || 0) / 100; warn: gauges.v.cpu >= 90 }
            Gauge { width: gauges.each; label: "Memory"; value: Math.round(gauges.v.memory || 0) + "%"; part: (gauges.v.memory || 0) / 100; warn: gauges.v.memory >= 90 }
            Gauge { width: gauges.each; label: "Disk"; value: (gauges.v.free_gb || 0) + " GB free"; part: (gauges.v.disk || 0) / 100; warn: gauges.v.disk >= 90 }
            Gauge { width: gauges.each; visible: gauges.n === 4; label: gauges.v.charging ? "Charging" : "Battery"; value: gauges.v.battery + "%"; part: gauges.v.battery / 100; warn: gauges.v.battery <= 20 && !gauges.v.charging }
        }
    }

    // what couldn't be changed, and why
    Glass {
        visible: hub.notice !== ""
        anchors { horizontalCenter: parent.horizontalCenter; bottom: console_.top; bottomMargin: 24 }
        width: Math.min(noticeText.implicitWidth + 72, win.width - 80)
        height: noticeText.implicitHeight + 28
        edge: Theme.amber; fill: Theme.deep; cut: 10
        Text {
            id: noticeText
            anchors { left: parent.left; right: closeNotice.left; verticalCenter: parent.verticalCenter; leftMargin: 18; rightMargin: 8 }
            text: hub.notice; wrapMode: Text.Wrap
            font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost
        }
        AbstractButton {
            id: closeNotice
            anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
            width: 32; height: 32
            Accessible.name: "Dismiss"
            onClicked: hub.clearNotice()
            contentItem: Text { text: "\uE711"; font.family: Theme.icons; font.pixelSize: 12; color: Theme.haze; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        }
        Timer { running: hub.notice !== ""; interval: 8000; onTriggered: hub.clearNotice() }
    }
}

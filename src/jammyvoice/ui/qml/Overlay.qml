// The overlay: a dial that unfolds into a panel. The dial never moves; the panel grows
// up and to the left from it. Tokens: docs/ui-direction.md.
import QtQuick
import QtQuick.Window

Window {
    id: win

    // ---------- tokens ----------
    readonly property color night: Qt.rgba(14 / 255, 22 / 255, 38 / 255, 0.94)
    readonly property color rule: "#26344D"
    readonly property color brass: "#E8B65A"
    readonly property color paper: "#F1EEE6"
    readonly property color mist: "#8D9BB0"
    readonly property color signal: "#F0544F"
    readonly property string numFace: "Bahnschrift"
    readonly property string textFace: "Segoe UI Variable Text"

    readonly property int dial: 104
    readonly property int wide: 380
    readonly property int pad: 16

    // ---------- state ----------
    readonly property string st: bridge.state
    readonly property bool reduced: bridge.reducedMotion
    readonly property bool busy: ["listening", "followup", "thinking", "speaking", "confirming", "countdown"].indexOf(st) >= 0
    readonly property int dur: reduced ? 0 : 180
    property bool expanded: true
    property bool big: true          // window size lags the panel when collapsing

    readonly property var words: ({
        "starting": "Warming up", "idle": "Standing by", "listening": "Listening",
        "followup": "Still listening", "thinking": "Thinking", "speaking": "Speaking",
        "confirming": "Confirm?", "countdown": "Counting down", "muted": "Muted", "error": "Can't start"
    })
    readonly property string subline: {
        if (bridge.notice) return bridge.notice
        if (bridge.tutorial && (st === "idle" || st === "followup")) return "Watching your screen: " + bridge.tutorial
        if (st === "starting") return "Loading voice models"
        if (st === "muted") return "Microphone off. Unmute from the tray."
        if (st === "listening" && !bridge.heard) return "Go ahead"
        if (st === "followup" && !bridge.heard) return "Say more, or stay quiet"
        if (st === "confirming") return "Say yes, or cancel"
        if (st === "countdown") return "Say cancel to stop it"
        if (bridge.heard) return "“" + bridge.heard + "”"
        return bridge.hint
    }
    readonly property bool hasBody: bridge.reply !== "" || bridge.details !== "" || bridge.actions.length > 0

    // ---------- window ----------
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    title: "JammyVoice"
    visible: true

    readonly property real targetH: Math.max(dial, (hasBody ? body.implicitHeight + 1 : 0) + dial)
    width: big ? wide : dial
    height: big ? targetH : dial

    // bottom-right corner stays put; set from Python on start, updated by dragging
    property real rightEdge: 0
    property real bottomEdge: 0
    property bool placing: false
    function place() {
        placing = true
        x = rightEdge - width
        y = bottomEdge - height
        placing = false
    }
    onWidthChanged: place()
    onHeightChanged: place()
    onXChanged: if (!placing) rightEdge = x + width
    onYChanged: if (!placing) bottomEdge = y + height

    onExpandedChanged: {
        if (expanded) big = true
        else shrink.restart()
    }
    Timer { id: shrink; interval: win.dur + 30; onTriggered: if (!win.expanded) win.big = false }

    onStChanged: {
        if (busy || st === "starting" || st === "error") { expanded = true; idleCollapse.stop() }
        else if (st === "idle") idleCollapse.restart()
    }
    Connections {   // tutorial mode: the sign stays up the whole time it watches
        target: bridge
        function onTutorialChanged() {
            if (bridge.tutorial) { win.expanded = true; idleCollapse.stop() }
            else if (win.st === "idle") idleCollapse.restart()
        }
    }
    Timer {
        id: idleCollapse
        // long answers stay up long enough to read (about 4 words a second), up to 40 s
        interval: Math.min(40000, 6000 + bridge.reply.split(" ").length * 250)
        onTriggered: if (!hover.hovered && win.st === "idle" && !bridge.notice && !bridge.tutorial && !typeBox.visible) win.expanded = false
    }

    // ---------- the text box: its own window, because the overlay never takes focus ----------
    Window {
        id: typeBox
        objectName: "typeBox"
        flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        color: "transparent"
        title: "Type to Jarvis"
        width: win.wide
        height: 56
        visible: false
        x: win.rightEdge - width
        y: win.y - height - 8

        onVisibleChanged: if (visible) { field.text = ""; field.forceActiveFocus() }
        onActiveChanged: if (!active && visible) bridge.closeTyping(false)   // clicked away: put it away, leave focus be

        Rectangle {
            anchors.fill: parent
            radius: 14
            color: win.night
            border.width: 1
            border.color: field.activeFocus ? win.brass : win.rule
            antialiasing: true

            TextInput {
                id: field
                objectName: "typeField"
                anchors.left: parent.left
                anchors.right: sendHint.left
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: win.pad + 2
                anchors.rightMargin: 12
                color: win.paper
                selectionColor: Qt.rgba(232 / 255, 182 / 255, 90 / 255, 0.35)
                selectedTextColor: win.paper
                font.family: win.textFace
                font.pixelSize: 16
                clip: true
                maximumLength: 500
                cursorDelegate: Rectangle {
                    width: 2
                    color: win.brass
                    visible: field.cursorVisible
                }
                Accessible.role: Accessible.EditableText
                Accessible.name: "Type to Jarvis"

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: field.text === ""
                    text: "Type to Jarvis"
                    color: win.mist
                    font: field.font
                }
                Keys.onReturnPressed: send()
                Keys.onEnterPressed: send()
                Keys.onEscapePressed: bridge.closeTyping(true)
                function send() {
                    if (field.text.trim() === "") return
                    bridge.submitText(field.text)
                }
            }
            Text {
                id: sendHint
                anchors.right: parent.right
                anchors.rightMargin: win.pad
                anchors.verticalCenter: parent.verticalCenter
                text: field.text === "" ? "Esc" : "Enter"
                color: field.text === "" ? win.mist : win.brass
                font.family: win.numFace
                font.pixelSize: 13
                font.weight: Font.DemiBold
            }
        }
    }
    function toggle() { expanded = !expanded; if (expanded && st === "idle") idleCollapse.restart() }

    // ---------- a pill button ----------
    component Pill: Rectangle {
        id: pill
        property string label
        property string hint: ""
        property color tone
        signal pressed()
        width: pillRow.implicitWidth + 22
        height: 28
        radius: 10
        color: pillArea.containsMouse ? Qt.rgba(tone.r, tone.g, tone.b, 0.16) : "transparent"
        border.width: 1
        border.color: tone
        Accessible.role: Accessible.Button
        Accessible.name: label
        Row {
            id: pillRow
            anchors.centerIn: parent
            spacing: 8
            Text { id: pillLabel; text: pill.label; color: pill.tone; font.family: win.textFace; font.pixelSize: 13; font.weight: Font.DemiBold }
            Text { visible: pill.hint !== ""; text: pill.hint; color: win.mist; font.family: win.numFace; font.pixelSize: 12; anchors.baseline: pillLabel.baseline }
        }
        MouseArea {
            id: pillArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: pill.pressed()
        }
    }

    // ---------- panel ----------
    Rectangle {
        id: panel
        objectName: "panel"
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: win.expanded ? win.wide : win.dial
        height: win.expanded ? win.targetH : win.dial
        radius: win.expanded ? 18 : win.dial / 2
        Behavior on width { NumberAnimation { duration: win.dur; easing.type: Easing.OutCubic } }
        Behavior on height { NumberAnimation { duration: win.dur; easing.type: Easing.OutCubic } }
        Behavior on radius { NumberAnimation { duration: win.dur; easing.type: Easing.OutCubic } }
        color: win.night
        border.width: 1
        border.color: bridge.notice ? Qt.rgba(240 / 255, 84 / 255, 79 / 255, 0.55) : win.rule
        clip: true
        antialiasing: true

        HoverHandler { id: hover; onHoveredChanged: if (!hovered && win.st === "idle") idleCollapse.restart() }

        MouseArea {   // click the dial to open/close; drag anywhere to move
            anchors.fill: parent
            property point start
            property bool moved: false
            onPressed: (m) => { start = Qt.point(m.x, m.y); moved = false }
            onPositionChanged: (m) => {
                if (!moved && Math.abs(m.x - start.x) + Math.abs(m.y - start.y) > 4) {
                    moved = true
                    win.startSystemMove()
                }
            }
            onClicked: if (!moved) win.toggle()
        }

        // ----- upper body: reply, details, recent actions (reads bottom-up toward the dial)
        Column {
            id: body
            objectName: "body"
            visible: win.hasBody
            anchors.right: parent.right
            anchors.rightMargin: win.pad
            anchors.bottom: divider.top
            width: win.wide - 2 * win.pad
            topPadding: 14
            bottomPadding: 12
            spacing: 10

            Text {
                width: parent.width
                visible: text !== ""
                text: bridge.reply
                color: win.paper
                font.family: win.textFace
                font.pixelSize: 15
                lineHeight: 1.25
                wrapMode: Text.Wrap
                maximumLineCount: 16
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                visible: text !== ""
                text: bridge.details
                color: win.mist
                font.family: win.textFace
                font.pixelSize: 13
                lineHeight: 1.2
                wrapMode: Text.Wrap
                maximumLineCount: 8
                elide: Text.ElideRight
            }
            Rectangle {
                visible: bridge.actions.length > 0 && (bridge.reply !== "" || bridge.details !== "")
                width: parent.width; height: 1; color: win.rule
            }
            Column {
                width: parent.width
                spacing: 6
                visible: bridge.actions.length > 0
                Repeater {
                    model: bridge.actions.slice(0, 4)
                    Row {
                        spacing: 12
                        width: parent.width
                        Text {
                            width: 38
                            text: modelData.time
                            color: win.mist
                            font.family: win.numFace
                            font.pixelSize: 12
                            anchors.baseline: line.baseline
                        }
                        Text {
                            id: line
                            width: parent.width - 50
                            text: modelData.detail
                            color: modelData.ok ? win.paper : win.signal
                            opacity: index === 0 ? 1 : 0.72
                            font.family: win.textFace
                            font.pixelSize: 13
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }
        Rectangle {
            id: divider
            visible: win.hasBody
            anchors.bottom: bottomRow.top
            anchors.right: parent.right
            anchors.rightMargin: win.pad
            width: win.wide - 2 * win.pad
            height: 1
            color: win.rule
        }

        // ----- the dial row
        Item {
            id: bottomRow
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            width: win.wide
            height: win.dial

            Orb {
                id: orb
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.rightMargin: 8
                mode: bridge.notice ? "muted" : win.st
                level: win.st === "speaking" ? bridge.outLevel : bridge.micLevel
                reduced: win.reduced
            }

            Column {
                anchors.right: orb.left
                anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                width: win.wide - orb.width - 8 - 14 - win.pad
                spacing: 3

                Text {
                    width: parent.width
                    text: bridge.notice && win.st !== "error" ? "No microphone" : (bridge.tutorial && win.st === "idle") ? "Tutorial mode" : (win.words[win.st] || win.st)
                    color: bridge.notice || win.st === "muted" || win.st === "error" ? win.signal : win.busy ? win.brass : win.paper
                    font.family: win.numFace
                    font.pixelSize: 22
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: win.subline
                    color: bridge.notice ? win.signal : win.mist
                    font.family: win.textFace
                    font.pixelSize: 14
                    elide: Text.ElideRight
                    maximumLineCount: 2
                    wrapMode: Text.Wrap
                }
                Item { width: 1; height: 5; visible: buttons.visible }
                Row {
                    id: buttons
                    visible: win.busy || win.st === "idle"
                    spacing: 8
                    Pill {   // type instead of talking
                        visible: ["idle", "listening", "followup", "thinking", "speaking"].indexOf(win.st) >= 0
                        label: "Type"
                        hint: win.st === "idle" ? bridge.typeKey : ""
                        tone: win.brass
                        onPressed: bridge.openTyping()
                    }
                    Pill {   // confirming: the overlay's yes
                        visible: win.st === "confirming"
                        label: "Yes"
                        tone: win.brass
                        onPressed: bridge.confirm(true)
                    }
                    Pill {
                        visible: win.st === "confirming"
                        label: "Cancel"
                        tone: win.mist
                        onPressed: bridge.confirm(false)
                    }
                    Pill {   // everything else: stop now (in a countdown, that cancels it)
                        visible: win.busy && win.st !== "confirming"
                        label: win.st === "countdown" ? "Cancel" : "Stop"
                        hint: bridge.stopKey
                        tone: win.signal
                        onPressed: bridge.stop()
                    }
                }
            }
        }
    }
}

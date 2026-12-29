// The compact orb: Jarvis in a corner, on top of everything. Click it for the full window; drag to move.
// A card opens beside it only when there's something to show: a question that needs your yes, what he
// heard and is saying, a problem, or the song that's playing. The orb itself never moves.
import QtQuick
import QtQuick.Window

Window {
    id: cw
    objectName: "compact"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    title: "Jarvis"
    visible: false

    readonly property string st: hub.state
    readonly property bool busy: ["listening", "followup", "thinking", "speaking", "confirming", "countdown"].indexOf(st) >= 0
    readonly property var np: hub.nowPlaying
    readonly property bool asking: hub.confirmText !== ""
    readonly property bool trouble: !hub.linked || hub.micLost || st === "muted"
    readonly property bool talking: busy || linger.running || hub.tutorial !== ""
    readonly property bool music: np.title !== undefined && np.title !== ""
    readonly property bool card: asking || talking || trouble || music
    readonly property int dial: 104

    width: card ? 400 : dial
    height: Math.max(dial, card ? body.implicitHeight + 28 : 0)

    // the bottom-right corner stays put; set from Python the first time, then wherever you drag it
    property real rightEdge: 0
    property real bottomEdge: 0
    property bool placing: false
    function place() { placing = true; x = rightEdge - width; y = bottomEdge - height; placing = false }
    onWidthChanged: place()
    onHeightChanged: place()
    onRightEdgeChanged: if (!placing) place()
    onBottomEdgeChanged: if (!placing) place()
    onXChanged: if (!placing) { placing = true; rightEdge = x + width; placing = false }
    onYChanged: if (!placing) { placing = true; bottomEdge = y + height; placing = false }

    // an answer stays up long enough to read: about four words a second, up to 40 s
    onBusyChanged: if (busy) linger.stop(); else if (hub.reply !== "") { linger.interval = Math.min(40000, 5000 + hub.reply.split(" ").length * 250); linger.restart() }
    Timer { id: linger }

    Glass {
        visible: cw.card
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; rightMargin: cw.dial / 2 }
        height: parent.height
        fill: Theme.lo(Qt.rgba(2 / 255, 8 / 255, 24 / 255, 0.94))
        edge: cw.asking ? Theme.amber : cw.trouble ? Theme.ember : Theme.line
        cut: 12
        MouseArea { anchors.fill: parent; onClicked: ctl.showMain() }
        Column {
            id: body
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 18; rightMargin: cw.dial / 2 + 10 }
            spacing: 6
            Text {
                visible: cw.asking || cw.talking || cw.trouble
                text: hub.micLost ? "No microphone" : cw.st === "idle" ? "Jarvis" : Theme.word(cw.st)
                font.family: Theme.display; font.pixelSize: Theme.lead
                color: cw.asking ? Theme.amber : cw.trouble ? Theme.ember : Theme.cyan
            }
            Text {
                readonly property string line: !hub.linked ? hub.problem : cw.asking ? hub.confirmText
                    : cw.st === "listening" && hub.heard === "" ? "Go ahead"
                    : (cw.st === "speaking" || linger.running) && hub.reply !== "" ? hub.reply
                    : cw.busy && hub.heard !== "" ? "“" + hub.heard + "”"
                    : hub.tutorial !== "" ? "Watching your screen: " + hub.tutorial
                    : hub.micLost ? "It's unplugged. Trying again every 2 seconds."
                    : cw.st === "muted" ? "Turn it on from the tray, or open Jarvis." : ""
                visible: line !== ""
                width: parent.width
                text: line
                wrapMode: Text.Wrap; maximumLineCount: 12; elide: Text.ElideRight
                font.family: Theme.ui; font.pixelSize: Theme.body; lineHeight: 1.15; color: Theme.frost
            }
            Row {
                visible: cw.asking || cw.busy
                spacing: 8
                PillButton { visible: cw.asking; implicitHeight: 30; text: "Yes"; tone: Theme.amber; solid: true; onClicked: hub.answer(true) }
                PillButton { visible: cw.asking; implicitHeight: 30; text: "Cancel"; tone: Theme.amber; onClicked: hub.answer(false) }
                PillButton { visible: cw.busy && !cw.asking; implicitHeight: 30; text: "Stop"; tone: Theme.ember; onClicked: hub.stop() }
            }
            Row {
                visible: cw.music && !cw.asking && !cw.talking && !cw.trouble
                spacing: 12
                HudButton { width: 38; height: 38; glyph: cw.np.playing ? "\uE769" : "\uE768"; Accessible.name: cw.np.playing ? "Pause" : "Play"; onClicked: hub.media("play_pause") }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    width: body.width - 50
                    Text { width: parent.width; elide: Text.ElideRight; text: cw.np.title || ""; font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: Theme.frost }
                    Text { width: parent.width; elide: Text.ElideRight; text: cw.np.artist || ""; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
                }
            }
        }
    }

    Item {
        anchors { right: parent.right; bottom: parent.bottom }
        width: cw.dial; height: cw.dial
        Rectangle { anchors.centerIn: parent; width: 100; height: 100; radius: 50; antialiasing: true; color: Theme.lo(Qt.rgba(2 / 255, 8 / 255, 24 / 255, 0.94)); border.width: 1; border.color: Theme.line }
        HudOrb { anchors.centerIn: parent; size: 92; mode: hub.state; mic: hub.micLevel; out: hub.outLevel; reduced: hub.reducedMotion; awake: cw.visible && cw.busy }
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            property point pressAt
            property bool moved: false
            cursorShape: Qt.PointingHandCursor
            Accessible.role: Accessible.Button
            Accessible.name: "Open Jarvis"
            onPressed: function (m) { pressAt = Qt.point(m.x, m.y); moved = false }
            onPositionChanged: function (m) {
                if (!moved && (Math.abs(m.x - pressAt.x) > 4 || Math.abs(m.y - pressAt.y) > 4)) { moved = true; cw.startSystemMove() }
            }
            onClicked: function (m) {
                if (moved) return
                if (m.button === Qt.RightButton) { if (cw.busy) hub.stop(); else ctl.openTyping() }
                else ctl.showMain()
            }
        }
    }
}

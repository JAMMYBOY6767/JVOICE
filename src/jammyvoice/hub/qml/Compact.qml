// The compact orb: Jarvis in a corner, on top of everything. Click to open the app; drag to move.
// While Spotify plays, a slim card sits to the orb's left with the song and play/pause;
// the window grows leftwards so the orb stays where you put it.
import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic

Window {
    id: cw
    objectName: "compact"
    readonly property var np: hub.nowPlaying
    readonly property bool music: np.title !== undefined && np.title !== ""
    readonly property int extra: music ? 232 : 0
    property int shownExtra: 0
    width: 104 + extra
    height: 104
    visible: false
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    title: "Jarvis"
    onExtraChanged: { x -= extra - shownExtra; shownExtra = extra }

    // ---------- the song ----------
    Rectangle {
        visible: cw.music
        x: 8
        anchors.verticalCenter: parent.verticalCenter
        width: cw.extra + 40   // tucks under the orb's ring
        height: 60
        radius: 30
        color: Qt.rgba(6 / 255, 10 / 255, 18 / 255, 0.88)
        border.width: 1
        border.color: Qt.rgba(120 / 255, 200 / 255, 255 / 255, 0.25)

        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: ctl.toggleCompact() }

        AbstractButton {
            id: pp
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 36; height: 36
            Accessible.name: cw.np.playing ? "Pause" : "Play"
            onClicked: hub.media("play_pause")
            background: Rectangle { radius: 18; color: pp.down ? Theme.azure : Theme.cyan }
            contentItem: Text {
                text: cw.np.playing ? "" : ""
                font.family: "Segoe Fluent Icons"
                font.pixelSize: 13
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                color: Theme.abyss
            }
        }
        Column {
            anchors.left: pp.right
            anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            width: cw.extra - 70
            spacing: 1
            Text {
                width: parent.width
                text: cw.np.title || ""
                elide: Text.ElideRight
                font.family: Theme.ui; font.pixelSize: Theme.small + 1; font.weight: Font.DemiBold; color: Theme.frost
            }
            Text {
                width: parent.width
                text: cw.np.artist || ""
                elide: Text.ElideRight
                font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze
            }
        }
    }

    // ---------- the orb ----------
    Item {
        id: orbBox
        anchors.right: parent.right
        width: 104; height: 104
        Rectangle {
            anchors.centerIn: parent
            width: 96; height: 96; radius: 48
            color: Qt.rgba(6 / 255, 10 / 255, 18 / 255, 0.82)
            border.width: 1
            border.color: Qt.rgba(120 / 255, 200 / 255, 255 / 255, 0.25)
        }
        JarvisOrb {
            anchors.centerIn: parent
            size: 90
            mode: hub.state
            mic: hub.micLevel
            out: hub.outLevel
            reduced: hub.reducedMotion
        }
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            property point pressAt
            property bool moved: false
            cursorShape: Qt.PointingHandCursor
            onPressed: function (m) { pressAt = Qt.point(m.x, m.y); moved = false }
            onPositionChanged: function (m) {
                if (!moved && (Math.abs(m.x - pressAt.x) > 4 || Math.abs(m.y - pressAt.y) > 4)) {
                    moved = true
                    cw.startSystemMove()
                }
            }
            onClicked: function (m) {
                if (moved) return
                if (m.button === Qt.RightButton && hub.state !== "idle") hub.stop()
                else ctl.toggleCompact()
            }
        }
    }
}

// The compact orb: Jarvis in a corner, on top of everything. Click to open the app; drag to move.
import QtQuick
import QtQuick.Window

Window {
    id: cw
    objectName: "compact"
    width: 104
    height: 104
    visible: false
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    title: "Jarvis"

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

// A glass panel: translucent fill, a hairline edge, and a faint highlight along the top.
import QtQuick

Rectangle {
    radius: 14
    color: Theme.glass
    border.width: 1
    border.color: Theme.edge
    Rectangle {
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
        height: parent.radius * 2
        radius: parent.radius
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.05) }
            GradientStop { position: 1; color: "transparent" }
        }
    }
}

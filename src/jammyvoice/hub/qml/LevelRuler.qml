// A tall scale at the edge of the screen. The left one is your voice reaching the microphone, the right
// one is Jarvis's own, so you can see at a glance whether he can hear you.
import QtQuick

Item {
    id: ruler
    property string label
    property real level: 0
    property bool mirrored: false
    property color tone: Theme.cyan
    readonly property int n: 40
    width: Theme.px(22)
    Behavior on level { NumberAnimation { duration: 90 } }
    Accessible.role: Accessible.StaticText
    Accessible.name: label

    component Ticks: Repeater {
        property color ink
        model: ruler.n + 1
        Rectangle {
            required property int index
            readonly property bool major: index % 5 === 0
            width: ruler.width * (major ? 0.75 : 0.4)
            height: major ? 2 : 1
            x: ruler.mirrored ? ruler.width - width : 0
            y: scale_.height * index / ruler.n
            color: ink
        }
    }
    Item {
        id: scale_
        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: name.top; bottomMargin: Theme.px(12) }
        Rectangle { width: 1; height: parent.height; x: ruler.mirrored ? parent.width : -1; color: Theme.line }
        Ticks { ink: Theme.faint }
        Item {   // the lit part, revealed from the bottom
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: -2 }
            height: (parent.height + 2) * ruler.level
            clip: true
            Item {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: 2 }
                height: scale_.height
                Ticks { ink: ruler.tone }
            }
        }
    }
    Text {
        id: name
        anchors { bottom: parent.bottom; left: ruler.mirrored ? undefined : parent.left; right: ruler.mirrored ? parent.right : undefined }
        text: ruler.label
        font.family: Theme.num; font.pixelSize: Theme.type(12); color: Theme.haze
    }
}

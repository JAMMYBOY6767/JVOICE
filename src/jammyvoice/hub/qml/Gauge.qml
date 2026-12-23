// One reading on the console: what it is, how much, and a bar. Turns amber when it's worth a look.
import QtQuick

Item {
    id: g
    property string label
    property string value
    property real part: 0
    property bool warn: false
    implicitHeight: Theme.px(34)
    Accessible.role: Accessible.StaticText
    Accessible.name: label + " " + value
    Text { id: l; text: g.label; font.family: Theme.ui; font.pixelSize: Theme.type(12); color: Theme.haze }
    Text { anchors { right: parent.right; baseline: l.baseline }
        text: g.value; font.family: Theme.num; font.pixelSize: Theme.type(14); color: g.warn ? Theme.amber : Theme.frost }
    Rectangle {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: Theme.px(7) }
        height: Theme.px(4); color: Theme.faint
        Rectangle { height: parent.height; width: parent.width * Math.max(0, Math.min(1, g.part)); color: g.warn ? Theme.amber : Theme.azure }
    }
}

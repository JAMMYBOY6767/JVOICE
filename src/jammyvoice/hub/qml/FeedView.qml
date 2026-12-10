// The activity feed: what Jarvis did, newest first, with a coloured mark for how it went.
import QtQuick
import QtQuick.Controls.Basic

ListView {
    id: feed
    clip: true
    spacing: 2
    // newest at the bottom, like the conversation; follows new lines unless you've scrolled up
    property bool pinned: true
    onMovementEnded: pinned = atYEnd
    onCountChanged: if (pinned) Qt.callLater(positionViewAtEnd)
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    delegate: Item {
        required property string kind
        required property string title
        required property string detail
        required property bool ok
        required property string time
        width: ListView.view.width
        height: line.implicitHeight + 16

        Rectangle {
            id: mark
            x: 4; y: 12
            width: 7; height: 7; radius: 3.5
            color: !ok ? Theme.ember : kind === "confirm" ? Theme.amber : kind === "turn" ? Theme.azure : Theme.cyan
        }
        Column {
            id: line
            x: 22; y: 7
            width: parent.width - 22 - 46
            spacing: 2
            Text {
                width: parent.width
                text: title
                elide: Text.ElideRight
                font.family: Theme.ui
                font.pixelSize: Theme.body - 1
                font.weight: Font.DemiBold
                color: Theme.frost
            }
            Text {
                width: parent.width
                text: detail
                visible: detail !== ""
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                font.family: Theme.ui
                font.pixelSize: Theme.small
                color: Theme.haze
            }
        }
        Text {
            anchors { right: parent.right; rightMargin: 6; top: parent.top; topMargin: 8 }
            text: time
            font.family: Theme.num
            font.pixelSize: 11
            color: Theme.haze
        }
    }
}

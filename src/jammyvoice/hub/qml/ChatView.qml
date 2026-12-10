// The conversation. Your lines on the right, Jarvis's on the left, filling in as each sentence is
// spoken; tools Jarvis used sit under its line as small chips. Notes (codes, lists) are full width.
import QtQuick
import QtQuick.Controls.Basic

ListView {
    id: list
    property bool reduced: false
    clip: true
    spacing: 14
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    // keep to the newest line unless you've scrolled up to read
    property bool pinned: true
    onMovementEnded: pinned = atYEnd
    onCountChanged: if (pinned) Qt.callLater(positionViewAtEnd)
    onContentHeightChanged: if (pinned) Qt.callLater(positionViewAtEnd)

    delegate: Item {
        id: row
        required property string who
        required property string text
        required property string time
        required property var chips
        required property bool live
        width: ListView.view.width
        height: bubble.height

        readonly property bool mine: who === "you"
        readonly property bool note: who === "note"

        Rectangle {
            id: bubble
            readonly property real maxW: row.note ? row.width : Math.min(row.width * 0.78, 620)
            width: row.note ? row.width : Math.min(maxW, Math.max(body.implicitWidth, chipRow.implicitWidth, 60) + 32)
            height: col.implicitHeight + 22
            x: row.mine ? row.width - width : 0
            radius: 14
            color: row.mine ? Qt.rgba(46 / 255, 123 / 255, 1, 0.16)
                 : row.note ? Qt.rgba(1, 1, 1, 0.03) : Theme.glass
            border.width: 1
            border.color: row.mine ? Qt.rgba(46 / 255, 123 / 255, 1, 0.35) : Theme.edge

            Column {
                id: col
                x: 16; y: 11
                width: bubble.width - 32
                spacing: 8
                Text {
                    id: body
                    width: Math.min(implicitWidth, parent.width)
                    text: row.text !== "" ? row.text : "…"
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    font.family: Theme.ui
                    font.pixelSize: row.note ? Theme.small + 1 : Theme.body + 1
                    lineHeight: 1.25
                    color: row.note ? Theme.haze : Theme.frost
                }
                Flow {
                    id: chipRow
                    visible: (row.chips || []).length > 0
                    width: parent.width
                    spacing: 6
                    Repeater {
                        model: row.chips || []
                        Rectangle {
                            required property var modelData
                            height: 22
                            width: chipText.implicitWidth + 20
                            radius: 11
                            color: modelData.ok ? Qt.rgba(79 / 255, 216 / 255, 1, 0.10) : Qt.rgba(1, 107 / 255, 94 / 255, 0.12)
                            border.width: 1
                            border.color: modelData.ok ? Qt.rgba(79 / 255, 216 / 255, 1, 0.30) : Qt.rgba(1, 107 / 255, 94 / 255, 0.4)
                            Text {
                                id: chipText
                                anchors.centerIn: parent
                                text: modelData.label + (modelData.ok ? "" : " failed")
                                font.family: Theme.ui
                                font.pixelSize: 11
                                color: modelData.ok ? Theme.cyan : Theme.ember
                            }
                        }
                    }
                }
            }
            Text {
                anchors { top: parent.bottom; topMargin: 2; right: row.mine ? parent.right : undefined; left: row.mine ? undefined : parent.left; rightMargin: 4; leftMargin: 4 }
                text: row.time
                visible: !row.note
                font.family: Theme.num
                font.pixelSize: 10
                color: Theme.haze
                opacity: 0.6
            }
            // a soft pulse while Jarvis is still talking this line
            Rectangle {
                visible: row.live && !row.mine && !row.note
                width: 6; height: 6; radius: 3
                color: Theme.cyan
                anchors { right: parent.right; top: parent.top; margins: 9 }
                SequentialAnimation on opacity {
                    running: parent.visible && !list.reduced
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.2; duration: 600 }
                    NumberAnimation { to: 1; duration: 600 }
                }
            }
        }
    }
}

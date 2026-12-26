// What was said, as a log rather than a chat: your line dimmer, Jarvis's answer under it with what he used.
import QtQuick
import QtQuick.Controls.Basic

ListView {
    id: list
    property bool reduced: false
    clip: true
    spacing: 12
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    // keep to the newest line unless you've scrolled up to read
    property bool pinned: true
    onMovementEnded: pinned = atYEnd
    onCountChanged: if (pinned) Qt.callLater(positionViewAtEnd)
    onContentHeightChanged: if (pinned) Qt.callLater(positionViewAtEnd)
    onHeightChanged: if (pinned) Qt.callLater(positionViewAtEnd)

    delegate: Item {
        id: row
        required property string who
        required property string text
        required property string time
        required property var chips
        required property bool live
        required property var searches
        readonly property bool jarvis: who === "jarvis"
        width: ListView.view.width - 10
        height: col.implicitHeight

        Rectangle {
            id: bar
            visible: row.jarvis
            width: 2; height: parent.height
            color: Theme.cyan
            opacity: row.live ? 1 : 0.55
        }
        Column {
            id: col
            x: 12
            width: parent.width - 12
            spacing: 3
            Item {
                width: parent.width; height: name.implicitHeight
                visible: row.who !== "note"
                Text { id: name; text: row.jarvis ? "Jarvis" : "You"; font.family: Theme.num; font.pixelSize: Theme.small; color: row.jarvis ? Theme.cyan : Theme.haze }
                Text { anchors.right: parent.right; text: row.time; font.family: Theme.num; font.pixelSize: 11; color: Theme.haze }
            }
            Text {
                width: parent.width
                text: row.text !== "" ? row.text : row.live ? "…" : ""
                visible: text !== ""
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                font.family: Theme.ui
                font.pixelSize: row.who === "note" ? Theme.small + 1 : Theme.body
                lineHeight: 1.2
                color: row.jarvis ? Theme.frost : Theme.haze
            }
            // what he looked up on the web, and the pages he found: click one to open it
            Repeater {
                model: row.searches || []
                Column {
                    id: search
                    required property var modelData
                    property bool all: false
                    readonly property var links: modelData.links || []
                    width: col.width
                    topPadding: 4
                    spacing: 2
                    Text {
                        width: parent.width
                        visible: search.modelData.query !== ""
                        text: (search.modelData.busy ? "Searching: " : "Searched: ") + search.modelData.query
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze
                    }
                    Repeater {
                        model: search.all ? search.links : search.links.slice(0, 3)
                        LogLink {
                            required property var modelData
                            width: search.width
                            title: modelData.title
                            site: modelData.site
                            onClicked: hub.openLink(modelData.url)
                        }
                    }
                    LogLink {
                        visible: search.links.length > 3
                        width: search.width
                        title: search.all ? "Show fewer" : "Show " + (search.links.length - 3) + " more"
                        plain: true
                        onClicked: search.all = !search.all
                    }
                }
            }
            Flow {
                visible: (row.chips || []).length > 0
                width: parent.width
                spacing: 10
                Repeater {
                    model: row.chips || []
                    Text {
                        required property var modelData
                        text: modelData.label + (modelData.ok ? "" : " failed")
                        font.family: Theme.num; font.pixelSize: Theme.small
                        color: modelData.ok ? Theme.azure : Theme.ember
                    }
                }
            }
        }
    }
}

// What Spotify is playing: cover, song, how far in, and the media keys.
// Hidden when nothing plays. The position counts on between updates from Jarvis.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: card
    readonly property var np: hub.nowPlaying
    readonly property bool has: np.title !== undefined && np.title !== ""
    readonly property bool playing: has && np.playing === true
    property real now: Date.now()
    readonly property real pos: !has ? 0 : Math.min(np.duration || 0, (np.progress || 0) + (playing ? Math.max(0, now - np.at) / 1000 : 0))

    function clock(s) {
        s = Math.max(0, Math.floor(s))
        return Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2)
    }

    visible: has
    implicitHeight: 156
    radius: 12
    color: Qt.rgba(79 / 255, 216 / 255, 1, 0.06)
    border.width: 1
    border.color: Qt.rgba(79 / 255, 216 / 255, 1, 0.22)
    Accessible.role: Accessible.Grouping
    Accessible.name: has ? "Now playing: " + np.title + (np.artist ? " by " + np.artist : "") : ""

    Timer { interval: 500; repeat: true; running: card.playing && card.visible; onTriggered: card.now = Date.now() }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Rectangle {
                Layout.preferredWidth: 56
                Layout.preferredHeight: 56
                radius: 8
                color: Qt.rgba(1, 1, 1, 0.05)
                clip: true
                Image {
                    id: art
                    anchors.fill: parent
                    source: card.np.image || ""
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    sourceSize: Qt.size(112, 112)
                    visible: status === Image.Ready
                }
                Text {
                    anchors.centerIn: parent
                    visible: art.status !== Image.Ready
                    text: ""
                    font.family: "Segoe Fluent Icons"
                    font.pixelSize: 22
                    color: Theme.haze
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    text: card.playing ? "Now playing" : "Paused"
                    font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.cyan
                }
                Text {
                    Layout.fillWidth: true
                    text: card.np.title || ""
                    elide: Text.ElideRight
                    font.family: Theme.ui; font.pixelSize: Theme.body; font.weight: Font.DemiBold; color: Theme.frost
                }
                Text {
                    Layout.fillWidth: true
                    text: card.np.artist || ""
                    elide: Text.ElideRight
                    font.family: Theme.ui; font.pixelSize: Theme.small + 1; color: Theme.haze
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text { text: card.clock(card.pos); font.family: Theme.num; font.pixelSize: Theme.small; color: Theme.haze; Layout.preferredWidth: 30 }
            Rectangle {
                Layout.fillWidth: true
                height: 3
                radius: 2
                color: Qt.rgba(1, 1, 1, 0.08)
                Rectangle {
                    width: card.np.duration > 0 ? parent.width * card.pos / card.np.duration : 0
                    height: parent.height
                    radius: 2
                    color: Theme.cyan
                }
            }
            Text { text: card.np.duration > 0 ? card.clock(card.np.duration) : ""; font.family: Theme.num; font.pixelSize: Theme.small; color: Theme.haze; Layout.preferredWidth: 30; horizontalAlignment: Text.AlignRight }
        }

        Row {
            Layout.alignment: Qt.AlignHCenter
            spacing: 14
            Repeater {
                model: [["previous", "", "Previous song"],
                        ["play_pause", card.playing ? "" : "", card.playing ? "Pause" : "Play"],
                        ["next", "", "Next song"]]
                AbstractButton {
                    id: key
                    required property var modelData
                    width: 34; height: 34
                    focusPolicy: Qt.StrongFocus
                    Accessible.name: modelData[2]
                    onClicked: hub.media(modelData[0])
                    background: Rectangle {
                        radius: 17
                        color: key.modelData[0] === "play_pause" ? (key.down ? Theme.azure : Theme.cyan)
                             : (key.hovered ? Qt.rgba(1, 1, 1, 0.08) : "transparent")
                        border.width: key.visualFocus ? 2 : 0
                        border.color: Theme.frost
                    }
                    contentItem: Text {
                        text: key.modelData[1]
                        font.family: "Segoe Fluent Icons"
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        color: key.modelData[0] === "play_pause" ? Theme.abyss : Theme.frost
                    }
                }
            }
        }
    }
}

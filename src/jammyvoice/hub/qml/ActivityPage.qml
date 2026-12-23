// What Jarvis has done since the window connected.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Glass {
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 22
        spacing: 14
        Text { text: "Activity"; font.family: Theme.display; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.frost }
        Text {
            text: hub.lastLatency !== "" ? "The last answer took " + hub.lastLatency + ", from the end of your request to the end of the reply." : "Nothing yet since the app connected."
            font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.haze
        }
        FeedView { Layout.fillWidth: true; Layout.fillHeight: true; model: hub.feedModel }
    }
}

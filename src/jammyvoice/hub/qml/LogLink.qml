// One page in the log: its title, and the site it's really on. Opens in your browser.
import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: link
    property string title: ""
    property string site: ""
    property bool plain: false   // a control ("Show 3 more"), not a page
    padding: 0
    topPadding: 3; bottomPadding: 3
    focusPolicy: Qt.StrongFocus
    Accessible.role: plain ? Accessible.Button : Accessible.Link
    Accessible.name: site !== "" ? title + ", " + site : title
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        color: link.hovered ? Qt.rgba(1, 1, 1, 0.05) : "transparent"
        radius: 3
        border.width: link.visualFocus ? 1 : 0
        border.color: Theme.cyan
    }
    contentItem: Column {
        Text {
            width: parent.width
            text: link.title
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Theme.ui; font.pixelSize: Theme.small + 1; font.underline: link.hovered && !link.plain
            color: link.plain ? Theme.haze : Theme.cyan
        }
        Text {
            width: parent.width
            visible: link.site !== ""
            text: link.site
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            font.family: Theme.num; font.pixelSize: Theme.small - 1; color: Theme.haze
        }
    }
}

// A drop-down list in the app's colours. Long device names are cut with an ellipsis.
import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: cb
    implicitHeight: 36
    font.family: Theme.ui
    font.pixelSize: Theme.body
    background: Rectangle {
        radius: 8
        color: Qt.rgba(1, 1, 1, 0.04)
        border.width: cb.visualFocus ? 2 : 1
        border.color: cb.visualFocus ? Theme.cyan : (cb.hovered ? Theme.edgeHi : Theme.edge)
    }
    contentItem: Text {
        leftPadding: 12
        rightPadding: cb.indicator.width + 8
        text: cb.displayText
        font: cb.font
        color: Theme.frost
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Text {
        x: cb.width - width - 12
        y: (cb.height - height) / 2
        text: "⌄"
        font.pixelSize: 16
        color: Theme.haze
    }
    delegate: ItemDelegate {
        id: d
        required property string modelData
        required property int index
        width: ListView.view ? ListView.view.width : cb.width
        highlighted: cb.highlightedIndex === index
        contentItem: Text {
            text: d.modelData
            font: cb.font
            elide: Text.ElideRight
            color: d.highlighted ? Theme.abyss : Theme.frost
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle { color: d.highlighted ? Theme.cyan : "transparent"; radius: 6 }
    }
    popup: Popup {
        y: cb.height + 4
        width: cb.width
        implicitHeight: Math.min(contentItem.implicitHeight + 12, 300)
        padding: 6
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: cb.popup.visible ? cb.delegateModel : null
            currentIndex: cb.highlightedIndex
            ScrollBar.vertical: ScrollBar {}
        }
        background: Rectangle { radius: 10; color: Theme.deep; border.width: 1; border.color: Theme.edgeHi }
    }
}

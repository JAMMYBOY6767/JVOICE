// Settings > Memories: what you asked Jarvis to remember and the words he's learned, each with a way to remove it.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Flickable {
    id: tab
    readonly property var s: hub.settings
    readonly property var facts: s.memories || []
    readonly property var words: s.learned_words || []
    contentHeight: col.implicitHeight + 20
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}
    onVisibleChanged: if (visible) hub.loadSettings()

    // one thing he knows. Removing it takes a second click.
    component Known: RowLayout {
        id: row
        required property string what
        required property string when
        signal removed()
        Layout.fillWidth: true
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text { Layout.fillWidth: true; text: row.what; textFormat: Text.PlainText; wrapMode: Text.Wrap; font.family: Theme.ui; font.pixelSize: Theme.body; color: Theme.frost }
            Text { visible: text !== ""; text: row.when; textFormat: Text.PlainText; font.family: Theme.ui; font.pixelSize: Theme.small; color: Theme.haze }
        }
        FormButton {
            id: remove
            property bool sure: false
            text: sure ? "Click again" : "Remove"
            Accessible.name: (sure ? "Click again to remove: " : "Remove: ") + row.what
            onClicked: { if (sure) row.removed(); else unsure.restart(); sure = !sure }
            Timer { id: unsure; interval: 4000; onTriggered: remove.sure = false }
        }
    }

    ColumnLayout {
        id: col
        width: Math.min(tab.width - 16, 760)
        spacing: 10

        FormSection { text: "What he remembers" }
        FormHint {
            text: tab.facts.length === 0 ? "Nothing yet. Say \"remember that my brother is called Sam\", for example." : "Newest first. You can also say \"forget about my brother\"."
        }
        Repeater {
            model: tab.facts
            Known {
                required property var modelData
                what: modelData.text
                when: modelData.added
                onRemoved: hub.setSetting("forget_memory", modelData.text)
            }
        }
        FormButton {
            id: all
            property bool sure: false
            Layout.topMargin: 6
            visible: tab.facts.length > 1
            text: sure ? "Click again to forget it all" : "Forget everything"
            onClicked: { if (sure) advanced.forgetAll(); else allUnsure.restart(); sure = !sure }
            Timer { id: allUnsure; interval: 4000; onTriggered: all.sure = false }
        }

        FormSection { text: "Words he's learned" }
        FormHint {
            text: tab.words.length === 0 ? "None yet. If he mishears a name, say \"when I say Sean I mean Chon\"." : "When he hears the first one, he takes it as the second."
        }
        Repeater {
            model: tab.words
            Known {
                required property var modelData
                what: modelData.heard + " means " + modelData.meant
                when: ""
                onRemoved: hub.setSetting("forget_word", modelData.heard)
            }
        }
    }
}

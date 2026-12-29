// A colour's code, to type or paste: #5CC8FF, 5cc8ff, or the rgb() kind.
import QtQuick

FormField {
    id: f
    property string shown: "#5CC8FF"
    property var apply: function (code) { return false }
    property bool wrong: false
    function go() {
        if (text === shown) { wrong = false; return }
        wrong = !apply(text)
        if (!wrong) text = shown
    }
    implicitWidth: 150
    maximumLength: 40
    color: wrong ? Theme.ember : Theme.frost
    onShownChanged: { text = shown; wrong = false }
    Component.onCompleted: text = shown
    onTextEdited: {   // a whole code, typed or pasted, shows at once
        wrong = false
        if (/^\s*(#?[0-9a-f]{6}|rgb\s*\(.*\))\s*$/i.test(text)) go()
    }
    onEditingFinished: go()
    Keys.onEscapePressed: { text = shown; wrong = false }
}

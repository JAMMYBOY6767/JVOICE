pragma Singleton
import QtQuick

QtObject {
    readonly property color abyss: "#060A12"
    readonly property color deep: "#0D1524"
    readonly property color glass: Qt.rgba(22 / 255, 36 / 255, 58 / 255, 0.55)
    readonly property color glassHi: Qt.rgba(30 / 255, 50 / 255, 80 / 255, 0.70)
    readonly property color edge: Qt.rgba(120 / 255, 200 / 255, 255 / 255, 0.12)
    readonly property color edgeHi: Qt.rgba(120 / 255, 200 / 255, 255 / 255, 0.30)
    readonly property color cyan: "#4FD8FF"
    readonly property color azure: "#2E7BFF"
    readonly property color frost: "#E6F1FF"
    readonly property color haze: "#7C8BA6"
    readonly property color ember: "#FF6B5E"
    readonly property color amber: "#FFC764"

    readonly property string ui: "Segoe UI Variable Text"
    readonly property string display: "Segoe UI Variable Display"
    readonly property string num: "Bahnschrift"

    // a 1.25 scale from 14 px
    readonly property int small: 12
    readonly property int body: 14
    readonly property int lead: 17
    readonly property int title: 22
    readonly property int hero: 72

    readonly property var words: ({
        "offline": "Not connected", "starting": "Warming up", "idle": "Standing by", "listening": "Listening",
        "followup": "Still listening", "thinking": "Thinking", "speaking": "Speaking", "confirming": "Waiting for your yes",
        "countdown": "Counting down", "muted": "Microphone off", "error": "Can't start"
    })
    function word(s) { return words[s] || s }
}

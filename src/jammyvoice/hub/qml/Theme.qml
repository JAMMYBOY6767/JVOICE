pragma Singleton
import QtQuick

QtObject {
    readonly property color abyss: "#02050E"
    readonly property color deep: "#071126"
    readonly property color glass: Qt.rgba(6 / 255, 18 / 255, 44 / 255, 0.72)
    readonly property color glassHi: Qt.rgba(16 / 255, 48 / 255, 100 / 255, 0.70)
    readonly property color edge: Qt.rgba(46 / 255, 123 / 255, 1, 0.28)
    readonly property color edgeHi: Qt.rgba(92 / 255, 200 / 255, 1, 0.50)
    readonly property color cyan: "#5CC8FF"
    readonly property color azure: "#3D8BFF"
    readonly property color frost: "#E3F0FF"
    readonly property color haze: "#86A0C4"
    readonly property color ember: "#FF6B5E"
    readonly property color amber: "#FFC764"

    readonly property color line: "#1D5FD0"      // the frame and rings
    readonly property color faint: "#0F2D66"     // ticks and rails that aren't lit

    property real u: 1                            // the window's scale: 1 at 1366 x 700
    function px(n) { return Math.round(n * u) }
    function type(n) { return Math.max(11, Math.round(n * u)) }  // text never shrinks past reading
    function meter(v) {                           // raw level to 0..1 on a dB scale, like a needle
        return v <= 0.0001 ? 0 : Math.max(0, Math.min(1, (20 * Math.log(v) / Math.LN10 + 55) / 40))
    }

    readonly property string icons: "Segoe Fluent Icons"
    readonly property string ui: "Segoe UI Variable Text"
    readonly property string display: "Bahnschrift"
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

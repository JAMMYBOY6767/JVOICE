pragma Singleton
import QtQuick

QtObject {
    // Settings > Appearance. Everything is written in the original blues and shifted from there: hi() for
    // what's lit, lo() for the frame and panels, back() for what's behind it all. See hub/look.py.
    readonly property color accent0: "#5CC8FF"
    readonly property color frame0: "#2E7BFF"
    property color accent: accent0
    property color frame: frame0
    property bool black: false
    function shift(c, to, was) {
        const q = Qt.color(c)
        if (Qt.colorEqual(to, was)) return q
        const h = (Math.max(0, q.hslHue) - was.hslHue + Math.max(0, to.hslHue) + 1) % 1
        return Qt.hsla(h, q.hslSaturation * to.hslSaturation, q.hslLightness, q.a)
    }
    // ...and as light or dark as the colour you picked, so the original accent becomes exactly yours
    function exact(c, to, was, least) {
        const q = shift(c, to, was)
        if (Qt.colorEqual(to, was)) return q
        const l = q.hslLightness, from = was.hslLightness, t = Math.max(least, to.hslLightness)
        return Qt.hsla(Math.max(0, q.hslHue), q.hslSaturation, l <= from ? l * t / from : 1 - (1 - l) * (1 - t) / (1 - from), q.a)
    }
    // blue and violet look darker than they are, so they may not go as dark as the rest
    readonly property real leastLit: 0.5 + 0.18 * Math.max(0, 1 - Math.abs(accent.hslHue - 0.67) / 0.09)
    function hi(c) { return exact(c, accent, accent0, leastLit) }
    function lo(c) { return shift(c, frame, frame0) }
    function back(c) { return black ? Qt.color("#000000") : lo(c) }

    readonly property color abyss: back("#02050E")
    readonly property color deep: lo("#071126")
    readonly property color glass: lo(Qt.rgba(6 / 255, 18 / 255, 44 / 255, 0.72))
    readonly property color glassHi: lo(Qt.rgba(16 / 255, 48 / 255, 100 / 255, 0.70))
    readonly property color edge: exact(Qt.rgba(46 / 255, 123 / 255, 1, 0.28), frame, frame0, 0.4)
    readonly property color edgeHi: hi(Qt.rgba(92 / 255, 200 / 255, 1, 0.50))
    readonly property color cyan: hi("#5CC8FF")
    readonly property color azure: exact("#3D8BFF", frame, frame0, 0.5)
    readonly property color frost: lo("#E3F0FF")
    readonly property color haze: lo("#86A0C4")
    readonly property color ember: "#FF6B5E"
    readonly property color amber: "#FFC764"

    readonly property color line: lo("#1D5FD0")      // the frame and rings
    readonly property color faint: lo("#0F2D66")     // ticks and rails that aren't lit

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

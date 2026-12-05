// The bezel: 60 ticks like a chronometer, majors every 5. The only animated thing in the UI.
import QtQuick

Item {
    id: orb
    property string mode: "idle"   // assistant state
    property real level: 0          // 0..1 meter (mic while listening, voice while speaking)
    property bool reduced: false    // no looping motion

    property color brass: "#E8B65A"
    property color rule: "#26344D"
    property color mist: "#8D9BB0"
    property color signal: "#F0544F"
    property color core: "#142038"

    width: 88
    height: 88

    // smoothed meter: answers the voice, never loops on its own
    property real lv: level
    Behavior on lv { NumberAnimation { duration: 90 } }

    // thinking sweep: once round per 1.2 s
    property real phase: 0
    NumberAnimation on phase {
        from: 0; to: 1; duration: 1200
        loops: Animation.Infinite
        running: orb.mode === "thinking" && !orb.reduced
    }

    // idle breath: 4 s
    property real breath: 0
    SequentialAnimation on breath {
        running: (orb.mode === "idle" || orb.mode === "starting") && !orb.reduced
        loops: Animation.Infinite
        NumberAnimation { to: 1; duration: 2000; easing.type: Easing.InOutSine }
        NumberAnimation { to: 0; duration: 2000; easing.type: Easing.InOutSine }
    }

    readonly property bool hot: ["listening", "followup", "thinking", "speaking", "confirming", "countdown"].indexOf(mode) >= 0

    // [color, opacity] for tick i (0 = 12 o'clock, clockwise)
    function tick(i) {
        var major = i % 5 === 0
        var off = [major ? mist : rule, major ? 0.45 : 1]
        switch (mode) {
        case "muted":
            return [signal, major ? 0.9 : 0.4]
        case "listening":
        case "followup": {
            var a = mode === "followup" ? 0.55 : 1
            var n = Math.max(1, Math.round(lv * 60))
            return i < n ? [brass, a] : off
        }
        case "thinking": {
            var head = reduced ? 8 : Math.floor(phase * 60)
            var d = (head - i + 60) % 60
            return d < 9 ? [brass, 1 - d / 10] : off
        }
        case "speaking": {
            var m = Math.round(lv * 30)
            return (i <= m || 60 - i <= m) ? [brass, 1] : off
        }
        case "confirming":
        case "countdown":
            return major ? [brass, 1] : off
        }
        return off
    }

    Repeater {
        model: 60
        Item {
            width: orb.width
            height: orb.height
            rotation: index * 6
            readonly property bool major: index % 5 === 0
            readonly property var t: orb.tick(index)
            Rectangle {
                x: (parent.width - width) / 2
                y: 1
                width: major ? 3 : 2
                height: major ? 9 : 6
                radius: 1
                antialiasing: true
                color: t[0]
                opacity: t[1]
            }
        }
    }

    // the core: a dark disc with a brass pivot, swelling with the voice
    Rectangle {
        id: disc
        anchors.centerIn: parent
        width: 46
        height: 46
        radius: width / 2
        color: orb.core
        border.width: 1
        border.color: orb.rule
        antialiasing: true
        scale: orb.mode === "speaking" ? 1 + orb.lv * 0.14
             : (orb.mode === "idle" || orb.mode === "starting") ? 0.95 + orb.breath * 0.05 : 1
        Behavior on scale { enabled: !orb.reduced; NumberAnimation { duration: 120 } }

        Rectangle {   // voice glow
            anchors.fill: parent
            radius: width / 2
            color: orb.brass
            opacity: orb.mode === "speaking" ? 0.10 + orb.lv * 0.35 : 0
            antialiasing: true
        }
        Rectangle {   // pivot
            anchors.centerIn: parent
            width: 7
            height: 7
            radius: 3.5
            antialiasing: true
            color: orb.mode === "muted" ? orb.signal : orb.hot ? orb.brass : orb.mist
            opacity: orb.hot || orb.mode === "muted" ? 1 : 0.6 + orb.breath * 0.4
        }
    }
}

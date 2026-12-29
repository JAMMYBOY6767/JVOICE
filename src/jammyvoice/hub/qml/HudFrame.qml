// The visor: one line across the top that dips in the middle, one along the bottom that rises into the
// console. Drawn once; nothing here moves.
import QtQuick
import QtQuick.Shapes

Item {
    id: f
    property real orbX: width / 2
    property real orbY: height * 0.4
    readonly property real u: Theme.u
    readonly property real consoleTop: height - 126 * u

    // depth: a blue glow behind the orb, black at the edges
    Shape {
        anchors.fill: parent
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: f.orbX; centerY: f.orbY; focalX: centerX; focalY: centerY
                centerRadius: Math.max(f.width, f.height) * 0.62
                GradientStop { position: 0.0; color: Theme.back("#0A2A63") }
                GradientStop { position: 0.38; color: Theme.back("#051230") }
                GradientStop { position: 1.0; color: Theme.abyss }
            }
            PathRectangle { width: f.width; height: f.height }
        }
    }

    component Edge: Shape {
        id: e
        property bool lower: false
        property real weight: 1.5
        property color tone: Theme.line
        property color wash: "transparent"
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {   // top
            strokeColor: e.lower ? "transparent" : e.tone; strokeWidth: e.weight; fillColor: "transparent"
            startX: 0; startY: 74 * f.u
            PathQuad { x: f.width * 0.27; y: 38 * f.u; controlX: f.width * 0.13; controlY: 40 * f.u }
            PathLine { x: f.width * 0.385; y: 38 * f.u }
            PathLine { x: f.width * 0.405; y: 54 * f.u }
            PathLine { x: f.width * 0.595; y: 54 * f.u }
            PathLine { x: f.width * 0.615; y: 38 * f.u }
            PathLine { x: f.width * 0.73; y: 38 * f.u }
            PathQuad { x: f.width; y: 74 * f.u; controlX: f.width * 0.87; controlY: 40 * f.u }
        }
        ShapePath {   // bottom, with the console in it
            strokeColor: e.lower ? e.tone : "transparent"; strokeWidth: e.weight; fillColor: e.wash
            startX: 0; startY: f.height - 56 * f.u
            PathQuad { x: f.width * 0.255; y: f.height - 18 * f.u; controlX: f.width * 0.13; controlY: f.height - 20 * f.u }
            PathLine { x: f.width * 0.285; y: f.consoleTop + 12 * f.u }
            PathQuad { x: f.width * 0.715; y: f.consoleTop + 12 * f.u; controlX: f.width / 2; controlY: f.consoleTop - 14 * f.u }
            PathLine { x: f.width * 0.745; y: f.height - 18 * f.u }
            PathQuad { x: f.width; y: f.height - 56 * f.u; controlX: f.width * 0.87; controlY: f.height - 20 * f.u }
            PathLine { x: f.width; y: f.height + 4 }
            PathLine { x: 0; y: f.height + 4 }
            PathLine { x: 0; y: f.height - 56 * f.u }
        }
    }
    Edge { weight: 7; tone: Theme.lo(Qt.rgba(46 / 255, 123 / 255, 1, 0.13)) }
    Edge { }
    Edge { lower: true; weight: 7; tone: Theme.lo(Qt.rgba(46 / 255, 123 / 255, 1, 0.13)) }
    Edge { lower: true; wash: Theme.lo(Qt.rgba(4 / 255, 14 / 255, 38 / 255, 0.55)) }
}

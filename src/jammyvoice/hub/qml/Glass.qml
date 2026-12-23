// A HUD panel: dark fill, a hairline edge, and two cut corners with a brighter stroke across them.
import QtQuick
import QtQuick.Shapes

Item {
    id: g
    property color edge: Theme.edge
    property color fill: Theme.glass
    property real cut: 16

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: g.edge; strokeWidth: 1; fillColor: g.fill
            startX: g.cut; startY: 0.5
            PathLine { x: g.width - 0.5; y: 0.5 }
            PathLine { x: g.width - 0.5; y: g.height - g.cut }
            PathLine { x: g.width - g.cut; y: g.height - 0.5 }
            PathLine { x: 0.5; y: g.height - 0.5 }
            PathLine { x: 0.5; y: g.cut }
            PathLine { x: g.cut; y: 0.5 }
        }
        ShapePath {
            strokeColor: Theme.cyan; strokeWidth: 1.5; fillColor: "transparent"
            startX: 0.5; startY: g.cut + 22
            PathLine { x: 0.5; y: g.cut }
            PathLine { x: g.cut; y: 0.5 }
            PathLine { x: g.cut + 46; y: 0.5 }
        }
        ShapePath {
            strokeColor: Theme.cyan; strokeWidth: 1.5; fillColor: "transparent"
            startX: g.width - 0.5; startY: g.height - g.cut - 22
            PathLine { x: g.width - 0.5; y: g.height - g.cut }
            PathLine { x: g.width - g.cut; y: g.height - 0.5 }
            PathLine { x: g.width - g.cut - 46; y: g.height - 0.5 }
        }
    }
}

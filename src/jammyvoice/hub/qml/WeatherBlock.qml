// The weather at home: real numbers in your own unit, or what to do when there aren't any.
import QtQuick

Column {
    id: w
    readonly property var d: hub.weather
    readonly property bool has: d.now !== undefined
    signal setTown()
    spacing: Theme.px(2)
    visible: d.off !== true

    Text {
        width: parent.width; elide: Text.ElideRight
        text: w.has ? w.d.place : "Weather"
        font.family: Theme.display; font.pixelSize: Theme.type(17); color: Theme.frost
    }
    Text {
        visible: w.has
        text: w.has ? w.d.now + "°" + (w.d.unit === "fahrenheit" ? "F" : "C") : ""
        font.family: Theme.num; font.weight: Font.Light; font.pixelSize: Theme.type(52); color: Theme.cyan
    }
    Text {
        visible: w.has
        width: parent.width; wrapMode: Text.Wrap
        text: w.has ? w.d.sky_now.charAt(0).toUpperCase() + w.d.sky_now.slice(1) : ""
        font.family: Theme.ui; font.pixelSize: Theme.type(14); color: Theme.frost
    }
    Text {
        visible: w.has
        width: parent.width; wrapMode: Text.Wrap
        text: w.has ? w.d.low + "° to " + w.d.high + "° today" + (w.d.rain_chance !== null && w.d.rain_chance !== undefined ? ", " + w.d.rain_chance + "% chance of rain" : "") : ""
        font.family: Theme.ui; font.pixelSize: Theme.type(12); color: Theme.haze
    }
    Text {
        visible: !w.has
        width: parent.width; wrapMode: Text.Wrap
        text: w.d.no_town ? "Set your home town to see it here." : w.d.error ? "Couldn't get it. Trying again in a minute." : hub.linked ? "Checking…" : ""
        font.family: Theme.ui; font.pixelSize: Theme.type(13); color: Theme.haze
    }
    Item { visible: w.d.no_town === true; width: 1; height: Theme.px(4) }
    PillButton { visible: w.d.no_town === true; text: "Set home town"; onClicked: w.setTown() }
}

import QtQuick
import QtQuick.Effects
import Sotto

// The card with an answer, above the pill at rest.
Rectangle {
    id: root
    property url card
    property url pill
    readonly property real zoom: 2.1
    width: 1280; height: shot.height + 60 * zoom + 56; radius: 28; color: Theme.dark ? "#143F39" : "#F6E7BF"
    Image {
        id: shot
        source: root.card; smooth: true; mipmap: true
        width: 440 * root.zoom; height: width * sourceSize.height / sourceSize.width
        anchors.horizontalCenter: parent.horizontalCenter; y: 56
        layer.enabled: true
        layer.effect: MultiEffect { shadowEnabled: true; shadowColor: Theme.dark ? "#000000" : "#2A1A3A"; shadowOpacity: Theme.dark ? 0.45 : 0.2; shadowBlur: 1; blurMax: 48; shadowVerticalOffset: 14 }
    }
    Image {
        source: root.pill; width: 461 * root.zoom; height: 340 * root.zoom; smooth: true; mipmap: true
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 34 - 12 * root.zoom }
    }
}

import QtQuick
import QtQuick.Effects
import Sotto

// A window on a quiet background, whole or running off the bottom edge.
Rectangle {
    id: root
    property url image
    property real shown: 0.8     // how much of the window's height fits
    width: 1280; height: 60 + shot.height * shown + (shown < 1 ? 0 : 60)
    radius: 28; color: Theme.dark ? "#143F39" : "#F6E7BF"
    clip: true
    Item {
        id: clipped
        anchors.fill: parent; clip: true
        Image {
            id: shot
            source: root.image; smooth: true; mipmap: true
            width: 1120; height: width * sourceSize.height / sourceSize.width
            anchors.horizontalCenter: parent.horizontalCenter; y: 60
            layer.enabled: true
            layer.effect: MultiEffect { shadowEnabled: true; shadowColor: Theme.dark ? "#000000" : "#2A1A3A"; shadowOpacity: Theme.dark ? 0.45 : 0.2; shadowBlur: 1; blurMax: 48; shadowVerticalOffset: 14 }
        }
    }
}

import QtQuick

// Mirrored spectrum: low voices in the middle, consonants at the edges. While `thinking`, a slow wave.
Row {
    id: root
    property var bands: []
    property bool thinking: false
    property color color: "#FDFCF0"
    property int count: 13
    property real maxHeight: 22
    property real clock: 0
    spacing: 3
    height: maxHeight
    NumberAnimation on clock { running: root.thinking && root.visible; from: 0; to: Math.PI * 2; duration: 1100; loops: Animation.Infinite }
    Repeater {
        model: root.count
        Item {
            required property int index
            readonly property int band: Math.abs(index - (root.count - 1) / 2)
            readonly property real level: root.thinking ? 0.16 + 0.16 * Math.sin(root.clock - index * 0.62)
                                                        : (root.bands[band] ?? 0) * (1 - band * 0.055)
            width: 3; height: root.maxHeight
            Rectangle {
                width: 3; radius: 1.5; color: root.color; anchors.centerIn: parent
                opacity: root.thinking ? 0.45 + parent.level * 1.7 : 1
                height: 3 + (root.maxHeight - 3) * Math.max(0, Math.min(1, parent.level))
                Behavior on height { enabled: !root.thinking; NumberAnimation { duration: 75; easing.type: Easing.OutQuad } }
            }
        }
    }
}

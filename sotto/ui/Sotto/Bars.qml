import QtQuick

// Mirrored spectrum: low voices in the middle, consonants at the edges.
Row {
    id: root
    property var bands: []
    property bool live: true       // off: a row of dim dots, because nothing is being heard yet
    property bool thinking: false  // a light running along the dots
    property color color: "#FDFCF0"
    property int count: 13
    property real maxHeight: 22
    property real clock: 0
    spacing: 3
    height: maxHeight
    NumberAnimation on clock { running: root.thinking && root.visible && !Theme.still; from: 0; to: Math.PI * 2; duration: 1100; loops: Animation.Infinite }
    Repeater {
        model: root.count
        Item {
            id: slot
            required property int index
            readonly property int band: Math.abs(index - (root.count - 1) / 2)
            readonly property real level: root.thinking || !root.live ? 0 : (root.bands[band] ?? 0) * (1 - band * 0.055)
            property real lit: root.live ? 1 : 0.34
            Behavior on lit { SequentialAnimation { PauseAnimation { duration: root.live ? Theme.ms(slot.band * 16) : 0 } NumberAnimation { duration: Theme.ms(80) } } }  // from the middle outwards
            width: 3; height: root.maxHeight
            Rectangle {
                width: 3; radius: 1.5; color: root.color; anchors { centerIn: parent; alignWhenCentered: false }
                opacity: root.thinking ? Theme.still ? 0.8 : 0.34 + 0.66 * Math.max(0, Math.cos(root.clock - slot.index * 0.4)) : slot.lit
                height: 3 + (root.maxHeight - 3) * Math.max(0, Math.min(1, slot.level))
                Behavior on height { NumberAnimation { duration: Theme.ms(75); easing.type: Easing.OutQuad } }
            }
        }
    }
}

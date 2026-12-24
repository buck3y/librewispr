import QtQuick
import Sotto

// The banner at the top of the README, and the card shown when a link to the project is shared.
Rectangle {
    id: root
    property var wave: []        // loudness of tests/data/speech.wav, bar by bar
    property bool card: false    // the link preview: taller, and square-cornered because sites round it themselves
    readonly property color onGreen: "#E6CFFB"
    readonly property color offGreen: Theme.dark ? "#3D7A70" : Theme.green
    width: 1280; height: card ? 640 : 460
    radius: card ? 0 : 32; color: Theme.dark ? Theme.paper : Theme.base

    Rectangle {
        id: panel
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: 40 + 14 * 27 + 7; color: Theme.green; topRightRadius: root.radius; bottomRightRadius: root.radius  // the edge falls between two bars
    }
    Repeater {
        model: root.wave
        Rectangle {
            required property real modelData
            required property int index
            readonly property real pitch: 27
            width: 13; radius: 6.5
            height: 13 + modelData * root.height * 0.52
            x: root.width - 40 - (root.wave.length - index) * pitch
            anchors.verticalCenter: parent.verticalCenter
            color: x + width / 2 > root.width - panel.width ? root.onGreen : root.offGreen
        }
    }
    Column {
        x: 72; anchors.verticalCenter: parent.verticalCenter; spacing: 0
        Text { text: "LibreWispr"; font.family: Theme.serif; font.pixelSize: root.card ? 138 : 122; font.weight: Font.Medium; color: Theme.ink; lineHeight: 0.95 }
        Text { text: "Clear transcription\nat the press of a key."; font.family: Theme.serif; font.italic: true; font.pixelSize: root.card ? 54 : 48; lineHeight: 0.95; color: Theme.ink; bottomPadding: 16 }
        Text { text: "Free dictation for Windows, macOS and Linux"; font.family: Theme.sans; font.pixelSize: 26; color: Theme.soft }
    }
    Rectangle { anchors.fill: parent; radius: root.radius; color: "transparent"; border.width: root.card ? 0 : 1.5; border.color: Theme.dark ? "#33332C" : "#E8E5D3" }
}

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Window
import Sotto

// The stage for the demo: an ordinary text box that LibreWispr really pastes into, the key being held, and what is being said.
Window {
    id: win
    width: 560; height: 338; visible: true
    color: "transparent"
    flags: Qt.Window | Qt.FramelessWindowHint
    title: "New message"
    property bool held: false
    property int said: 0          // how many of the words have been spoken
    property bool landed: false   // the clean text has arrived
    property string caption: "Hold the key"
    property var words: []        // [word, dropped by the clean-up]
    property alias text: box.text
    property alias caret: box.cursorVisible

    Rectangle { anchors.fill: parent; radius: 16; color: Theme.dark ? Theme.paper : Theme.base; border.width: 1; border.color: Theme.dark ? "#33332C" : "#E8E5D3" }

    Rectangle {
        x: 36; y: 30; width: parent.width - 72; height: 132; radius: 12; color: Theme.dark ? Theme.raised : Theme.paper; border.color: Theme.line
        layer.enabled: true
        layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#000000"; shadowOpacity: Theme.dark ? 0.5 : 0.13; shadowBlur: 1; shadowVerticalOffset: 5 }
        Row {
            x: 18; y: 13; spacing: 8
            Text { text: "To"; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint; anchors.verticalCenter: parent.verticalCenter }
            Rectangle {
                width: who.implicitWidth + 20; height: 22; radius: 11; color: Theme.dark ? Theme.control : Theme.hover
                Text { id: who; anchors.centerIn: parent; text: "Alex"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.Medium; color: Theme.ink }
            }
        }
        Rectangle { x: 1; y: 47; width: parent.width - 2; height: 1; color: Theme.line }
        TextArea {
            id: box
            x: 18; y: 60; width: parent.width - 36; height: 60; padding: 0; focus: true; wrapMode: TextArea.Wrap; background: null
            font.family: Theme.sans; font.pixelSize: 17; color: Theme.ink; selectionColor: Theme.lavender
            cursorDelegate: Rectangle { width: 1.5; color: Theme.ink; visible: box.cursorVisible }
        }
    }

    Flow {
        id: speech
        x: 54; y: 184; width: 430
        opacity: win.said ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        Repeater {
            model: win.words
            Text {
                id: word
                required property var modelData
                required property int index
                readonly property bool gone: win.landed && modelData[1]
                text: modelData[0] + " "
                font.family: Theme.serif; font.italic: true; font.pixelSize: 21
                color: gone ? Theme.faint : win.landed ? Theme.soft : Theme.ink
                opacity: index < win.said ? gone ? 0.75 : 1 : 0
                Behavior on opacity { NumberAnimation { duration: 140 } }
                Behavior on color { ColorAnimation { duration: 240 } }
                TextMetrics { id: bare; font: word.font; text: word.modelData[0] }
                Rectangle {
                    y: parent.height * 0.58; height: 1.2; color: Theme.bad
                    width: !parent.gone ? 0 : (win.words[word.index + 1] ?? [])[1] ? parent.width : bare.advanceWidth  // one line through neighbours
                    Behavior on width { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                }
            }
        }
    }

    Rectangle {
        id: key
        x: 36; y: 276; width: 92; height: 34; radius: 9
        color: Theme.dark ? "#0C0C0A" : "#D9D5BF"
        Rectangle {
            width: parent.width; height: parent.height; radius: 9; y: win.held ? 0 : -4
            color: win.held ? Theme.lavender : Theme.control; border.color: win.held ? Qt.darker(Theme.lavender, 1.15) : Theme.dark ? "#4A4A40" : "#D9D5BF"
            Behavior on y { NumberAnimation { duration: 70 } }
            Behavior on color { ColorAnimation { duration: 90 } }
            Text { anchors.centerIn: parent; text: "Right Ctrl"; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold; color: win.held ? Theme.lavenderInk : Theme.ink }
        }
    }
    Text {
        anchors { right: parent.right; rightMargin: 36; verticalCenter: key.verticalCenter }
        text: win.caption; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft
    }
}

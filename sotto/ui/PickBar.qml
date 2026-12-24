import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window
import Sotto

// What to capture, at the bottom of the screen while pointing at it. The keyboard stays with the picture above: 1, 2 and 3 choose too.
Window {
    id: win
    width: bar.width; height: bar.height
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.X11BypassWindowManagerHint | Qt.Tool
    title: "What to take notes of"

    component Words: Text { color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
    component Option: AbstractButton {
        id: option
        property bool on
        height: 40; leftPadding: 12; rightPadding: 14; focusPolicy: Qt.NoFocus
        Accessible.role: Accessible.CheckBox; Accessible.checked: on; Accessible.name: text
        background: Rectangle { radius: 11; color: option.hovered && option.enabled ? "#2C2C27" : "transparent" }
        contentItem: Row {
            spacing: 9; opacity: option.enabled ? 1 : 0.55
            Rectangle {
                width: 30; height: 18; radius: 9; anchors.verticalCenter: parent.verticalCenter; color: option.on ? "#C9A9EE" : "transparent"; border.width: option.on ? 0 : 1.5; border.color: "#8F8D80"
                Rectangle { width: 12; height: 12; radius: 6; y: 3; x: option.on ? 15 : 3; color: option.on ? "#161613" : "#8F8D80" }
            }
            Words { text: option.text; font.pixelSize: 13; color: "#B9B7A8"; anchors.verticalCenter: parent.verticalCenter }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
    Rectangle {
        id: bar
        width: col.width + 24; height: col.height + 20; radius: 16; color: "#161614"; border.color: "#3DFDFCF0"
        MouseArea { anchors.fill: parent }  // it's solid
        Column {
            id: col
            x: 12; y: 12; spacing: 6
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: 6
                Repeater {
                    model: [{ value: "screen", label: "Screen" }, { value: "window", label: "Window" }, { value: "selection", label: "Selection" }]
                    AbstractButton {
                        id: one
                        required property var modelData
                        required property int index
                        readonly property bool on: capture.area === modelData.value
                        width: 112; height: 64; focusPolicy: Qt.NoFocus
                        Accessible.role: Accessible.RadioButton; Accessible.checked: on; Accessible.name: modelData.label + ", key " + (index + 1)
                        onClicked: capture.setArea(modelData.value)
                        background: Rectangle { radius: 11; color: one.on ? "#E6CFFB" : one.hovered ? "#2C2C27" : "#22221E" }
                        contentItem: Item {
                            Icon { name: one.modelData.value; size: 21; stroke: 1.8; color: one.on ? "#1A1A1A" : "#FDFCF0"; anchors.horizontalCenter: parent.horizontalCenter; y: 7 }
                            Words { text: one.modelData.label; color: one.on ? "#1A1A1A" : "#FDFCF0"; font.weight: one.on ? Font.DemiBold : Font.Medium; anchors.horizontalCenter: parent.horizontalCenter; y: 34 }
                        }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                    }
                }
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: 4
                Option { text: "My microphone"; on: capture.pickVoice; onClicked: capture.setPickVoice(!on) }
                Option { visible: capture.canHear; enabled: capture.area !== "screen"; text: "All sounds, not only this app"; on: capture.pickAll; onClicked: capture.setPickAll(!on) }
            }
        }
    }
}

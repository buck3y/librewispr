import QtQuick
import QtQuick.Window
import Sotto

// What agents are waiting for, above the pill. They write these texts, so all of it is plain text, and a command is shown whole.
Window {
    id: root
    property int centre
    property int base   // the lowest line it may use
    property var v: ({ title: "", count: "", text: "", exact: false, options: [], hint: "", sending: 0, talk: false, later: false })
    readonly property bool up: v.title !== ""
    function look() { if (JSON.stringify(cards.view) !== JSON.stringify(v)) v = cards.view }
    Connections { target: cards; function onChanged() { root.look() } }
    width: 440; height: col.implicitHeight + 28
    x: centre - width / 2; y: base - height
    visible: up
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.X11BypassWindowManagerHint | Qt.Tool
    title: "Sotto card"

    Rectangle { anchors.fill: parent; radius: 18; color: "#161614"; border.color: root.v.sending ? "#E6CFFB" : "#3DFDFCF0" }

    component Words: Text { width: col.width; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }

    Column {
        id: col
        x: 16; y: 14; width: root.width - 32; spacing: 9
        Item {
            width: parent.width; height: Math.max(20, title.height)
            Words { id: title; text: root.v.title; width: parent.width - side.width - 10; font.weight: Font.DemiBold; font.pixelSize: 13; color: "#E6CFFB" }
            Row {
                id: side
                anchors.right: parent.right; spacing: 10; height: 20
                Text { text: root.v.count; color: "#9C9A8B"; font.family: Theme.sans; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                Icon {
                    visible: root.v.later; name: "x"; size: 13; stroke: 2.2; color: "#B9B7A8"; anchors.verticalCenter: parent.verticalCenter
                    Accessible.role: Accessible.Button; Accessible.name: "Later"
                    MouseArea { anchors.fill: parent; anchors.margins: -8; cursorShape: Qt.PointingHandCursor; onClicked: cards.later() }
                }
            }
        }
        Words { visible: text !== "" && !root.v.exact; text: root.v.text; maximumLineCount: 6; elide: Text.ElideRight }
        Rectangle {
            visible: root.v.exact; width: parent.width; height: code.implicitHeight + 16; radius: 9; color: "#262622"
            Words { id: code; x: 10; y: 8; width: parent.width - 20; text: root.v.exact ? root.v.text : ""; wrapMode: Text.WrapAnywhere; font.family: Qt.platform.os === "windows" ? "Consolas" : Qt.platform.os === "osx" ? "Menlo" : "monospace"; font.pixelSize: 12 }
        }
        Flow {
            visible: root.v.options.length > 0; width: parent.width; spacing: 6
            Repeater {
                model: root.v.options
                Rectangle {
                    required property int index
                    required property string modelData
                    width: Math.min(label.implicitWidth + 24, col.width); height: 28; radius: 14; color: tap.containsMouse ? "#4A4A43" : "#3A3A35"
                    Words { id: label; anchors.centerIn: parent; width: Math.min(implicitWidth, col.width - 24); text: parent.modelData; wrapMode: Text.NoWrap; elide: Text.ElideRight; font.pixelSize: 13 }
                    MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: cards.pick(parent.index) }
                }
            }
        }
        Rectangle {
            visible: root.v.sending > 0; height: 3; radius: 1.5; color: "#E6CFFB"; width: col.width
            NumberAnimation on width { running: root.v.sending > 0 && root.up; from: col.width; to: 0; duration: root.v.sending }
        }
        Row {
            visible: root.v.hint !== "" || root.v.talk; spacing: 10
            Rectangle {
                visible: root.v.talk; width: answer.implicitWidth + 24; height: 26; radius: 13; color: "#E6CFFB"
                Text { id: answer; anchors.centerIn: parent; text: "Answer"; color: "#1A1A1A"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: cards.talk() }
            }
            Words { width: col.width - (root.v.talk ? answer.implicitWidth + 34 : 0); text: root.v.hint; color: "#B9B7A8"; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
        }
    }
}

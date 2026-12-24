import QtQuick
import QtQuick.Window
import Sotto

// The answer to a question asked by voice, above the pill. If an agent waits meanwhile, a line says so. All of it is plain text.
Window {
    id: root
    property int centre
    property int base
    readonly property var v: asking.card
    readonly property bool up: v.stage !== ""
    readonly property bool listening: v.stage === "listening"
    readonly property var keys: engine.askLabel ? engine.askLabel.split(" + ") : []
    onUpChanged: if (up && !Theme.still) rise.restart()

    width: 440; height: card.height + 6
    x: centre - width / 2; y: base - card.height
    visible: up && deck.top === "answer"
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.X11BypassWindowManagerHint | Qt.Tool
    title: "LibreWispr answer"

    component Words: Text { textFormat: Text.PlainText; wrapMode: Text.Wrap; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
    component Key: Rectangle {
        property string label
        width: Math.max(22, cap.implicitWidth + 14); height: 22; radius: 6; color: "#262622"
        Rectangle {
            width: parent.width; height: 20; radius: 6; color: "#3A3A35"
            Text { id: cap; anchors.centerIn: parent; text: parent.parent.label; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 12; font.weight: Font.DemiBold; color: "#FDFCF0" }
        }
    }
    component Do: Rectangle {
        id: button
        property string text
        property bool strong
        signal clicked()
        width: name.implicitWidth + 28; height: 32; radius: 16; color: strong ? (over.containsMouse ? "#F1E3FD" : "#E6CFFB") : (over.containsMouse ? "#4A4A43" : "#3A3A35")
        Accessible.role: Accessible.Button; Accessible.name: text; Accessible.onPressAction: clicked()
        Text { id: name; anchors.centerIn: parent; text: button.text; color: button.strong ? "#1A1A1A" : "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold }
        MouseArea { id: over; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: button.clicked() }
    }

    Rectangle {
        id: card
        objectName: "answerCard"
        width: root.width; height: col.implicitHeight + 32
        radius: 16; color: "#161614"; border.color: "#3DFDFCF0"
        NumberAnimation on y { id: rise; from: 6; to: 0; duration: Theme.ms(120); easing.type: Easing.OutCubic; running: false }
        HoverHandler { onHoveredChanged: asking.linger(hovered) }
        Accessible.role: Accessible.AlertMessage
        Accessible.name: root.v.question + " " + (root.v.text || root.v.note)

        Column {
            id: col
            x: 18; y: 16; width: parent.width - 36; spacing: 12
            Item {
                width: parent.width; height: Math.max(18, title.height)
                Words { id: title; width: parent.width - 30; text: root.listening ? "Ask about anything you've said" : root.v.question; font.pixelSize: 13; font.weight: Font.DemiBold; color: "#E6CFFB"; maximumLineCount: 2; elide: Text.ElideRight }
                Icon {
                    anchors.right: parent.right; y: 3; name: "x"; size: 13; stroke: 2.2; color: away.containsMouse ? "#FDFCF0" : "#B9B7A8"
                    Accessible.role: Accessible.Button; Accessible.name: "Close"; Accessible.onPressAction: asking.close()
                    MouseArea { id: away; anchors.fill: parent; anchors.margins: -10; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: asking.close() }
                }
            }
            Words { objectName: "answerText"; visible: text !== ""; width: parent.width; text: root.v.text; font.pixelSize: 16; lineHeightMode: Text.FixedHeight; lineHeight: 22; maximumLineCount: 9; elide: Text.ElideRight }
            Words { visible: text !== ""; width: parent.width; text: root.listening && !root.v.text ? "\u201cWhat did we decide about pricing?\u201d" : root.v.stage === "looking" && !root.v.sources.length ? "Looking\u2026" : root.v.note; color: "#B9B7A8" }
            Column {
                visible: root.v.sources.length > 0; width: parent.width + 16; x: -8; spacing: 2
                Repeater {
                    model: root.v.sources
                    Rectangle {
                        id: source
                        required property int index
                        required property var modelData
                        objectName: "source" + index
                        width: parent.width; height: about.height + 12; radius: 9; color: tap.containsMouse ? "#2A2A26" : "transparent"
                        Accessible.role: Accessible.Link; Accessible.name: modelData.label; Accessible.onPressAction: asking.open(true, index)
                        Column {
                            id: about
                            x: 8; y: 6; width: parent.width - 16; spacing: 2
                            Words { width: parent.width; text: source.modelData.label; font.pixelSize: 13; font.underline: tap.containsMouse; color: "#E6CFFB"; wrapMode: Text.NoWrap; elide: Text.ElideRight }
                            Words { width: parent.width; text: source.modelData.words; font.pixelSize: 13; lineHeight: 1.25; color: "#B9B7A8"; maximumLineCount: root.v.text ? 1 : 3; elide: Text.ElideRight }
                        }
                        MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: asking.open(true, source.index) }
                    }
                }
            }
            Words { visible: text !== ""; width: parent.width; text: root.v.by; font.pixelSize: 13; color: "#9C9A8B" }
            Words {
                objectName: "waiting"
                visible: deck.waiting !== ""; width: parent.width; text: deck.waiting + " is waiting for you"; font.pixelSize: 13; font.underline: see.containsMouse; color: "#E6CFFB"; elide: Text.ElideRight; wrapMode: Text.NoWrap
                Accessible.role: Accessible.Button; Accessible.name: text; Accessible.onPressAction: deck.showAgent()
                MouseArea { id: see; anchors.fill: parent; anchors.margins: -5; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: deck.showAgent() }
            }
            Item {
                width: parent.width; height: 32
                Row {
                    id: caps
                    visible: root.v.stage === "done"; spacing: 5; height: parent.height
                    Repeater { model: root.keys; Key { required property string modelData; label: modelData; anchors.verticalCenter: parent.verticalCenter } }
                    Words { leftPadding: 4; text: "ask on"; color: "#D9D7C8"; visible: root.keys.length > 0; anchors.verticalCenter: parent.verticalCenter }
                    Do { visible: root.keys.length === 0; text: "Ask on"; onClicked: asking.talk() }
                }
                Words {
                    visible: root.v.stage !== "done"; anchors.verticalCenter: parent.verticalCenter; color: "#D9D7C8"
                    text: root.listening ? (engine.free ? "Listening. Press stop when you're done" : "Listening. Let go to ask") : root.v.sources.length ? "Reading\u2026" : ""
                }
                Row {
                    visible: root.v.stage === "done" && (root.v.text !== "" || root.v.more); anchors.right: parent.right; spacing: 8
                    Do { text: "Copy"; onClicked: asking.copy(true) }
                    Do { objectName: "typeIt"; text: "Type it here"; strong: true; onClicked: asking.typeIt() }
                }
            }
        }
    }
}

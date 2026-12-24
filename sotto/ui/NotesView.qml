import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

// Finished notes as a page to look at: the summary first, then decisions, to-dos or key terms, then the topics with their slides beside them.
ColumnLayout {
    id: root
    property var sheet: ({ summary: "", lists: [], topics: [] })
    property string wanted  // the title of a topic to go to
    signal found(var topic)
    spacing: 0

    component Body: TextEdit {
        readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; Layout.fillWidth: true
        font.family: Theme.sans; font.pixelSize: 16; color: Theme.ink; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
    }
    Body {
        visible: text !== ""; text: root.sheet.summary; textFormat: TextEdit.PlainText; font.family: Theme.serif; font.pixelSize: 23; font.weight: Font.Medium
        Layout.bottomMargin: 26
    }
    GridLayout {
        Layout.fillWidth: true; Layout.bottomMargin: 10; columns: root.width > 640 && root.sheet.lists.length > 1 ? 2 : 1; columnSpacing: 14; rowSpacing: 14; uniformCellWidths: true
        visible: root.sheet.lists.length > 0
        Repeater {
            model: root.sheet.lists
            Rectangle {
                id: list
                required property var modelData
                required property int index
                // Key terms are the longest list, and an odd one at the end takes the whole line too.
                readonly property bool wide: modelData.title === "Key terms" || index === root.sheet.lists.length - 1 && index % 2 === 0
                Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.columnSpan: wide ? parent.columns : 1; Layout.fillHeight: true
                implicitHeight: items.implicitHeight + 34; radius: 16; color: Theme.raised; border.color: Theme.line
                ColumnLayout {
                    id: items
                    x: 18; y: 16; width: parent.width - 36; spacing: 9
                    Text { textFormat: Text.PlainText; text: list.modelData.title; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold; color: Theme.soft; Layout.bottomMargin: 1 }
                    Repeater {
                        model: list.modelData.items
                        RowLayout {
                            id: item
                            required property var modelData
                            Layout.fillWidth: true; spacing: 11
                            Rectangle {
                                visible: item.modelData.term === ""; Layout.alignment: Qt.AlignTop; Layout.topMargin: list.modelData.title === "To do" ? 3 : 8
                                implicitWidth: list.modelData.title === "To do" ? 15 : 6; implicitHeight: implicitWidth; radius: list.modelData.title === "To do" ? 4 : 3
                                color: list.modelData.title === "To do" ? "transparent" : list.modelData.title === "Decided" ? Theme.good : Qt.darker(Theme.lavender, Theme.dark ? 1 : 1.25)
                                border.width: list.modelData.title === "To do" ? 1.5 : 0; border.color: Theme.faint
                            }
                            Body {
                                font.pixelSize: 15; textFormat: item.modelData.term ? TextEdit.RichText : TextEdit.PlainText
                                readonly property string safe: item.modelData.text.replace(/&/g, "&amp;").replace(/</g, "&lt;")
                                text: item.modelData.term ? "<b>" + item.modelData.term.replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</b>&nbsp; " + safe : item.modelData.text
                            }
                        }
                    }
                }
            }
        }
    }
    Repeater {
        model: root.sheet.topics
        ColumnLayout {
            id: topic
            required property var modelData
            readonly property bool here: root.wanted !== "" && modelData.title === root.wanted
            function come() { if (here) root.found(topic) }
            onHereChanged: Qt.callLater(come)
            onYChanged: if (here) Qt.callLater(come)
            Component.onCompleted: if (here) Qt.callLater(come)
            Layout.fillWidth: true; Layout.topMargin: 24; spacing: 10
            RowLayout {
                Layout.fillWidth: true; spacing: 14
                Body { text: topic.modelData.title; textFormat: TextEdit.PlainText; font.family: Theme.serif; font.pixelSize: 25; font.weight: Font.Medium; Accessible.role: Accessible.Heading; Accessible.name: text }
                Text { visible: text !== ""; text: topic.modelData.at; font.family: Theme.sans; font.pixelSize: 13; font.features: ({ "tnum": 1 }); color: Theme.faint; Layout.alignment: Qt.AlignBaseline }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 22
                Body { text: hub.laidOut(topic.modelData.body, Theme.line); textFormat: TextEdit.RichText; Layout.alignment: Qt.AlignTop; Component.onCompleted: hub.narrowLists(textDocument) }
                Column {
                    visible: topic.modelData.slides.length > 0; spacing: 10; Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 196; Layout.topMargin: 4
                    Repeater {
                        model: topic.modelData.slides
                        AbstractButton {
                            id: shot
                            required property var modelData
                            width: 196; height: small.height + 2
                            Accessible.name: "Slide at " + modelData.at + ", show larger"
                            onClicked: { large.at = modelData.at; large.picture = modelData.picture; large.open() }
                            background: Rectangle { radius: 3; color: Theme.hover; border.width: shot.visualFocus ? 2 : 1; border.color: shot.visualFocus || shot.hovered ? Theme.ink : Theme.line }
                            contentItem: Item {
                                Image {
                                    id: small
                                    x: 1; y: 1; width: 194; height: status === Image.Ready ? width * implicitHeight / Math.max(1, implicitWidth) : 110
                                    source: shot.modelData.picture; sourceSize.width: 388 * Screen.devicePixelRatio; asynchronous: true; fillMode: Image.PreserveAspectFit
                                }
                            }
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                        }
                    }
                }
            }
        }
    }
    Popup {
        id: large
        property string picture
        property string at
        parent: Overlay.overlay; anchors.centerIn: parent; modal: true; padding: 0; focus: true
        width: Math.min(parent.width - 60, (parent.height - 60) * photo.ratio); height: width / photo.ratio
        background: Rectangle { color: Theme.raised; radius: 12; border.color: Theme.line }
        contentItem: Image {
            id: photo
            readonly property real ratio: status === Image.Ready ? implicitWidth / Math.max(1, implicitHeight) : 1.78
            source: large.picture; fillMode: Image.PreserveAspectFit; asynchronous: true; Accessible.role: Accessible.Graphic; Accessible.name: "Slide at " + large.at
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: large.close() }
        }
        Overlay.modal: Rectangle { color: "#99000000" }
    }
}

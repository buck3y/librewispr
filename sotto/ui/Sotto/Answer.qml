import QtQuick
import QtQuick.Layouts

// An answer with its sources, above Home's list. `v` is what asking.py says about it.
Rectangle {
    id: root
    property var v
    implicitHeight: body.implicitHeight + 36; radius: 16; color: Theme.raised; border.color: Theme.line
    component Words: Text { textFormat: Text.PlainText; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; Layout.fillWidth: true }
    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 20; rightMargin: 20; topMargin: 18 } spacing: 10
        TextEdit {
            objectName: "homeAnswer"
            visible: text !== ""; Layout.fillWidth: true; readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap; text: root.v.text
            font.family: Theme.sans; font.pixelSize: 17; color: Theme.ink; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
        }
        Words { visible: text !== ""; text: root.v.stage === "looking" && !root.v.sources.length ? "Looking\u2026" : root.v.stage === "looking" ? "Reading. " + root.v.note : root.v.note }
        ColumnLayout {
            visible: root.v.sources.length > 0; Layout.fillWidth: true; Layout.leftMargin: -8; Layout.rightMargin: -8; spacing: 2
            Repeater {
                model: root.v.sources
                Rectangle {
                    id: source
                    required property int index
                    required property var modelData
                    objectName: "homeSource" + index
                    activeFocusOnTab: true
                    Layout.fillWidth: true; implicitHeight: lines.implicitHeight + 14; radius: 10; color: over.hovered || activeFocus ? Theme.hover : "transparent"
                    Accessible.role: Accessible.Link; Accessible.name: modelData.label; Accessible.onPressAction: asking.open(false, index)
                    Keys.onReturnPressed: asking.open(false, index)
                    HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: asking.open(false, source.index) }
                    ColumnLayout {
                        id: lines
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8; topMargin: 7 } spacing: 2
                        Words { text: source.modelData.label; font.pixelSize: 13; font.weight: Font.DemiBold; font.underline: over.hovered; color: Theme.ink; wrapMode: Text.NoWrap; elide: Text.ElideRight }
                        Words { text: source.modelData.words; lineHeight: 1.25; maximumLineCount: root.v.text ? 2 : 4; elide: Text.ElideRight }
                    }
                }
            }
        }
        RowLayout {
            visible: root.v.stage === "done"; spacing: 12
            Words { text: (root.v.by ? root.v.by + ". " : "") + asking.searched; font.pixelSize: 13; color: Theme.faint }
            Btn { visible: root.v.more; text: "Add a model"; onClicked: hub.openPage("models") }
            Btn { visible: root.v.text !== ""; text: "Copy"; onClicked: { asking.copy(false); hub.toast("Copied") } }
        }
    }
}

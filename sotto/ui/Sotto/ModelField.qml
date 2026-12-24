import QtQuick
import QtQuick.Controls.Basic

// A model name: type it, or pick from what the server offers.
Field {
    id: root
    property var options: []
    property string value
    signal picked(string value)
    text: value
    rightPadding: 40
    onEditingFinished: if (text.trim() !== value) picked(text.trim())
    IconBtn { anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter } visible: root.options.length > 0; glyph: "down"; text: "Choose"; onClicked: menu.open() }
    Popup {
        id: menu
        y: root.height + 6; width: root.width; padding: 6; implicitHeight: Math.min(list.contentHeight + 12, 300)
        background: Rectangle { radius: 13; color: Theme.raised; border.color: Theme.line }
        contentItem: ListView {
            id: list
            clip: true; model: root.options; ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                id: item
                required property string modelData
                width: ListView.view.width; height: 34
                background: Rectangle { radius: 8; color: item.hovered ? Theme.hover : "transparent" }
                contentItem: Text { textFormat: Text.PlainText; text: item.modelData; font: root.font; color: Theme.ink; elide: Text.ElideMiddle; verticalAlignment: Text.AlignVCenter }
                onClicked: { menu.close(); root.picked(modelData) }
            }
        }
    }
}

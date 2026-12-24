import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    title: "Snippets"
    subtitle: "Say a short phrase and get the long version: a link, an address, a prompt you use all the time."
    Rectangle {
        Layout.fillWidth: true; Layout.bottomMargin: 20; implicitHeight: form.implicitHeight + 36; radius: 16; color: Theme.raised; border.color: Theme.line
        ColumnLayout {
            id: form
            anchors { fill: parent; margins: 18 } spacing: 10
            Field { id: trigger; Layout.fillWidth: true; placeholderText: "When I say, for example \"my calendar link\"" }
            ScrollView {
                Layout.fillWidth: true; Layout.preferredHeight: 92
                TextArea {
                    id: body
                    placeholderText: "Type this"; Accessible.name: placeholderText; wrapMode: TextEdit.Wrap; padding: 13; textFormat: TextEdit.PlainText
                    font.family: Theme.sans; font.pixelSize: 14; color: Theme.ink; placeholderTextColor: Theme.faint
                    selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
                    KeyNavigation.priority: KeyNavigation.BeforeItem; KeyNavigation.tab: save
                    background: Rectangle { radius: 11; color: Theme.well; border.color: body.activeFocus ? Theme.ink : Theme.line }
                }
            }
            Btn {
                id: save
                Layout.alignment: Qt.AlignRight; text: "Save snippet"; primary: true; enabled: trigger.text.trim() !== "" && body.text.trim() !== ""
                onClicked: { hub.addSnippet(trigger.text, body.text); trigger.clear(); body.clear() }
            }
        }
    }
    Repeater {
        model: hub.snippets
        Rectangle {
            id: row
            required property var modelData
            Layout.fillWidth: true; implicitHeight: col.implicitHeight + 26; radius: 12; color: over.hovered ? Theme.hover : "transparent"
            HoverHandler { id: over }
            Column {
                id: col
                x: 14; y: 13; width: parent.width - 108; spacing: 3
                Text { text: row.modelData.trigger; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink; width: parent.width; elide: Text.ElideRight }
                Text { text: row.modelData.text; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight }
            }
            Row {
                anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } opacity: over.hovered || children.some(b => b.visualFocus) ? 1 : 0
                IconBtn { glyph: "type"; text: "Edit"; onClicked: { trigger.text = row.modelData.trigger; body.text = row.modelData.text; body.forceActiveFocus() } }
                IconBtn { glyph: "trash"; text: "Delete"; onClicked: hub.deleteSnippet(row.modelData.id) }
            }
        }
    }
}

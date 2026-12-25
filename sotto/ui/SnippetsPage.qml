import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    id: page
    property int changing: 0  // the snippet that is in the form at the top
    function change(snippet) {
        changing = snippet ? snippet.id : 0; trigger.text = snippet ? snippet.trigger : ""; body.text = snippet ? snippet.text : ""
        if (snippet) { contentY = 0; body.forceActiveFocus() }
    }
    function back() { if (!changing) return false; change(null); return true }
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
                    selectionColor: Theme.accent; selectedTextColor: Theme.accentInk
                    KeyNavigation.priority: KeyNavigation.BeforeItem; KeyNavigation.tab: save
                    background: Rectangle { radius: 11; color: Theme.well; border.color: body.activeFocus ? Theme.ink : Theme.line }
                }
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight; spacing: 10
                Btn { visible: page.changing > 0; text: "Cancel"; onClicked: page.change(null) }
                Btn {
                    id: save
                    text: page.changing ? "Save changes" : "Save snippet"; primary: true; enabled: trigger.text.trim() !== "" && body.text.trim() !== ""
                    onClicked: { if (page.changing) hub.changeSnippet(page.changing, trigger.text, body.text); else hub.addSnippet(trigger.text, body.text); page.change(null) }
                }
            }
        }
    }
    Empty { visible: hub.snippets.length === 0; Layout.topMargin: 16; text: "What do you type every week?" }
    Repeater {
        model: hub.snippets
        Rectangle {
            id: row
            required property var modelData
            Layout.fillWidth: true; Layout.leftMargin: -14; Layout.rightMargin: -14; implicitHeight: col.implicitHeight + 26; radius: 12; color: over.hovered || page.changing === modelData.id ? Theme.hover : "transparent"
            HoverHandler { id: over }
            Column {
                id: col
                x: 14; y: 13; width: parent.width - 108; spacing: 3
                Text { textFormat: Text.PlainText; text: row.modelData.trigger; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink; width: parent.width; elide: Text.ElideRight }
                SaidShort { size: 14; text: row.modelData.text; width: parent.width; maximumLineCount: 3 }
            }
            Row {
                anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter } opacity: over.hovered || children.some(b => b.visualFocus) ? 1 : 0
                IconBtn { glyph: "pen"; text: "Edit"; onClicked: page.change(row.modelData) }
                IconBtn { glyph: "trash"; text: "Delete"; onClicked: { if (page.changing === row.modelData.id) page.change(null); hub.deleteSnippet(row.modelData.id) } }
            }
        }
    }
}

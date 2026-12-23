import QtQuick
import QtQuick.Layouts
import Sotto

Page {
    title: "Dictionary"
    subtitle: "Names and terms Sotto should always spell your way. If one keeps coming out wrong, add what it gets misheard as."
    RowLayout {
        Layout.fillWidth: true; Layout.bottomMargin: 18; spacing: 10
        function add() { if (word.text.trim()) { hub.addWord(word.text, sounds.text); word.clear(); sounds.clear(); word.forceActiveFocus() } }
        id: form
        Field { id: word; Layout.fillWidth: true; placeholderText: "Word or name"; onAccepted: form.add() }
        Field { id: sounds; Layout.fillWidth: true; placeholderText: "Misheard as (optional, comma separated)"; onAccepted: form.add() }
        Btn { text: "Add word"; primary: true; enabled: word.text.trim() !== ""; onClicked: form.add() }
    }
    Text { visible: hub.words.length === 0; Layout.topMargin: 30; Layout.alignment: Qt.AlignHCenter; text: "Add your first word above"; font.family: Theme.serif; font.pixelSize: 23; color: Theme.soft }
    Repeater {
        model: hub.words
        Rectangle {
            id: row
            required property var modelData
            Layout.fillWidth: true; implicitHeight: 48; radius: 12; color: over.hovered ? Theme.hover : "transparent"
            HoverHandler { id: over }
            RowLayout {
                anchors { fill: parent; leftMargin: 14; rightMargin: 8 } spacing: 12
                Text { text: row.modelData.word; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.Medium; color: Theme.ink }
                Text { text: row.modelData.sounds; font.family: Theme.sans; font.pixelSize: 14; color: Theme.faint; elide: Text.ElideRight; Layout.fillWidth: true }
                IconBtn { opacity: over.hovered || visualFocus ? 1 : 0; glyph: "trash"; text: "Delete"; onClicked: hub.deleteWord(row.modelData.id) }
            }
        }
    }
}

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    title: "Dictionary"
    subtitle: "Your names and terms. Sotto fixes anything that sounds like one of them, and picks up new ones as you talk."
    RowLayout {
        Layout.fillWidth: true; Layout.bottomMargin: 18; spacing: 10
        function add() { if (word.text.trim()) { hub.addWord(word.text, sounds.text); word.clear(); sounds.clear(); word.forceActiveFocus() } }
        id: form
        Field { id: word; Layout.fillWidth: true; placeholderText: "Word or name"; onAccepted: form.add() }
        Field { id: sounds; Layout.fillWidth: true; placeholderText: "Misheard as (optional, comma separated)"; onAccepted: form.add() }
        Btn { text: "Add word"; primary: true; enabled: word.text.trim() !== ""; onClicked: form.add() }
    }
    Text { visible: hub.words.length === 0; Layout.topMargin: 30; Layout.alignment: Qt.AlignHCenter; text: "Add your first word above"; font.family: Theme.serif; font.pixelSize: 23; color: Theme.soft }
    component Words: ColumnLayout {
        id: group
        property string heading
        property var words: []
        visible: words.length > 0; Layout.fillWidth: true; Layout.bottomMargin: 18; spacing: 0
        Text { text: group.heading; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.faint; Layout.bottomMargin: 6 }
        Repeater {
            model: group.words
            Rectangle {
                id: row
                required property var modelData
                Layout.fillWidth: true; implicitHeight: 44; radius: 12; color: over.hovered ? Theme.hover : "transparent"
                HoverHandler { id: over }
                RowLayout {
                    anchors { fill: parent; leftMargin: 14; rightMargin: 8 } spacing: 12
                    Text { text: row.modelData.word; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.Medium; color: Theme.ink }
                    Text { text: row.modelData.sounds; font.family: Theme.sans; font.pixelSize: 14; color: Theme.faint; elide: Text.ElideRight; Layout.fillWidth: true }
                    Text { visible: row.modelData.uses > 0 && row.modelData.source !== "notes"; text: "said " + row.modelData.uses + (row.modelData.uses === 1 ? " time" : " times"); font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                    IconBtn { opacity: over.hovered || visualFocus ? 1 : 0; glyph: "trash"; text: row.modelData.source === "you" ? "Delete" : "Delete, and don't learn it again"; onClicked: hub.deleteWord(row.modelData.id) }
                }
            }
        }
    }
    Words { heading: "Added by you"; words: hub.words.filter(w => w.source === "you") }
    Words { heading: "Learned from your corrections"; words: hub.words.filter(w => w.source === "fixed") }
    Words { heading: "Learned from how you talk"; words: hub.words.filter(w => w.source === "used") }
    Words { heading: "Learned from your notes"; words: hub.words.filter(w => w.source === "notes") }
    Card {
        Layout.topMargin: 6
        RowLayout {
            spacing: 14
            ColumnLayout {
                spacing: 3
                Text { text: "Learn from your notes"; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; text: hub.jobs.study && hub.jobs.study.error ? hub.jobs.study.error : "Choose a folder of your own writing and Sotto picks out the names and jargon you use. It's read on this computer, and only the words are kept." }
            }
            Btn { text: hub.jobs.study && !hub.jobs.study.error ? "Reading" : "Choose folder"; enabled: text !== "Reading"; onClicked: hub.studyFolder() }
        }
    }
    Card {
        Layout.topMargin: 10
        ColumnLayout {
            id: bringing; objectName: "bringing"
            property bool open: false
            property string found: ""
            spacing: 12
            RowLayout {
                spacing: 14
                ColumnLayout {
                    spacing: 3
                    Text { text: "Bring your words from another app"; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; text: "Paste a list or choose a CSV, in any layout. Words go here, and longer replacements become snippets. Yours can leave the same way." }
                }
                Btn { visible: !bringing.open; text: "Save mine"; enabled: hub.words.length + hub.snippets.length > 0; onClicked: hub.saveList() }
                Btn { visible: !bringing.open; text: "Bring a list"; onClicked: { bringing.open = true; list.forceActiveFocus() } }
            }
            ScrollView {
                visible: bringing.open; Layout.fillWidth: true; Layout.preferredHeight: 128
                TextArea {
                    id: list
                    Accessible.name: "Your list"; placeholderText: "Priya\nKubernetes\nbtw -> by the way"; wrapMode: TextEdit.Wrap; padding: 13; textFormat: TextEdit.PlainText
                    font.family: Theme.sans; font.pixelSize: 14; color: Theme.ink; placeholderTextColor: Theme.faint; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
                    onTextChanged: bringing.found = hub.lookOver(text)
                    KeyNavigation.priority: KeyNavigation.BeforeItem; KeyNavigation.tab: file
                    background: Rectangle { radius: 11; color: Theme.well; border.color: list.activeFocus ? Theme.ink : Theme.line }
                }
            }
            RowLayout {
                visible: bringing.open; spacing: 10
                Btn { id: file; text: "Choose a file"; onClicked: { const t = hub.readList(); if (t) list.text = t } }
                Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; text: bringing.found ? "Found " + bringing.found : list.text.trim() ? "No words in this yet" : "" }
                Btn { text: "Cancel"; onClicked: { list.clear(); bringing.open = false } }
                Btn { text: "Add them"; primary: true; enabled: bringing.found !== ""; onClicked: { hub.bringList(list.text); list.clear(); bringing.open = false } }
            }
        }
    }
}

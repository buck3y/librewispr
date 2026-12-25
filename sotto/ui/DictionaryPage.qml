import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    id: page
    // What was learned since the last visit is marked as new, once.
    property int seen: -1
    property bool saying: false  // the words are being said aloud, in place of the form
    property int changing: 0     // the word that is in the form at the top
    function change(entry) {
        changing = entry ? entry.id : 0; word.text = entry ? entry.word : ""; sounds.text = entry ? entry.sounds : ""
        if (entry) { saying = false; contentY = 0; word.forceActiveFocus() }
    }
    // Many words: a field to find one.
    readonly property string wanted: search.visible ? search.text.trim().toLowerCase() : ""
    readonly property var shown: wanted ? hub.words.filter(w => (w.word + "\n" + w.sounds).toLowerCase().includes(wanted)) : hub.words
    readonly property var habits: wanted ? hub.habits.filter(h => (h.from + "\n" + h.to).toLowerCase().includes(wanted)) : hub.habits
    function find() { if (!search.visible) return false; search.forceActiveFocus(); search.selectAll(); return true }
    function back() {
        if (saying) saying = false; else if (changing) change(null); else if (search.text) search.clear(); else return false
        return true
    }
    Component.onCompleted: {
        const newest = hub.words.reduce((most, w) => Math.max(most, w.id), 0)
        seen = hub.settings.dictionary_seen < 0 ? newest : hub.settings.dictionary_seen
        if (newest !== hub.settings.dictionary_seen) hub.set("dictionary_seen", newest)
    }
    title: "Dictionary"
    subtitle: "Your names and terms. LibreWispr fixes anything that sounds like one of them, and picks up new ones as you talk."
    RowLayout {
        visible: !page.saying; Layout.fillWidth: true; Layout.bottomMargin: 18; spacing: 10
        function add() {
            if (!word.text.trim()) return
            if (page.changing) hub.changeWord(page.changing, word.text, sounds.text); else hub.addWord(word.text, sounds.text)
            page.change(null); word.forceActiveFocus()
        }
        id: form
        Field { id: word; Layout.fillWidth: true; Layout.preferredWidth: 2; placeholderText: "Word or name"; onAccepted: form.add() }
        Field { id: sounds; Layout.fillWidth: true; Layout.preferredWidth: 3; placeholderText: width > 300 ? "Misheard as (optional, comma separated)" : "Misheard as (optional)"; onAccepted: form.add() }
        Btn { visible: page.changing > 0; text: "Cancel"; onClicked: page.change(null) }
        Btn { text: page.changing ? "Save" : "Add word"; primary: true; enabled: word.text.trim() !== ""; onClicked: form.add() }
    }
    Text {
        visible: !page.saying && hub.server.ok; Layout.topMargin: -6; Layout.bottomMargin: 24; Layout.fillWidth: true; wrapMode: Text.Wrap
        textFormat: Text.StyledText; linkColor: Theme.ink; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft
        text: "Does a word keep coming out wrong? <a href='say'>Say it once</a>, and LibreWispr remembers what it heard."
        onLinkActivated: page.saying = true
        activeFocusOnTab: true; Accessible.role: Accessible.Link; Accessible.name: "Say your words once"; Keys.onReturnPressed: page.saying = true; Accessible.onPressAction: page.saying = true
        Rectangle { visible: parent.activeFocus; anchors { fill: parent; margins: -4 } radius: 7; color: "transparent"; border.color: Theme.ink }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
    Loader { id: lesson; active: page.saying; visible: active; Layout.fillWidth: true; Layout.bottomMargin: 14; sourceComponent: SayWords { withName: false } }
    Btn { visible: page.saying; Layout.bottomMargin: 24; text: lesson.item && lesson.item.typed && !lesson.item.said ? "Add them without saying them" : "Done"; primary: lesson.item !== null && lesson.item.said; onClicked: { if (lesson.item.typed) hub.teach.save(); page.saying = false } }
    Field { id: search; objectName: "searchWords"; visible: hub.words.length >= 15 && !page.saying; Layout.fillWidth: true; Layout.bottomMargin: 18; icon: "search"; placeholderText: "Search your words" }
    Empty { visible: hub.words.length === 0; Layout.topMargin: 16; Layout.bottomMargin: 24; text: "Add your first word above" }
    Empty { visible: page.wanted !== "" && page.shown.length + page.habits.length === 0; Layout.topMargin: 10; Layout.bottomMargin: 30; text: "No word like that" }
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
                Layout.fillWidth: true; Layout.leftMargin: -14; Layout.rightMargin: -14; implicitHeight: 44; radius: 12; color: over.hovered || page.changing === modelData.id ? Theme.hover : "transparent"
                HoverHandler { id: over }
                RowLayout {
                    anchors { fill: parent; leftMargin: 14; rightMargin: 14 } spacing: 12
                    Text { textFormat: Text.PlainText; text: row.modelData.word; elide: Text.ElideRight; Layout.maximumWidth: row.width * 0.55; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.Medium; color: Theme.ink }
                    Rectangle {
                        visible: row.modelData.source !== "you" && row.modelData.id > page.seen; implicitWidth: fresh.implicitWidth + 14; implicitHeight: 20; radius: 10; color: Theme.accent
                        Text { id: fresh; anchors.centerIn: parent; text: "new"; font.family: Theme.sans; font.pixelSize: 12; font.weight: Font.DemiBold; color: Theme.accentInk }
                    }
                    Text { textFormat: Text.PlainText; text: row.modelData.sounds ? "also heard as " + row.modelData.sounds : ""; font.family: Theme.sans; font.pixelSize: 14; color: Theme.dim(over.hovered); elide: Text.ElideRight; Layout.fillWidth: true }
                    Item {  // how often it was said, and in the same place what can be done with it
                        implicitWidth: Math.max(count.implicitWidth, 56); implicitHeight: 32
                        Text { id: count; visible: !tools.opacity && row.modelData.uses > 0 && row.modelData.source !== "notes"; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: "said " + row.modelData.uses + (row.modelData.uses === 1 ? " time" : " times"); font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                        Row {
                            id: tools
                            anchors { right: parent.right; rightMargin: -8 } opacity: over.hovered || children.some(b => b.visualFocus) ? 1 : 0
                            IconBtn { glyph: "pen"; text: "Edit"; onClicked: page.change(row.modelData) }
                            IconBtn { glyph: "trash"; text: row.modelData.source === "you" ? "Delete" : "Delete, and don't learn it again"; onClicked: { if (page.changing === row.modelData.id) page.change(null); hub.deleteWord(row.modelData.id) } }
                        }
                    }
                }
            }
        }
    }
    Words { heading: "Added by you"; words: page.shown.filter(w => w.source === "you") }
    Words { heading: "Learned from your corrections"; words: page.shown.filter(w => w.source === "fixed") }
    Words { heading: "Learned from how you talk"; words: page.shown.filter(w => w.source === "used") }
    Words { heading: "Learned from your notes"; words: page.shown.filter(w => w.source === "notes") }
    ColumnLayout {
        visible: page.habits.length > 0; Layout.fillWidth: true; Layout.bottomMargin: 18; spacing: 0
        Text { text: "How you like things written, learned overnight"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.faint; Layout.bottomMargin: 6 }
        HabitList { habits: page.habits }
    }
    Card {
        Layout.topMargin: 6
        RowLayout {
            spacing: 14
            ColumnLayout {
                spacing: 5
                Text { text: "Learn from your notes"; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                Detail { text: hub.jobs.study && hub.jobs.study.error ? hub.jobs.study.error : "Choose a folder of your own writing and LibreWispr picks out the names and jargon you use. It's read on this computer, and only the words are kept." }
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
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; text: "Paste a list or choose a file: a CSV in any layout, or the files you once made for Wispr Flow. Words go here, and longer replacements become snippets. Yours can leave the same way." }
                }
                Btn { visible: !bringing.open; text: "Save mine"; enabled: hub.words.length + hub.snippets.length > 0; onClicked: hub.saveList() }
                Btn { visible: !bringing.open; text: "Bring a list"; onClicked: { bringing.open = true; list.forceActiveFocus() } }
            }
            ScrollView {
                visible: bringing.open; Layout.fillWidth: true; Layout.preferredHeight: 128
                TextArea {
                    id: list
                    Accessible.name: "Your list"; placeholderText: "Priya\nKubernetes\nbtw -> by the way"; wrapMode: TextEdit.Wrap; padding: 13; textFormat: TextEdit.PlainText
                    font.family: Theme.sans; font.pixelSize: 14; color: Theme.ink; placeholderTextColor: Theme.faint; selectionColor: Theme.accent; selectedTextColor: Theme.accentInk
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

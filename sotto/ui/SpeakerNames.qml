import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

// The names of the people in a recording: a yes or no to one that somebody was called by, and the box to type one in.
ColumnLayout {
    id: root
    property int note
    property var speakers: []
    readonly property var asks: speakers.filter(s => s.maybe)
    readonly property string all: speakers.length < 2 ? "" : speakers.slice(0, -1).map(s => s.name).join(", ") + " and " + speakers[speakers.length - 1].name
    function change(voice, item) {
        const s = speakers.find(s => s.voice === voice), at = item.mapToItem(root, 0, item.height + 6)
        box.voice = voice; box.was = s.name; name.text = s.named ? s.name : s.maybe
        box.x = at.x; box.y = at.y; box.open(); name.forceActiveFocus(); name.selectAll()
    }
    spacing: 8
    Repeater {
        model: root.asks
        RowLayout {
            id: ask
            required property var modelData
            required property int index
            Layout.bottomMargin: index === root.asks.length - 1 ? 22 : 0; spacing: 8
            Text { text: "Is " + ask.modelData.name + " " + ask.modelData.maybe + "?"; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 15; color: Theme.ink; Layout.rightMargin: 6 }
            Btn { text: "Yes"; Accessible.name: "Yes, it's " + ask.modelData.maybe; onClicked: notes.nameSpeaker(root.note, ask.modelData.voice, ask.modelData.maybe) }
            Btn { text: "No"; Accessible.name: "No, it isn't " + ask.modelData.maybe; onClicked: notes.nameSpeaker(root.note, ask.modelData.voice, "") }
        }
    }
    // Not in the transcript itself, which is drawn anew with every sentence while it records.
    Popup {
        id: box
        property string voice
        property string was
        width: 330; padding: 16; margins: 12; focus: true
        background: Rectangle { radius: 16; color: Theme.raised; border.color: Theme.line }
        contentItem: ColumnLayout {
            spacing: 10
            RowLayout {
                spacing: 8
                Field { id: name; Layout.fillWidth: true; placeholderText: box.was; label: "Name of " + box.was; maximumLength: 60; onAccepted: save.click() }
                Btn { id: save; primary: true; text: "Save"; onClicked: { box.close(); notes.nameSpeaker(root.note, box.voice, name.text) } }
            }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "Changes everywhere in this recording, and only here."; font.family: Theme.sans; font.pixelSize: 13; color: Theme.soft }
        }
    }
}

import QtQuick
import QtQuick.Layouts
import Sotto

// Who talks in a recording. Click a name to change it everywhere; a name that somebody was called by waits for a yes.
Flow {
    id: root
    property int note
    property var speakers: []
    readonly property string now: JSON.stringify(speakers)  // while it records, the same list arrives again and again: don't disturb somebody who is typing a name
    visible: speakers.length > 0; spacing: 8
    Repeater {
        model: JSON.parse(root.now)
        Row {
            id: one
            required property var modelData
            property bool typing: false
            function done(name) { typing = false; notes.nameSpeaker(root.note, modelData.voice, name) }
            spacing: 4; rightPadding: modelData.maybe ? 10 : 0
            Btn { visible: !one.typing; text: one.modelData.name; Accessible.name: "Rename " + text; onClicked: { one.typing = true; box.forceActiveFocus(); box.selectAll() } }
            Field {
                id: box
                visible: one.typing; width: 170; placeholderText: "Name"; label: "Name of " + one.modelData.name; text: one.modelData.named ? one.modelData.name : one.modelData.maybe
                onAccepted: one.done(text)
                onActiveFocusChanged: if (!activeFocus && one.typing) { if (modified()) one.done(text); else one.typing = false }
                Keys.onEscapePressed: { text = one.modelData.named ? one.modelData.name : ""; one.typing = false }
                function modified() { return text !== (one.modelData.named ? one.modelData.name : one.modelData.maybe) }
            }
            Btn { visible: one.modelData.maybe !== "" && !one.typing; primary: true; text: "It's " + one.modelData.maybe; onClicked: one.done(one.modelData.maybe) }
            IconBtn { visible: one.modelData.maybe !== "" && !one.typing; anchors.verticalCenter: parent.verticalCenter; glyph: "x"; text: "It isn't " + one.modelData.maybe; onClicked: one.done("") }
        }
    }
}

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    id: page
    property int tab: 0
    readonly property var kinds: [
        { key: "chat", name: "Personal chat", apps: "Discord, Telegram, Signal, WhatsApp",
          samples: ["Hey, are you free for lunch tomorrow? Let's do 12 if that works for you.", "Hey, are you free for lunch tomorrow? Let's do 12 if that works for you", "hey are you free for lunch tomorrow? let's do 12 if that works for you"] },
        { key: "work", name: "Work chat", apps: "Slack, Teams, Linear",
          samples: ["Hi, if you're free, let's chat about the great results.", "Hi, if you're free let's chat about the great results", "hi if you're free let's chat about the great results"] },
        { key: "email", name: "Email", apps: "Gmail, Outlook, Thunderbird",
          samples: ["Hi Alex,\n\nIt was great talking with you today. Looking forward to our next chat.", "Hi Alex,\n\nIt was great talking with you today, looking forward to our next chat.", "hi alex\n\ngreat talking with you today, looking forward to our next chat"] },
        { key: "prompts", name: "Terminal and AI", apps: "Terminals, code editors, Claude, ChatGPT",
          samples: ["Refactor config.py so the parser is separate from the loader. Then run the tests.", "Refactor config.py so the parser is separate from the loader, then run the tests", "refactor config.py so the parser is separate from the loader then run the tests"] },
        { key: "other", name: "Everything else", apps: "Documents, notes and any other app",
          samples: ["So far, I'm enjoying the new workout routine. I'm excited for tomorrow's session.", "So far I'm enjoying the new workout routine. Excited for tomorrow's session", "so far i'm enjoying the new workout routine, excited for tomorrow's session"] }
    ]
    readonly property var kind: kinds[tab]
    title: "Style"
    subtitle: "You don't talk to friends the way you write email. Pick how your words should look in each kind of app."
    Flow {
        Layout.fillWidth: true; spacing: 6
        Repeater {
            model: page.kinds
            AbstractButton {
                id: tabBtn
                required property var modelData
                required property int index
                implicitHeight: 34; implicitWidth: t.implicitWidth + 28; onClicked: page.tab = index
                background: Rectangle { radius: 17; color: page.tab === tabBtn.index ? Theme.ink : tabBtn.hovered ? Theme.hover : "transparent"; border.color: page.tab === tabBtn.index ? Theme.ink : Theme.line }
                contentItem: Text { id: t; text: tabBtn.modelData.name; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.Medium; color: page.tab === tabBtn.index ? Theme.paper : Theme.soft; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
    Text { text: "Used in " + page.kind.apps; font.family: Theme.sans; font.pixelSize: 14; color: Theme.faint; Layout.topMargin: 16; Layout.bottomMargin: 14 }
    RowLayout {
        Layout.fillWidth: true; spacing: 14
        Repeater {
            model: [["formal", "Formal", "Full punctuation"], ["casual", "Casual", "Lighter punctuation"], ["very_casual", "very casual", "no caps, barely any punctuation"]]
            AbstractButton {
                id: card
                required property var modelData
                required property int index
                readonly property bool on: hub.settings.styles[page.kind.key] === modelData[0]
                Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: 268; padding: 12
                onClicked: hub.setStyle(page.kind.key, modelData[0])
                Accessible.name: modelData[1]
                background: Rectangle {
                    radius: 18; color: Theme.raised; border.width: card.on ? 2 : 1; border.color: card.on ? Theme.ink : card.hovered ? Theme.faint : Theme.line
                    Rectangle { visible: card.on; anchors { right: parent.right; top: parent.top; margins: 14 } width: 24; height: 24; radius: 12; color: Theme.lavender; Icon { anchors.centerIn: parent; name: "check"; size: 13; stroke: 2.6; color: Theme.lavenderInk } }
                }
                contentItem: Item {
                    Text { id: head; x: 6; y: 2; text: card.modelData[1]; font.family: Theme.serif; font.pixelSize: 29; color: Theme.ink }
                    Text { id: sub; x: 6; anchors.top: head.bottom; anchors.topMargin: 2; width: parent.width - 16; wrapMode: Text.Wrap; text: card.modelData[2]; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 0 } height: Math.min(sample.implicitHeight + 28, 176); radius: 14; color: card.on ? Theme.lavender : Theme.hover; clip: true
                        Behavior on color { ColorAnimation { duration: Theme.quick } }
                        Text { id: sample; x: 14; y: 14; width: parent.width - 28; wrapMode: Text.Wrap; lineHeight: 1.3; text: page.kind.samples[card.index]; font.family: Theme.sans; font.pixelSize: 14; color: card.on ? Theme.lavenderInk : Theme.ink }
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
    Text { Layout.topMargin: 24; Layout.bottomMargin: 6; text: "Anything else for " + page.kind.name.toLowerCase() + "?"; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
    Field {
        Layout.fillWidth: true; text: hub.settings.style_notes[page.kind.key] ?? ""
        placeholderText: ({ email: "For example: start with Hi and sign off with Best, Sam", prompts: "For example: put file names and commands on their own line" })[page.kind.key] ?? "For example: use British spelling, and never use exclamation marks"
        onEditingFinished: if (text.trim() !== (hub.settings.style_notes[page.kind.key] ?? "")) hub.setStyleNote(page.kind.key, text)
    }
    Text {
        visible: hub.settings.llm_source === "builtin"; Layout.fillWidth: true; Layout.topMargin: 8; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 13; color: Theme.soft
        text: "The clean-up model on this computer can't follow this. It needs a larger one, such as Ollama or your own server. You can add that on the Models page."
    }
}

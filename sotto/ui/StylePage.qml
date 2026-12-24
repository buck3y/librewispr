import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    id: page
    property int tab: 0
    readonly property var kinds: [
        { key: "chat", name: "Personal chat", apps: "Discord, Telegram, Signal, WhatsApp",
          samples: ["I'm running about ten minutes late, sorry. Could you order me a coffee if you get there first?", "I'm running about ten minutes late, sorry. Could you order me a coffee if you get there first?", "running about ten minutes late, sorry. could you order me a coffee if you get there first?"] },
        { key: "work", name: "Work chat", apps: "Slack, Teams, Linear",
          samples: ["The export is fixed and live. Please check it with your own file, and tell me if any columns are missing.", "The export is fixed and live. Check it with your own file and tell me if any columns are missing", "the export is fixed and live, check it with your own file and tell me if any columns are missing"] },
        { key: "email", name: "Email", apps: "Gmail, Outlook, Thunderbird",
          samples: ["Dear Priya,\n\nThank you for the samples. We would like to order the blue ones. I will confirm the number on Monday.", "Hi Priya,\n\nThanks for the samples. We'd like to order the blue ones, I'll confirm the number on Monday.", "hi priya\n\nthanks for the samples, we'd like the blue ones. i'll confirm the number on monday"] },
        { key: "prompts", name: "Terminal and AI", apps: "Terminals, code editors, Claude, ChatGPT",
          samples: ["The import fails when a row is empty. Add a test for that first, then fix it in reader.py.", "The import fails when a row is empty. Add a test for that first, then fix it in reader.py", "the import fails when a row is empty, add a test for that first then fix it in reader.py"] },
        { key: "other", name: "Everything else", apps: "Documents, notes and any other app",
          samples: ["The tomatoes did better this year. I think it was the extra compost, and moving them away from the wall.", "The tomatoes did better this year. I think it was the extra compost and moving them away from the wall", "the tomatoes did better this year, i think it was the extra compost and moving them away from the wall"] }
    ]
    readonly property var kind: kinds[tab]
    title: "Style"
    subtitle: "Choose how your words are written in each kind of app."
    Flow {
        Layout.fillWidth: true; spacing: 6
        Repeater {
            model: page.kinds
            AbstractButton {
                id: tabBtn
                required property var modelData
                required property int index
                implicitHeight: 34; implicitWidth: t.implicitWidth + 28; onClicked: page.tab = index
                Keys.onReturnPressed: click()
                Accessible.name: modelData.name
                background: Rectangle { radius: 17; color: page.tab === tabBtn.index ? Theme.ink : tabBtn.hovered ? Theme.hover : "transparent"; border.width: tabBtn.visualFocus ? 2 : 1; border.color: page.tab === tabBtn.index || tabBtn.visualFocus ? Theme.ink : Theme.line }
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
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1; padding: 12
                implicitHeight: Math.max(268, sub.y + sub.height + sample.implicitHeight + 28 + 38)
                onClicked: hub.setStyle(page.kind.key, modelData[0])
                Keys.onReturnPressed: click()
                Accessible.name: modelData[1]
                background: Rectangle {
                    radius: 18; color: Theme.raised; border.width: card.visualFocus ? 3 : card.on ? 2 : 1; border.color: card.on || card.visualFocus ? Theme.ink : card.hovered ? Theme.faint : Theme.line
                    Rectangle { visible: card.on; anchors { right: parent.right; top: parent.top; margins: 14 } width: 24; height: 24; radius: 12; color: Theme.lavender; Icon { anchors.centerIn: parent; name: "check"; size: 13; stroke: 2.6; color: Theme.lavenderInk } }
                }
                contentItem: Item {
                    Text { id: head; x: 6; y: 2; text: card.modelData[1]; font.family: Theme.serif; font.pixelSize: 29; color: Theme.ink }
                    Text { id: sub; x: 6; anchors.top: head.bottom; anchors.topMargin: 2; width: parent.width - 16; wrapMode: Text.Wrap; text: card.modelData[2]; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 0 } height: sample.implicitHeight + 28; radius: 14; color: card.on ? Theme.lavender : Theme.hover
                        Behavior on color { ColorAnimation { duration: Theme.quick } }
                        Text { id: sample; x: 14; y: 14; width: parent.width - 28; wrapMode: Text.Wrap; lineHeight: 1.3; text: page.kind.samples[card.index]; font.family: Theme.sans; font.pixelSize: 14; color: card.on ? Theme.lavenderInk : Theme.ink }
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
    Text { Layout.topMargin: 24; Layout.bottomMargin: 6; text: "Anything else to keep in mind?"; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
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

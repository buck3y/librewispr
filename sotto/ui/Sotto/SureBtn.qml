import QtQuick

// A button for what can't be undone. The first click only asks, and the yes has to be a click of its own: the rest of a double click or a key that is held down isn't one.
// Without an answer it goes back by itself, and also when it's about something else now.
Btn {
    id: root
    property string what
    property string ask
    property var about
    property bool sure: false
    signal confirmed()
    text: sure ? ask : what
    onAboutChanged: sure = false
    onEnabledChanged: sure = false
    onClicked: if (calm.running) calm.restart(); else if (sure) { sure = false; confirmed() } else { sure = true; calm.restart() }
    Timer { id: calm; interval: 600 }
    Timer { running: root.sure; interval: 6000; onTriggered: root.sure = false }
}

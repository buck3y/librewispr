import QtQuick

// What was heard, with the words that were dropped crossed out. It goes below the clean sentence, which stays as it is.
Said {
    id: root
    property string heard
    property string wrote
    property real pen: 1                  // how thick the line is
    property color faded: Theme.soft      // the words that were dropped, and the line
    readonly property var groups: hub.dropped(heard, wrote) ?? []  // [[from, to]]
    readonly property bool comparable: hub.dropped(heard, wrote) !== null
    property real done: groups.length     // how many are crossed out so far
    property var lines: []
    text: heard; color: Theme.soft
    Accessible.role: Accessible.StaticText; Accessible.name: "You said: " + heard + " LibreWispr wrote: " + wrote

    function draw() { drawing.restart() }
    SequentialAnimation {
        id: drawing
        PropertyAction { target: root; property: "done"; value: 0 }
        PauseAnimation { duration: Theme.ms(400) }
        NumberAnimation { target: root; property: "done"; to: root.groups.length; duration: Theme.ms(Math.min(700, 240 * root.groups.length)) }
    }

    // One line for each stretch on each row of text: { group, x, y, width, before: how much of the group came on earlier rows, whole }
    function measure() {
        const out = []
        groups.forEach((g, n) => {
            const rows = []
            let from = positionToRectangle(g[0]), last = from
            for (let p = g[0] + 1; p <= g[1]; p++) {
                const r = positionToRectangle(p)
                if (r.y !== from.y) { rows.push({ at: from, width: last.x - from.x }); from = r }
                last = r
            }
            rows.push({ at: from, width: last.x - from.x })
            const whole = rows.reduce((sum, r) => sum + r.width, 0)
            let before = 0
            for (const r of rows) { out.push({ group: n, x: r.at.x, y: Math.round(r.at.y + r.at.height * 0.56), width: r.width, before, whole }); before += r.width }
        })
        lines = out
    }
    function mark() { hub.fade(textDocument, groups, faded); measure() }
    onHeardChanged: Qt.callLater(mark)  // later, when the text and the comparison are both the new ones
    onWroteChanged: Qt.callLater(mark)
    onContentSizeChanged: Qt.callLater(measure)
    onWidthChanged: Qt.callLater(measure)
    Repeater {
        model: root.lines
        Rectangle {
            required property var modelData
            z: -1; x: modelData.x; y: modelData.y; height: root.pen; color: root.faded
            width: Math.max(0, Math.min(modelData.width, (root.done - modelData.group) * modelData.whole - modelData.before))
        }
    }
}

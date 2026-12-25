import QtQuick

// Deletes a row. The next one then moves under the mouse, and the second half of a double click isn't meant for it.
IconBtn {
    signal binned()
    glyph: "trash"; text: "Delete"
    onClicked: { const now = Date.now(); if (now - Theme.binned < 400) return; Theme.binned = now; binned() }
}

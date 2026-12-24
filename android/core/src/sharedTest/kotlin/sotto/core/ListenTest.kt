package sotto.core

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

/** Cutting at pauses. */
class ListenTest {
    /** A hum that comes and goes like syllables stands in for a voice, and hiss for the room. */
    private fun sound(vararg stretches: Pair<Double, Boolean>): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        var seed = 1
        var t = 0
        for ((seconds, voice) in stretches) repeat((seconds * 50).toInt() * CHUNK / 2) {
            seed = seed * 1103515245 + 12345
            val v = (seed shr 16) % 20 + if (voice) (8000 * sin(2 * PI * 220 * t / RATE) * (0.02 + abs(sin(2 * PI * 2 * t / RATE)))).toInt() else 0
            t++
            out.write(v and 255)
            out.write(v shr 8)
        }
        return out.toByteArray()
    }

    private fun listen(pcm: ByteArray): Pair<List<ByteArray>, ByteArray> {
        val segments = ArrayList<ByteArray>()
        val l = Listener({ segments += it })
        for (at in 0..pcm.size - CHUNK step CHUNK) l.feed(pcm.copyOfRange(at, at + CHUNK))
        return segments to l.rest()
    }

    @Test fun segmentsEndAtShorterPausesAsTheyGrow() { // tests/test_text.py
        val needed = listOf(5.0, 13.0, 18.0, 40.0).map(Listener::pauseNeeded)
        assertEquals(needed.sortedDescending(), needed)
        assertEquals(Double.POSITIVE_INFINITY, needed[0], 0.0)
    }

    @Test fun aLongDictationIsCutInItsPausesAndNothingIsLost() {
        val pcm = sound(0.3 to false, 13.0 to true, 0.8 to false, 16.0 to true, 0.5 to false, 6.0 to true, 0.4 to false)
        val (segments, rest) = listen(pcm)
        assertEquals(2, segments.size)
        assertArrayEquals(pcm, (segments + rest).reduce(ByteArray::plus))
        // The cuts fall inside the pauses, away from the voice.
        assertEquals(13.6, seconds(segments[0].size), 0.05)
        assertEquals(30.3, seconds(segments[0].size + segments[1].size), 0.1)
    }

    @Test fun aShortDictationStaysWhole() {
        val pcm = sound(0.3 to false, 4.0 to true, 2.0 to false, 4.0 to true)
        val (segments, rest) = listen(pcm)
        assertTrue(segments.isEmpty())
        assertArrayEquals(pcm, rest)
    }

    @Test fun someoneWhoNeverPausesIsCutWithinAMinute() {
        val pcm = sound(150.0 to true)
        val (segments, rest) = listen(pcm)
        assertTrue(segments.size >= 2 && (segments + rest).all { seconds(it.size) <= 60.1 })
        assertArrayEquals(pcm, (segments + rest).reduce(ByteArray::plus))
    }

    @Test fun recordingsAreCutTheSameWay() {
        val pcm = sound(20.0 to true, 0.7 to false, 20.0 to true, 0.7 to false, 20.0 to true) + byteArrayOf(1, 2, 3)
        val parts = split(pcm)
        assertEquals(3, parts.size)
        assertArrayEquals(pcm, parts.reduce(ByteArray::plus))
        assertEquals(1, split(pcm.copyOf(40 * BYTES_PER_SECOND)).size)
        assertEquals(0, split(ByteArray(0)).single().size)
    }

    @Test fun itNoticesAVoiceAndAMutedMicrophone() {
        val quiet = Listener({})
        repeat(100) { quiet.feed(ByteArray(CHUNK)) }
        assertTrue(quiet.muted)
        assertFalse(quiet.spoke)
        val room = Listener({})
        val hiss = sound(2.0 to false)
        for (at in hiss.indices step CHUNK) room.feed(hiss.copyOfRange(at, at + CHUNK))
        assertFalse(room.muted || room.spoke)
        val voice = sound(1.0 to true)
        for (at in voice.indices step CHUNK) room.feed(voice.copyOfRange(at, at + CHUNK))
        assertTrue(room.spoke)
    }

    @Test fun theWaveformFollowsTheVoice() {
        val seen = ArrayList<FloatArray>()
        val l = Listener({}, { seen += it })
        val pcm = sound(1.0 to true, 1.0 to false)
        for (at in pcm.indices step CHUNK) l.feed(pcm.copyOfRange(at, at + CHUNK))
        assertEquals(50, seen.size)
        assertTrue(seen.all { it.size == BANDS && it.all { v -> v in 0f..1f } })
        assertEquals(1f, seen.subList(5, 25).maxOf { it.max() }, 0.01f)
        assertTrue(seen[45].max() < 0.1f)
    }

    @Test fun soundFilesSurviveTheRoundTrip() {
        val pcm = sound(0.5 to true)
        assertArrayEquals(pcm, pcmOf(wav(pcm)))
        assertArrayEquals(pcm.copyOf(100), pcmOf(wav(pcm).copyOf(144))) // cut short
        assertNull(pcmOf(ByteArray(3)))
        assertNull(pcmOf("RIFF____WAVEjunk".toByteArray()))
        assertNull(pcmOf(wav(pcm).also { it[22] = 2 })) // stereo
    }
}

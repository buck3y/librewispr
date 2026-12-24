package sotto.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The cases in tests/test_learn.py: does it fix what this person means, and leave everything else alone? */
class LearnTest {
    private fun person(confusions: Map<Pair<String, String>, Int> = emptyMap()) = Personal(
        listOf(
            Term("llama-swap", uses = 6), Term("Ghostty", uses = 9), Term("Qwen", uses = 12), Term("SilverBullet", uses = 4), Term("Cloudflare", uses = 8),
            Term("Jellyfin", uses = 5), Term("Claude Code", uses = 20, near = mapOf("ask" to 6, "terminal" to 4, "refactor" to 3, "tell" to 4)),
            Term("Kubernetes", uses = 2), Term("Anoushka", uses = 3), Term("Parakeet", uses = 3), Term("Tailscale", uses = 3),
        ),
        confusions,
    )

    @Test fun nearMissesArePutRight() {
        val p = person()
        for ((heard, want) in mapOf(
            "Restart Lama swap on the rig" to "Restart llama-swap on the rig",
            "open Ghosty and ask why Quen is slow" to "open Ghostty and ask why Qwen is slow",
            "check the cloudflare tunnel for jelly fin" to "check the Cloudflare tunnel for Jellyfin",
            "the Cooper Netties cluster" to "the Kubernetes cluster",
            "tell Anushka hello" to "tell Anoushka hello",
            "is tail scale up, and Quen's logs" to "is tail scale up, and Qwen's logs",
        )) assertEquals(want, p.fix(heard).first)
    }

    @Test fun everydayEnglishIsLeftAlone() {
        val p = person()
        for (s in listOf(
            "There's no silver bullet for this", "The clouds were flaring over the lot", "I sent the code to the cloud", "Can you swap the llama photo",
            "When I went to the queen's house", "A ghost of a chance", "It was a jelly and a fin", "Quit calling me", "Go west",
        )) assertEquals(s, p.fix(s).first)
    }

    @Test fun pathsAndAddressesAreExact() {
        val p = person()
        for (s in listOf(
            "Open ~/.config/ghostty/config", "Go to https://jellyfin.org/docs", "Mail quen@example.com", "Run qwen_serve --qwen", "See github.com/ghostty and C:\\qwen\\x",
        )) assertEquals(s, p.fix(s).first)
        assertEquals(
            "open tilde slash dot config slash ghostty slash config in Ghostty",
            p.fix("open tilde slash dot config slash ghostty slash config in ghostty").first,
        )
        assertEquals("I like Ghostty. And Qwen, too", p.fix("I like ghostty. And qwen, too").first)
    }

    @Test fun maybesAreOnlySuggested() {
        val (said, hints) = person().fix("put it in silver bullet later")
        assertEquals("put it in silver bullet later", said)
        assertTrue(hints.any { it.heard == "silver bullet" && it.word == "SilverBullet" })
    }

    @Test fun theWordsAroundItDecide() {
        val p = person()
        val (said, hints) = p.fix("ask cloud code to refactor the terminal")
        assertTrue("Claude Code" in said || hints.any { it.word == "Claude Code" && it.sure > 0.6 })
        assertTrue("Claude Code" !in p.fix("our cloud code runs in Frankfurt").first)
    }

    @Test fun spellingsTheUserGaveAlwaysWin() {
        val p = Personal(listOf(Term("Cloudflare", listOf("cloud flair", "club flare"))))
        assertEquals("the Cloudflare and Cloudflare tunnel", p.fix("the Club flare and CLOUDFLARE tunnel").first)
    }

    @Test fun correctionsTeachAndUntaughtThingsStay() {
        val pairs = corrections("Ask cloud code to fix the gooey today", "Ask Claude Code to fix the GUI tomorrow")
        assertTrue("cloud code" to "Claude Code" in pairs && "gooey" to "GUI" in pairs && pairs.none { it.second == "tomorrow" })
        assertEquals("the GUI is broken", person(mapOf("gooey" to "GUI" to 2)).fix("the gooey is broken").first)
        assertEquals("a Lama swap meet", person(mapOf("lama swap" to "llama-swap" to -2)).fix("a Lama swap meet").first)
    }

    @Test fun anAmountNeverBecomesAnotherOne() {
        val p = Personal(listOf(Term("1 GB", uses = 5), Term("Q3", uses = 5), Term("p95", uses = 3)))
        for (said in listOf("It needs 8GB of memory", "It needs 3 GB", "in Q4 and Q1", "the p99 latency")) assertEquals(said to emptyList<Any>(), p.fix(said))
        assertEquals("in Q3, the p95", p.fix("in q3, the P95").first)
    }

    @Test fun aChangeOfMindIsNotAMishearing() {
        assertEquals(emptyList<Any>(), corrections("See you on Tuesday then", "See you on Friday then"))
        assertEquals(emptyList<Any>(), corrections("It was good", "It was absolutely wonderful"))
    }

    @Test fun unusualWords() {
        assertEquals(listOf("llama-swap", "Ghostty"), unusual("Restart llama-swap and open Ghostty please"))
        assertEquals(emptyList<String>(), unusual("Ich habe gestern meine Schwester besucht und wir haben gegessen"))
    }

    @Test fun itIsQuickWithABigVocabulary() {
        val terms = listOf("Zor", "Quil", "Bran", "Tev", "Mox", "Lin", "Dral", "Pex", "Fyn", "Gar").flatMap { a ->
            listOf("a", "o", "i", "ey", "u").flatMap { b -> listOf("dex", "lon", "mir", "tas", "vik", "rone", "bble", "sync", "ster", "nix").map { c -> Term(a + b + c, uses = 2) } }
        }
        val p = Personal(terms)
        val said = "so yesterday I went down to the workshop and looked at the table saw ".repeat(14)
        p.fix(said)
        val from = System.nanoTime()
        p.fix("$said again")
        assertTrue((System.nanoTime() - from) / 1e9 < 0.4)
    }
}

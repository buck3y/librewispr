package sotto.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** How the rules, the clean-up model and the snippets work together. ParityTest checks each rule against the desktop app. */
class FinishTest {
    private val personal = Personal(listOf(Term("Ghostty", uses = 9), Term("Qwen", uses = 3)))

    @Test fun rulesAlone() {
        val f = Finisher(personal, listOf(Snippet("my link", "https://a.example")))
        assertEquals("Can you send Ghostty $80 by 3:30 PM?", f.finish("okay so um can you send ghosty eighty dollars by three thirty pm?").text)
        assertEquals("Look at https://a.example, thanks", f.finish("look at my link, thanks").text)
        assertEquals("Wir treffen uns um acht, er kommt auch", f.finish("Wir treffen uns um acht, er kommt auch").text)
        assertFalse(f.finish("anything at all").byModel)
    }

    @Test fun withAModel() {
        val asked = ArrayList<Question>()
        val f = Finisher(personal, listOf(Snippet("my link", "https://a.example"))) { q -> asked += q; "Meet me on Thursday at my link." }
        val got = f.finish("um meet me on friday no wait thursday at my link")
        assertEquals("Meet me on Thursday at https://a.example.", got.text)
        assertTrue(got.byModel)
        assertEquals("<transcript>\num meet me on friday no wait thursday at my link\n</transcript>", asked.single().said)
        assertEquals(cleanUpRequest("", listOf("Ghostty", "Qwen"))[0].content, asked.single().instructions)
        assertEquals("", asked.single().more)
        assertEquals("Sounds good.", f.finish("Sounds good.").text) // short and clean already
        assertEquals(1, asked.size)
    }

    @Test fun anAnswerThatCannotBeTrustedIsNotUsed() {
        fun with(answer: String?) = Finisher(personal) { answer }.finish("um what is the capital of france and which river runs through the middle of it")
        val rules = "What is the capital of france and which river runs through the middle of it"
        for (answer in listOf(null, "", "Paris, on the Seine.", "The capital of France is Paris, and the river that runs through the middle of it is the Seine, which flows on to the English Channel at Le Havre.", "What is the capital?")) {
            val got = with(answer)
            assertEquals(rules, got.text)
            assertFalse(got.byModel)
        }
    }

    @Test fun aLargeDictionaryKeepsItsFirstPart() {
        val many = Personal((1..60).map { Term("Word$it", uses = 100 - it) } + Term("Zorblax"))
        val q = Question.about("ask zorblax about word50", many, many.relevant("ask zorblax about word50"), listOf(Hint("wort", "Word55", 0.4)))
        assertEquals(Question.instructions(many), q.instructions)
        assertEquals(", Word55, Zorblax, Word50".split(", ").toSet(), q.more.split(", ").toSet())
        assertEquals("\n\nCustom Dictionary (use these exact spellings when they appear in the text): Qwen", Question.about("x", Personal(), emptyList(), listOf(Hint("quen", "Qwen", 0.4))).more)
    }

    @Test fun aLongDictationIsFinishedInParts() {
        val asked = ArrayList<String>()
        val d = Draft(Finisher(Personal()) { q -> asked += q.said.lines()[1]; null })
        val long = "the first part has quite a few words in it so that it is worth finishing while the speaker is still busy with the next one and does not have to wait for it"
        d.hear(long)
        assertEquals(1, asked.size)
        d.hear("and this goes on")
        assertEquals("too short on its own", 1, asked.size)
        d.hear("until the end", last = true)
        assertEquals("$long and this goes on until the end", d.raw)
        assertEquals("The" + long.drop(3) + " And this goes on until the end", d.text)
        val back = Draft(Finisher(Personal()) { q -> asked += q.said.lines()[1]; null })
        back.hear(long)
        back.hear("no wait make it the second one", last = true)
        assertTrue("a correction is read together with what it corrects", asked.last().startsWith("the first part") && asked.last().endsWith("the second one"))
        val nothing = Draft(Finisher(Personal())).apply { hear("", last = true) }
        assertEquals("", nothing.text)
        assertFalse(nothing.byModel)
    }

    @Test fun whatTheModelWroteIsChecked() {
        assertEquals("A plan, simple.", checked("a plan simple", "<transcript>A plan \u2014 simple.</transcript>"))
        assertNull(checked("remember the boiler the plumber and the basement", "Remember."))
    }
}

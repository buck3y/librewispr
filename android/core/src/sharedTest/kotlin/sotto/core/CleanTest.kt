package sotto.core

import org.junit.Assert.assertEquals
import org.junit.Test

/** The first three tests use the cases in tests/test_text.py. */
class CleanTest {
    @Test fun dropsFillersAndStutters() {
        assertEquals("So I think the plan, works", quickClean("Um so I uh I think the the plan, um, works"))
        assertEquals("I know that that is very very good", quickClean("I know that that is very very good"))
    }

    @Test fun fillersInsideWordsSurvive() = assertEquals("Summer umbrellas hum", quickClean("Summer umbrellas hum"))

    @Test fun otherLanguagesKeepTheirWords() {
        for (said in listOf("Eu tenho um carro", "Wir treffen uns um acht, er kommt auch", "Nous nous voyons demain", "Je vous vous dis", "J'ai um rendez-vous à midi")) {
            assertEquals(said, quickClean(said))
        }
        assertEquals("So I think the plan works", quickClean("um so I uh think the the plan works"))
    }

    @Test fun theWholeCleanUp() {
        val personal = Personal(listOf(Term("Ghostty", uses = 9)))
        fun finished(s: String, tidy: Boolean = true) = Finisher(personal, tidy = tidy).finish(s).text
        assertEquals("Open Ghostty and look", finished(" um open Ghosty and and look "))
        assertEquals("um open Ghostty and and look", finished("um open Ghosty and and look", tidy = false))
        assertEquals("", finished("  "))
        assertEquals("", finished("Um."))
    }

    @Test fun textGetsTheSpacesItNeeds() {
        assertEquals("Hello.", fitted("Hello.", "", ""))
        assertEquals("Hello.", fitted("Hello.", null, null))
        assertEquals(" And then.", fitted("And then.", "First this.", ""))
        assertEquals("And then.", fitted("And then.", "First this. ", ""))
        assertEquals("And then.", fitted("And then.", "First this.\n", ""))
        assertEquals("big ", fitted("big", "a ", "dog"))
        assertEquals(" big", fitted("big", "a", " dog"))
        assertEquals(", or not", fitted(", or not", "this", ""))
        assertEquals("this", fitted("this", "see (", ")"))
        assertEquals("this", fitted("this", "he said \"", "\""))
        assertEquals(" this", fitted("this", "he said \"no\"", ""))
        assertEquals("this", fitted("this", "example.com/", ""))
        assertEquals("", fitted("", "a", "b"))
    }

    @Test fun strangeInputDoesNoHarm() {
        for (s in listOf("", " ", "\n", "👍", "👍🏽 um 👍🏽", "um", "...", "a", "'", "’", "\u0000", "日本語のテスト", "مرحبا", "e\u0301 e\u0301")) {
            quickClean(s)
            Finisher(Personal(listOf(Term("Ghostty"), Term(""), Term("👍"), Term("日本"))), listOf(Snippet("", "x"), Snippet("👍", "y"), Snippet(s, "z"))).finish(s)
            bring(s)
            fitted(s, s, s)
            corrections(s, "um $s")
            unusual(s)
        }
        // A speech model that gets stuck repeats itself. Some regular expression engines run out of stack on that.
        assertEquals("The", quickClean("the ".repeat(20_000)))
        assertEquals("It is the end", quickClean("it is " + "um ".repeat(20_000) + "the the end"))
    }
}

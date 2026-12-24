import pytest

from sotto.numbers import write


@pytest.mark.parametrize("said, typed", [
    ("it'll be about eighty dollars to fix", "it'll be about $80 to fix"),
    ("eight hundred and forty seven dollars and it's due", "$847 and it's due"),
    ("two thousand three hundred dollars", "$2,300"),
    ("sixteen dollars and fifty cents", "$16.50"),
    ("lunch was 16 dollars", "lunch was $16"),
    ("that thirty-five euro fee", "that €35 fee"),
    ("two point three million euros, up eleven percent", "€2.3 million, up 11%"),
    ("we have about forty million rows", "we have about 40 million rows"),
    ("forty seven point three k, twelve percent up", "47.3k, 12% up"),
    ("like zero point three percent", "like 0.3%"),
    ("compared to Q three.", "compared to Q3."),
    ("from eleven am to two pm.", "from 11 AM to 2 PM."),
    ("between eleven pm and one am UTC", "between 11 PM and 1 AM UTC"),
    ("around two fifteen am to three thirty am", "around 2:15 AM to 3:30 AM"),
    ("I'll join around nine thirty instead of nine", "I'll join around 9:30 instead of nine"),
    ("at five forty five", "at 5:45"),
    ("at seven oh five", "at 7:05"),
    ("at eleven forty seven pm which", "at 11:47 PM which"),
    ("until 3 30 pm", "until 3 30 pm"),
    ("My number is five five five dash zero one four two", "My number is 555-0142"),
    ("call me at five five five oh one four two", "call me at 555-0142"),
    ("five five five two three four nine eight seven six", "555-234-9876"),
    ("a four oh three or five hundred error", "a 403 or 500 error"),
    ("four twenty nine errors", "429 errors"),
    ("below seven sixty eight pixels", "below 768 pixels"),
    ("one ninety two", "192"),
    ("Expose port five thousand", "Expose port 5000"),
    ("port eight zero eighty", "port 8080"),
    ("raised to five thousand requests", "raised to 5,000 requests"),
    ("twelve thousand instead of twenty two thousand", "12,000 instead of 22,000"),
    ("twelve hundred a month", "1,200 a month"),
    ("Python three eleven", "Python 3.11"),
    ("uses Node twenty two, installs", "uses Node 22, installs"),
    ("exiting with code one.", "exiting with code 1."),
    ("in twenty twenty six", "in 2026"),
    ("back in nineteen eighty four", "back in 1984"),
    ("on November fifteenth with", "on November 15th with"),
    ("on May twenty second, the", "on May 22nd, the"),
    ("until the twentieth, no wait the twenty third", "until the 20th, no wait the 23rd"),
    ("Kwame said the twenty second.", "Kwame said the 22nd."),
    ("between two hundred and three hundred people", "between 200 and 300 people"),
    ("one hundred and twenty people", "120 people"),
    ("support is twenty four seven", "support is 24/7"),
    ("we split it fifty fifty", "we split it 50/50"),
    ("a hundred percent", "a hundred percent"),
])
def test_numbers_are_written_as_people_type_them(said, typed):
    assert write(said) == typed
    assert write(typed) == typed, "nothing changes the second time"


@pytest.mark.parametrize("said", [
    "It starts in January. Second, we hire.", "one of them said no", "I need one or two more", "three callers, no wait, four callers", "it's two on two", "testing one two three", "the one am I looking for",
    "in ten fifteen minutes", "give me two three days", "second, we should go", "a twenty second clip", "you may first want to look", "at this point five people left", "the third floor",
    "number one fan", "version", "oh I see", "a hundred of them", "at one point we had", "nine to five", "Can you open it at 9?", "It's 3.5 stars", "on the one hand", "v2.1.3 and 10.0.0.1", "",
])
def test_what_is_unclear_stays_as_it_was_said(said):
    assert write(said) == said


def test_names_with_numbers_in_them_are_left_alone():
    assert write("Sector Twenty Two has twenty two people", ["Sector Twenty Two"]) == "Sector Twenty Two has 22 people"


def test_only_english_is_changed():
    from sotto.text import figures
    assert figures("Ich habe twenty two gesagt und dann nichts mehr") == "Ich habe twenty two gesagt und dann nichts mehr"
    assert figures("I said twenty two and then nothing") == "I said 22 and then nothing"

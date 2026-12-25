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
    ("Let's have the call at nine thirty", "Let's have the call at 9:30"),
    ("her flight lands at five forty five", "her flight lands at 5:45"),
    ("let's meet at seven oh five", "let's meet at 7:05"),
    ("at eleven forty seven pm which", "at 11:47 PM which"),
    ("the lesson is at three or four pm", "the lesson is at 3 or 4 PM"),
    ("until 3 30 pm", "until 3 30 pm"),
    ("My number is five five five dash zero one four two", "My number is 555-0142"),
    ("call me at five five five oh one four two", "call me at 555-0142"),
    ("five five five two three four nine eight seven six", "555-234-9876"),
    ("my account number is four five six seven eight nine zero", "my account number is 4567890"),
    ("the code is two two seven", "the code is 227"),
    ("a four oh three or a five hundred error", "a 403 or a 500 error"),
    ("four twenty nine errors", "429 errors"),
    ("below seven sixty eight pixels", "below 768 pixels"),
    ("settings at one ninety two dot one sixty eight dot zero dot one", "settings at 192.168.0.1"),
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
    ("In two thousand and eight the market crashed.", "In 2008 the market crashed."),
    ("I graduated in two thousand and twelve.", "I graduated in 2012."),
    ("on November fifteenth with", "on November 15th with"),
    ("on May twenty second, the", "on May 22nd, the"),
    ("moved from June third to June seventeenth due to delays", "moved from June 3rd to June 17th due to delays"),
    ("On February thirteenth I'll be in Oslo", "On February 13th I'll be in Oslo"),
    ("until the twentieth, no wait the twenty third", "until the 20th, no wait the 23rd"),
    ("between two hundred and three hundred people", "between 200 and 300 people"),
    ("Between one hundred and fifty and two hundred people.", "Between 150 and 200 people."),
    ("one hundred and twenty people", "120 people"),
    ("It costs a hundred and fifty dollars.", "It costs $150."),
    ("He owes me a hundred and fifty thousand dollars.", "He owes me $150,000."),
    ("It's a hundred fifty dollars.", "It's $150."),
    ("I gave a hundred and ten percent.", "I gave 110%."),
    ("I weigh a hundred and sixty pounds.", "I weigh 160 pounds."),
    ("It costs ten to twenty dollars.", "It costs $10 to $20."),
    ("five to ten percent of users", "5 to 10% of users"),
    ("eight to twelve weeks", "8 to 12 weeks"),
    ("It costs two hundred and ten thousand dollars.", "It costs $210,000."),
    ("About one hundred and fifteen thousand people came.", "About 115,000 people came."),
    ("Two hundred and sixteen million firearms", "216 million firearms"),
    ("three million four hundred and ten thousand dollars", "$3,410,000"),
    ("It cost one million dollars and twenty five cents.", "It cost $1 million and 25 cents."),
    ("From two thousand five to two thousand twelve", "From 2005 to 2012"),
    ("in one thousand nine hundred and eleven", "in 1911"),
    ("He was born in nineteen hundred and eight.", "He was born in 1908."),
    ("meet me at six p.m. and bring it", "meet me at 6 PM and bring it"),
    ("a ten dollar gift card", "a $10 gift card"),
    ("the phone is zero seven seven nine one two three four five six seven", "the phone is 07791234567"),
    ("support is twenty four seven", "support is 24/7"),
    ("we split it fifty fifty", "we split it 50/50"),
    ("It's nineteen ninety nine a month.", "It's $19.99 a month."),
    ("that's twenty nine ninety nine per user", "that's $29.99 per user"),
    ("from twelve ninety five a week to fourteen ninety nine per seat", "from $12.95 a week to $14.99 per seat"),
    ("They are eleven ninety nine each.", "They are $11.99 each."),
])
def test_numbers_are_written_as_people_type_them(said, typed):
    assert write(said) == typed
    assert write(typed) == typed, "nothing changes the second time"


@pytest.mark.parametrize("said", [
    # A count and a size
    "The patient takes two eighty milligram pills in the morning.", "Give two seventy five milligram doses an hour apart.", "We admitted three eighty year old men.", "We saw six ninety year old patients today.",
    "I need three sixty watt bulbs.", "We do two ninety minute sessions a week.", "We ordered six eighty inch TVs", "Get me three ninety degree elbows and two sixty amp breakers.", "I bought twenty ten dollar gift cards.",
    "There were twenty fifty year olds in the room.", "It takes twenty thirty minutes.", "In twenty thirty minutes we leave.", "We booked twenty fifteen minute slots.", "There is one thirty minute slot left.",
    "I'll call you in about five ten minutes.", "It's two twenty dollar bills.", "We have twenty four seven year olds.",
    # Prices, weights, vitals and temperatures aren't times
    "The price is nineteen ninety nine.", "Hindsight is twenty twenty.", "His BP is one forty over ninety.", "Her heart rate is one ten.", "His blood sugar is two ten.", "Run the infusion at one fifty.", "My weight is one forty five.",
    "The total is two twenty five.", "The stock closed at two fifteen.", "We bought the house at four fifty and sold it at six thirty.",
    # Half of a range
    "It costs two or three hundred dollars.", "between two and three million dollars", "They have five to six thousand users.", "Ten to twenty thousand dollars", "five or six people",
    # "At one point"
    "At one point five people were in the room.", "At one point two of us left.",
    # Ordinals
    "We have twenty third party vendors.", "There are thirty first graders on the bus.", "We had fifty first time buyers this month.", "May third parties access this data?", "In June third party vendors must register.", "Our June third quarter results are out.", "We had our June tenth anniversary party.",
    "a twenty second clip", "you may first want to look", "the third floor", "the tenth floor", "It starts in January. Second, we hire.",
    # The second round of review
    "It costs between one hundred and two hundred thousand dollars.", "three hundred to four hundred thousand dollars", "two hundred to three hundred million euros", "It is off by point one percent.",
    "His blood sugar was at two ten before lunch.", "Dinner was around one fifty with the tip.", "The flight is around three fifty if you book now.", "We start the bidding at two fifty.", "We bought the calls at four fifty.",
    "The class average was around two fifty.", "We lost by one point two years in a row.", "We won by one point two games in a row.", "The number one seed won six four six three.", "In that case the score was six three six two.",
    "Repeat step one two and three.", "See chapter three sixteen for more.", "In room four twenty of us were waiting.", "There are two dollar stores in town.", "I have three dollar bills in my wallet.", "He had one hundred twenty dollar bills in the bag.",
    "In 1990 dollars that is a lot.", "In May first of all we need a plan.", "In June first and foremost we rest.", "Out of twenty eighteen passed the test.", "It cost eight thousand, four hundred dollars.", "The two thousand sixteen election was wild.",
    "That is twenty eleven's most famous song.", "On row three k two together", "forty dollars' worth",
    # Prices that may just as well be thousands, or years
    "Our rent is nineteen ninety nine a month.", "His salary is nineteen ninety five a week.", "The enterprise plan is nineteen ninety nine per seat.", "The car is twenty nine ninety nine a month.", "It's twelve fifty an hour.",
    "It's four ninety nine a month.", "In nineteen ninety nine a month of rain fell.", "It was nineteen ninety nine a month before the wedding.", "We get nineteen ninety nine per user.", "It's nineteen ninety nine a month in pounds.",
    "They were nineteen ninety nine each had a turn.",
    # Decades, scores, lumber
    "the nineteen eighties", "the sixteen hundreds", "The match ended six four six three.", "The final was seven five six four.", "I need twenty two by fours.", "I had twenty one on ones this month.",
    # Names
    "We watched Ocean's Eleven.", "the Forty Niners won",
    "one of them said no", "I need one or two more", "three callers, no wait, four callers", "it's two on two", "testing one two three", "the one am I looking for", "in ten fifteen minutes", "give me two three days",
    "second, we should go", "at this point five people left", "number one fan", "version", "oh I see", "a hundred of them", "a hundred percent", "a couple hundred and fifty", "a hundred and fifty pound man", "at one point we had", "nine to five",
    "Can you open it at 9?", "It's 3.5 stars", "on the one hand", "v2.1.3 and 10.0.0.1", "",
])
def test_what_can_be_read_in_two_ways_stays_as_it_was_said(said):
    assert write(said) == said


def test_only_the_part_that_is_certain_changes():
    assert write("Bake it at four twenty five for twenty minutes.") == "Bake it at four twenty five for 20 minutes."
    assert write("The room was twelve by fourteen feet and cost nine hundred.") == "The room was 12 by 14 feet and cost 900."


def test_names_with_numbers_in_them_are_left_alone():
    assert write("Sector Twenty Two has twenty two people", ["Sector Twenty Two"]) == "Sector Twenty Two has 22 people"


def test_only_english_is_changed():
    from sotto.text import figures
    assert figures("Ich habe twenty two gesagt und dann nichts mehr") == "Ich habe twenty two gesagt und dann nichts mehr"
    assert figures("I said twenty two and then nothing") == "I said 22 and then nothing"


@pytest.mark.parametrize("said, typed", [
    ("It costs ten euros fifty.", "It costs €10.50."), ("That will be twenty dollars ninety, please.", "That will be $20.90, please."), ("It was ten dollars twenty five and I paid.", "It was $10.25 and I paid."), ("It's 10 euros 50.", "It's €10.50."),
    ("Ten dollars ten of us could pay.", "$10 10 of us could pay."), ("He gave me ten dollars and fifty kisses.", "He gave me $10 and 50 kisses."), ("I have ten dollars twenty or thirty times.", "I have $10 20 or 30 times."),
    ("In sixteen hundred the plague came.", "In 1600 the plague came."), ("In eighteen hundred and five Nelson died.", "In 1805 Nelson died."), ("We live in sixteen hundred homes.", "We live in 1,600 homes."),
    ("Text me the code four five five nine two one three.", "Text me the code 4559213."), ("Call me at five five five oh one four two, area code two one two.", "Call me at 555-0142, area code 212."),
    ("Open localhost colon three thousand.", "Open localhost:3000."), ("open localhost colon eight zero eight zero in the browser", "open localhost:8080 in the browser"), ("a ten k run", "a 10k run"),
])
def test_prices_years_codes_and_ports(said, typed):
    assert write(said) == typed and write(typed) == typed


@pytest.mark.parametrize("said", ["It's our one hundred and first try.", "the two hundred and first episode", "our one hundred and twenty first try", "In chapter 10, dollars are explained.", "As of 2024, dollars are strong.", "On page 3, percent is misspelled.",
                                  "We filed the 10-K with the SEC.", "We need to port three services to Go.", "The list is 1,2,3 and 10,000 people."])
def test_what_belongs_to_something_else_stays(said):
    assert write(said) == said

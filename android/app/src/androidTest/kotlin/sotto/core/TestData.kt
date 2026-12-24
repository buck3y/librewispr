package sotto.core

import androidx.test.platform.app.InstrumentationRegistry

/** Of the sentences made at random, one in so many. An emulator needs minutes for all of them. */
const val ONE_IN = 8

/** The app itself has seen to that. */
fun useNames() = Unit

fun testData(name: String): ByteArray = InstrumentationRegistry.getInstrumentation().context.assets.open(name).readBytes()

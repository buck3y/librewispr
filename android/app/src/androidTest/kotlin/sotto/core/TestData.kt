package sotto.core

import androidx.test.platform.app.InstrumentationRegistry

fun testData(name: String): ByteArray = InstrumentationRegistry.getInstrumentation().context.assets.open(name).readBytes()

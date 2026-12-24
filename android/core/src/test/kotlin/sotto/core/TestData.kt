package sotto.core

import java.io.File

fun testData(name: String): ByteArray = File(System.getProperty("sotto.testdata"), name).readBytes()

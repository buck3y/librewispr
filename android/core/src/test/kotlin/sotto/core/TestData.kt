package sotto.core

import java.io.File

const val ONE_IN = 1

fun testData(name: String): ByteArray = File(System.getProperty("sotto.testdata"), name).readBytes()
